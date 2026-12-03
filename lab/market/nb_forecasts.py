"""
Neighbours' day-ahead residual-load forecasts for the market model's neighbour term (marketmodel.neighbour_imports;
docs/results/P/NEIGHBOUR_RL.md).

fetch: ENTSO-E day-ahead total load forecast (A65/A01) and day-ahead wind and solar forecast (A69/A01) for FR, NL, BE,
       AT, PL, CZ, CH, DK_1, DK_2 into $LAB_SP/entsoe/neighbours/ext/<zone>_{load,ws}.parquet. The key is read from
       $LAB_SP/entsoe/key and never printed.
build: residual load = load forecast - wind and solar forecasts, per zone (DK = DK_1 + DK_2), quarter-hourly in UTC,
       from the earlier fetch ($LAB_SP/entsoe/neighbours/derived, 2025-10-01..2026-11-09) and the ext fetch, into
       $LAB_SP/entsoe/neighbours/nb_rl.parquet with columns rl_fr .. rl_dk (GW), as scarcity_bt.NB.
Data stay in scratch. PL, CZ, CH are ENTSO-E data (load forecasts CC BY; wind/solar forecasts not on the CC BY list):
internal use only, no per-zone figures in the repos.
usage: LAB_SP=... python lab/market/nb_forecasts.py fetch 2026-11-09 2026-12-05
       LAB_SP=... python lab/market/nb_forecasts.py build
"""
import glob
import os
import sys
import time

import pandas as pd

SP = os.path.realpath(os.environ["LAB_SP"])
BASE = f"{SP}/entsoe/neighbours"
ZONES = ["FR", "NL", "BE", "AT", "PL", "CZ", "CH", "DK_1", "DK_2"]
COLS = {"FR": "rl_fr", "NL": "rl_nl", "BE": "rl_be", "AT": "rl_at", "PL": "rl_pl", "CZ": "rl_cz", "CH": "rl_ch"}


def fetch(a, b):
    from entsoe import EntsoePandasClient
    key = open(f"{SP}/entsoe/key").read().strip()
    cl = EntsoePandasClient(api_key=key)
    out = f"{BASE}/ext"
    os.makedirs(out, exist_ok=True)
    start, end = pd.Timestamp(a, tz="Europe/Brussels"), pd.Timestamp(b, tz="Europe/Brussels")
    for z in ZONES:
        for kind in ("load", "ws"):
            fn = f"{out}/{z}_{kind}.parquet"
            for k in range(4):
                try:
                    x = cl.query_load_forecast(z, start=start, end=end) if kind == "load" else \
                        cl.query_wind_and_solar_forecast(z, start=start, end=end)
                    x = x.to_frame() if isinstance(x, pd.Series) else x
                    x.to_parquet(fn)
                    print(z, kind, x.shape, x.index.min(), x.index.max(), flush=True)
                    break
                except Exception as e:  # noqa: BLE001
                    print(z, kind, "retry", k, type(e).__name__, flush=True)
                    time.sleep(10 * (k + 1))
            time.sleep(1)


# series that were NOT yet published for D when fetched hours after the 2026-12-03 gate (fetch of 2026-12-03, ~14 UTC):
# wind/solar forecasts of FR, PL, CH, DK_1, DK_2 and the NL load forecast. ENTSO-E day-ahead wind and solar forecasts are
# due by 18:00 on D-1 (after the 12:00 gate); load forecasts two hours before the gate.
LATE = {("FR", "ws"), ("PL", "ws"), ("CH", "ws"), ("DK_1", "ws"), ("DK_2", "ws"), ("NL", "load")}


def zone_rl(z, late="none"):
    """late: 'none' (use as published), 'lag' (late series taken from 24 h earlier), 'drop' (late series at their
    mean over the frame)"""
    parts = []
    for src in (f"{BASE}/derived/{z}_load_15min.parquet", f"{BASE}/ext/{z}_load.parquet"):
        if os.path.exists(src):
            x = pd.read_parquet(src).iloc[:, 0]
            x.index = pd.DatetimeIndex(x.index).tz_convert("UTC")
            parts.append(x)
    load = pd.concat(parts)
    load = load[~load.index.duplicated(keep="last")].sort_index().resample("15min").mean().interpolate(limit=4)
    load = adjust(load, (z, "load") in LATE, late)
    parts = []
    for src in (f"{BASE}/derived/{z}_ws_15min.parquet", f"{BASE}/ext/{z}_ws.parquet"):
        if os.path.exists(src):
            x = pd.read_parquet(src).sum(axis=1, min_count=1)
            x.index = pd.DatetimeIndex(x.index).tz_convert("UTC")
            parts.append(x)
    ws = pd.concat(parts)
    ws = ws[~ws.index.duplicated(keep="last")].sort_index().resample("15min").mean().interpolate(limit=4)
    ws = adjust(ws, (z, "ws") in LATE, late)
    return (load - ws.reindex(load.index)) / 1000.0


def adjust(x, is_late, late):
    if not is_late or late == "none":
        return x
    if late == "lag":
        return x.shift(96)
    return pd.Series(x.mean(), index=x.index)


def build():
    for late, fn in (("none", "nb_rl"), ("lag", "nb_rl_lag"), ("drop", "nb_rl_drop")):
        r = {COLS[z]: zone_rl(z, late) for z in COLS}
        r["rl_dk"] = zone_rl("DK_1", late) + zone_rl("DK_2", late)
        nb = pd.DataFrame(r)
        nb.to_parquet(f"{BASE}/{fn}.parquet")
    print(nb.index.min(), nb.index.max(), len(nb), "rows; complete rows", int(nb.notna().all(axis=1).sum()))


if __name__ == "__main__":
    fetch(sys.argv[2], sys.argv[3]) if sys.argv[1] == "fetch" else build()
