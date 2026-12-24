"""Exploratory (not pre-registered) market features on the long panel, CF-DECOMP's slow-baseline rule: score.compare
against M0, t and regime, deployable score, without 12-03..12-06. Spreads are not rerun (on the abandon list).
Prints aggregates only.
usage: python score_markets_nested.py --mode live_like|strict --feats move,lvl1 [--lags lag0,lag+1d]
"""
import argparse, datetime as dt, os, sys, warnings
import pandas as pd
warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
for sub in ("", "../decomp", "../panel"):
    sys.path.insert(0, os.path.normpath(os.path.join(HERE, sub)))
import decomp as C  # noqa: E402
import score as S  # noqa: E402
from features import build  # noqa: E402
from load_panel import load_panel, load_manifest  # noqa: E402

OUTLIERS = {dt.date(2026, 12, k) for k in (3, 4, 5, 6)}
ap = argparse.ArgumentParser(); ap.add_argument("--mode", default="live_like")
ap.add_argument("--feats", default="move,lvl1,dlvl,nordic,wd_change"); ap.add_argument("--lags", default="lag0,lag+1d")
ap.add_argument("--min-train", type=int, default=28); a = ap.parse_args()
DATA = "/home/user/epex-forecast-data"
P = load_panel(DATA, a.mode); M = load_manifest(DATA, a.mode)
regime = 1 - M["icon_share_DE"]; regime.index = pd.Index([pd.Timestamp(d).date() for d in regime.index])
e = P[C.BLEND] - P["actual"]
X = build(e.groupby(level=0).median(), P[C.BLEND].groupby(level=0).mean(), lag=0)
days = [d for d in sorted(set(P.index.get_level_values(0))) if d not in OUTLIERS]
print(f"mode {a.mode}")
for f in a.feats.split(","):
    for tag in a.lags.split(","):
        F = X[[f]] if tag == "lag0" else S.fragile(X[[f]])
        o = S.compare(P, F, baselines=("t", "regime"), regime=regime, min_train=a.min_train, days=days)
        print(f"\n[{f} {tag}]"); print(S.compare_table(o), flush=True)
