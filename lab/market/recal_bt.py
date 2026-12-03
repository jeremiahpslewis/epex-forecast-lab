"""
Backtest: monthly recalibration of the market model's gas and import blocks (docs/results/P/RECAL_CURVES.md).

Why: the control's supply shift drifted from about -2 GW to -8..-14 GW as the gas price rose from about 30 to 85-90
EUR/MWh in 2026 (docs/results/P/SCARCITY_CURVES.md). The curves were fitted on March 2024 .. November 2025.

Protocol (fixed before any recalibrated forecast was scored):
  * frame, inputs and the core forecast exactly as scarcity_bt.py (slim inputs, published residual load, level = mean
    shift of the 7 days before D, MAE in ct/kWh, 7-day block intervals);
  * at the first day of each month M from 2025-12 to 2026-12, the blocks are refitted on the W days before M (local),
    with W = 90 (main) and W = 180 (robustness):
      - gas block on observed gas output (least squares): gas_cost_factor, gas_mustrun, gas_responsive
        (gas_width and the 33 GW capacity are kept);
      - import block on observed net imports (linear least squares after the price step): import_level, import_slope;
    every other parameter stays as in marketmodel.PARAMETERS;
  * the month's curve is used for both the shift history (the 7 days before each day) and the clearing of the day;
  * scored on HELD (2025-12-01 .. 2026-11-08) and EXT (2026-11-09 .. 12-03), against the control.
Success criterion (stated in advance): the monthly mean shift no longer drifts with the gas price, and the HELD MAE is
not worse than the control's.
usage: python lab/market/recal_bt.py   (under a minute)
"""
import os
import sys

import numpy as np
import pandas as pd
from scipy.optimize import least_squares
from scipy.special import ndtr

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scarcity_bt as S  # noqa: E402
from scarcity_bt import MM, P, CARBON  # noqa: E402

MONTHS = pd.period_range("2025-12", "2026-12", freq="M")


def refit(f, start, days):
    g = f[(f.date < start) & (f.date >= start - pd.Timedelta(days=days))]
    par = dict(P)
    gg = g.dropna(subset=["p", "g_gas"])
    cap = MM.CAPACITY["gas"]

    def gas_res(th):
        k, m, r = th
        return cap * (m + (1 - m) * r * ndtr((gg.p / (k * gg.L) - 1.0) / P["gas_width"])) - gg.g_gas
    sol = least_squares(gas_res, x0=[P["gas_cost_factor"], P["gas_mustrun"], P["gas_responsive"]],
                        bounds=([0.3, 0.0, 0.0], [3.0, 0.9, 1.0]))
    par["gas_cost_factor"], par["gas_mustrun"], par["gas_responsive"] = map(float, sol.x)
    gx = g.dropna(subset=["p", "x"])
    y = gx.x + S.step(gx.p)
    A = np.vstack([np.ones(len(gx)), gx.p / gx.L - 1.0]).T
    (lvl, slope), *_ = np.linalg.lstsq(A, y.to_numpy(), rcond=None)
    par["import_level"], par["import_slope"] = float(lvl), float(slope)
    return par, len(gg), len(gx)


def forecast_month(f, par, month):
    """core forecast for the days of one month with one parameter set (shift history computed with the same set)"""
    sh = pd.Series(MM.supply_shift(f.D, f.p, f.gas, CARBON, parameters=par), index=f.index)
    level = sh.where(np.isfinite(sh)).rolling(S.LEVEL, min_periods=S.LEVEL // 2).mean().shift(1)
    first = f.groupby("date").apply(lambda g: g.index[0])
    lvl = pd.Series(level.reindex(pd.DatetimeIndex(first.tolist())).to_numpy(), index=first.index).reindex(f.date).to_numpy()
    sel = (f.date.dt.to_period("M") == month).to_numpy() & np.isfinite(lvl) & f.D.notna().to_numpy() & f.p.notna().to_numpy()
    out = pd.Series(np.nan, index=f.index)
    out[sel] = MM.clearing_price(f.D.to_numpy()[sel], f.gas.to_numpy()[sel], CARBON, shift=lvl[sel], parameters=par)
    return out, sh


def main():
    os.makedirs(S.OUT, exist_ok=True)
    f = S.load()
    scored = f.period.isin(["HELD", "EXT"])
    preds, shifts, pars = {}, {}, []
    for name, days in (("control", None), ("recal 90 d", 90), ("recal 180 d", 180)):
        pr = pd.Series(np.nan, index=f.index)
        sh_all = pd.Series(np.nan, index=f.index)
        for m in MONTHS:
            if days is None:
                par = dict(P)
            else:
                par, ng, nx = refit(f, m.start_time, days)
                pars.append({"variant": name, "month": str(m), "n_gas": ng, "n_imp": nx,
                             **{k: par[k] for k in ("gas_cost_factor", "gas_mustrun", "gas_responsive", "import_level", "import_slope")}})
            p_m, sh = forecast_month(f, par, m)
            pr = pr.fillna(p_m)
            inm = f.date.dt.to_period("M") == m
            sh_all[inm] = sh[inm]
        preds[name], shifts[name] = pr, sh_all
    pd.DataFrame(preds).to_parquet(f"{S.OUT}/recal_preds.parquet")
    pp = pd.DataFrame(pars)
    pp.to_csv(f"{S.OUT}/recal_params.csv", index=False)
    print(pp[pp.variant == "recal 90 d"].drop(columns="variant").round(3).to_string(index=False))

    mon = f.index.tz_convert("Europe/Berlin").to_period("M")
    drift = pd.DataFrame({k: v for k, v in shifts.items()}).assign(gas=f.gas).groupby(mon).mean().loc["2025-12":]
    print("\nmean supply shift per month (GW)\n" + drift.round(2).to_string())
    print("corr(monthly mean shift, gas):", {k: round(float(drift[k].corr(drift.gas)), 2) for k in shifts})

    act = f.p
    tight = f.p / f.L > 2
    for per in ("HELD", "EXT"):
        sel = f.period == per
        dm = {k: S.daily_mae(f[sel], v[sel]) for k, v in preds.items()}
        print(f"\n{per}: {len(dm['control'])} days")
        print("| variant | MAE | vs control [95%] | tight q.h. MAE | without 2026-12-03 |")
        for k, d in dm.items():
            ci = "" if k == "control" else "%+.3f [%+.3f, %+.3f]" % S.block_ci(d - dm["control"])
            tq = ((preds[k] - act).abs()[sel & tight] / 10).mean()
            print(f"| {k} | {d.mean():.3f} | {ci} | {tq:.2f} | {d.drop(pd.Timestamp('2026-12-03'), errors='ignore').mean():.3f} |")
        if per == "HELD":
            x = pd.DataFrame(dm)
            print(x.groupby(x.index.to_period("M")).mean().round(3).to_string())
    sel = f.date == pd.Timestamp("2026-12-03")
    print("\n2026-12-03: actual mean %.1f max %.1f; " % (act[sel].mean() / 10, act[sel].max() / 10) + "; ".join(
        f"{k} mean {preds[k][sel].mean() / 10:.1f} max {preds[k][sel].max() / 10:.1f} MAE {((preds[k] - act).abs()[sel] / 10).mean():.2f}" for k in preds))
    del scored


if __name__ == "__main__":
    main()
