"""CF-FUEL: the pre-stated final test of H-FUEL-1 (FUEL.md, "Pre-stated before the 08-25..11-22 span is seen").

Run ONCE on the strict panel, D = 2026-08-25..2026-11-22 (all ICON). Survival needs all three:
  (i)   b_trees < 0 with its 90 % day-block CI below 0 (LAD of the trees' alpha_d on co2ratio_gap);
  (ii)  b_trees - b_timestral < 0 with its 90 % CI below 0 (paired);
  (iii) co2ratio_gap beats M0 in the walk-forward and adds to the day index t (gain_nested_t CI above 0).
Also reported: the lag+1 variant of (i)-(iii) (pre-stated: a sign flip under lag rejects), the RL-adjusted
diagnostic targets, and rho of co2ratio_gap against alpha net of M0.
Usage: python -m lab.research.cf.fuel.hfuel1_final [--first 2026-08-25 --last 2026-11-22] [--mode strict]
"""
import argparse
import os
import sys
from datetime import date

import numpy as np
import pandas as pd

from lab.research.cf.decomp import decomp as C, run_panel, score as S
from lab.research.cf.fuel.run_tests import feats, h_fuel_1

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "panel"))
from load_panel import load_panel  # noqa: E402

DATA = os.environ.get("CF_DATA_REPO", "/home/user/epex-forecast-data")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--first", default="2026-08-25")
    ap.add_argument("--last", default="2026-11-22")
    ap.add_argument("--mode", default="strict")
    ap.add_argument("--min-train", type=int, default=28)
    a = ap.parse_args()
    P = load_panel(DATA, a.mode)
    d0 = P.index.get_level_values(0)
    P = P[(d0 >= date.fromisoformat(a.first)) & (d0 <= date.fromisoformat(a.last))]
    days = sorted(set(P.index.get_level_values(0)))
    print(f"panel {a.mode}: {days[0]} .. {days[-1]}, {len(days)} days", flush=True)
    F = feats(P)
    print("(i)/(ii) gate :", h_fuel_1(P, F), flush=True)
    Fl = S.fragile(F)
    print("(i)/(ii) lag+1:", h_fuel_1(P, Fl.reindex(F.index).dropna()), flush=True)
    for tag, X in (("gate", F[["co2ratio_gap"]]), ("lag+1", S.fragile(F[["co2ratio_gap"]]))):
        for lab, kw in (("deployable", {}), ("RL-adj 0.25 (diag)", {"target": run_panel.rl_offset(P)}),
                        ("RL-adj 0.11 (diag)", {"target": run_panel.rl_offset(P, sens=0.11)})):
            o = S.compare(P, X, baselines=("t",), min_train=a.min_train, **kw)
            print(f"== (iii) {tag} {lab}\n{S.compare_table(o)}", flush=True)
    r = S.walk_forward(P, None, min_train=a.min_train)
    e = (P[C.BLEND] - P["actual"]).groupby(level=0).median()
    rem = e.reindex(r.daily.index) - r.daily.m0_mean
    x = F["co2ratio_gap"].reindex(rem.index)
    print("rho(co2ratio_gap, alpha - M0): spearman %.2f pearson %.2f n=%d"
          % (x.corr(rem, method="spearman"), x.corr(rem), len(rem)), flush=True)


if __name__ == "__main__":
    main()
