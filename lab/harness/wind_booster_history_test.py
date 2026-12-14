import asyncio, json, os, sys, urllib.request, time
import numpy as np, pandas as pd, lightgbm as lgb
sys.path.insert(0, "/home/user/epex-forecast-lab"); sys.path.insert(0, "/home/user/epex-forecast-lab/lab/live")
os.environ["EPEXPREDICTOR_DATADIR"] = "/tmp/claude-0/s/303022347248/scratchpad/diag/aux"
from predictor.model.priceregion import PriceRegionName
from predictor.model.residualload import generation_features, ResidualLoad
from predictor.model.auxdatastore import AuxDataStore
from weather_archive import read_store
L = "/tmp/claude-0/s/303022347248/scratchpad/lab_sp"; DG = "/tmp/claude-0/s/303022347248/scratchpad/diag"
de = PriceRegionName.DE.to_region()
s3 = read_store(f"{L}/live/stores/gridweather_v1_DE_LU.json.gz")
api = pd.concat([pd.read_parquet(f"{DG}/apihist/p{i}.parquet") for i in (1, 2, 3)]).sort_index()
gen = read_store(f"{L}/live/stores/generation_v1_DE_LU.json.gz")
t0, t1 = api.index.min(), api.index.max()
async def aux(s, e):
    return await AuxDataStore(de).get_data(s.to_pydatetime(), e.to_pydatetime())
idx_aux = asyncio.run(aux(t0, t1 + pd.Timedelta(minutes=45)))
cols = list(s3.columns)
print("90-day window", t0, t1, "| mean wind120 km/h S3 history %.2f, API history %.2f, diff %+.2f" %
      (s3.loc[t0:t1, [c for c in cols if c.startswith('wind_')]].values.mean(), api[[c for c in cols if c.startswith('wind_')]].values.mean(),
       s3.loc[t0:t1, [c for c in cols if c.startswith('wind_')]].values.mean() - api[[c for c in cols if c.startswith('wind_')]].values.mean()))
y = gen["tso_wind"]
boost = {}
for name, w in (("S3-trained", s3.loc[t0 - pd.Timedelta(hours=3):t1 + pd.Timedelta(hours=3), cols]), ("API-trained", api[cols])):
    X = generation_features(de, w, idx_aux)
    yy = y.reindex(X.index); ok = X.notna().all(axis=1) & yy.notna()
    boost[name] = lgb.train(ResidualLoad.LGB_PARAMS, lgb.Dataset(X[ok], label=yy[ok]), ResidualLoad.LGB_ROUNDS)
    print(name, "rows", int(ok.sum()), "in-sample bias %+.3f GW" % (boost[name].predict(X[ok]) - yy[ok]).mean())
def tso(day):
    s = pd.Timestamp(day, tz="Europe/Berlin").tz_convert("UTC"); D = pd.date_range(s, periods=96, freq="15min"); e = D[-1]
    tot = 0
    for t in ("wind_onshore", "wind_offshore"):
        for i in range(4):
            try:
                with urllib.request.urlopen(f"https://api.energy-charts.info/public_power_forecast?country=de&production_type={t}&forecast_type=day-ahead&start={s:%Y-%m-%dT%H:%MZ}&end={e:%Y-%m-%dT%H:%MZ}", timeout=90) as r: j = json.loads(r.read()); break
            except Exception: time.sleep(15)
        tot = tot + pd.Series(j["forecast_values"], index=pd.to_datetime(j["unix_seconds"], unit="s", utc=True), dtype=float).reindex(D) / 1000
    return D, tot
for day in ("2026-12-10", "2026-12-12", "2026-12-13"):
    D, w = tso(day)
    a = asyncio.run(aux(D[0], D[-1]))
    line = f"{day} TSO DA wind {w.mean():.1f}:"
    for wname, wsrc in (("issued S3 forecast", read_store(f"{L}/live/{day}/stores/gridweather_v1_DE_LU.json.gz")), ("short-lead S3", s3)):
        X = generation_features(de, wsrc.loc[D[0] - pd.Timedelta(hours=3):D[-1] + pd.Timedelta(hours=3), cols], a)
        for b in boost:
            line += f" | {b} on {wname} {boost[b].predict(X).mean() - w.mean():+.2f}"
    print(line, flush=True)
