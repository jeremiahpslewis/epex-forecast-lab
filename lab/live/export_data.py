"""Copy one live day from the scratch ($LAB_SP) into a checkout of the epex-forecast-data repository, by allow-list only.

Parts (--part, default all):
  forecast  pre-gate, right after the live run (docs/RUNBOOK.md: push before the gate):
              forecasts/<D>/   exactly the files named in $LAB_SP/live/<D>/SHA256SUMS (forecasts, input log, and from
                               2026-12-07 the policy record policy_<D>.json), plus SHA256SUMS
                               (sha256sum -c in the source before and in the destination after copying)
              inputs/mosmix/   $LAB_SP/mosmix/<issue day>_<HHMM>Z.parquet (the MOSMIX fetches of the issue day, the UTC
                               date of the gate: D-2 for the midnight gate, D-1 for the noon gate), points*.json
              inputs/ifs/      $LAB_SP/ifs_hist as monthly partitions: vint/<YYYY-MM>.parquet, init/<YYYY-MM>.parquet
                               (by the UTC month of the hourly index), and runs.parquet. A partition is rewritten only
                               if its content changed, so a daily export touches the trailing month(s) only.
  weather   (midnight cycle, 2026-12-07) the weather history the nightly run cannot refetch in time, by
              lab/live/weather_archive.py: inputs/weather/<dataset>/<YYYY-MM>.parquet for the app's zone and grid weather
              stores (settled rows only) and the grid d2 histories. The sources are named by an explicit pattern
              (weather_v2_<zone>.json.gz, gridweather_v1_DE_LU.json.gz in $LAB_SP/live/stores; dense/hist.parquet,
              dense/grid_prev_hist.parquet), every column must be a weather variable, and the stores directory is
              entered for these names only: the rule against a path component named stores still holds for
              every other part. Months before the previous one are append only.
  research  (CF panel, 2026-12-23; research output only, never a live record) the midnight-gate backtest panel of one
              delivery day D, built by lab/research/cf/panel/build_csvs.py:
              research/backtest_midnight/<D>/  exactly the files named in $LAB_SP/cf_panel/publish/<D>/SHA256SUMS, which
                               may only be forecast_<D>_<member>.csv (member champion, matched, matchedifs, upstream),
                               tso_<D>.csv (TSO day-ahead load/wind/solar in GW, an oracle reference) and
                               manifest_<D>.json, plus SHA256SUMS (sha256sum -c before and after).
              research/backtest_midnight_live_like/<D>/  the same from $LAB_SP/cf_panel/publish_live_like/<D>/
                               (--weather-mode live_like: the panel re-run on the stores a live fetch at the gate saw). The CSVs get the
                               same no-prices check as the live forecasts (DE prices of D, D-1, D-7 from the scratch
                               stores); the manifest must parse as JSON and hold no numeric list of 24 or more values.
  scores    after scoring (prices on D-1 afternoon, residual load on D+1):
              scores/<D>/      $LAB_SP/live/<D>/score_*.md
              scores/scores.csv  $LAB_SP/live/scores.csv; the new file must extend the stored one (append only)

Refused, whatever the allow-list says: any path with a component named stores or logs, or a basename matching price*,
*.npz, *.gz, *.log or run_*; any name in SHA256SUMS that is not a bare forecast_/team_forecast_/input_log_ file of D;
a source that is not a regular file or a destination (or destination directory) that is a symlink; a file over 20 MB;
a file that contains the ENTSO-E key ($LAB_SP/entsoe/key, if present; never printed) or the text securityToken=,
token= or Authorization; a MOSMIX file with a column outside the fixed list MOSMIX_COLUMNS. IFS partitions are append
only: a partition of a month before the issue day's month is written once and never rewritten.
Nothing outside the allow-list is ever copied (fetch logs, run logs, grid weather, IFS live files, npz runs, stores).
An existing destination file is never overwritten with different content (exit 1); identical files are skipped.
Before copying, every numeric column of the forecast CSVs is compared with the DE prices that scratch holds for D, D-1
and D-7 (x1, x0.1, x10): a column equal to a realised price series aborts the export (no-prices rule).

It never commits unless --commit is given; then it runs `git add` and `git commit` of exactly the paths it wrote (no
push; pushing is the caller's step, docs/RUNBOOK.md).

usage: LAB_SP=... $LAB_SP/tsvenv/bin/python lab/live/export_data.py --day D --data /path/to/epex-forecast-data
           [--part forecast|scores|all] [--commit] [--dry-run]
"""
import argparse
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))   # lab checkout root
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
SP = os.path.realpath(os.environ.get("LAB_SP", os.path.join(REPO, "scratch")))   # scratch: venvs, stores, outputs (README, LAB_SP)
TZ = ZoneInfo("Europe/Berlin")
DENY_BASENAMES = ("price*", "*.npz", "*.gz", "*.log", "run_*")
DENY_DIRS = ("stores", "logs")
MAX_BYTES = 20 * 1024 * 1024
SECRET_TEXT = re.compile(rb"securityToken=|token=|authorization", re.IGNORECASE)
MOSMIX_COLUMNS = {"timestamp", "source_id", "precipitation", "pressure_msl", "sunshine", "temperature", "wind_direction",
                  "wind_speed", "cloud_cover", "dew_point", "relative_humidity", "visibility", "wind_gust_direction",
                  "wind_gust_speed", "condition", "precipitation_probability", "precipitation_probability_6h", "solar",
                  "icon", "source_id_req", "fetched_utc"}   # as lab/inputs/mosmix_log.py keeps them
DATA = None   # the data checkout (--data)
IFS_PARTS = {"ifs_vint.parquet": "vint", "ifs_init.parquet": "init"}


class Refused(Exception):
    pass


def check_allowed(path: str, base: str = None):
    """path is judged relative to base (the scratch or the data checkout), so the base's own name never matters"""
    rel = os.path.relpath(path, base) if base else path
    parts = os.path.normpath(rel).split(os.sep)
    if any(p in DENY_DIRS for p in parts) or ".." in parts:
        raise Refused(f"refused (denied directory): {path}")
    base = parts[-1]
    for pat in DENY_BASENAMES:
        if fnmatch.fnmatch(base, pat):
            raise Refused(f"refused (denied name {pat}): {path}")


def sha256(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def read_sums(fn: str, d: str) -> dict:
    ok_name = re.compile(rf"^(team_forecast_{d}\.csv|forecast_{d}_[a-z0-9]+\.csv|input_log_{d}\.(md|json)|policy_{d}\.json)$")
    sums = {}
    for line in open(fn):
        m = re.fullmatch(r"([0-9a-f]{64})  (\S+)\n?", line)
        if not m:
            raise Refused(f"refused: malformed line in {fn}: {line!r}")
        h, name = m.groups()
        check_allowed(name)
        if not ok_name.match(name):
            raise Refused(f"refused: {name} (named in {fn}) is not a forecast, team forecast, input log or policy record of {d}")
        sums[name] = h
    if not sums:
        raise Refused(f"refused: {fn} names no files")
    return sums


def sha256sum_c(directory: str):
    r = subprocess.run(["sha256sum", "--strict", "-c", "SHA256SUMS"], cwd=directory, capture_output=True, text=True)
    if r.returncode != 0:
        raise Refused(f"sha256sum -c failed in {directory}:\n{r.stdout}{r.stderr}")
    return r.stdout.strip().splitlines()


def key_strings():
    try:
        return [ln.strip().encode() for ln in open(f"{SP}/entsoe/key") if len(ln.strip()) >= 8]
    except OSError:
        return []


def check_content(src: str):
    """size cap; no credential text (the key itself is compared, never printed)"""
    st = os.lstat(src)
    if st.st_size > MAX_BYTES:
        raise Refused(f"refused: {src} is {st.st_size} bytes (cap {MAX_BYTES})")
    blob = open(src, "rb").read()
    if any(k in blob for k in key_strings()):
        raise Refused(f"refused: {src} contains the ENTSO-E key")
    m = SECRET_TEXT.search(blob)
    if m:
        raise Refused(f"refused: {src} contains credential-like text ({m.group(0).decode(errors='replace')})")


def check_dest(dst: str):
    """no symlink anywhere between the data checkout and the destination file"""
    p = dst
    while True:
        if os.path.lexists(p) and os.path.islink(p):
            raise Refused(f"refused: {p} is a symlink")
        if p == DATA or p == os.path.dirname(p):
            return
        p = os.path.dirname(p)


def place(src: str, dst: str, plan: list):
    """queue a byte copy; never overwrite different content"""
    check_allowed(src, SP)
    check_allowed(dst, DATA)
    if not os.path.isfile(src) or os.path.islink(src):
        raise Refused(f"refused: {src} is not a regular file")
    check_dest(dst)
    check_content(src)
    if src.endswith(".parquet") and "/mosmix/" in src:
        extra = set(pd.read_parquet(src).columns) - MOSMIX_COLUMNS
        if extra:
            raise Refused(f"refused: {src} has columns outside the MOSMIX allow-list: {sorted(extra)}")
    if os.path.exists(dst):
        if sha256(dst) == sha256(src):
            plan.append(("same", src, dst))
            return
        raise Refused(f"refused: {dst} exists with different content (records are never overwritten)")
    plan.append(("copy", src, dst))


def day_index(d: date) -> pd.DatetimeIndex:
    s = pd.Timestamp(datetime(d.year, d.month, d.day, tzinfo=TZ))
    return pd.date_range(s, s + pd.Timedelta(days=1), freq="15min", inclusive="left").tz_convert("UTC")


def issue_day(d: date, live: str) -> date:
    """the UTC date of the run's gate: D-1 for the noon gate (until 2026-12-07), D-2 for the midnight gate (D-1 00:00
    Berlin is 23:00 or 22:00 UTC on D-2); read from the input log, noon if it names none (days issued before the change)"""
    try:
        kind = json.load(open(f"{live}/input_log_{d}.json")).get("gate_kind", "noon")
    except (OSError, ValueError):
        kind = "noon"
    return d - timedelta(days=2 if kind == "midnight" else 1)


def no_prices_check(d: date, live: str, names, extra_stores=()):
    """abort if a forecast column equals a realised DE price series of D, D-1 or D-7 (any scale 1, 0.1, 10)"""
    stores = [f"{live}/stores/prices_v3_DE_LU.json.gz", f"{SP}/live/score/prices_v3_DE_LU.json.gz", *extra_stores]
    price = []
    for fn in stores:
        if os.path.exists(fn):
            p = pd.read_json(fn, compression="gzip")["price"]
            if pd.api.types.is_integer_dtype(p.index.dtype):
                p.index = pd.to_datetime(p.index, unit="ms", utc=True)
            elif p.index.tz is None:
                p.index = p.index.tz_localize("UTC")
            price.append(p)
    if not price:
        print("no-prices check: no DE price store in scratch; skipped")
        return
    price = pd.concat(price)
    price = price[~price.index.duplicated(keep="last")].sort_index()
    D = day_index(d)
    refs = {}
    for lag in (0, 1, 7):
        ix = day_index(d - timedelta(days=lag))
        if len(ix) == len(D) and ix.isin(price.index).all():
            refs[f"D-{lag}" if lag else "D"] = price.reindex(ix).to_numpy(float)
    n = 0
    for name in names:
        if not name.endswith(".csv"):
            continue
        df = pd.read_csv(f"{live}/{name}", comment="#")
        for c in df.columns:
            v = pd.to_numeric(df[c], errors="coerce").to_numpy(float)
            if len(v) != len(D) or np.isnan(v).all():
                continue
            for ref, r in refs.items():
                for k in (1.0, 0.1, 10.0):
                    if np.allclose(v, r * k, atol=1e-6, equal_nan=False):
                        raise Refused(f"refused: {name} column {c} equals the DE price of {ref} (x{k})")
            n += 1
    print(f"no-prices check: {n} columns compared with the DE price of {', '.join(refs) or 'nothing (none in scratch)'}: no match")


RESEARCH_MEMBERS = ("champion", "matched", "matchedifs", "upstream")
RESEARCH_DIRS = {"strict": ("cf_panel/publish", "research/backtest_midnight"),
                 "live_like": ("cf_panel/publish_live_like", "research/backtest_midnight_live_like")}


def read_research_sums(fn: str, d: str) -> dict:
    ok_name = re.compile(rf"^(forecast_{d}_({'|'.join(RESEARCH_MEMBERS)})\.csv|tso_{d}\.csv|manifest_{d}\.json)$")
    sums = {}
    for line in open(fn):
        m = re.fullmatch(r"([0-9a-f]{64})  (\S+)\n?", line)
        if not m:
            raise Refused(f"refused: malformed line in {fn}: {line!r}")
        h, name = m.groups()
        check_allowed(name)
        if not ok_name.match(name):
            raise Refused(f"refused: {name} (named in {fn}) is not a panel forecast, TSO reference or manifest of {d}")
        sums[name] = h
    if not any(n.startswith("forecast_") for n in sums):
        raise Refused(f"refused: {fn} names no forecast")
    return sums


def check_manifest(fn: str):
    """JSON, and no numeric list of 24 or more values anywhere (a manifest describes inputs, it never carries series)"""
    def walk(x, path):
        if isinstance(x, dict):
            for k, v in x.items():
                walk(v, f"{path}.{k}")
        elif isinstance(x, list):
            if sum(isinstance(v, (int, float)) and not isinstance(v, bool) for v in x) >= 24:
                raise Refused(f"refused: {fn} holds a numeric list at {path} ({len(x)} values)")
            for i, v in enumerate(x):
                walk(v, f"{path}[{i}]")
    try:
        walk(json.load(open(fn)), "$")
    except ValueError as e:
        raise Refused(f"refused: {fn} is not JSON ({e})")


def ifs_partitions(src_dir: str, data: str, plan: list, mutable_from: str = "0000-00"):
    """monthly partitions of the IFS archive; a partition is (re)written only if its content differs, and only for months
    >= mutable_from (YYYY-MM); older months are append only: written once, then kept"""
    out = []
    for fn, sub in IFS_PARTS.items():
        src = f"{src_dir}/{fn}"
        check_allowed(src, SP)
        df = pd.read_parquet(src)
        months = df.index.strftime("%Y-%m")
        for m in sorted(set(months)):
            part = df[months == m]
            dst = f"{data}/inputs/ifs/{sub}/{m}.parquet"
            check_dest(dst)
            if os.path.exists(dst) and m < mutable_from:
                plan.append(("kept", f"{src}[{m}]", dst))   # append only: an older month is never rewritten
                continue
            if os.path.exists(dst):
                old = pd.read_parquet(dst)
                try:
                    pd.testing.assert_frame_equal(old, part, check_freq=False)
                    plan.append(("same", f"{src}[{m}]", dst))
                    continue
                except AssertionError:
                    pass
                plan.append(("rewrite", f"{src}[{m}]", dst))
            else:
                plan.append(("write", f"{src}[{m}]", dst))
            out.append((part, dst))
    src = f"{src_dir}/runs.parquet"
    runs = pd.read_parquet(src)
    dst = f"{data}/inputs/ifs/runs.parquet"
    check_dest(dst)
    if os.path.exists(dst) and pd.read_parquet(dst).equals(runs):
        plan.append(("same", src, dst))
    else:
        plan.append(("rewrite" if os.path.exists(dst) else "write", src, dst))
        out.append((runs, dst))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", required=True)
    ap.add_argument("--data", required=True, help="checkout of epex-forecast-data")
    ap.add_argument("--part", choices=("forecast", "scores", "weather", "research", "all"), default="all",
                    help="all = forecast and scores (weather is exported on its own)")
    ap.add_argument("--commit", action="store_true", help="git add + commit exactly the written paths (no push)")
    ap.add_argument("--dry-run", action="store_true", help="only print what would be copied")
    ap.add_argument("--weather-mode", choices=sorted(RESEARCH_DIRS), default="strict", help="--part research only")
    a = ap.parse_args()
    RESEARCH_SRC, RESEARCH_DIR = RESEARCH_DIRS[a.weather_mode]
    d = date.fromisoformat(a.day)
    ds = d.isoformat()
    global DATA
    data = DATA = os.path.realpath(a.data)
    if not os.path.isdir(f"{data}/.git") or not os.path.exists(f"{data}/README.md"):
        sys.exit(f"{data} is not a checkout of the data repository")
    live = f"{SP}/live/{ds}"
    plan, frames = [], []
    try:
        if a.part in ("forecast", "all"):
            sums = read_sums(f"{live}/SHA256SUMS", ds)
            print(f"source {live}: sha256sum -c: {len(sha256sum_c(live))} OK")
            no_prices_check(d, live, sums)
            for name in [*sums, "SHA256SUMS"]:
                place(f"{live}/{name}", f"{data}/forecasts/{ds}/{name}", plan)
            issue = issue_day(d, live).isoformat()
            mos = f"{SP}/mosmix"
            for name in sorted(os.listdir(mos)) if os.path.isdir(mos) else []:
                if re.fullmatch(rf"{issue}_\d{{4}}Z\.parquet", name) or re.fullmatch(r"points(_v\d+)?\.json", name):
                    place(f"{mos}/{name}", f"{data}/inputs/mosmix/{name}", plan)
            if os.path.isdir(f"{SP}/ifs_hist"):
                frames = ifs_partitions(f"{SP}/ifs_hist", data, plan, mutable_from=issue[:7])
        if a.part == "weather":
            import weather_archive
            for act, name, m, enc, dst in weather_archive.partitions(data, mutable_from=(d - timedelta(days=40)).strftime("%Y-%m")):
                check_allowed(dst, data)
                check_dest(dst)
                if enc is not None:
                    frames.append((enc, dst))
                plan.append((act, f"{name}[{m}]", dst))
            lab = weather_archive.labels_file(SP)
            if os.path.exists(lab):   # the S3/API labels of grid_prev_hist: rewritten as it grows (JSON, no values)
                dst = f"{data}/{weather_archive.ARCHIVE}/grid_prev_hist/sources.json"
                check_dest(dst)
                check_content(lab)
                same = os.path.exists(dst) and open(dst, "rb").read() == open(lab, "rb").read()
                plan.append(("same" if same else "copy", lab, dst))
        if a.part == "research":
            src = f"{SP}/{RESEARCH_SRC}/{ds}"
            sums = read_research_sums(f"{src}/SHA256SUMS", ds)
            print(f"source {src}: sha256sum -c: {len(sha256sum_c(src))} OK")
            no_prices_check(d, src, sums, extra_stores=[f"{SP}/live_data/prices_v3_DE_LU.json.gz",
                                                        f"{SP}/live/stores/prices_v3_DE_LU.json.gz"])
            for name in sums:
                if name.endswith(".json"):
                    check_manifest(f"{src}/{name}")
            for name in [*sums, "SHA256SUMS"]:
                place(f"{src}/{name}", f"{data}/{RESEARCH_DIR}/{ds}/{name}", plan)
        if a.part in ("scores", "all"):
            for name in sorted(os.listdir(live)):
                if re.fullmatch(r"score_[a-z]+\.md", name):
                    place(f"{live}/{name}", f"{data}/scores/{ds}/{name}", plan)
            src, dst = f"{SP}/live/scores.csv", f"{data}/scores/scores.csv"
            check_allowed(src, SP)
            check_dest(dst)
            check_content(src)
            new = open(src, "rb").read()
            old = open(dst, "rb").read() if os.path.exists(dst) else b""
            ext = b",team_blend,policy_id"
            if old and not new.startswith(old):
                # the one allowed change of an existing line: the header extended once by the two team columns (2026-12-07)
                oh, _, orest = old.partition(b"\n")
                nh, _, nrest = new.partition(b"\n")
                if not (nh == oh + ext and not oh.endswith(ext) and nrest.startswith(orest)):
                    raise Refused(f"refused: {src} does not extend {dst} (scores.csv is append only)")
                print("scores.csv: header extended by team_blend,policy_id (once); every row kept")
            plan.append(("same" if new == old else ("append" if old else "copy"), src, dst))
    except Refused as e:
        sys.exit(str(e))

    written = []
    for act, src, dst in plan:
        print(f"{act:8s} {os.path.relpath(dst, data)}  <- {src}")
        if a.dry_run or act in ("same", "kept"):
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if act in ("copy", "append"):
            fd = os.open(f"{dst}.tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
            with os.fdopen(fd, "wb") as f:
                f.write(open(src, "rb").read())
            os.replace(f"{dst}.tmp", dst)
        written.append(os.path.relpath(dst, data))
    if a.dry_run:
        print("dry run: nothing written")
        return
    for df, dst in frames:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        df.to_parquet(dst)
        back = pd.read_parquet(dst)
        pd.testing.assert_frame_equal(back, df, check_freq=False)   # round trip
    for act, src, dst in plan:
        if act in ("copy", "same", "append") and "[" not in src and open(src, "rb").read() != open(dst, "rb").read():
            sys.exit(f"verify failed: {dst} != {src}")
    if a.part == "research":
        print(f"destination {RESEARCH_DIR}/{ds}: sha256sum -c: {len(sha256sum_c(f'{data}/{RESEARCH_DIR}/{ds}'))} OK")
    if a.part in ("forecast", "all"):
        print(f"destination forecasts/{ds}: sha256sum -c: {len(sha256sum_c(f'{data}/forecasts/{ds}'))} OK")
    print(f"{len(written)} file(s) written, {sum(p[0] in ('same', 'kept') for p in plan)} unchanged")
    if a.commit and written:
        subprocess.run(["git", "-C", data, "add", "--", *written], check=True)
        subprocess.run(["git", "-C", data, "commit", "-q", "-m", f"Data D={ds} ({a.part}) from lab/live/export_data.py",
                        "--", *written], check=True)
        print("committed (not pushed): " + subprocess.run(["git", "-C", data, "log", "-1", "--format=%h %s"],
                                                           capture_output=True, text=True).stdout.strip())


if __name__ == "__main__":
    main()
