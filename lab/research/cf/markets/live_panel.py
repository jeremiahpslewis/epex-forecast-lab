"""Preliminary live-day panel (scratch only): issued forecasts from the data repo + DE-LU DA from scratch.

Writes $CF_SP/live_err.parquet with one row per (day, local QH): forecasts of every member, actual, errors (F - A,
ct/kWh). Never commit the output (it contains prices).
"""
import glob, os, sys
import pandas as pd

SP = os.environ.get("CF_SP", "/tmp/claude-0/s/820544288991/scratchpad/cf")
DATA = os.environ.get("EPEX_DATA_DIR", "/home/user/epex-forecast-data")
MEMBERS = ["app_blend", "champion_trees", "champion_timestral", "champion_market", "champion_blend",
           "matched_blend", "matchedifs_blend", "upstream_blend"]


def load_actual(path=f"{SP}/de_dec.parquet"):
    a = pd.read_parquet(path)["price"] / 10.0  # EUR/MWh -> ct/kWh
    return a


def main(first="2026-12-10"):
    act = load_actual()
    rows = []
    for d in sorted(os.listdir(f"{DATA}/forecasts")):
        if d < first:
            continue
        f = glob.glob(f"{DATA}/forecasts/{d}/forecast_{d}_all.csv")
        t = glob.glob(f"{DATA}/forecasts/{d}/team_forecast_{d}.csv")
        if not f:
            continue
        df = pd.read_csv(f[0], comment="#")
        df.index = pd.to_datetime(df["time_utc"], utc=True)
        out = df[[c for c in MEMBERS if c in df]].copy()
        if t:
            tf = pd.read_csv(t[0], comment="#"); tf.index = pd.to_datetime(tf["time_utc"], utc=True)
            out["team_blend"] = tf["blend"]
        nv = act.reindex(out.index - pd.Timedelta(days=7))  # naive: same QH D-7 (UTC shift; no DST in Dec)
        out["naive"] = nv.values
        out["actual"] = act.reindex(out.index).values
        out["day"] = d
        out["qh"] = range(len(out))
        rows.append(out)
    p = pd.concat(rows)
    p = p[p["actual"].notna()]
    p.to_parquet(f"{SP}/live_err.parquet")
    print(p.groupby("day").size().to_string())


if __name__ == "__main__":
    main(*sys.argv[1:])
