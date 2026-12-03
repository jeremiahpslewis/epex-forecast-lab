"""
Bayesian instrumental-variable estimate of the price response of German demand (docs/results/P/DEMAND_IV.md;
design: docs/results/P/STRUCTURAL_AGENDA.md section 1).

Outcome y (GW, hourly means, one fit per outcome):
  dev   realised load (Energy-Charts "Load") minus the TSO day-ahead load forecast
  pump  pumped-storage consumption (Energy-Charts "Hydro pumped storage consumption")
  exp   net exports (minus Energy-Charts "Cross border electricity trading")
Endogenous: x1 = price / 100 EUR/MWh, x2 = max(0, price - 2 * L) / 100 (extra slope above twice the gas cost index L;
the knee is fixed in advance).
Excluded instruments z: TSO day-ahead wind and solar forecasts, wind^2, wind*solar, and hinges of the forecast
residual load (TSO load - wind - solar) at 50 and 58 GW.
Controls w (both equations): TSO load forecast and its square, L, hour-of-day, weekend, month; plus day random effects.

Model (simultaneous equations in triangular / control-function form; a joint multivariate-t version with an LKJ
prior was too slow for NUTS at this size):
  x = z Pi + w Gx + a_day,x + v                       v_j ~ Normal
  y = beta . x + delta . v + w gy + a_day,y + u       u ~ Student-t
Priors (covariates standardised): beta, delta ~ N(0, 2) GW per 100 EUR/MWh; Pi, G, g ~ N(0, 2); s ~ HalfNormal(2) (x, y
in their units); day effects non-centred, sd ~ HalfNormal(2); nu ~ Gamma(2, 0.1).
Window: 2025-06-01 .. 2026-12-02 (TSO forecasts in the store start 2025-05-24). Hours with any input missing are dropped.

usage: python lab/demand/elasticity_iv.py build                    # hourly frame -> $LAB_SP/demand/frame.parquet
       python lab/demand/elasticity_iv.py recover                  # simulate with known beta, fit, compare
       python lab/demand/elasticity_iv.py fit dev|pump|exp [--thin K] [--draws N]
"""
import argparse
import glob
import json
import os
import sys
import time

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
SP = os.path.realpath(os.environ.get("LAB_SP", os.path.join(REPO, "scratch")))
OUT = f"{SP}/demand"
START, END = "2025-06-01", "2026-12-03"
KNOTS = (50.0, 58.0)


def build():
    from predictor.model import marketmodel as MM
    p = pd.read_json(f"{SP}/live/score/prices_v3_DE_LU.json.gz", compression="gzip").price * 10
    g = pd.read_json(f"{SP}/live/score/generation_v1_DE_LU.json.gz", compression="gzip")
    gas = pd.read_json(f"{SP}/live/2026-12-03/stores/gasprices_the_v1_DE_LU.json.gz", compression="gzip").gasprice
    parts = []
    for fn in sorted(glob.glob(f"{SP}/spike/pp*.json")):
        d = json.load(open(fn))
        ci = pd.to_datetime(d["unix_seconds"], unit="s")
        parts.append(pd.DataFrame({c["name"]: c["data"] for c in d["production_types"]}, index=ci).astype(float) / 1000)
    A = pd.concat(parts).sort_index()
    A = A[~A.index.duplicated(keep="last")]
    f = pd.DataFrame({
        "price": p, "tso_load": g.tso_load, "wind": g.tso_wind, "solar": g.tso_solar,
        "load": A["Load"], "pump": A["Hydro pumped storage consumption"].abs(), "trade": A["Cross border electricity trading"],
    })
    f["gas"] = gas.reindex(f.index.union(gas.index)).sort_index().ffill().reindex(f.index)
    f = f.loc[START:END].resample("1h").mean()
    f["L"] = MM.cost_index(f.gas, 75.0)
    f["dev"] = f.load - f.tso_load
    f["exp"] = -f.trade
    f = f.dropna()
    os.makedirs(OUT, exist_ok=True)
    f.to_parquet(f"{OUT}/frame.parquet")
    print(len(f), "hours", f.index.min(), f.index.max())
    print(f.describe().loc[["mean", "std", "min", "max"]].round(2).to_string())


def design(f, zcols=None):
    rl = f.tso_load - f.wind - f.solar
    Z = pd.DataFrame({"wind": f.wind, "solar": f.solar, "wind2": f.wind ** 2, "wind_solar": f.wind * f.solar,
                      **{f"hinge{int(k)}": np.maximum(rl - k, 0.0) for k in KNOTS}})
    loc = f.index.tz_localize("UTC").tz_convert("Europe/Berlin")
    W = pd.DataFrame({"load": f.tso_load, "load2": f.tso_load ** 2, "L": f.L, "weekend": (loc.weekday >= 5).astype(float)},
                     index=f.index)
    W = pd.concat([W, pd.get_dummies(loc.hour, prefix="h", drop_first=True, dtype=float).set_index(f.index),
                   pd.get_dummies(loc.month, prefix="m", drop_first=True, dtype=float).set_index(f.index)], axis=1)
    X = np.column_stack([f.price / 100.0, np.maximum(f.price - 2 * f.L, 0.0) / 100.0])
    day = pd.factorize(pd.Index(loc.date))[0]
    std = lambda M: ((M - M.mean()) / M.std().replace(0, 1)).to_numpy(float)  # noqa: E731
    if zcols:
        Z = Z[list(zcols)]
    return std(Z), std(W), X, day, list(Z.columns)


def model(Z, W, X, day, nday, y=None):
    """Triangular (control-function) form of the simultaneous equations: p(x, y) = p(x | z, w) p(y | x, v, w), where
    v = x - E[x | z, w] is the first-stage error. Under joint normal errors this is the same model as the joint one;
    the coefficient delta on v carries the endogeneity (delta = Sigma_uv Sigma_vv^-1). Errors: normal in the first stage, Student-t in the outcome equation."""
    import numpyro
    import numpyro.distributions as dist
    kz, kw = Z.shape[1], W.shape[1]
    beta = numpyro.sample("beta", dist.Normal(0, 2).expand([2]))
    delta = numpyro.sample("delta", dist.Normal(0, 2).expand([2]))
    Pi = numpyro.sample("Pi", dist.Normal(0, 2).expand([kz, 2]))
    Gx = numpyro.sample("Gx", dist.Normal(0, 2).expand([kw, 2]))
    gy = numpyro.sample("gy", dist.Normal(0, 2).expand([kw]))
    c = numpyro.sample("c", dist.Normal(0, 5).expand([3]))
    sd_day = numpyro.sample("sd_day", dist.HalfNormal(2).expand([3]))
    with numpyro.plate("days", nday):
        e = numpyro.sample("e_day", dist.Normal(0, 1).expand([3]).to_event(1))
    a = e * sd_day
    s = numpyro.sample("s", dist.HalfNormal(2).expand([3]))
    nu = numpyro.sample("nu", dist.Gamma(2, 0.1).expand([3]))
    mx = c[1:] + Z @ Pi + W @ Gx + a[day, 1:]
    # first stage with normal errors: the IV moment conditions are least-squares ones, and a Student-t first stage
    # treats the 55 hours above the knee as outliers of x2, so that its v is x2 itself and beta2 is not identified
    # (second recovery run: beta (-0.12, -0.43) for true (-0.8, -2.5)). nu[1:] is left unused.
    for j in range(2):
        numpyro.sample(f"x{j}", dist.Normal(mx[:, j], s[1 + j]), obs=X[:, j])
    v = X - (c[1:] + Z @ Pi + W @ Gx)      # first-stage error without the x day effect (the y day effect absorbs day-level terms)
    my = c[0] + (X * beta).sum(-1) + (v * delta).sum(-1) + W @ gy + a[day, 0]
    numpyro.sample("y", dist.StudentT(nu[0] + 2.0, my, s[0]), obs=y)


def run_mcmc(Z, W, X, day, y, draws, warmup, chains, seed=0):
    import jax
    import numpyro
    from numpyro.infer import MCMC, NUTS
    numpyro.set_host_device_count(chains)
    mc = MCMC(NUTS(model, target_accept_prob=0.85), num_warmup=warmup, num_samples=draws, num_chains=chains,
              chain_method="parallel", progress_bar=False)
    mc.run(jax.random.PRNGKey(seed), Z, W, X, day, int(day.max()) + 1, y=y)
    return mc


def summary(mc, names=("beta", "delta", "nu", "s", "sd_day")):
    import numpyro.diagnostics as D
    sm = mc.get_samples(group_by_chain=True)
    out = {}
    for n in names:
        v = np.asarray(sm[n])
        flat = v.reshape(v.shape[0] * v.shape[1], -1)
        vv = v.reshape(v.shape[0], v.shape[1], -1)
        ds = D.summary(vv, group_by_chain=True)["Param:0"]   # keys by name, so r_hat and n_eff cannot be swapped
        out[n] = [(float(flat[:, i].mean()), float(np.quantile(flat[:, i], 0.05)), float(np.quantile(flat[:, i], 0.95)),
                   float(np.ravel(ds["r_hat"])[i]), float(np.ravel(ds["n_eff"])[i]))
                  for i in range(flat.shape[1])]
    dl = np.asarray(sm["delta"]).reshape(-1, 2)
    out["delta (endogeneity)"] = [round(float(dl[:, i].mean()), 3) for i in range(2)]
    b = np.asarray(sm["beta"]).reshape(-1, 2)
    out["P(beta1<0)"] = float((b[:, 0] < 0).mean())
    out["P(beta1+beta2<0)"] = float((b.sum(1) < 0).mean())
    out["slope_above_knee"] = (float(b.sum(1).mean()), float(np.quantile(b.sum(1), 0.05)), float(np.quantile(b.sum(1), 0.95)))
    return out


def first_stage(Z, W, X):
    """OLS first stage: F of the excluded instruments for each endogenous column"""
    Wc = np.column_stack([np.ones(len(W)), W])
    res = []
    for j in range(X.shape[1]):
        def rss(M):
            b, *_ = np.linalg.lstsq(M, X[:, j], rcond=None)
            return ((X[:, j] - M @ b) ** 2).sum()
        r0, r1 = rss(Wc), rss(np.column_stack([Wc, Z]))
        k, n = Z.shape[1], len(X)
        res.append(((r0 - r1) / k) / (r1 / (n - Wc.shape[1] - k)))
    return res


def ols(y, X, W):
    M = np.column_stack([np.ones(len(W)), X, W])
    b, *_ = np.linalg.lstsq(M, y, rcond=None)
    return b[1:3]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd")
    ap.add_argument("outcome", nargs="?")
    ap.add_argument("--thin", type=int, default=1)
    ap.add_argument("--draws", type=int, default=500)
    ap.add_argument("--warmup", type=int, default=500)
    ap.add_argument("--chains", type=int, default=2)
    ap.add_argument("--start", default=None)
    ap.add_argument("--hours", choices=("all", "night"), default="all",
                    help="night = 20:00-06:00 local: no solar, so rooftop PV cannot reach measured load")
    ap.add_argument("--z", default=None, help="comma-separated instrument subset, e.g. wind,wind2")
    a = ap.parse_args()
    if a.cmd == "build":
        return build()
    f = pd.read_parquet(f"{OUT}/frame.parquet")
    if a.start:
        f = f.loc[a.start:]
    if a.hours == "night":
        h = f.index.tz_localize("UTC").tz_convert("Europe/Berlin").hour
        f = f[(h < 6) | (h >= 20)]
    f = f.iloc[:: a.thin]
    Z, W, X, day, zn = design(f, a.z.split(",") if a.z else None)
    tag = f"_thin{a.thin}" + (f"_{a.start}" if a.start else "") + ("_night" if a.hours == "night" else "") + (f"_z-{a.z.replace(',', '-')}" if a.z else "")
    print(f"{len(f)} hours, {day.max() + 1} days; first-stage F (price, above-knee): {np.round(first_stage(Z, W, X), 1)}; "
          f"hours above the knee: {int((X[:, 1] > 0).sum())}")
    t0 = time.time()
    if a.cmd == "recover":
        rng = np.random.default_rng(1)
        true = np.array([-0.8, -2.5])
        # endogeneity: the outcome error is correlated with the first-stage error v of price (not with price itself)
        # within-day residual (day dummies absorbed by demeaning): the model identifies beta from within-day variation
        # (day effects in both equations), so the simulated u must be uncorrelated with z within days too. A residual
        # from the pooled regression is not, and made the simulation's own instruments invalid (first recovery run).
        dm = lambda M: M - pd.DataFrame(M).groupby(day).transform("mean").to_numpy()  # noqa: E731
        Wc = np.column_stack([dm(W), dm(Z)])
        x0 = dm(X[:, :1])[:, 0]
        v1 = x0 - Wc @ np.linalg.lstsq(Wc, x0, rcond=None)[0]
        u = rng.standard_t(5, len(f)) * 0.8 + 0.6 * v1 / v1.std()
        y = X @ true + W[:, 0] * 0.3 + u
        print("OLS on simulated:", np.round(ols(y, X, W), 3), "true", true)
        mc = run_mcmc(Z, W, X, day, y, a.draws, a.warmup, a.chains)
        s = summary(mc)
        print("posterior beta (mean, 5%, 95%, r_hat, n_eff):", [tuple(round(v, 3) for v in t) for t in s["beta"]])
    else:
        y = f[a.outcome].to_numpy(float)
        print("OLS (biased):", np.round(ols(y, X, W), 3))
        mc = run_mcmc(Z, W, X, day, y, a.draws, a.warmup, a.chains)
        s = summary(mc)
        s.update(outcome=a.outcome, thin=a.thin, hours=len(f), secs=round(time.time() - t0))
        s.update(hours=a.hours, z=zn)
        json.dump(s, open(f"{OUT}/fit_{a.outcome}{tag}.json", "w"), indent=1)
        for k, v in s.items():
            print(k, [tuple(round(x, 3) for x in t) if isinstance(t, tuple) else t for t in v] if isinstance(v, list) else v)
    print(f"{time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
