"""One-off backfill for the ICON return (docs/research/cf/ICON_RETURN.md): replace the IFS-only weather that the live
stores and the d2 grid history accumulated after the regular-grid ICON datasets stopped (2026-11-30) with native ICON-EU
from the Open-Meteo S3 bucket, so that the nightly retrain sees ICON in its whole history, as it will be served.

NOT run by nightly.sh. Owner approval needed (ICON_RETURN.md, approval item 2). Dry run by default: everything is
written next to the targets as *.icon_backfill.* and compared; --apply then swaps the files in (the old files are kept
as *.pre_icon_backfill.*, which is the rollback).

  weather stores   $LAB_SP/live/stores/{weather_v2_<zone>,gridweather_v1_DE_LU}.json.gz: rows in [--start, --end) are
                   replaced by s3_weather.py rolling rows (native ICON-EU first; IFS only where ICON lacks a value).
                   Rolling data/ is what the store history always held (the live fetch keeps its newest forecast).
  grid history     $LAB_SP/dense/grid_prev_hist.parquet: d1..d3 rows in [--start, --end) are replaced by s3_weather.py
                   vintage rows (runs filed by init: init <= valid - 24 h * k, lead < 24 h * (k + 1)), and each change
                   is labelled in grid_prev_hist.sources.json (source "s3-native-backfill"). This breaks the history's
                   "existing rows win" rule once, on purpose and labelled; grid_hist.accumulate is unchanged.

usage: LAB_SP=... $LAB_SP/tsvenv/bin/python lab/live/icon_backfill.py --start 2026-11-30 --end 2026-12-27 [--apply]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone

import pandas as pd

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SP = os.path.realpath(os.environ.get("LAB_SP", os.path.join(REPO, "scratch")))
OMPY = f"{SP}/omvenv/bin/python"
S3W = f"{REPO}/lab/inputs/s3_weather.py"
STORES = {"DE": "weather_v2_DE_LU", "AT": "weather_v2_AT", "BE": "weather_v2_BE", "FR": "weather_v2_FR", "NL": "weather_v2_NL",
          "SE4": "weather_v2_SE_4", "DK1": "weather_v2_DK_1", "DK2": "weather_v2_DK_2", "GRID": "gridweather_v1_DE_LU"}


def read_store(path):
    df = pd.read_json(path, compression="gzip")
    if pd.api.types.is_integer_dtype(df.index.dtype):
        df.index = pd.to_datetime(df.index, unit="ms", utc=True)
    elif df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    return df


def s3(args, out):
    env = dict(os.environ, LAB_SP=SP)
    env.setdefault("S3W_ICON_NATIVE", "1")      # the point of the backfill; S3W_ICON_NATIVE=0 rebuilds IFS-only (control)
    r = subprocess.run([OMPY, "-I", S3W, *args, "--out", out], capture_output=True, text=True, timeout=1100, env=env)
    if r.returncode != 0:
        raise SystemExit(f"s3_weather.py {' '.join(args)}: exit {r.returncode}: {r.stderr[-400:]}")
    return pd.read_parquet(out), json.load(open(out + ".json"))


def icon_share(log):
    n = {"icon": 0, "all": 0}
    for m, per_var in log.get("models", {}).items():
        c = sum(v.get("cells_filled", 0) for v in per_var.values())
        n["all"] += c
        n["icon"] += c if m.startswith("dwd_icon") else 0
    return round(n["icon"] / n["all"], 4) if n["all"] else None


def splice(old: pd.DataFrame, new: pd.DataFrame, s, e) -> pd.DataFrame:
    """old outside [s, e), new (complete rows, old's columns) inside; old rows inside that new lacks are kept"""
    new = new[(new.index >= s) & (new.index < e)].dropna()
    keep = old[~old.index.isin(new.index)]
    return pd.concat([keep, new[old.columns]]).sort_index()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True, help="exclusive; normally the first night served with ICON")
    ap.add_argument("--stores", nargs="+", default=list(STORES))
    ap.add_argument("--no-grid-hist", action="store_true")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    s, e = pd.Timestamp(a.start, tz="UTC"), pd.Timestamp(a.end, tz="UTC")
    work = f"{SP}/icon_backfill"
    os.makedirs(work, exist_ok=True)
    rep = {"start": str(s), "end": str(e), "apply": a.apply, "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "stores": {}}
    swaps = []
    last = (e - pd.Timedelta(days=1)).date()
    for st in a.stores:
        tgt = f"{SP}/live/stores/{STORES[st]}.json.gz"
        old = read_store(tgt)
        new, log = s3(["store", "--store", st, "--start", str(s.date()), "--end", str(last), "--mode", "rolling"],
                      f"{work}/{st}.parquet")
        new.index = pd.DatetimeIndex(new.index).tz_convert("UTC")
        assert set(new.columns) == set(old.columns), f"{st}: S3 columns != store columns"
        out = splice(old, new, s, e)
        ins = old.index[(old.index >= s) & (old.index < e)]
        both = ins.intersection(new.dropna().index)
        diff = (new.loc[both, old.columns] - old.loc[both]).abs()
        rep["stores"][st] = {"rows_replaced": int(len(both)), "rows_in_range_kept": int(len(ins) - len(both)),
                             "icon_share_new": icon_share(log),
                             "mean_abs_change": {g: round(float(diff[[c for c in diff if c.rsplit("_", 1)[0] == g]].stack().mean()), 3)
                                                 for g in sorted({c.rsplit("_", 1)[0] for c in old.columns})}}
        cand = tgt.replace(".json.gz", ".icon_backfill.json.gz")
        out.index.name = "time"
        out.to_json(cand, compression="gzip")
        swaps.append((cand, tgt))
    if not a.no_grid_hist:
        hist = f"{SP}/dense/grid_prev_hist.parquet"
        h = pd.read_parquet(hist)
        v, log = s3(["vintage", "--store", "GRID", "--k", "1", "2", "3", "--start", str(s.date()), "--end", str(last)],
                    f"{work}/grid_vintage.parquet")
        v = v.astype("float32")
        v = v[(v.index >= s) & (v.index < e)].dropna(how="all")
        v = v[[c for c in h.columns if c in v.columns]]
        both = h.index.intersection(v.index)
        out = h.copy()
        out.loc[both, v.columns] = v.loc[both].where(v.loc[both].notna(), h.loc[both, v.columns])
        out = pd.concat([out, v.loc[v.index.difference(h.index)]]).sort_index()
        rep["grid_hist"] = {"rows_replaced": int(len(both)), "rows_added": int(len(v.index.difference(h.index))),
                            "icon_share_new": icon_share(log)}
        cand = hist.replace(".parquet", ".icon_backfill.parquet")
        out.to_parquet(cand)
        swaps.append((cand, hist))
    if a.apply:
        for cand, tgt in swaps:
            ext = ".json.gz" if tgt.endswith(".json.gz") else ".parquet"
            shutil.copy2(tgt, tgt[: -len(ext)] + ".pre_icon_backfill" + ext)
            os.replace(cand, tgt)
        if not a.no_grid_hist:
            lab = f"{SP}/dense/grid_prev_hist.sources.json"
            labels = json.load(open(lab)) if os.path.exists(lab) else []
            labels.append({"fetched_utc": rep["utc"], "source": "s3-native-backfill", "rows_replaced": rep["grid_hist"]["rows_replaced"],
                           "rows_added": rep["grid_hist"]["rows_added"], "first": str(s), "last": str(e)})
            json.dump(labels, open(lab + ".tmp", "w"), indent=1)
            os.replace(lab + ".tmp", lab)
    json.dump(rep, open(f"{work}/report.json", "w"), indent=1, default=str)
    print(json.dumps(rep, indent=1, default=str))


if __name__ == "__main__":
    sys.exit(main())
