"""RL component bias by weather regime and month on the 89-day strict panel (research only; aggregates only).
Usage: python panel_regimes89.py PANEL.parquet MANIFEST.parquet"""
import sys
import numpy as np
import pandas as pd

P = pd.read_parquet(sys.argv[1]); M = pd.read_parquet(sys.argv[2])
day = pd.to_datetime(P.index.get_level_values(0) if isinstance(P.index, pd.MultiIndex) else P.index)
g = P.groupby(day.normalize() if day.tz is None else day.tz_localize(None).normalize())
rows = {}
for m in ("champion", "matched", "matchedifs"):
    for s in ("base", "matched", "ifsapp"):
        c = f"{m}.rl_{s}_tso_wind_GW"
        if c not in P or (m, s) in [("champion", "matched")]:
            continue
        for comp in ("wind", "load", "solar"):
            rows[f"{m}/{s}/{comp}"] = g.apply(lambda x: (x[f"{m}.rl_{s}_tso_{comp}_GW"] - x[f"tso_{comp}_GW"]).mean())
    rows[f"{m}/rl_trees"] = g.apply(lambda x: (x[f"{m}.rl_trees_GW"] - x["tso_rl_GW"]).mean())
    rows[f"{m}/alpha"] = g.apply(lambda x: np.median(x[f"{m}.blend"] - x["actual"]))
    rows[f"{m}/mae"] = g.apply(lambda x: (x[f"{m}.blend"] - x["actual"]).abs().mean())
d = pd.DataFrame(rows)
sh = M["icon_share_DE"]; sh.index = pd.to_datetime(sh.index)
d["share"] = sh.reindex(d.index)
rng = np.random.default_rng(0)
def ci(x):
    x = np.asarray(x.dropna());
    if len(x) < 3: return f"{x.mean():+.2f}"
    b = [x[rng.integers(0, len(x), len(x))].mean() for _ in range(3000)]
    return f"{x.mean():+.2f} [{np.percentile(b,2.5):+.2f},{np.percentile(b,97.5):+.2f}]"
out = ["outlier"] * 0
mask_out = d.index.isin(pd.to_datetime(["2026-12-03", "2026-12-04", "2026-12-05", "2026-12-06"]))
W = {
    "ICON all": d[d.share == 1],
    "ICON 09-25..10-31": d[(d.share == 1) & (d.index < "2026-11-01")],
    "ICON 11-01..12-02": d[(d.share == 1) & (d.index >= "2026-11-01")],
    "IFS all": d[d.share == 0],
    "IFS excl 12-03..06": d[(d.share == 0) & ~mask_out],
}
cols = [c for c in d.columns if c != "share"]
for c in cols:
    print(f"{c:28s} " + " | ".join(f"{k}: {ci(x[c])}" for k, x in W.items()))
print({k: len(x) for k, x in W.items()})
print("ICON-regime daily mean abs wind bias, champion base:", d[d.share == 1]["champion/base/wind"].abs().mean().round(2),
      "IFS excl:", W["IFS excl 12-03..06"]["champion/base/wind"].abs().mean().round(2))
