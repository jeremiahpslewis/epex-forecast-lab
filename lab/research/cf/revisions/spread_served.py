"""ICON return: matchedifs's ICON-IFS wind spread features as served (replayed live path) vs the Oct/Nov ICON regime.
Served: ICON side = the replay's grid store wind_<i> (120 m) on D's hours, IFS side = ifs_live.parquet w100_<i>.
Reference: grid vintages d2 (s3_arm.py), ICON side w120, IFS side ifs w120 / 1.2**(1/7) (= w100).
Usage: python spread_served.py SCRATCH   (prints hourly 5/50/95 % per feature; aggregates only)"""
import sys
import numpy as np
import pandas as pd
sys.path.insert(0, ".")
from predictor.model.priceregion import PriceRegionName  # noqa: E402

S = sys.argv[1]; B = f"{S}/lab_sp"
reg = PriceRegionName.DE.to_region()
lats = np.array(reg.generation_latitudes + reg.generation_offshore_latitudes)
n = len(lats); ons = np.arange(n) < len(reg.generation_latitudes); north = ons & (lats >= 52.0)
F = 1.2 ** (1 / 7)


def feats(I, S_):
    d = I - S_
    return pd.DataFrame({"spread_onshore": d[:, ons].mean(1), "spread_north": d[:, north].mean(1),
                         "spread_offshore": d[:, ~ons].mean(1), "absdiff_onshore": np.abs(d[:, ons]).mean(1)})


def ref(icon_dir, ifs_dir, k=2):
    a = pd.read_parquet(f"{B}/{icon_dir}/grid_prev.parquet"); b = pd.read_parquet(f"{B}/{ifs_dir}/grid_prev.parquet")
    ix = a.index.intersection(b.index)
    return feats(np.column_stack([a.loc[ix, f"w120_{i}_d{k}"] for i in range(n)]),
                 np.column_stack([b.loc[ix, f"w120_{i}_d{k}"] for i in range(n)]) / F)


def served(arm, days):
    out = []
    for d in days:
        R = f"{S}/{arm}/cf_panel/replay/{d}"
        g = pd.read_json(f"{R}/stores/gridweather_v1_DE_LU.json.gz", compression="gzip")
        g.index = pd.to_datetime(g.index, unit="ms", utc=True) if pd.api.types.is_integer_dtype(g.index.dtype) else pd.DatetimeIndex(g.index)
        if g.index.tz is None:
            g.index = g.index.tz_localize("UTC")
        x = pd.read_parquet(f"{R}/ifs_live.parquet")
        s = pd.Timestamp(d, tz="Europe/Berlin").tz_convert("UTC"); e = s + pd.Timedelta(hours=23)
        ix = g.index[(g.index >= s) & (g.index <= e)].intersection(x.index)
        out.append(feats(np.column_stack([g.loc[ix, f"wind_{i}"] for i in range(n)]),
                         np.column_stack([x.loc[ix, f"w100_{i}"] for i in range(n)])))
    return pd.concat(out)


rows = {"Oct ICON regular (d2, 10-06..10-31)": ("oct_icon", "oct_ifs"), "Oct native (d2)": ("oct_native", "oct_ifs"),
        "Nov ICON regular (d2, 11-15..11-25)": ("arm_icon", "arm_ifs"), "Nov native (d2)": ("narm_native", "arm_ifs")}
T = {}
for k, (i, f) in rows.items():
    try:
        T[k] = ref(i, f)
    except Exception as e:  # noqa: BLE001
        print(k, "n/a:", e)
days = ["2026-12-23", "2026-12-24", "2026-12-25"]
T["served after the change (native, D 12-23..25)"] = served("dry2", days)
T["served now (IFS-only, D 12-23..25)"] = served("dry2_ifs", days)
for c in ["spread_onshore", "spread_north", "spread_offshore", "absdiff_onshore"]:
    print(f"\n{c}  (5 / 50 / 95 %, km/h)")
    for k, t in T.items():
        q = np.nanpercentile(t[c], [5, 50, 95])
        print(f"  {k:48s} {q[0]:+6.2f} {q[1]:+6.2f} {q[2]:+6.2f}   n={t[c].notna().sum()}")
lo, hi = np.nanpercentile(pd.concat([T[k] for k in T if k.startswith(("Oct ICON", "Nov ICON"))])["absdiff_onshore"], [5, 95])
for k in [k for k in T if k.startswith("served")]:
    v = T[k]["absdiff_onshore"]
    print(f"{k}: share of hours with absdiff_onshore inside the Oct/Nov ICON 5-95 % range [{lo:.2f}, {hi:.2f}]: {((v >= lo) & (v <= hi)).mean():.2f}")
