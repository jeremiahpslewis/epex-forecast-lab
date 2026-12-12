"""Numbers for the nightly evaluation of one scored day P (midnight cycle): docs/live/eval_<P>.md and the SCOREBOARD line
are written from them by the session, in prose. Prints markdown; writes nothing to either repository.

  - daily MAE (ct/kWh) of the team forecast, the frozen champion, upstream, naive (D-7) and the shadows, by local window
    00-06, 06-10, 10-16, 16-21, 21-24 and over the day (the same MAE as score_live.py: mean |forecast - price| over D's
    quarter hours);
  - residual-load error (GW, champion's trees RL against the TSO day-ahead figures) next to the price error;
  - rolling 7- and 28-day means over the issued days in the data repository (only days whose prices scratch holds).
Forecasts come from the data repository's forecasts/<D>/ (or scratch), prices and TSO figures from scratch only
($LAB_SP/live/score, else $LAB_SP/live/stores): no price leaves this process.

usage: tsvenv/bin/python lab/live/eval_day.py --day P --data DIR
"""
import argparse
import os
import sys
from datetime import date, timedelta

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SP = os.path.realpath(os.environ.get("LAB_SP", os.path.join(REPO, "scratch")))
from naive import naive_for  # noqa: E402

TZ = "Europe/Berlin"
WINDOWS = ((0, 6), (6, 10), (10, 16), (16, 21), (21, 24))
RUNS = ("team", "champion", "upstream", "app", "matched", "matchedifs")


def read_store(name):
    for d in (f"{SP}/live/score", f"{SP}/live/stores"):
        fn = f"{d}/{name}"
        if os.path.exists(fn):
            df = pd.read_json(fn, compression="gzip")
            if pd.api.types.is_integer_dtype(df.index.dtype):
                df.index = pd.to_datetime(df.index, unit="ms", utc=True)
            elif df.index.tz is None:
                df.index = df.index.tz_localize("UTC")
            return df.sort_index()
    return None


def forecasts(d: date, data: str) -> dict | None:
    for base in (f"{SP}/live/{d}", f"{data}/forecasts/{d}"):
        if os.path.exists(f"{base}/forecast_{d}_all.csv"):
            f = pd.read_csv(f"{base}/forecast_{d}_all.csv", comment="#")
            idx = pd.DatetimeIndex(pd.to_datetime(f["time_utc"], utc=True))
            out = {r: f[f"{r}_blend"].to_numpy(float) for r in RUNS if f"{r}_blend" in f}
            t = f"{base}/team_forecast_{d}.csv"
            if os.path.exists(t):
                out["team"] = pd.read_csv(t, comment="#")["blend"].to_numpy(float)
            if "champion_rl_trees_GW" in f:
                out["_rl"] = f["champion_rl_trees_GW"].to_numpy(float)
            out["_idx"] = idx
            return out
    return None


def day_scores(d: date, data: str, price: pd.Series, gen: pd.DataFrame | None) -> dict | None:
    fc = forecasts(d, data)
    if fc is None:
        return None
    idx = fc.pop("_idx")
    act = price.reindex(idx).to_numpy(float)
    if not np.isfinite(act).all():
        return None
    fc["naive"] = naive_for(idx, price.dropna())
    hours = idx.tz_convert(TZ).hour
    res = {}
    for r, v in fc.items():
        if r.startswith("_"):
            continue
        e = np.abs(v - act)
        res[r] = {"day": float(np.mean(e))} | {f"{a:02d}-{b:02d}": float(np.mean(e[(hours >= a) & (hours < b)])) for a, b in WINDOWS}
    if "_rl" in fc and gen is not None:
        g = gen.reindex(idx)
        if g.notna().all().all():
            res["_rl_mae_GW"] = float(np.mean(np.abs(fc["_rl"] - (g.tso_load - g.tso_wind - g.tso_solar).to_numpy(float))))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", required=True)
    ap.add_argument("--data", required=True)
    a = ap.parse_args()
    P = date.fromisoformat(a.day)
    p = read_store("prices_v3_DE_LU.json.gz")
    if p is None:
        sys.exit("no DE price store in scratch")
    price = p["price"]
    gen = read_store("generation_v1_DE_LU.json.gz")
    today = day_scores(P, a.data, price, gen)
    if today is None:
        sys.exit(f"{P}: no forecast or prices not complete")
    cols = ["day"] + [f"{x:02d}-{y:02d}" for x, y in WINDOWS]
    print(f"# Evaluation numbers for {P} (MAE ct/kWh; windows in local hours)\n")
    print("| run | " + " | ".join(cols) + " |\n|---|" + "---|" * len(cols))
    for r in ("team", "champion", "upstream", "naive", "app", "matched", "matchedifs"):
        if r in today:
            print(f"| {r} | " + " | ".join(f"{today[r][c]:.3f}" for c in cols) + " |")
        else:   # no forecast of this run for the day (failed or not run): missing, never imputed
            print(f"| {r} | missing |" + " |" * (len(cols) - 1))
    if "_rl_mae_GW" in today:
        print(f"\nchampion residual load (trees) MAE vs TSO day-ahead: {today['_rl_mae_GW']:.2f} GW")
    for n in (7, 28):
        days = [P - timedelta(days=i) for i in range(n)]
        rows = {d: day_scores(d, a.data, price, gen) for d in days}
        rows = {d: r for d, r in rows.items() if r}
        if not rows:
            continue
        print(f"\nrolling {n} days ({len(rows)} scored days, {min(rows)} .. {max(rows)}): mean daily MAE")
        for r in ("team", "champion", "upstream", "naive"):
            v = [x[r]["day"] for x in rows.values() if r in x]
            if v:
                print(f"- {r}: {np.mean(v):.3f} over {len(v)} days")
        tv = [(x["team"]["day"] - x["champion"]["day"]) for x in rows.values() if "team" in x and "champion" in x]
        if tv:
            print(f"- team minus champion: {np.mean(tv):+.3f}")


if __name__ == "__main__":
    main()
