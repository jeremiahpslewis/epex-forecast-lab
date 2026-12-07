"""Open-Meteo previous-runs vintages d1..d3 for a date range, in the formats of fetch_fresh.py (2026-12-07, fresh-container
rebuild of the backtest and matched-history inputs):
  OUT/prev_<zone>.parquet   every zone's weather points, the 5 weather_v2 variables: <var>_<i>_d<k> (hourly)
  OUT/grid_prev.parquet     the 58-point grid, wind_speed_120m / shortwave_radiation / temperature_2m: w120/sw/t2_<i>_d<k>
Fetched in calendar-month pieces (OUT/parts/), resumable; stops at the first HTTP error (the daily quota is shared on the
egress IP: run right after its 00:00 UTC reset). The harness reads these through the scratch layout the nightly rebuild
links (prev_all/prev_<zone>.parquet, prevruns_DE.parquet, dense/prev.parquet, dense/hist.parquet), see docs/RUNBOOK.md.

usage: tsvenv/bin/python lab/inputs/fetch_vintages.py --start 2025-10-01 --end 2026-12-06 --out DIR [--what grid,zones]
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import date, timedelta

import pandas as pd

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, REPO)
from predictor.model.priceregion import PriceRegionName  # noqa: E402

ZONES = ["DE", "AT", "BE", "FR", "NL", "SE4", "DK1", "DK2"]
ZVARS = {"wind_speed_80m": "wind", "temperature_2m": "temp", "global_tilted_irradiance": "irradiance",
         "pressure_msl": "pressure", "relative_humidity_2m": "humidity"}
GVARS = {"wind_speed_120m": "w120", "shortwave_radiation": "sw", "temperature_2m": "t2"}


def get(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=180) as r:
                rem = r.headers.get("X-RateLimit-Remaining")
                data = json.loads(r.read())
            break
        except urllib.error.HTTPError as e:
            raise SystemExit(f"HTTP {e.code}: {e.read()[:200]!r} - stopping")
        except (urllib.error.URLError, ConnectionError, ValueError, OSError) as e:
            print("retry", attempt, repr(e)[:120], flush=True)
            if attempt == 2:
                raise SystemExit("connection failed 3 times - stopping")
            time.sleep(20)
    if isinstance(data, dict) and "hourly" in data:
        data = [data]
    if not isinstance(data, list):
        raise SystemExit(f"unexpected answer, stopping: {str(data)[:300]}")
    return data, rem


def prev_runs(lats, lons, variables, name_of, s, e, extra=""):
    url = ("https://previous-runs-api.open-meteo.com/v1/forecast?latitude=" + ",".join(map(str, lats)) + "&longitude="
           + ",".join(map(str, lons)) + f"{extra}&start_date={s}&end_date={e}&hourly="
           + ",".join(f"{v}_previous_day{k}" for v in variables for k in (1, 2, 3)) + "&timezone=UTC")
    data, rem = get(url)
    assert len(data) == len(lats)
    df = pd.concat([pd.DataFrame({name_of(v, i, k): loc["hourly"][f"{v}_previous_day{k}"] for v in variables for k in (1, 2, 3)},
                                 index=pd.to_datetime(loc["hourly"]["time"], utc=True)) for i, loc in enumerate(data)], axis=1)
    return df, rem


def months(start: date, end: date):
    m = start
    while m <= end:
        nxt = (m.replace(day=1) + timedelta(days=32)).replace(day=1)
        yield m, min(end, nxt - timedelta(days=1))
        m = nxt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--what", default="grid,zones")
    a = ap.parse_args()
    start, end, out = date.fromisoformat(a.start), date.fromisoformat(a.end), a.out
    os.makedirs(f"{out}/parts", exist_ok=True)
    jobs = []
    if "grid" in a.what:
        pts = json.load(open(f"{REPO}/lab/inputs/points.json"))["points"]
        for c0 in range(0, len(pts), 15):
            ch = pts[c0:c0 + 15]
            jobs.append(("grid_prev", f"c{c0}", [p[0] for p in ch], [p[1] for p in ch], GVARS,
                         (lambda c0: lambda v, i, k: f"{GVARS[v]}_{c0 + i}_d{k}")(c0), ""))
    if "zones" in a.what:
        for z in ZONES:
            r = PriceRegionName(z).to_region()
            jobs.append((f"prev_{z}", "all", r.weather_latitudes, r.weather_longitudes, ZVARS,
                         lambda v, i, k: f"{ZVARS[v]}_{i}_d{k}", "&azimuth=0&tilt=0"))
    t0 = time.time()
    for name, chunk, lats, lons, variables, nm, extra in jobs:
        for s, e in months(start, end):
            fn = f"{out}/parts/{name}_{chunk}_{s}.parquet"
            if os.path.exists(fn):
                continue
            df, rem = prev_runs(lats, lons, variables, nm, s, e, extra)
            df.astype("float32").to_parquet(fn)
            print(f"[{time.time() - t0:5.0f}s] {name} {chunk} {s}..{e} {df.shape} remaining {rem}", flush=True)
            time.sleep(2)
    for name in sorted({j[0] for j in jobs}):
        parts = sorted(f for f in os.listdir(f"{out}/parts") if f.startswith(name + "_"))
        chunks = {}
        for f in parts:
            chunks.setdefault(f.rsplit("_", 1)[0], []).append(pd.read_parquet(f"{out}/parts/{f}"))
        df = pd.concat([pd.concat(v).sort_index() for v in chunks.values()], axis=1)
        df = df[~df.index.duplicated()].astype("float32")
        df.to_parquet(f"{out}/{name}.parquet")
        print(name, df.shape, df.index.min(), df.index.max(), flush=True)


if __name__ == "__main__":
    main()
