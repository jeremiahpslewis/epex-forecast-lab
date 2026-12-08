"""Expected MAE cost of the midnight issue time: paired comparison of backtest npz directories run at the noon and the
midnight gate on the same days and inputs (2026-12-08). For each run pair: mean daily MAE (ct/kWh) of the issued blend
and the members at each gate, the paired difference midnight - noon with a 90 % circular 7-day block bootstrap
(common.boot; the days are a sample of the stored days, so the blocks are of sample days, not calendar weeks), MAE by
local window, and the residual-load MAE (GW, rl_trees against the TSO figures).

usage: tsvenv/bin/python lab/harness/gate_cost.py NAME=NOON_DIR,MIDNIGHT_DIR [NAME=...]  -> markdown on stdout
"""
import glob
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import boot  # noqa: E402

WINDOWS = ((0, 6), (6, 10), (10, 16), (16, 21), (21, 24))
MEMBERS = ("issued", "trees", "timestral", "market")


def load(d):
    out = {}
    for fn in sorted(glob.glob(f"{d}/*.npz")):
        z = np.load(fn, allow_pickle=False)
        out[os.path.basename(fn)[:-4]] = {k: z[k] for k in z.files if k != "meta"}
    return out


def main():
    print("| run | days | member | MAE noon | MAE midnight | midnight - noon [90 %] |\n|---|---|---|---|---|---|")
    win_rows, rl_rows = [], []
    for arg in sys.argv[1:]:
        name, dirs = arg.split("=")
        a, b = (load(x) for x in dirs.split(","))
        days = sorted(set(a) & set(b))
        if not days:
            continue
        for m in MEMBERS:
            x = np.array([np.mean(np.abs(a[d][m] - a[d]["actual"])) for d in days])
            y = np.array([np.mean(np.abs(b[d][m] - b[d]["actual"])) for d in days])
            lo, hi = boot(y - x)
            print(f"| {name} | {len(days)} | {m} | {x.mean():.3f} | {y.mean():.3f} | {np.mean(y - x):+.3f} [{lo:+.3f}, {hi:+.3f}] |")
        wr = [name]
        for lo_h, hi_h in WINDOWS:
            dd = []
            for d in days:
                ix = a[d]["idx"]   # epoch integers: microseconds (pandas 3 writes) or nanoseconds (older runs)
                unit = "us" if np.abs(ix).max() < 10 ** 17 else "ns"
                h = pd.DatetimeIndex(pd.to_datetime(ix, unit=unit, utc=True)).tz_convert("Europe/Berlin").hour
                msk = (h >= lo_h) & (h < hi_h)
                dd.append(np.mean(np.abs(b[d]["issued"][msk] - b[d]["actual"][msk])) - np.mean(np.abs(a[d]["issued"][msk] - a[d]["actual"][msk])))
            wr.append(f"{np.mean(dd):+.3f}")
        win_rows.append(wr)
        if all("rl_trees" in a[d] and "rl_true" in a[d] for d in days):
            x = np.mean([np.nanmean(np.abs(a[d]["rl_trees"] - a[d]["rl_true"])) for d in days])
            y = np.mean([np.nanmean(np.abs(b[d]["rl_trees"] - b[d]["rl_true"])) for d in days])
            rl_rows.append(f"| {name} | {x:.2f} | {y:.2f} | {y - x:+.2f} |")
    print("\nIssued blend, midnight - noon by local window (ct/kWh):\n")
    print("| run | " + " | ".join(f"{a:02d}-{b:02d}" for a, b in WINDOWS) + " |\n|---|" + "---|" * len(WINDOWS))
    for r in win_rows:
        print("| " + " | ".join(r) + " |")
    if rl_rows:
        print("\nResidual load (trees) MAE, GW:\n\n| run | noon | midnight | midnight - noon |\n|---|---|---|---|")
        print("\n".join(rl_rows))


if __name__ == "__main__":
    main()
