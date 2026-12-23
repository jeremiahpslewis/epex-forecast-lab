"""Fetch DE day-ahead prices and TSO day-ahead load / wind / solar from energy-charts into scratch (never the repo).

Restartable: one parquet per (series, 30-day chunk) under $CFR_SP/ec/parts; 31 s between requests (the app's limit),
60 s back-off on HTTP 503 (shared egress IP). Combined: $CFR_SP/ec/price_DE.parquet (ct/kWh), $CFR_SP/ec/tso.parquet (MW).
usage: python fetch_ec.py --start 2025-03-01 --end 2026-12-25 [--max-minutes 18]
"""
import argparse, json, os, time, urllib.request, urllib.error
from datetime import date, timedelta
import pandas as pd

SP = os.environ.get("CFR_SP", "/tmp/claude-0/s/375805837647/scratchpad/cfr")
SERIES = ("price", "load", "wind_onshore", "wind_offshore", "solar")


def get(url, tries=6):
    for k in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            t = e.read().decode(errors="replace")
            if "no content" in t:
                return None
            if e.code in (429, 502, 503, 504) and k < tries - 1:
                print("  http", e.code, "retry in 60 s", flush=True); time.sleep(60); continue
            raise


def url(s, a, b):
    if s == "price":
        return f"https://api.energy-charts.info/price?bzn=DE-LU&start={a}&end={b}"
    return (f"https://api.energy-charts.info/public_power_forecast?country=de&production_type={s}"
            f"&forecast_type=day-ahead&start={a}T00:00Z&end={b}T00:00Z")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--start"); ap.add_argument("--end")
    ap.add_argument("--max-minutes", type=float, default=18); a = ap.parse_args()
    os.makedirs(f"{SP}/ec/parts", exist_ok=True)
    t0 = time.time(); s0, e0 = date.fromisoformat(a.start), date.fromisoformat(a.end)
    done = True
    for s in SERIES:
        c = s0
        while c < e0:
            d = min(c + timedelta(days=30), e0)
            fn = f"{SP}/ec/parts/{s}_{c}.parquet"
            if not os.path.exists(fn):
                if time.time() - t0 > a.max_minutes * 60:
                    done = False; break
                j = get(url(s, c, d))
                if j is None:
                    ser = pd.Series(dtype=float)
                else:
                    vals = j["price"] if s == "price" else j["forecast_values"]
                    ser = pd.Series(vals, index=pd.to_datetime(j["unix_seconds"], unit="s", utc=True), dtype=float)
                ser.rename(s).to_frame().to_parquet(fn)
                print(s, c, d, int(ser.notna().sum()), flush=True)
                time.sleep(31)
            c = d
    if not done:
        print("time budget reached, rerun to continue"); return
    cols = {}
    for s in SERIES:
        parts = [pd.read_parquet(f"{SP}/ec/parts/{f}")[s] for f in sorted(os.listdir(f"{SP}/ec/parts")) if f.startswith(s + "_")]
        x = pd.concat(parts); cols[s] = x[~x.index.duplicated(keep="last")].sort_index()
    (cols["price"] / 10.0).to_frame().to_parquet(f"{SP}/ec/price_DE.parquet")
    pd.DataFrame({k: v for k, v in cols.items() if k != "price"}).to_parquet(f"{SP}/ec/tso.parquet")
    print("combined", {k: (str(v.index.min()), str(v.index.max()), len(v)) for k, v in cols.items()})


if __name__ == "__main__":
    main()
