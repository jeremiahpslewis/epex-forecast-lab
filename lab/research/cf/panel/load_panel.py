"""Load the CF midnight-gate backtest panel as a tidy frame (CF-PANEL, 2026-12-23).

The panel's forecasts are our own output and live in the data repository under
research/backtest_midnight/<D>/forecast_<D>_<member>.csv (header lines start with '#'; columns time_utc, time_local,
the members' components and `blend`). Actual DE day-ahead prices are NEVER in either repository: this module fetches
them from energy-charts (the source the live scorer uses) into a cache under the scratch directory and joins them here.
The naive baseline (same local quarter hour one week earlier, Europe/Berlin wall clock; lab/live/naive.py) is computed
from those prices, so it is never published either.

    from load_panel import load_panel
    df = load_panel("/home/user/epex-forecast-data")      # every member, every day, the blend column only
    df = load_panel(DATA, members=["champion"], components=True)   # trees / timestral / market / blend as members

Returns columns: member, D (datetime.date, local delivery day), qh (0-based local quarter hour of D: 0..91/95/99),
time_utc, hour_local (0..23 local wall-clock hour, for presentation), forecast, actual, error (= forecast - actual),
all in ct/kWh. member is e.g. "champion" (its blend), or "champion.trees" with components=True.

Scratch: $CF_PANEL_CACHE, else $LAB_SP/cf_panel, else ./scratch/cf_panel relative to the lab checkout; it must lie
outside both repositories (asserted). Nothing is written anywhere else.

CLI: python load_panel.py --data DIR [--members champion,matched] [--out FILE.parquet]  (the out file must be in scratch)
"""
import argparse
import glob
import io
import json
import os
import time
import urllib.request
from datetime import date, timedelta

import numpy as np
import pandas as pd

TZ = "Europe/Berlin"
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))
PANEL_DIR = "research/backtest_midnight"
EC_URL = "https://api.energy-charts.info/price?bzn=DE-LU&start={s}&end={e}"
MEMBERS = ("champion", "matched", "matchedifs", "upstream")
COMPONENTS = ("trees", "timestral", "market", "blend")


def cache_dir() -> str:
    d = os.environ.get("CF_PANEL_CACHE") or (f"{os.environ['LAB_SP']}/cf_panel" if os.environ.get("LAB_SP")
                                             else os.path.join(REPO, "scratch", "cf_panel"))
    d = os.path.realpath(d)
    lab_scratch = os.path.join(REPO, "scratch")          # git-ignored in the lab checkout
    data_repo = os.path.realpath(os.path.join(REPO, "..", "epex-forecast-data"))
    inside = lambda root: d == root or d.startswith(root + os.sep)   # noqa: E731
    assert not inside(data_repo) and (not inside(REPO) or inside(lab_scratch)), f"price cache {d} lies inside a repository"
    os.makedirs(d, exist_ok=True)
    return d


def day_index(d: date) -> pd.DatetimeIndex:
    s = pd.Timestamp(d.isoformat(), tz=TZ)
    e = pd.Timestamp((d + timedelta(days=1)).isoformat(), tz=TZ)
    return pd.date_range(s, e, freq="15min", inclusive="left").tz_convert("UTC")


def _fetch_prices(first: date, last: date) -> pd.Series:
    """DE-LU day-ahead prices (ct/kWh, UTC index) for local days first..last, from energy-charts, in 60-day pieces"""
    out = []
    d = first
    while d <= last:
        e = min(last, d + timedelta(days=59))
        s_utc = day_index(d)[0].strftime("%Y-%m-%dT%H:%MZ")
        e_utc = (day_index(e)[-1]).strftime("%Y-%m-%dT%H:%MZ")
        for attempt in range(5):
            try:
                with urllib.request.urlopen(EC_URL.format(s=s_utc, e=e_utc), timeout=120) as r:
                    j = json.loads(r.read())
                break
            except Exception:  # noqa: BLE001 - energy-charts answers 503 at times; back off and retry
                if attempt == 4:
                    raise
                time.sleep(20 * (attempt + 1))
        idx = pd.to_datetime(j["unix_seconds"], unit="s", utc=True)
        out.append(pd.Series(np.asarray(j["price"], dtype=float) / 10.0, index=idx))   # EUR/MWh -> ct/kWh
        d = e + timedelta(days=1)
    s = pd.concat(out).sort_index()
    s = s[~s.index.duplicated(keep="last")]
    # hourly-resolution periods (before the 15-minute auction) are expanded to quarter hours
    full = pd.date_range(s.index.min(), s.index.max() + pd.Timedelta(minutes=45), freq="15min")
    return s.reindex(full).ffill(limit=3)


def actual_prices(first: date, last: date, refresh: bool = False) -> pd.Series:
    """cached in scratch (parquet); refetched when the cache does not cover first-7 .. last"""
    fn = f"{cache_dir()}/prices_DE_LU.parquet"
    lo, hi = first - timedelta(days=7), last
    if os.path.exists(fn) and not refresh:
        c = pd.read_parquet(fn)["price"]
        if c.index.min() <= day_index(lo)[0] and c.index.max() >= day_index(hi)[-1]:
            return c
    s = _fetch_prices(lo, hi)
    if os.path.exists(fn):
        s = s.combine_first(pd.read_parquet(fn)["price"])
    s.rename("price").to_frame().to_parquet(fn)
    return s


def naive_for(idx_utc: pd.DatetimeIndex, price: pd.Series) -> np.ndarray:
    """same local wall-clock quarter hour 7 days earlier (the repeated DST hour takes its first occurrence)"""
    by_local = price.copy()
    by_local.index = price.index.tz_convert(TZ).tz_localize(None)
    by_local = by_local[~by_local.index.duplicated(keep="first")]
    want = idx_utc.tz_convert(TZ).tz_localize(None) - pd.Timedelta(days=7)
    return by_local.reindex(want).to_numpy(float)


def read_forecast(fn: str) -> pd.DataFrame:
    with open(fn) as f:
        body = "".join(ln for ln in f if not ln.startswith("#"))
    df = pd.read_csv(io.StringIO(body))
    df["time_utc"] = pd.to_datetime(df["time_utc"], utc=True)
    return df


def panel_days(data: str) -> list[date]:
    return sorted(date.fromisoformat(os.path.basename(p)) for p in glob.glob(f"{data}/{PANEL_DIR}/????-??-??"))


def load_panel(data: str, members=MEMBERS, components: bool = False, first: str | None = None, last: str | None = None,
               naive: bool = True, refresh_prices: bool = False) -> pd.DataFrame:
    days = [d for d in panel_days(data) if (first is None or str(d) >= first) and (last is None or str(d) <= last)]
    assert days, f"no panel days under {data}/{PANEL_DIR}"
    price = actual_prices(days[0], days[-1], refresh_prices)
    rows = []
    for d in days:
        idx = day_index(d)
        act = price.reindex(idx).to_numpy(float)
        base = {"D": d, "qh": np.arange(len(idx)), "time_utc": idx, "hour_local": idx.tz_convert(TZ).hour, "actual": act}
        for m in members:
            fn = f"{data}/{PANEL_DIR}/{d}/forecast_{d}_{m}.csv"
            if not os.path.exists(fn):
                continue
            f = read_forecast(fn)
            assert len(f) == len(idx) and (pd.DatetimeIndex(f["time_utc"]) == idx).all(), f"{fn}: index != local day {d}"
            for c in (COMPONENTS if components else ("blend",)):
                if c not in f.columns:
                    continue
                name = m if c == "blend" else f"{m}.{c}"
                rows.append(pd.DataFrame(base | {"member": name, "forecast": f[c].to_numpy(float)}))
        if naive:
            rows.append(pd.DataFrame(base | {"member": "naive", "forecast": naive_for(idx, price)}))
    df = pd.concat(rows, ignore_index=True)
    df["error"] = df["forecast"] - df["actual"]
    return df[["member", "D", "qh", "time_utc", "hour_local", "forecast", "actual", "error"]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="checkout of epex-forecast-data")
    ap.add_argument("--members", default=",".join(MEMBERS))
    ap.add_argument("--components", action="store_true")
    ap.add_argument("--out", help="parquet file to write (must be in the scratch cache directory)")
    a = ap.parse_args()
    df = load_panel(a.data, a.members.split(","), a.components)
    s = df.assign(ae=df["error"].abs()).groupby("member").agg(days=("D", "nunique"), mae=("ae", "mean"), bias=("error", "mean"))
    print(s.round(3).to_string())
    if a.out:
        out = os.path.realpath(a.out)
        assert out.startswith(cache_dir() + os.sep), f"--out must be inside {cache_dir()} (it holds prices)"
        df.to_parquet(out)
        print("wrote", out)


if __name__ == "__main__":
    main()
