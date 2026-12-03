"""
Two-regime market forecast on a before-gate tightness index (docs/results/P/HEADROOM_REGIME.md; agenda section 3).

Tightness index per quarter hour: I = D - nb (GW), D = published DE residual load - 8 GW (the curves' demand), nb =
marketmodel.neighbour_imports of the neighbours' day-ahead residual-load forecasts, with the series not published by
the gate (nb_forecasts.LATE) held at their mean. Outages are left out (notices exist, but available capacity as of
each gate is not built), so this is a tightness index, not the agenda's headroom H.

Fixed before scoring:
  * threshold tau on FIT only, by classification: the tau that maximises F1 for "price > 2 L" over FIT quarter hours
    (grid: FIT quantiles 0.50..0.995). Not by forecast error.
  * regime forecast: control core forecast where I < tau, control + neighbour term (nb_core_bt) where I >= tau.
    Both are scarcity_bt.forecast cores (7-day-mean level, published DE residual load).
  * criterion: HELD upper 95% bound of the difference to the control <= +0.05; EXT better than the control; EXT
    without 2026-12-03 not worse. HELD has been scored many times in this series: exploratory.
  * reported: precision and recall of the trigger, share of quarter hours triggered, and the daily level error of the
    control core against the change of the neighbour term (day mean minus mean of the past 7 days), by period and
    trigger on/off.
usage: LAB_SP=... python lab/market/headroom_bt.py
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
new = MM.neighbour_imports(pd.read_parquet(f"{SP}/entsoe/neighbours/nb_rl_drop.parquet")[S.NB].reindex(f.index).to_numpy())
nb = f.nb.to_numpy().copy()
ok = np.isfinite(new)
nb[ok] = new[ok]
f["nb"] = pd.Series(nb, index=f.index).fillna(0.0)
f["I"] = f.D - f.nb
f["tight"] = f.p > 2 * f.L

# threshold on FIT by F1
fit = f[(f.period == "FIT") & f.I.notna() & f.p.notna()]
best = None
for q in [0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 0.925, 0.95, 0.975, 0.99, 0.995]:
    t = fit.I.quantile(q)
    pr = (fit.I >= t)
    tp = (pr & fit.tight).sum()
    prec, rec = tp / max(pr.sum(), 1), tp / max(fit.tight.sum(), 1)
    f1 = 2 * prec * rec / max(prec + rec, 1e-9)
    print(f"  FIT q {q:.3f} tau {t:5.1f} GW: precision {prec:.2f} recall {rec:.2f} F1 {f1:.3f}")
    if best is None or f1 > best[0]:
        best = (f1, q, t)
tau = best[2]
print(f"tau = {tau:.1f} GW (FIT quantile {best[1]}), F1 {best[0]:.3f}")
f["on"] = f.I >= tau

ctl = S.forecast(f, S.Curve())
wnb = S.forecast(f, WithNeighbours())
reg = ctl.where(~f.on, wnb)
preds = {"control": ctl, "neighbour term always": wnb, "regime": reg}
dm = pd.DataFrame({k: S.daily_mae(f, v) for k, v in preds.items()})
per = f.groupby("date").period.first().reindex(dm.index)
d = pd.Timestamp("2026-12-03")
for P in ("FIT", "HELD", "EXT"):
    m = per == P
    s = f[f.period == P]
    tp = (s.on & s.tight).sum()
    print(f"\n{P}: {int(m.sum())} days; triggered q.h. {s.on.mean():.3f}; trigger precision {tp / max(s.on.sum(), 1):.2f}, "
          f"recall {tp / max(s.tight.sum(), 1):.2f} (tight q.h. {int(s.tight.sum())})")
    for k in dm.columns:
        ci = "" if k == "control" else " vs control %+.3f [%+.3f, %+.3f]" % S.block_ci(dm.loc[m, k] - dm.loc[m, "control"])
        tq = ((preds[k] - f.p).abs() / 10)[(f.period == P) & f.tight].mean()
        print(f"  {k:22s} MAE {dm.loc[m, k].mean():.3f}{ci}; tight q.h. {tq:.2f}; without 12-03 {dm.loc[m, k].drop(d, errors='ignore').mean():.3f}")
sel = f.date == d
print("\n2026-12-03: triggered q.h. %.2f; actual mean %.1f; " % (f.on[sel].mean(), f.p[sel].mean() / 10) + "; ".join(
    f"{k} mean {preds[k][sel].mean() / 10:.1f} MAE {dm.loc[d, k]:.2f}" for k in preds))

# diagnostic: daily level error of the control core vs change of the neighbour term
curve = S.Curve()
sh = pd.Series(curve.shift(f.D, f.p, f.L, f.nb), index=f.index)
sh = sh.where(np.isfinite(sh))
first = f.groupby("date").apply(lambda g: g.index[0])
idx = pd.DatetimeIndex(first.tolist())
lv = sh.rolling(S.LEVEL, min_periods=S.LEVEL // 2).mean().shift(1).reindex(idx)
nbp = f.nb.rolling(S.LEVEL, min_periods=S.LEVEL // 2).mean().shift(1).reindex(idx)
day = pd.DataFrame({"err": sh.groupby(f.date).mean() - pd.Series(lv.to_numpy(), index=first.index),
                    "dnb": f.nb.groupby(f.date).mean() - pd.Series(nbp.to_numpy(), index=first.index),
                    "on": f.on.groupby(f.date).mean() > 0.25, "period": f.groupby("date").period.first()}).dropna()
print("\nlevel error of the control core (actual - 7-day mean shift, GW) on the change of the neighbour term:")
print("(the term adds dnb to supply, so it is right when the level error moves one for one with dnb, slope +1)")
for P in ("FIT", "HELD", "EXT"):
    for on in (False, True):
        x = day[(day.period == P) & (day.on == on)]
        if len(x) > 5:
            c = np.polyfit(x.dnb, x.err, 1)
            print(f"  {P:4s} trigger {'on ' if on else 'off'} ({len(x):3d} days, > 25% of q.h.): slope {c[0]:+.2f}, corr {np.corrcoef(x.dnb, x.err)[0, 1]:+.2f}")
