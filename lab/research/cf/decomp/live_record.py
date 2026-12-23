"""Live midnight-gate record as a CF panel (CF-DECOMP).

Reads the issued member forecasts from the data repository (forecasts/<D>/forecast_<D>_all.csv and
team_forecast_<D>.csv) and DE day-ahead prices from energy-charts into a SCRATCH cache. Prices never enter a
repository: the cache path must be outside both repos (default $CF_SCRATCH/act/de_prices.json).

Output, the canonical CF panel layout used by decomp.py and score.py:
    a pandas DataFrame indexed by (day: datetime.date, qh: int local quarter-hour index 0..n-1), columns
    time_utc, hour_local (float, local clock hour of the QH start), actual, and one column per member (ct/kWh).
Members are named <source>.<member>, e.g. champion.blend, team, naive.
"""
from __future__ import annotations

import json
import os
import urllib.request
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd

DATA = os.environ.get("EPEX_DATA_DIR", "/home/user/epex-forecast-data")
SCRATCH = os.environ.get("CF_SCRATCH", "/tmp/cf_scratch")
BERLIN = "Europe/Berlin"
MIDNIGHT_FIRST_D = date(2026, 12, 10)

SRC = ("app", "champion", "matched", "matchedifs")
MEM = ("trees", "timestral", "market", "blend")


def _fetch_prices(start: date, end: date, path: str) -> pd.Series:
    """DE-LU day-ahead prices (ct/kWh) indexed by UTC time, for local days start..end inclusive. Scratch cache only."""
    lo = pd.Timestamp(start.isoformat(), tz=BERLIN).tz_convert("UTC")
    hi = pd.Timestamp((end + timedelta(days=1)).isoformat(), tz=BERLIN).tz_convert("UTC")
    cache = {}
    if os.path.exists(path):
        cache = json.load(open(path))
    s = pd.Series({pd.Timestamp(int(k), unit="s", tz="UTC"): v for k, v in cache.items()}, dtype=float)
    need = pd.date_range(lo, hi, freq="15min", inclusive="left")
    if len(s) == 0 or not need.isin(s.index).all():
        url = (f"https://api.energy-charts.info/price?bzn=DE-LU&start={lo.strftime('%Y-%m-%dT%H:%MZ')}"
               f"&end={hi.strftime('%Y-%m-%dT%H:%MZ')}")
        import time
        for k in range(5):     # energy-charts answers 503 inside its ~31 s spacing
            try:
                d = json.load(urllib.request.urlopen(url, timeout=90))
                break
            except Exception:
                if k == 4:
                    raise
                time.sleep(35)
        for t, p in zip(d["unix_seconds"], d["price"]):
            if p is not None:
                cache[str(int(t))] = p / 10.0          # EUR/MWh -> ct/kWh
        os.makedirs(os.path.dirname(path), exist_ok=True)
        json.dump(cache, open(path, "w"))
        s = pd.Series({pd.Timestamp(int(k), unit="s", tz="UTC"): v for k, v in cache.items()}, dtype=float)
    return s.sort_index()


def _fetch_tso(start: date, end: date, path: str) -> pd.DataFrame:
    """TSO day-ahead load, wind (on+offshore), solar for DE [GW], energy-charts public_power_forecast; scratch cache.
    These are the published figures for D, an ORACLE for D (published on the morning of D-1, after the gate)."""
    import time
    lo = pd.Timestamp(start.isoformat(), tz=BERLIN).tz_convert("UTC")
    hi = pd.Timestamp((end + timedelta(days=1)).isoformat(), tz=BERLIN).tz_convert("UTC")
    if os.path.exists(path):
        T = pd.read_pickle(path)
        if T.index.min() <= lo and T.index.max() >= hi - pd.Timedelta("15min"):
            return T
    cols = {}
    for t in ("wind_onshore", "wind_offshore", "solar", "load"):
        url = (f"https://api.energy-charts.info/public_power_forecast?country=de&production_type={t}"
               f"&forecast_type=day-ahead&start={lo.strftime('%Y-%m-%dT%H:%MZ')}&end={hi.strftime('%Y-%m-%dT%H:%MZ')}")
        for k in range(5):
            try:
                j = json.load(urllib.request.urlopen(url, timeout=90))
                break
            except Exception:
                if k == 4:
                    raise
                time.sleep(35)
        key = "forecast_values" if "forecast_values" in j else [x for x in j if x not in ("unix_seconds",)][0]
        cols[t] = pd.Series(j[key], index=pd.to_datetime(j["unix_seconds"], unit="s", utc=True), dtype=float) / 1000
        time.sleep(32)
    T = pd.DataFrame(cols)
    T = T.resample("15min").mean().interpolate(limit=3)
    T["tso_rl_GW"] = T["load"] - T["wind_onshore"] - T["wind_offshore"] - T["solar"]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    T.to_pickle(path)
    return T


def _read_day(d: date) -> pd.DataFrame | None:
    base = os.path.join(DATA, "forecasts", d.isoformat())
    f_all = os.path.join(base, f"forecast_{d}_all.csv")
    if not os.path.exists(f_all):
        return None
    a = pd.read_csv(f_all, comment="#")
    out = pd.DataFrame({"time_utc": pd.to_datetime(a["time_utc"].str.replace("Z", ""), utc=True)})
    for s in SRC:
        for m in MEM:
            c = f"{s}_{m}"
            if c in a:
                out[f"{s}.{m}"] = a[c].astype(float)
    for c in ("champion_rl_trees_GW", "champion_rl_mixed_GW", "matched_rl_trees_GW", "matchedifs_rl_trees_GW"):
        if c in a:
            src, rest = c.split("_", 1)
            out[f"{src}.{rest}"] = a[c].astype(float)
    if "upstream_blend" in a:
        out["upstream.blend"] = a["upstream_blend"].astype(float)
    f_team = os.path.join(base, f"team_forecast_{d}.csv")
    if os.path.exists(f_team):
        t = pd.read_csv(f_team, comment="#")
        out["team"] = t["blend"].astype(float).values
        out["team_source"] = t["source"].values
    return out


def load(start: date = MIDNIGHT_FIRST_D, end: date | None = None, prices_path: str | None = None,
         tso: bool = True) -> pd.DataFrame:
    """Live record for delivery days start..end whose prices are complete. naive = DE price at same local QH, D-7."""
    prices_path = prices_path or os.path.join(SCRATCH, "act", "de_prices.json")
    days = sorted(date.fromisoformat(x) for x in os.listdir(os.path.join(DATA, "forecasts")))
    days = [d for d in days if d >= start and (end is None or d <= end)]
    px = _fetch_prices(min(days) - timedelta(days=7), max(days), prices_path)
    T = _fetch_tso(min(days), max(days), os.path.join(SCRATCH, "act", "tso_da.pkl")) if tso else None
    rows = []
    for d in days:
        f = _read_day(d)
        if f is None:
            continue
        f["actual"] = px.reindex(f["time_utc"]).values
        if T is not None:
            f["tso_rl_GW"] = T["tso_rl_GW"].reindex(f["time_utc"]).values
        if not np.isfinite(f["actual"]).all():
            continue
        loc = f["time_utc"].dt.tz_convert(BERLIN)
        f["hour_local"] = loc.dt.hour + loc.dt.minute / 60.0
        # naive: same local wall-clock QH on D-7 (DST days: matched by local clock time)
        prev = (loc - pd.Timedelta(0)).apply(lambda t: t.replace(tzinfo=None) - timedelta(days=7))
        prev_utc = pd.DatetimeIndex(prev).tz_localize(BERLIN, ambiguous="NaT", nonexistent="NaT").tz_convert("UTC")
        f["naive"] = px.reindex(prev_utc).values
        f["day"] = d
        f["qh"] = np.arange(len(f))
        rows.append(f)
    P = pd.concat(rows).set_index(["day", "qh"])
    return P


if __name__ == "__main__":
    P = load()
    print(P.index.get_level_values(0).unique())
    print(P.notna().groupby(level=0).sum().T)
