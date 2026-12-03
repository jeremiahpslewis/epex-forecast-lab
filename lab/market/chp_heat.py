"""
Heat-bound CHP (docs/results/P/STRUCTURAL_AGENDA.md section 5, step 2): how much gas plant runs whatever the price, as a
function of temperature?

Hourly, DE: gas output (Energy-Charts "Fossil gas", GW), mean temperature over the 8 DE weather points of the app's
weather store, price, cost index L = marketmodel.cost_index(gas, 75). "Out of the money" hours: price below 1.0 * L (no
gas plant covers its fuel and carbon cost from the power price alone; the market model's gas cost factor is 1.37 * L,
the recalibrated one 0.86-1.10 * L). Gas output in those hours is heat-bound or otherwise must-run.
Fits on those hours: gas output = a + b * HDD, HDD = max(0, 15 - T) in degrees C; quantile 10, 50, 90 (linear
programming free: iteratively reweighted least absolute deviations would do, but a binned table is clearer).
usage: LAB_SP=... python lab/market/chp_heat.py
"""
import glob
import gzip
import json
import os
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
from predictor.model import marketmodel as MM  # noqa: E402

SP = os.path.realpath(os.environ["LAB_SP"])
parts = []
for fn in sorted(glob.glob(f"{SP}/spike/pp*.json")):
    d = json.load(open(fn))
    ci = pd.to_datetime(d["unix_seconds"], unit="s", utc=True)
    parts.append(pd.DataFrame({c["name"]: c["data"] for c in d["production_types"]}, index=ci).astype(float) / 1000)
A = pd.concat(parts).sort_index()
A = A[~A.index.duplicated(keep="last")]


def store(path, key):
    d = json.load(gzip.open(path))
    if key is None:
        return pd.DataFrame({k: pd.Series({pd.Timestamp(int(t), unit="ms", tz="UTC"): v for t, v in col.items()}) for k, col in d.items()})
    return pd.Series({pd.Timestamp(int(t), unit="ms", tz="UTC"): v for t, v in d[key].items()})


w = store(f"{SP}/live/stores/weather_v2_DE_LU.json.gz", None)
temp = w[[c for c in w.columns if c.startswith("temp_")]].mean(axis=1)
price = store(f"{SP}/live/score/prices_v3_DE_LU.json.gz", "price") * 10
gas = store(f"{SP}/live/stores/gasprices_the_v1_DE_LU.json.gz", "gasprice").sort_index()
f = pd.DataFrame({"G": A["Fossil gas"], "price": price}).resample("1h").mean()
f["T"] = temp.resample("1h").mean().reindex(f.index)
f["gas"] = gas.resample("1h").last().ffill().reindex(f.index).ffill()
f = f.dropna()
f["L"] = MM.cost_index(f.gas, 75.0)
f["hdd"] = np.maximum(0.0, 15.0 - f["T"])
otm = f[f.price < 1.0 * f.L]
print(f"{len(f)} hours {f.index.min():%Y-%m-%d}..{f.index.max():%Y-%m-%d}; out of the money (price < L): {len(otm)}")
bins = pd.cut(otm["T"], [-15, -5, 0, 5, 10, 15, 20, 35])
tab = otm.groupby(bins, observed=True).G.describe(percentiles=[0.1, 0.5, 0.9])[["count", "10%", "50%", "90%"]]
print(tab.round(2).to_string())
for q in (0.1, 0.5):
    # least-absolute-deviation style fit via IRLS for the quantile
    Xm = np.column_stack([np.ones(len(otm)), otm.hdd])
    b = np.linalg.lstsq(Xm, otm.G, rcond=None)[0]
    for _ in range(100):
        r = otm.G.to_numpy() - Xm @ b
        wgt = np.where(r >= 0, q, 1 - q) / np.maximum(np.abs(r), 1e-3)
        b = np.linalg.lstsq(Xm * np.sqrt(wgt)[:, None], otm.G.to_numpy() * np.sqrt(wgt), rcond=None)[0]
    print(f"quantile {q}: G = {b[0]:.2f} + {b[1]:.3f} * HDD (GW; HDD = max(0, 15 - T))")
print("model gas must-run: %.2f GW" % (MM.PARAMETERS["gas_mustrun"] * MM.CAPACITY["gas"]))
mon = f.assign(m=f.index.to_period("M")).groupby("m").agg(T=("T", "mean"), G=("G", "mean"), otm_share=("price", lambda s: 0))
mon["otm_share"] = (f.price < f.L).groupby(f.index.to_period("M")).mean()
mon["G_otm_median"] = otm.G.groupby(otm.index.to_period("M")).median()
print(mon.round(2).to_string())
