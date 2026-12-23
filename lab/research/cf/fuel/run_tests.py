"""CF-FUEL: score fuel features with CF-DECOMP's walk_forward, deployable and vs the RL-adjusted target (diagnostic).

Usage: python -m lab.research.cf.fuel.run_tests [--live] [--min-train N]
--live uses the live record (decomp.live_record); otherwise the CF panel (panel.load_panel).
"""
import argparse
from datetime import date

import pandas as pd

from lab.research.cf.decomp import decomp as C, run_panel, score as S
from lab.research.cf.fuel.features import features

SETS = [["co2ratio_gap"], ["dgas540"], ["dgas7"], ["dgas28"], ["deua7"], ["dsrmc7"]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--min-train", type=int, default=28)
    a = ap.parse_args()
    if a.live:
        from lab.research.cf.decomp import live_record
        P = live_record.load(end=date(2026, 12, 24))
    else:
        from lab.research.cf.panel import load_panel
        P = load_panel.load()
    days = sorted(set(P.index.get_level_values(0)))
    F = features([d.isoformat() for d in days])
    F.index = pd.Index([date.fromisoformat(x) for x in F.index])
    variants = [("deployable", {}),
                ("RL-adj sens=default (diagnostic, post-gate TSO)", {"target": run_panel.rl_offset(P)}),
                ("RL-adj sens=0.11 (diagnostic, post-gate TSO)", {"target": run_panel.rl_offset(P, sens=0.11)})]
    for cols in SETS:
        for lab, kw in variants:
            for frag in (False, True):
                X = S.fragile(F[cols]) if frag else F[cols]
                s = S.walk_forward(P, X, min_train=a.min_train, **kw).summary
                print(f"{'+'.join(cols):14s} {lab:48s} {'lag+1' if frag else 'gate ':5s} n={s['n_days']:3d} "
                      f"vs none {C.fmt(s['gain_vs_none'])}  vs M0 {C.fmt(s['gain_vs_m0'])}", flush=True)


if __name__ == "__main__":
    main()
