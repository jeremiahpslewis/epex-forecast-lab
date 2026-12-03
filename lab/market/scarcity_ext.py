"""
Extension frame for scarcity_bt.py: 2026-11-09 .. 2026-12-03 local, German columns only, so that 2026-12-03 can be
replayed. Neighbours' residual loads are not in it: they are set to the means marketmodel standardises with (nb = 0),
so the ceiling of the tapered import block is its constant there. Inputs (all in scratch, none in the repository):
  $LAB_SP/live/score/prices_v3_DE_LU.json.gz, generation_v1_DE_LU.json.gz (TSO day-ahead load, wind, solar),
  $LAB_SP/live/2026-12-03/stores/gasprices_the_v1_DE_LU.json.gz, $LAB_SP/spike/cbet*.json (Energy-Charts net exchange),
  $LAB_SP/spike/pp*.json (Energy-Charts output by type, for gas plant output).
"""
import glob
import json
import os
import sys

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
from predictor.model import marketmodel as MM  # noqa: E402

SP = os.path.realpath(os.environ.get("LAB_SP", os.path.join(REPO, "scratch")))


def main():
    idx = pd.date_range("2026-11-01 23:00", "2026-12-03 22:45", freq="15min", tz="UTC")
    p = pd.read_json(f"{SP}/live/score/prices_v3_DE_LU.json.gz", compression="gzip").price
    g = pd.read_json(f"{SP}/live/score/generation_v1_DE_LU.json.gz", compression="gzip")
    gas = pd.read_json(f"{SP}/live/2026-12-03/stores/gasprices_the_v1_DE_LU.json.gz", compression="gzip").gasprice
    for s in (p, g, gas):
        s.index = s.index.tz_localize("UTC") if s.index.tz is None else s.index
    out = pd.DataFrame(index=idx)
    out["p_de"] = p.reindex(idx).to_numpy() * 10
    out["rl_de"] = (g.tso_load - g.tso_wind - g.tso_solar).reindex(idx).to_numpy()
    out["gas"] = gas.reindex(idx.union(gas.index)).sort_index().ffill().reindex(idx).to_numpy()
    xs = []
    for fn in sorted(glob.glob(f"{SP}/spike/cbet*.json")):
        d = json.load(open(fn))
        ci = pd.to_datetime(d["unix_seconds"], unit="s", utc=True)
        xs += [pd.Series(c["data"], index=ci, dtype=float) for c in d["countries"] if c["name"] == "sum"]
    x = pd.concat(xs).sort_index()
    out["x_sum"] = x[~x.index.duplicated(keep="last")].reindex(idx).to_numpy()
    gg = []
    for fn in sorted(glob.glob(f"{SP}/spike/pp*.json")):
        d = json.load(open(fn))
        ci = pd.to_datetime(d["unix_seconds"], unit="s", utc=True)
        gg += [pd.Series(c["data"], index=ci, dtype=float) / 1000 for c in d["production_types"] if c["name"] == "Fossil gas"]
    gg = pd.concat(gg).sort_index()
    out["g_de_gas"] = gg[~gg.index.duplicated(keep="last")].reindex(idx).to_numpy()
    for z, m in zip(["rl_fr", "rl_nl", "rl_be", "rl_at", "rl_pl", "rl_cz", "rl_ch", "rl_dk"], MM.NEIGHBOUR_MEAN):
        out[z] = m
    os.makedirs(f"{SP}/scarcity", exist_ok=True)
    out.to_parquet(f"{SP}/scarcity/ext.parquet")
    print(out.notna().mean().round(2).to_dict(), out.index.min(), out.index.max())
    print(out.loc["2026-12-02 23:00":].mean().round(1).to_dict())


if __name__ == "__main__":
    main()
