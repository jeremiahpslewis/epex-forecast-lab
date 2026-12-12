"""Cold start of the app's stores in a fresh container (midnight cycle, 2026-12-07).

A cloud container starts with an empty $LAB_SP. The prices may not be kept anywhere but scratch (no-prices rule), so
they are fetched again on every cold start; the weather stores either come from the data repository's persisted
partitions (lab/live/store_archive.py) or, when those are absent, from Open-Meteo's historical-forecast host.
Everything goes through the app's own store classes (as live_fetch.py and fetch_fresh.py), into SP/live/stores.

  prices       8 zones, energy-charts (the app's 31 s politeness limit between requests)
  generation   DE TSO day-ahead wind / solar / load, energy-charts (180-day chunks, 4 production types)
  gas          THE (DE, AT, BE stores)
  weather      8 zone stores (weather_v2) and the DE grid store (gridweather_v1), Open-Meteo historical-forecast host
               (quota-limited; the shared egress IP usually has the daily quota spent by the evening, and on the night of
               2026-12-08 the host needed ~300 s for 3 days of one zone, so this path is impractical in a nightly window)
  weather-s3   the same stores from Open-Meteo's S3 bucket (s3_weather.py store --mode rolling, the data/ series the API
               reads), one process per store-month, S3_PARALLEL at once; the source of the persisted history since
               2026-12-08 (the owner made S3 the standing live source on 2026-12-07). Month parts are kept in
               SP/s3hist (resumable); rows already in a store are not replaced.

Only missing ranges are fetched, so a rerun on a warm scratch costs a few requests. Prints the seconds per part and
writes SP/live/bootstrap_log.json.

usage: tsvenv/bin/python lab/live/bootstrap_stores.py [--start 2025-03-01] [--parts prices,generation,gas,weather]
"""
import argparse
import asyncio
import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone

import aiohttp
import pandas as pd

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SP = os.path.realpath(os.environ.get("LAB_SP", os.path.join(REPO, "scratch")))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from labutil import atomic_write, clean_err  # noqa: E402

STORES = f"{SP}/live/stores"
ZONES = ["DE", "AT", "BE", "FR", "NL", "SE4", "DK1", "DK2"]
WEATHER_CHUNK_DAYS = {"zone": 20, "GRID": 8}
_Session = aiohttp.ClientSession


class _ProxySession(_Session):
    """the app's aiohttp sessions ignore HTTPS_PROXY unless trust_env is set (docs/RUNBOOK.md, proxies)"""

    def __init__(self, *a, **k):
        k.setdefault("trust_env", True)
        super().__init__(*a, **k)


aiohttp.ClientSession = _ProxySession


async def run(start: datetime, parts: list[str]) -> dict:
    os.makedirs(STORES, exist_ok=True)
    os.environ["EPEXPREDICTOR_DATADIR"] = STORES
    os.environ.pop("EPEXPREDICTOR_ENTSOE_API_KEY", None)
    sys.path.insert(0, REPO)
    from predictor.model.gaspricestore import GasPriceStore
    from predictor.model.pricestore import PriceStore
    from predictor.model.priceregion import PriceRegionName
    from predictor.model.residualload import GenerationForecastStore, GridWeatherStore
    from predictor.model.weatherstore import WeatherStore
    now = datetime.now(timezone.utc)
    de = PriceRegionName.DE.to_region()
    out: dict = {"start": str(start), "now": now.isoformat(timespec="seconds")}

    async def timed(name, coro):
        t = time.time()
        try:
            out[name] = await coro
        except Exception as e:  # noqa: BLE001
            out[name] = {"error": clean_err(e, 300, SP)}
        out[name] = out[name] if isinstance(out[name], dict) else {"result": out[name]}
        out[name]["secs"] = round(time.time() - t, 1)
        print(f"[{datetime.now(timezone.utc):%H:%M:%S}Z] {name}: {out[name]}", flush=True)

    def warm(store) -> bool:
        """history complete from `start` and current to yesterday: live_fetch.py adds the newest rows itself, so a warm
        store is left alone (otherwise each price zone costs a 31 s energy-charts request for the always-missing future)"""
        d = store.data.dropna() if len(store.data) else store.data
        return len(d) > 0 and d.index.min() <= pd.Timestamp(start) + pd.Timedelta(days=1) \
            and d.index.max() >= pd.Timestamp(now) - pd.Timedelta(days=1)

    async def prices():
        r = {}
        for z in ZONES:
            p = await PriceStore(PriceRegionName(z).to_region(), STORES).load()
            if warm(p):
                r[z] = "warm, left to live_fetch"
                continue
            await p.fetch_missing_data(start, now + timedelta(days=2))
            r[z] = {"rows": len(p.data), "first": str(p.data.index.min()), "last": str(p.get_last_known())}
        return r

    async def generation():
        g = await GenerationForecastStore(de, STORES).load()
        if warm(g):
            return {"warm": "left to live_fetch"}
        await g.fetch_missing_data(start, now + timedelta(days=2))
        return {"rows": len(g.data), "first": str(g.data.index.min()), "last": str(g.data.dropna().index.max())}

    async def gas():
        r = {}
        for z in ("DE", "AT", "BE"):
            g = await GasPriceStore(PriceRegionName(z).to_region(), STORES).load()
            if warm(g):
                r[z] = "warm, left to live_fetch"
                continue
            await g.fetch_missing_data(start, now + timedelta(days=2))
            r[z] = {"rows": len(g.data), "first": str(g.data.index.min()), "last": str(g.data.dropna().index.max())}
        return r

    async def weather():
        r = {}
        for name, cls, region in [("GRID", GridWeatherStore, de)] + [(z, WeatherStore, PriceRegionName(z).to_region()) for z in ZONES]:
            w = await cls(region, STORES).load()
            # history only (the historical-forecast host); the live fetch adds the forecast window. The app's request
            # size (90 days zones, 30 days grid) runs into its 120 s timeout on a busy historical host, so the history
            # is asked for in WEATHER_CHUNK_DAYS pieces, each retried, through the app's own refresh_range.
            cls.MAX_RANGE_DAYS = WEATHER_CHUNK_DAYS["GRID" if name == "GRID" else "zone"]
            errors, n = [], 0
            for rs, re_ in w.gen_missing_date_ranges(start, now - timedelta(days=1, minutes=5)):
                for attempt in range(4):
                    try:
                        await w.refresh_range(rs, re_)
                        n += 1
                        break
                    except Exception as e:  # noqa: BLE001
                        if attempt == 3:
                            errors.append(f"{rs.date()}..{re_.date()}: {clean_err(repr(e), 150, SP)}")
                        await asyncio.sleep(20 * (attempt + 1))
            r[name] = {"requests": n, "rows": len(w.data), "first": str(w.data.index.min()), "last": str(w.data.index.max())}
            if errors:
                r[name]["errors"] = errors[:5]
            print(f"[{datetime.now(timezone.utc):%H:%M:%S}Z] weather {name}: {r[name]}", flush=True)
        return r

    async def weather_s3():
        return await asyncio.to_thread(s3_history, start, now)

    fns = {"prices": prices, "generation": generation, "gas": gas, "weather": weather, "weather-s3": weather_s3}
    # energy-charts parts share the app's 31 s limiter, so running them together costs nothing extra
    await asyncio.gather(*(timed(p, fns[p]()) for p in parts))
    return out


S3_PARALLEL = 10


def s3_history(start: datetime, now: datetime) -> dict:
    """monthly S3 parts for every weather store from `start` to the end of now's month, then merged into the stores"""
    import subprocess
    from concurrent.futures import ThreadPoolExecutor

    import pandas as pd
    from predictor.model.priceregion import PriceRegionName
    from predictor.model.residualload import GridWeatherStore
    from predictor.model.weatherstore import WeatherStore
    d = f"{SP}/s3hist"
    os.makedirs(d, exist_ok=True)
    months = list(pd.date_range(start.date().replace(day=1), now.date(), freq="MS").date)
    jobs = [(st, m) for st in ["GRID"] + ZONES for m in months]

    def one(job):
        st, m = job
        fn = f"{d}/{st}_{m:%Y-%m}.parquet"
        if os.path.exists(fn):
            return job, "have"
        e = (pd.Timestamp(m) + pd.offsets.MonthEnd(0)).date()
        p = subprocess.run([f"{SP}/omvenv/bin/python", "-I", f"{REPO}/lab/inputs/s3_weather.py", "store", "--store", st,
                            "--start", str(m), "--end", str(e), "--mode", "rolling", "--out", fn],
                           cwd=d, capture_output=True, text=True, timeout=1500, env=dict(os.environ, LAB_SP=SP))
        return job, "ok" if p.returncode == 0 and os.path.exists(fn) else f"FAILED: {clean_err(p.stderr[-200:], 200, SP)}"

    with ThreadPoolExecutor(S3_PARALLEL) as ex:
        res = list(ex.map(one, jobs))
    failed = [f"{st} {m}: {r}" for (st, m), r in res if r.startswith("FAILED")]
    out = {"months": len(months), "failed": failed[:10]}
    de = PriceRegionName.DE.to_region()

    async def merge():
        for st in ["GRID"] + ZONES:
            cls, region = (GridWeatherStore, de) if st == "GRID" else (WeatherStore, PriceRegionName(st).to_region())
            w = await cls(region, STORES).load()
            parts = [pd.read_parquet(f"{d}/{st}_{m:%Y-%m}.parquet") for m in months if os.path.exists(f"{d}/{st}_{m:%Y-%m}.parquet")]
            if not parts:
                continue
            df = pd.concat(parts).sort_index()
            df = df[~df.index.duplicated()].dropna()
            df = df[df.index <= pd.Timestamp(now) - pd.Timedelta(days=1)]   # history only; the live fetch adds the forecast
            df.index = pd.DatetimeIndex(df.index).tz_convert("UTC")
            df.index.name = "time"
            assert set(df.columns) == w.expected_columns(), f"{st}: S3 columns != store columns"
            w.data = df.combine_first(w.data) if len(w.data) == 0 else w.data.combine_first(df)   # stored rows win
            w.data.sort_index(inplace=True)
            await w.serialize()
            out[st] = {"rows": len(w.data), "first": str(w.data.index.min()), "last": str(w.data.index.max())}
    asyncio.run(merge())
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=None, help="first day to fetch (default: today - 560 d)")
    ap.add_argument("--parts", default="prices,generation,gas,weather",
                    help="any of prices, generation, gas, weather (API), weather-s3 (S3 bucket)")
    a = ap.parse_args()
    start = date.fromisoformat(a.start) if a.start else date.today() - timedelta(days=560)
    t0 = time.time()
    out = asyncio.run(run(datetime(start.year, start.month, start.day, tzinfo=timezone.utc), a.parts.split(",")))
    out["total_secs"] = round(time.time() - t0, 1)
    atomic_write(f"{SP}/live/bootstrap_log.json", json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
    bad = [p for p, v in out.items() if isinstance(v, dict) and ("error" in v or v.get("failed"))]
    if bad:   # a part that failed must show in the exit code (nightly.sh logs a WARNING on it)
        sys.exit(f"bootstrap parts failed: {bad}")


if __name__ == "__main__":
    main()
