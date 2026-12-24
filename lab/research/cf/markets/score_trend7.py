"""Pre-registered test CF-MARKETS-001 (docs/research/cf/MARKETS.md, "Pre-registration CF-MARKETS-001").

Fixed before the long panel (D = 08-25..11-22) was seen. Nothing here may be tuned on that panel.
  feature   trend7_D = mean DE-LU DA(D-1) - mean of the daily means DA(D-8..D-2)   (features.build, lag 0)
  model     score.walk_forward(P, X, form='level', window=None (expanding), min_train=28, known_lag=1, lam=0,
            standardise=True), blend champion.blend
  compare   (a) no correction, (b) M0 (same harness), (c) CF-FUEL's dgas7 alone, (d) trend7 + dgas7;
            fragile(X) for the one-day-later timestamp
  targets   deployable (P); diagnostic vs RL-adjusted target at sens 0.25 and 0.11 (post-gate TSO figures)
  subsets   all scored days; without 12-03..12-06; ICON regime (D <= 12-02); IFS regime (D >= 12-04)
Amendment 1 (2026-12-23, before the long panel): every set is also scored with score.compare against the slow
baselines t (day index) and regime (1 - icon_share_DE); headline gain_nested_<B> = MAE(B) - MAE(X+B); the regime
comparison is read on the subset without 12-03..12-06. Prints aggregates only.
usage: python score_trend7.py [--panel-dir /home/user/epex-forecast-data] [--mode live_like|strict]  (report live_like first)
"""
import argparse
import datetime as dt
import os
import sys
import warnings

import pandas as pd

warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
for sub in ("", "../decomp", "../panel"):
    sys.path.insert(0, os.path.normpath(os.path.join(HERE, sub)))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "../../../..")))
import decomp as C  # noqa: E402
import run_panel as RP  # noqa: E402
import score as S  # noqa: E402
from features import build  # noqa: E402
from load_panel import load_panel, load_manifest  # noqa: E402

MIN_TRAIN = 28
OUTLIERS = {dt.date(2026, 12, k) for k in (3, 4, 5, 6)}


def gas_features(days):
    from lab.research.cf.fuel.features import features as fuel_features
    G = fuel_features(days)
    G.index = pd.Index([dt.date.fromisoformat(d) for d in G.index])
    return G[["dgas7"]]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--panel-dir", default="/home/user/epex-forecast-data")
    ap.add_argument("--part", default="both", help="flat | nested | both (chunks for the 20-minute rule)")
    ap.add_argument("--targets", default="deployable,rl0.25,rl0.11")
    ap.add_argument("--nested-subsets", default="all,no_outliers"); ap.add_argument("--sets", default="trend7,dgas7,trend7+dgas7")
    ap.add_argument("--lags", default="lag0,lag+1d")
    ap.add_argument("--mode", default="live_like", help="live_like (headline) | strict (robustness)")
    a = ap.parse_args()
    P = load_panel(a.panel_dir, a.mode)
    print(f'panel mode {a.mode}')
    blend = C.BLEND
    e = P[blend] - P["actual"]
    X = build(e.groupby(level=0).median(), P[blend].groupby(level=0).mean(), lag=0)[["trend7"]]
    days = sorted(set(P.index.get_level_values(0)))
    G = gas_features(days)
    sets = {"trend7": X, "dgas7": G, "trend7+dgas7": X.join(G, how="inner")}
    subsets = {"all": days, "no_outliers": [d for d in days if d not in OUTLIERS],
               "icon": [d for d in days if d <= dt.date(2026, 12, 2)], "ifs": [d for d in days if d >= dt.date(2026, 12, 4)]}
    targets = {"deployable": None, "rl0.25": RP.rl_offset(P, blend=blend), "rl0.11": RP.rl_offset(P, blend=blend, sens=0.11)}
    targets = {k: v for k, v in targets.items() if k in a.targets.split(",")}
    rows = {}
    for tn, tgt in (targets.items() if a.part in ("flat", "both") else []):
        for sn, sd in subsets.items():
            for fn, F in sets.items():
                for tag, FF in (("lag0", F), ("lag+1d", S.fragile(F))):
                    try:
                        r = S.walk_forward(P, FF, blend=blend, min_train=MIN_TRAIN, target=tgt, days=sd)
                    except KeyError:      # no day with min_train training days in this subset
                        continue
                    s = r.summary
                    rows[(tn, sn, fn, tag)] = dict(n=s["n_days"], mae_none=round(s["mae_none"], 3),
                                                   mae_cand=round(s["mae_cand"], 3), vs_none=C.fmt(s["gain_vs_none"]),
                                                   vs_m0=C.fmt(s["gain_vs_m0"]), m0_vs_none=C.fmt(s["m0_vs_none"]))
    pd.set_option("display.width", 250)
    if rows:
        print(pd.DataFrame(rows).T.to_string())
    if a.part == "flat":
        return
    # Amendment 1 (DECOMP.md section 4 slow-baseline rule): nested increments over a day index t and a regime dummy.
    M = load_manifest(a.panel_dir, a.mode)
    regime = 1 - M["icon_share_DE"]
    regime.index = pd.Index([d if isinstance(d, dt.date) else pd.Timestamp(d).date() for d in regime.index])
    for tn, tgt in targets.items():
        for sn in a.nested_subsets.split(","):
            for fn, F in sets.items():
                if fn not in a.sets.split(","):
                    continue
                for tag, FF in (("lag0", F), ("lag+1d", S.fragile(F))):
                    if tag not in a.lags.split(","):
                        continue
                    try:
                        o = S.compare(P, FF, baselines=("t", "regime"), regime=regime, blend=blend,
                                      min_train=MIN_TRAIN, target=tgt, days=subsets[sn])
                    except KeyError:
                        continue
                    print(f"\n[nested] target={tn} subset={sn} set={fn} {tag}"
                          + ("   (regime: report the no_outliers line)" if sn == "all" else ""))
                    print(S.compare_table(o))


if __name__ == "__main__":
    main()
