"""Walk-forward LAD scoring of daily level corrections for the blend (preliminary; CF-DECOMP's scorer supersedes it).

Input: a panel parquet (scratch) with columns day (YYYY-MM-DD), qh, actual, and a blend column (default team_blend);
prices from $CF_SP/ec. For each D (after `--min-train` days), a median regression of alpha_d on the chosen features is
fit on all days < D-1 whose alpha is known at D's gate (alpha_{D-1} is known: D-1's DA cleared on D-2). The corrected
forecast is F_D - alpha_hat_D. Reports mean daily MAE gain with 7-day block bootstrap intervals, per spec, for lag 0 and
the one-day-later lag. Prints aggregates only.

usage: python wf_lad.py PANEL.parquet [--blend team_blend] [--min-train 60]
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd
from statsmodels.regression.quantile_regression import QuantReg

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from features import build  # noqa: E402
from prelim_live import block_boot  # noqa: E402

SPECS = {
    "zero": [],
    "const": ["const"],                 # rolling median bias (intercept only)
    "a1": ["const", "a1"],
    "a_med7": ["const", "a_med7"],
    "move": ["const", "move"],
    "a1_move": ["const", "a1", "move"],
    "dlvl": ["const", "dlvl"],
    "spr": ["const", "spr_FR", "spr_NL", "spr_AT", "spr_PL", "nordic"],
    "wd": ["const", "wd_change"],
    "full": ["const", "a1", "move", "dlvl", "spr_FR", "spr_NL", "spr_PL", "nordic", "wd_change"],
}


def run(panel, blend, min_train, lag, window=None):
    p = panel.copy()
    p["e"] = p[blend] - p["actual"]
    alpha = p.groupby("day")["e"].median(); alpha.index = pd.to_datetime(alpha.index).date
    fmean = p.groupby("day")[blend].mean(); fmean.index = pd.to_datetime(fmean.index).date
    X = build(alpha, fmean, lag=lag); X["const"] = 1.0
    days = sorted(alpha.index)
    out = {k: [] for k in SPECS}; used = []
    byday = {pd.Timestamp(d).date(): g["e"].values for d, g in p.groupby("day")}
    for i, D in enumerate(days):
        known = [d for d in days if d <= D - pd.Timedelta(days=1 + lag)]
        if window:
            known = known[-window:]
        if len(known) < min_train:
            continue
        e = byday[D]; base = np.abs(e).mean(); used.append(D)
        for k, cols in SPECS.items():
            if not cols:
                out[k].append(0.0); continue
            tr = X.loc[known, cols].join(alpha.rename("y")).dropna()
            x = X.loc[D, cols]
            if x.isna().any() or len(tr) < min_train:
                out[k].append(np.nan); continue
            b = QuantReg(tr["y"].values, tr[cols].values).fit(q=0.5).params
            ah = float(np.dot(b, x.values))
            out[k].append(np.abs(e - ah).mean() - base)
    rows = {}
    for k, g in out.items():
        g = np.array(g, float); ok = ~np.isnan(g)
        lo, hi = block_boot(g[ok])
        rows[k] = dict(n=int(ok.sum()), gain=g[ok].mean(), lo=lo, hi=hi)
    return pd.DataFrame(rows).T, used


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("panel"); ap.add_argument("--blend", default="team_blend")
    ap.add_argument("--min-train", type=int, default=60); ap.add_argument("--window", type=int, default=None)
    a = ap.parse_args()
    P = pd.read_parquet(a.panel)
    for lag in (0, 1):
        r, used = run(P, a.blend, a.min_train, lag, a.window)
        print(f"\nlag={lag}  days {used[0]}..{used[-1]}  n={len(used)}  baseline MAE "
              f"{P[P.day.isin([str(d) for d in used])].pipe(lambda x: (x[a.blend]-x.actual).abs().mean()):.3f}")
        print(r.round(3).to_string())
