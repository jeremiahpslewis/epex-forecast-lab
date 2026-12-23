"""CF-FUEL: score fuel features with CF-DECOMP's walk_forward, and test H-FUEL-1 at member level.

Usage: python -m lab.research.cf.fuel.run_tests [--live] [--min-train N] [--drop-outliers] [--days a:b]
  --live uses the live record (decomp.live_record); otherwise the strict CF panel (panel/load_panel.py), which needs
  LAB_SP (or CF_PANEL_CACHE) pointing to scratch outside both repos.
Prints: per feature set, deployable / RL-adjusted (sens default and 0.11; diagnostic, post-gate TSO) x gate / lag+1,
gains vs none and vs M0; then H-FUEL-1: LAD slopes of trees and Timestral alpha_d on co2ratio_gap, the paired
difference, 90 % 7-day block bootstrap, and rho against alpha net of M0.
"""
import argparse
import os
import sys
from datetime import date, timedelta

import numpy as np
import pandas as pd

from lab.research.cf.decomp import decomp as C, run_panel, score as S
from lab.research.cf.fuel.features import features

SETS = [["co2ratio_gap"], ["dgas540"], ["dgas7"], ["dgas28"], ["deua7"], ["dsrmc7"]]
OUTLIERS = [date(2026, 12, 3) + timedelta(days=i) for i in range(4)]   # PANEL.md "Outlier days"


def load(live: bool) -> pd.DataFrame:
    if live:
        from lab.research.cf.decomp import live_record
        return live_record.load(end=date(2026, 12, 24))
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "panel"))
    from load_panel import load_panel
    return load_panel(os.environ.get("CF_DATA_REPO", "/home/user/epex-forecast-data"))


def feats(P):
    days = sorted(set(P.index.get_level_values(0)))
    F = features([d.isoformat() for d in days])
    F.index = pd.Index([date.fromisoformat(x) for x in F.index])
    return F


def lad_slope(y, x):
    X = np.c_[np.ones(len(x)), x]
    return S.lad_fit(X, y)[1]


def h_fuel_1(P, F, block=7, B=2000, seed=0):
    """slopes of member alpha_d on co2ratio_gap (ct/kWh per EUR/MWh), trees vs Timestral, paired day-block bootstrap"""
    a = {m: (P[f"champion.{m}"] - P["actual"]).groupby(level=0).median() for m in ("trees", "timestral", "blend")}
    d = sorted(set(a["trees"].dropna().index) & set(a["timestral"].dropna().index) & set(F.index))
    x = F.loc[d, "co2ratio_gap"].values
    yt, ys = a["trees"].loc[d].values, a["timestral"].loc[d].values
    est = (lad_slope(yt, x), lad_slope(ys, x))
    rng = np.random.default_rng(seed)
    T = len(d)
    k = int(np.ceil(T / block))
    bt = []
    for _ in range(B):
        st = rng.integers(0, T, k)
        ix = np.concatenate([(np.arange(s, s + block) % T) for s in st])[:T]
        try:
            bt.append((lad_slope(yt[ix], x[ix]), lad_slope(ys[ix], x[ix])))
        except Exception:   # noqa: BLE001 - degenerate resample
            pass
    bt = np.array(bt)
    q = lambda v: (float(np.quantile(v, .05)), float(np.quantile(v, .95)))   # noqa: E731
    return {"n": T, "x_range": (round(x.min(), 1), round(x.max(), 1)),
            "b_trees": (round(est[0], 4), q(bt[:, 0])), "b_timestral": (round(est[1], 4), q(bt[:, 1])),
            "diff": (round(est[0] - est[1], 4), q(bt[:, 0] - bt[:, 1]))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--min-train", type=int, default=28)
    ap.add_argument("--drop-outliers", action="store_true")
    ap.add_argument("--hfuel1-only", action="store_true")
    a = ap.parse_args()
    P = load(a.live)
    if a.drop_outliers:
        P = P[~P.index.get_level_values(0).isin(OUTLIERS)]
    F = feats(P)
    print("H-FUEL-1 (in-sample member slopes on co2ratio_gap):", h_fuel_1(P, F), flush=True)
    if a.hfuel1_only:
        return
    variants = [("deployable", {}),
                ("RL-adj sens=default (diagnostic, post-gate TSO)", {"target": run_panel.rl_offset(P)}),
                ("RL-adj sens=0.11 (diagnostic, post-gate TSO)", {"target": run_panel.rl_offset(P, sens=0.11)})]
    for cols in SETS:
        for lab, kw in variants:
            for frag in (False, True):
                X = S.fragile(F[cols]) if frag else F[cols]
                r = S.walk_forward(P, X, min_train=a.min_train, **kw)
                s = r.summary
                print(f"{'+'.join(cols):14s} {lab:48s} {'lag+1' if frag else 'gate ':5s} n={s['n_days']:3d} "
                      f"vs none {C.fmt(s['gain_vs_none'])}  vs M0 {C.fmt(s['gain_vs_m0'])}", flush=True)


if __name__ == "__main__":
    main()
