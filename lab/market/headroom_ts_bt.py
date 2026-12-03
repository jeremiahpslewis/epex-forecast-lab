"""
Headroom regime with the live route's Timestral level (docs/results/P/HEADROOM_REGIME.md, section "Timestral level").

Same regime as headroom_bt.py (tightness index I = D - nb, late neighbour series held at their mean, tau fixed on FIT by
F1 for price > 2 L), but the level comes from Timestral as in route1_bt.py (control curves, 8192 qh of shift history,
published residual load - 8 GW as covariate, weekday categorical, median).
  * control: route1_bt's "control" forecasts (stored in $LAB_SP/scarcity/route1_*.parquet);
  * regime: the control where I < tau; where I >= tau, a second Timestral forecast whose shift history excludes the
    neighbour term (marketmodel.supply_shift(..., neighbours=nb)) and which clears with the day's nb.
    Days without any triggered quarter hour are identical to the control and are not rerun.
Days: route1_bt's (every second HELD day, every EXT day). Criterion (fixed before scoring, as headroom_bt): HELD upper
95% bound <= +0.05; EXT better than the control; EXT without 2026-12-03 not worse. HELD exploratory.
usage: LAB_SP=... tsvenv/bin/python lab/market/headroom_ts_bt.py run     (writes $LAB_SP/scarcity/headroom_ts.parquet)
       LAB_SP=... venv/bin/python lab/market/headroom_ts_bt.py score
"""
import glob
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import route1_bt as R1  # noqa: E402
import scarcity_bt as S  # noqa: E402
from scarcity_bt import MM, P, CARBON  # noqa: E402

SP = os.path.realpath(os.environ["LAB_SP"])
GRID = [0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 0.925, 0.95, 0.975, 0.99, 0.995]


def frame():
    f = S.load()
    new = MM.neighbour_imports(pd.read_parquet(f"{SP}/entsoe/neighbours/nb_rl_drop.parquet")[S.NB].reindex(f.index).to_numpy())
    nb = f.nb.to_numpy().copy()
    ok = np.isfinite(new)
    nb[ok] = new[ok]
    f["nb"] = pd.Series(nb, index=f.index).fillna(0.0)
    f["I"] = f.D - f.nb
    f["tight"] = f.p > 2 * f.L
    fit = f[(f.period == "FIT") & f.I.notna() & f.p.notna()]
    best = None
    for q in GRID:                      # same selection as headroom_bt.py
        t = fit.I.quantile(q)
        pr = fit.I >= t
        tp = (pr & fit.tight).sum()
        prec, rec = tp / max(pr.sum(), 1), tp / max(fit.tight.sum(), 1)
        f1 = 2 * prec * rec / max(prec + rec, 1e-9)
        if best is None or f1 > best[0]:
            best = (f1, t)
    f["on"] = f.I >= best[1]
    return f, best[1]


def days(f):
    allday = sorted(set().union(*[set(R1.days_for(p, f)) for p in ("held0", "held1", "held2", "ext")]))
    trig = set(f.loc[f.on, "date"].unique())
    return allday, [d for d in allday if d in trig]


def run():
    import torch
    from timestral import TimestralForecaster
    torch.set_num_threads(max(1, (os.cpu_count() or 2)))
    fc = TimestralForecaster.from_pretrained(R1.MODEL, revision=R1.REVISION)
    f, tau = frame()
    allday, todo = days(f)
    print(f"tau {tau:.1f} GW; {len(allday)} route1 days, {len(todo)} with a triggered quarter hour", flush=True)
    sh = MM.supply_shift(f.D.to_numpy(), f.p.to_numpy(), f.gas.to_numpy(), CARBON, neighbours=f.nb.to_numpy(), parameters=P)
    wd = f.index.tz_convert("Europe/Berlin").weekday.to_numpy().astype(float)
    rows, t0 = [], time.time()
    for d in todo:
        pos = np.flatnonzero((f.date == d).to_numpy())
        first, last = pos[0], pos[-1] + 1
        lo = max(0, first - R1.CONTEXT)
        dem = pd.Series(f.D.to_numpy()[lo:last]).ffill().bfill().to_numpy()
        with torch.no_grad():
            out = fc.forecast(sh[lo:first].astype(float)[None, None, :], prediction_length=last - first,
                              known_covariates=dem[None, None, :], categorical_known_covariates=wd[lo:last][None, None, :])
        lvl = np.asarray(out.median, float)[0, 0]
        pr = MM.clearing_price(f.D.to_numpy()[first:last], f.gas.to_numpy()[first:last], CARBON, shift=lvl,
                               neighbours=f.nb.to_numpy()[first:last], parameters=P)
        rows.append(pd.DataFrame({"time": f.index[first:last], "pred_nb": pr}))
        print(f"{pd.Timestamp(d).date()} done, {time.time() - t0:.0f}s", flush=True)
    pd.concat(rows).to_parquet(f"{S.OUT}/headroom_ts.parquet")


def score():
    f, tau = frame()
    x = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f"{S.OUT}/route1_*.parquet")) if "_lim" not in p])
    ctl = x[x.variant == "control"].set_index("time").pred
    nbp = pd.read_parquet(f"{S.OUT}/headroom_ts.parquet").set_index("time").pred_nb
    g = f.reindex(ctl.index)
    on = g.on.to_numpy()
    reg = ctl.copy()
    alt = nbp.reindex(ctl.index)
    reg[on] = alt[on]
    pv = pd.DataFrame({"control (Timestral)": ctl, "regime (Timestral)": reg})
    ae = (pv.sub(g.p, axis=0).abs() / 10).assign(date=g.date, period=g.period, tight=g.tight)
    d = pd.Timestamp("2026-12-03")
    print(f"tau {tau:.1f} GW; missing regime values on triggered q.h.: {int(alt[on].isna().sum())}")
    for per in ("HELD", "EXT"):
        a = ae[ae.period == per]
        dm = a.groupby("date")[list(pv.columns)].mean()
        s = g[g.period == per]
        tp = (s.on & s.tight).sum()
        print(f"\n{per}: {len(dm)} days; triggered q.h. {s.on.mean():.3f}; precision {tp / max(s.on.sum(), 1):.2f}, recall {tp / max(s.tight.sum(), 1):.2f}")
        for k in pv.columns:
            ci = "" if k.startswith("control") else " vs control %+.3f [%+.3f, %+.3f]" % S.block_ci(dm[k] - dm["control (Timestral)"])
            print(f"  {k:20s} MAE {dm[k].mean():.3f}{ci}; tight q.h. {a.loc[a.tight, k].mean():.2f}; without 12-03 {dm[k].drop(d, errors='ignore').mean():.3f}")
    sel = g.date == d
    if sel.any():
        print("\n2026-12-03: triggered %.2f; actual mean %.1f; " % (g.on[sel].mean(), g.p[sel].mean() / 10) + "; ".join(
            f"{k} mean {pv.loc[sel, k].mean() / 10:.1f} MAE {ae.loc[sel, k].mean():.2f}" for k in pv.columns))


if __name__ == "__main__":
    run() if sys.argv[1] == "run" else score()
