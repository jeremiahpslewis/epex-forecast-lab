"""Daily log of DWD MOSMIX station forecasts (via Bright Sky, api.brightsky.dev; no key, fair use) for the stations
nearest the DE generation grid points, so that a forecast history (with issue times) builds up from 2026-11-30 on.

Bright Sky returns observations for past times and MOSMIX forecasts for future times, but keeps no past forecasts,
so the history only exists if it is logged as it is issued. Run once a day before the day-ahead gate.

Output (scratch only, never the repo): $SP/mosmix/<YYYY-MM-DD>_<HHMM>Z.parquet, one row per source and valid hour,
with fetch time, the MOSMIX source id/station and the forecast variables; $SP/mosmix/points.json maps each grid point
to its nearest MOSMIX station (resolved on the first run, refreshed if missing).

Usage: LAB_SP=... $LAB_SP/tsvenv/bin/python lab/inputs/mosmix_log.py [--days 4]
"""
import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import pandas as pd

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))   # lab checkout root
SP = os.path.realpath(os.environ.get("LAB_SP", os.path.join(REPO, "scratch")))   # scratch: venvs, stores, outputs (README, LAB_SP)
OUT = f"{SP}/mosmix"
BASE = "https://api.brightsky.dev"
UA = {"User-Agent": os.getenv("EPEXPREDICTOR_USER_AGENT", "epex-forecast-lab/1.0 (MOSMIX logger)"), "accept": "application/json"}
COLUMNS = ["timestamp", "source_id", "precipitation", "pressure_msl", "sunshine", "temperature", "wind_direction", "wind_speed",
           "cloud_cover", "dew_point", "relative_humidity", "visibility", "wind_gust_direction", "wind_gust_speed", "condition",
           "precipitation_probability", "precipitation_probability_6h", "solar", "icon", "source_id_req", "fetched_utc"]


def get(path: str, tries: int = 3) -> dict:
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(BASE + path, headers=UA), timeout=60) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            if i == tries - 1:
                raise
            print(f"  retry {path[:80]}: {e!r}"[:200], file=sys.stderr)
            time.sleep(5 * (i + 1))
    return {}


def grid_points() -> list[tuple[float, float]]:
    sys.path.insert(0, REPO)
    from predictor.model.priceregion import PriceRegionName  # noqa: E402
    r = PriceRegionName("DE").to_region()
    lats = r.generation_latitudes + r.generation_offshore_latitudes
    lons = r.generation_longitudes + r.generation_offshore_longitudes
    return list(zip(lats, lons))


def resolve_points() -> list[dict]:
    fn = f"{OUT}/points.json"
    if os.path.exists(fn):
        return json.load(open(fn))
    pts = []
    for i, (lat, lon) in enumerate(grid_points()):
        src = get(f"/sources?lat={lat}&lon={lon}&max_dist=80000").get("sources", [])
        # only MOSMIX sources still issuing forecasts (some listed sources, e.g. "SWIS-PUNKT" or FINO1, have no current
        # records and answer 404)
        now = datetime.now(timezone.utc)
        fc = [s for s in src if s.get("observation_type") == "forecast" and s.get("last_record")
              and datetime.fromisoformat(s["last_record"]) > now + timedelta(days=2)]
        best = min(fc, key=lambda s: s["distance"]) if fc else None
        pts.append({"i": i, "lat": lat, "lon": lon, "source_id": best and best["id"], "station": best and best["station_name"],
                    "wmo": best and best.get("wmo_station_id"), "dist_m": best and best["distance"]})
        time.sleep(0.3)
    json.dump(pts, open(fn, "w"), indent=1)
    return pts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=4)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    now = datetime.now(timezone.utc)
    pts = resolve_points()
    sids = sorted({p["source_id"] for p in pts if p["source_id"]})
    start = now.replace(minute=0, second=0, microsecond=0)
    end = start + timedelta(days=a.days)
    frames, failed = [], []
    for sid in sids:
        try:
            w = get(f"/weather?source_id={sid}&date={start.isoformat()}&last_date={end.isoformat()}")
            df = pd.DataFrame(w.get("weather", []))
            if len(df):
                df["source_id_req"] = sid
                frames.append(df)
        except Exception as e:  # noqa: BLE001
            failed.append((sid, repr(e)[:120]))
        time.sleep(0.3)
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    df["fetched_utc"] = now.isoformat(timespec="seconds")
    # a fixed column list (as logged since 2026-11-30): a new field in Bright Sky's answer is not logged unreviewed
    df = df.reindex(columns=COLUMNS)
    fn = f"{OUT}/{now:%Y-%m-%d_%H%M}Z.parquet"
    df.to_parquet(fn)
    n_pts = sum(1 for p in pts if p["source_id"])
    print(f"{fn}: {len(sids)} MOSMIX sources for {n_pts}/{len(pts)} grid points, {len(df)} rows, "
          f"valid {df['timestamp'].min() if len(df) else '-'} .. {df['timestamp'].max() if len(df) else '-'}, failed {failed}")


if __name__ == "__main__":
    main()
