"""
Shape recalibration of the market curves: fuel blocks at their average availability (docs/results/P/SHAPE_AVAIL.md;
follows docs/results/P/OUTAGES.md, where it was a FIT-only side finding: -0.018 [-0.031, -0.005] ct/kWh).

Fixed before HELD or EXT was scored for this variant:
  * variant: each fuel block of the control curves (marketmodel.PARAMETERS, fitted on FIT) scaled by a constant
    a_f = FIT mean of 1 - U_f / CAPACITY_f, with U_f the gate-time unavailable capacity of outage_build.py (series
    gatex: version of each A80 notice in force at the gate, non-market units removed). The constants are computed
    on FIT only and printed. Same scaling in the shift history and in the clearing; everything else is the control's
    core forecast (scarcity_bt.forecast: 7-day-mean level, published DE residual load);
  * one variant only, scored once on HELD (343 days) and EXT (24 days) against the control;
  * criterion: HELD better than the control with a 95% interval (7-day blocks) excluding zero; EXT not worse than the
    control; EXT without 2026-12-03 not worse. HELD has been scored many times in this series for other variants, so
    its result is exploratory;
  * reported as well: FIT (where the variant was found), HELD tight quarter hours (p > 2 L), HELD by month, the
    average slope of the clearing price in demand at the forecast (EUR/MWh per GW) for control and variant.
usage: LAB_SP=... venv/bin/python lab/market/shape_bt.py
"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scarcity_bt as S  # noqa: E402
from scarcity_bt import MM, P  # noqa: E402

SP = os.path.realpath(os.environ["LAB_SP"])
FUELS = ("lignite", "coal", "gas")
D1203 = pd.Timestamp("2026-12-03")


class Shape(S.Curve):
    def __init__(self, a):
        super().__init__()
        self.a = a

    def supply(self, p, L, nb):
        tot = sum(S.fuel_block(f, p, L) * self.a[f] for f in FUELS)
        return tot + S.imports_control(p, L) + S.storage(p, L) + P["unmeasured"]


def slope(f, curve, pred):
    """d price / d demand at the forecast, EUR/MWh per GW (finite difference of the clearing)"""
    m = pred.notna().to_numpy()
    D, L = f.D.to_numpy()[m], f.L.to_numpy()[m]
    pr = pred.to_numpy()[m]
    extra = D - (curve.supply(pr, L, 0.0) - S.stopped(pr))        # the shift that clears at the forecast
    up = curve.clear(D + 0.5, L, 0.0, extra)
    dn = curve.clear(D - 0.5, L, 0.0, extra)
    return pd.Series(up - dn, index=f.index[m])


def main():
    f = S.load()
    U = pd.read_parquet(f"{SP}/outages/unavail_qh.parquet").reindex(f.index)
    fit = (f.period == "FIT").to_numpy()
    a = {k: float(np.clip(1 - U[f"{k}_gatex"].to_numpy()[fit] / MM.CAPACITY[k], 0.05, 1).mean()) for k in FUELS}
    print("availability constants (FIT mean, gate-time): " + ", ".join(f"{k} {v:.3f}" for k, v in a.items()))
    ctl, var = S.forecast(f, S.Curve()), S.forecast(f, Shape(a))
    chk = (S.forecast(f, Shape({k: 1.0 for k in FUELS})) - ctl).abs().max()
    print(f"check: Shape at availability 1 equals the control, max abs diff {chk:.2e}")
    dm = pd.DataFrame({"control": S.daily_mae(f, ctl), "shape": S.daily_mae(f, var)})
    per = f.groupby("date").period.first().reindex(dm.index)
    tight = f.p > 2 * f.L
    for Pn in ("FIT", "HELD", "EXT"):
        m = per == Pn
        d = dm.loc[m, "shape"] - dm.loc[m, "control"]
        e = lambda x: ((x - f.p).abs() / 10)[(f.period == Pn) & tight].mean()  # noqa: E731
        print(f"\n{Pn}: {int(m.sum())} days; control {dm.loc[m, 'control'].mean():.3f}, shape {dm.loc[m, 'shape'].mean():.3f}, "
              "difference %+.3f [%+.3f, %+.3f]" % S.block_ci(d)
              + f"; days better {int((d < 0).sum())}/{len(d.dropna())}; tight q.h. {e(ctl):.2f} -> {e(var):.2f}; "
              f"without 12-03: {dm.loc[m, 'control'].drop(D1203, errors='ignore').mean():.3f} -> "
              f"{dm.loc[m, 'shape'].drop(D1203, errors='ignore').mean():.3f}")
    h = dm[per == "HELD"]
    mon = (h["shape"] - h["control"]).groupby(h.index.to_period("M")).mean()
    print("\nHELD by month (shape - control): " + ", ".join(f"{k} {v:+.3f}" for k, v in mon.items()))
    for n, c, p in (("control", S.Curve(), ctl), ("shape", Shape(a), var)):
        sl = slope(f, c, p)
        print(f"slope of price in demand at the forecast, HELD median {sl[f.period == 'HELD'].median():.2f} EUR/MWh per GW ({n})")
    sel = f.date == D1203
    print(f"\n2026-12-03: actual mean {f.p[sel].mean() / 10:.1f}; control mean {ctl[sel].mean() / 10:.1f} MAE {dm.loc[D1203, 'control']:.2f}; "
          f"shape mean {var[sel].mean() / 10:.1f} MAE {dm.loc[D1203, 'shape']:.2f}")


if __name__ == "__main__":
    main()
