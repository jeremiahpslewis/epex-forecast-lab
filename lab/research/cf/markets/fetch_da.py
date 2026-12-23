"""Backfill day-ahead prices (energy-charts /price) and DE scheduled exchanges (/cbet) into scratch.

Prices never leave scratch (standing rule). Restartable: one parquet per (series, quarter) under $CF_SP/ec/, an
existing part is skipped. Requests are spaced by --sleep seconds (energy-charts politeness).

usage: python lab/research/cf/markets/fetch_da.py [--start 2024-01-01] [--end 2026-12-31] [--zones ...] [--cbet]
"""
import argparse, json, os, time, urllib.error, urllib.request
from datetime import date
import pandas as pd

SP = os.environ.get("CF_SP", "/tmp/claude-0/s/820544288991/scratchpad/cf")
FREQ = os.environ.get("CF_FREQ", "Y")
ZONES = ["DE-LU", "AT", "BE", "CH", "CZ", "DK1", "DK2", "FR", "NL", "NO2", "PL", "SE4"]


def get(url, tries=4):
    req = urllib.request.Request(url, headers={"User-Agent": "research-client"})
    for k in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as ex:
            if ex.code == 404 or k == tries - 1:
                raise
            time.sleep(30 * (k + 1))


def quarters(start, end):
    q = pd.period_range(start, end, freq=FREQ)
    return [(p.start_time.date(), p.end_time.date()) for p in q]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2024-01-01"); ap.add_argument("--end", default=str(date.today()))
    ap.add_argument("--zones", nargs="*", default=ZONES); ap.add_argument("--cbet", action="store_true")
    ap.add_argument("--sleep", type=float, default=10); ap.add_argument("--budget", type=float, default=1100)
    a = ap.parse_args()
    os.makedirs(f"{SP}/ec", exist_ok=True)
    t0 = time.time()
    jobs = [("price", z) for z in a.zones] + ([("cbet", "de")] if a.cbet else [])
    for s, e in quarters(a.start, a.end):
        for kind, z in jobs:
            fn = f"{SP}/ec/{kind}_{z}_{s:%Y-%m}.parquet"
            if os.path.exists(fn) and e < date.today():
                continue
            if time.time() - t0 > a.budget:
                print("budget reached; rerun to continue"); return
            if kind == "price":
                url = f"https://api.energy-charts.info/price?bzn={z}&start={s}&end={e}"
            else:
                url = f"https://api.energy-charts.info/cbet?country={z}&start={s}&end={e}"
            try:
                j = get(url)
            except Exception as ex:  # 404 = no data for that zone/range
                print("fail", kind, z, s, str(ex)[:80]); pd.DataFrame().to_parquet(fn); time.sleep(a.sleep); continue
            if kind == "price":
                df = pd.DataFrame({"price": j["price"]}, index=pd.to_datetime(j["unix_seconds"], unit="s", utc=True))
            else:
                idx = pd.to_datetime(j["unix_seconds"], unit="s", utc=True)
                df = pd.DataFrame({c["name"]["en"] if isinstance(c["name"], dict) else c["name"]: c["data"]
                                   for c in j["countries"]}, index=idx)
            df.to_parquet(fn); print(kind, z, s, len(df), flush=True)
            time.sleep(a.sleep)


if __name__ == "__main__":
    main()
