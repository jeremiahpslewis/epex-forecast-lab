"""Score CF-MARKETS candidates with CF-DECOMP's harness (lab/research/cf/decomp/score.py). Prints aggregates only.

Features (day-indexed by delivery day D, gate-available; see features.py for timestamps) are passed to
walk_forward(..., form='level'), reported against no correction and against M0 (intercept-only own bias), and with
fragile(X) for the one-day-later timestamp.

usage: python score_markets.py live|panel|PANEL.parquet [--subset ...]
       python score_markets.py live [--min-train 5] [--rl-adjusted [--rl-sens 0.11]]        (live record 12-10..12-24, preliminary)
       python score_markets.py PANEL.parquet [--min-train 28]
"""
import argparse
import os
import sys
import warnings

import pandas as pd

warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "decomp"))
import decomp as C  # noqa: E402
import score as S  # noqa: E402
from features import build  # noqa: E402

CANDS = {
    "move": ["move"],
    "dlvl": ["dlvl"],
    "lvl1": ["lvl1"],
    "spr_core": ["spr_FR", "spr_NL", "spr_AT", "spr_PL"],
    "dspr_core": ["dspr_FR", "dspr_NL", "dspr_AT", "dspr_PL"],
    "nordic": ["nordic"],
    "wd_change": ["wd_change"],
    "a1": ["a1"],
    "a_med7": ["a_med7"],
}


def features_for(P, blend):
    e = (P[blend] - P["actual"])
    alpha = e.groupby(level=0).median()
    fmean = P[blend].groupby(level=0).mean()
    return build(alpha, fmean, lag=0)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("panel"); ap.add_argument("--min-train", type=int, default=28)
    ap.add_argument("--blend", default=C.BLEND); ap.add_argument("--window", type=int, default=None)
    ap.add_argument("--subset", default="all", help="all | no_outliers (drop 12-03..12-06) | icon (<=12-02) | ifs (>=12-04)")
    ap.add_argument("--rl-sens", type=float, default=None, help="RL sensitivity for the diagnostic target (default: decomp.RL_SENS)")
    ap.add_argument("--rl-adjusted", action="store_true", help="diagnostic target: decomp.rl_adjusted(P); features stay from raw P")
    a = ap.parse_args()
    if a.panel == "live":
        import live_record as L
        P = L.load()
    elif a.panel == "panel":
        sys.path.insert(0, os.path.join(HERE, "..", "panel"))
        from load_panel import load_panel
        P = load_panel(os.environ.get("EPEX_DATA_DIR", "/home/user/epex-forecast-data"), os.environ.get("CF_PANEL_MODE", "live_like"))
    else:
        P = pd.read_parquet(a.panel)
    X = features_for(P, a.blend)          # features always from the issued (gate-available) forecast
    import run_panel as RP
    tgt = RP.rl_offset(P, blend=a.blend, **({} if a.rl_sens is None else {'sens': a.rl_sens})) if a.rl_adjusted else None   # vs RL-adjusted target (diagnostic, post-gate TSO figures)
    import datetime as _dt
    alld = sorted(set(P.index.get_level_values(0)))
    out_d = {_dt.date(2026, 12, k) for k in (3, 4, 5, 6)}
    sub = {"all": alld, "no_outliers": [d for d in alld if d not in out_d],
           "icon": [d for d in alld if d <= _dt.date(2026, 12, 2)], "ifs": [d for d in alld if d >= _dt.date(2026, 12, 4)]}[a.subset]
    rows = {}
    for name, cols in CANDS.items():
        for tag, XX in (("lag0", X[cols]), ("lag+1d", S.fragile(X[cols]))):
            r = S.walk_forward(P, XX, blend=a.blend, target=tgt, min_train=a.min_train, window=a.window, days=sub)
            s = r.summary
            rows[(name, tag)] = dict(n=s["n_days"], mae_none=s["mae_none"], mae_m0=s["mae_m0"], mae_cand=s["mae_cand"],
                                     vs_none=C.fmt(s["gain_vs_none"]), vs_m0=C.fmt(s["gain_vs_m0"]),
                                     m0_vs_none=C.fmt(s["m0_vs_none"]))
    print(pd.DataFrame(rows).T.to_string())


if __name__ == "__main__":
    main()
