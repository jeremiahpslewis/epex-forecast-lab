"""CF-FUEL: DE-LU day-ahead prices from SMARD (BNetzA chart_data 4169, quarter-hourly) into the scratch store that
lab/research/cf/panel/load_panel.py reads as its fallback ($LAB_SP/live/stores/prices_v3_DE_LU.json.gz,
column 'price' in ct/kWh, UTC index). Scratch only; prices never enter a repository.
CF-DECOMP found this series identical to energy-charts on 5,088 overlapping QH.
Usage: python -m lab.research.cf.fuel.smard_prices --first 2026-08-10 --last 2026-12-24
"""
import argparse
import json
import os
import urllib.request

import pandas as pd

BASE = "https://www.smard.de/app/chart_data/4169/DE-LU"


def _get(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.loads(r.read())


def fetch(first, last):
    ts = _get(f"{BASE}/index_quarterhour.json")["timestamps"]
    lo = pd.Timestamp(first, tz="UTC") - pd.Timedelta(days=8)
    hi = pd.Timestamp(last, tz="UTC") + pd.Timedelta(days=1)
    want = [t for t in ts if lo - pd.Timedelta(days=7) <= pd.Timestamp(t, unit="ms", tz="UTC") <= hi]
    rows = []
    for t in want:
        rows += _get(f"{BASE}/4169_DE-LU_quarterhour_{t}.json")["series"]
    s = pd.Series({pd.Timestamp(a, unit="ms", tz="UTC"): b for a, b in rows if b is not None}, dtype=float) / 10.0
    s = s.sort_index()
    return s[(s.index >= lo) & (s.index < hi)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--first", required=True)
    ap.add_argument("--last", required=True)
    a = ap.parse_args()
    s = fetch(a.first, a.last)
    out = f"{os.environ['LAB_SP']}/live/stores"
    os.makedirs(out, exist_ok=True)
    s.rename("price").to_frame().to_json(f"{out}/prices_v3_DE_LU.json.gz", compression="gzip")
    print("SMARD DE-LU", s.index.min(), s.index.max(), len(s), "QH; gaps:",
          int((s.index.to_series().diff() > pd.Timedelta(minutes=15)).sum()))


if __name__ == "__main__":
    main()
