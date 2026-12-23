"""Live-like store snapshot for delivery day D, rebuilt from gate-available data only (CF-PANEL, 2026-12-23).

The headline panel stages weather after the gate with whole-day previous-runs vintages (faithful_bt.py, strict rule),
which on D means runs initialised at least 48 h before each valid time. The live run instead reads the newest run that
was published before its fetch. This script rebuilds what a live fetch at the gate would have seen, so that the
harness can be run on its live path (FAITHFUL_LIVE=1, the code path of the nightly run):
  OUT/stores/   prices, gas, TSO figures: links to $LAB_SP/live_data (the harness cuts them at D-1 23:45 local);
                weather_v2_<zone>, gridweather_v1_DE_LU: the archive (live_data) before the gate, then from the gate to
                D+3 the newest run per model whose S3 meta.json created_at <= gate (s3_weather.py latest mode,
                asof = gate; models blended in s3_weather.BLEND order, as the live S3 fetch does)
  OUT/grid_prev_live.parquet  the 58-point grid previous_day1..3 from the S3 vintage file, D-8 .. D+1, with every value
                whose run could post-date the gate (valid - 24 h * k > gate) set to NaN (as live_fetch logs `genuine`)
  OUT/ifs_live.parquet/.json  lab/inputs/ifs_live.py live --asof gate (the matchedifs input)
  OUT/replay.json             what was built, with the runs used per model and store
Nothing here is published; the stores hold prices.

usage: LAB_SP=... omvenv/bin/python -I replay_stores.py --day D --vintage-grid FILE [--out DIR]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

SP = os.path.realpath(os.environ["LAB_SP"])
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))
sys.path.insert(0, f"{REPO}/lab/inputs")
import s3_weather as s3  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
STORES = {"DE": "weather_v2_DE_LU", "AT": "weather_v2_AT", "BE": "weather_v2_BE", "FR": "weather_v2_FR", "NL": "weather_v2_NL",
          "SE4": "weather_v2_SE_4", "DK1": "weather_v2_DK_1", "DK2": "weather_v2_DK_2", "GRID": "gridweather_v1_DE_LU"}


def read_store(path):
    """as DataStore.load reads it, NaN rows dropped"""
    df = pd.read_json(path, compression="gzip")
    if pd.api.types.is_integer_dtype(df.index.dtype):
        df.index = pd.to_datetime(df.index, unit="ms", utc=True)
    elif df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    return df.dropna()


def gate_of(d: date) -> pd.Timestamp:
    return pd.Timestamp(datetime.combine(d - timedelta(days=1), datetime.min.time(), tzinfo=TZ)).tz_convert("UTC")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", required=True)
    ap.add_argument("--vintage-grid", required=True, help="S3 vintage GRID parquet (w120/sw/t2_<i>_d<k>) covering D-8..D+1")
    ap.add_argument("--out")
    a = ap.parse_args()
    d = date.fromisoformat(a.day)
    gate = gate_of(d)
    out = a.out or f"{SP}/cf_panel/replay/{d}"
    os.makedirs(f"{out}/stores", exist_ok=True)
    rec = {"D": str(d), "gate": str(gate), "asof": str(gate), "stores": {}}
    src = f"{SP}/live_data"
    for fn in os.listdir(src):
        if fn.endswith(".json.gz") and not fn.startswith(("weather_v2_", "gridweather_v1_")):
            dst = f"{out}/stores/{fn}"
            if not os.path.lexists(dst):
                os.symlink(f"{src}/{fn}", dst)
    t0 = time.time()
    for st, name in STORES.items():
        fn = f"{out}/stores/{name}.json.gz"
        if os.path.exists(fn):
            continue
        arch = read_store(f"{src}/{name}.json.gz")
        arch = arch[arch.index < gate]
        new = s3.store_frame(st, (gate - pd.Timedelta(days=1)).date(), d + timedelta(days=3), mode="latest", asof=gate)
        log = new.attrs.get("s3_log", {})
        new = new[new.index >= gate].dropna()
        assert set(new.columns) == set(arch.columns), f"{st}: S3 columns != store columns"
        df = pd.concat([arch, new[arch.columns]]).sort_index()
        df.index.name = "time"
        df.to_json(fn + ".tmp", compression="gzip")
        os.replace(fn + ".tmp", fn)
        rec["stores"][st] = {"archive_last": str(arch.index.max()), "latest_first": str(new.index.min()),
                             "latest_last": str(new.index.max()), "rows_latest": len(new),
                             "runs": {m: v.get(next(iter(v)), {}).get("latest_runs_published") if isinstance(v, dict) and v else None
                                      for m, v in log.get("models", {}).items()},
                             "cells_filled": {m: sum(x.get("cells_filled", 0) for x in v.values()) for m, v in log.get("models", {}).items()}}
    rec["stores_secs"] = round(time.time() - t0, 1)
    g = pd.read_parquet(a.vintage_grid)
    g = g[(g.index >= gate - pd.Timedelta(days=8)) & (g.index <= gate + pd.Timedelta(days=3))].copy()
    for c in g.columns:
        k = int(c.rsplit("_d", 1)[1])
        g.loc[g.index - pd.Timedelta(hours=24 * k) > gate, c] = float("nan")
    g.to_parquet(f"{out}/grid_prev_live.parquet")
    rec["grid_prev_live"] = {"rows": len(g), "last_valid": str(g.dropna(how="all").index.max())}
    if not os.path.exists(f"{out}/ifs_live.json"):
        # its own scratch root: ifs_live.py also tops up the IFS archive it is given, and the panel's matchedifs runs read
        # $LAB_SP/ifs_hist, which must stay the data repository's version (and two replays must not write one file)
        isp = f"{SP}/cf_panel/ifs_sp_{d}"
        if not os.path.isdir(f"{isp}/ifs_hist"):
            os.makedirs(isp, exist_ok=True)
            shutil.copytree(f"{SP}/ifs_hist", f"{isp}/ifs_hist")
            if not os.path.lexists(f"{isp}/s3cache"):
                os.symlink(f"{SP}/s3cache", f"{isp}/s3cache")
        p = subprocess.run([f"{SP}/omvenv/bin/python", "-I", f"{REPO}/lab/inputs/ifs_live.py", isp, "live", "--day", str(d),
                            "--out", out, "--asof", gate.strftime("%Y-%m-%dT%H:%M:%SZ")], capture_output=True, text=True, timeout=900)
        rec["ifs_live"] = {"exit": p.returncode, "tail": p.stdout[-300:] + p.stderr[-300:]}
    with open(f"{out}/replay.json", "w") as f:
        json.dump(rec, f, indent=1, default=str)
    print(json.dumps({k: v for k, v in rec.items() if k != "stores"}, default=str)[:600])


if __name__ == "__main__":
    main()
