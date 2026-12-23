"""Link fetched previous-runs vintages into the scratch layout faithful_bt.py reads (CF-PANEL, 2026-12-23).

Input: the output directory of lab/inputs/fetch_vintages.py (prev_<zone>.parquet with <var>_<i>_d<k>, grid_prev.parquet
with w120/sw/t2_<i>_d<k>, all hourly, UTC). Output, in $LAB_SP (the layout of docs/MIGRATION.md):
  prev_all/prev_<zone>.parquet   the whole file (the harness takes the _d2/_d3 columns)
  prevruns_DE.parquet            DE's _d1 columns (the harness's DE d1 source)
  prev_d1/prev_d1_<zone>.parquet the other zones' _d1 columns
  dense/prev.parquet             grid_prev.parquet (d1..d3 of the 58-point grid)
  dense/hist.parquet             the matched boosters' d2 history: the restored file (data repo inputs/weather/grid_d2)
                                 with the fetched d2 columns appended where it has no row (restored rows win)
Existing files are replaced except dense/hist.parquet, which is only extended. Prints coverage per file.

usage: tsvenv/bin/python stage_vintages.py --src DIR
"""
import argparse
import json
import os

import pandas as pd

SP = os.path.realpath(os.environ["LAB_SP"])
ZONES = ["DE", "AT", "BE", "FR", "NL", "SE4", "DK1", "DK2"]
# s3_weather.py vintage names the zone variables by their short S3 names; fetch_vintages.py (API) by the store's names
S3_ZONE_NAMES = {"w80": "wind", "t2": "temp"}
STORE_VARS = {"wind", "temp", "irradiance", "pressure", "humidity"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    a = ap.parse_args()
    out = {}
    os.makedirs(f"{SP}/prev_all", exist_ok=True)
    os.makedirs(f"{SP}/prev_d1", exist_ok=True)
    os.makedirs(f"{SP}/dense", exist_ok=True)
    for z in ZONES:
        p = pd.read_parquet(f"{a.src}/prev_{z}.parquet").sort_index()
        p = p.rename(columns=lambda c: "_".join([S3_ZONE_NAMES.get(c.split("_")[0], c.split("_")[0])] + c.split("_")[1:]))
        assert {c.split("_")[0] for c in p.columns} <= STORE_VARS, f"{z}: unexpected variables {sorted({c.split('_')[0] for c in p.columns})}"
        p.to_parquet(f"{SP}/prev_all/prev_{z}.parquet")
        d1 = p[[c for c in p.columns if c.endswith("_d1")]]
        if z == "DE":
            d1.to_parquet(f"{SP}/prevruns_DE.parquet")
        else:
            d1.to_parquet(f"{SP}/prev_d1/prev_d1_{z}.parquet")
        out[z] = f"{len(p)} rows {p.index.min()} .. {p.index.max()}, NaN share {float(p.isna().mean().mean()):.4f}"
    g = pd.read_parquet(f"{a.src}/grid_prev.parquet").sort_index()
    g.to_parquet(f"{SP}/dense/prev.parquet")
    out["GRID"] = f"{len(g)} rows {g.index.min()} .. {g.index.max()}, NaN share {float(g.isna().mean().mean()):.4f}"
    hf = f"{SP}/dense/hist.parquet"
    d2 = g[[c for c in g.columns if c.endswith("_d2")]]
    if os.path.exists(hf):
        h = pd.read_parquet(hf)
        n0 = len(h)
        h = h.combine_first(d2[[c for c in d2.columns if c in h.columns]]).sort_index()
        out["hist"] = f"{n0} -> {len(h)} rows, last {h.index.max()}"
    else:
        h = d2
        out["hist"] = f"new, {len(h)} rows"
    h.to_parquet(hf)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
