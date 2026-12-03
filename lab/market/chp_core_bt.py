"""
Does a temperature-dependent gas must-run (heat-bound CHP, lab/market/chp_heat.py) improve the market route's core
forecast? Core forecast as scarcity_bt.forecast (control curves, level = mean shift of the 7 days before D, published
residual load); variant: the level moves with heating degrees,
    level_D(q) = mean shift of the past 7 days + b * (HDD(q) - mean HDD of the past 7 days),  HDD = max(0, 15 - T)
T = mean over the 8 DE points of the app's weather store (archive values: an upper bound on a temperature forecast).
b is fitted on FIT only (2024-11..2025-11, out-of-the-money hours, median regression of gas output on HDD); b = 0.435
(all data) shown as sensitivity. Scored on HELD and EXT against the control.
usage: LAB_SP=... python lab/market/chp_core_bt.py
"""
import gzip
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scarcity_bt as S  # noqa: E402

SP = os.path.realpath(os.environ["LAB_SP"])
d = json.load(gzip.open(f"{SP}/live/stores/weather_v2_DE_LU.json.gz"))
T = pd.DataFrame({k: pd.Series({pd.Timestamp(int(t), unit="ms", tz="UTC"): v for t, v in col.items()})
                  for k, col in d.items() if k.startswith("temp_")}).mean(axis=1).sort_index()


def fit_b():
    import glob
    parts = []
    for fn in sorted(glob.glob(f"{SP}/spike/pp*.json")):
        j = json.load(open(fn))
        ci = pd.to_datetime(j["unix_seconds"], unit="s", utc=True)
        parts.append(pd.Series([c for c in j["production_types"] if c["name"] == "Fossil gas"][0]["data"], index=ci) / 1000)
    G = pd.concat(parts).sort_index()
    G = G[~G.index.duplicated(keep="last")].resample("15min").mean()
    return G


f = S.load()
f["T"] = T.reindex(f.index.union(T.index)).interpolate().reindex(f.index)
f["hdd"] = np.maximum(0.0, 15.0 - f["T"])
G = fit_b().reindex(f.index)
otm = (f.p < f.L) & G.notna() & f["T"].notna() & (f.period == "FIT")
y, X = G[otm].to_numpy(), np.column_stack([np.ones(otm.sum()), f.hdd[otm]])
b = np.linalg.lstsq(X, y, rcond=None)[0]
for _ in range(100):
    r = y - X @ b
    w = 1 / np.maximum(np.abs(r), 1e-3)
    b = np.linalg.lstsq(X * np.sqrt(w)[:, None], y * np.sqrt(w), rcond=None)[0]
b_fit = float(b[1])
print(f"b fitted on FIT out-of-the-money quarter hours ({otm.sum()}): {b_fit:.3f} GW per heating degree (intercept {b[0]:.2f})")

curve = S.Curve()
base = S.forecast(f, curve)
sh = pd.Series(curve.shift(f.D, f.p, f.L, f.nb), index=f.index)
first = f.groupby("date").apply(lambda g: g.index[0])
hm = f.hdd.rolling(S.LEVEL, min_periods=S.LEVEL // 2).mean().shift(1).reindex(pd.DatetimeIndex(first.tolist()))
hdd_past = pd.Series(hm.to_numpy(), index=first.index).reindex(f.date).to_numpy()
lm = sh.where(np.isfinite(sh)).rolling(S.LEVEL, min_periods=S.LEVEL // 2).mean().shift(1).reindex(pd.DatetimeIndex(first.tolist()))
lvl0 = pd.Series(lm.to_numpy(), index=first.index).reindex(f.date).to_numpy()
rows = {"control": base}
for name, bb in (("b fitted on FIT", b_fit), ("b = 0.435 (all data)", 0.435)):
    lvl = lvl0 + bb * (f.hdd.to_numpy() - hdd_past)
    keep = f.period.isin(("FIT", "HELD", "EXT")).to_numpy() & np.isfinite(lvl) & f.D.notna().to_numpy() & f.p.notna().to_numpy()
    pr = np.full(len(f), np.nan)
    pr[keep] = curve.clear(f.D.to_numpy()[keep], f.L.to_numpy()[keep], f.nb.fillna(0).to_numpy()[keep], lvl[keep])
    rows[name] = pd.Series(pr, index=f.index)
dm = pd.DataFrame({k: S.daily_mae(f, v) for k, v in rows.items()})
per = f.groupby("date").period.first()
# level check: does the HDD term track the actual daily shift change?
act = sh.groupby(f.date).mean()
dh = pd.Series(f.hdd.to_numpy() - hdd_past, index=f.index).groupby(f.date).mean()
err0 = act - pd.Series(lvl0, index=f.index).groupby(f.date).mean()
for P in ("FIT", "HELD", "EXT"):
    m = per.reindex(dm.index) == P
    print(f"\n{P}: {int(m.sum())} days")
    for k in dm.columns:
        ci = "" if k == "control" else " vs control %+.3f [%+.3f, %+.3f]" % S.block_ci(dm.loc[m, k] - dm.loc[m, "control"])
        print(f"  {k:22s} MAE {dm.loc[m, k].mean():.3f}{ci}")
    mm = (per == P) & err0.notna() & dh.notna()
    c = np.polyfit(dh[mm], err0[mm], 1)
    print(f"  daily level error of the 7-day mean vs HDD change: slope {c[0]:+.3f} GW per degree, corr {np.corrcoef(dh[mm], err0[mm])[0, 1]:+.2f}")
