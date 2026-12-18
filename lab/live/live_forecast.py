"""Live DE day-ahead forecast for delivery day D, issued before D-1 00:00 Europe/Berlin (the midnight issue time, owner
decision 2026-12-07; until then the gate was D-1 12:00 Berlin, still available as --gate noon for replays).

The "gate" below is the issue time: no input published after it may be used, and the forecast must be pushed before it
(docs/RUNBOOK.md). The run starts about 80 minutes before it (scheduled task at ~22:37 Berlin on D-2, watchdog rerun at 23:30).

Steps (all on this machine, ~10-15 min, see docs/LIVE.md):
 1. live_fetch.py: the app's store classes bring SP/live/stores up to date (prices, gas, TSO figures, latest weather
    forecast from api.open-meteo.com with a logged fallback host) and snapshot them to OUT/stores; plus the grid
    previous-runs d1/d2 the matched variant needs, model-run metadata and what energy-charts serves for D.
 2. Checks that abort: DE prices end exactly at D-1 23:45 local; TSO figures complete to D-1 23:45; weather (DE zone
    and grid) covers D.
 3. Three forecasts in parallel, one thread each, on the same snapshot:
      (a) app       - the deployed app's own path (app_run.py: BaseModelCoordinator + RegionPriceManager);
      (b) champion  - the frozen champion: faithful_bt.py --rl-variant base, FAITHFUL_LIVE=1 (strict code path, live
                      inputs, train window [cutoff - 540 d, cutoff]);
      (c) matched   - faithful_bt.py --rl-variant matched, FAITHFUL_LIVE=1 (d2-trained RL boosters on slots whose
                      grid weather would be d2+ under the strict rule; live weather on those slots is younger than d2).
      (d) matchedifs - faithful_bt.py --rl-variant matchedifs (I008, shadow only, from D = 2026-12-03): matched plus ECMWF
                      IFS features in the RL boosters. Its IFS input comes from team/I/ifs_live.py (omvenv), started in
                      the background at the beginning of the run: archive top-up plus the newest IFS run published on the
                      S3 bucket before the fetch time (OUT/ifs_live.parquet/.json). If that step or the run fails, it is
                      logged and the other three are unaffected (own hard stop: gate - 55 min, and at most 22 min after
                      the start of this script, so the scheduled `timeout 1500` is never reached because of it).
      (e) upstream  - COMPARISON only (E-upstream-live, from D = 2026-12-03): the upstream EpexPredictor (commit 9c0c17c,
                      8 stage-1 + DE stage-2 LightGBM, 180 training days, harness gas) run by team/E/upstream_bt.py with
                      FAITHFUL_LIVE=1: the champion's live staging (working-tree faithful_bt.py) handed to upstream's own
                      stores. Launched last, one thread, niced; own hard stop (gate - 55 min, at most 22 min after the
                      start, and at most UPSTREAM_GRACE_S after the other forecasts are done); any failure is logged and
                      the others issue unchanged. Never the team forecast.
 4. CSVs in ct/kWh, 96 (92/100) quarter hours of local day D: forecast_<D>_{app,champion,matched,matchedifs}.csv with the members
    trees, timestral, market and the blend; forecast_<D>_upstream.csv (blend = upstream's forecast, no members);
    forecast_<D>_all.csv with every column (upstream: upstream_blend); team_forecast_<D>.csv = champion,
    or app if champion failed (S's rule of 2026-11-26; matched and the rest are shadows), until 2026-12-07; from then on
    the team forecast is EPEX META's policy (lab/policy/apply.team_forecast, run by policy_run.py; fallbacks inside it:
    history, built-in champion; if it fails: champion, app), and the policy used is written as policy_<D>.json. input_log_<D>.md/.json. SHA256SUMS. Never
    overwrites an issued file (use a new --out to rerun).

usage:  LAB_SP=... $LAB_SP/tsvenv/bin/python lab/live/live_forecast.py --day 2026-11-28
        [--out DIR] [--skip-fetch]  (--skip-fetch: reuse OUT/stores from an earlier fetch, e.g. if Open-Meteo is down)
        [--dry-run]                 (D whose auction is past: output to SP/live/dry/<D>, labelled DRY RUN, not scored)
        [--no-matchedifs]           (skip the IFS step and the matchedifs shadow)
        [--no-upstream]             (skip the upstream comparison forecast)
        [--gate midnight|noon]      (issue time; default midnight = D-1 00:00 Berlin; passed to the harness as FAITHFUL_GATE)
"""
import argparse
import atexit
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))   # lab checkout root
if "LAB_SP" not in os.environ and "SP" in os.environ:   # the fork's variable; the lab reads LAB_SP only
    print("warning: SP is set but LAB_SP is not; the lab ignores SP and uses LAB_SP (default ./scratch)", file=sys.stderr)
SP = os.path.realpath(os.environ.get("LAB_SP", os.path.join(REPO, "scratch")))   # scratch: venvs, stores, outputs (README, LAB_SP)
if SP == REPO or SP.startswith(REPO + os.sep):
    if __name__ == "__main__":   # live outputs never inside the checkout (they hold price stores and logs)
        sys.exit(f"LAB_SP resolves to {SP}, inside the repository {REPO}; point LAB_SP outside the checkout")
if not os.path.exists(f"{SP}/tsvenv/bin/python"):
    sys.exit(f"{SP}/tsvenv/bin/python missing: set LAB_SP to the scratch directory that holds the environments "
             "(lab/setup_env.sh builds them; docs/RUNBOOK.md)")
os.environ["LAB_SP"] = SP
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from labutil import atomic_write, clean_err, kill_group, pid_alive, rel  # noqa: E402
import policy_run  # noqa: E402
FAITHFUL = f"{REPO}/lab/harness/faithful_bt.py"
PY = f"{SP}/tsvenv/bin/python"
OMPY = f"{SP}/omvenv/bin/python"
IFS_LIVE = f"{REPO}/lab/inputs/ifs_live.py"
IFS_BUDGET_S = 300            # the IFS step's own budget (it stops reading files after this; typically ~10 s)
IFS_WAIT_S = 420              # longest wait for the IFS step, counted from its start (it runs alongside the fetch)
MATCHEDIFS_MAX_S = 22 * 60    # matchedifs is killed at the latest this long after the script started (outer timeout 1500 s)
UPSTREAM_BT = f"{REPO}/lab/upstream/upstream_bt.py"
UPSTREAM_MAX_S = 22 * 60      # upstream (comparison) is killed at the latest this long after the script started
UPSTREAM_GRACE_S = 120        # ... and at the latest this long after the other forecasts are done (it never holds the issue longer)
TZ = ZoneInfo("Europe/Berlin")
MEMBERS = ("trees", "timestral", "market", "issued")
RUN_TIMEOUT = 15 * 60
# hard stops before the gate (midnight cycle): the export and the two pushes take about a minute, so the team members
# stop at gate - STOP_TEAM_MIN and the shadows (matched, matchedifs, upstream) at gate - STOP_SHADOW_MIN
STOP_TEAM_MIN = {"midnight": 8, "noon": 10}
STOP_SHADOW_MIN = {"midnight": 15, "noon": 55}


def gate_of(d: date, kind: str = "midnight") -> pd.Timestamp:
    """the issue time in UTC: D-1 00:00 Berlin (midnight) or D-1 12:00 Berlin (noon), DST-aware (= faithful_bt.gate_of)"""
    hour = {"midnight": 0, "noon": 12}[kind]
    return pd.Timestamp(datetime.combine(d - timedelta(days=1), datetime.min.time(), tzinfo=TZ).replace(hour=hour)).tz_convert("UTC")
# value bounds (S review L6): harmonised SDAC limits -500..4000 EUR/MWh = -50..400 ct/kWh; weather plausibility
PRICE_BOUNDS = (-50.0, 400.0)
WEATHER_BOUNDS = {"wind": (0.0, 200.0), "radiation": (0.0, 1400.0), "irradiance": (0.0, 1400.0), "temp": (-50.0, 60.0)}
CHILDREN: list = []           # every child process (own session = own process group), killed on SIGTERM/SIGINT
LOCK = {"fn": None}


def day_index(d: date) -> pd.DatetimeIndex:
    s = pd.Timestamp(datetime(d.year, d.month, d.day, tzinfo=TZ))
    e = pd.Timestamp(datetime.combine(d + timedelta(days=1), datetime.min.time(), tzinfo=TZ))
    return pd.date_range(s, e, freq="15min", inclusive="left").tz_convert("UTC")


def read_store(path):
    df = pd.read_json(path, compression="gzip")
    if pd.api.types.is_integer_dtype(df.index.dtype):
        df.index = pd.to_datetime(df.index, unit="ms", utc=True)
    elif df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    return df.dropna()


def hold_neighbour_prices(d: date, st: str, hold: bool = True) -> dict:
    """neighbour-zone price fallback (coordinator, 2026-12-18, after energy-charts answered 404 for NL's prices of 12-19
    and the champion, both shadows and upstream stopped at the leak check): a zone other than DE whose prices end before
    the cutoff (D-1 23:45 local) but are complete for D-2 gets its missing D-1 quarter hours filled with D-2's price at
    the same local quarter hour, in this run's snapshot `st` only (never in the persistent $LAB_SP/live/stores, so the
    next fetch still asks for the real day). DE is never filled, and a zone that lacks D-2 as well is left as it is
    (the leak check then stops the runs as before). Every other input keeps its strict check. Returns {zone: record}
    for each zone that ended before the cutoff, held or not; an empty dict when all zones were complete."""
    D1, D2 = day_index(d - timedelta(days=1)), day_index(d - timedelta(days=2))
    cutoff = D1[-1]
    out = {}
    for fn in sorted(os.listdir(st)):
        if not (fn.startswith("prices_v3_") and fn.endswith(".json.gz")) or fn == "prices_v3_DE_LU.json.gz":
            continue
        zone, path = fn[len("prices_v3_"):-len(".json.gz")], f"{st}/{fn}"
        raw = pd.read_json(path, compression="gzip")
        s = read_store(path)["price"]
        last = s.index.max()
        if last >= cutoff:
            continue
        rec = {"last_before_utc": str(last), "cutoff_utc": str(cutoff)}
        missing = D1[~D1.isin(s.index)]
        if not hold:
            out[zone] = rec | {"held": False, "reason": "hold disabled (--no-hold-neighbour-prices)"}
            continue
        if not D2.isin(s.index).all():
            out[zone] = rec | {"held": False, "reason": "D-2 incomplete as well: not held"}
            continue
        # D-2 by local wall-clock time; a D-1 slot with no twin on D-2 (the DST days) takes the nearest earlier one
        d2 = pd.Series(s.loc[D2].to_numpy(float), index=D2.tz_convert(TZ).tz_localize(None))
        d2 = d2[~d2.index.duplicated(keep="first")].sort_index()
        want = missing.tz_convert(TZ).tz_localize(None) - pd.Timedelta(days=1)
        vals = d2.reindex(want, method="ffill").bfill().to_numpy(float)
        assert np.isfinite(vals).all() and len(vals) == len(missing)
        if pd.api.types.is_integer_dtype(raw.index.dtype):   # as the app's store reads it: epoch ms or naive UTC
            raw.index = pd.to_datetime(raw.index, unit="ms")
        elif raw.index.tz is not None:
            raw.index = raw.index.tz_convert("UTC").tz_localize(None)
        add = pd.DataFrame({"price": vals}, index=missing.tz_convert("UTC").tz_localize(None)).reindex(columns=raw.columns)
        new = pd.concat([raw[~raw.index.isin(add.index)], add]).sort_index()   # a NaN row of D-1 on disk is replaced
        tmp = f"{path}.tmp.gz"
        new.to_json(tmp, compression="gzip")
        os.replace(tmp, path)
        assert read_store(path)["price"].index.max() == cutoff
        out[zone] = rec | {"held": True, "slots_held": int(len(missing)),
                           "rule": "D-1 slots missing at fetch = D-2 price at the same local quarter hour (snapshot only)"}
    return out


def sha256(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def check_inputs(d, out, tso_through_d2: bool = False) -> dict:
    D = day_index(d)
    cutoff = D[0] - pd.Timedelta(minutes=15)
    st = f"{out}/stores"
    prices = read_store(f"{st}/prices_v3_DE_LU.json.gz")
    gen = read_store(f"{st}/generation_v1_DE_LU.json.gz")
    w = read_store(f"{st}/weather_v2_DE_LU.json.gz")
    g = read_store(f"{st}/gridweather_v1_DE_LU.json.gz")
    gas = read_store(f"{st}/gasprices_the_v1_DE_LU.json.gz")
    Dm1 = day_index(d - timedelta(days=1))
    chk = {
        "cutoff_utc": str(cutoff),
        "DE_price_last": str(prices.index.max()),
        "DE_price_slots_D-1": int(prices.index.isin(Dm1).sum()),
        "DE_price_slots_after_cutoff": int((prices.index > cutoff).sum()),
        "TSO_last_complete": str(gen.index.max()),
        "TSO_slots_D-1": int(gen.index.isin(Dm1).sum()),
        "gas_last_valid": str(gas.index.max()),
        # THE gas day D (indexed at D 00:00 UTC) already served at fetch time? (the champion cuts it, the app keeps it)
        "gas_day_D_present": bool(pd.Timestamp(d.isoformat(), tz="UTC") in gas.index),
        # midnight gate: gas day D-1 must be out before it (THE's preliminary "tomorrow" index; seen 2026-12-07 16:44 UTC
        # for gas day 12-08); the champion's cut keeps it, so its absence is logged as evidence against that rule
        "gas_day_D-1_present": bool(pd.Timestamp((d - timedelta(days=1)).isoformat(), tz="UTC") in gas.index),
        "weather_DE_slots_on_D": int(w.index.isin(D).sum()),
        "weather_DE_last": str(w.index.max()),
        "grid_hours_on_D": int(g.index.isin(D[D.minute == 0]).sum()),
        "grid_last": str(g.index.max()),
    }
    errors = []
    if chk["DE_price_slots_D-1"] != len(Dm1) or prices.loc[:cutoff].index.max() != cutoff:
        errors.append("DE prices for D-1 incomplete")
    if chk["TSO_slots_D-1"] != len(Dm1):
        if tso_through_d2 and gen.index.max() >= Dm1[0] - pd.Timedelta(minutes=15):
            # coordinator-approved fallback only: D-1's TSO wind/solar not published by the run; issue on TSO through D-2
            chk["TSO_fallback"] = "TSO figures for D-1 incomplete at fetch: issued with TSO figures through D-2 23:45 (--tso-through-d2)"
        else:
            errors.append("TSO figures for D-1 incomplete")
    if chk["weather_DE_slots_on_D"] != len(D) or chk["grid_hours_on_D"] != len(D) // 4:
        errors.append("weather does not cover D")
    chk["errors"] = errors
    chk["value_bounds"] = value_bounds(st)
    return chk


def value_bounds(st) -> dict:
    """out-of-range values in the snapshot stores (logged, not fatal): prices outside -50..400 ct/kWh, wind outside
    0..200 km/h, radiation outside 0..1400 W/m2, temperature outside -50..60 C"""
    out = {}
    for fn in sorted(os.listdir(st)):
        if not fn.endswith(".json.gz") or not fn.startswith(("prices_", "weather_", "gridweather_")):
            continue
        try:
            df = read_store(f"{st}/{fn}")
        except Exception as e:  # noqa: BLE001 - a report only
            out[fn] = f"not read: {clean_err(e, 120, SP)}"
            continue
        for c in df.columns:
            var = c.split("_")[0]
            lo, hi = PRICE_BOUNDS if fn.startswith("prices_") else WEATHER_BOUNDS.get(var, (None, None))
            if lo is None:
                continue
            v = pd.to_numeric(df[c], errors="coerce")
            bad = v[(v < lo) | (v > hi)]
            if len(bad):
                out.setdefault(fn, {})[c] = {"n": int(len(bad)), "min": float(v.min()), "max": float(v.max()),
                                             "last_bad_utc": str(bad.index.max())}
    return out


def in_bounds(df) -> bool:
    """a forecast outside the auction limits is not usable (the run counts as failed; fallback as for failures)"""
    x = df.to_numpy(float)
    return bool(np.isfinite(x).all() and (x >= PRICE_BOUNDS[0]).all() and (x <= PRICE_BOUNDS[1]).all())


ZONE_FILES = {"DE_LU": "DE", "AT": "AT", "BE": "BE", "FR": "FR", "NL": "NL", "SE_4": "SE4", "DK_1": "DK1", "DK_2": "DK2"}


def emergency_weather(d, out, only=None) -> dict:
    """Fill each weather store of the snapshot from its last row to the end of D+2 with the newest local previous-runs
    file (this run's grid_prev_live first for the grid, else SP/fresh_data), preferring d1, then d2, then d3, hourly
    interpolated to 15 min for the zones (radiation shifted as in faithful_bt). Only the snapshot is changed."""
    st, filled = f"{out}/stores", {}
    end = day_index(d + timedelta(days=2))[-1]
    for zone, f in list(ZONE_FILES.items()) + [("GRID", None)]:
        key = f or "GRID"            # the fetch log's store names
        if only is not None and key not in only:
            continue
        fn = f"{st}/gridweather_v1_DE_LU.json.gz" if zone == "GRID" else f"{st}/weather_v2_{zone}.json.gz"
        w = read_store(fn)
        if zone == "GRID":
            srcs = [x for x in (f"{out}/grid_prev_live.parquet", f"{SP}/fresh_data/grid_prev.parquet") if os.path.exists(x)]
            names = {"w120": "wind", "sw": "radiation", "t2": "temp"}
            ren = lambda c: f"{names[c.split('_')[0]]}_{c.split('_')[1]}"   # noqa: E731
        else:
            srcs = [x for x in (f"{SP}/fresh_data/prev_{f}.parquet",) if os.path.exists(x)]
            ren = lambda c: c.rsplit("_", 1)[0]   # noqa: E731
        h = None
        for src in srcs:
            p = pd.read_parquet(src)
            for k in (1, 2, 3):
                part = p[[c for c in p.columns if c.endswith(f"_d{k}") and (zone != "GRID" or c.split("_")[0] in ("w120", "sw", "t2"))]].rename(columns=ren)
                part = part.reindex(columns=list(w.columns)).astype(float)
                h = part if h is None else h.combine_first(part)
        if h is None:   # no local previous-runs file (fresh container): nothing to fill from
            continue
        step = "1h" if zone == "GRID" else "15min"
        idx = pd.date_range(w.index.max() + pd.Timedelta(step), end, freq=step)
        if len(idx) == 0:
            continue
        hh = h.loc[w.index.max() - pd.Timedelta(hours=3):end + pd.Timedelta(hours=3)]
        if zone != "GRID":
            cols = {}
            for c in hh.columns:
                sc = hh[c].dropna()
                if c.startswith("irradiance_"):
                    sc.index = sc.index - pd.Timedelta(minutes=22.5)
                cols[c] = sc.reindex(sc.index.union(idx)).interpolate("time", limit_area="inside").reindex(idx)
            add = pd.DataFrame(cols, index=idx).ffill(limit=4)
        else:
            add = hh.reindex(idx)
        add = add.dropna()
        if len(add):
            pd.concat([w, add]).to_json(fn, compression="gzip")
            filled[key] = f"{len(add)} rows to {add.index.max()} from {', '.join(os.path.basename(x) for x in srcs)} (d1>d2>d3)"
    return filled


def launch(name, cmd, env, logf):
    """a child in its own session, so that it and everything it starts can be killed as one process group"""
    p = subprocess.Popen(cmd, env=env, stdout=open(logf, "w"), stderr=subprocess.STDOUT, cwd=HERE, start_new_session=True)
    CHILDREN.append(p)
    return p


def take_lock(out):
    """one run per output directory: the lock holds the PID; a lock whose PID is dead is stale and is taken over"""
    fn = f"{out}/.lock"
    for _ in range(2):
        try:
            fd = os.open(fn, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            os.write(fd, f"{os.getpid()}\n".encode())
            os.close(fd)
            LOCK["fn"] = fn
            atexit.register(release_lock)   # released on a normal exit or sys.exit; signals: see on_signal
            return
        except FileExistsError:
            try:
                pid = int(open(fn).read().split()[0])
            except (OSError, ValueError, IndexError):
                pid = None
            if pid is None:
                sys.exit(f"{fn} exists without a PID (older run?): check that no run is working on {out}, then delete it")
            if pid_alive(pid):
                sys.exit(f"{fn} is held by PID {pid}, which is alive: another run is working on this directory")
            print(f"stale lock {fn} (PID {pid} is dead): taken over", file=sys.stderr, flush=True)
            os.remove(fn)
    sys.exit(f"could not take {fn}")


def release_lock():
    fn = LOCK["fn"]
    try:
        if fn and int(open(fn).read().split()[0]) == os.getpid():
            os.remove(fn)
    except (OSError, ValueError, IndexError):
        pass


def on_signal(signum, frame):  # noqa: ARG001
    """SIGTERM (e.g. `timeout 1500`) or SIGINT: kill every child's process group, release the lock, exit"""
    for p in CHILDREN:
        if p.poll() is None:   # a reaped child's PID (and group id) may already be reused
            kill_group(p, grace=2.0)
    release_lock()
    print(f"stopped by signal {signum}; children killed, lock released", file=sys.stderr, flush=True)
    os._exit(128 + signum)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", required=True)
    ap.add_argument("--out")
    ap.add_argument("--skip-fetch", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--threads", type=int, default=1, help="torch/OMP threads per forecast process (4 processes)")
    ap.add_argument("--no-matchedifs", action="store_true", help="skip the IFS step and the matchedifs shadow")
    ap.add_argument("--no-upstream", action="store_true", help="skip the upstream (9c0c17c) comparison forecast")
    ap.add_argument("--deadline", help="UTC time (YYYY-MM-DDTHH:MM) at which unfinished forecasts are killed; default "
                                       "gate - 8 min (team members) and gate - 15 min (shadows); dry run: fetch end + 15 min")
    ap.add_argument("--tso-through-d2", action="store_true",
                    help="FALLBACK (coordinator's decision per night): issue even if D-1's TSO figures are not yet published")
    ap.add_argument("--no-hold-neighbour-prices", action="store_true",
                    help="do not fill a neighbour zone's missing D-1 prices with its D-2 prices (default: fill and label)")
    ap.add_argument("--gate", choices=("midnight", "noon"), default="midnight",
                    help="issue time: midnight = D-1 00:00 Berlin (default), noon = D-1 12:00 Berlin (the old gate, replays)")

    a = ap.parse_args()
    d = date.fromisoformat(a.day)
    out = a.out or (f"{SP}/live/dry/{d}" if a.dry_run else f"{SP}/live/{d}")
    os.makedirs(out, exist_ok=True)
    if os.path.exists(f"{out}/SHA256SUMS"):
        sys.exit(f"{out} already holds an issued forecast (SHA256SUMS); use a new --out")
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    take_lock(out)   # one run per output directory at a time (an armed waiter and a manual run cannot collide)
    t0 = time.time()
    started = datetime.now(timezone.utc)
    gate = gate_of(d, a.gate)
    os.environ["FAITHFUL_GATE"] = a.gate   # every child (harness, upstream) stages at the same issue time
    print(f"[{started:%H:%M:%S}Z] live forecast for D={d}, gate ({a.gate}) {gate} UTC, out {out}", flush=True)
    if not a.dry_run and started > gate.to_pydatetime():
        print("WARNING: started after the gate - this is not a valid live forecast", flush=True)
    elif not a.dry_run and gate.to_pydatetime() - started > timedelta(hours=3):
        print(f"WARNING: started {(gate.to_pydatetime() - started) / timedelta(hours=1):.1f} h before the gate: check --day "
              f"(D = Berlin date at the gate + 1)", flush=True)

    # 0) IFS for the matchedifs shadow, in the background (S3 bucket, not Open-Meteo's API); never stops the run.
    #    asof = the fetch time: now, or with --skip-fetch the fetch start recorded in the snapshot's fetch_log.json
    ifs = {"enabled": not a.no_matchedifs}
    ifs_proc = None
    if not a.no_matchedifs:
        try:
            asof = (json.load(open(f"{out}/fetch_log.json"))["fetch_start_utc"] if a.skip_fetch
                    else started.isoformat(timespec="seconds"))
            ifs |= {"asof_utc": str(asof), "started_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            for f in ("ifs_live.json", "ifs_live.parquet"):
                if os.path.exists(f"{out}/{f}"):
                    os.remove(f"{out}/{f}")
            ifs_proc = launch("ifs", [OMPY, "-I", IFS_LIVE, SP, "live", "--day", str(d), "--out", out, "--asof", str(asof),
                                      "--budget-s", str(IFS_BUDGET_S)], dict(os.environ, LAB_SP=SP), f"{out}/ifs.log")
            t_ifs = time.time()
        except Exception as e:  # noqa: BLE001
            ifs["error"] = f"IFS step not started: {clean_err(e, 250, SP)}"
            print(f"matchedifs: {ifs['error']}", flush=True)

    # 1) fetch
    if not a.skip_fetch:
        r = launch("fetch", [PY, f"{HERE}/live_fetch.py", "--day", str(d), "--outdir", out], dict(os.environ, LAB_SP=SP),
                   f"{out}/fetch.log")
        try:
            r.wait(timeout=RUN_TIMEOUT)
        except subprocess.TimeoutExpired:
            kill_group(r, grace=5.0)   # live_fetch kills its s3_weather child on SIGTERM
            sys.exit(f"fetch killed after {RUN_TIMEOUT}s, see {out}/fetch.log; rerun, or --skip-fetch on an earlier snapshot")
        if r.returncode != 0:
            sys.exit(f"fetch failed (exit {r.returncode}), see {out}/fetch.log; rerun, or --skip-fetch on an earlier snapshot")
    t_fetch = time.time()
    flog = json.load(open(f"{out}/fetch_log.json"))
    print(f"[{datetime.now(timezone.utc):%H:%M:%S}Z] fetch done in {t_fetch - t0:.0f}s; weather sources: "
          + ", ".join(f"{k}={v.get('source')}" for k, v in flog["weather"].items()), flush=True)

    # 2) checks; first the neighbour-zone price fallback on the snapshot (DE and every other input stay strict)
    hold_rec = f"{out}/neighbour_price_hold.json"   # a --skip-fetch rerun on a snapshot filled earlier keeps the label
    if not a.skip_fetch and os.path.exists(hold_rec):
        os.remove(hold_rec)   # a fresh fetch replaced the snapshot: an earlier night's hold label no longer applies
    held = hold_neighbour_prices(d, f"{out}/stores", hold=not a.no_hold_neighbour_prices)
    if held:
        atomic_write(hold_rec, json.dumps(held, indent=1))
    elif os.path.exists(hold_rec):
        held = json.load(open(hold_rec))
    if held:
        print(f"neighbour-zone prices short of the cutoff: {json.dumps(held)}", flush=True)
    chk = check_inputs(d, out, a.tso_through_d2)
    D_last = day_index(d)[-1]
    short = {k for k, v in flog["weather"].items() if "last" in v and pd.Timestamp(v["last"]) < D_last}
    if chk["errors"] == ["weather does not cover D"]:
        short |= {"DE", "GRID"}
    if short and not (set(chk["errors"]) - {"weather does not cover D"}):
        # every Open-Meteo host failed for these stores and no earlier fetch covers D: issue on the newest locally held
        # previous-runs forecasts rather than withhold the forecast (S, 2026-11-26), labelled in every header
        print(f"weather short of D for {sorted(short)}: emergency fill", flush=True)
        filled = emergency_weather(d, out, short)
        flog.setdefault("emergency_weather", filled)
        for k, v in filled.items():
            flog["weather"].setdefault(k, {})["source"] = f"EMERGENCY fill: {v}"
        atomic_write(f"{out}/fetch_log.json", json.dumps(flog, indent=1, default=str))
        chk = check_inputs(d, out, a.tso_through_d2)
        chk["emergency_weather"] = filled
    if held:
        chk["neighbour_price_hold"] = held
    print(json.dumps(chk, indent=1), flush=True)
    if chk["errors"]:
        sys.exit("ABORT: " + "; ".join(chk["errors"]))

    # 3) forecasts in parallel
    env = dict(os.environ, LAB_SP=SP, FAITHFUL_LIVE="1", FAITHFUL_LIVE_DIR=out, OMP_NUM_THREADS=str(a.threads))
    th = ["--torch-threads", str(a.threads)]
    jobs = {"app": launch("app", [PY, f"{HERE}/app_run.py", "--day", str(d), "--stores", f"{out}/stores", "--out", f"{out}/runs"] + th,
                          dict(os.environ, LAB_SP=SP, OMP_NUM_THREADS=str(a.threads)), f"{out}/run_app.log"),
            "champion": launch("champion", [PY, FAITHFUL, "--days", str(d), "--rl-variant", "base", "--out", f"{out}/runs/champion"] + th,
                               env, f"{out}/run_champion.log")}
    # matched needs genuine 2-day-old grid forecasts up to the cutoff: valid time - 48 h <= fetch time of the file
    cutoff = day_index(d)[0] - pd.Timedelta(minutes=15)
    need = cutoff + pd.Timedelta(hours=1) - pd.Timedelta(hours=48)
    if "error" not in flog.get("grid_prev_live", {"error": 1}):
        grid_src, grid_fetch = "grid_prev_live (this run)", pd.Timestamp(flog["grid_prev_live"]["fetched_utc"])
    else:
        fn = f"{SP}/fresh_data/grid_prev.parquet"
        if os.path.exists(fn):
            grid_src, grid_fetch = f"{rel(fn, SP)} (earlier fetch)", pd.Timestamp(os.path.getmtime(fn), unit="s", tz="UTC")
        else:   # no grid previous-runs file at all (fresh container, S3 read failed): the matched shadows cannot run
            grid_src, grid_fetch = f"none ({flog.get('grid_prev_live', {}).get('s3_error', 'grid_prev_live failed')})"[:300], pd.Timestamp(0, tz="UTC")
    grid_ok = need <= grid_fetch
    chk["matched_d2_source"] = {"source": grid_src, "fetched_utc": str(grid_fetch), "needs_issue_by": str(need), "ok": bool(grid_ok)}
    print(f"matched d2 history: {chk['matched_d2_source']}", flush=True)
    if grid_ok:
        jobs["matched"] = launch("matched", [PY, FAITHFUL, "--days", str(d), "--rl-variant", "matched", "--out", f"{out}/runs/matched"] + th,
                                 env, f"{out}/run_matched.log")
    # matchedifs (shadow): after the other three are running; only on a valid IFS frame and genuine d2 grid history
    if ifs_proc is not None:
        try:
            try:
                ifs_proc.wait(timeout=max(1, t_ifs + IFS_WAIT_S - time.time()))
            except subprocess.TimeoutExpired:
                kill_group(ifs_proc)
            ifs["exit"] = ifs_proc.returncode
            ifs["secs"] = round(time.time() - t_ifs, 1)
            meta = json.load(open(f"{out}/ifs_live.json")) if os.path.exists(f"{out}/ifs_live.json") else {}
            ifs |= {k: meta.get(k) for k in ("ok", "run_on_D", "runs_used", "D_hours_complete", "archive")}
            if meta.get("ok") is True and os.path.exists(f"{out}/ifs_live.parquet") and grid_ok:
                # niced: on 4 cores the fourth process slows the other three (dry run 12-02: champion 285 -> 403 s)
                jobs["matchedifs"] = launch("matchedifs", ["nice", "-n", "10", PY, FAITHFUL, "--days", str(d), "--rl-variant", "matchedifs",
                                                           "--out", f"{out}/runs/matchedifs"] + th, env, f"{out}/run_matchedifs.log")
            else:
                ifs["skipped"] = "no valid IFS frame" if grid_ok else "d2 grid history not genuine (as matched)"
        except Exception as e:  # noqa: BLE001
            ifs["error"] = clean_err(e, 300, SP)
    chk["matchedifs_ifs"] = ifs
    # upstream (comparison only, E-upstream-live): launched last, one thread, niced; never stops the others
    up = {"enabled": not a.no_upstream}
    up_proc = None
    if not a.no_upstream:
        try:
            up_env = dict(env, OMP_NUM_THREADS="1", UPSTREAM_GAS="harness", PYTHONDONTWRITEBYTECODE="1")
            up_proc = launch("upstream", ["nice", "-n", "19", PY, "-B", UPSTREAM_BT, "--days", str(d), "--out", f"{out}/runs/upstream"],
                             up_env, f"{out}/run_upstream.log")
            up["started_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        except Exception as e:  # noqa: BLE001
            up["error"] = f"not started: {clean_err(e, 280, SP)}"
            print(f"upstream: {up['error']}", flush=True)
    if ifs.get("enabled"):
        print(f"matchedifs IFS: exit {ifs.get('exit')}, ok {ifs.get('ok')}, run on D {ifs.get('run_on_D')}, "
              f"{'launched' if 'matchedifs' in jobs else 'NOT launched: ' + str(ifs.get('skipped') or ifs.get('error'))}", flush=True)
    secs = {}
    # hard stops: shadows (matched, matchedifs) at gate - STOP_SHADOW_MIN, app and champion at gate - STOP_TEAM_MIN, so
    # a late start still issues before the gate; --deadline overrides all; dry run: 15 min
    if a.deadline:
        stops = dict.fromkeys(jobs, pd.Timestamp(a.deadline, tz="UTC").timestamp())
    elif a.dry_run:
        stops = dict.fromkeys(jobs, time.time() + RUN_TIMEOUT)
    else:
        stops = {n: (gate - pd.Timedelta(minutes=STOP_SHADOW_MIN[a.gate] if n in ("matched", "matchedifs") else STOP_TEAM_MIN[a.gate])).timestamp()
                 for n in jobs}
    if "matchedifs" in stops:   # never the reason the run outlives the scheduled `timeout 1500`
        stops["matchedifs"] = min(stops["matchedifs"], t0 + MATCHEDIFS_MAX_S)
    if up_proc is not None:     # as the shadows (gate - STOP_SHADOW_MIN / --deadline / dry run 15 min), capped like matchedifs
        if a.deadline:
            up_stop = pd.Timestamp(a.deadline, tz="UTC").timestamp()
        elif a.dry_run:
            up_stop = time.time() + RUN_TIMEOUT
        else:
            up_stop = (gate - pd.Timedelta(minutes=STOP_SHADOW_MIN[a.gate])).timestamp()
        up_stop = min(up_stop, t0 + UPSTREAM_MAX_S)
    print("hard stops: " + ", ".join(f"{n} {pd.Timestamp(t, unit='s', tz='UTC'):%H:%M:%S}Z" for n, t in stops.items())
          + (f", upstream {pd.Timestamp(up_stop, unit='s', tz='UTC'):%H:%M:%S}Z (or others done + {UPSTREAM_GRACE_S}s)" if up_proc is not None else ""),
          flush=True)
    for name, p in sorted(jobs.items(), key=lambda kv: stops[kv[0]]):
        try:
            p.wait(timeout=max(1, stops[name] - time.time()))
        except subprocess.TimeoutExpired:
            kill_group(p)
        secs[name] = round(time.time() - t_fetch, 1)
        print(f"[{datetime.now(timezone.utc):%H:%M:%S}Z] {name} exit {p.returncode} after {secs[name]}s", flush=True)
    if up_proc is not None:
        try:
            killed = False
            try:
                up_proc.wait(timeout=max(1, min(up_stop, time.time() + UPSTREAM_GRACE_S) - time.time()))
            except subprocess.TimeoutExpired:
                kill_group(up_proc)
                killed = True
            up |= {"exit": up_proc.returncode, "killed_at_hard_stop": killed}
            if killed or up_proc.returncode != 0:
                lines = [ln.strip() for ln in open(f"{out}/run_upstream.log", errors="replace") if ln.strip()] or [""]
                why = next((ln for ln in reversed(lines) if "FAILED" in ln or "Error" in ln), lines[-1])   # the cause, not "done in"
                up["error"] = clean_err("killed at its hard stop" if killed else f"exit {up_proc.returncode}: {why}", 300, SP)
            # its own finish time (the npz written), not when the wait above reaped it
            ufn = f"{out}/runs/upstream/{d}.npz"
            secs["upstream"] = round((os.path.getmtime(ufn) if os.path.exists(ufn) else time.time()) - t_fetch, 1)
            print(f"[{datetime.now(timezone.utc):%H:%M:%S}Z] upstream exit {up_proc.returncode}{' (killed at its hard stop)' if killed else ''}", flush=True)
        except Exception as e:  # noqa: BLE001
            up["error"] = clean_err(e, 300, SP)

    # 4) assemble
    D = day_index(d)
    files = {"app": f"{out}/runs/app_{d}.npz", "champion": f"{out}/runs/champion/{d}.npz", "matched": f"{out}/runs/matched/{d}.npz",
             "matchedifs": f"{out}/runs/matchedifs/{d}.npz"}
    base = pd.DataFrame({"time_utc": D.strftime("%Y-%m-%dT%H:%MZ"), "time_local": D.tz_convert(TZ).strftime("%Y-%m-%dT%H:%M%z")})
    allcols, ok, metas, frames = base.copy(), {}, {}, {}
    for name, fn in files.items():
        if not os.path.exists(fn):
            ok[name] = False
            continue
        try:
            z = np.load(fn, allow_pickle=False)
            assert np.array_equal(z["idx"], D.asi8), f"{name}: index mismatch"
            df = base.copy()
            for m in MEMBERS:
                df[m if m != "issued" else "blend"] = np.round(z[m], 4)
            ok[name] = in_bounds(df[["trees", "timestral", "market", "blend"]])   # finite and within -50..400 ct/kWh
            if not ok[name]:
                print(f"{name}: forecast not finite or outside {PRICE_BOUNDS} ct/kWh: not usable", flush=True)
            metas[name] = json.loads(str(z["meta"]))
            frames[name] = df
            for c in ("trees", "timestral", "market", "blend"):
                allcols[f"{name}_{c}"] = df[c]
            # residual load (GW) as the price trees read it, and per model set (to score against tomorrow's TSO figures)
            if "rl_trees" in z.files:
                allcols[f"{name}_rl_trees_GW"] = np.round(z["rl_trees"], 4)
                allcols[f"{name}_rl_mixed_GW"] = np.round(z["rl_mixed"], 4)
                for k in ("base", "matched", "ifsapp"):
                    for t in ("tso_wind", "tso_solar", "tso_load"):
                        if f"rlc_{k}_{t}" in z.files and np.isfinite(z[f"rlc_{k}_{t}"]).any():
                            allcols[f"{name}_rl_{k}_{t}_GW"] = np.round(z[f"rlc_{k}_{t}"], 4)
                if name in ("matched", "matchedifs"):
                    allcols[f"{name}_uses_d2_boosters"] = z["rlc_use_matched"].astype(int)
        except Exception as e:  # noqa: BLE001 - only the matchedifs shadow may fail here without stopping the issue
            if name != "matchedifs":
                raise
            print(f"matchedifs output not usable: {clean_err(e, 300, SP)}", flush=True)
            ok[name] = False
            frames.pop(name, None)
            metas.pop(name, None)
            allcols = allcols[[c for c in allcols.columns if not c.startswith("matchedifs_")]]
    # upstream (comparison only): its own guarded block; a failure here never touches the four above
    if up.get("enabled"):
        try:
            if up_proc is None:
                raise RuntimeError(up.get("error", "not started"))
            z = np.load(f"{out}/runs/upstream/{d}.npz", allow_pickle=False)
            assert np.array_equal(z["idx"], D.asi8), "upstream: index mismatch"
            um = json.loads(str(z["meta"]))
            assert um.get("mode") == "live" and um.get("cutoff") == str(D[0] - pd.Timedelta(minutes=15)), "upstream: not a live run for D"
            fc = np.asarray(z["upstream"], dtype=float)
            assert in_bounds(pd.DataFrame({"u": fc})), f"upstream: forecast not finite or outside {PRICE_BOUNDS} ct/kWh"
            udf = base.copy()
            udf["blend"] = np.round(fc, 4)
            allcols["upstream_blend"] = udf["blend"]
            frames["upstream"] = udf
            metas["upstream"] = um
            ok["upstream"] = True
            up |= {"secs_own": um.get("secs"), "train_first": um.get("train_first"), "train_last": um.get("train_last"),
                   "n_features": um.get("n_features")}
            # requirement: same staging as the champion's live run (gate, cutoff, weather staging statistics)
            if "champion" in metas:
                cm = metas["champion"]
                up["staging_equal_champion"] = bool(all(cm.get(k) == json.loads(json.dumps(um.get(k), default=str)) for k in ("gate", "cutoff", "weather")))
        except Exception as e:  # noqa: BLE001
            ok["upstream"] = False
            frames.pop("upstream", None)
            metas.pop("upstream", None)
            up.setdefault("error", clean_err(f"output not usable: {clean_err(e, 280, SP)}", 300, SP))
            print(f"upstream: {up['error']}", flush=True)
    chk["upstream"] = up
    if not any(ok.get(n) for n in ("champion", "app")):
        sys.exit("ABORT: neither champion nor app succeeded; see run_*.log")
    wsrc = "; ".join(f"{k} {v.get('source')} fetched {v.get('weather_fetched_utc', v.get('fetched_utc'))}" for k, v in flog["weather"].items())
    label = "DRY RUN (auction already held; not scored)" if a.dry_run else "LIVE"
    roles = {"champion": "TEAM FORECAST candidate: frozen champion config (faithful harness, rl base) on live inputs",
             "app": "deployed app path (app_run.py), the user's baseline",
             "matched": "SHADOW only: rl matched on live weather (no backtest of this configuration); not the team forecast",
             "matchedifs": "SHADOW only: rl matched + ECMWF IFS features (latest IFS run at fetch time; I008); not the team forecast",
             "upstream": "COMPARISON only: upstream EpexPredictor 9c0c17c (8 stage-1 + DE stage-2 LightGBM, 180 training days, harness gas) "
                         "on the champion's live staging (E-upstream-live); blend = upstream's forecast, no members; not the team forecast"}

    def header(role):
        return (f"# DE day-ahead forecast for {d} ({label}), ct/kWh, 96 local quarter hours; {role}\n"
                f"# issued {datetime.now(timezone.utc).isoformat(timespec='seconds')} UTC, gate {gate} UTC\n"
                + (f"# neighbour-zone prices HELD (D-1 = D-2, same local quarter hour): {', '.join(z for z, v in held.items() if v['held'])}\n"
                   if any(v["held"] for v in held.values()) else "")
                + f"# weather per store (source: s3 = Open-Meteo open-data bucket, the standing source since 2026-12-07; primary = api.open-meteo.com, fallback = previous-runs-api same request, stored = earlier fetch): {wsrc}\n")

    for name, df in frames.items():
        atomic_write(f"{out}/forecast_{d}_{name}.csv", header(roles[name]) + df.to_csv(index=False))
    atomic_write(f"{out}/forecast_{d}_all.csv",
                 header("all members of app / champion / matched(shadow) / matchedifs(shadow, if it ran), upstream_blend (comparison, if it ran), "
                        "plus residual load in GW") + allcols.to_csv(index=False))
    # team forecast (2026-12-07): EPEX META's policy code on the _all.csv just written (lab/policy/apply.team_forecast in a
    # time-limited process; inside it: active -> history -> built-in champion policy, per-window component fallbacks); if
    # that process fails, the frozen champion, else the app. Every fallback is logged.
    team, team_df, prec = policy_run.team_forecast(d, out, frames, ok, day_index(d), REPO, PY, PRICE_BOUNDS)
    print(f"team forecast: {team} ({policy_run.fallback_note(prec)})", flush=True)
    atomic_write(f"{out}/team_forecast_{d}.csv",
                 header(f"TEAM FORECAST = {team}; {policy_run.fallback_note(prec)}"
                        + (" (champion failed or missed the deadline)" if team == "app" else ""))
                 + team_df.to_csv(index=False))
    policy_run.write_record(out, d, prec)

    # input log
    log = {"label": label,
           "day": str(d), "gate_utc": str(gate), "started_utc": started.isoformat(timespec="seconds"),
           "finished_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "runtime_s": {"fetch": round(t_fetch - t0, 1), **secs, "total": round(time.time() - t0, 1)},
           "runs_ok": ok, "inputs_held": {f"prices_{z}": v["held"] for z, v in held.items()}, "team_forecast_source": team, "gate_kind": a.gate,
           "policy": {k: prec.get(k) for k in ("source", "policy_id", "policy_sha256", "provenance", "weights_used", "fallbacks",
                                               "members_from")}, "checks": chk,
           "fetch": {k: v for k, v in flog.items() if k != "requests"}, "n_requests": len(flog.get("requests", [])),
           "hosts": sorted({r["host"] for r in flog.get("requests", [])}),
           "run_meta": {n: {k: m.get(k) for k in ("secs", "weather", "train_last_DE", "train_rows_stage1_DE", "rl_extra",
                                                  "rows_beyond_cutoff_dropped", "last_known_price", "blend_is_mean_of_thirds")} for n, m in metas.items()}}
    atomic_write(f"{out}/input_log_{d}.json", json.dumps(log, indent=1, default=str))
    pub = flog.get("published_on_D", {})
    md = [f"# Input log, DE day-ahead forecast for {d} ({log['label']})", "",
          f"- gate {gate} UTC; run {log['started_utc']} -> {log['finished_utc']} UTC; runtime {log['runtime_s']}",
          f"- forecasts ok: {ok}; team forecast = {team}",
          f"- policy: {policy_run.fallback_note(prec)}",
          f"- DE prices: last {chk['DE_price_last']} UTC (fetched {flog['prices'].get('DE', {}).get('fetched_utc')})",
          *([f"- **neighbour-zone prices short of the cutoff at fetch:** " + "; ".join(
              f"{z} last {v['last_before_utc']} UTC, " + (f"HELD: {v['slots_held']} D-1 quarter hours = D-2 at the same local time (snapshot only)"
                                                          if v["held"] else f"not held ({v['reason']})")
              for z, v in held.items())] if held else []),
          f"- TSO wind/solar/load (complete rows): last {chk['TSO_last_complete']} UTC (fetched {flog.get('generation', {}).get('fetched_utc')})",
          f"- energy-charts serving for D at fetch: " + ", ".join(f"{k} {v.get('slots_on_D')} slots ({v.get('fetched_utc')})" for k, v in pub.items()),
          f"- gas (THE, DE store): gas day D-1 present at fetch: {chk['gas_day_D-1_present']}; gas day D present: {chk['gas_day_D_present']} (champion cuts it, app keeps it); last valid {chk['gas_last_valid']} UTC (fetched {flog['gas'].get('DE', {}).get('fetched_utc')})",
          "- weather (store: source, hosts, last valid, fetched):"]
    md += [f"  - {k}: this run {v.get('source')} via {v.get('hosts')}; forecast in use fetched {v.get('weather_fetched_utc', v.get('fetched_utc'))} "
           f"({v.get('weather_source', v.get('source'))}); last valid {v.get('last')}" for k, v in flog["weather"].items()]
    md += [f"- weather source flag: {flog.get('weather_source_flag')} (owner decision 2026-12-07: S3 for every member, every night)"]
    md += ["- Open-Meteo model runs at fetch start (init / available, UTC):"]
    md += [f"  - {m}: {v.get('last_run_initialisation_time')} / {v.get('last_run_availability_time')}" for m, v in flog["openmeteo_model_runs_at_start"].items()]
    md += [f"- grid previous-runs (matched): {flog.get('grid_prev_live')}"]
    try:
        md += [f"- ECMWF IFS (matchedifs): run on D {ifs.get('run_on_D')}, asof (fetch time) {ifs.get('asof_utc')}, step exit "
               f"{ifs.get('exit')} in {ifs.get('secs')} s, archive {ifs.get('archive')}"
               + (f"; NOT run: {ifs.get('skipped') or ifs.get('error')}" if "matchedifs" not in jobs and ifs.get("enabled") else "")]
    except Exception as e:  # noqa: BLE001
        md += [f"- ECMWF IFS (matchedifs): log line failed {clean_err(e, 200, SP)}"]
    if up.get("enabled"):
        md += [f"- upstream 9c0c17c (comparison): ok {ok.get('upstream')}, exit {up.get('exit')}, own secs {up.get('secs_own')}, "
               f"train {up.get('train_first')} .. {up.get('train_last')}, {up.get('n_features')} features, staging == champion "
               f"{up.get('staging_equal_champion')}" + (f"; FAILED: {up.get('error')}" if not ok.get("upstream") else "")]
    else:
        md += ["- upstream 9c0c17c (comparison): switched off (--no-upstream)"]
    atomic_write(f"{out}/input_log_{d}.md", "\n".join(md) + "\n")
    names = [f for f in sorted(os.listdir(out)) if f.endswith(".csv") or f.startswith(("input_log_", "policy_"))]
    sums = {f: sha256(f"{out}/{f}") for f in names}
    atomic_write(f"{out}/SHA256SUMS", "".join(f"{h}  {f}\n" for f, h in sums.items()))
    print(f"\n{log['label']} D={d}: team forecast = {team} ({out}/team_forecast_{d}.csv)")
    for f, h in sums.items():
        print(f"SHA-256 {h}  {f}")
    print(f"total runtime {time.time() - t0:.0f}s")
    # text note for the repo (no data): hashes, paths relative to $LAB_SP, input log
    note_dir = f"{REPO}/docs/live"
    os.makedirs(note_dir, exist_ok=True)
    note = f"{note_dir}/{'dry_' if a.dry_run else ''}{d}.md"
    if os.path.exists(note):   # never overwrite a record note: write next to it and say so
        k = 2
        while os.path.exists(f"{note[:-3]}_{k}.md"):
            k += 1
        print(f"note {note} exists; not overwritten, writing {note[:-3]}_{k}.md instead", file=sys.stderr)
        note = f"{note[:-3]}_{k}.md"
    ro = rel(out, SP)
    tso_label = ("" if "TSO_fallback" not in chk else
                 f"**TSO wind/solar through D-2 23:45 only: late publication.** D-1's TSO day-ahead figures were not complete "
                 f"on energy-charts at the fetch ({flog.get('fetch_start_utc')} .. {flog.get('fetch_end_utc')} UTC); every run "
                 f"used the TSO figures through D-2 23:45, and they are not patched in later.\n\n")
    held_z = sorted(z for z, v in held.items() if v["held"])
    hold_label = ("" if not held_z else
                  f"**Neighbour-zone prices held: {', '.join(held_z)}.** Their D-1 prices were not served at the fetch; every run "
                  f"used D-2's prices at the same local quarter hour in their place (snapshot only; DE prices complete).\n\n")
    atomic_write(note, f"# {label}: DE day-ahead forecast for {d}\n\n{tso_label}{hold_label}Team forecast: **{team}** "
                       f"(`{ro}/team_forecast_{d}.csv`). Runs ok: {ok}. Runtime (s): {log['runtime_s']}.\n\n"
                       "Files (in the scratch directory, not in the repo; the data repository holds copies) and SHA-256:\n\n"
                       + "".join(f"- `{h}`  `{ro}/{fn}`\n" for fn, h in sums.items())
                       + "\n" + open(f"{out}/input_log_{d}.md").read().split("\n", 1)[1])
    print(f"note: {note}")


if __name__ == "__main__":
    main()
