"""ICON vs IFS weather regimes on the CF-PANEL strict panel (research only).

Reads the panel saved in scratch by lab/research/cf/panel/load_panel.py and prints
daily and regime aggregates only (no QH prices or errors leave scratch).
Usage: python panel_regimes.py $CFR_SP/panel_strict.parquet
"""
import sys
import numpy as np
import pandas as pd

P = pd.read_parquet(sys.argv[1])
g = P.groupby(level=0)
d = pd.DataFrame({
    "alpha": g.apply(lambda x: np.median(x["champion.blend"] - x["actual"])),
    "mae": g.apply(lambda x: (x["champion.blend"] - x["actual"]).abs().mean()),
    "rl": g.apply(lambda x: (x["champion.rl_trees_GW"] - x["tso_rl_GW"]).mean()),
    "wind": g.apply(lambda x: (x["champion.rl_base_tso_wind_GW"] - x["tso_wind_GW"]).mean()),
    "load": g.apply(lambda x: (x["champion.rl_base_tso_load_GW"] - x["tso_load_GW"]).mean()),
    "solar": g.apply(lambda x: (x["champion.rl_base_tso_solar_GW"] - x["tso_solar_GW"]).mean()),
})
d.index = pd.to_datetime(d.index)
rng = np.random.default_rng(0)


def ci(x, B=4000):
    x = np.asarray(x)
    b = [x[rng.integers(0, len(x), len(x))].mean() for _ in range(B)]
    return f"{x.mean():+.2f} [{np.percentile(b, 2.5):+.2f},{np.percentile(b, 97.5):+.2f}]"


R = {
    "ICON 11-23..12-02": d.loc["2026-11-23":"2026-12-02"],
    "IFS 12-04..12-22": d.loc["2026-12-04":"2026-12-22"],
    "IFS 12-07..12-22 (no outliers)": d.loc["2026-12-07":"2026-12-22"],
    "IFS 12-07..12-13": d.loc["2026-12-07":"2026-12-13"],
    "IFS 12-14..12-22": d.loc["2026-12-14":"2026-12-22"],
}
for k, x in R.items():
    print(f"{k:32s} n={len(x):2d} wind {ci(x.wind)} load {ci(x.load)} solar {x.solar.mean():+.2f} "
          f"RL {ci(x.rl)} alpha {ci(x.alpha)} MAE {x.mae.mean():.2f}")
a, b = R["ICON 11-23..12-02"], R["IFS 12-07..12-22 (no outliers)"]
for c in ["wind", "load", "rl", "alpha"]:
    u, v = a[c].values, b[c].values
    bs = [v[rng.integers(0, len(v), len(v))].mean() - u[rng.integers(0, len(u), len(u))].mean() for _ in range(4000)]
    print(f"IFS-ICON {c}: {v.mean()-u.mean():+.2f} [{np.percentile(bs,2.5):+.2f},{np.percentile(bs,97.5):+.2f}]")
