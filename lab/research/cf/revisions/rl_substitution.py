"""ICON -> IFS input substitution test for the champion's residual-load boosters (scratch only; no prices used).

Question: since about 2026-12-02 the live grid weather is ECMWF IFS 0.25 only (no DWD ICON on the S3 bucket after
2026-11-30), while the boosters train on the ICON-first archived store. How much does feeding IFS instead of ICON
weather of the same vintage move the boosters' load / wind / solar and residual-load forecast?

Train: the app's generation_features on the archived grid store (data repo inputs/weather/gridweather_v1_DE_LU),
labels = TSO day-ahead figures (energy-charts, scratch), window [--train-start, --train-end). Same LightGBM params and
rounds as predictor/model/residualload.py. Test: features from S3 vintage-k files (s3_weather.py vintage, one run per
model family), ICON blend vs IFS only, same valid hours. Reports daily means (GW) of each and of the TSO figure.
usage: python rl_substitution.py --icon A.parquet [B ...] --ifs C.parquet [D ...] --k 2 --train-end 2026-11-10
"""
import argparse, asyncio, glob, os, re, sys
import numpy as np, pandas as pd, lightgbm as lgb

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))
sys.path.insert(0, REPO)
from predictor.model.priceregion import PriceRegionName  # noqa: E402
from predictor.model.residualload import generation_features, ResidualLoad  # noqa: E402
from predictor.model.auxdatastore import AuxDataStore  # noqa: E402

SP = os.environ.get("CFR_SP", "/tmp/claude-0/s/375805837647/scratchpad/cfr")
DATA = os.environ.get("EPEX_DATA_DIR", "/home/user/epex-forecast-data")


def decode(df):
    out = {}
    for c in df.columns:
        m = re.match(r"^(.*)__e(\d)$", c)
        out[m.group(1) if m else c] = df[c].astype(float) / (10 ** int(m.group(2))) if m else df[c].astype(float)
    return pd.DataFrame(out, index=df.index)


def archived_grid():
    fs = sorted(glob.glob(f"{DATA}/inputs/weather/gridweather_v1_DE_LU/*.parquet"))
    g = pd.concat([decode(pd.read_parquet(f)) for f in fs]).sort_index()
    return g[~g.index.duplicated(keep="last")]


def vint(files, k):
    v = pd.concat([pd.read_parquet(f) for f in files]).sort_index()
    v = v[~v.index.duplicated()]
    ren = {}
    for c in v.columns:
        m = re.match(rf"^(w120|sw|t2)_(\d+)_d{k}$", c)
        if m:
            ren[c] = {"w120": "wind", "sw": "radiation", "t2": "temp"}[m.group(1)] + "_" + m.group(2)
    return v[list(ren)].rename(columns=ren).astype(float)


def aux_for(region, start, end):
    a = AuxDataStore(region)
    df = a._compute_data(start.to_pydatetime(), end.to_pydatetime())
    return df.loc[start:end]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--icon", nargs="+", required=True); ap.add_argument("--ifs", nargs="+", required=True)
    ap.add_argument("--k", type=int, default=2)
    ap.add_argument("--train-start", default="2025-09-01"); ap.add_argument("--train-end", default="2026-11-10")
    a = ap.parse_args()
    region = PriceRegionName.DE.to_region()
    tso = pd.read_parquet(f"{SP}/ec/tso.parquet")
    lab = pd.DataFrame({"tso_load": tso.load, "tso_wind": tso.wind_onshore + tso.wind_offshore, "tso_solar": tso.solar}) / 1000.0
    ts, te = pd.Timestamp(a.train_start, tz="UTC"), pd.Timestamp(a.train_end, tz="UTC") - pd.Timedelta(minutes=15)
    g = archived_grid().loc[ts - pd.Timedelta(hours=3): te + pd.Timedelta(hours=3)]
    aux = aux_for(region, ts, te)
    X = generation_features(region, g, aux)
    Y = lab.reindex(X.index)
    ok = X.notna().all(axis=1) & Y.notna().all(axis=1)
    print("train rows", int(ok.sum()), X.index[ok].min(), X.index[ok].max(), flush=True)
    models = {t: lgb.train(ResidualLoad.LGB_PARAMS, lgb.Dataset(X[ok], label=Y.loc[ok, t]), ResidualLoad.LGB_ROUNDS)
              for t in ResidualLoad.TARGETS}
    vi, vf = vint(a.icon, a.k), vint(a.ifs, a.k)
    idx = vi.dropna().index.intersection(vf.dropna().index)
    s, e = idx.min(), idx.max()
    aux2 = aux_for(region, s, e)
    res = {}
    for name, v in (("icon", vi), ("ifs", vf)):
        F = generation_features(region, v.loc[s - pd.Timedelta(hours=3): e + pd.Timedelta(hours=3)], aux2)
        F = F[F.notna().all(axis=1)]
        res[name] = pd.DataFrame({t: models[t].predict(F) for t in ResidualLoad.TARGETS}, index=F.index)
    common = res["icon"].index.intersection(res["ifs"].index)
    out = pd.DataFrame(index=common)
    for t in ResidualLoad.TARGETS:
        out[f"{t}_icon"] = res["icon"].loc[common, t]; out[f"{t}_ifs"] = res["ifs"].loc[common, t]
        out[f"{t}_true"] = lab[t].reindex(common)
    for s_ in ("icon", "ifs", "true"):
        out[f"rl_{s_}"] = out[f"tso_load_{s_}"] - out[f"tso_wind_{s_}"] - out[f"tso_solar_{s_}"]
    out.to_parquet(f"{SP}/rl_substitution_k{a.k}.parquet")
    day = out.groupby(out.index.tz_convert("Europe/Berlin").date).mean()
    show = pd.DataFrame({"wind_icon": day.tso_wind_icon, "wind_ifs": day.tso_wind_ifs, "wind_tso": day.tso_wind_true,
                         "load_ifs-icon": day.tso_load_ifs - day.tso_load_icon, "solar_ifs-icon": day.tso_solar_ifs - day.tso_solar_icon,
                         "rl_ifs-icon": day.rl_ifs - day.rl_icon, "rlerr_icon": day.rl_icon - day.rl_true, "rlerr_ifs": day.rl_ifs - day.rl_true})
    print(show.round(2).to_string())
    print("\nmean over days:", show.mean().round(3).to_dict())
    print("MAE QH RL: icon %.3f ifs %.3f GW" % ((out.rl_icon - out.rl_true).abs().mean(), (out.rl_ifs - out.rl_true).abs().mean()))


if __name__ == "__main__":
    main()
