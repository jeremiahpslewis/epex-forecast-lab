"""
Neighbour term in the market route's core forecast (docs/results/P/NEIGHBOUR_RL.md).

Variant (fixed before scoring): the control curves plus the full market model's neighbour term,
marketmodel.neighbour_imports(neighbours' day-ahead residual-load forecasts), added to supply; coefficients unchanged.
Neighbours' residual loads: the frame's columns up to 2026-11-08 (ENTSO-E day-ahead load minus wind and solar
forecasts), and for EXT (2026-11-09..12-03) the same series rebuilt by lab/market/nb_forecasts.py (checked equal on the
overlap). Core forecast as scarcity_bt.forecast: level = mean shift of the 7 days before D, published DE residual load.
Criterion (fixed before scoring): HELD upper 95% bound of the difference <= +0.05 ct/kWh and EXT better than the
control; HELD has been scored many times before, so its result is exploratory. Also reported: 2026-12-03, tight
quarter hours, and the same with a Timestral level is NOT run here.
usage: LAB_SP=... python lab/market/nb_core_bt.py [none|lag|drop]
"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scarcity_bt as S  # noqa: E402
from scarcity_bt import MM  # noqa: E402

SP = os.path.realpath(os.environ["LAB_SP"])


class WithNeighbours(S.Curve):
    def supply(self, p, L, nb):
        return super().supply(p, L, nb) + nb


f = S.load()
LATE = sys.argv[1] if len(sys.argv) > 1 else "none"     # none | lag | drop (see nb_forecasts.LATE)
nbrl = pd.read_parquet(f"{SP}/entsoe/neighbours/{ {'none': 'nb_rl', 'lag': 'nb_rl_lag', 'drop': 'nb_rl_drop'}[LATE] }.parquet")[S.NB]
ext = (f.period == "EXT").to_numpy()
new = MM.neighbour_imports(nbrl.reindex(f.index).to_numpy())
nb = f.nb.to_numpy().copy()
if LATE == "none":
    nb[ext] = new[ext]
else:
    # the rebuilt series start 2025-10-01: use them wherever they exist (late series lagged or dropped), else the frame
    ok = np.isfinite(new)
    nb[ok] = new[ok]
print("late series:", LATE, "; rebuilt series used on", {p: float(np.isfinite(new[(f.period == p).to_numpy()]).mean().round(2)) for p in ("FIT", "HELD", "EXT")})
f["nb"] = nb
print("neighbour term (GW): coverage", {p: float(np.isfinite(f.nb[f.period == p]).mean().round(3)) for p in ("FIT", "HELD", "EXT")},
      "mean/sd by period", {p: (round(float(f.nb[f.period == p].mean()), 2), round(float(f.nb[f.period == p].std()), 2)) for p in ("FIT", "HELD", "EXT")})
d = pd.Timestamp("2026-12-03")
print("2026-12-03 neighbour term mean %.2f GW (EXT mean %.2f)" % (f.nb[f.date == d].mean(), f.nb[ext].mean()))
f["nb"] = f.nb.fillna(0.0)
preds = {"control": S.forecast(f, S.Curve()), "neighbour term": S.forecast(f, WithNeighbours())}
dm = pd.DataFrame({k: S.daily_mae(f, v) for k, v in preds.items()})
per = f.groupby("date").period.first().reindex(dm.index)
tight = (f.p / f.L > 2)
for P in ("FIT", "HELD", "EXT"):
    m = per == P
    print(f"\n{P}: {int(m.sum())} days")
    for k in dm.columns:
        ci = "" if k == "control" else " vs control %+.3f [%+.3f, %+.3f]" % S.block_ci(dm.loc[m, k] - dm.loc[m, "control"])
        sel = (f.period == P) & tight
        tq = ((preds[k] - f.p).abs() / 10)[sel].mean()
        print(f"  {k:16s} MAE {dm.loc[m, k].mean():.3f}{ci}; tight q.h. {tq:.2f}; without 12-03 {dm.loc[m, k].drop(d, errors='ignore').mean():.3f}")
sel = f.date == d
print("\n2026-12-03: actual mean %.1f; " % (f.p[sel].mean() / 10) + "; ".join(
    f"{k} mean {preds[k][sel].mean() / 10:.1f} MAE {dm.loc[d, k]:.2f}" for k in preds))
