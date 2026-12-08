"""Weather history the nightly run cannot refetch in time, persisted in the data repository (midnight cycle, 2026-12-07).

Why: a cloud container starts with an empty $LAB_SP, and the Open-Meteo HTTP API (historical-forecast and previous-runs
hosts) has its daily quota spent on the shared egress IP by the evening, so the 540-day weather history of the app's
stores cannot be rebuilt at night. Prices, TSO figures and gas are never stored here (no-prices rule); they are
refetched by bootstrap_stores.py.

Datasets (data repository, inputs/weather/<dataset>/<YYYY-MM>.parquet, by the UTC month of the index):
  weather_v2_<zone>      the app's zone weather stores (15 min: wind, temp, irradiance, pressure, humidity per point)
  gridweather_v1_DE_LU   the app's DE grid weather store (hourly: wind 120 m, radiation, temperature per grid point)
  grid_d2                the _previous_day2 grid history the matched boosters train on: $LAB_SP/dense/hist.parquet
                         (*_d2 columns of w120 / sw / t2 only)
  grid_prev_hist         the accumulated live previous-runs file $LAB_SP/dense/grid_prev_hist.parquet (lab/live/grid_hist.py)
Only the settled part of a store is archived: rows before (newest fetch day - 1 day) 00:00 UTC; the nightly refresh
rewrites the rows after that. A month older than the previous one is written once and never rewritten (append only);
the current and the previous month are rewritten when their content changed.

Encoding (lossless, checked on every write): a column whose values are all exact at 0, 1, 2 or 3 decimals (the API rounds
to 0.1 or to integers) is stored as int32 under the name <column>__e<decimals> (value * 10**decimals); a float32 column
(the history files) stays float32; any other column is stored as float64 unchanged. Decoding gives back float64 values equal to the originals (asserted before writing).

usage: python weather_archive.py restore --data DIR    # into $LAB_SP: missing stores and history files only, plus the
                                                       # IFS archive (inputs/ifs) and the MOSMIX station map
       (export: lab/live/export_data.py --part weather, which applies the allow-list checks)
"""
import argparse
import json
import os
import re
import sys

import numpy as np
import pandas as pd

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SP = os.path.realpath(os.environ.get("LAB_SP", os.path.join(REPO, "scratch")))
STORES = f"{SP}/live/stores"
STORE_RE = re.compile(r"^(weather_v2_[A-Z0-9_]+|gridweather_v1_DE_LU)\.json\.gz$")
WEATHER_COLS = re.compile(r"^(wind|temp|irradiance|pressure|humidity|radiation)_\d+$")
GRID_COLS = re.compile(r"^(w120|sw|t2)_\d+_d[123]$")
HIST_FILES = {"grid_d2": "dense/hist.parquet", "grid_prev_hist": "dense/grid_prev_hist.parquet"}
ARCHIVE = "inputs/weather"


def read_store(path: str) -> pd.DataFrame:
    """as DataStore.load reads it"""
    df = pd.read_json(path, compression="gzip")
    if pd.api.types.is_integer_dtype(df.index.dtype):
        df.index = pd.to_datetime(df.index, unit="ms", utc=True)
    elif df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    df.index.name = "time"
    return df.sort_index()


def encode(df: pd.DataFrame) -> pd.DataFrame:
    out = {}
    for c in df.columns:
        if df[c].dtype == np.float32:   # history files written as float32: kept as they are (exact)
            out[c] = df[c]
            continue
        v = df[c].to_numpy(float)
        fin = np.isfinite(v)
        for e in (0, 1, 2, 3):
            q = np.round(v[fin] * 10 ** e)
            if np.abs(q).max(initial=0) < 2 ** 31 - 1 and np.array_equal(q / 10 ** e, v[fin]):
                if fin.all():
                    out[f"{c}__e{e}"] = pd.Series(q.astype(np.int32), index=df.index)
                else:
                    s = pd.Series(pd.array(np.full(len(v), pd.NA), dtype="Int32"), index=df.index)
                    s[fin] = q.astype(np.int32)
                    out[f"{c}__e{e}"] = s
                break
        else:
            out[c] = df[c].astype(float)
    enc = pd.DataFrame(out, index=df.index)
    back = decode(enc)
    pd.testing.assert_frame_equal(back, df.astype(float), check_exact=True, check_freq=False, check_names=False)
    return enc


def decode(enc: pd.DataFrame) -> pd.DataFrame:
    out = {}
    for c in enc.columns:
        m = re.fullmatch(r"(.+)__e(\d)", c)
        if m:
            out[m.group(1)] = enc[c].astype("Float64").astype(float) / 10 ** int(m.group(2))
        else:
            out[c] = enc[c].astype(float)
    return pd.DataFrame(out, index=enc.index)


def settled_end(fetch_utc) -> pd.Timestamp:
    return pd.Timestamp(fetch_utc).tz_convert("UTC").floor("1D") - pd.Timedelta(days=1)


def sources(sp: str = SP) -> dict:
    """dataset -> (frame to archive, source path); only stores whose name and columns are weather"""
    out = {}
    st = f"{sp}/live/stores"
    try:
        fetched = json.load(open(f"{st}/weather_fetch_times.json"))
    except (OSError, ValueError):
        fetched = {}
    for fn in sorted(os.listdir(st)) if os.path.isdir(st) else []:
        if not STORE_RE.match(fn):
            continue
        df = read_store(f"{st}/{fn}")
        bad = [c for c in df.columns if not WEATHER_COLS.match(c)]
        if bad:
            raise ValueError(f"{fn}: columns that are not weather: {bad[:5]}")
        key = "GRID" if fn.startswith("gridweather") else fn[len("weather_v2_"):-len(".json.gz")]
        key = {"DE_LU": "DE", "SE_4": "SE4", "DK_1": "DK1", "DK_2": "DK2"}.get(key, key)
        when = fetched.get(key, {}).get("fetched_utc") or pd.Timestamp(os.path.getmtime(f"{st}/{fn}"), unit="s", tz="UTC")
        out[fn[:-len(".json.gz")]] = (df.loc[:settled_end(when) - pd.Timedelta(minutes=1)], f"{st}/{fn}")
    for name, rel in HIST_FILES.items():
        fn = f"{sp}/{rel}"
        if not os.path.exists(fn):
            continue
        h = pd.read_parquet(fn)
        if name == "grid_d2":
            h = h[[c for c in h.columns if c.endswith("_d2") and c.split("_")[0] in ("w120", "sw", "t2")]]
        bad = [c for c in h.columns if not GRID_COLS.match(c)]
        if bad:
            raise ValueError(f"{rel}: unexpected columns {bad[:5]}")
        h.index.name = "time"
        out[name] = (h, fn)
    return out


def labels_file(sp: str = SP) -> str:
    """the source labels of grid_prev_hist (grid_hist.py), archived next to its partitions"""
    return f"{sp}/dense/grid_prev_hist.sources.json"


def partitions(data: str, mutable_from: str) -> list:
    """[(action, dataset, month, encoded frame or None, destination)]; action write / rewrite / same / kept"""
    plan = []
    for name, (df, _src) in sources().items():
        months = df.index.strftime("%Y-%m")
        for m in sorted(set(months)):
            part = df[months == m]
            dst = f"{data}/{ARCHIVE}/{name}/{m}.parquet"
            if os.path.exists(dst):
                if m < mutable_from:
                    plan.append(("kept", name, m, None, dst))
                    continue
                old = decode(pd.read_parquet(dst))
                if old.shape == part.shape and old.equals(part.astype(float)):
                    plan.append(("same", name, m, None, dst))
                    continue
                if name.startswith(("weather_v2_", "gridweather_")) or name == "grid_prev_hist":
                    # the history never changes after the fact: existing rows win, new rows are added
                    part = old.combine_first(part.astype(float))
                plan.append(("rewrite", name, m, encode(part), dst))
            else:
                plan.append(("write", name, m, encode(part), dst))
    return plan


def restore(data: str, sp: str = SP) -> dict:
    """missing weather stores and history files in $LAB_SP from the archive; never overwrites an existing file"""
    root = f"{data}/{ARCHIVE}"
    done = {}
    if not os.path.isdir(root):
        return {"error": f"{root} absent"}
    os.makedirs(f"{sp}/live/stores", exist_ok=True)
    for name in sorted(os.listdir(root)):
        files = sorted(f for f in os.listdir(f"{root}/{name}") if re.fullmatch(r"\d{4}-\d{2}\.parquet", f))
        if not files:
            continue
        if name in HIST_FILES:
            dst = f"{sp}/{HIST_FILES[name]}"
        elif STORE_RE.match(f"{name}.json.gz"):
            dst = f"{sp}/live/stores/{name}.json.gz"
        else:
            continue
        if os.path.exists(dst):
            done[name] = "exists, kept"
            continue
        df = pd.concat([decode(pd.read_parquet(f"{root}/{name}/{f}")) for f in files]).sort_index()
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if dst.endswith(".json.gz"):
            df.index.name = "time"
            df.to_json(dst + ".tmp", compression="gzip", date_format="epoch")   # as DataStore.serialize writes it
            os.replace(dst + ".tmp", dst)
        else:
            if name == "grid_d2":   # harness column names as dense/hist.parquet has them
                df = df.astype("float32")
            df.to_parquet(dst + ".tmp")
            os.replace(dst + ".tmp", dst)
        done[name] = f"{len(df)} rows {df.index.min()} .. {df.index.max()} from {len(files)} partitions"
    lab = f"{root}/grid_prev_hist/sources.json"
    if os.path.exists(lab) and not os.path.exists(labels_file(sp)):
        with open(lab, "rb") as f, open(labels_file(sp), "wb") as g:
            g.write(f.read())
    return done


def restore_ifs(data: str, sp: str = SP) -> str:
    """$LAB_SP/ifs_hist from the data repository's inputs/ifs (the partitions export_data.py writes), if absent"""
    src, dst = f"{data}/inputs/ifs", f"{sp}/ifs_hist"
    if os.path.exists(f"{dst}/ifs_vint.parquet"):
        return "exists, kept"
    if not os.path.isdir(f"{src}/vint"):
        return f"{src} absent"
    os.makedirs(dst, exist_ok=True)
    for sub, fn in (("vint", "ifs_vint.parquet"), ("init", "ifs_init.parquet")):
        parts = sorted(f for f in os.listdir(f"{src}/{sub}") if re.fullmatch(r"\d{4}-\d{2}\.parquet", f))
        df = pd.concat([pd.read_parquet(f"{src}/{sub}/{f}") for f in parts])
        df.to_parquet(f"{dst}/{fn}.tmp")
        os.replace(f"{dst}/{fn}.tmp", f"{dst}/{fn}")
    pd.read_parquet(f"{src}/runs.parquet").to_parquet(f"{dst}/runs.parquet")
    v = pd.read_parquet(f"{dst}/ifs_vint.parquet")
    return f"{len(v)} hours {v.index.min()} .. {v.index.max()}"


def restore_mosmix_points(data: str, sp: str = SP) -> str:
    """the grid point -> station map, so a fresh container logs the same stations"""
    os.makedirs(f"{sp}/mosmix", exist_ok=True)
    src, dst = f"{data}/inputs/mosmix/points.json", f"{sp}/mosmix/points.json"
    if os.path.exists(dst) or not os.path.exists(src):
        return "exists, kept" if os.path.exists(dst) else f"{src} absent"
    with open(src, "rb") as f, open(dst, "wb") as g:
        g.write(f.read())
    return "restored"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("restore",))
    ap.add_argument("--data", required=True)
    a = ap.parse_args()
    data = os.path.realpath(a.data)
    print(json.dumps({"weather": restore(data), "ifs_hist": restore_ifs(data), "mosmix_points": restore_mosmix_points(data)}, indent=1))


if __name__ == "__main__":
    sys.exit(main())
