"""CF-FUEL: walk-forward LAD scoring of daily level corrections (stand-in until CF-DECOMP's scorer exists).

Input: QH errors e (forecast - price, ct/kWh) of one member (the blend) with a 'day' column, and a day-level feature
table. For each day D the correction a_hat_D comes from a median regression of alpha_d (median error of day d) on the
features, fitted on days d <= D-2 only (D-1's price is known at the gate, D-2 keeps a day of margin), within a
trailing window. Corrected MAE of D = mean over D's QHs of |e - a_hat_D|. Gain = corrected - raw (negative = better),
mean over days with a 7-day moving-block bootstrap interval.
"""
import numpy as np
import pandas as pd
import statsmodels.api as sm


def alpha_of(e: pd.DataFrame) -> pd.Series:
    return e.groupby("day")["e"].median()


def walk_forward(alpha: pd.Series, X: pd.DataFrame | None, min_train=60, window=365, shrink=1.0) -> pd.Series:
    days = alpha.index.tolist()
    out = {}
    for i, D in enumerate(days):
        tr = [d for d in days[:max(i - 1, 0)]][-window:]            # d <= D-2 in list order (days consecutive)
        if len(tr) < min_train:
            continue
        y = alpha.loc[tr]
        if X is None or X.shape[1] == 0:
            out[D] = shrink * float(np.median(y))
            continue
        A = sm.add_constant(X.loc[tr], has_constant="add")
        try:
            b = sm.QuantReg(y, A).fit(q=0.5, max_iter=5000).params
        except Exception:                                           # noqa: BLE001 - singular early windows
            continue
        x = sm.add_constant(X.loc[[D]], has_constant="add")
        out[D] = shrink * float((x @ b).iloc[0])
    return pd.Series(out)


def gain(e: pd.DataFrame, a_hat: pd.Series, regime=None) -> pd.DataFrame:
    """per-day raw and corrected MAE on the days with a correction; optional QH mask column for a regime"""
    ee = e[e.day.isin(a_hat.index)].copy()
    ee["c"] = ee["e"] - ee.day.map(a_hat)
    if regime is not None:
        ee = ee[ee[regime]]
    g = ee.groupby("day").agg(raw=("e", lambda x: x.abs().mean()), cor=("c", lambda x: x.abs().mean()))
    g["d"] = g.cor - g.raw
    return g


def block_ci(d: pd.Series, block=7, n=2000, seed=0):
    x = d.to_numpy()
    T = len(x)
    if T < block:
        return np.nan, np.nan
    rng = np.random.default_rng(seed)
    starts = np.arange(T - block + 1)
    k = int(np.ceil(T / block))
    bs = [x[np.concatenate([np.arange(s, s + block) for s in rng.choice(starts, k)])[:T]].mean() for _ in range(n)]
    return float(np.quantile(bs, 0.025)), float(np.quantile(bs, 0.975))


def report(e, a_hat, label, regime=None):
    g = gain(e, a_hat, regime)
    lo, hi = block_ci(g.d)
    return {"spec": label, "days": len(g), "raw": round(g.raw.mean(), 3), "corrected": round(g.cor.mean(), 3),
            "gain": round(g.d.mean(), 3), "ci_lo": round(lo, 3), "ci_hi": round(hi, 3)}
