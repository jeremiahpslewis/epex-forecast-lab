"""Walk-forward, MAE-consistent scoring of a common-factor correction (CF-DECOMP). Every CF session scores with this.

A candidate is a table of day-level features X (index: delivery day D; columns: features, each GATE-AVAILABLE for D,
i.e. published before D-1 00:00 Berlin; the spec in docs/research/cf/specs/ documents how that is known). The
correction model is

    level:      f'_{D,q} = f_{D,q} - (b0 + x_D' b)                         one LAD fit on all QH rows
    window:     f'_{D,q} = f_{D,q} - (b0_w + x_D' b_w),  w = window(q)       one LAD fit per window of A

with (b0, b) = argmin sum_{d in train(D)} sum_q |e_{d,q} - b0 - x_d' b| (+ lam * ||b||_1), e = blend - actual: the
MAE of the corrected forecast itself, so the estimator is the conditional median of the error, never the mean.

Walk-forward protocol (protocol v1, docs/research/cf/DECOMP.md "Protocol"):
  * train(D) = days d with d <= D - known_lag (default 1: D-1's error is gate-known because D-1's prices clear on D-2
    at ~12:45 and its forecast was issued at D-2 00:00) and, for a rolling window, d > D - known_lag - window;
  * at least min_train training days, else the day is not scored (no correction, and it is excluded from the score);
  * refit every `refit` days (default 1, daily); features of D and later never enter a fit for D;
  * every candidate is reported against (a) no correction and (b) M0, the intercept-only model in the same harness
    (same window, same rows): the increment over M0 is the value of the features beyond tracking the blend's own bias.
  * fragility: fragile(X) shifts every feature one day later (x_D := x_{D-1}); a result that disappears is reported as
    fragile.
Scores: mean over scored days of the daily blend MAE, gains with a 90 % circular 7-day block bootstrap.

Diagnostic target: walk_forward(decomp.rl_adjusted(P), X) scores X against the price-mapping error given the TSO's RL
for D (the RL-adjusted alpha). That target uses post-gate information and its gains are NOT deployable; report them
as "vs RL-adjusted target" next to the deployable score on P itself.

Nothing here writes to disk. Callers keep per-QH output in scratch.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

import numpy as np
import pandas as pd
from scipy.optimize import linprog

try:
    from . import decomp as C
except ImportError:  # run as a script from this folder
    import decomp as C

PROTOCOL_VERSION = 1


def lad_fit(X: np.ndarray, y: np.ndarray, lam: float = 0.0, w: np.ndarray | None = None) -> np.ndarray:
    """min_b sum_i w_i |y_i - X_i b| + lam * sum_{j>=1} |b_j|  (column 0 = intercept, not penalised).

    Solved as the LP dual (HiGHS): max y'a s.t. X_0'a = 0, |X_j'a| <= lam (j >= 1), -w <= a <= w; b is read from the
    constraint multipliers. Same optimum as the primal (checked to machine precision with and without lam), ~40x
    faster because the dual has only p constraints. A tiny lam floor keeps all-zero columns at exactly 0."""
    n, p = X.shape
    if p == 1 and w is None and np.allclose(X[:, 0], 1.0):
        return np.array([float(np.median(y))])      # intercept-only LAD = the median (exact; fast path)
    lam = max(lam, 1e-9)
    bounds = (-1, 1) if w is None else np.c_[-w, w]
    A_ub = np.vstack([X[:, 1:].T, -X[:, 1:].T])
    b_ub = np.full(2 * (p - 1), lam)
    r = linprog(-y, A_eq=X[:, :1].T, b_eq=[0.0], A_ub=A_ub, b_ub=b_ub, bounds=bounds, method="highs")
    if r.status != 0:
        raise RuntimeError(f"LAD fit failed: {r.message}")
    m = r.ineqlin.marginals
    return np.r_[-r.eqlin.marginals, -(m[:p - 1] - m[p - 1:])]


@dataclass
class Result:
    daily: pd.DataFrame                 # per scored day: mae_none, mae_m0, mae_cand, corr_mean (daily mean correction)
    coefs: pd.DataFrame                 # per scored day: fitted coefficients (window models: '<w>:<name>')
    summary: dict = field(default_factory=dict)

    def table(self) -> str:
        s = self.summary
        return (f"days {s['n_days']}  MAE none {s['mae_none']:.3f}  M0 {s['mae_m0']:.3f}  cand {s['mae_cand']:.3f}\n"
                f"  gain vs none {C.fmt(s['gain_vs_none'])}\n  gain vs M0   {C.fmt(s['gain_vs_m0'])}\n"
                f"  M0 vs none   {C.fmt(s['m0_vs_none'])}")


def _design(X: pd.DataFrame | None, days) -> np.ndarray:
    one = np.ones((len(days), 1))
    if X is None or X.shape[1] == 0:
        return one
    return np.hstack([one, X.reindex(days).values.astype(float)])


def walk_forward(P: pd.DataFrame, X: pd.DataFrame | None, blend: str = C.BLEND, form: str = "level",
                 window: int | None = None, min_train: int = 28, known_lag: int = 1, refit: int = 1,
                 lam: float = 0.0, standardise: bool = True, days=None, block: int = 7,
                 target: pd.Series | None = None) -> Result:
    """Score correction model `form` ('level' | 'window') with features X (day-indexed) on panel P.

    window=None: expanding. standardise: features are z-scored on each training set (lam then acts per sd).
    target: optional offset subtracted from each QH error before the LAD fit and the MAE scoring. A day-indexed Series
    is subtracted from every QH of its day; a (day, qh)-indexed Series QH by QH. Use run_panel.rl_offset(P) for the
    RL-adjusted (price-mapping) target. Such scores are DIAGNOSTIC when the offset uses post-gate data."""
    P = P[P[blend].notna() & P["actual"].notna()]
    e = (P[blend] - P["actual"])
    if target is not None:
        if isinstance(target.index, pd.MultiIndex):
            off = target.reindex(e.index)
        else:
            t = target.copy()
            t.index = pd.Index(t.index)
            off = pd.Series(t.reindex(e.index.get_level_values(0)).values, index=e.index)
        e = (e - off).dropna()
    win = C.window_of(P["hour_local"])
    all_days = pd.Index(sorted(e.index.get_level_values(0).unique()))
    if X is not None:
        X = X.copy()
        X.index = pd.Index(X.index)
        ok = X.notna().all(axis=1)
        all_days = all_days[all_days.isin(X.index[ok])]
    target_days = all_days if days is None else all_days[all_days.isin(days)]
    groups = ["all"] if form == "level" else list(C.WINDOWS)
    # per-day arrays for speed
    eday = {d: e.loc[d] for d in all_days}
    wday = {d: win.loc[d] for d in all_days}
    rows, coefs = [], []
    fitted = {}
    last_fit_day = None
    for D in target_days:
        hi = D - timedelta(days=known_lag)
        tr = all_days[(all_days <= hi)]
        if window is not None:
            tr = tr[tr > hi - timedelta(days=window)]
        if len(tr) < min_train:
            continue
        if last_fit_day is None or (D - last_fit_day).days >= refit:
            last_fit_day = D
            mu, sd = None, None
            Xt = None
            live = None
            if X is not None and X.shape[1]:
                Xt = X.loc[tr]
                # a feature constant on the training set (e.g. a regime dummy before the first day of the new regime)
                # has no identified slope: it is zeroed for this fit, so it cannot extrapolate an arbitrary LP vertex
                live = (Xt.std() > 1e-12).values
                if standardise:
                    mu, sd = Xt.mean(), Xt.std().where(lambda v: v > 1e-12, 1.0)
                    Xt = (Xt - mu) / sd
                else:
                    mu, sd = Xt.mean() * 0, Xt.std() * 0 + 1.0
                Xt = Xt.copy()
                Xt.loc[:, ~live] = 0.0
            fitted = {"mu": mu, "sd": sd, "live": live}
            for g in groups:
                ys, Zs, Z0s = [], [], []
                for d in tr:
                    ed = eday[d] if g == "all" else eday[d][(wday[d] == g).values]
                    ys.append(ed.values)
                    z = _design(Xt, [d]) if Xt is not None else np.ones((1, 1))
                    Zs.append(np.repeat(z, len(ed), axis=0))
                y = np.concatenate(ys)
                Z = np.vstack(Zs)
                fitted[g] = (lad_fit(Z, y, lam), lad_fit(Z[:, :1], y))
        # predict for D
        xD = None
        if X is not None and X.shape[1]:
            xD = X.loc[[D]]
            xD = (xD - fitted["mu"]) / fitted["sd"]
            if fitted["live"] is not None:
                xD = xD.copy()
                xD.loc[:, ~fitted["live"]] = 0.0
        zD = _design(xD, [D]) if xD is not None else np.ones((1, 1))
        eD, wD = eday[D], wday[D].values
        c_c = np.zeros(len(eD))
        c_0 = np.zeros(len(eD))
        crow = {"day": D}
        for g in groups:
            b, b0 = fitted[g]
            m = np.ones(len(eD), bool) if g == "all" else (wD == g)
            c_c[m] = float((zD @ b)[0])
            c_0[m] = float(b0[0])
            names = ["const"] + ([] if X is None else list(X.columns))
            for nm, v in zip(names, b):
                crow[f"{g}:{nm}" if g != "all" else nm] = v
        coefs.append(crow)
        rows.append({"day": D, "mae_none": np.abs(eD.values).mean(), "mae_m0": np.abs(eD.values - c_0).mean(),
                     "mae_cand": np.abs(eD.values - c_c).mean(), "corr_mean": c_c.mean(), "m0_mean": c_0.mean()})
    if not rows:      # no day had min_train training days: an empty, explicit result rather than an error
        e0 = pd.DataFrame(columns=["mae_none", "mae_m0", "mae_cand", "corr_mean", "m0_mean"], dtype=float)
        nan3 = (float("nan"),) * 3
        return Result(e0, pd.DataFrame(), {"n_days": 0, "mae_none": np.nan, "mae_m0": np.nan, "mae_cand": np.nan,
                                           "gain_vs_none": nan3, "gain_vs_m0": nan3, "m0_vs_none": nan3,
                                           "protocol": PROTOCOL_VERSION})
    daily = pd.DataFrame(rows).set_index("day")
    cf = pd.DataFrame(coefs).set_index("day")
    s = {"n_days": len(daily), "mae_none": daily.mae_none.mean(), "mae_m0": daily.mae_m0.mean(),
         "mae_cand": daily.mae_cand.mean(),
         "gain_vs_none": C.block_boot((daily.mae_none - daily.mae_cand).values, block),
         "gain_vs_m0": C.block_boot((daily.mae_m0 - daily.mae_cand).values, block),
         "m0_vs_none": C.block_boot((daily.mae_none - daily.mae_m0).values, block),
         "protocol": PROTOCOL_VERSION, "form": form, "window": window, "min_train": min_train,
         "known_lag": known_lag, "refit": refit, "lam": lam, "blend": blend, "target": target is not None}
    return Result(daily, cf, s)


def fragile(X: pd.DataFrame) -> pd.DataFrame:
    """Every feature one day later: x_D := x_{D-1} (calendar days)."""
    Y = X.copy()
    Y.index = pd.Index([d + timedelta(days=1) for d in X.index])
    return Y


# ----------------------------------------------------------------------------------------- gate-known own-error features
def own_error_features(P: pd.DataFrame, blend: str = C.BLEND, members=C.M_CORE, lags=(1, 2, 7)) -> pd.DataFrame:
    """Day-level features built from realised errors of days <= D-1 only (gate-known, see protocol): the blend's own
    level error alpha* at lags, its trailing 7-day median, and the pooled member alpha at lag 1."""
    D = C.decompose(P, members, blend)
    a = D["a_star"]
    a.index = pd.Index(a.index)
    cal = pd.Index(pd.date_range(min(a.index), max(a.index) + timedelta(days=max(lags)), freq="D").date)
    a = a.reindex(cal)
    out = pd.DataFrame(index=cal)
    for k in lags:
        out[f"alpha_lag{k}"] = a.shift(k)
    out["alpha_med7"] = a.shift(1).rolling(7, min_periods=4).median()
    return out


# ----------------------------------------------------------------------------------------- slow baselines (rule 2026-12-23)
def baseline_features(days, kind: str, regime: pd.Series | None = None) -> pd.DataFrame:
    """Day-level design of a slow baseline. 't': the day index (ordinal). 'regime': the weather regime as known at the
    gate, 1 - icon_share_DE from load_manifest (gate-known: the run itself records which weather model it read)."""
    days = pd.Index(days)
    if kind == "t":
        return pd.DataFrame({"t": [d.toordinal() for d in days]}, index=days, dtype=float)
    if kind == "regime":
        if regime is None:
            raise ValueError("baseline 'regime' needs regime= (a day-indexed Series, e.g. 1 - manifest.icon_share_DE)")
        r = regime.copy()
        r.index = pd.Index(r.index)
        return pd.DataFrame({"regime": r.reindex(days).astype(float).values}, index=days)
    raise ValueError(kind)


def compare(P: pd.DataFrame, X: pd.DataFrame, baselines=("t", "regime"), regime: pd.Series | None = None,
            **kw) -> dict:
    """Score candidate X against M0 and against each slow baseline B in the same harness (same scored days):
      gain_vs_<B>      = MAE(B alone) - MAE(X alone)
      gain_nested_<B>  = MAE(B alone) - MAE(X + B)        (value of X beyond the baseline: the rule's headline)
    Rule (DECOMP.md section 4): on a window that contains a level step, every candidate reports both, not only vs M0."""
    days = pd.Index(sorted(P.index.get_level_values(0).unique()))
    res = {"cand": walk_forward(P, X, **kw)}
    for b in baselines:
        B = baseline_features(days, b, regime)
        res[b] = walk_forward(P, B, **kw)
        res[f"cand+{b}"] = walk_forward(P, X.join(B, how="inner"), **kw)
    common = None
    for r in res.values():
        common = r.daily.index if common is None else common.intersection(r.daily.index)
    out = {"n_days": len(common), "results": res}
    c = res["cand"].daily.loc[common]
    out["mae"] = {k: float(r.daily.loc[common, "mae_cand"].mean()) for k, r in res.items()}
    out["mae"]["none"] = float(c.mae_none.mean())
    out["mae"]["M0"] = float(c.mae_m0.mean())
    out["gain_vs_M0"] = C.block_boot((c.mae_m0 - c.mae_cand).values)
    for b in baselines:
        bb = res[b].daily.loc[common, "mae_cand"]
        out[f"gain_vs_{b}"] = C.block_boot((bb - c.mae_cand).values)
        out[f"gain_nested_{b}"] = C.block_boot((bb - res[f"cand+{b}"].daily.loc[common, "mae_cand"]).values)
        out[f"{b}_vs_M0"] = C.block_boot((c.mae_m0 - bb).values)
    return out


def compare_table(o: dict) -> str:
    lines = [f"days {o['n_days']}  MAE " + "  ".join(f"{k} {v:.3f}" for k, v in o["mae"].items())]
    for k, v in o.items():
        if k.startswith(("gain_", )) or k.endswith("_vs_M0"):
            lines.append(f"  {k:18s} {C.fmt(v)}")
    return "\n".join(lines)
