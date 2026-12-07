"""Cold start of the app's stores in a fresh container (midnight cycle, 2026-12-07).

A cloud container starts with an empty $LAB_SP. The prices may not be kept anywhere but scratch (no-prices rule), so
they are fetched again on every cold start; the weather stores either come from the data repository's persisted
partitions (lab/live/store_archive.py) or, when those are absent, from Open-Meteo's historical-forecast host.
Everything goes through the app's own store classes (as live_fetch.py and fetch_fresh.py), into SP/live/stores.

  prices       8 zones, energy-charts (the app's 31 s politeness limit between requests)
  generation   DE TSO day-ahead wind / solar / load, energy-charts (180-day chunks, 4 production types)
  gas          THE (DE, AT, BE stores)
  weather      8 zone stores (weather_v2) and the DE grid store (gridweather_v1), Open-Meteo historical-forecast host
               (quota-limited; the shared egress IP usually has the daily quota spent by the evening)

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

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SP = os.path.realpath(os.environ.get("LAB_SP", os.path.join(REPO, "scratch")))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from labutil import atomic_write, clean_err  # noqa: E402

STORES = f"{SP}/live/stores"
ZONES = ["DE", "AT", "BE", "FR", "NL", "SE4", "DK1", "DK2"]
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

    async def prices():
        r = {}
        for z in ZONES:
            p = await PriceStore(PriceRegionName(z).to_region(), STORES).load()
            await p.fetch_missing_data(start, now + timedelta(days=2))
            r[z] = {"rows": len(p.data), "first": str(p.data.index.min()), "last": str(p.get_last_known())}
        return r

    async def generation():
        g = await GenerationForecastStore(de, STORES).load()
        await g.fetch_missing_data(start, now + timedelta(days=2))
        return {"rows": len(g.data), "first": str(g.data.index.min()), "last": str(g.data.dropna().index.max())}

    async def gas():
        r = {}
        for z in ("DE", "AT", "BE"):
            g = await GasPriceStore(PriceRegionName(z).to_region(), STORES).load()
            await g.fetch_missing_data(start, now + timedelta(days=2))
            r[z] = {"rows": len(g.data), "first": str(g.data.index.min()), "last": str(g.data.dropna().index.max())}
        return r

    async def weather():
        r = {}
        for name, cls, region in [("GRID", GridWeatherStore, de)] + [(z, WeatherStore, PriceRegionName(z).to_region()) for z in ZONES]:
            w = await cls(region, STORES).load()
            try:
                # history only (the historical-forecast host); the live fetch adds the forecast window
                await w.fetch_missing_data(start, now - timedelta(days=1, minutes=5))
            except Exception as e:  # noqa: BLE001
                r[name] = {"error": clean_err(e, 200, SP)}
                continue
            r[name] = {"rows": len(w.data), "first": str(w.data.index.min()), "last": str(w.data.index.max())}
        return r

    fns = {"prices": prices, "generation": generation, "gas": gas, "weather": weather}
    # energy-charts parts share the app's 31 s limiter, so running them together costs nothing extra
    await asyncio.gather(*(timed(p, fns[p]()) for p in parts))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=None, help="first day to fetch (default: today - 560 d)")
    ap.add_argument("--parts", default="prices,generation,gas,weather")
    a = ap.parse_args()
    start = date.fromisoformat(a.start) if a.start else date.today() - timedelta(days=560)
    t0 = time.time()
    out = asyncio.run(run(datetime(start.year, start.month, start.day, tzinfo=timezone.utc), a.parts.split(",")))
    out["total_secs"] = round(time.time() - t0, 1)
    atomic_write(f"{SP}/live/bootstrap_log.json", json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
