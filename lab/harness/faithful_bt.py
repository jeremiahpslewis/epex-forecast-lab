"""Faithful as-of-gate backtest of the DEPLOYED EpexPredictor ensemble for Germany (DE_LU).

Drives the app code in predictor/ (nothing re-implemented): the 8 stage-1 base models and the DE stage-2 model as
priceapi.BaseModelCoordinator / RegionPriceManager build them, the residual load forecast (retrained per cutoff),
Timestral on the price, the slim market route and TimestralBlend.blend, exactly as RegionPriceManager calls it.

Per target local delivery day D:
  gate   = the issue time, i.e. the information set (--gate, env FAITHFUL_GATE):
             midnight (default since 2026-12-07): D-1 00:00 Europe/Berlin, the lab's issue time from then on;
             noon: D-1 12:00 Europe/Berlin (the day-ahead auction gate), the lab's gate until 2026-12-07. --gate noon
                   reproduces the old code path exactly (the champion bit-identity check of docs/RUNBOOK.md).
  cutoff = D-1 23:45 local, the last quarter hour with a known price (prices of D-1 clear at noon on D-2, so they are
           known at either gate; the TSO day-ahead figures of D-1 and THE's gas day D-1 are published on D-2 as well)
  * prices (8 zones), gas and the TSO generation forecasts are physically cut after the cutoff in the working copy
    AND hidden by set_horizon_cutoff;
  * the weather (8 zones' weather_v2 + DE gridweather_v1) from the gate onward is DELETED and replaced by Open-Meteo
    previous-runs vintages; nothing after D+2 is kept (see README.md for the vintage policy);
  * residual load, stage-1 and stage-2 trees are retrained on [cutoff - 540 d, cutoff];
  * Timestral + market route are run and blended as the app does.
One .npz per day in OUT (resumable), plus a log line with the runtime.

usage: tsvenv/bin/python faithful_bt.py --days 2026-09-08,2026-10-26 [--gate midnight|noon] [--vintage strict|d1] [--latency 6] [--out DIR]
       tsvenv/bin/python faithful_bt.py --start 2026-09-08 --end 2026-11-08 ...
"""
import argparse
import asyncio
import json
import logging
import math
import os
import shutil
import sys
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))   # lab checkout root
SP = os.path.realpath(os.environ.get("LAB_SP", os.path.join(REPO, "scratch")))   # scratch: venvs, stores, outputs (README, LAB_SP)
# FAITHFUL_FRESH=1: fresh target days (after 2026-11-08) from the data fetch_fresh.py put in SP/fresh_data (stores
# re-fetched up to 2026-11-26, vintages d1..d3 2026-11-01..11-28 appended to the local ones); own working copy
FRESH = os.environ.get("FAITHFUL_FRESH", "") == "1"
FRESH_DIR = f"{SP}/fresh_data"
SOURCE_STORES = f"{FRESH_DIR}/stores" if FRESH else f"{SP}/live_data"   # read-only source; copied once into WORK
WORK = f"{SP}/faithful/stores_fresh" if FRESH else f"{SP}/faithful/stores"
# FAITHFUL_LIVE=1 (team/E/live_forecast.py): a live forecast for one day D, on stores the app's own classes fetched that
# morning into FAITHFUL_LIVE_DIR/stores (used in place, never written: serialize is off). Prices, gas and TSO figures are
# cut at the cutoff as in the backtest; the weather is NOT replaced by vintages: the store holds the archive up to
# yesterday and the latest forecast after it, exactly what the app reads. The grid vintages d1/d2 (matched variant)
# come from the local files plus FAITHFUL_LIVE_DIR/grid_prev_live.parquet (fetched that morning, preferred).
# Actual prices are blanked (no scoring of live or dry runs).
LIVE = os.environ.get("FAITHFUL_LIVE", "") == "1"
LIVE_DIR = os.environ.get("FAITHFUL_LIVE_DIR", "")
if LIVE:
    assert LIVE_DIR and os.path.isdir(f"{LIVE_DIR}/stores"), "FAITHFUL_LIVE=1 needs FAITHFUL_LIVE_DIR with a stores/ directory"
    SOURCE_STORES = WORK = f"{LIVE_DIR}/stores"
TZ = ZoneInfo("Europe/Berlin")
SLOT = pd.Timedelta(minutes=15)
# The issue time (owner decision 2026-12-07): "midnight" = D-1 00:00 Berlin, "noon" = D-1 12:00 Berlin (the old gate).
# Everything gate-dependent below (weather archive vs vintages, wanted_k, the leak checks, the IFS publication limit,
# the correction windows) reads it through gate_of() / run_day_of(); with "noon" the code path is the one of 37978d1.
GATES = ("midnight", "noon")
GATE_KIND = os.environ.get("FAITHFUL_GATE", "midnight")
assert GATE_KIND in GATES, f"FAITHFUL_GATE must be one of {GATES}"
STORE_FILES = ("prices_v3_", "gasprices_the_v1_", "weather_v2_", "gridweather_v1_", "generation_v1_")
# hourly radiation is the mean of the preceding hour, the 15-minute one of the preceding quarter hour
IRRADIANCE_SHIFT = pd.Timedelta(minutes=-22.5)
ZONE_FILE = {"DE_LU": "DE", "AT": "AT", "BE": "BE", "FR": "FR", "NL": "NL", "SE_4": "SE4", "DK_1": "DK1", "DK_2": "DK2"}
MAX_K = 3  # deepest vintage held locally
# FAITHFUL_VINTAGE_EXTRA=DIR (or --vintage-extra DIR; team/E, walk-forward days before 2026-08/09): extra previous-runs
# vintages in the local formats, DIR/prev_<zone>.parquet (<var>_<i>_d<k>) and DIR/grid_prev.parquet (w120/sw/t2_<i>_d<k>),
# fetched by team/E/fetch_wf16.py. They only fill cells the local files lack (local values win), so days that already
# have data are unchanged. FAITHFUL_VINTAGE_EXTRA_ONLY=1 (tests only): the extra files REPLACE the local ones.
VEXTRA = os.environ.get("FAITHFUL_VINTAGE_EXTRA", "")
VEXTRA_ONLY = os.environ.get("FAITHFUL_VINTAGE_EXTRA_ONLY", "") == "1"

# ---------------------------------------------------------------------------------------------------- environment
os.makedirs(WORK, exist_ok=True)
for fn in os.listdir(SOURCE_STORES):
    if SOURCE_STORES != WORK and fn.startswith(STORE_FILES) and not os.path.exists(f"{WORK}/{fn}"):
        shutil.copy2(f"{SOURCE_STORES}/{fn}", f"{WORK}/{fn}")
os.environ["EPEXPREDICTOR_DATADIR"] = WORK
os.environ["EPEXPREDICTOR_TIMESTRAL_MODEL"] = "mistralai/Timestral-123M"   # as deployed (revision pinned by the app)
os.environ.pop("EPEXPREDICTOR_ENTSOE_API_KEY", None)                       # deployed store set has no ENTSO-E data
os.environ["HF_HUB_OFFLINE"] = "1"
sys.path.insert(0, REPO)

from predictor.model.datastore import DataStore  # noqa: E402
from predictor.model.pricestore import PriceStore  # noqa: E402
from predictor.model.gaspricestore import GasPriceStore  # noqa: E402
from predictor.model.entsoedatastore import EntsoeDataStore  # noqa: E402
from predictor.model.weatherstore import WeatherStore  # noqa: E402
from predictor.model.residualload import GenerationForecastStore  # noqa: E402


async def _nothing(self, *a, **k):
    return False


async def _no_serialize(self):
    return None


def _cutoff_only(self, start, end):
    # downloads are off, so the source-horizon gate (wall-clock based) is meaningless here: only the cutoff applies
    if self.horizon_cutoff:
        start, end = min(start, self.horizon_cutoff), min(end, self.horizon_cutoff)
    return start, end


for cls in (PriceStore, GasPriceStore, EntsoeDataStore, WeatherStore, GenerationForecastStore):
    cls.fetch_missing_data = _nothing
WeatherStore.refresh_range = _nothing
EntsoeDataStore.refresh_range = _nothing
DataStore.serialize = _no_serialize
DataStore.apply_horizon = _cutoff_only

from predictor.api import priceapi as api  # noqa: E402
from predictor.model import pricepredictor as pp  # noqa: E402
from predictor.model.priceregion import PriceRegionName  # noqa: E402
from predictor.model.residualload import NORTH_LATITUDE, ResidualLoad, generation_features  # noqa: E402
from predictor.model.timestralload import TimestralLoad  # noqa: E402

logging.getLogger().setLevel(logging.WARNING)
log = logging.getLogger("faithful")
log.setLevel(logging.INFO)


# ---------------------------------------------------------------------------------------------------- RL variants
# The two recommendations of ../rl/RESULTS.md, patched onto ResidualLoad at class level (with_shared_stores() builds
# its copy with ResidualLoad.__new__, so a subclass would not reach stage 2). Every consumer of the residual load reads
# it through ResidualLoad.get_data (PricePredictor.prepare_dataframe -> tree features of stage 1 and 2, and
# TimestralBlend.inputs -> Timestral's covariate and the market route, after TimestralLoad's mix).
#   loadcorr: the study form (../rl/combo.py, daily_load.py "decay"): a held-out load booster (trained on rows up to
#             noon D-2, the study's d0 - 144) forecasts D's load, plus its own mean residual (published TSO load minus
#             its forecast) over a 24-qh window, times exp(-lead / 24 h). The window is the last 6 h of valid time
#             ending at gate - RL_PUB_LATENCY; lead runs from the window's end to the end of each slot (as the
#             study's (j+1)/96). Wind and solar stay with the app's boosters (trained to the cutoff).
#   matched:  slots whose grid weather is d2 or older use boosters trained on the _previous_day2 grid history
#             (SP/dense/hist.parquet, *_d2 columns, from 2025-10-01); d1 slots keep the app's boosters.
#   both:     matched + the study-form load: d1 slots held-out app-weather load + its residual, d2+ slots held-out
#             d2-weather load + its residual ("VM+decay(load)" in combo.py).
# Stored only (not fed): the residual on the study's window (D-1 18:00-23:45 local, decay from the cutoff), the "old"
# form (held-out residual added to the app's load), and in matched/both a control set: app weather, trained on the
# matched set's rows (from 2025-10-01), so weather age and history length can be told apart.
#   published:  app boosters for wind and solar; on the slots of the local delivery day D the load is D's day-ahead TSO
#               load as published at the gate (energy-charts serves D's load, not wind/solar, before the gate; probe
#               2026-11-26). After D (D+1.., Timestral's horizon) the app's load booster stays.
#   matchedpub: matched wind/solar (as `matched`) + the published load on D; matched/app load after D.
#   The published value is taken from the stored generation figures (never revised, README), restricted to D's slots,
#   because the historical publication time per day cannot be checked. PUB_LOAD_AT_GATE switches both variants off.
# Only rows after the cutoff without a published figure change; everything up to the cutoff is the app's.
# Set to False if the timing recheck finds D's TSO load is NOT out by the gate (CEST gate = 10:00 UTC; the probes of
# 2026-11-26 were on a CET day). The variants then refuse to run instead of silently falling back to the model's load.
PUB_LOAD_AT_GATE = True
#   matchedifs (I008, live shadow from D = 2026-12-03): `matched` plus ECMWF IFS 0.25 grid weather in the boosters, as
#               arm B of team/I/ICON_IFS.md: the IFS aggregates through generation_features (wind_power_*, wind_speed_max,
#               radiation_all/south, temp_all/south on IFS wind 100 m, shortwave with a clearness-index fill of the 3 h
#               means, temperature 2 m) and ICON - IFS spread proxies (mean 120 m - 100 m speed onshore/north/offshore,
#               mean |diff| onshore, radiation_all difference). Both booster sets get them at the age they are used at:
#               k >= 2 slots: d2-trained boosters (as matched) + IFS d2 history; k = 1 slots: the app's training rows and
#               store weather (as the app boosters) + IFS d1 history. Same rows as matched / the app boosters (the row
#               filter looks at the app features only); IFS is NaN before the archive starts (~2026-08-29) and wherever
#               its run was published after the gate, and LightGBM takes its missing-value branch there. Prediction:
#               backtest IFS d<k> per hour (d<k+1> if that run came after the gate); live the newest IFS run published
#               (S3 created_at) before the morning's fetch (FAITHFUL_LIVE_DIR/ifs_live.parquet + .json, team/I/ifs_live.py).
#               The stored-only sets of `matched` (control, held-out loads) are not trained.
PUB_VARIANTS = ("published", "matchedpub")
MATCHED_VARIANTS = ("matched", "both", "matchedpub", "matchedifs")
IFS_HIST = os.environ.get("FAITHFUL_IFS_HIST", f"{SP}/ifs_hist")   # ifs_vint.parquet, ifs_init.parquet (team/I/ifs_live.py)
IFS_AGG = ("wind_power_onshore", "wind_power_north", "wind_power_south", "wind_power_offshore", "wind_power_linear",
           "wind_speed_max", "radiation_all", "radiation_south", "temp_all", "temp_south")
# FAITHFUL_RL_ONLY=1 (smoke tests at residual-load level): stage the day, train the DE residual-load models only, store
# the components on D (rlc_*, true_*); no price model is run. The fed RL is the same code path as in a full run.
RL_ONLY = os.environ.get("FAITHFUL_RL_ONLY", "") == "1"
RL_DECAY_H = 24.0
RL_CORR_QH = 24
# Latency between the gate and the newest TSO load value the correction may use (assumed, conservative): the
# day-ahead TSO figures for D-1 were published on D-2 (store/log evidence in README), so this is stricter than needed
RL_PUB_LATENCY = pd.Timedelta(hours=2)
# FAITHFUL_RL_LEAN=1 (team/E walk-forward waves): `matched` skips the boosters it only STORES (held-out load, control
# set, held-out matched load); what is fed (the three d2-trained boosters on d2+ slots) is unchanged. Saves ~90 s/day.
RL_LEAN = os.environ.get("FAITHFUL_RL_LEAN", "") == "1"
RL_HOLDOUT = pd.Timedelta(hours=36)     # held-out load models: rows < first slot of D - 36 h (= up to D-2 11:45 local)
D2_HIST = f"{SP}/dense/hist.parquet"
D2_HIST_LIVE = f"{SP}/dense/grid_prev_hist.parquet"   # live d2 history, owner-approved 2026-12-02


class RLState:
    variant = "base"
    cutoff: pd.Timestamp | None = None
    gate: pd.Timestamp | None = None
    latency: pd.Timedelta | None = None
    policy = "strict"
    day_m1: date | None = None
    grid_new: pd.DataFrame | None = None        # staged grid vintages (hourly), for the leak checks
    grid_d1: pd.DataFrame | None = None         # hourly _previous_day1 grid weather, for the correction windows
    d2: pd.DataFrame | None = None              # hourly _previous_day2 grid history, store column names
    pub_load: pd.Series | None = None           # D's published TSO load (published variants), D's slots only
    cache: dict = {}                            # extra boosters, shared by the DE base and stage-2's copy (same data)
    info: dict = {}
    ifs_vint: pd.DataFrame | None = None        # matchedifs: IFS archive, hourly w100/sw/t2_<i>_d<k>
    ifs_init: pd.DataFrame | None = None        # matchedifs: init_d<k>, pub_d<k> per hour
    ifs_pred: pd.DataFrame | None = None        # matchedifs: IFS for this day's prediction rows (hourly w100/sw/t2_<i>)
    ifs_limit: pd.Timestamp | None = None       # matchedifs: no IFS run published after this is used (gate; live: fetch time)
    ifs_info: dict = {}

    @classmethod
    def uses(cls, part: str) -> bool:
        if part == "matched":
            return cls.variant in MATCHED_VARIANTS
        if part == "pub":
            return cls.variant in PUB_VARIANTS
        return cls.variant == part or cls.variant == "both"

    @classmethod
    def win_end(cls) -> pd.Timestamp:
        return cls.gate - RL_PUB_LATENCY


RLV = RLState


def live_grid_prev() -> pd.DataFrame | None:
    """the morning's grid previous-runs file (live mode), validated; None if absent or malformed, so a bad file can
    never stop the champion (it only feeds the matched shadow and stored diagnostics)"""
    fn = f"{LIVE_DIR}/grid_prev_live.parquet"
    if not os.path.exists(fn):
        return None
    try:
        g = pd.read_parquet(fn)
        assert isinstance(g.index, pd.DatetimeIndex) and g.index.tz is not None and len(g) > 0
        assert all(c.split("_")[0] in ("w120", "sw", "t2") and c.split("_")[-1] in ("d1", "d2", "d3") for c in g.columns)
        return g
    except Exception as e:  # noqa: BLE001
        log.warning(f"grid_prev_live.parquet ignored: {e!r}")
        return None


def _read_live_optional(fn: str) -> pd.DataFrame:
    """live mode in a fresh container (2026-12-07): a static archive file the old scratch held may be absent; live it
    only fills history, so it is read as empty (and logged). A backtest still requires every file (read as before)."""
    if LIVE and not os.path.exists(fn):
        log.warning(f"{fn} absent: read as empty (live mode)")
        return pd.DataFrame(index=pd.DatetimeIndex([], tz="UTC"))
    return pd.read_parquet(fn)


def load_d2_history() -> pd.DataFrame:
    h = _read_live_optional(D2_HIST)
    if FRESH or LIVE:
        h = h.combine_first(_read_live_optional(f"{FRESH_DIR}/grid_prev.parquet"))
    if LIVE and os.path.exists(D2_HIST_LIVE):     # accumulated mornings (lab/live/grid_hist.py): fills gaps only
        h = h.combine_first(pd.read_parquet(D2_HIST_LIVE))
    if LIVE and live_grid_prev() is not None:   # the morning's previous-runs fetch first
        h = live_grid_prev().combine_first(h)
    names = {"w120": "wind", "sw": "radiation", "t2": "temp"}
    cols = [c for c in h.columns if c.endswith("_d2") and c.split("_")[0] in names]
    return h[cols].rename(columns=lambda c: f"{names[c.split('_')[0]]}_{c.split('_')[1]}").astype(float).sort_index()


def slot_k(index: pd.DatetimeIndex) -> np.ndarray:
    """grid weather vintage per 15-min slot (same rule as the staging, applied per quarter hour); 0 before the gate"""
    k = wanted_k(index, RLV.gate, RLV.policy, RLV.latency, RLV.day_m1)
    return np.where(index >= RLV.gate, k, 0)


def decay_from(index: pd.DatetimeIndex, end: pd.Timestamp) -> np.ndarray:
    """exp(-lead / 24 h), lead from the window's end to the end of the slot"""
    return np.exp(-np.asarray((index + SLOT - end) / pd.Timedelta(hours=1), dtype=float) / RL_DECAY_H)


def _fit(features: pd.DataFrame, label: pd.Series) -> "lgb.Booster":
    import lightgbm as lgb
    return lgb.train(params=ResidualLoad.LGB_PARAMS, train_set=lgb.Dataset(features, label=label), num_boost_round=ResidualLoad.LGB_ROUNDS)


# ---------------------------------------------------------------------------------------------------- IFS (matchedifs)
def load_ifs_hist():
    V = pd.read_parquet(f"{IFS_HIST}/ifs_vint.parquet").astype(float).sort_index()
    I = pd.read_parquet(f"{IFS_HIST}/ifs_init.parquet").reindex(V.index)
    return V, I


def live_ifs() -> tuple[pd.DataFrame, dict]:
    """the morning's latest-run IFS frame (live mode), validated; raises if absent or malformed (only matchedifs reads it)"""
    fn, jf = f"{LIVE_DIR}/ifs_live.parquet", f"{LIVE_DIR}/ifs_live.json"
    meta = json.load(open(jf))
    assert meta.get("ok") is True, f"ifs_live.json not ok: {meta.get('D_hours_complete')}"
    asof = pd.Timestamp(meta["asof_utc"])
    for init, r in meta["runs_used"].items():
        assert pd.Timestamp(r["created_at"]) <= asof, f"IFS run {init} created after asof"
    g = pd.read_parquet(fn).astype(float)
    assert isinstance(g.index, pd.DatetimeIndex) and g.index.tz is not None and len(g) > 0
    assert all(c.split("_")[0] in ("w100", "sw", "t2") for c in g.columns)
    return g, meta


def _sun(times: pd.DatetimeIndex, lats: np.ndarray, lons: np.ndarray) -> np.ndarray:
    """max(sin(sun elevation), 0) [ntime, npoint] (NOAA low-precision formulas; as team/I/icon_ifs_lab.py)"""
    t = times.tz_convert("UTC")
    doy = t.dayofyear.to_numpy(float); hr = (t.hour + t.minute / 60).to_numpy(float)
    g = 2 * np.pi / 365 * (doy - 1 + (hr - 12) / 24)
    decl = (0.006918 - 0.399912 * np.cos(g) + 0.070257 * np.sin(g) - 0.006758 * np.cos(2 * g) + 0.000907 * np.sin(2 * g)
            - 0.002697 * np.cos(3 * g) + 0.00148 * np.sin(3 * g))
    eot = 229.18 * (0.000075 + 0.001868 * np.cos(g) - 0.032077 * np.sin(g) - 0.014615 * np.cos(2 * g) - 0.040849 * np.sin(2 * g))
    tst = hr[:, None] * 60 + eot[:, None] + 4 * lons[None, :]
    ha = np.deg2rad(tst / 4 - 180)
    la = np.deg2rad(lats)[None, :]
    s = np.sin(la) * np.sin(decl)[:, None] + np.cos(la) * np.cos(decl)[:, None] * np.cos(ha)
    return np.clip(s, 0, None)


def _mean_sun(ends: pd.DatetimeIndex, hours: int, lats, lons) -> np.ndarray:
    acc = np.zeros((len(ends), len(lats)))
    for j in range(hours * 12):
        acc += _sun(ends - pd.Timedelta(minutes=5 * j + 2.5), lats, lons)
    return acc / (hours * 12)


def ifs_to_store(raw: pd.DataFrame, region) -> pd.DataFrame:
    """hourly IFS (w100_<i> km/h, sw_<i> = flat fill of the 3 h backward mean, t2_<i>) -> the grid store's names:
    wind_<i>, radiation_<i> (clearness-index fill: 3 h mean x mean sun of the hour / mean sun of the 3 h), temp_<i>"""
    lats = np.array(region.generation_latitudes + region.generation_offshore_latitudes, dtype=float)
    lons = np.array(region.generation_longitudes + region.generation_offshore_longitudes, dtype=float)
    n, idx = len(lats), raw.index
    sw3 = raw.reindex(columns=[f"sw_{i}" for i in range(n)]).to_numpy(float)
    num, den = _mean_sun(idx, 1, lats, lons), _mean_sun(idx.ceil("3h"), 3, lats, lons)
    sw = sw3 * np.where(den > 1e-3, num / np.maximum(den, 1e-3), 0.0)
    cols = {**{f"wind_{i}": raw[f"w100_{i}"].to_numpy(float) for i in range(n)},
            **{f"radiation_{i}": sw[:, i] for i in range(n)},
            **{f"temp_{i}": raw[f"t2_{i}"].to_numpy(float) for i in range(n)}}
    return pd.DataFrame(cols, index=idx)


def ifs_features(region, icon: pd.DataFrame, ifs_raw: pd.DataFrame, aux: pd.DataFrame) -> pd.DataFrame:
    """arm B extras of ICON_IFS.md on aux's 15-min index, float64: ifs_<aggregate> and ICON - IFS spreads"""
    ifs = ifs_to_store(ifs_raw, region)
    fi, ff = generation_features(region, icon, aux), generation_features(region, ifs, aux)
    lats = np.array(region.generation_latitudes + region.generation_offshore_latitudes)
    n = len(lats)
    ons = np.arange(n) < len(region.generation_latitudes)
    north = ons & (lats >= NORTH_LATITUDE)

    def speeds(w):
        w = w.reindex(columns=[f"wind_{i}" for i in range(n)])
        return w.reindex(w.index.union(aux.index)).interpolate(method="time", limit=3, limit_area="inside").reindex(aux.index).to_numpy(float)
    d = speeds(icon) - speeds(ifs)
    out = {f"ifs_{c}": ff[c].to_numpy(float) for c in IFS_AGG}
    out |= {"spread_onshore": d[:, ons].mean(1), "spread_north": d[:, north].mean(1), "spread_offshore": d[:, ~ons].mean(1),
            "absdiff_onshore": np.abs(d[:, ons]).mean(1),
            "spread_radiation": fi["radiation_all"].to_numpy(float) - ff["radiation_all"].to_numpy(float)}
    return pd.DataFrame(out, index=aux.index, dtype=float)


def ifs_hist_frame(k: int, lo: pd.Timestamp, hi: pd.Timestamp) -> pd.DataFrame:
    """IFS d<k> history on [lo, hi] (hourly, w100/sw/t2_<i>); hours whose run was published after RLV.ifs_limit are NaN"""
    V = RLV.ifs_vint.loc[lo:hi]
    h = V[[c for c in V.columns if c.endswith(f"_d{k}")]].rename(columns=lambda c: c.rsplit("_", 1)[0]).copy()
    pub = pd.DatetimeIndex(RLV.ifs_init[f"pub_d{k}"].reindex(h.index))
    late = ~(pub <= RLV.ifs_limit)          # NaT (no run) counts as late
    h.loc[late] = np.nan
    assert (pub[~late] <= RLV.ifs_limit).all() and (len(h) == 0 or h.index.max() <= hi)
    return h


def ifs_stage(gate: pd.Timestamp, hidx: pd.DatetimeIndex, hks: np.ndarray) -> tuple[pd.DataFrame, dict]:
    """IFS for the prediction hours: backtest d<k> per hour with k as the grid staging (d<k+1>.. if d<k>'s run was
    published after the gate or is missing); live the morning's latest-run frame"""
    if LIVE:
        g, meta = live_ifs()
        RLV.ifs_limit = min(gate, pd.Timestamp(meta["asof_utc"]))
        return g, {"source": "live latest run", "asof_utc": meta["asof_utc"], "run_on_D": meta.get("run_on_D"),
                   "runs_used": {i: r["created_at"] for i, r in meta["runs_used"].items()}, "archive": meta.get("archive")}
    RLV.ifs_limit = gate
    n = len([c for c in RLV.ifs_vint.columns if c.startswith("w100_") and c.endswith("_d1")])
    cols = [f"{v}_{i}" for v in ("w100", "sw", "t2") for i in range(n)]
    arr = np.full((len(hidx), len(cols)), np.nan)
    used = np.zeros(len(hidx), int)
    inits = np.full(len(hidx), None, object)
    for k in range(1, MAX_K + 1):
        h = ifs_hist_frame(k, hidx[0], hidx[-1]).reindex(index=hidx, columns=cols).to_numpy(float)
        take = (np.minimum(hks, MAX_K) <= k) & (used == 0) & np.isfinite(h).all(axis=1)
        arr[take] = h[take]
        used[take] = k
        inits[take] = [str(x) for x in pd.DatetimeIndex(RLV.ifs_init[f"init_d{k}"].reindex(hidx))[take]]
    return pd.DataFrame(arr, index=hidx, columns=cols), {
        "source": "archive vintages", "k_hist": {int(k): int((used == k).sum()) for k in range(MAX_K + 1)},
        "fallback_hours": int(((used > np.minimum(hks, MAX_K)) | (used == 0)).sum()), "hours": len(hidx),
        "runs": sorted({x for x in inits if x is not None})}


async def _training_set(rl: ResidualLoad, start, end, weather: str):
    """features (app's generation_features) and published targets on [start, end]; weather 'app' = the store, 'd2'"""
    if weather == "app":
        features = await rl.get_features(start, end)
    else:
        aux = await rl.auxstore.get_data(start, end)
        s, e = pd.Timestamp(start).tz_convert("UTC"), pd.Timestamp(end).tz_convert("UTC")
        w = RLV.d2.loc[s.floor("1h"):e.ceil("1h")]
        # leak check: valid time no later than the first hour after the training end, issued 48 h earlier <= gate
        assert len(w) == 0 or (w.index.max() <= e.ceil("1h") and w.index.max() - pd.Timedelta(hours=48) <= RLV.gate - RLV.latency)
        features = generation_features(rl.region, w, aux)
    published = (await rl.generation.get_data(start, end)).reindex(index=features.index, columns=list(ResidualLoad.TARGETS))
    usable = features.notna().all(axis=1) & published.notna().all(axis=1)
    assert published.loc[usable].index.max() <= RLV.cutoff
    return features[usable], published[usable]


async def _window(rl: ResidualLoad, win: pd.DatetimeIndex):
    """features on the 1-day-old grid weather (the study's prev_d1) and published TSO load on a correction window"""
    aux = await rl.auxstore.get_data((win[0] - pd.Timedelta(hours=2)).to_pydatetime(), (win[-1] + pd.Timedelta(hours=3)).to_pydatetime())
    w = RLV.grid_d1.loc[win[0].floor("1h") - pd.Timedelta(hours=1):win[-1].ceil("1h") + pd.Timedelta(hours=1)]
    # leak check: every 1-day-old forecast used was issued (valid - 24 h) by gate - weather latency
    assert w.index.max() - pd.Timedelta(hours=24) <= RLV.gate - RLV.latency, "window weather issued after the gate"
    feats = generation_features(rl.region, w, aux).reindex(win)
    pub = (await rl.generation.get_data(win[0].to_pydatetime(), win[-1].to_pydatetime()))["tso_load"].reindex(win)
    assert pub.notna().all() and feats.notna().all().all(), f"correction window {win[0]}..{win[-1]} incomplete"
    return feats, pub


async def _extra_models(rl: ResidualLoad, start, end) -> dict:
    key = (pd.Timestamp(start), pd.Timestamp(end), RLV.cutoff)
    if key in RLV.cache:
        return RLV.cache[key]
    first_d = RLV.cutoff + SLOT
    hold_end = (first_d - RL_HOLDOUT - SLOT).to_pydatetime()
    out, info = {}, {}
    # held-out load boosters: fed in loadcorr/both, stored only in matched (every load-correction form, RL level);
    # not trained in the published variants (nothing of them is fed or needed there)
    if RLV.variant in ("loadcorr", "both") or (RLV.variant == "matched" and not RL_LEAN):
        X, Y = await _training_set(rl, start, hold_end, "app")
        assert X.index.max() <= first_d - RL_HOLDOUT - SLOT
        out["hold_app_load"] = await asyncio.to_thread(_fit, X, Y["tso_load"])
        info["hold_app"] = [str(X.index.min()), str(X.index.max()), int(len(X))]
    if RLV.uses("matched") and RLV.variant != "matchedifs":
        X, Y = await _training_set(rl, start, end, "d2")
        out["matched"] = {t: await asyncio.to_thread(_fit, X, Y[t]) for t in ResidualLoad.TARGETS}
        info["matched"] = [str(X.index.min()), str(X.index.max()), int(len(X))]
    if RLV.variant == "matchedifs":
        # rows exactly as matched (d2 set) and the app boosters (app set): the row filter sees the app features only;
        # the IFS columns are joined afterwards and stay NaN where there is no IFS run published by RLV.ifs_limit
        aux = await rl.auxstore.get_data(start, end)
        s, e = pd.Timestamp(start).tz_convert("UTC"), pd.Timestamp(end).tz_convert("UTC")
        for name, k, weather in (("matched", 2, "d2"), ("ifsapp", 1, "app")):
            X, Y = await _training_set(rl, start, end, weather)
            icon = RLV.d2.loc[s.floor("1h"):e.ceil("1h")] if weather == "d2" else await rl.get_grid_weather(start, end)
            F = ifs_features(rl.region, icon, ifs_hist_frame(k, s.floor("1h") - pd.Timedelta(hours=3), e.ceil("1h")), aux).reindex(X.index)
            Xf = pd.concat([X, F], axis=1)
            assert len(Xf) == len(X) and Xf.dtypes.eq("float64").all()
            out[name] = {t: await asyncio.to_thread(_fit, Xf, Y[t]) for t in ResidualLoad.TARGETS}
            has = F.notna().all(axis=1)
            info[name] = [str(X.index.min()), str(X.index.max()), int(len(X)), f"IFS d{k} on {int(has.sum())} rows",
                          str(F.index[has].min()) if has.any() else None, str(F.index[has].max()) if has.any() else None]
        info["ifs"] = RLV.ifs_info | {"limit": str(RLV.ifs_limit)}
    if RLV.variant == "both" or (RLV.variant == "matched" and not RL_LEAN):
        # control: app weather on the matched rows (stored only)
        Xa, Ya = await _training_set(rl, start, end, "app")
        rows = Xa.index.intersection(X.index)
        out["control"] = {t: await asyncio.to_thread(_fit, Xa.loc[rows], Ya.loc[rows, t]) for t in ResidualLoad.TARGETS}
        info["control"] = [str(rows.min()), str(rows.max()), int(len(rows)), "matched rows without app weather", int(len(X) - len(rows))]
        # held-out matched load booster (d2 weather, to noon D-2): fed in both, stored only in matched
        X, Y = await _training_set(rl, start, hold_end, "d2")
        assert X.index.max() <= first_d - RL_HOLDOUT - SLOT
        out["hold_matched_load"] = await asyncio.to_thread(_fit, X, Y["tso_load"])
        info["hold_matched"] = [str(X.index.min()), str(X.index.max()), int(len(X))]
    # load residuals. Primary window: the 24 qh of valid time ending at gate - RL_PUB_LATENCY (published TSO figures of
    # D-1, out since D-2). Study window (stored only): the 24 qh up to the cutoff.
    wins = {"": pd.date_range(RLV.win_end() - RL_CORR_QH * SLOT, RLV.win_end() - SLOT, freq="15min"),
            "studywin_": pd.date_range(RLV.cutoff - (RL_CORR_QH - 1) * SLOT, RLV.cutoff, freq="15min")}
    if GATE_KIND != "noon":
        # midnight gate: the study window (D-1 18:00-23:45 local) needs 1-day-old weather issued on D-2 evening and
        # later, after the issue time (the leak check in _window refuses it). It is a stored diagnostic, never fed:
        # not computed at this gate. The primary window (ending at gate - RL_PUB_LATENCY) is unaffected.
        del wins["studywin_"]
        info["studywin_skipped"] = "midnight gate: its 1-day-old weather is issued after the issue time"
    assert wins[""][-1] + SLOT <= RLV.gate - RL_PUB_LATENCY, "correction window ends after gate - latency"
    assert rl.generation.data.index.max() <= RLV.cutoff
    res = {}
    for pre, win in wins.items():
        try:
            feats, pub = await _window(rl, win)
        except AssertionError as e:
            # The window's TSO figures can be missing at the source (12-11: onshore wind and solar never published, so the
            # store has no rows for that day). Where the residuals are only stored (matched, matchedifs), the diagnostic
            # is skipped and recorded and the forecast goes on; where they are fed (loadcorr, both), the run still fails.
            # The leak check inside _window ("issued after the gate") is never skipped.
            if RLV.uses("loadcorr") or "incomplete" not in str(e):
                raise
            info[f"{pre}corr_window_skipped"] = f"{win[0]}..{win[-1] + SLOT}: {e}"
            for m in ("insample_app", "app", "matched", "insample_matched"):
                res[f"{pre}{m}"] = float("nan")
            continue
        res[f"{pre}insample_app"] = float((pub - rl.models["tso_load"].predict(feats)).mean())
        if "hold_app_load" in out:
            res[f"{pre}app"] = float((pub - out["hold_app_load"].predict(feats)).mean())
        if "hold_matched_load" in out:
            res[f"{pre}matched"] = float((pub - out["hold_matched_load"].predict(feats)).mean())
        if "matched" in out and RLV.variant != "matchedifs":
            res[f"{pre}insample_matched"] = float((pub - out["matched"]["tso_load"].predict(feats)).mean())
        info[f"{pre}corr_window"] = [str(win[0]), str(win[-1] + SLOT)]
    out["resid"] = res
    info["resid"] = {k: round(v, 4) for k, v in res.items()}
    info["pub_latency_h"] = RL_PUB_LATENCY / pd.Timedelta(hours=1)
    RLV.info = info
    RLV.cache[key] = out
    return out


_orig_rl_train = ResidualLoad.train
_orig_rl_get_data = ResidualLoad.get_data


async def _rl_train(self, start, end):
    await _orig_rl_train(self, start, end)
    self.extra = None
    if self.models is not None and RLV.variant != "base":
        self.extra = await _extra_models(self, start, end)


async def rl_components(rl: ResidualLoad, start, end) -> pd.DataFrame:
    """Per slot after the cutoff: every model set's wind/solar/load, the decays and corrections, the grid vintage, and
    the selected (variant) wind/solar/load. Rows without weather are NaN."""
    features = await rl.get_features(start, end)
    features = features.loc[features.index > RLV.cutoff]
    features = features[features.notna().all(axis=1)]
    out = pd.DataFrame(index=features.index)
    if len(features) == 0:
        return out
    for t, m in rl.models.items():
        out[f"base_{t}"] = np.asarray(m.predict(features))
    ex = getattr(rl, "extra", None) or {}
    if "ifsapp" not in ex:
        for name in ("matched", "control"):
            for t, m in ex.get(name, {}).items():
                out[f"{name}_{t}"] = np.asarray(m.predict(features))
    else:   # matchedifs: both booster sets read the app features + the IFS extras on the prediction rows
        weather, aux = await asyncio.gather(rl.get_grid_weather(start, end), rl.auxstore.get_data(start, end))
        F = ifs_features(rl.region, weather, RLV.ifs_pred, aux).reindex(features.index)
        fx = pd.concat([features, F], axis=1)
        for name in ("matched", "ifsapp"):
            for t, m in ex[name].items():
                out[f"{name}_{t}"] = np.asarray(m.predict(fx))
        out["ifs_complete"] = F.notna().all(axis=1).astype(float)
    for name in ("hold_app_load", "hold_matched_load"):
        if name in ex:
            out[f"{name[:-5]}_tso_load"] = np.asarray(ex[name].predict(features))
    res = ex.get("resid", {})
    out["decay"] = decay_from(features.index, RLV.win_end())
    out["decay_studywin"] = decay_from(features.index, RLV.cutoff + SLOT)
    for m in ("app", "matched"):
        out[f"corr_{m}"] = res.get(m, 0.0) * out["decay"]                          # primary
        # diagnostic; NaN at the midnight gate, where the study window is not computed (see _extra_models)
        out[f"corr_studywin_{m}"] = res.get(f"studywin_{m}", 0.0 if GATE_KIND == "noon" else np.nan) * out["decay_studywin"]
    # every load-correction form, stored (RL level); which one is fed is decided below by the variant
    if "hold_app_tso_load" in out:
        out["form_hold_app_gate"] = out["hold_app_tso_load"] + out["corr_app"]          # primary (study form)
        out["form_hold_app_study"] = out["hold_app_tso_load"] + out["corr_studywin_app"]  # study window
        out["form_diag_app_gate"] = out["base_tso_load"] + out["corr_app"]               # held-out resid on app load
        out["form_diag_app_study"] = out["base_tso_load"] + out["corr_studywin_app"]     # first-smoke loadcorr
    if "hold_matched_tso_load" in out:
        out["form_hold_matched_gate"] = out["hold_matched_tso_load"] + out["corr_matched"]
        out["form_hold_matched_study"] = out["hold_matched_tso_load"] + out["corr_studywin_matched"]
        out["form_diag_matched_gate"] = out["matched_tso_load"] + out["corr_matched"]
        out["form_diag_matched_study"] = out["matched_tso_load"] + out["corr_studywin_matched"]
    out["k"] = slot_k(features.index)
    use_m = (out["k"].to_numpy() >= 2) if "matched" in ex else np.zeros(len(out), bool)
    for t in ResidualLoad.TARGETS:
        b = out[f"ifsapp_{t}" if "ifsapp" in ex else f"base_{t}"].to_numpy()   # matchedifs: k = 1 slots on the IFS d1 set
        out[f"sel_{t}"] = np.where(use_m, out[f"matched_{t}"].to_numpy(), b) if "matched" in ex else b
    if RLV.uses("loadcorr"):   # loadcorr and both: the study form, held-out load + its own residual
        app = out["hold_app_tso_load"] + out["corr_app"]
        out["sel_tso_load"] = np.where(use_m, out["hold_matched_tso_load"] + out["corr_matched"], app) if "matched" in ex else app
    out["use_matched"] = use_m.astype(float)
    if RLV.uses("pub"):   # published load on D's slots (and only there); model load (as selected above) after D
        pub = RLV.pub_load.reindex(out.index)
        use_p = pub.notna().to_numpy()
        assert (out.index[use_p] <= RLV.pub_load.index.max()).all()
        out["sel_tso_load"] = np.where(use_p, pub.to_numpy(dtype=float), out["sel_tso_load"].to_numpy())
        out["use_pub"] = use_p.astype(float)
    return out


async def _rl_get_data(self, start, end):
    df = await _orig_rl_get_data(self, start, end)
    if df is None or RLV.variant == "base" or RLV.cutoff is None or pd.Timestamp(end) <= RLV.cutoff:
        return df
    # recompute only the rows after the cutoff (from 3 h before it, so the hourly weather interpolates as in df)
    sub_start = max(pd.Timestamp(start), RLV.cutoff - pd.Timedelta(hours=3))
    comp = await rl_components(self, sub_start.to_pydatetime(), end)
    published = await self.generation.get_data(sub_start.to_pydatetime(), end)
    rows = comp.index.difference(published.dropna().index).intersection(df.index)
    if len(rows) == 0:
        return df
    c = comp.loc[rows]
    base_rl = c["base_tso_load"] - c["base_tso_wind"] - c["base_tso_solar"]
    assert np.allclose(base_rl.to_numpy(), df.loc[rows, ResidualLoad.FEATURE].to_numpy(), atol=1e-9), "recomputed base RL != app RL"
    df = df.copy()
    df.loc[rows, ResidualLoad.FEATURE] = c["sel_tso_load"] - c["sel_tso_wind"] - c["sel_tso_solar"]
    return df


ResidualLoad.train = _rl_train
ResidualLoad.get_data = _rl_get_data


# ---------------------------------------------------------------------------------------------------- vintages
def load_vintages() -> dict:
    """zone -> {k: hourly DataFrame with the store's column names}; 'GRID' for the dense grid"""
    out = {}
    for zone, f in ({} if LIVE else ZONE_FILE).items():   # live: the zones' weather is the store's own
        frames = {}
        p23 = pd.read_parquet(f"{SP}/prev_all/prev_{f}.parquet")
        for k in (2, 3):
            frames[k] = p23[[c for c in p23.columns if c.endswith(f"_d{k}")]].rename(columns=lambda c: c.rsplit("_", 1)[0])
        d1 = []
        if zone == "DE_LU":
            p = pd.read_parquet(f"{SP}/prevruns_DE.parquet")
            d1.append(p[[c for c in p.columns if c.endswith("_d1")]])
        if os.path.exists(f"{SP}/prev_d1/prev_d1_{f}.parquet"):
            d1.append(pd.read_parquet(f"{SP}/prev_d1/prev_d1_{f}.parquet"))
        frames[1] = (pd.concat(d1, axis=1).rename(columns=lambda c: c.rsplit("_", 1)[0]) if d1
                     else pd.DataFrame(index=frames[2].index))
        if FRESH:   # local values first, the fresh fetch fills the rest (they agree on the overlap, see fetch_fresh.py)
            fr = pd.read_parquet(f"{FRESH_DIR}/prev_{f}.parquet")
            for k in (1, 2, 3):
                frames[k] = frames[k].combine_first(fr[[c for c in fr.columns if c.endswith(f"_d{k}")]].rename(columns=lambda c: c.rsplit("_", 1)[0]))
        if VEXTRA and os.path.exists(f"{VEXTRA}/prev_{f}.parquet"):
            ex = pd.read_parquet(f"{VEXTRA}/prev_{f}.parquet")
            for k in (1, 2, 3):
                part = ex[[c for c in ex.columns if c.endswith(f"_d{k}")]].rename(columns=lambda c: c.rsplit("_", 1)[0])
                if len(part.columns):
                    frames[k] = part if VEXTRA_ONLY else frames[k].combine_first(part)
        out[zone] = frames
    dense = _read_live_optional(f"{SP}/dense/prev.parquet")
    if FRESH or LIVE:
        dense = dense.combine_first(_read_live_optional(f"{FRESH_DIR}/grid_prev.parquet"))
    if LIVE and live_grid_prev() is not None:
        dense = live_grid_prev().combine_first(dense)
    if VEXTRA and os.path.exists(f"{VEXTRA}/grid_prev.parquet"):
        ex = pd.read_parquet(f"{VEXTRA}/grid_prev.parquet")
        dense = ex if VEXTRA_ONLY else dense.combine_first(ex)
    names = {"w120": "wind", "sw": "radiation", "t2": "temp"}
    out["GRID"] = {k: dense[[c for c in dense.columns if c.endswith(f"_d{k}") and c.split("_")[0] in names]]
                   .rename(columns=lambda c: f"{names[c.split('_')[0]]}_{c.split('_')[1]}").astype(float) for k in (1, 2, 3)}
    return out


def check_grid_points(region):
    pts = json.load(open(f"{REPO}/lab/inputs/points.json"))["points"]   # the 58-point grid (was SP/dense/points.json, identical)
    mine = list(zip(region.generation_latitudes + region.generation_offshore_latitudes,
                    region.generation_longitudes + region.generation_offshore_longitudes))
    assert [tuple(map(float, p)) for p in pts] == [tuple(map(float, p)) for p in mine], "dense grid order != region"


def gate_of(d: date, kind: str | None = None) -> pd.Timestamp:
    """the issue time for delivery day D in UTC: D-1 00:00 Berlin (midnight) or D-1 12:00 Berlin (noon), DST-aware"""
    kind = kind or GATE_KIND
    hour = {"midnight": 0, "noon": 12}[kind]
    return pd.Timestamp(datetime.combine(d - timedelta(days=1), datetime.min.time(), tzinfo=TZ).replace(hour=hour)).tz_convert("UTC")


def run_day_of(d: date, kind: str | None = None) -> date:
    """the local day whose forecasts are the newest a run at the gate can have made in full (the `d1` vintage policy
    counts days from it): D-1 for the noon gate (a morning run), D-2 for the midnight gate"""
    kind = kind or GATE_KIND
    return d - timedelta(days={"midnight": 2, "noon": 1}[kind])


def wanted_k(index: pd.DatetimeIndex, gate: pd.Timestamp, policy: str, latency: pd.Timedelta, day_m1: date) -> np.ndarray:
    """Vintage (previous_day k) per timestamp. previous_dayk = forecast made 24h*k before valid time.
    strict: from the gate; d1: whole local days after day_m1 (run_day_of(D): D-1 at the noon gate, D-2 at midnight)."""
    if policy == "strict":
        # the run made 24h*k before t must have been out at the gate: t - 24h*k <= gate - latency
        lead = np.asarray((index - gate + latency) / pd.Timedelta(hours=24), dtype=float)
        return np.maximum(1, np.ceil(lead).astype(int))
    local = index.tz_convert(TZ).date
    return np.maximum(1, np.array([(d - day_m1).days for d in local]))


def to_15min(h: pd.DataFrame, index: pd.DatetimeIndex) -> pd.DataFrame:
    cols = {}
    for c in h.columns:
        s = h[c].astype(float).dropna()
        if c.startswith("irradiance_"):
            s.index = s.index + IRRADIANCE_SHIFT
        cols[c] = s.reindex(s.index.union(index)).interpolate("time", limit_area="inside").reindex(index)
    return pd.DataFrame(cols, index=index).ffill(limit=4).bfill(limit=4)


def vintage_frame(frames: dict, columns, index, ks, quarter: bool) -> tuple[pd.DataFrame, dict]:
    """Values per (slot, column) from vintage ks[slot]; a missing value falls back to the next older vintage."""
    lo, hi = index[0] - pd.Timedelta(hours=3), index[-1] + pd.Timedelta(hours=3)
    per_k = {}
    for k in range(1, MAX_K + 1):
        h = frames[k].loc[lo:hi].reindex(columns=columns)
        per_k[k] = to_15min(h, index) if quarter else h.reindex(index)
    arr = np.full((len(index), len(columns)), np.nan)
    used = np.zeros((len(index), len(columns)), dtype=int)
    for k in range(1, MAX_K + 1):
        sel = (np.minimum(ks, MAX_K) <= k)[:, None] & np.isnan(arr)
        vals = per_k[k].to_numpy(dtype=float)
        take = sel & ~np.isnan(vals)
        arr[take] = vals[take]
        used[take] = k
    out = pd.DataFrame(arr, index=index, columns=columns)
    stats = {"wanted_k_gt_max": int((ks > MAX_K).sum()),
             "fallback_cells": int((used > np.minimum(ks, MAX_K)[:, None]).sum()),
             "missing_cells": int(out.isna().to_numpy().sum()), "cells": int(out.size),
             "k_hist": {int(k): int((used == k).sum()) for k in range(1, MAX_K + 1)}}
    return out, stats


# ---------------------------------------------------------------------------------------------------- one day
def day_index(d: date) -> pd.DatetimeIndex:
    s = pd.Timestamp(datetime(d.year, d.month, d.day, tzinfo=TZ))
    e = pd.Timestamp(datetime.combine(d + timedelta(days=1), datetime.min.time(), tzinfo=TZ))
    return pd.date_range(s, e, freq="15min", inclusive="left").tz_convert("UTC")


class Harness:
    def __init__(self, args):
        self.args = args
        self.vint = load_vintages()

    async def setup(self):
        await api.base_models.ensure_loaded()
        self.bases = api.base_models.base
        assert sorted(n.value for n in self.bases) == sorted(["DE", "AT", "BE", "FR", "NL", "SE4", "DK1", "DK2"]), self.bases.keys()
        self.de = self.bases[PriceRegionName.DE]
        check_grid_points(self.de.region)
        # pristine copies (read-only)
        self.orig = {}
        for name, p in self.bases.items():
            for s in (p.pricestore, p.gasstore, p.weatherstore):
                self.orig[id(s)] = s.data
        self.rl = self.de.residual_load
        for s in (self.rl.gridweather, self.rl.generation):
            self.orig[id(s)] = s.data
        self.actual = self.de.pricestore.data["price"].copy()
        if LIVE:   # never score a live or dry run: no actual price is kept
            self.actual[:] = np.nan
        g = self.rl.generation.data
        self.rl_true = (g.tso_load - g.tso_wind - g.tso_solar)

    def stage_day(self, d: date):
        a = self.args
        gate = gate_of(d)
        cutoff = day_index(d)[0] - SLOT
        rday = run_day_of(d)
        last_needed = day_index(d + timedelta(days=2))[-1]        # end of D+2
        info = {"gate": str(gate), "cutoff": str(cutoff), "weather": {}}
        if GATE_KIND != "noon":   # the noon path writes exactly the meta of 37978d1
            info["gate_kind"] = GATE_KIND
        for name, p in self.bases.items():
            for s in (p.pricestore, p.gasstore):
                s.data = self.orig[id(s)].loc[:cutoff] if len(self.orig[id(s)]) else self.orig[id(s)]
                s.known_source_horizon = s.source_horizon_revalitation_ts = None
            p.set_horizon_cutoff(cutoff.to_pydatetime())
            # weather: archive up to just before the gate, vintages from the gate to the end of D+2, nothing after
            w = p.weatherstore
            idx = pd.date_range(gate, last_needed, freq="15min")
            ks = wanted_k(idx, gate, a.vintage, pd.Timedelta(hours=a.latency), rday)
            if LIVE:   # the store as fetched: archive, then the latest forecast (the app's view); nothing replaced
                new = self.orig[id(w)].reindex(idx)
                st = {"live": True, "store_last": str(self.orig[id(w)].index.max()),
                      "missing_cells_gate_to_D+2": int(new.isna().to_numpy().sum()), "cells": int(new.size)}
                w.data = self.orig[id(w)]
            else:
                new, st = vintage_frame(self.vint[p.region.bidding_zone_entsoe], list(self.orig[id(w)].columns), idx, ks, True)
                w.data = pd.concat([self.orig[id(w)].loc[:gate - SLOT], new])
            w.known_source_horizon = w.source_horizon_revalitation_ts = None
            w.last_updated = datetime.now(timezone.utc)
            info["weather"][p.region.bidding_zone_entsoe] = st
            if name == PriceRegionName.DE:
                self.de_weather_new = new
                self.de_ks = ks
        gw, gen = self.rl.gridweather, self.rl.generation
        gen.data = self.orig[id(gen)].loc[:cutoff]
        gen.known_source_horizon = gen.source_horizon_revalitation_ts = None
        hidx = pd.date_range(gate.ceil("1h"), last_needed.floor("1h"), freq="1h")
        hks = wanted_k(hidx, gate, a.vintage, pd.Timedelta(hours=a.latency), rday)
        if LIVE:
            new = self.orig[id(gw)].reindex(hidx)
            st = {"live": True, "store_last": str(self.orig[id(gw)].index.max()),
                  "missing_cells_gate_to_D+2": int(new.isna().to_numpy().sum()), "cells": int(new.size)}
            gw.data = self.orig[id(gw)]
        else:
            new, st = vintage_frame(self.vint["GRID"], list(self.orig[id(gw)].columns), hidx, hks, False)
            gw.data = pd.concat([self.orig[id(gw)].loc[:gate.ceil("1h") - pd.Timedelta(hours=1)], new])
        gw.known_source_horizon = gw.source_horizon_revalitation_ts = None
        gw.last_updated = datetime.now(timezone.utc)
        info["weather"]["GRID"] = st
        self.grid_new = new
        # residual-load variant state for this day
        RLV.cutoff, RLV.gate, RLV.latency, RLV.policy = cutoff, gate, pd.Timedelta(hours=a.latency), a.vintage
        RLV.day_m1, RLV.grid_new, RLV.cache, RLV.info = rday, new, {}, {}
        RLV.grid_d1 = self.vint["GRID"][1]
        RLV.pub_load = None
        if RLV.variant == "matchedifs":
            RLV.ifs_pred, RLV.ifs_info = ifs_stage(gate, hidx, hks)
            info["ifs"] = RLV.ifs_info
        if RLV.uses("pub"):
            # D's day-ahead TSO load as served at the gate = the stored figure (never revised, README), restricted to the
            # slots of the local day D: nothing with a valid time after D can be read through it
            D = day_index(d)
            pub = self.orig[id(gen)]["tso_load"].reindex(D)
            assert len(pub) == len(D) and pub.notna().all(), f"published TSO load missing on D ({int(pub.isna().sum())} slots)"
            assert pub.index.min() == cutoff + SLOT and pub.index.max() + SLOT <= day_index(d + timedelta(days=1))[0]
            RLV.pub_load = pub.astype(float)
            info["pub_load"] = {"slots": len(pub), "first": str(pub.index.min()), "last": str(pub.index.max()),
                                "source": "stored generation figures (assumed = as served at the gate)",
                                "PUB_LOAD_AT_GATE": PUB_LOAD_AT_GATE}
        # caches keyed on store state
        self.de.europe_weather.cache.clear()
        if api.timestral.load is not None:
            api.timestral.load.cached = None
        return gate, cutoff, info

    async def assert_no_leak(self, d, cutoff, stage2):
        D = day_index(d)
        for name, p in self.bases.items():
            assert p.pricestore.get_last_known() == cutoff, (name, p.pricestore.get_last_known(), cutoff)
            assert p.pricestore.data.index.max() <= cutoff
            if len(p.gasstore.data):
                assert p.gasstore.data.index.max() <= cutoff, (name, p.gasstore.data.index.max())
        assert self.rl.generation.data.index.max() <= cutoff
        g = await self.rl.generation.get_data(D[0], D[-1])   # get_data clamps start to the cutoff
        # empty when the TSO figures end before the cutoff (D-1's not yet published at the midnight gate): nothing leaks
        assert len(g) == 0 or g.index.max() <= cutoff
        for p in list(self.bases.values()) + [stage2]:
            df = await p.prepare_dataframe(D[0], D[-1])
            assert df.loc[D[0]:D[-1], "price"].isna().all(), p.region.bidding_zone_entsoe
        # the overwritten weather is what the model reads
        df = await self.de.prepare_dataframe(D[0], D[-1])
        got = df.loc[D, [c for c in self.de_weather_new.columns if c.startswith("wind_")]]
        assert np.allclose(got.to_numpy(), self.de_weather_new.loc[D, got.columns].to_numpy(), equal_nan=True)

    async def check_pub(self, d, D, res, chk, rl_ts, seen, seen_rng):
        """published/matchedpub wiring: published load on every slot of D (and nowhere else), model load after D,
        wind/solar as the variant's base (app boosters / matched selection), Timestral's own RL and mix after D"""
        a = self.args
        pub = RLV.pub_load.reindex(D).to_numpy(float)
        assert np.isfinite(pub).all() and np.array_equal(res["rlc_use_pub"], np.ones(len(D))), "published load not on every D slot"
        chk["pub_slots"] = int(res["rlc_use_pub"].sum())
        chk["pub_load_maxabs"] = float(np.max(np.abs(res["rlc_sel_tso_load"] - pub)))
        chk["pub_vs_true_maxabs"] = float(np.max(np.abs(pub - res["true_tso_load"])))
        k = res["rlc_k"]
        for t in ("tso_wind", "tso_solar"):
            want = np.where(k >= 2, res[f"rlc_matched_{t}"], res[f"rlc_base_{t}"]) if a.rl_variant == "matchedpub" else res[f"rlc_base_{t}"]
            chk[f"{t}_vs_{'matched' if a.rl_variant == 'matchedpub' else 'base'}_maxabs"] = float(np.max(np.abs(res[f"rlc_sel_{t}"] - want)))
        if a.rl_variant == "published":   # only the load moved: rl_trees - app RL = published - app load
            chk["published_delta_maxabs"] = float(np.max(np.abs((res["rl_trees"] - res["rl_base_model"]) - (pub - res["rlc_base_tso_load"]))))
        # after D (D+1 up to the end of Timestral's horizon): model load, get_data = selection, spy = mix of that
        D1 = day_index(d + timedelta(days=1))
        end = rl_ts.index[-1] if rl_ts is not None else D1[-1]
        comp = await rl_components(self.de.residual_load, (D[0] - pd.Timedelta(hours=2)).to_pydatetime(), (end + pd.Timedelta(hours=3)).to_pydatetime())
        after = comp.loc[(comp.index > D[-1]) & (comp.index <= end)]
        assert len(after) >= len(D1) and (after["use_pub"] == 0).all(), "published load used after D"
        model_load = np.where(after["k"] >= 2, after["matched_tso_load"], after["base_tso_load"]) if a.rl_variant == "matchedpub" else after["base_tso_load"].to_numpy()
        chk["after_D_slots"] = int(len(after))
        chk["after_D_load_maxabs"] = float(np.max(np.abs(after["sel_tso_load"].to_numpy() - model_load)))
        got = (await self.de.residual_load.get_data(D[0].to_pydatetime(), (end + pd.Timedelta(hours=3)).to_pydatetime()))[ResidualLoad.FEATURE]
        var_after = after["sel_tso_load"] - after["sel_tso_wind"] - after["sel_tso_solar"]
        chk["after_D_getdata_maxabs"] = float(np.max(np.abs(got.reindex(after.index).to_numpy(float) - var_after.to_numpy())))
        if rl_ts is not None:
            # per spy call, on its own range (the tree RL of the last ~3 slots of a range is NaN, the hourly weather is
            # interpolated only between known hours; there TimestralLoad.apply lets Timestral stand alone)
            w = pd.Series(TimestralLoad.weights(len(rl_ts)), index=rl_ts.index)
            n_slots, dev, alone = [], [], 0
            for sv, (s0, e0) in zip(seen, seen_rng):
                trees = (await self.de.residual_load.get_data(s0, e0))[ResidualLoad.FEATURE]
                idx = sv.index[(sv.index > D[-1]) & sv.index.isin(w.index[w > 0])]
                tr = trees.reindex(idx)
                # rows of D+1.. where the trees have a value: those are the variant's (model load) series
                ok = tr.notna() & tr.index.isin(var_after.index)
                assert np.allclose(tr[ok].to_numpy(), var_after.reindex(tr[ok].index).to_numpy(), atol=1e-9), "spy range RL != variant after D"
                expect = (w[idx] * rl_ts[idx] + (1 - w[idx]) * tr).where(tr.notna(), rl_ts[idx])
                dev.append(float(np.nanmax(np.abs(sv.reindex(idx).to_numpy(float) - expect.to_numpy()))))
                n_slots.append(int(ok.sum()))
                alone += int((~tr.notna()).sum())
            chk["after_D_spy_slots"] = min(n_slots)
            chk["after_D_spy_timestral_alone"] = alone
            chk["after_D_spy_maxabs"] = max(dev)
            assert chk["after_D_spy_slots"] > 0
        for key in ("pub_load_maxabs", "pub_vs_true_maxabs", "tso_wind_vs_base_maxabs", "tso_solar_vs_base_maxabs",
                    "tso_wind_vs_matched_maxabs", "tso_solar_vs_matched_maxabs", "published_delta_maxabs",
                    "after_D_load_maxabs", "after_D_getdata_maxabs", "after_D_spy_maxabs"):
            if key in chk:
                assert chk[key] < 1e-9, f"published-load wiring: {key} = {chk[key]}"

    async def rl_only_day(self, d, fn, start, end, info, t0):
        """FAITHFUL_RL_ONLY: the DE residual-load models as the DE base trains them, and their components on D"""
        await self.rl.train(start.to_pydatetime(), end.to_pydatetime())
        D = day_index(d)
        comp = await rl_components(self.rl, (D[0] - pd.Timedelta(hours=2)).to_pydatetime(), (D[-1] + pd.Timedelta(hours=3)).to_pydatetime())
        comp = comp.reindex(D)
        res = {"idx": D.asi8}
        for c in comp.columns:
            res[f"rlc_{c}"] = comp[c].to_numpy(dtype=float)
        g = self.orig[id(self.rl.generation)]
        for t in ResidualLoad.TARGETS:
            res[f"true_{t}"] = g[t].reindex(D).to_numpy(dtype=float)
        info |= {"rl_only": True, "rl_variant": self.args.rl_variant, "rl_extra": RLV.info, "secs": {"total": round(time.time() - t0, 1)}}
        os.makedirs(self.args.out, exist_ok=True)
        np.savez(fn + ".tmp.npz", meta=json.dumps(info, default=str), **res)
        os.replace(fn + ".tmp.npz", fn)
        sel = res["rlc_sel_tso_load"] - res["rlc_sel_tso_wind"] - res["rlc_sel_tso_solar"]
        tru = res["true_tso_load"] - res["true_tso_wind"] - res["true_tso_solar"]
        log.info(f"{d}: RL only | RL MAE GW {np.nanmean(np.abs(sel - tru)):.3f} | secs {info['secs']}")

    async def run_day(self, d: date):
        a = self.args
        fn = f"{a.out}/{d}.npz"
        if os.path.exists(fn):
            log.info(f"{d}: exists, skipped")
            return
        t0 = time.time()
        gate, cutoff, info = self.stage_day(d)
        start, end = cutoff - pd.Timedelta(days=api.TRAINING_DAYS), cutoff
        if RL_ONLY:
            await self.rl_only_day(d, fn, start, end, info, t0)
            return
        # 1) stage 1 (all base models, incl. DE's residual load), as BaseModelCoordinator._do_update
        await asyncio.gather(*(p.train(start.to_pydatetime(), end.to_pydatetime()) for p in self.bases.values()))
        t1 = time.time()
        # 2) stage 2 for DE, built as RegionPriceManager builds it
        stage2 = pp.PricePredictor(self.de.region, storage_dir=api.EPEXPREDICTOR_DATADIR, cross_predictors=api.base_models.get_cross_predictors())
        stage2.use_datastores_from(self.de)
        await stage2.train(start.to_pydatetime(), end.to_pydatetime())
        t2 = time.time()
        await self.assert_no_leak(d, cutoff, stage2)
        # 3) predict from an earlier start (gas ffill) and slice; then the blend as RegionPriceManager does it
        D = day_index(d)
        pstart, pend = cutoff - pd.Timedelta(days=14) + SLOT, day_index(d + timedelta(days=1))[-1]
        newprices = await stage2.predict(pstart.to_pydatetime(), pend.to_pydatetime())
        neweval = await stage2.predict(pstart.to_pydatetime(), pend.to_pydatetime(), fill_known=False)
        trees = neweval["price"].copy()
        others = {"market": api.market_route} if api.market_route is not None else None
        # spy: the frames Timestral and the market route read during the blend
        seen, seen_rng, orig_inputs = [], [], api.timestral.inputs

        async def spy_inputs(predictor, start, end):
            df = await orig_inputs(predictor, start, end)
            if predictor is self.de and df is not None and ResidualLoad.FEATURE in df.columns:
                seen.append(df[ResidualLoad.FEATURE].copy())
                seen_rng.append((start, end))
            return df
        api.timestral.inputs = spy_inputs
        try:
            blended = await api.timestral.blend(self.de, [newprices, neweval], others)
        finally:
            del api.timestral.inputs   # back to the class method
        fc = dict(api.timestral.last_forecasts)
        core = api.market_route.last_core if api.market_route is not None else None
        t3 = time.time()

        def onD(s):
            return np.full(len(D), np.nan) if s is None else s.reindex(D).to_numpy(dtype=float)

        res = {"idx": D.asi8, "trees": onD(trees), "timestral": onD(fc.get("timestral")), "market": onD(fc.get("market")),
               "core": onD(core), "issued": onD(newprices["price"]), "issued_eval": onD(neweval["price"]),
               "actual": onD(self.actual)}
        # the residual load: published-or-trees (what the tree models read) and the Timestral-mixed one (what Timestral
        # and the market route read), plus Timestral's own figure and the published TSO figure (truth)
        # asked a few hours wider: the hourly grid weather is interpolated only between known hours
        rl_trees = (await self.de.residual_load.get_data(D[0] - pd.Timedelta(hours=2), D[-1] + pd.Timedelta(hours=3)))[ResidualLoad.FEATURE]
        # wide as well: on a range ending at D's last slot the tree RL of the last ~3 slots is NaN and the mix falls back
        # to Timestral alone there, which is not what Timestral/market read (their range runs well past D; spy check)
        mixed = await api.timestral.inputs(self.de, D[0] - SLOT * 4, D[-1] + pd.Timedelta(hours=3))
        rl_ts = await api.timestral.load.residual_load(self.de.residual_load) if api.timestral.load is not None else None
        assert np.isfinite(onD(rl_trees)).all(), "residual load (trees) has gaps on D"
        res |= {"rl_trees": onD(rl_trees), "rl_mixed": onD(mixed[ResidualLoad.FEATURE]), "rl_timestral": onD(rl_ts),
                "rl_true": onD(self.rl_true), "weather_k_DE": self.de_ks[np.searchsorted(self.de_weather_new.index, D)]}
        # residual-load components on D (both model sets, corrections, vintage, selection) and the published ones
        comp = await rl_components(self.de.residual_load, (D[0] - pd.Timedelta(hours=2)).to_pydatetime(), (D[-1] + pd.Timedelta(hours=3)).to_pydatetime())
        comp = comp.reindex(D)
        for c in comp.columns:
            res[f"rlc_{c}"] = comp[c].to_numpy(dtype=float)
        g = self.orig[id(self.rl.generation)]
        for t in ResidualLoad.TARGETS:
            res[f"true_{t}"] = onD(g[t])
        # D's day-ahead TSO load as it stood at the gate: out before the gate (probe 2026-11-26) and never revised
        # (refetch diff, README), so it equals the stored figure. RL-level reference only, never fed.
        res["pub_tso_load_gate"] = res["true_tso_load"].copy()
        sel_rl = res["rlc_sel_tso_load"] - res["rlc_sel_tso_wind"] - res["rlc_sel_tso_solar"]
        base_rl = res["rlc_base_tso_load"] - res["rlc_base_tso_wind"] - res["rlc_base_tso_solar"]
        res["rl_base_model"] = base_rl
        # S5: every consumer reads the variant series
        chk = {"variant": a.rl_variant}
        assert np.allclose(res["rl_trees"], sel_rl, atol=1e-9), "get_data != selected components"
        # asked a few hours wider, as rl_trees: the hourly weather is interpolated only between known hours
        wide = ((D[0] - pd.Timedelta(hours=2)).to_pydatetime(), (D[-1] + pd.Timedelta(hours=3)).to_pydatetime())
        df_de = await self.de.prepare_dataframe(*wide)
        df_s2 = await stage2.prepare_dataframe(*wide)
        assert np.allclose(df_de.loc[D, ResidualLoad.FEATURE].to_numpy(float), sel_rl, atol=1e-9), "DE base features != variant RL"
        chk["stage2_minus_base_maxabs"] = float(np.max(np.abs(df_s2.loc[D, ResidualLoad.FEATURE].to_numpy(float) - sel_rl)))
        assert chk["stage2_minus_base_maxabs"] < 1e-6, f"stage-2 features != variant RL ({chk['stage2_minus_base_maxabs']})"
        if rl_ts is not None:
            w = pd.Series(TimestralLoad.weights(len(rl_ts)), index=rl_ts.index).reindex(D).to_numpy()
            expect = w * res["rl_timestral"] + (1 - w) * sel_rl
            chk["mixed_maxabs"] = float(np.max(np.abs(res["rl_mixed"] - expect)))
            assert chk["mixed_maxabs"] < 1e-9, "Timestral mix != w*Timestral + (1-w)*variant"
        assert len(seen) >= 1, "spy saw no Timestral/market inputs"
        chk["spy_calls"] = len(seen)
        chk["spy_maxabs"] = float(max(np.nanmax(np.abs(sv.reindex(D).to_numpy(float) - res["rl_mixed"])) for sv in seen))
        assert chk["spy_maxabs"] < 1e-9, "Timestral/market inputs != mixed variant RL"
        chk["variant_minus_base_maxabs"] = float(np.max(np.abs(sel_rl - base_rl)))
        if a.rl_variant != "base":
            assert chk["variant_minus_base_maxabs"] > 0, "variant RL identical to base"
        if a.rl_variant in ("loadcorr", "both"):   # study form: selected load = held-out load + its residual x decay
            d1s = res["rlc_k"] == 1 if a.rl_variant == "both" else np.isfinite(res["rlc_k"])
            chk["studyform_maxabs"] = float(np.max(np.abs(res["rlc_sel_tso_load"] - res["rlc_hold_app_tso_load"] - res["rlc_corr_app"])[d1s]))
            if a.rl_variant == "both":
                chk["studyform_matched_maxabs"] = float(np.max(np.abs(res["rlc_sel_tso_load"] - res["rlc_hold_matched_tso_load"] - res["rlc_corr_matched"])[~d1s]))
            assert max(v for k, v in chk.items() if k.startswith("studyform")) < 1e-9, "selected load != study form"
        if RLV.uses("pub"):
            await self.check_pub(d, D, res, chk, rl_ts, seen, seen_rng)
        info["rl_check"] = chk
        info["rl_variant"] = a.rl_variant
        info["rl_extra"] = RLV.info
        # checks
        assert len(D) in (92, 96, 100)
        assert np.isfinite(res["trees"]).all(), "tree forecast has gaps on D"
        if blended and np.isfinite(res["timestral"]).all() and np.isfinite(res["market"]).all():
            assert np.allclose(res["issued"], (res["trees"] + res["timestral"] + res["market"]) / 3), "blend != mean of thirds"
        info |= {"blended": bool(blended), "forecasters": sorted(fc), "train_rows_stage1_DE": int(len(self.de.traindata)),
                 "train_first_DE": str(self.de.traindata.index.min()), "train_last_DE": str(self.de.traindata.index.max()),
                 "train_rows_stage2": int(len(stage2.traindata)), "vintage": a.vintage, "latency_h": a.latency,
                 "secs": {"stage1": round(t1 - t0, 1), "stage2": round(t2 - t1, 1), "predict_blend": round(t3 - t2, 1),
                          "total": round(time.time() - t0, 1)}}
        os.makedirs(a.out, exist_ok=True)
        np.savez(fn + ".tmp.npz", meta=json.dumps(info), **res)
        os.replace(fn + ".tmp.npz", fn)
        if LIVE:
            log.info(f"{d}: {len(D)} slots | live run, not scored | blend mean {np.mean(res['issued']):.3f} ct/kWh | secs {info['secs']}")
            return
        mae = {k: round(float(np.nanmean(np.abs(res[k] - res["actual"]))), 3) for k in ("trees", "timestral", "market", "issued")}
        log.info(f"{d}: {len(D)} slots | MAE ct/kWh {mae} | RL MAE GW trees {np.nanmean(np.abs(res['rl_trees'] - res['rl_true'])):.2f} "
                 f"mixed {np.nanmean(np.abs(res['rl_mixed'] - res['rl_true'])):.2f} | secs {info['secs']}")


async def main():
    global GATE_KIND
    ap = argparse.ArgumentParser()
    ap.add_argument("--days")
    ap.add_argument("--start", default="2026-09-08")
    ap.add_argument("--end", default="2026-11-08")
    ap.add_argument("--gate", choices=GATES, default=GATE_KIND,
                    help="issue time: midnight = D-1 00:00 Berlin (default, env FAITHFUL_GATE), noon = D-1 12:00 Berlin (old gate)")
    ap.add_argument("--vintage", choices=("strict", "d1"), default="strict")
    ap.add_argument("--latency", type=float, default=6.0, help="hours between a model run's nominal time and its availability")
    ap.add_argument("--out")
    ap.add_argument("--rl-variant", choices=("base", "loadcorr", "matched", "both", "matchedifs") + PUB_VARIANTS, default="base",
                    help="residual-load variant (see RLState); every non-base variant needs an explicit --out")
    ap.add_argument("--torch-threads", type=int, default=0, help="0 = torch default; lower it on a contended machine")
    ap.add_argument("--vintage-extra", help="directory of extra previous-runs vintages (= FAITHFUL_VINTAGE_EXTRA)")
    a = ap.parse_args()
    GATE_KIND = a.gate
    if a.vintage_extra:
        global VEXTRA
        VEXTRA = a.vintage_extra
    if a.torch_threads > 0:
        import torch
        torch.set_num_threads(a.torch_threads)  # applies to the asyncio worker threads that run Timestral as well
    if a.out is None and (a.rl_variant != "base" or FRESH or LIVE or VEXTRA):
        ap.error("--out is required for every non-base variant and with FAITHFUL_FRESH=1 (the default path ignores FRESH)")
    if a.rl_variant in PUB_VARIANTS and not PUB_LOAD_AT_GATE:
        ap.error(f"{a.rl_variant} is disabled: PUB_LOAD_AT_GATE is False (D's TSO load not shown to be out by the gate)")
    if a.rl_variant in PUB_VARIANTS and a.gate != "noon":
        ap.error(f"{a.rl_variant} needs D's TSO load as published at the gate: energy-charts serves it on the morning of D-1, "
                 "after the midnight issue time (use --gate noon)")
    a.out = a.out or (f"{SP}/faithful/out_{a.vintage}" + ("" if a.latency == 6.0 else f"_lat{a.latency:g}")
                      + ("" if a.gate == "noon" else f"_{a.gate}"))
    RLV.variant = a.rl_variant
    if a.rl_variant in MATCHED_VARIANTS:
        RLV.d2 = load_d2_history()
    if a.rl_variant == "matchedifs":
        RLV.ifs_vint, RLV.ifs_init = load_ifs_hist()
    days = ([date.fromisoformat(x) for x in a.days.split(",")] if a.days else
            [date.fromisoformat(a.start) + timedelta(days=i) for i in range((date.fromisoformat(a.end) - date.fromisoformat(a.start)).days + 1)])
    assert len(day_index(date(2026, 10, 25))) == 100 and len(day_index(date(2026, 3, 29))) == 92
    h = Harness(a)
    t = time.time()
    await h.setup()
    log.info(f"setup {time.time() - t:.0f}s; {len(days)} days -> {a.out}")
    failed = []
    for d in days:
        try:
            await h.run_day(d)
        except Exception as e:  # a failed day (including a failed leak check) is logged and skipped, not fatal
            log.exception(f"{d}: FAILED ({type(e).__name__}: {e})")
            failed.append(str(d))
    if failed:
        log.warning(f"failed days ({len(failed)}): {', '.join(failed)}")
        if LIVE:   # a live run is one day: its failure must show in the exit code (as upstream_bt.py does); a backtest
            sys.exit(1)   # keeps going over its days and exits 0 (resumable; its npz files are the record)


if __name__ == "__main__":
    logging.basicConfig(format="%(asctime)s %(name)s %(levelname)s %(message)s")
    asyncio.run(main())
