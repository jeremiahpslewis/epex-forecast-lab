"""Faithful as-of-gate backtest of the UPSTREAM EpexPredictor (commit 9c0c17c, 2026-11-05) for DE, on the champion's
strict-vintage stores (team/E/UPSTREAM.md).

Upstream's code is extracted outside the repo (git archive 9c0c17c predictor -> SP/upstream/predictor) and imported under
the alias `upredictor` (symlink SP/team/E/upstream/pkg/upredictor), so it does not clash with the fork's `predictor`.
(Lab: SP = $LAB_SP; the extract and symlink are made by lab/upstream/fetch_upstream.sh, and the pinned harness is the
copy lab/upstream/faithful_bt_37978d1.py, whose only change is the path header.)

Staging is NOT re-implemented: the champion harness itself (faithful_bt.py pinned at commit 37978d1, copied to
SP/team/E/upstream/faithful_bt_37978d1.py; the working-tree file is not touched) loads the app's stores and runs
Harness.setup() + Harness.stage_day(d) exactly as for the champion. Its staged frames are then handed to upstream's own
stores, day by day:
  * prices (8 zones) and gas: the harness's frames, physically cut at the cutoff (D-1 23:45 local), and hidden by
    horizon_cutoff on upstream's price and gas stores (upstream has no set_horizon_cutoff, so it is set by hand);
  * weather: the harness's frames (archive before the D-1 12:00 Berlin gate, strict previous-runs vintages from the gate
    to the end of D+2). DE: only upstream's 6 points (columns _0.._5; the fork added 5 North Sea points as _6.._10, same
    order otherwise). Other zones: identical layout (asserted). Rows with a NaN dropped, as upstream's stores do;
  * gas: upstream read BNetzA "THE Future (M+1)" (an HTML page, only fetchable after the fact today); the headline run
    uses the harness's gas store (THE VTP daily index, the fork's source), column `gasprice` in both. Deviation, see md;
  * no ENTSO-E key (as in the harness): upstream's base set is then the same 8 energy-charts zones.
Every fetch of upstream's stores is switched off (fetch_missing_data / refresh_range no-ops, aiohttp.ClientSession
raises), serialize is off. AuxDataStore (calendar / sun features, computed locally) is upstream's own.
Model: as upstream's BaseModelCoordinator / RegionPriceManager wire it: 8 stage-1 PricePredictors, then a DE stage-2
PricePredictor with all 8 as cross predictors (enum order) sharing DE's stores; both retrained every day on
[cutoff - 180 d, cutoff] (upstream TRAINING_DAYS = 180; the champion retrains daily too). Stage 1 is trained sequentially
(results identical to upstream's gather; keeps the process single-threaded with OMP_NUM_THREADS=1).
Prediction: stage2.predict(cutoff - 14 d + 15 min, end of D+1, fill_known=False), as the harness does, sliced to D.

usage: OMP_NUM_THREADS=1 taskset -c 2 SP/tsvenv/bin/python upstream_bt.py --days 2026-09-08,... --out DIR
       FAITHFUL_FRESH=1 ... for days after 2026-11-08 (the harness's fresh stores and vintages)
       --dump DIR: also write the first day's staged upstream stores in upstream's file format (manual check)

LIVE (FAITHFUL_LIVE=1 FAITHFUL_LIVE_DIR=OUT, set by live_forecast.py; team/E/LIVE.md, E-upstream-live): the `upstream`
live comparison forecast for one day D. The only differences to the backtest above:
  * the harness is the WORKING-TREE faithful/faithful_bt.py (its FAITHFUL_LIVE path exists only there; its base path is
    bit-identical to 37978d1), so the staged frames are exactly the champion's live staging: the morning's stores in
    OUT/stores, prices (8 zones) and gas cut at the cutoff, weather = the store as fetched (archive, then the latest
    forecast), nothing replaced by vintages. They are handed to upstream's stores by the same Upstream.stage() code;
  * the checks against the stored champion backtest npz are skipped (no such npz for a live day) and no actual price is
    kept (the harness blanks it); gas is always the harness's (UPSTREAM_GAS must be unset or `harness`).
  usage: FAITHFUL_LIVE=1 FAITHFUL_LIVE_DIR=OUT OMP_NUM_THREADS=1 SP/tsvenv/bin/python upstream_bt.py --days D --out OUT/runs/upstream
"""
import argparse
import asyncio
import importlib.util
import json
import logging
import os
import sys

os.environ.pop("EPEXPREDICTOR_ENTSOE_API_KEY", None)   # upstream runs on energy-charts data only; no credential here
import time
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))   # lab checkout root
SP = os.path.realpath(os.environ.get("LAB_SP", os.path.join(REPO, "scratch")))   # scratch: venvs, stores, outputs (README, LAB_SP)
LIVE = os.environ.get("FAITHFUL_LIVE", "") == "1"
# FAITHFUL_GATE (2026-12-07): the issue time, read by the working-tree harness (default midnight = D-1 00:00 Berlin).
# The pinned 37978d1 harness knows the noon gate only, so it stages the noon backtest (FAITHFUL_GATE=noon) as before;
# live runs and every midnight backtest use the working-tree harness, whose noon path is bit-identical to 37978d1.
GATE = os.environ.get("FAITHFUL_GATE", "midnight")
assert GATE in ("midnight", "noon"), "FAITHFUL_GATE must be midnight or noon"
SNAP = (f"{REPO}/lab/harness/faithful_bt.py" if LIVE or GATE != "noon"
        else f"{REPO}/lab/upstream/faithful_bt_37978d1.py")   # pin: 37978d1 copy, path header only changed
UPKG = f"{SP}/team/E/upstream/pkg"
FRESH = os.environ.get("FAITHFUL_FRESH", "") == "1"
# the champion npz the backtest staging is checked against: UPSTREAM_CHAMP_DIR (required at the midnight gate, where no
# stored backtest has a fixed place), else the stored noon backtest
CHAMP = os.environ.get("UPSTREAM_CHAMP_DIR") or (f"{SP}/faithful/out_fresh_strict" if FRESH else f"{SP}/faithful/out_strict")
assert LIVE or GATE == "noon" or os.environ.get("UPSTREAM_CHAMP_DIR"), \
    "a midnight-gate backtest needs UPSTREAM_CHAMP_DIR = the champion's midnight backtest npz directory"
# UPSTREAM_GAS=bnetza (sensitivity only, not the headline): upstream's own gas source, the BNetzA page (THE Future M+1),
# parsed by upstream's own GasPriceStore code from a snapshot fetched 2026-12-01 (SP/team/E/upstream/bna/; the 1205
# values it shares with a 2026-11-12 snapshot are identical, so the series is not revised). Fetched after the fact, so
# it is cut one day earlier than the harness gas: rows dated up to D-2 only (a settlement of D-1 is not out by the gate).
GAS = os.environ.get("UPSTREAM_GAS", "harness")
BNA_PAGE = f"{SP}/team/E/upstream/bna/page_20261201.html"
assert not (LIVE and GAS != "harness"), "live: gas from the harness store only (UPSTREAM_GAS unset or harness)"

# ---------------------------------------------------------------------------------------------------- the champion harness
spec = importlib.util.spec_from_file_location("fbt", SNAP)
fbt = importlib.util.module_from_spec(spec)
sys.modules["fbt"] = fbt
spec.loader.exec_module(fbt)

# ---------------------------------------------------------------------------------------------------- upstream's code
sys.path.insert(0, UPKG)
import aiohttp  # noqa: E402
from upredictor.model import datastore as uds  # noqa: E402
from upredictor.model import pricepredictor as upp  # noqa: E402
from upredictor.model.pricestore import PriceStore as UPriceStore  # noqa: E402
from upredictor.model.gaspricestore import GasPriceStore as UGasStore  # noqa: E402
from upredictor.model.entsoedatastore import EntsoeDataStore as UEntsoeStore  # noqa: E402
from upredictor.model.weatherstore import WeatherStore as UWeatherStore  # noqa: E402
from upredictor.model.priceregion import PriceRegionName as UName  # noqa: E402

assert os.path.realpath(upp.__file__).startswith(f"{SP}/upstream/predictor/"), upp.__file__
UP_TRAINING_DAYS = 180   # upstream predictor/api/priceapi.py at 9c0c17c (not imported: fastapi app + live refresh loop)
assert "TRAINING_DAYS = 180" in open(f"{SP}/upstream/predictor/api/priceapi.py").read()


class _NoNet:
    def __init__(self, *a, **k):
        raise RuntimeError("network access from upstream's stores is disabled in the backtest")


aiohttp.ClientSession = _NoNet
UGasStore._orig_fetch = UGasStore.fetch_missing_data
for cls in (UPriceStore, UGasStore, UEntsoeStore, UWeatherStore):
    cls.fetch_missing_data = fbt._nothing
UWeatherStore.refresh_range = fbt._nothing
UEntsoeStore.refresh_range = fbt._nothing
uds.DataStore.serialize = fbt._no_serialize
uds.DataStore.apply_horizon = fbt._cutoff_only

log = logging.getLogger("upstream_bt")
log.setLevel(logging.INFO)
SLOT = fbt.SLOT


async def bnetza_gas() -> pd.DataFrame:
    """upstream's own GasPriceStore.fetch_missing_data, its HTTP GET answered from the saved page"""
    import upredictor.model.gaspricestore as ug

    class Resp:
        async def text(self):
            return open(BNA_PAGE, encoding="utf-8").read()

    class Ctx:
        def __init__(self, v):
            self.v = v

        async def __aenter__(self):
            return self.v

        async def __aexit__(self, *a):
            return False

    class Session:
        def get(self, url):
            assert url.startswith("https://www.bundesnetzagentur.de/"), url
            return Ctx(Resp())

    class Fake:
        ClientSession = staticmethod(lambda: Ctx(Session()))

    store = UGasStore(UName.DE.to_region(), None)
    real = ug.aiohttp
    ug.aiohttp = Fake
    try:
        await UGasStore.__dict__["_orig_fetch"](store, datetime(2025, 1, 1, tzinfo=timezone.utc), datetime(2026, 11, 30, tzinfo=timezone.utc))
    finally:
        ug.aiohttp = real
    assert len(store.data) > 1000 and list(store.data.columns) == ["gasprice"], store.data.shape
    return store.data


def expected_cols(region) -> list[str]:
    names = ("wind", "temp", "irradiance", "pressure", "humidity")   # upstream weatherstore.py, in its order per point
    return [f"{n}_{i}" for i in range(len(region.latitudes)) for n in names]


class Upstream:
    def __init__(self, h):
        self.h = h
        avail = {n.value for n in h.bases}
        # upstream AVAILABLE_REGIONS without an ENTSO-E key: the zones with an energy-charts name, in enum order
        self.names = [n for n in UName if n.to_region().bidding_zone_energycharts is not None]
        assert sorted(n.value for n in self.names) == sorted(avail), (self.names, avail)
        self.bases = {n.value: upp.PricePredictor(n.to_region(), storage_dir=None) for n in self.names}
        self.fork = {n.value: p for n, p in h.bases.items()}
        self.bna = None   # set in main() when UPSTREAM_GAS=bnetza

    def stage(self, cutoff):
        info = {}
        for name, up in self.bases.items():
            fp = self.fork[name]
            cols = expected_cols(up.region)
            have = list(fp.weatherstore.data.columns)
            if name == "DE":
                assert set(cols) <= set(have) and len(have) == 55, (name, len(have))
            else:
                assert set(cols) == set(have), name
            w = fp.weatherstore.data[cols]
            wd = w.dropna()
            up.weatherstore.data = wd
            up.pricestore.data = fp.pricestore.data.loc[:cutoff].dropna()
            if up.region.use_de_nat_gas_price and self.bna is not None:
                g = self.bna.loc[:cutoff - pd.Timedelta(days=1)].dropna()
                assert len(g) and g.index.max() < cutoff.normalize() and list(g.columns) == ["gasprice"]
                up.gasstore.data = g
            elif up.region.use_de_nat_gas_price:
                g = fp.gasstore.data.loc[:cutoff].dropna()
                assert len(g) and list(g.columns) == ["gasprice"], (name, g.columns)
                up.gasstore.data = g
            else:
                up.gasstore.data = pd.DataFrame()
            for s in (up.pricestore, up.gasstore, up.weatherstore, up.entsoestore):
                s.known_source_horizon = s.source_horizon_revalitation_ts = None
            up.pricestore.horizon_cutoff = cutoff.to_pydatetime()
            up.gasstore.horizon_cutoff = cutoff.to_pydatetime()
            info[name] = {"weather_rows_dropped": int(len(w) - len(wd)), "weather_cols": len(cols),
                          "gas_last": str(up.gasstore.data.index.max()) if len(up.gasstore.data) else None}
        return info

    def dump(self, d, out):
        """upstream's file format (DataStore.serialize: to_json gzip), for the independent manual check"""
        os.makedirs(out, exist_ok=True)
        for name, up in self.bases.items():
            for s in (up.pricestore, up.gasstore, up.weatherstore):
                if len(s.data):
                    s.data.to_json(f"{out}/{s.storage_fn_prefix}_{up.region.bidding_zone_entsoe}.json.gz", compression="gzip")
        json.dump({"day": str(d)}, open(f"{out}/day.json", "w"))

    async def run_day(self, d: date, out: str, dump: str | None):
        fn = f"{out}/{d}.npz"
        if os.path.exists(fn):
            log.info(f"{d}: exists, skipped")
            return
        t0 = time.time()
        gate, cutoff, info = self.h.stage_day(d)
        info["upstream_stage"] = self.stage(cutoff)
        if dump:
            self.dump(d, dump)
        D = fbt.day_index(d)
        start, end = cutoff - pd.Timedelta(days=UP_TRAINING_DAYS), cutoff
        for up in self.bases.values():   # stage 1, sequential
            await up.train(start.to_pydatetime(), end.to_pydatetime())
        t1 = time.time()
        stage2 = upp.PricePredictor(self.bases["DE"].region, storage_dir=None, cross_predictors=[self.bases[n.value] for n in self.names])
        stage2.use_datastores_from(self.bases["DE"])
        await stage2.train(start.to_pydatetime(), end.to_pydatetime())
        t2 = time.time()
        # leak / input checks
        for name, up in self.bases.items():
            assert up.pricestore.data.index.max() <= cutoff and up.pricestore.get_last_known() == cutoff, (name, up.pricestore.get_last_known())
            if len(up.gasstore.data):
                assert up.gasstore.data.index.max() <= cutoff
        pstart, pend = cutoff - pd.Timedelta(days=14) + SLOT, fbt.day_index(d + timedelta(days=1))[-1]
        df = await stage2.prepare_dataframe(pstart.to_pydatetime(), pend.to_pydatetime())
        assert df.loc[D[0]:D[-1], "price"].isna().all(), "price visible on D"
        feats = df.drop(columns=["price"]).reindex(D)
        nan_feats = {c: int(v) for c, v in feats.isna().sum().items() if v}
        assert not nan_feats, f"NaN features on D: {nan_feats}"
        assert len([c for c in feats.columns if c.startswith("wind_")]) == 6
        assert stage2.traindata.index.max() <= cutoff and stage2.traindata.index.min() >= start
        neweval = await stage2.predict(pstart.to_pydatetime(), pend.to_pydatetime(), fill_known=False)
        fc = neweval["price"].reindex(D).to_numpy(float)
        actual = self.h.actual.reindex(D).to_numpy(float)
        assert np.isfinite(fc).all() and len(D) in (92, 96, 100)
        if LIVE:   # no stored champion npz to compare with; the harness blanked the actual price
            assert np.isnan(actual).all()
            info |= {"mode": "live", "gas_source": GAS, "upstream_commit": "9c0c17c", "harness": f"working tree {SNAP} (FAITHFUL_LIVE=1)",
                     "live_dir": fbt.LIVE_DIR, "training_days": UP_TRAINING_DAYS,
                     "train_rows_stage2": int(len(stage2.traindata)), "train_first": str(stage2.traindata.index.min()),
                     "train_last": str(stage2.traindata.index.max()), "n_features": int(feats.shape[1]),
                     "features": list(feats.columns),
                     "secs": {"stage1": round(t1 - t0, 1), "stage2": round(t2 - t1, 1), "total": round(time.time() - t0, 1)}}
            os.makedirs(out, exist_ok=True)
            np.savez(fn + ".tmp.npz", meta=json.dumps(info, default=str), idx=D.asi8, upstream=fc, actual=actual)
            os.replace(fn + ".tmp.npz", fn)
            log.info(f"{d}: {len(D)} slots | live run, not scored | upstream mean {np.mean(fc):.3f} ct/kWh | secs {info['secs']}")
            return
        # staging identical to the champion's run of the same day (stored npz)
        cz = np.load(f"{CHAMP}/{d}.npz")
        assert np.array_equal(cz["idx"], D.asi8) and np.allclose(cz["actual"], actual), "actual/idx != champion npz"
        kD = self.h.de_ks[np.searchsorted(self.h.de_weather_new.index, D)]
        assert np.array_equal(cz["weather_k_DE"], kD), "weather vintage per slot != champion npz"
        cmeta = json.loads(str(cz["meta"]))
        mine = json.loads(json.dumps(info["weather"], default=str))   # same key types as the stored meta
        same_w = set(cmeta["weather"]) == set(mine) and all(cmeta["weather"][z] == mine[z] for z in cmeta["weather"])
        assert same_w, "weather staging stats != champion npz"
        info |= {"gas_source": GAS, "upstream_commit": "9c0c17c", "training_days": UP_TRAINING_DAYS,
                 "harness": "faithful_bt.py@37978d1" if GATE == "noon" else f"working tree {SNAP} (FAITHFUL_GATE={GATE})",
                 "train_rows_stage2": int(len(stage2.traindata)), "train_first": str(stage2.traindata.index.min()),
                 "train_last": str(stage2.traindata.index.max()), "n_features": int(feats.shape[1]),
                 "features": list(feats.columns), "weather_stats_equal_champion": bool(same_w),
                 "secs": {"stage1": round(t1 - t0, 1), "stage2": round(t2 - t1, 1), "total": round(time.time() - t0, 1)}}
        os.makedirs(out, exist_ok=True)
        np.savez(fn + ".tmp.npz", meta=json.dumps(info, default=str), idx=D.asi8, upstream=fc, actual=actual)
        os.replace(fn + ".tmp.npz", fn)
        log.info(f"{d}: {len(D)} slots | upstream MAE {np.mean(np.abs(fc - actual)):.3f} | champion trees "
                 f"{np.mean(np.abs(cz['trees'] - actual)):.3f} blend {np.mean(np.abs(cz['issued'] - actual)):.3f} | "
                 f"weather stats == champion: {same_w} | secs {info['secs']}")


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dump")
    a = ap.parse_args()
    args = argparse.Namespace(vintage="strict", latency=6.0, rl_variant="base", out=a.out)
    days = [date.fromisoformat(x) for x in a.days.split(",")]
    assert not LIVE or len(days) == 1, "live: one day"
    t = time.time()
    h = fbt.Harness(args)
    await h.setup()
    U = Upstream(h)
    if GAS == "bnetza":
        U.bna = await bnetza_gas()
        log.info(f"gas: BNetzA snapshot via upstream's parser, {len(U.bna)} rows, last {U.bna.index.max()}")
    log.info(f"setup {time.time() - t:.0f}s; {len(days)} days -> {a.out}; OMP_NUM_THREADS={os.environ.get('OMP_NUM_THREADS')}")
    failed = []
    for i, d in enumerate(days):
        try:
            await U.run_day(d, a.out, a.dump if i == 0 else None)
        except Exception as e:
            log.exception(f"{d}: FAILED ({type(e).__name__}: {e})")
            failed.append(str(d))
    if failed:
        log.warning(f"failed days ({len(failed)}): {', '.join(failed)}")
    log.info(f"done in {time.time() - t:.0f}s")
    if LIVE and failed:
        sys.exit(1)


if __name__ == "__main__":
    logging.basicConfig(format="%(asctime)s %(name)s %(levelname)s %(message)s")
    asyncio.run(main())
