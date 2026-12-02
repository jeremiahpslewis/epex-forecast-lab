"""ECMWF IFS 0.25 vintages on the app's 58 DE grid points, from the S3 open-data bucket (team E's reader), for the
ICON+IFS residual-load screen (ICON_IFS.md). Run with SP/omvenv/bin/python. Each call stops itself before --budget
minutes (default 18); the raw per-run reads are cached in SP/s3cache/raw, so a rerun resumes.

usage: omvenv/bin/python ifs_build.py SP fetch  [--budget 18]   # list runs (+ created_at), read u/v100, sw, t2 per run
       omvenv/bin/python ifs_build.py SP assemble               # hourly vintages d1..d3 + chosen run per (t, k)
Out: SP/team/I/ifs/runs.parquet, ifs_vint.parquet (w100_<i>_d<k>, sw_<i>_d<k>, t2_<i>_d<k>), ifs_init.parquet
"""
import json, os, sys, time
import numpy as np, pandas as pd

SP = os.path.realpath(sys.argv[1])
os.environ["LAB_SP"] = SP
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # lab/inputs (s3_weather.py)
import s3_weather as s  # noqa: E402

OUT = f"{SP}/team/I/ifs"
os.makedirs(OUT, exist_ok=True)
MODEL = "ecmwf_ifs025"
START = pd.Timestamp("2026-08-25", tz="UTC")
# END: env IFS_END, else the latest 6-hourly init (daily archive mode: `fetch` then reads only the new runs)
END = (pd.Timestamp(os.environ["IFS_END"], tz="UTC") if os.environ.get("IFS_END")
       else pd.Timestamp.now(tz="UTC").floor("6h"))
VARS = ["wind_u_component_100m", "wind_v_component_100m", "shortwave_radiation", "temperature_2m"]
VSTART, VEND = "2026-08-29", "2026-11-27"     # valid days assembled


def runs_table():
    fn = f"{OUT}/runs.parquet"
    if os.path.exists(fn):
        R = pd.read_parquet(fn)
        if len(R) and R.init.max() >= END - pd.Timedelta(hours=6):
            return R
    rows = []
    for r in s.list_runs(MODEL, START, END):
        m = s.run_meta(MODEL, r)
        if m is None:
            continue
        rows.append({"init": r, "created_at": pd.Timestamp(m["created_at"]), "end": pd.Timestamp(m["valid_times"][-1]),
                     "has_vars": all(v in m["variables"] for v in VARS)})
    R = pd.DataFrame(rows)
    R.to_parquet(fn)
    return R


def fetch(budget_min):
    t0 = time.time()
    R = runs_table()
    print(f"runs {len(R)} {R.init.min()} .. {R.init.max()}; lag h median {((R.created_at - R.init).dt.total_seconds() / 3600).median():.1f}", flush=True)
    yx = s.cells(MODEL, s.store_points("GRID"))
    jobs = [(f"data_run/{MODEL}/{r:%Y/%m/%d/%H%M}Z/{v}.om", yx, slice(None), True) for r in R[R.has_vars].init for v in VARS]
    todo = [j for j in jobs if not os.path.exists(f"{s.CACHE}/raw/{s._ckey(j[0], j[1], j[2])}.npz")]
    print(f"files {len(jobs)}, to read {len(todo)}", flush=True)
    # bounding-box reads (IFS chunks are 1 x 12 x all steps: one box per file needs far fewer GETs than 58 points),
    # written into the reader's own per-file cache under the same key, so s3_weather.fetch finds them
    import asyncio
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
            print("  failed", j[0], repr(err)[:120], flush=True)
            return False

    async def batch(js):
        afs = s._afs(); sem = asyncio.Semaphore(int(os.environ.get("IFS_FILES", "16")))
        try:
            return await asyncio.gather(*(one(afs, sem, j) for j in js))
        finally:
            await s._aclose(afs)
    os.makedirs(f"{s.CACHE}/raw", exist_ok=True)
    B = 64
    for i in range(0, len(todo), B):
        if time.time() - t0 > budget_min * 60:
            print(f"budget reached, {len(todo) - i} files left; rerun to resume", flush=True)
            return
        asyncio.run(batch(todo[i:i + B]))
        print(f"  {min(i + B, len(todo))}/{len(todo)} files, {time.time() - t0:.0f} s", flush=True)
    left = [j for j in jobs if not os.path.exists(f"{s.CACHE}/raw/{s._ckey(j[0], j[1], j[2])}.npz")]
    print(f"done, missing {len(left)}: {[j[0] for j in left][:10]}", flush=True)


def assemble():
    t0 = time.time()
    R = runs_table()
    R = R[R.has_vars]
    pts = s.store_points("GRID")
    os.environ["S3W_FILES"] = "4"
    parts = []
    for k in (1, 2, 3):
        df = s.fetch(pts, {"wind_speed_100m": "w100", "shortwave_radiation": "sw", "temperature_2m": "t2"}, VSTART, VEND,
                     "hourly", "vintage", k=k, models=[MODEL], colfmt="{name}_{i}_d" + str(k))
        parts.append(df)
        print(f"k={k} rows {len(df)} complete {int(df.notna().all(axis=1).sum())} {time.time() - t0:.0f} s", flush=True)
    V = pd.concat(parts, axis=1)
    V.to_parquet(f"{OUT}/ifs_vint.parquet")
    # the run each (t, k) came from (same rule as s3_weather.fetch run_picker) and when it was published
    ok, ends, cr = pd.DatetimeIndex(R.init), pd.DatetimeIndex(R.end), pd.DatetimeIndex(R.created_at)
    rows = {}
    for k in (1, 2, 3):
        ini, pub = [], []
        for t in V.index:
            c = (ok <= t - pd.Timedelta(hours=24 * k)) & (ends >= t) & (t - ok < pd.Timedelta(hours=24 * (k + 1)))
            if c.any():
                j = np.flatnonzero(c)[np.argmax(ok[c].asi8)]
                ini.append(ok[j]); pub.append(cr[j])
            else:
                ini.append(pd.NaT); pub.append(pd.NaT)
        rows[f"init_d{k}"] = ini; rows[f"pub_d{k}"] = pub
    I = pd.DataFrame(rows, index=V.index)
    I.to_parquet(f"{OUT}/ifs_init.parquet")
    print("assembled", V.shape, f"{time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    if sys.argv[2] == "fetch":
        fetch(float(sys.argv[sys.argv.index("--budget") + 1]) if "--budget" in sys.argv else 18)
    else:
        assemble()
