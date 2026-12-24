"""CF-FUEL: slow-baseline rule (DECOMP.md section 4) for the fuel features on the strict panel.

Usage: python -m lab.research.cf.fuel.run_compare [--min-train N] [--target deploy|rl025|rl011]
t-nested on all days; regime-nested without 12-03..06 (the mixed-weather day makes the regime baseline unstable).
"""
import argparse
import os
import sys

import pandas as pd

from lab.research.cf.decomp import run_panel, score as S
from lab.research.cf.fuel.run_tests import OUTLIERS, SETS, feats

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "panel"))
from load_panel import load_manifest, load_panel  # noqa: E402

DATA = os.environ.get("CF_DATA_REPO", "/home/user/epex-forecast-data")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-train", type=int, default=10)
    ap.add_argument("--mode", default="strict", choices=("strict", "live_like"))
    ap.add_argument("--target", default="deploy", choices=("deploy", "rl025", "rl011"))
    a = ap.parse_args()
    P0, M = load_panel(DATA, a.mode), load_manifest(DATA, a.mode)
    reg = (1 - M["icon_share_DE"])
    reg.index = pd.Index(reg.index)
    for label, P, bases in (("all days", P0, ("t",)),
                            ("without 12-03..06", P0[~P0.index.get_level_values(0).isin(OUTLIERS)], ("t", "regime"))):
        kw = {} if a.target == "deploy" else {"target": run_panel.rl_offset(P, **({} if a.target == "rl025" else {"sens": 0.11}))}
        F = feats(P)
        for cols in SETS:
            o = S.compare(P, F[cols], baselines=bases, regime=reg, min_train=a.min_train, **kw)
            print(f"== {'+'.join(cols)} | {a.mode} | {label} | target {a.target}\n{S.compare_table(o)}", flush=True)


if __name__ == "__main__":
    main()
