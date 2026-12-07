"""Persistent history of the 58-point grid previous-runs vintages (d1/d2/d3), accumulated from each morning's
grid_prev_live.parquet, so that the d2-trained residual-load boosters (`matched`, `matchedifs`) keep gaining training
history after the static files end (dense/hist.parquet: d2 to 2026-11-10; fresh_data/grid_prev.parquet: to 2026-11-28).
Owner-approved harness change of 2026-12-02 (docs/MIGRATION.md, open item B2).

Rules (checked on the stored live files, 2026-12-02):
  * until 2026-12-07 only files fetched from the Open-Meteo API were accumulated. Since the owner made S3 the standing
    live weather source (2026-12-07), S3-sourced files are accumulated too (coordinator decision), and every addition
    is labelled with its source in $LAB_SP/dense/grid_prev_hist.sources.json (fetch time, source, rows added, first and
    last valid time), so the S3 rows can be told apart from the API rows;
  * only rows with valid time <= fetch time + 24 h are kept. Later rows of a file can still change in a later fetch (two
    API fetches agree exactly up to about fetch + 41 h and differ after it);
  * the first value stored for a row is kept (existing rows win), so the history never changes after the fact;
  * the harness uses the history only to fill rows the static files and the morning's file do not have, so every
    forecast that was already possible without it is unchanged.

Output: $LAB_SP/dense/grid_prev_hist.parquet (atomic write).
usage: python grid_hist.py seed            # from every $LAB_SP/live/<D>/ with an API-sourced grid_prev_live.parquet
       python grid_hist.py add <live dir>  # one morning (live_fetch.py calls accumulate() itself)
"""
import glob
import json
import os
import sys

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SP = os.path.realpath(os.environ.get("LAB_SP", os.path.join(REPO, "scratch")))
HIST = f"{SP}/dense/grid_prev_hist.parquet"
KEEP_AFTER_FETCH = pd.Timedelta(hours=24)


def _valid(g: pd.DataFrame) -> bool:
    return (isinstance(g.index, pd.DatetimeIndex) and g.index.tz is not None and len(g) > 0
            and all(c.split("_")[0] in ("w120", "sw", "t2") and c.split("_")[-1] in ("d1", "d2", "d3") for c in g.columns))


def accumulate(src: str, fetched_utc, source: str, hist: str = HIST) -> dict:
    """add one morning's file to the history; returns a small summary for the fetch log"""
    if source not in ("api", "s3"):
        return {"added": 0, "skipped": f"source {source}"}
    g = pd.read_parquet(src)
    if not _valid(g):
        return {"added": 0, "skipped": "malformed file"}
    g = g[g.index <= pd.Timestamp(fetched_utc) + KEEP_AFTER_FETCH]
    if os.path.exists(hist):
        h = pd.read_parquet(hist)
        new_rows = g.index.difference(h.index)
        out = h.combine_first(g)            # existing values win
    else:
        new_rows, out = g.index, g
    out = out.sort_index()
    os.makedirs(os.path.dirname(hist), exist_ok=True)
    tmp = hist + ".tmp"
    out.to_parquet(tmp)
    os.replace(tmp, hist)
    lab = hist.replace(".parquet", ".sources.json")
    try:
        labels = json.load(open(lab))
    except (OSError, ValueError):
        labels = []
    if len(new_rows):
        labels.append({"fetched_utc": str(fetched_utc), "source": source, "rows_added": int(len(new_rows)),
                       "first": str(new_rows.min()), "last": str(new_rows.max())})
        with open(lab + ".tmp", "w") as f:
            json.dump(labels, f, indent=1)
        os.replace(lab + ".tmp", lab)
    return {"added": int(len(new_rows)), "rows": int(len(out)), "last": str(out.index.max()), "source": source}


def _source(live_dir: str) -> tuple[str, str] | None:
    try:
        g = json.load(open(f"{live_dir}/fetch_log.json")).get("grid_prev_live", {})
    except (OSError, ValueError):
        return None
    if "error" in g or "fetched_utc" not in g:
        return None
    return g.get("source", "api"), g["fetched_utc"]


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "seed":
        dirs = sorted(d for d in glob.glob(f"{SP}/live/????-??-??") if os.path.exists(f"{d}/grid_prev_live.parquet"))
    elif len(sys.argv) == 3 and sys.argv[1] == "add":
        dirs = [sys.argv[2]]
    else:
        sys.exit(__doc__)
    for d in dirs:
        s = _source(d)
        if s is None:
            print(f"{os.path.basename(d)}: no usable fetch log, skipped")
            continue
        print(f"{os.path.basename(d)}: {accumulate(f'{d}/grid_prev_live.parquet', s[1], s[0])}")


if __name__ == "__main__":
    main()
