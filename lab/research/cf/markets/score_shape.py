"""Exploratory window-shape test (not pre-registered): does the gap between the last cleared intraday shape (D-1) and
our forecast's shape for D predict the blend's window errors? walk_forward(form='window'): one LAD per window of
decomp.WINDOWS on the five shp_<w> columns; reported against no correction and against the window-form M0 (one
intercept per window, i.e. a rolling shape bias), deployable score, without 12-03..12-06, lag 0 and one day later.
Prints aggregates only.
usage: python score_shape.py --mode live_like|strict [--own-window-only]
"""
import argparse, datetime as dt, os, sys, warnings
import pandas as pd
warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
for sub in ("", "../decomp", "../panel"):
    sys.path.insert(0, os.path.normpath(os.path.join(HERE, sub)))
import decomp as C  # noqa: E402
import score as S  # noqa: E402
from features import build_shape  # noqa: E402
from load_panel import load_panel  # noqa: E402

OUTLIERS = {dt.date(2026, 12, k) for k in (3, 4, 5, 6)}
ap = argparse.ArgumentParser(); ap.add_argument("--mode", default="live_like"); ap.add_argument("--min-train", type=int, default=28)
ap.add_argument("--lam", type=float, default=0.0)
a = ap.parse_args()
P = load_panel("/home/user/epex-forecast-data", a.mode)
X = build_shape(P)
days = [d for d in sorted(set(P.index.get_level_values(0))) if d not in OUTLIERS]
print(f"mode {a.mode}  shape feature days {len(X)}  lam {a.lam}")
for tag, F in (("lag0", X), ("lag+1d", S.fragile(X))):
    r = S.walk_forward(P, F, form="window", min_train=a.min_train, days=days, lam=a.lam)
    print(f"\n[shape {tag}]"); print(r.table(), flush=True)
