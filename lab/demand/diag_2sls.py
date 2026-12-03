"""
Classical 2SLS diagnostics for the demand IV (docs/results/P/DEMAND_IV.md): day fixed effects (within-day demeaning),
day-clustered standard errors, first-stage F of the excluded instruments for price. Same frame and design as
elasticity_iv.py; compares instrument sets and hours to locate violations of the exclusion restriction.
usage: LAB_SP=... python lab/demand/diag_2sls.py
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
import elasticity_iv as E
f0 = pd.read_parquet(f"{E.OUT}/frame.parquet")
def tsls(f, zcols, y, label):
    Z, W, X, day, zn = E.design(f)
    Z = Z[:, [zn.index(c) for c in zcols]]
    dm = lambda M: M - pd.DataFrame(M).groupby(day).transform("mean").to_numpy()
    Xd, Wd, Zd = dm(X), dm(W), dm(Z); yd = dm(f[y].to_numpy()[:, None])[:, 0]
    I = np.column_stack([Wd, Zd]); Xh = I @ np.linalg.lstsq(I, Xd, rcond=None)[0]
    M = np.column_stack([Xh, Wd]); b = np.linalg.lstsq(M, yd, rcond=None)[0]
    # day-clustered SE
    r = yd - np.column_stack([Xd, Wd]) @ b
    Mi = np.linalg.pinv(M.T @ M); g = pd.DataFrame(M * r[:, None]).groupby(day).sum().to_numpy()
    se = np.sqrt(np.diag(Mi @ (g.T @ g) @ Mi))[:2]
    # first-stage F for price (within)
    def rss(A):
        c = np.linalg.lstsq(A, Xd[:, 0], rcond=None)[0]; return ((Xd[:, 0] - A @ c) ** 2).sum()
    F = ((rss(Wd) - rss(I)) / Zd.shape[1]) / (rss(I) / (len(f) - I.shape[1]))
    print(f"{label:42s} n={len(f):5d} F={F:7.1f}  beta1 {b[0]:+.2f} ({se[0]:.2f})  beta2 {b[1]:+.2f} ({se[1]:.2f})  above-knee hrs {(X[:,1]>0).sum()}")
loc = f0.index.tz_localize("UTC").tz_convert("Europe/Berlin")
night = f0[(loc.hour < 6) | (loc.hour >= 20)]
allz = ["wind", "solar", "wind2", "wind_solar", "hinge50", "hinge58"]
for y in ("dev", "exp", "pump"):
    print("==", y)
    tsls(f0, allz, y, "all hours, all instruments")
    tsls(f0, ["wind", "wind2", "hinge50", "hinge58"], y, "all hours, no solar instruments")
    tsls(night, ["wind", "wind2", "hinge50", "hinge58"], y, "night (20-06), wind + hinges")
    tsls(night, ["wind", "wind2"], y, "night, wind only")
