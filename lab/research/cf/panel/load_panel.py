"""Load the CF midnight-gate backtest panel (CF-PANEL, 2026-12-23).

The panel's forecasts are our own output and live in the data repository under
research/backtest_midnight/<D>/ (weather_mode strict: previous-runs vintages, strict whole-day rule) and
research/backtest_midnight_live_like/<D>/ (live_like: the stores a live fetch at the gate would have seen):
forecast_<D>_<member>.csv, tso_<D>.csv, manifest_<D>.json. Actual DE day-ahead prices are NEVER in either
repository: this module fetches them from energy-charts (the source the live scorer uses) into a cache under the
scratch directory and joins them here. The naive baseline (same local quarter hour one week earlier, Europe/Berlin
wall clock, the repeated DST hour taking its first occurrence; lab/live/naive.py) is computed from those prices, so
it is never published either.

    from load_panel import load_panel, load_manifest, load_tidy
    P = load_panel(DATA)                     # wide, CF-DECOMP's layout: index (day, qh), actual, source.member, naive,
                                             # <source>.rl_*_GW, tso_rl_GW (oracle)
    P_ll = load_panel(DATA, "live_like")     # the live-like weather mode
    M = load_manifest(DATA)                  # per day: weather_mode, weather_vintage_source, icon_share_DE, shares, ...
    T = load_tidy(DATA, components=True)     # long: member, D, qh, time_utc, hour_local, forecast, actual, error

Scratch: $CF_PANEL_CACHE, else $LAB_SP/cf_panel, else ./scratch/cf_panel relative to the lab checkout; it must lie
outside both repositories (asserted). Nothing is written anywhere else. Frames that hold `actual` stay in scratch.

CLI: python load_panel.py --data DIR [--mode strict|live_like] [--members ...] [--out FILE.parquet]  (out in scratch)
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
PANEL_DIRS = {"strict": "research/backtest_midnight", "live_like": "research/backtest_midnight_live_like"}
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
    s = s.reindex(full).ffill(limit=3)
    return s[(s.index >= day_index(first)[0]) & (s.index <= day_index(last)[-1])]   # no fill past the requested days


SMARD_URL = "https://www.smard.de/app/chart_data/4169/DE-LU/"   # BNetzA SMARD, filter 4169 = day-ahead price DE-LU


def _smard_prices(first: date, last: date) -> pd.Series | None:
    """second fallback: SMARD (BNetzA) quarter-hourly DE-LU day-ahead prices, EUR/MWh -> ct/kWh, weekly files. Equal to
    energy-charts where both have data (CF-DECOMP, 5,088 QH), but SMARD has gaps (no 2026-12-20): returns None unless
    every quarter hour of first..last is present, so the caller raises rather than join NaN actuals"""
    lo, hi = day_index(first)[0], day_index(last)[-1]
    try:
        with urllib.request.urlopen(SMARD_URL + "index_quarterhour.json", timeout=60) as r:
            stamps = json.loads(r.read())["timestamps"]
        parts = []
        week = pd.Timedelta(days=7, hours=1)
        for ts in stamps:
            t = pd.Timestamp(ts, unit="ms", tz="UTC")
            if t > hi or t + week < lo:
                continue
            with urllib.request.urlopen(f"{SMARD_URL}4169_DE-LU_quarterhour_{ts}.json", timeout=60) as r:
                ser = json.loads(r.read())["series"]
            parts.append(pd.Series([v for _, v in ser], index=pd.to_datetime([t for t, _ in ser], unit="ms", utc=True), dtype=float))
    except Exception:  # noqa: BLE001 - SMARD unreachable: no fallback
        return None
    if not parts:
        return None
    s = pd.concat(parts).sort_index()
    s = s[~s.index.duplicated(keep="last")].dropna() / 10.0
    s = s[(s.index >= lo) & (s.index <= hi)]
    want = pd.date_range(lo, hi, freq="15min")
    if not want.isin(s.index).all():
        return None
    print("energy-charts unavailable: prices from SMARD (BNetzA chart_data 4169)", flush=True)
    return s.reindex(want)


def _local_store_prices(first: date, last: date) -> pd.Series | None:
    """fallback when energy-charts is down: the lab's own DE-LU price store in scratch (the same energy-charts series,
    ct/kWh, written by bootstrap_stores.py / the live fetch), if it covers first..last"""
    sp = os.environ.get("LAB_SP")
    for fn in ([f"{sp}/live/stores/prices_v3_DE_LU.json.gz", f"{sp}/live_data/prices_v3_DE_LU.json.gz"] if sp else []):
        if not os.path.exists(fn):
            continue
        s = pd.read_json(fn, compression="gzip")["price"].astype(float)
        if pd.api.types.is_integer_dtype(s.index.dtype):
            s.index = pd.to_datetime(s.index, unit="ms", utc=True)
        elif s.index.tz is None:
            s.index = s.index.tz_localize("UTC")
        s = s[(s.index >= day_index(first)[0]) & (s.index <= day_index(last)[-1])]
        if len(s) and s.index.min() <= day_index(first)[0] and s.index.max() >= day_index(last)[-1]:
            print(f"energy-charts unavailable: prices from the scratch store {fn}", flush=True)
            return s
    return None


def actual_prices(first: date, last: date, refresh: bool = False) -> pd.Series:
    """cached in scratch (parquet); refetched when the cache does not cover first-7 .. last"""
    fn = f"{cache_dir()}/prices_DE_LU.parquet"
    lo, hi = first - timedelta(days=7), last
    if os.path.exists(fn) and not refresh:
        c = pd.read_parquet(fn)["price"]
        if c.index.min() <= day_index(lo)[0] and c.index.max() >= day_index(hi)[-1]:
            return c
    try:
        s = _fetch_prices(lo, hi)
    except Exception:  # noqa: BLE001 - energy-charts down after the retries: the local store, then SMARD, else the error
        s = _local_store_prices(lo, hi)
        if s is None:
            s = _smard_prices(lo, hi)
        if s is None:
            raise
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


def panel_dir(mode: str) -> str:
    return PANEL_DIRS[mode]


def panel_days(data: str, mode: str = "strict") -> list[date]:
    return sorted(date.fromisoformat(os.path.basename(p)) for p in glob.glob(f"{data}/{panel_dir(mode)}/????-??-??"))


def _days(data, mode, first, last):
    days = [d for d in panel_days(data, mode) if (first is None or str(d) >= first) and (last is None or str(d) <= last)]
    assert days, f"no panel days under {data}/{panel_dir(mode)}"
    return days


def load_panel(data: str, mode: str = "strict", first: str | None = None, last: str | None = None, members=MEMBERS,
               naive: bool = True, rl: bool = True, tso: bool = True, refresh_prices: bool = False) -> pd.DataFrame:
    """Wide panel in CF-DECOMP's layout (lab/research/cf/decomp/live_record.py): index (day, qh); columns
    time_utc, hour_local (local clock hour + minute/60), actual, one column per source.member (champion.trees,
    champion.timestral, champion.market, champion.blend, matched.*, matchedifs.*, upstream.blend), naive, and with
    rl=True the members' residual-load columns as <source>.rl_trees_GW, <source>.rl_mixed_GW,
    <source>.rl_<set>_tso_<wind|solar|load>_GW, <source>.uses_d2_boosters; with tso=True tso_rl_GW (TSO day-ahead
    load - wind - solar for D: an ORACLE, published after the midnight gate) and its parts tso_<load|wind|solar>_GW."""
    days = _days(data, mode, first, last)
    price = actual_prices(days[0], days[-1], refresh_prices)
    frames = []
    for d in days:
        idx = day_index(d)
        loc = idx.tz_convert(TZ)
        f = pd.DataFrame({"day": d, "qh": np.arange(len(idx)), "time_utc": idx,
                          "hour_local": loc.hour + loc.minute / 60.0, "actual": price.reindex(idx).to_numpy(float)})
        for m in members:
            fn = f"{data}/{panel_dir(mode)}/{d}/forecast_{d}_{m}.csv"
            if not os.path.exists(fn):
                continue
            c = read_forecast(fn)
            assert len(c) == len(idx) and (pd.DatetimeIndex(c["time_utc"]) == idx).all(), f"{fn}: index != local day {d}"
            for k in COMPONENTS:
                if k in c.columns:
                    f[f"{m}.{k}"] = c[k].to_numpy(float)
            if rl:
                for k in c.columns:
                    if k.startswith("rl_") or k == "uses_d2_boosters":
                        f[f"{m}.{k}"] = c[k].to_numpy(float)
        if naive:
            f["naive"] = naive_for(idx, price)
        if tso:
            fn = f"{data}/{panel_dir(mode)}/{d}/tso_{d}.csv"
            if os.path.exists(fn):
                t = read_forecast(fn)
                assert (pd.DatetimeIndex(t["time_utc"]) == idx).all(), f"{fn}: index != local day {d}"
                for k in ("tso_rl_GW", "tso_load_GW", "tso_wind_GW", "tso_solar_GW"):
                    f[k] = t[k].to_numpy(float)
        frames.append(f)
    return pd.concat(frames, ignore_index=True).set_index(["day", "qh"])


def load_manifest(data: str, mode: str = "strict", first: str | None = None, last: str | None = None) -> pd.DataFrame:
    """One row per panel day (index day) with the regime flags: weather_mode, weather_vintage_source (api / s3 /
    s3_latest_asof_gate), icon_share_DE and the per-model shares of D's hours (weather_model_mix_DE, model_mix.py;
    NaN for API days, whose model choice is the API's), gate, cutoff, members present and missing, lab commit."""
    rows = []
    for d in _days(data, mode, first, last):
        j = json.load(open(f"{data}/{panel_dir(mode)}/{d}/manifest_{d}.json"))
        mix = j.get("weather_model_mix_DE") or {}
        any_m = next(iter(j.get("members", {}).values()), {})
        r = {"day": d, "weather_mode": j.get("weather_mode", mode), "weather_vintage_source": j.get("weather_vintage_source"),
             "icon_share_DE": mix.get("icon_share", np.nan), "gate": any_m.get("gate"), "cutoff": any_m.get("cutoff"),
             "members": ",".join(sorted(j.get("members", {}))), "missing_members": ",".join(j.get("missing_members", [])),
             "lab_commit": j.get("lab_commit")}
        for k, v in (mix.get("shares") or {}).items():
            r[f"share_{k}"] = v
        rows.append(r)
    return pd.DataFrame(rows).set_index("day")


def load_tidy(data: str, mode: str = "strict", first: str | None = None, last: str | None = None, members=MEMBERS,
              components: bool = False, naive: bool = True, refresh_prices: bool = False) -> pd.DataFrame:
    """Long form: member, D, qh, time_utc, hour_local (integer hour), forecast, actual, error (= forecast - actual).
    member is the blend under the member's name (e.g. "champion"), or "champion.trees" etc. with components=True."""
    P = load_panel(data, mode, first, last, members, naive=naive, rl=False, tso=False, refresh_prices=refresh_prices)
    cols = [c for c in P.columns if "." in c and (components or c.endswith(".blend"))] + (["naive"] if naive else [])
    rows = []
    for c in cols:
        name = c[:-len(".blend")] if c.endswith(".blend") else c
        rows.append(pd.DataFrame({"member": name, "D": P.index.get_level_values("day"), "qh": P.index.get_level_values("qh"),
                                  "time_utc": P["time_utc"].to_numpy(), "hour_local": np.floor(P["hour_local"]).astype(int).to_numpy(),
                                  "forecast": P[c].to_numpy(float), "actual": P["actual"].to_numpy(float)}))
    df = pd.concat(rows, ignore_index=True).dropna(subset=["forecast"])
    df["error"] = df["forecast"] - df["actual"]
    return df.reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="checkout of epex-forecast-data")
    ap.add_argument("--members", default=",".join(MEMBERS))
    ap.add_argument("--mode", choices=sorted(PANEL_DIRS), default="strict")
    ap.add_argument("--components", action="store_true")
    ap.add_argument("--out", help="parquet file to write (must be in the scratch cache directory)")
    a = ap.parse_args()
    df = load_tidy(a.data, a.mode, members=a.members.split(","), components=a.components)
    s = df.assign(ae=df["error"].abs()).groupby("member").agg(days=("D", "nunique"), mae=("ae", "mean"), bias=("error", "mean"))
    print(s.round(3).to_string())
    if a.out:
        out = os.path.realpath(a.out)
        assert out.startswith(cache_dir() + os.sep), f"--out must be inside {cache_dir()} (it holds prices)"
        load_panel(a.data, a.mode, members=a.members.split(",")).to_parquet(out)
        print("wrote", out)


if __name__ == "__main__":
    main()
