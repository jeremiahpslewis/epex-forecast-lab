"""
Storage test (docs/results/P/STRUCTURAL_AGENDA.md section 2a; DEMAND_IV.md "Next" 3): does pumped-storage consumption
at night depend on the day's peak price, holding the hour's own price fixed? The day-ahead auction clears all hours of a
delivery day together, so night pump bids already know that day's peak.

2SLS, hourly, night hours 00:00-06:00 local only:
  pump_h = b_own * price_h/100 + b_peak * peak_D/100 + controls + e
  peak_D = max price over 07:00-21:00 local of the same day
  instruments: wind_h, wind_h^2 (own hour), the day's max forecast residual load over 07-21 and the day's mean wind
  controls: TSO load forecast of the hour, L, hour, weekend, month (no day effects: peak_D is a day-level variable;
  standard errors clustered by day)
Expected if pumps trade the spread: b_own < 0, b_peak > 0.
usage: LAB_SP=... python lab/demand/storage_spread.py
"""
import os
import numpy as np
import pandas as pd

SP = os.path.realpath(os.environ["LAB_SP"])
f = pd.read_parquet(f"{SP}/demand/frame.parquet")
loc = f.index.tz_localize("UTC").tz_convert("Europe/Berlin")
f["d"], f["h"] = loc.date, loc.hour
f["rl"] = f.tso_load - f.wind - f.solar
day = f[(f.h >= 7) & (f.h < 21)].groupby("d").agg(peak=("price", "max"), rlmax=("rl", "max"), wmean=("wind", "mean"))
n = f[f.h < 6].join(day, on="d").dropna()
n["weekend"] = (pd.to_datetime(n.d).dt.day_of_week >= 5).astype(float)
C = pd.concat([n[["tso_load", "L", "weekend"]],
               pd.get_dummies(n.h, prefix="h", drop_first=True, dtype=float).set_index(n.index),
               pd.get_dummies(pd.to_datetime(n.d).dt.month, prefix="m", drop_first=True, dtype=float).set_index(n.index)], axis=1)
C.insert(0, "const", 1.0)
X = np.column_stack([n.price / 100, n.peak / 100])
Z = np.column_stack([n.wind, n.wind ** 2, n.rlmax, n.wmean])
Cm = C.to_numpy(float)
I = np.column_stack([Cm, Z])
Xh = I @ np.linalg.lstsq(I, X, rcond=None)[0]
for name, y in (("pump", n.pump.to_numpy()), ):
    M = np.column_stack([Xh, Cm])
    b = np.linalg.lstsq(M, y, rcond=None)[0]
    r = y - np.column_stack([X, Cm]) @ b
    Mi = np.linalg.pinv(M.T @ M)
    g = pd.DataFrame(M * r[:, None]).groupby(n.d.to_numpy()).sum().to_numpy()
    se = np.sqrt(np.diag(Mi @ (g.T @ g) @ Mi))
    ols = np.linalg.lstsq(np.column_stack([X, Cm]), y, rcond=None)[0]
    def F(j):
        def rss(A):
            c = np.linalg.lstsq(A, X[:, j], rcond=None)[0]; return ((X[:, j] - A @ c) ** 2).sum()
        return ((rss(Cm) - rss(I)) / Z.shape[1]) / (rss(I) / (len(n) - I.shape[1]))
    print(f"{name}: {len(n)} night hours, {n.d.nunique()} days; first-stage F own {F(0):.0f}, peak {F(1):.0f}")
    print(f"  2SLS b_own {b[0]:+.2f} ({se[0]:.2f})  b_peak {b[1]:+.2f} ({se[1]:.2f})  GW per 100 EUR/MWh")
    print(f"  OLS  b_own {ols[0]:+.2f}  b_peak {ols[1]:+.2f}")
    print(f"  mean night pumping {y.mean():.2f} GW; mean night price {n.price.mean():.0f}, mean peak {n.peak.mean():.0f} EUR/MWh")
