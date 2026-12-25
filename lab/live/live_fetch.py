"""Live data fetch for one delivery day D, the app's way (team E). Run by live_forecast.py; usable alone.

Brings the persistent live store directory SP/live/stores up to date with the APP'S OWN store classes and calls (no
re-implementation of any source), then snapshots it to SP/live/<D>/stores for the forecast step:
  - prices, 8 zones (energy-charts, the app's 31 s politeness limit), from the store's last price to now + 2 d;
  - THE gas (DE, AT, BE stores);
  - TSO day-ahead wind / solar / load (energy-charts), as GenerationForecastStore keeps it (a row only when all three
    figures exist, so D's load alone is not stored: the app's behaviour);
  - weather: WeatherStore.refresh_range(now - 1 d, now + 8 d) for the 8 zones and GridWeatherStore for the DE grid,
    exactly the app's refresh_forecasts window. `now` is recomputed right before each store, so the app's own host
    choice (needs_history_query) picks the normal forecast API, api.open-meteo.com. (In the running app `currts` is
    computed once per cycle and the regions are refreshed with 5-20 s pauses, so after about a minute the app itself
    switches to the historical-forecast host for later regions - an app quirk, not reproduced here.)
  - FALLBACK: if a weather request fails (HTTP 429 daily limit), the identical URL is sent to
    previous-runs-api.open-meteo.com, whose unsuffixed variables are the latest forecast (separate quota; minutely_15
    supported). The host used per store is logged.
Also fetched for the matched variant and the log only (not app inputs):
  - Open-Meteo previous-runs d1/d2 for the 58-point grid, D-8 .. D+1 -> SP/live/<D>/grid_prev_live.parquet;
  - energy-charts day-ahead load / wind / solar for D as served now (published-load evidence);
  - Open-Meteo model metadata (last run init / availability) for the models behind the default forecast.
Writes SP/live/<D>/fetch_log.json. Network goes through the session proxy (aiohttp trust_env).

WEATHER SOURCE (flag --weather-source, or env LIVE_WEATHER_SOURCE so live_forecast.py passes it through; default s3).
OWNER DECISION 2026-12-07: S3 is the standing live weather source for every member, every night (no paid Open-Meteo
key; the free API's daily quota on the shared egress IP is spent by the evening, and the source must not flip between
API and S3 from night to night). The API modes stay for replays and a future key:
  api         - unchanged: Open-Meteo HTTP API as above;
  api-then-s3 - API primary and fallback host once each; if both fail, the weather is read from Open-Meteo's open-data
                bucket on AWS S3 (s3_weather.py, run in SP/omvenv; no quota) before keeping the stored forecast;
                grid previous-runs and model metadata likewise fall back to S3;
  s3          - S3 only (no Open-Meteo API call at all).
  S3 values come from data/ (the rolling time series the API itself reads), blended ICON-D2 > ICON-EU > ICON >
  ECMWF IFS. They are close to the API but not identical (S3_WEATHER.md: no ICON-D2-RUC / KNMI NL, temperature not
  corrected), so keep the default `api`; the S3 path is a labelled fallback. Logged per store as source "s3".

usage: tsvenv/bin/python live_fetch.py --day 2026-11-28 [--outdir SP/live/2026-11-28]
"""
import argparse
import asyncio
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import aiohttp
import pandas as pd

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))   # lab checkout root
SP = os.path.realpath(os.environ.get("LAB_SP", os.path.join(REPO, "scratch")))   # scratch: venvs, stores, outputs (README, LAB_SP)
HERE_ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE_)
from labutil import atomic_write, clean_err, kill_group, redact  # noqa: E402
CHILDREN: list = []                         # s3_weather.py children (own process group each), killed on SIGTERM/SIGINT
LIVE_STORES = f"{SP}/live/stores"           # persistent, like the app's data directory
WFT = f"{LIVE_STORES}/weather_fetch_times.json"   # per weather store: when its current forecast was fetched
SEED = f"{SP}/fresh_data/stores"            # initial content (re-fetched app stores up to 2026-11-26)
TZ = ZoneInfo("Europe/Berlin")
ZONES = ["DE", "AT", "BE", "FR", "NL", "SE4", "DK1", "DK2"]
OM_FALLBACK = "previous-runs-api.open-meteo.com"
OM_HOSTS = ("api.open-meteo.com", "historical-forecast-api.open-meteo.com")
META_MODELS = ("dwd_icon_d2", "dwd_icon_eu", "dwd_icon", "dwd_icon_eu_native", "dwd_icon_eu_native_model_level", "ecmwf_ifs025", "ncep_gfs013", "meteofrance_arome_france_hd",
               "knmi_harmonie_arome_europe", "dmi_harmonie_arome_europe")

OMPY = f"{SP}/omvenv/bin/python"           # venv with omfiles (s3_weather.py); never tsvenv/venv
HERE = os.path.dirname(os.path.abspath(__file__))
WEATHER_SOURCE = {"v": os.environ.get("LIVE_WEATHER_SOURCE", "s3")}   # owner decision 2026-12-07: S3 every night
OUTDIR = {"v": None}

REQUESTS: list[dict] = []        # every HTTP request: url (no secrets are used), host, status, time
REWRITE = {"on": False}
_Session = aiohttp.ClientSession


class _LoggedSession(_Session):
    """the app's aiohttp sessions, through the session proxy, with a request log and the Open-Meteo host fallback"""

    def __init__(self, *a, **k):
        k.setdefault("trust_env", True)
        super().__init__(*a, **k)

    async def _request(self, method, url, *a, **k):
        url = str(url)
        if REWRITE["on"]:
            for h in OM_HOSTS:
                url = url.replace(f"https://{h}/", f"https://{OM_FALLBACK}/")
        t = datetime.now(timezone.utc).isoformat(timespec="seconds")
        resp = await super()._request(method, url, *a, **k)
        REQUESTS.append({"t_utc": t, "host": url.split("/")[2], "status": resp.status, "url": redact(url, SP)[:300]})
        return resp


aiohttp.ClientSession = _LoggedSession


def init_env(outdir):
    os.makedirs(LIVE_STORES, exist_ok=True)
    if not os.listdir(LIVE_STORES) and os.path.isdir(SEED):   # a fresh container has no seed: bootstrap_stores.py fills it
        for fn in os.listdir(SEED):
            if fn.endswith(".json.gz"):
                shutil.copy2(f"{SEED}/{fn}", f"{LIVE_STORES}/{fn}")
    os.environ["EPEXPREDICTOR_DATADIR"] = LIVE_STORES
    os.environ.pop("EPEXPREDICTOR_ENTSOE_API_KEY", None)   # the deployed store set has no ENTSO-E data
    sys.path.insert(0, REPO)
    os.makedirs(outdir, exist_ok=True)


def get_json(url):
    t = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                data = json.loads(r.read())
            REQUESTS.append({"t_utc": t, "host": url.split("/")[2], "status": 200, "url": url[:300]})
            return data
        except urllib.error.HTTPError as e:
            REQUESTS.append({"t_utc": t, "host": url.split("/")[2], "status": e.code, "url": url[:300]})
            raise
        except (urllib.error.URLError, ConnectionError, OSError):
            if attempt == 2:
                raise
            time.sleep(10)


def grid_prev_runs(d: date, path: str) -> dict:
    """previous-runs d1/d2 (and d3) for the 58-point grid, D-8 .. D+1, columns as dense/prev.parquet"""
    pts = json.load(open(f"{REPO}/lab/inputs/points.json"))["points"]   # the 58-point grid (was SP/dense/points.json, identical)
    gv = {"wind_speed_120m": "w120", "shortwave_radiation": "sw", "temperature_2m": "t2"}
    s, e = d - timedelta(days=8), d + timedelta(days=1)
    parts = []
    for i0 in range(0, len(pts), 15):
        chunk = pts[i0:i0 + 15]
        url = ("https://previous-runs-api.open-meteo.com/v1/forecast?latitude=" + ",".join(str(p[0]) for p in chunk)
               + "&longitude=" + ",".join(str(p[1]) for p in chunk) + f"&start_date={s}&end_date={e}&hourly="
               + ",".join(f"{v}_previous_day{k}" for v in gv for k in (1, 2, 3)) + "&timezone=UTC")
        data = get_json(url)
        data = [data] if isinstance(data, dict) else data
        assert len(data) == len(chunk), data if isinstance(data, dict) else len(data)
        for i, loc in enumerate(data):
            parts.append(pd.DataFrame({f"{gv[v]}_{i0 + i}_d{k}": loc["hourly"][f"{v}_previous_day{k}"] for v in gv for k in (1, 2, 3)},
                                      index=pd.to_datetime(loc["hourly"]["time"], utc=True)))
        time.sleep(3)
    df = pd.concat(parts, axis=1).astype("float32")
    df.to_parquet(path)
    fetched = pd.Timestamp.now(tz="UTC")
    out = {}
    for k in (1, 2, 3):
        cols = [c for c in df.columns if c.endswith(f"_d{k}")]
        last = df[cols].dropna(how="all").index.max()
        # a value is a genuine k-day-old forecast only if its valid time - 24h*k is before the fetch
        out[f"d{k}_last_valid"] = str(last)
        out[f"d{k}_last_genuine_valid"] = str(min(last, (fetched + pd.Timedelta(hours=24 * k)).floor("1h")))
    out["rows"], out["fetched_utc"] = len(df), fetched.isoformat(timespec="seconds")
    try:
        out["weather_regime_D"] = weather_regime(json.load(open(path + ".s3.parquet.json")), [d])
    except Exception as e:  # noqa: BLE001 - a label only
        out["weather_regime_D"] = {"error": clean_err(e, 120, SP)}
    return out


def s3_run(args: list, out_parquet: str, timeout=600) -> pd.DataFrame:
    """run s3_weather.py in the omfiles venv; returns its frame (complete rows only) and logs the call"""
    t = datetime.now(timezone.utc).isoformat(timespec="seconds")
    # own session, so that a SIGTERM to this script (or a timeout here) takes the whole s3_weather process group down
    p = subprocess.Popen([OMPY, "-I", f"{REPO}/lab/inputs/s3_weather.py", *args, "--out", out_parquet], cwd=HERE,
                         env=dict(os.environ, LAB_SP=SP), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         start_new_session=True)
    CHILDREN.append(p)
    try:
        _, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_group(p)
        raise
    REQUESTS.append({"t_utc": t, "host": "openmeteo.s3.amazonaws.com", "status": p.returncode, "url": " ".join(args)[:300]})
    if p.returncode != 0:
        raise RuntimeError(f"s3_weather.py exit {p.returncode}: {clean_err(err[-300:], 300, SP)}")
    return pd.read_parquet(out_parquet)


def weather_regime(info: dict, days) -> dict:
    """ICON share of the blended values on the given UTC dates, from s3_weather's per-model filled_by_day log:
    'icon' (>= 0.95), 'ifs_fallback' (<= 0.05: ICON missing, IFS used) or 'mixed' (docs/research/cf/ICON_RETURN.md)"""
    days = {str(x) for x in days}
    n = {"icon": 0, "other": 0}
    for m, per_var in info.get("models", {}).items():
        k = "icon" if m.startswith("dwd_icon") else "other"
        n[k] += sum(c for v in per_var.values() for dd, c in v.get("filled_by_day", {}).items() if dd in days)
    tot = n["icon"] + n["other"]
    share = n["icon"] / tot if tot else float("nan")
    regime = "none" if not tot else "icon" if share >= 0.95 else "ifs_fallback" if share <= 0.05 else "mixed"
    return {"icon_share": round(share, 4) if tot else None, "regime": regime, "days": sorted(days)}


def s3_weather_store(name: str, w, t: datetime, outdir: str, d: date | None = None) -> dict:
    """the store's refresh window (and any gap before it) from S3 data/ into the app store, complete rows only"""
    before = w.data.index.max()
    start = min(before, t - timedelta(days=1)).date() if before == before else (t - timedelta(days=1)).date()
    fn = f"{outdir}/s3_weather_{name}.parquet"
    df = s3_run(["store", "--store", name, "--start", str(start), "--end", str((t + timedelta(days=8)).date()), "--mode", "rolling"], fn)
    df = df.dropna()            # the app's _update_data drops partial rows anyway; never mix with older API values
    if df.empty or set(df.columns) != w.expected_columns():
        raise RuntimeError(f"S3 frame unusable: {len(df)} complete rows, columns ok {set(df.columns) == w.expected_columns()}")
    df.index = pd.DatetimeIndex(df.index).tz_convert("UTC")
    df.index.name = "time"
    w._update_data(df)
    w.data.sort_index(inplace=True)
    info = json.load(open(fn + ".json"))
    return {"s3_rows": len(df), "s3_first": str(df.index.min()), "s3_last": str(df.index.max()),
            "s3_models": {m: sorted({str(r) for v in d.values() for r in v.get("runs", {})}) or [v.get("source") for v in d.values()][:1]
                          for m, d in info.get("models", {}).items()}, "s3_file": fn,
            "weather_regime_D": weather_regime(info, [d] if d else [])}


def grid_prev_runs_s3(d: date, path: str) -> dict:
    """grid_prev_runs from S3 data_run (newest run with init <= valid - 24 h * k), same columns and genuineness log"""
    s, e = d - timedelta(days=8), d + timedelta(days=1)
    df = s3_run(["vintage", "--store", "GRID", "--k", "1", "2", "3", "--start", str(s), "--end", str(e)], path + ".s3.parquet")
    df = df.astype("float32")
    df.to_parquet(path)
    fetched = pd.Timestamp.now(tz="UTC")
    out = {"source": "s3"}
    for k in (1, 2, 3):
        cols = [c for c in df.columns if c.endswith(f"_d{k}")]
        last = df[cols].dropna(how="all").index.max()
        out[f"d{k}_last_valid"] = str(last)
        out[f"d{k}_last_genuine_valid"] = str(min(last, (fetched + pd.Timedelta(hours=24 * k)).floor("1h")))
    out["rows"], out["fetched_utc"] = len(df), fetched.isoformat(timespec="seconds")
    try:
        out["weather_regime_D"] = weather_regime(json.load(open(path + ".s3.parquet.json")), [d])
    except Exception as e:  # noqa: BLE001 - a label only
        out["weather_regime_D"] = {"error": clean_err(e, 120, SP)}
    return out


def model_meta() -> dict:
    out = {}
    if WEATHER_SOURCE["v"] == "s3":
        return model_meta_s3()
    for m in META_MODELS:
        try:
            j = get_json(f"https://api.open-meteo.com/data/{m}/static/meta.json")
            out[m] = {k: datetime.fromtimestamp(j[k], timezone.utc).isoformat() for k in
                      ("last_run_initialisation_time", "last_run_availability_time", "last_run_modification_time") if k in j}
        except Exception as e:  # noqa: BLE001 - log only
            out[m] = {"error": clean_err(e, 200, SP)}
    if WEATHER_SOURCE["v"] == "api-then-s3" and all("error" in v for v in out.values()):
        return model_meta_s3()
    return out


def model_meta_s3() -> dict:
    """the same metadata from the S3 bucket (data/<model>/static/meta.json: the rolling series' newest run)"""
    out = {}
    for m in META_MODELS:
        try:
            with urllib.request.urlopen(f"https://openmeteo.s3.amazonaws.com/data/{m}/static/meta.json", timeout=60) as r:
                j = json.loads(r.read())
            out[m] = {k: datetime.fromtimestamp(j[k], timezone.utc).isoformat() for k in
                      ("last_run_initialisation_time", "last_run_availability_time", "last_run_modification_time") if k in j}
            out[m]["source"] = "s3"
        except Exception as e:  # noqa: BLE001 - log only
            out[m] = {"error": clean_err(e, 200, SP)}
    return out


async def published_today(region, d: date) -> dict:
    """energy-charts day-ahead load / wind / solar for D as served now (one request each, the app's fetch_forecast)"""
    from predictor.model.residualload import GenerationForecastStore
    g = GenerationForecastStore(region, None)
    D0 = pd.Timestamp(datetime(d.year, d.month, d.day, tzinfo=TZ)).tz_convert("UTC")
    D1 = pd.Timestamp(datetime.combine(d + timedelta(days=1), datetime.min.time(), tzinfo=TZ)).tz_convert("UTC") - pd.Timedelta(minutes=15)
    out = {}
    for pt in ("load", "wind_onshore", "solar"):
        s = await g.fetch_forecast(pt, D0.to_pydatetime(), D1.to_pydatetime())
        s = s.loc[D0:D1] if s is not None else None
        out[pt] = {"slots_on_D": 0 if s is None else int(s.notna().sum()), "fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        if pt == "load" and s is not None and len(s):
            out[pt]["values_GW"] = [round(float(x) / 1000, 4) for x in s.to_numpy()]
            out[pt]["index_first"], out[pt]["index_last"] = str(s.index.min()), str(s.index.max())
    return out


async def fetch_stores(d: date, only=None) -> dict:
    from predictor.model.gaspricestore import GasPriceStore
    from predictor.model.pricestore import PriceStore
    from predictor.model.priceregion import PriceRegionName
    from predictor.model.residualload import GenerationForecastStore, GridWeatherStore
    from predictor.model.weatherstore import WeatherStore
    log: dict = {"weather": {}, "prices": {}, "gas": {}}
    de = PriceRegionName.DE.to_region()
    now = datetime.now(timezone.utc)

    async def prices():
        for z in ZONES:
            p = await PriceStore(PriceRegionName(z).to_region(), LIVE_STORES).load()
            before = p.get_last_known()
            await p.fetch_missing_data(before - timedelta(hours=1), now + timedelta(days=2))
            log["prices"][z] = {"before": str(before), "last": str(p.get_last_known()), "fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    async def generation():
        g = await GenerationForecastStore(de, LIVE_STORES).load()
        before = g.data.index.max()
        await g.fetch_missing_data(before - timedelta(days=1), now + timedelta(days=2))
        log["generation"] = {"before": str(before), "last": str(g.data.dropna().index.max()), "fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        log["published_on_D"] = await published_today(de, d)

    async def gas():
        for z in ("DE", "AT", "BE"):
            g = await GasPriceStore(PriceRegionName(z).to_region(), LIVE_STORES).load()
            before = g.data.dropna().index.max()
            await g.fetch_missing_data(before, now + timedelta(days=2))
            log["gas"][z] = {"before": str(before), "last": str(g.data.dropna().index.max()), "fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    async def weather():
        # the grid first: it feeds the residual load of every member, and on 2026-11-27 it came last and found the shared
        # retry budget spent (it stayed on the 11-26 fetch).
        # 2026-11-30: once the API answers "Daily API request limit exceeded" (it will not clear before tomorrow), every
        # remaining store goes straight to S3 (api-then-s3), in parallel and without the 15 s spacing; before this, the
        # per-store retries plus serial S3 reads ran past the 15-min fetch timeout three mornings in a row.
        stores = [("GRID", GridWeatherStore, de)] + [(z, WeatherStore, PriceRegionName(z).to_region()) for z in ZONES]
        w_t0 = time.time()
        api_dead = {"v": False}

        async def do_store(name, cls, region):
            w = await cls(region, LIVE_STORES).load()
            before = w.data.index.max()
            n0 = len(REQUESTS)
            entry = {"before": str(before)}
            attempts = {"api": ("primary", "fallback", "primary", "fallback", "primary", "fallback"),
                        "api-then-s3": ("primary", "fallback", "s3"), "s3": ("s3",)}[WEATHER_SOURCE["v"]]
            if api_dead["v"] and "s3" in attempts:
                attempts = ("s3",)
                entry["api_skipped"] = "daily limit reached earlier in this run"
            for i, attempt in enumerate(attempts):
                if attempt != "s3" and api_dead["v"]:
                    if "s3" in attempts:
                        continue
                    break
                if attempt == "s3":
                    try:
                        entry |= await asyncio.to_thread(s3_weather_store, name, w, datetime.now(timezone.utc), OUTDIR["v"], d)
                        await w.serialize()
                        entry["source"] = "s3"
                        break
                    except Exception as e:  # noqa: BLE001
                        entry.setdefault("errors", []).append(f"s3: {clean_err(e, 200, SP)}")
                        continue
                if i in (2, 4):
                    # per-store retry after a pause (short-lived 429s); overall cap 9 min, then the stored forecast stays
                    if time.time() - w_t0 > 540:
                        break
                    await asyncio.sleep(40 * i // 2)
                REWRITE["on"] = attempt == "fallback"
                t = datetime.now(timezone.utc)      # recomputed per store: the app's host choice gives the forecast API
                try:
                    if before < t - timedelta(days=1):   # a gap before the refresh window (history host, the app's fill)
                        await w.fetch_missing_data(before, t - timedelta(days=1))
                    await w.refresh_range(t - timedelta(days=1), t + timedelta(days=8))
                    entry["source"] = attempt
                    break
                except Exception as e:  # noqa: BLE001 - 429 daily limit comes back as RuntimeError from the app
                    entry.setdefault("errors", []).append(f"{attempt}: {clean_err(e, 150, SP)}")
                    if "daily api request limit" in repr(e).lower():
                        api_dead["v"] = True
                finally:
                    REWRITE["on"] = False
            entry["hosts"] = sorted({r["host"] for r in REQUESTS[n0:] if "open-meteo" in r["host"] or "openmeteo" in r["host"]})
            entry["last"] = str(w.data.dropna().index.max())
            entry["fetched_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            # when the weather the store now holds was fetched: this run, or (all sources failed) the last good fetch,
            # which stays in the persistent store - a forecast on it is still issued, labelled
            try:
                wft = json.load(open(WFT))
            except (OSError, ValueError):   # missing or unreadable: as if no store had been fetched yet
                wft = {}
            if "source" in entry:
                wft[name] = {"fetched_utc": entry["fetched_utc"], "source": entry["source"], "hosts": entry["hosts"]}
                atomic_write(WFT, json.dumps(wft, indent=1))
            else:
                entry["source"] = "stored"
            entry["weather_fetched_utc"] = wft.get(name, {}).get("fetched_utc", "seed (fresh_data, 2026-11-26 ~10 UTC)")
            entry["weather_source"] = wft.get(name, {}).get("source", "seed")
            log["weather"][name] = entry

        pending = []
        for name, cls, region in stores:
            if WEATHER_SOURCE["v"] == "s3" or (api_dead["v"] and WEATHER_SOURCE["v"] == "api-then-s3"):   # S3 reads in parallel
                pending.append((name, cls, region))
                continue
            await do_store(name, cls, region)
            if WEATHER_SOURCE["v"] != "s3" and not api_dead["v"]:
                await asyncio.sleep(15)   # spacing between stores, as the app's 5-20 s (per-minute limit)
        if pending:
            await asyncio.gather(*(do_store(*s) for s in pending))

    parts = {"prices": prices, "generation": generation, "gas": gas, "weather": weather}
    await asyncio.gather(*(f() for k, f in parts.items() if only is None or k == only))
    return log


def on_signal(signum, frame):  # noqa: ARG001
    """SIGTERM/SIGINT (from live_forecast.py or `timeout`): kill the s3_weather children's process groups, then exit"""
    for p in CHILDREN:
        if p.poll() is None:
            kill_group(p, grace=1.0)
    os._exit(128 + signum)


def main():
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", required=True)
    ap.add_argument("--outdir")
    ap.add_argument("--only", choices=("weather",), help="refresh the weather only and update the existing fetch_log.json")
    ap.add_argument("--weather-source", choices=("api", "api-then-s3", "s3"), default=WEATHER_SOURCE["v"],
                    help="Open-Meteo HTTP API (default), API then the S3 open-data bucket, or S3 only (env LIVE_WEATHER_SOURCE)")
    a = ap.parse_args()
    WEATHER_SOURCE["v"] = a.weather_source
    d = date.fromisoformat(a.day)
    outdir = a.outdir or f"{SP}/live/{d}"
    init_env(outdir)
    OUTDIR["v"] = outdir
    t0 = time.time()
    if a.only:
        log = json.load(open(f"{outdir}/fetch_log.json"))
        REQUESTS[:0] = log.get("requests", [])
        log["weather_refetch_start_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    else:
        log = {"day": str(d), "fetch_start_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    log["weather_source_flag"] = WEATHER_SOURCE["v"]
    log["openmeteo_model_runs_at_start"] = model_meta()
    new = asyncio.run(fetch_stores(d, a.only))
    if a.only:
        log["weather"] = new["weather"]
    else:
        log |= new
    if not a.only or "error" in log.get("grid_prev_live", {"error": 1}):
        try:
            if WEATHER_SOURCE["v"] == "s3":
                raise RuntimeError("weather source s3: no API call")
            log["grid_prev_live"] = grid_prev_runs(d, f"{outdir}/grid_prev_live.parquet")
        except Exception as e:  # noqa: BLE001 - only the matched variant needs it
            log["grid_prev_live"] = {"error": clean_err(e, 300, SP)}
            if WEATHER_SOURCE["v"] in ("s3", "api-then-s3"):
                try:
                    log["grid_prev_live"] = grid_prev_runs_s3(d, f"{outdir}/grid_prev_live.parquet") | {"api_error": clean_err(e, 200, SP)}
                except Exception as e2:  # noqa: BLE001
                    log["grid_prev_live"]["s3_error"] = clean_err(e2, 300, SP)
        # persistent d2 history for the matched/matchedifs boosters (grid_hist.py; API and, from 2026-12-07, S3 files, labelled)
        if "error" not in log["grid_prev_live"]:
            try:
                from grid_hist import accumulate
                log["grid_prev_live"]["hist"] = accumulate(f"{outdir}/grid_prev_live.parquet", log["grid_prev_live"]["fetched_utc"],
                                                           log["grid_prev_live"].get("source", "api"))
            except Exception as e:  # noqa: BLE001 - never stops the fetch
                log["grid_prev_live"]["hist"] = {"error": clean_err(e, 200, SP)}
    # one line per night on which weather each store's D came from (ICON, or the IFS fallback when ICON is missing)
    log["weather_regime_D"] = {k: v.get("weather_regime_D", {}).get("regime", "api" if v.get("source") in ("primary", "fallback") else "unknown")
                               for k, v in log.get("weather", {}).items()}
    if "weather_regime_D" in log.get("grid_prev_live", {}):
        log["weather_regime_D"]["grid_prev_live"] = log["grid_prev_live"]["weather_regime_D"].get("regime")
    log["openmeteo_model_runs_at_end"] = model_meta()
    # snapshot of the stores the forecast reads (the persistent directory moves on the next day)
    snap = f"{outdir}/stores"
    if os.path.exists(snap):
        shutil.rmtree(snap)
    shutil.copytree(LIVE_STORES, snap, ignore=shutil.ignore_patterns("*.tmp", "*log*"))
    log["fetch_end_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    log["fetch_secs"] = round(time.time() - t0, 1)
    log["requests"] = REQUESTS
    atomic_write(f"{outdir}/fetch_log.json", json.dumps(log, indent=1))
    w = {k: (v.get("source"), v.get("hosts"), v.get("last")) for k, v in log["weather"].items()}
    print(json.dumps({"prices_DE": log.get("prices", {}).get("DE"), "generation": log.get("generation"), "gas_DE": log["gas"].get("DE"),
                      "weather": w, "grid_prev_live": log["grid_prev_live"], "secs": log["fetch_secs"]}, indent=1))


if __name__ == "__main__":
    main()
