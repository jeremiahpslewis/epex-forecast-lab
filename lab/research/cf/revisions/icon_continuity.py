"""ICON return, continuity: native ICON-EU vs the regular-grid ICON blend, rolling series (store history), per variable.
Usage: python icon_continuity.py ROLLDIR   (files {reg,nat}_{GRID,DE}_<start>.parquet from s3_weather / native_s3 store)"""
import sys
import numpy as np
import pandas as pd

R = sys.argv[1]
for st in ("GRID", "DE"):
    for start in ("2026-10-06", "2026-11-01"):
        a = pd.read_parquet(f"{R}/reg_{st}_{start}.parquet"); b = pd.read_parquet(f"{R}/nat_{st}_{start}.parquet")
        ix = a.index.intersection(b.index)
        print(f"\n{st} {start}..  rows {len(ix)}   (native - regular)")
        for v in sorted({c.rsplit("_", 1)[0] for c in a.columns}):
            cs = [c for c in a.columns if c.rsplit("_", 1)[0] == v]
            x, y = a.loc[ix, cs].to_numpy(float), b.loc[ix, cs].to_numpy(float)
            d = y - x
            ok = ~np.isnan(d)
            m = x[ok].mean() if v != "irradiance" and v != "radiation" else x[ok][x[ok] > 0].mean()
            day = (x > 1) if v in ("irradiance", "radiation") else np.ones_like(x, bool)
            dd = d[ok & day]
            print(f"  {v:10s} mean(reg) {m:8.2f}  bias {dd.mean():+7.2f}  MAE {np.abs(dd).mean():6.2f}  "
                  f"corr {np.corrcoef(x[ok & day], y[ok & day])[0, 1]:.3f}  {'(daylight hours)' if v in ('irradiance', 'radiation') else ''}")
