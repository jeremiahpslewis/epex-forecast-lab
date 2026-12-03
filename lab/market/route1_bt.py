"""
Route 1 backtest (docs/results/P/ROUTE1_TIMESTRAL.md): the market curves with the supply shift forecast by Timestral, as
the live market route does it (marketroute.py: shift history of TimestralBlend.CONTEXT quarter hours, published residual
load - 8 GW as known covariate, weekday as categorical; median forecast), instead of the 7-day mean level.

Curves: "control" (marketmodel.PARAMETERS) and "recal90" (recal_bt.refit on the 90 days before each month: steeper,
gas and import blocks refitted). The month's curve is used for the shift history and for clearing, as in recal_bt.

Protocol (fixed before any day was scored):
  * day D is forecast from the end of D-1 (last known price = D-1 23:45 local), horizon = D's quarter hours;
  * residual load: the published one for D (same for both curves; an upper bound on what is known before the gate);
  * days: every 2nd day of HELD (2025-12-01 .. 2026-11-08, starting with the first) and every day of EXT
    (2026-11-09 .. 2026-12-03); batches by --part so that a run stays under 20 minutes;
  * score: daily MAE in ct/kWh against the control with Timestral; also the core (7-day mean) forecasts of recal_bt.
usage: python lab/market/route1_bt.py --part held0|held1|held2|ext [--limit N]   (writes $LAB_SP/scarcity/route1_<part>.parquet)
       python lab/market/route1_bt.py --score
"""
import argparse
import glob
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import recal_bt as R  # noqa: E402
import scarcity_bt as S  # noqa: E402
from scarcity_bt import MM, P, CARBON  # noqa: E402

CONTEXT = 8192
MODEL, REVISION = "mistralai/Timestral-123M", "5a14728"


def month_params(f):
    out = {}
    for m in R.MONTHS:
        out[("control", m)] = dict(P)
        out[("recal90", m)] = R.refit(f, m.start_time, 90)[0]
    return out


def days_for(part, f):
    held = sorted(f.loc[f.period == "HELD", "date"].unique())[::2]
    ext = sorted(f.loc[f.period == "EXT", "date"].unique())
    if part == "ext":
        return ext
    k = int(part[-1])
    n = len(held)
    return held[k * n // 3:(k + 1) * n // 3]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--score", action="store_true")
    a = ap.parse_args()
    if a.score:
        return score()
    import torch
    from timestral import TimestralForecaster
    torch.set_num_threads(max(1, (os.cpu_count() or 2)))
    fc = TimestralForecaster.from_pretrained(MODEL, revision=REVISION)
    f = S.load()
    pars = month_params(f)
    shifts = {}
    for (v, m), par in pars.items():
        shifts[(v, m)] = MM.supply_shift(f.D.to_numpy(), f.p.to_numpy(), f.gas.to_numpy(), CARBON, parameters=par)
    wd = f.index.tz_convert("Europe/Berlin").weekday.to_numpy().astype(float)
    days = days_for(a.part, f)[: a.limit]
    rows = []
    t0 = time.time()
    for d in days:
        m = pd.Timestamp(d).to_period("M")
        pos = np.flatnonzero((f.date == d).to_numpy())
        if len(pos) == 0:
            continue
        first, last = pos[0], pos[-1] + 1
        if first < CONTEXT // 2:
            continue
        lo = max(0, first - CONTEXT)
        dem = f.D.to_numpy()[lo:last]
        if not np.isfinite(dem[first - lo:]).all():
            continue
        dem = pd.Series(dem).ffill().bfill().to_numpy()
        for v in ("control", "recal90"):
            sh = shifts[(v, m)][lo:first].astype(float)
            with torch.no_grad():
                out = fc.forecast(sh[None, None, :], prediction_length=last - first, known_covariates=dem[None, None, :],
                                  categorical_known_covariates=wd[lo:last][None, None, :])
            lvl = np.asarray(out.median, float)[0, 0]
            pr = MM.clearing_price(f.D.to_numpy()[first:last], f.gas.to_numpy()[first:last], CARBON, shift=lvl,
                                   parameters=pars[(v, m)])
            rows.append(pd.DataFrame({"time": f.index[first:last], "variant": v, "pred": pr, "shift_fc": lvl,
                                      "shift_act": shifts[(v, m)][first:last]}))
        print(f"{pd.Timestamp(d).date()} done, {time.time() - t0:.0f}s", flush=True)
    out = pd.concat(rows)
    out.to_parquet(f"{S.OUT}/route1_{a.part}{'_lim' if a.limit else ''}.parquet")


def score():
    f = S.load()
    parts = [pd.read_parquet(p) for p in sorted(glob.glob(f"{S.OUT}/route1_*.parquet")) if "_lim" not in p]
    x = pd.concat(parts)
    pv = x.pivot_table(index="time", columns="variant", values="pred")
    core = pd.read_parquet(f"{S.OUT}/recal_preds.parquet")
    pv["core control"] = core["control"].reindex(pv.index)
    pv["core recal90"] = core["recal 90 d"].reindex(pv.index)
    g = f.reindex(pv.index)
    ae = (pv.sub(g.p, axis=0).abs() / 10).assign(date=g.date, period=g.period, tight=(g.p / g.L > 2))
    for per in ("HELD", "EXT"):
        a = ae[ae.period == per]
        dm = a.groupby("date")[list(pv.columns)].mean()
        print(f"\n{per}: {len(dm)} days")
        print("| variant | MAE | vs Timestral control [95%] | tight q.h. | without 2026-12-03 |")
        for k in pv.columns:
            ci = "" if k == "control" else "%+.3f [%+.3f, %+.3f]" % S.block_ci(dm[k] - dm["control"])
            print(f"| {k} | {dm[k].mean():.3f} | {ci} | {a.loc[a.tight, k].mean():.2f} | {dm[k].drop(pd.Timestamp('2026-12-03'), errors='ignore').mean():.3f} |")
        if per == "HELD":
            print(dm.groupby(dm.index.to_period("M")).mean().round(3).to_string())
    # level error of the shift forecast
    se = x.assign(err=(x.shift_fc - x.shift_act)).dropna()
    se["date"] = f.date.reindex(pd.DatetimeIndex(se.time)).to_numpy()
    lv = se.groupby(["variant", "date"]).err.mean().groupby("variant").agg(lambda s: np.sqrt((s ** 2).mean()))
    print("\nRMS of the daily mean shift error (GW):", lv.round(2).to_dict())
    d = pd.Timestamp("2026-12-03")
    sel = g.date == d
    if sel.any():
        print("2026-12-03: actual mean %.1f; " % (g.p[sel].mean() / 10) + "; ".join(
            f"{k} mean {pv.loc[sel, k].mean() / 10:.1f} MAE {ae.loc[sel, k].mean():.2f}" for k in pv.columns))


if __name__ == "__main__":
    main()
