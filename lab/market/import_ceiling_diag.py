"""
Agenda step 3, diagnostic before any forecast variant (docs/results/P/IMPORT_CEILING.md): does the before-gate import
ceiling bind on tight hours?

Hourly, 2024-03..2026-12:
  * Core import of DE = -netPos hub_DE (JAO; positive hub = export), Core maximum import = -minDE (JAO maxNetPos, final
    flow-based domain of D-1). Utilisation u = import / maximum import.
  * price convergence: |DE - zone| <= 0.1 EUR/MWh for the CC BY Core neighbours NL, AT, BE, FR (app price stores;
    DK1 is outside Core and reported separately). All four equal to DE: no Core constraint separates DE from them.
  * active constraints: number of CNEs with a non-zero shadow price per MTU (JAO bulk shadowPrices, every second day
    from 2025-09-30).
Regimes: tight = price > 2 L (L = cost index of THE gas, carbon 75), ordinary otherwise. Aggregates only.
usage: LAB_SP=... python lab/market/import_ceiling_diag.py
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


def store(zone):
    d = json.load(gzip.open(f"{SP}/live/stores/prices_v3_{zone}.json.gz"))["price"]
    return pd.Series({pd.Timestamp(int(t), unit="ms", tz="UTC"): v for t, v in d.items()}).sort_index() * 10


de = json.load(gzip.open(f"{SP}/live/score/prices_v3_DE_LU.json.gz"))["price"]
f = pd.DataFrame({"DE": pd.Series({pd.Timestamp(int(t), unit="ms", tz="UTC"): v for t, v in de.items()}).sort_index() * 10})
for z, k in (("NL", "NL"), ("AT", "AT"), ("BE", "BE"), ("FR", "FR"), ("DK1", "DK_1")):
    f[z] = store(k)
f = f.resample("1h").mean()
g = json.load(gzip.open(f"{SP}/live/stores/gasprices_the_v1_DE_LU.json.gz"))["gasprice"]
gas = pd.Series({pd.Timestamp(int(t), unit="ms", tz="UTC"): v for t, v in g.items()}).sort_index()
f["L"] = MM.cost_index(gas.resample("1h").last().ffill().reindex(f.index).ffill(), 75.0)
m = pd.read_parquet(f"{SP}/jao/mnp.parquet").resample("1h").mean()
n = pd.read_parquet(f"{SP}/jao/np.parquet").resample("1h").mean()
f["maximp"] = -m.minDE.reindex(f.index)
f["imp"] = -n.hub_DE.reindex(f.index)
f = f.loc["2024-03-01":"2026-12-04"].dropna(subset=["DE", "L", "maximp", "imp"])
f["u"] = f.imp / f.maximp
f["tight"] = f.DE > 2 * f.L
core = ["NL", "AT", "BE", "FR"]
conv = pd.concat({z: (f.DE - f[z]).abs() <= 0.1 for z in core + ["DK1"]}, axis=1)
f["conv_all_core"] = conv[core].all(axis=1)
f["conv_n_core"] = conv[core].sum(axis=1)

# active constraints from the bulk shadow prices
rows = []
for fn in sorted(glob.glob(f"{SP}/jao/bulk/shadowPrices_*.parquet")):
    x = pd.read_parquet(fn)
    tcol = [c for c in x.columns if "date" in c.lower()][0]
    scol = [c for c in x.columns if c.lower() in ("shadowprice", "shadow_price")][0]
    x = x[x[scol].abs() > 0]
    rows.append(x.groupby(pd.to_datetime(x[tcol], utc=True)).size())
act = pd.concat(rows).resample("1h").mean() if rows else pd.Series(dtype=float)
f["active"] = act.reindex(f.index)

print(f"{len(f)} hours {f.index.min():%Y-%m-%d}..{f.index.max():%Y-%m-%d}; tight hours: {int(f.tight.sum())}")
for name, sel in (("ordinary", ~f.tight), ("tight (p > 2L)", f.tight), ("2026-12-03", f.index.tz_convert("Europe/Berlin").date == pd.Timestamp("2026-12-03").date())):
    s = f[sel]
    print(f"\n{name}: {len(s)} hours")
    print(f"  Core import mean {s.imp.mean():.1f} GW, max import (ceiling) mean {s.maximp.mean():.1f} GW, min {s.maximp.min():.1f}")
    print(f"  utilisation mean {s.u.mean():.2f}, 90% {s.u.quantile(0.9):.2f}, share > 0.8 {(s.u > 0.8).mean():.3f}, > 0.9 {(s.u > 0.9).mean():.3f}")
    print(f"  DE equal to all of NL, AT, BE, FR: {s.conv_all_core.mean():.2f}; mean number equal {s.conv_n_core.mean():.2f} of 4; DE = DK1 {conv.loc[s.index, 'DK1'].mean():.2f}")
    print(f"  mean |DE - NL| {(s.DE - s.NL).abs().mean():.1f}, |DE - AT| {(s.DE - s.AT).abs().mean():.1f}, |DE - FR| {(s.DE - s.FR).abs().mean():.1f} EUR/MWh")
    print("  mean DE - zone (EUR/MWh): " + ", ".join(f"{z} {(s.DE - s[z]).mean():+.1f}" for z in core + ["DK1"])
          + f"; DE highest of the six {(s.DE >= s[core + ['DK1']].max(axis=1) - 0.1).mean():.2f}")
    if s.active.notna().any():
        print(f"  active CNEs per hour (bulk days, {int(s.active.notna().sum())} h): mean {s.active.mean():.1f}")
# break check: hub columns
hub = [c for c in m.columns if c.startswith("minDE_")]
if hub:
    first = m[hub].notna().any(axis=1)
    if first.any():
        t0 = first.idxmax()
        print(f"\nvirtual-hub columns first populated {t0}; mean ceiling 60 days before {(-m.minDE[t0 - pd.Timedelta(days=60):t0]).mean():.1f}, after {(-m.minDE[t0:t0 + pd.Timedelta(days=60)]).mean():.1f} GW")
