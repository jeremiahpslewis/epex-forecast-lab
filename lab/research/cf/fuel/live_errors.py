"""CF-FUEL (preliminary): per-day error components of the issued forecasts on the live midnight-gate days.

Reads our own issued forecasts from the data repo and the DE price from scratch (fetched from energy-charts by hand,
never committed). Writes SCRATCH/fuel/live_err.parquet (QH errors, scratch only) and prints day-level summaries.
alpha_d = median over the day's QHs of (forecast - price): the constant that minimises the day's MAE of one member.
"""
import glob
import os

import pandas as pd

SCRATCH = os.environ.get("CF_SCRATCH", "/tmp/claude-0/s/771386932688/scratchpad")
DATA = os.environ.get("CF_DATA_REPO", "/home/user/epex-forecast-data")
COLS = {"team": "team_blend", "champion": "champion_blend", "trees": "champion_trees", "timestral": "champion_timestral",
        "market": "champion_market", "matched": "matched_blend", "matchedifs": "matchedifs_blend", "app": "app_blend",
        "upstream": "upstream_blend"}


def load():
    price = pd.read_parquet(f"{SCRATCH}/fuel/de_price.parquet")["price"] / 10.0   # ct/kWh
    rows = []
    for d in sorted(glob.glob(f"{DATA}/forecasts/2026-12-*")):
        day = os.path.basename(d)
        if day < "2026-12-10":
            continue                                                   # midnight gate from 2026-12-10
        al = pd.read_csv(f"{d}/forecast_{day}_all.csv", comment="#")
        tf = pd.read_csv(f"{d}/team_forecast_{day}.csv", comment="#")
        al["team_blend"] = tf["blend"].values
        al["t"] = pd.to_datetime(al["time_utc"], utc=True)
        al = al.set_index("t")
        p = price.reindex(al.index)
        if p.isna().any():
            continue
        for m, c in COLS.items():
            if c in al:
                rows.append(pd.DataFrame({"day": day, "m": m, "e": al[c] - p}))
    return pd.concat(rows)


if __name__ == "__main__":
    e = load()
    e.to_parquet(f"{SCRATCH}/fuel/live_err.parquet")
    alpha = e.groupby(["day", "m"])["e"].median().unstack()
    mae = e.groupby(["day", "m"])["e"].apply(lambda x: x.abs().mean()).unstack()
    print("alpha_d (median error, ct/kWh)\n", alpha.round(2).to_string())
    print("MAE\n", mae.round(3).to_string())
