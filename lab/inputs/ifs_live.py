"""ECMWF IFS 0.25 for the `matchedifs` live shadow (I008): top up the IFS archive and write the latest IFS run for D.
Run with SP/omvenv/bin/python (needs omfiles; team E's S3 reader s3_weather.py). Nothing here touches Open-Meteo's API.

usage: omvenv/bin/python ifs_live.py SP live --day D --out OUTDIR [--asof 2026-12-02T09:10:00Z] [--budget-s 360]
       omvenv/bin/python ifs_live.py SP hist [--budget-s 600]          # archive top-up only

Files (all in the scratchpad, none in the repo):
  SP/ifs_hist/runs.parquet      IFS runs on the bucket: init, created_at (when the run appeared there), end, has_vars
  SP/ifs_hist/ifs_vint.parquet  hourly vintages d1..d3 on the 58 grid points (w100_<i>_d<k> km/h, sw_<i>_d<k> W/m2 as the
                                reader's flat fill of the 3 h backward mean, t2_<i>_d<k> degC); seeded from I007's
                                SP/team/I/ifs files, extended here (the trailing days are recomputed on each call)
  SP/ifs_hist/ifs_init.parquet  init_d<k>, pub_d<k>: the run behind each (hour, k) and its created_at
  OUTDIR/ifs_live.parquet       `live`: hourly w100_<i>, sw_<i>, t2_<i> from D-2 to D+3 from the newest IFS run (per
                                valid time) whose created_at <= asof (s3_weather "latest" mode)
  OUTDIR/ifs_live.json          asof, the runs used (init, created_at, hours), the run on D, archive end, timings
`live` order: runs list -> read the new runs' files -> latest frame for D (written) -> archive top-up (best effort).
"""
import argparse, asyncio, json, os, shutil, sys, time
import numpy as np, pandas as pd

SP = os.path.realpath(sys.argv[1])
os.environ["LAB_SP"] = SP
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # lab/inputs (s3_weather.py)
import s3_weather as s  # noqa: E402

MODEL = "ecmwf_ifs025"
HIST = f"{SP}/ifs_hist"
SEED = f"{SP}/team/I/ifs"
VARS = ["wind_u_component_100m", "wind_v_component_100m", "shortwave_radiation", "temperature_2m"]
FVARS = {"wind_speed_100m": "w100", "shortwave_radiation": "sw", "temperature_2m": "t2"}
T0 = time.time()


def log(msg):
    print(f"[ifs_live {time.time() - T0:5.0f}s] {msg}", flush=True)


def seed():
    os.makedirs(HIST, exist_ok=True)
    for f in ("runs.parquet", "ifs_vint.parquet", "ifs_init.parquet"):
        if not os.path.exists(f"{HIST}/{f}"):
            shutil.copy2(f"{SEED}/{f}", f"{HIST}/{f}")


def atomic_parquet(df, fn):
    df.to_parquet(fn + ".tmp")
    os.replace(fn + ".tmp", fn)


def update_runs(now) -> pd.DataFrame:
    """append runs published since the newest one in the table (a run still being written has no meta: skipped)"""
    R = pd.read_parquet(f"{HIST}/runs.parquet")
    have = set(pd.DatetimeIndex(R.init))
    rows = []
    for r in s.list_runs(MODEL, R.init.max() - pd.Timedelta(days=1), now):
        if r in have:
            continue
        m = s.run_meta(MODEL, r)
        if m is None:
            continue
        rows.append({"init": r, "created_at": pd.Timestamp(m["created_at"]), "end": pd.Timestamp(m["valid_times"][-1]),
                     "has_vars": all(v in m["variables"] for v in VARS)})
    if rows:
        R = pd.concat([R, pd.DataFrame(rows)], ignore_index=True).sort_values("init").reset_index(drop=True)
        atomic_parquet(R, f"{HIST}/runs.parquet")
    log(f"runs {len(R)} ({len(rows)} new), newest {R.init.max()} created {R.created_at[R.init.idxmax()]}")
    return R


def read_files(R, since, deadline) -> int:
    """bounding-box reads of the runs' files (as ifs_build.fetch), into the reader's per-file cache; returns files missing"""
    yx = s.cells(MODEL, s.store_points("GRID"))
    jobs = [(f"data_run/{MODEL}/{r:%Y/%m/%d/%H%M}Z/{v}.om", yx, slice(None), True)
            for r in R[R.has_vars & (R.init >= since)].init for v in VARS]
    todo = [j for j in jobs if not os.path.exists(f"{s.CACHE}/raw/{s._ckey(j[0], j[1], j[2])}.npz")]
    if not todo:
        return 0
    from omfiles import OmFileReaderAsync
    ys = [c[0] for c in yx]; xs = [c[1] for c in yx]; y0, x0 = min(ys), min(xs)
    box = (slice(y0, max(ys) + 1), slice(x0, max(xs) + 1), slice(None))

    async def one(afs, sem, j):
        async with sem:
            for attempt in range(3):
                try:
                    r = await OmFileReaderAsync.from_fsspec(afs, f"{s.BUCKET}/{j[0]}")
                    try:
                        a = np.asarray(await r.read_array(box))
                        tm = np.asarray(await (await r.get_child_by_name("time")).read_array((slice(None),))).reshape(-1)
                    finally:
                        r.close()
                    v = np.stack([a[c[0] - y0, c[1] - x0] for c in yx]).astype(np.float32)
                    k = s._ckey(j[0], j[1], j[2])
                    np.savez(f"{s.CACHE}/raw/{k}.tmp.npz", v=v, tm=tm)
                    os.replace(f"{s.CACHE}/raw/{k}.tmp.npz", f"{s.CACHE}/raw/{k}.npz")
                    return True
                except Exception as e:  # noqa: BLE001
                    err = e
                    await asyncio.sleep(2 + 4 * attempt)
            log(f"  failed {j[0]} {repr(err)[:120]}")
            return False

    async def batch(js):
        afs = s._afs(); sem = asyncio.Semaphore(16)
        try:
            return await asyncio.gather(*(one(afs, sem, j) for j in js))
        finally:
            await s._aclose(afs)
    os.makedirs(f"{s.CACHE}/raw", exist_ok=True)
    for i in range(0, len(todo), 32):
        if time.time() > deadline:
            break
        asyncio.run(batch(todo[i:i + 32]))
    left = [j for j in jobs if not os.path.exists(f"{s.CACHE}/raw/{s._ckey(j[0], j[1], j[2])}.npz")]
    log(f"files: {len(jobs)} wanted, {len(todo)} read, {len(left)} missing")
    return len(left)


def latest(R, day, asof, out) -> dict:
    """the newest IFS run (per valid time) with created_at <= asof, hourly D-2 .. D+3, on the 58 grid points"""
    D = pd.Timestamp(day)
    df = s.fetch(s.store_points("GRID"), FVARS, D - pd.Timedelta(days=2), D + pd.Timedelta(days=3), "hourly", "latest",
                 asof=asof, models=[MODEL])
    lg = df.attrs.get("s3_log", {})
    df.attrs = {}
    runs = {}
    for var, info in lg.get("models", {}).get(MODEL, {}).items():
        for init, n in info.get("runs", {}).items():
            runs.setdefault(init, {})[var] = n
    cr = dict(zip(pd.DatetimeIndex(R.init), pd.DatetimeIndex(R.created_at)))
    used = {}
    for init, nv in sorted(runs.items()):
        c = cr.get(pd.Timestamp(init))
        if c is None:
            c = pd.Timestamp(s.run_meta(MODEL, pd.Timestamp(init))["created_at"])
        used[init] = {"created_at": str(c), "hours_per_var": nv}
        assert c <= asof, f"run {init} created {c} after asof {asof}"
    # the run behind D's hours (Europe/Berlin day D, in UTC): the one picked for D 12:00 local
    noon = pd.Timestamp(f"{day} 12:00", tz="Europe/Berlin").tz_convert("UTC")
    ok = [pd.Timestamp(i) for i in used if pd.Timestamp(i) <= noon]
    d_init = max(ok) if ok else None
    Dh = pd.date_range(pd.Timestamp(day, tz="Europe/Berlin"), periods=24, freq="1h").tz_convert("UTC")
    complete_D = int(df.reindex(Dh).notna().all(axis=1).sum())
    meta = {"ok": complete_D == 24, "asof_utc": str(asof), "day": str(day), "model": MODEL,
            "run_on_D": {"init": str(d_init), "created_at": used.get(str(d_init), {}).get("created_at")},
            "runs_used": used, "hours": len(df), "first": str(df.index.min()), "last": str(df.index.max()),
            "D_hours_complete": complete_D, "written_utc": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds")}
    atomic_parquet(df.astype(float), f"{out}/ifs_live.parquet")
    log(f"latest frame: run on D {d_init} (created {meta['run_on_D']['created_at']}), D hours complete {complete_D}/24")
    return meta


def hist_extend(R, now, deadline) -> dict:
    """recompute d1..d3 for the trailing days (from 3 days before the archive's last complete day to now + 3 d) and merge"""
    V = pd.read_parquet(f"{HIST}/ifs_vint.parquet")
    I = pd.read_parquet(f"{HIST}/ifs_init.parquet")
    full = V.index[V.notna().all(axis=1)]
    start = (full.max() if len(full) else V.index.max()).floor("D") - pd.Timedelta(days=3)
    end = now.floor("D") + pd.Timedelta(days=3)
    pts = s.store_points("GRID")
    parts = []
    for k in (1, 2, 3):
        if time.time() > deadline:
            return {"extended": False, "reason": "budget", "archive_last_complete": str(full.max())}
        parts.append(s.fetch(pts, FVARS, f"{start:%Y-%m-%d}", f"{end:%Y-%m-%d}", "hourly", "vintage", k=k, models=[MODEL], colfmt="{name}_{i}_d" + str(k)))
    N = pd.concat(parts, axis=1)
    N.attrs = {}
    N = N[N.notna().any(axis=1)]
    N = N.reindex(columns=V.columns)
    Rv = R[R.has_vars]
    ok, ends, cr = pd.DatetimeIndex(Rv.init), pd.DatetimeIndex(Rv.end), pd.DatetimeIndex(Rv.created_at)
    rows = {}
    for k in (1, 2, 3):   # same rule as s3_weather.fetch run_picker (vintage) and ifs_build.assemble
        ini, pub = [], []
        for t in N.index:
            c = (ok <= t - pd.Timedelta(hours=24 * k)) & (ends >= t) & (t - ok < pd.Timedelta(hours=24 * (k + 1)))
            if c.any():
                j = np.flatnonzero(c)[np.argmax(ok[c].asi8)]
                ini.append(ok[j]); pub.append(cr[j])
            else:
                ini.append(pd.NaT); pub.append(pd.NaT)
        rows[f"init_d{k}"] = ini; rows[f"pub_d{k}"] = pub
    NI = pd.DataFrame(rows, index=N.index).reindex(columns=I.columns)
    for c in NI.columns:
        NI[c] = pd.DatetimeIndex(NI[c]).as_unit("us") if len(NI) else NI[c]
    # recomputed hours replace the stored ones (a run published since the last call can change the d<k> pick)
    V2 = pd.concat([V.drop(index=V.index.intersection(N.index)), N]).sort_index()
    I2 = pd.concat([I.drop(index=I.index.intersection(NI.index)), NI]).sort_index()
    for c in I.columns:
        I2[c] = pd.DatetimeIndex(I2[c]).as_unit("us")
    atomic_parquet(V2, f"{HIST}/ifs_vint.parquet")
    atomic_parquet(I2, f"{HIST}/ifs_init.parquet")
    full2 = V2.index[V2.notna().all(axis=1)]
    d2ok = V2.index[V2[[c for c in V2.columns if c.endswith("_d2")]].notna().all(axis=1)]
    info = {"extended": True, "recomputed": [str(N.index.min()), str(N.index.max())], "rows": int(len(V2)),
            "archive_last_complete_all_k": str(full2.max()), "d2_last_complete": str(d2ok.max())}
    log(f"archive: {info}")
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sp")
    ap.add_argument("cmd", choices=("live", "hist"))
    ap.add_argument("--day")
    ap.add_argument("--out")
    ap.add_argument("--asof", help="UTC; default now. Only runs with created_at <= asof are used for the live frame")
    ap.add_argument("--budget-s", type=float, default=360)
    a = ap.parse_args()
    deadline = T0 + a.budget_s
    now = pd.Timestamp.now(tz="UTC")
    asof = pd.Timestamp(a.asof) if a.asof else now
    asof = asof.tz_localize("UTC") if asof.tz is None else asof.tz_convert("UTC")
    seed()
    R = update_runs(now)
    meta = {}
    if a.cmd == "live":
        os.makedirs(a.out, exist_ok=True)
        if os.path.exists(f"{a.out}/ifs_live.json"):
            os.remove(f"{a.out}/ifs_live.json")
        # files of the runs the latest frame can use (last 3 days), then the frame
        read_files(R, asof - pd.Timedelta(days=3), deadline)
        meta = latest(R, a.day, asof, a.out)
        json.dump(meta | {"archive": "pending"}, open(f"{a.out}/ifs_live.json.tmp", "w"), indent=1, default=str)
        os.replace(f"{a.out}/ifs_live.json.tmp", f"{a.out}/ifs_live.json")
    # archive top-up (best effort; the live frame is already written)
    try:
        read_files(R, R.init.max() - pd.Timedelta(days=6), deadline)
        arch = hist_extend(R, now, deadline)
    except Exception as e:  # noqa: BLE001
        arch = {"extended": False, "error": repr(e)[:300]}
        log(f"archive top-up failed: {arch['error']}")
    if a.cmd == "live":
        meta["archive"] = arch
        meta["secs"] = round(time.time() - T0, 1)
        json.dump(meta, open(f"{a.out}/ifs_live.json.tmp", "w"), indent=1, default=str)
        os.replace(f"{a.out}/ifs_live.json.tmp", f"{a.out}/ifs_live.json")
    log("done")


if __name__ == "__main__":
    main()
