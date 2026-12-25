"""ICON return dry run: live-path forecasts with native ICON vs IFS-only, same days and code (aggregates only).
Usage: python dry_summary.py SCRATCH  (reads SCRATCH/{dry2,dry2_ifs}/runs/<member>/<D>.npz, prices and TSO from scratch)"""
import sys
import numpy as np
import pandas as pd

S = sys.argv[1]
price = pd.read_parquet(f"{S}/cfr/ec/price_DE.parquet")
price = price.iloc[:, 0] if isinstance(price, pd.DataFrame) else price
tso = pd.read_parquet(f"{S}/cfr/ec/tso.parquet")
days = ["2026-12-23", "2026-12-24", "2026-12-25"]
rows = []
for m in ("champion", "matched", "matchedifs"):
    for d in days:
        r = {"member": m, "D": d}
        for arm in ("dry2", "dry2_ifs"):
            try:
                z = np.load(f"{S}/{arm}/runs/{m}/{d}.npz", allow_pickle=True)
            except FileNotFoundError:
                continue
            idx = pd.DatetimeIndex(pd.to_datetime(z["idx"], unit="us", utc=True))
            act = price.reindex(idx).to_numpy(float)
            t = tso.reindex(idx)
            a = "nat" if arm == "dry2" else "ifs"
            r[f"blend_{a}"] = np.nanmean(z["issued"])
            r[f"mae_{a}"] = np.nanmean(np.abs(z["issued"] - act)) if np.isfinite(act).any() else np.nan
            r[f"rl_{a}"] = np.nanmean(z["rl_trees"])                       # GW
            w = "rlc_ifsapp_tso_wind" if m == "matchedifs" else "rlc_base_tso_wind"
            r[f"wind_{a}"] = np.nanmean(z[w])                              # GW
            tw = (t["wind_onshore"] + t["wind_offshore"]).to_numpy(float) / 1000
            r[f"wind_err_{a}"] = np.nanmean(z[w] - tw) if np.isfinite(tw).any() else np.nan
            if m == "matchedifs":
                r[f"ifs_complete_{a}"] = float(np.nanmean(z["rlc_ifs_complete"]))
        rows.append(r)
T = pd.DataFrame(rows)
T["dlevel"] = T.blend_nat - T.blend_ifs
T["dmae"] = T.mae_nat - T.mae_ifs
T["drl"] = T.rl_nat - T.rl_ifs
T["dwind"] = T.wind_nat - T.wind_ifs
pd.set_option("display.width", 200)
print(T[["member", "D", "dlevel", "dmae", "mae_nat", "mae_ifs", "drl", "dwind", "wind_err_nat", "wind_err_ifs"] + [c for c in T if c.startswith("ifs_complete")]].round(3).to_string(index=False))
print("\nmeans over days:")
print(T.groupby("member")[["dlevel", "dmae", "mae_nat", "mae_ifs", "drl", "dwind"]].mean().round(3).to_string())
