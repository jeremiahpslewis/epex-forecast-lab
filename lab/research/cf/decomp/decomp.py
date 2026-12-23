"""MAE-consistent common-factor decomposition of forecast errors (CF-DECOMP).

    e_{m,d,h} = f_{m,d,h} - y_{d,h} = alpha_d + beta_{d,w(h)} + eps_{m,d,h}

Input: a CF panel (see live_record.py / lab/research/cf/panel/load_panel.py): DataFrame indexed by (day, qh) with
column `actual`, `hour_local` and one column per member. Nothing here writes prices or errors anywhere; callers keep
QH-level outputs in scratch and commit only daily-or-coarser aggregates.

Estimators (all medians, so that the oracle corrections are MAE-optimal):
  alpha_pool[d]    = median over (m in M, qh of d) of e            -- the common daily level error
  alpha_star[d]    = median over qh of e_blend                     -- the blend's own MAE-optimal level shift
  beta_pool[d, w]  = median over (m in M, qh in w) of (e - alpha_pool[d])   on window basis W
  beta_star[d, w]  = median over qh in w of (e_blend - alpha_star[d])
  beta per QH      = median over m of (e - alpha_pool) at each QH (near-tautological when the blend is in M; reported
                     for completeness only)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# A's windows (lab/policy/validate.py WINDOWS), local clock hours of D
WINDOWS = {"00-06": (0, 6), "06-10": (6, 10), "10-16": (10, 16), "16-21": (16, 21), "21-24": (21, 24)}
M_CORE = ["champion.trees", "champion.timestral", "champion.market"]      # the blend's components
BLEND = "champion.blend"


def window_of(hour_local: pd.Series) -> pd.Series:
    w = pd.Series(index=hour_local.index, dtype=object)
    for k, (a, b) in WINDOWS.items():
        w[(hour_local >= a) & (hour_local < b)] = k
    return w


def errors(P: pd.DataFrame, members) -> pd.DataFrame:
    return P[list(members)].sub(P["actual"], axis=0)


def complete_days(P: pd.DataFrame, members) -> pd.Index:
    ok = P[list(members) + ["actual"]].notna().all(axis=1).groupby(level=0).all()
    return ok.index[ok]


def alpha_pool(E: pd.DataFrame) -> pd.Series:
    return E.stack().groupby(level=0).median()


def alpha_star(e_blend: pd.Series) -> pd.Series:
    return e_blend.groupby(level=0).median()


def beta_window(E: pd.DataFrame, alpha: pd.Series, win: pd.Series) -> pd.DataFrame:
    """median over members and QH in window of (e - alpha_d); returns DataFrame day x window."""
    R = E.sub(alpha.reindex(E.index.get_level_values(0)).values, axis=0)
    st = R.stack()
    days = st.index.get_level_values(0)
    w = win.reindex(st.index.droplevel(-1)).values
    return st.groupby([days, w]).median().unstack()


def broadcast(day_win: pd.DataFrame | pd.Series, idx: pd.MultiIndex, win: pd.Series | None = None) -> np.ndarray:
    d = idx.get_level_values(0)
    if isinstance(day_win, pd.Series):
        return day_win.reindex(d).values
    w = win.reindex(idx).values
    return np.array([day_win.at[a, b] for a, b in zip(d, w)])


def daily_mae(e: pd.Series) -> pd.Series:
    return e.abs().groupby(level=0).mean()


# ---------------------------------------------------------------------------------------------------- bootstrap
def block_boot(x: np.ndarray, block: int = 7, B: int = 4000, level: float = 0.90, seed: int = 0):
    """Circular day-block bootstrap of the mean of a daily series. Returns (mean, lo, hi)."""
    x = np.asarray(x, float)
    n = len(x)
    rng = np.random.default_rng(seed)
    nb = int(np.ceil(n / block))
    starts = rng.integers(0, n, size=(B, nb))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]) % n
    idx = idx.reshape(B, -1)[:, :n]
    m = x[idx].mean(axis=1)
    a = (1 - level) / 2
    return float(x.mean()), float(np.quantile(m, a)), float(np.quantile(m, 1 - a))


def fmt(t, nd=3):
    return f"{t[0]:+.{nd}f} [{t[1]:+.{nd}f}, {t[2]:+.{nd}f}]"


# ---------------------------------------------------------------------------------------------------- the analysis
def decompose(P: pd.DataFrame, members=M_CORE, blend=BLEND):
    days = complete_days(P, list(members) + [blend])
    P = P.loc[days]
    E = errors(P, members)
    eb = (P[blend] - P["actual"])
    win = window_of(P["hour_local"])
    a_pool = alpha_pool(E)
    a_star = alpha_star(eb)
    b_pool = beta_window(E, a_pool, win)
    b_star = beta_window(eb.to_frame("b"), a_star, win)
    # per-QH beta (median over members after alpha_pool)
    R = E.sub(broadcast(a_pool, E.index), axis=0)
    b_qh = R.median(axis=1)
    out = dict(P=P, E=E, eb=eb, win=win, a_pool=a_pool, a_star=a_star, b_pool=b_pool, b_star=b_star, b_qh=b_qh)
    return out


def oracle_table(D: dict, block: int = 7):
    """Daily blend MAE under each oracle correction; returns (rows, daily frame). Gains are base - corrected (>0 good)."""
    eb, idx, win = D["eb"], D["eb"].index, D["win"]
    corr = {
        "none": np.zeros(len(eb)),
        "alpha_pool": broadcast(D["a_pool"], idx),
        "alpha_star": broadcast(D["a_star"], idx),
        "beta_pool(win)": broadcast(D["b_pool"], idx, win),
        "alpha_pool+beta_pool(win)": broadcast(D["a_pool"], idx) + broadcast(D["b_pool"], idx, win),
        "alpha_star+beta_star(win)": broadcast(D["a_star"], idx) + broadcast(D["b_star"], idx, win),
        "alpha_pool+beta_qh": broadcast(D["a_pool"], idx) + D["b_qh"].values,
    }
    daily = pd.DataFrame({k: daily_mae(eb - v) for k, v in corr.items()})
    rows = []
    for k in daily:
        g = (daily["none"] - daily[k]).values
        rows.append((k, daily[k].mean(), block_boot(g, block)))
    return rows, daily


def shares(D: dict) -> dict:
    """Share of the blend's absolute error 'carried' by each component: sequential drop in MAE when removing alpha, then
    beta (window), then the rest (eps). MAE is not additive; the order alpha -> beta is the stated convention."""
    eb, idx, win = D["eb"], D["eb"].index, D["win"]
    m0 = eb.abs().mean()
    a = broadcast(D["a_pool"], idx)
    m1 = (eb - a).abs().mean()
    m2 = (eb - a - broadcast(D["b_pool"], idx, win)).abs().mean()
    return {"MAE": m0, "after_alpha": m1, "after_alpha_beta": m2,
            "share_alpha": (m0 - m1) / m0, "share_beta": (m1 - m2) / m0, "share_rest": m2 / m0}


def member_level_corr(D: dict) -> pd.DataFrame:
    """Correlation across days of each member's own MAE-optimal level error (median over QH)."""
    return D["E"].groupby(level=0).median().corr()


def partial_info(D: dict, rhos=(0.0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0), target="a_star", n_draw=200,
                 seed=1):
    """Blend MAE gain from a noisy level signal s = rho * z + sqrt(1-rho^2) * u (standardised to target's sd),
    applied as correction lam * s.  Two lam: 'reg' = rho * sd(alpha) / sd(s) (what a well-calibrated regression of
    alpha on s would give: shrinkage toward zero by R^2 = rho^2 in signal units), and 'best' = the in-sample MAE-optimal
    lam (optimistic).  Returns DataFrame rho x {gain_reg, gain_best, lam_best}."""
    a = D[target]
    eb = D["eb"]
    idx_days = eb.index.get_level_values(0)
    sd = a.std()
    z = (a - a.mean()) / sd
    rng = np.random.default_rng(seed)
    base = daily_mae(eb).mean()
    lam_grid = np.linspace(0, 1.3, 27)
    out = []
    for rho in rhos:
        g_reg, g_best = [], np.zeros(len(lam_grid))
        for _ in range(n_draw):
            u = rng.standard_normal(len(a))
            s = pd.Series(a.mean() + sd * (rho * z.values + np.sqrt(max(0, 1 - rho ** 2)) * u), index=a.index)
            # 'reg': E[alpha | s] under joint normality = mean + rho^2 (s - mean)
            c_reg = a.mean() + rho ** 2 * (s - a.mean())
            g_reg.append(base - daily_mae(eb - c_reg.reindex(idx_days).values).mean())
            for j, lam in enumerate(lam_grid):
                c = a.mean() + lam * (s - a.mean())
                g_best[j] += base - daily_mae(eb - c.reindex(idx_days).values).mean()
        g_best /= n_draw
        j = int(np.argmax(g_best))
        out.append((rho, rho ** 2, float(np.mean(g_reg)), float(g_best[j]), float(lam_grid[j])))
    return pd.DataFrame(out, columns=["rho", "R2", "gain_reg", "gain_best", "lam_best"]).set_index("rho")


def acf(x: pd.Series, lags=(1, 2, 3, 7)) -> dict:
    x = x.sort_index()
    return {k: float(x.autocorr(k)) for k in lags if len(x) > k + 2}


def partial_info_net(D: dict, base: pd.Series, rhos=(0.0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0), n_draw=200,
                     seed=1, target="a_star"):
    """As partial_info, but for the part of alpha* that a walk-forward baseline `base` (day-indexed, e.g. the M0
    prediction from score.walk_forward(...).daily.m0_mean) does not remove: r = alpha* - base. The signal
    s = sd(r) * (rho * z_r + sqrt(1-rho^2) * u), no in-sample mean is used; corrections are base + lam * s.
    lam 'reg' = rho^2 * sd(r)/sd(s) * ... reduces to rho^2 for the standardised construction; 'best' is the
    in-sample optimum (optimistic). Gains are measured against the base correction alone."""
    a = D[target]
    days = a.index[a.index.isin(base.index)]
    eb = D["eb"].loc[days]
    idx_days = eb.index.get_level_values(0)
    r = (a.loc[days] - base.loc[days])
    sd = float(np.sqrt((r ** 2).mean()))          # around zero, not around the in-sample mean
    z = r / sd
    rng = np.random.default_rng(seed)
    b = base.loc[days]
    m_base = daily_mae(eb - b.reindex(idx_days).values).mean()
    lam_grid = np.linspace(0, 1.3, 27)
    out = []
    for rho in rhos:
        g_reg, g_best = [], np.zeros(len(lam_grid))
        for _ in range(n_draw):
            u = rng.standard_normal(len(r))
            s = pd.Series(sd * (rho * z.values + np.sqrt(max(0, 1 - rho ** 2)) * u), index=days)
            g_reg.append(m_base - daily_mae(eb - (b + rho ** 2 * s).reindex(idx_days).values).mean())
            for j, lam in enumerate(lam_grid):
                g_best[j] += m_base - daily_mae(eb - (b + lam * s).reindex(idx_days).values).mean()
        g_best /= n_draw
        j = int(np.argmax(g_best))
        out.append((rho, rho ** 2, float(np.mean(g_reg)), float(g_best[j]), float(lam_grid[j])))
    return pd.DataFrame(out, columns=["rho", "R2", "gain_reg", "gain_best", "lam_best"]).set_index("rho"), m_base


# ---------------------------------------------------------------------------------------------------- regimes
# Weather regime of the LIVE record (CF-REVISIONS, relayed by the coordinator 2026-12-23): the S3 bucket has had no
# ICON since 2026-11-30, so the live weather has been IFS-only from about D = 2026-12-10. Backtest panel days take the
# regime of the inputs CF-PANEL rebuilt them with; pass that explicitly when it differs.
IFS_ONLY_FROM = __import__("datetime").date(2026, 12, 10)


def weather_regime(days, ifs_only_from=IFS_ONLY_FROM, source: str = "live") -> pd.Series:
    """'icon+ifs' or 'ifs_only' per delivery day. For backtest panels set source='panel' and give the boundary the
    panel's inputs imply (None = all icon+ifs)."""
    days = pd.Index(days)
    if ifs_only_from is None:
        return pd.Series("icon+ifs", index=days)
    return pd.Series(np.where(days >= ifs_only_from, "ifs_only", "icon+ifs"), index=days)


# ---------------------------------------------------------------------------------------------------- RL-adjusted target
RL_SENS = 0.25          # ct/kWh per GW: the blend's response to a weather-driven RL shift (REVISIONS.md section 4 A/B)


def rl_adjusted(P: pd.DataFrame, blend: str = BLEND, rl_col: str = "champion.rl_trees_GW",
                tso_col: str = "tso_rl_GW", sens: float = RL_SENS) -> pd.DataFrame:
    """Copy of P whose `blend` column is replaced by blend - sens * (rl_forecast - tso_rl) per QH: the forecast the price
    models would have made, to first order, with the TSO's published RL for D. Its errors are the price-mapping error
    given correct RL ("RL-adjusted alpha" = median over QH). DIAGNOSTIC TARGET ONLY: tso_rl for D is published after the
    gate, so a correction scored on this is not a deployable gain; deployable gains are always scored on the blend."""
    Q = P.copy()
    Q[blend] = P[blend] - sens * (P[rl_col] - P[tso_col])
    return Q


def rl_channel_daily(P: pd.DataFrame, rl_col: str = "champion.rl_trees_GW", tso_col: str = "tso_rl_GW",
                     sens: float = RL_SENS) -> pd.Series:
    return (sens * (P[rl_col] - P[tso_col])).groupby(level=0).mean()
