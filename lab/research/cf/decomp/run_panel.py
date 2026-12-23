"""Full CF-DECOMP report on a CF panel (or two weather modes of it). Prints aggregates only (day level or coarser);
nothing is written to a repository. Usage (panel from CF-PANEL's load_panel, layout of live_record.py):

    from lab.research.cf.decomp import run_panel
    run_panel.report(P, label="strict", regime=reg)          # reg: day-indexed Series of regime labels (manifest)
    run_panel.staleness(P_strict, P_live_like)                # how much of alpha is weather staleness
"""
from __future__ import annotations

import numpy as np
import pandas as pd

try:
    from . import decomp as C, score as S
except ImportError:
    import decomp as C
    import score as S


def _oracles(D):
    rows, daily = C.oracle_table(D)
    return pd.DataFrame([(k, m, *g) for k, m, g in rows], columns=["correction", "MAE", "gain", "lo", "hi"])


def rl_offset(P: pd.DataFrame, blend: str = C.BLEND, per_qh: bool = True, sens: float = C.RL_SENS) -> pd.Series:
    """The RL channel to pass as walk_forward(..., target=...): sens * (<source>.rl_trees_GW - tso_rl_GW), QH by QH
    ((day, qh)-indexed) or as its daily mean (day-indexed). The TSO figures for D are post-gate: diagnostic target."""
    rl_col = blend.split(".")[0] + ".rl_trees_GW"
    ch = sens * (P[rl_col] - P["tso_rl_GW"])
    return ch if per_qh else ch.groupby(level=0).mean()


def report(P: pd.DataFrame, label: str = "", regime: pd.Series | None = None, members=C.M_CORE, blend=C.BLEND,
           ext_members=None, min_train=28) -> dict:
    out = {}
    D = C.decompose(P, members, blend)
    out["n_days"] = len(D["a_star"])
    out["oracles"] = _oracles(D)
    out["shares"] = C.shares(D)
    out["level_corr"] = C.member_level_corr(D)
    out["acf_a_star"] = C.acf(D["a_star"])
    out["a_star_mean_sd"] = (float(D["a_star"].mean()), float(D["a_star"].std()))
    if ext_members:
        De = C.decompose(P, ext_members, blend)
        out["oracles_ext"] = _oracles(De)
        out["level_corr_ext"] = C.member_level_corr(De)
    # M0 (= B0) walk-forward, expanding and 28-day rolling, plus the trailing-7 median form
    r_exp = S.walk_forward(P, None, blend=blend, min_train=min_train)
    r_28 = S.walk_forward(P, None, blend=blend, min_train=min_train, window=28)
    X7 = S.own_error_features(P, blend, members)[["alpha_med7", "alpha_lag1"]]
    r_l1 = S.walk_forward(P, X7, blend=blend, min_train=min_train)
    out["M0"] = {"expanding": r_exp.summary, "rolling28": r_28.summary, "lag1+med7": r_l1.summary}
    pin, mb = C.partial_info_net(D, r_exp.daily.m0_mean, n_draw=100)
    out["partial_net"] = pin
    out["mae_after_M0"] = mb
    # regimes: daily blend MAE, |alpha*|, gain of perfect alpha*, by regime label
    days = D["a_star"].index
    dm = C.daily_mae(D["eb"])
    g = dm - C.daily_mae(D["eb"] - C.broadcast(D["a_star"], D["eb"].index))
    lab = {}
    wd = pd.Series([("weekend" if d.weekday() >= 5 else "weekday") for d in days], index=days)
    lab["weekday"] = wd
    if regime is not None:
        lab["regime"] = regime.reindex(days)
    reg = {}
    for k, s in lab.items():
        reg[k] = pd.DataFrame({"n": s.groupby(s).size(), "blend_MAE": dm.groupby(s).mean(),
                               "alpha_mean": D["a_star"].groupby(s).mean(),
                               "abs_alpha": D["a_star"].abs().groupby(s).mean(),
                               "oracle_alpha_gain": g.groupby(s).mean()})
    out["regimes"] = reg
    # RL-adjusted alpha (price mapping given the TSO's RL for D; oracle target, diagnostic only)
    rl_col = blend.split(".")[0] + ".rl_trees_GW"
    if rl_col in P and "tso_rl_GW" in P and P[[rl_col, "tso_rl_GW"]].notna().any().all():
        Q = C.rl_adjusted(P, blend, rl_col)
        Dq = C.decompose(Q, members, blend)
        r_q = S.walk_forward(Q, None, blend=blend, min_train=min_train)
        ch = C.rl_channel_daily(P, rl_col)
        out["rl_adj"] = {"n_days": len(Dq["a_star"]), "sens": C.RL_SENS,
                         "alpha_mean": float(D["a_star"].mean()), "rl_channel_mean": float(ch.reindex(days).mean()),
                         "alpha_adj_mean": float(Dq["a_star"].mean()), "alpha_adj_sd": float(Dq["a_star"].std()),
                         "corr(alpha, rl_channel)": float(D["a_star"].corr(ch.reindex(days))),
                         "acf_alpha_adj": C.acf(Dq["a_star"]),
                         "oracle_alpha_adj_gain": float(_oracles(Dq).set_index("correction").loc["alpha_star", "gain"]),
                         "M0_on_adj": r_q.summary}
        out["alpha_adj_daily"] = Dq["a_star"]      # day-level series for scoring; keep in scratch
    if label:
        print(f"===== {label}: {out['n_days']} days")
        print(out["oracles"].round(3).to_string(index=False))
        print({k: round(float(v), 3) for k, v in out["shares"].items()})
        print("level corr\n", out["level_corr"].round(2))
        print("acf", {k: round(v, 2) for k, v in out["acf_a_star"].items()}, "alpha* mean/sd", out["a_star_mean_sd"])
        for k, s in out["M0"].items():
            print(f"M0 {k}: n {s['n_days']} none {s['mae_none']:.3f} M0 {s['mae_m0']:.3f} cand {s['mae_cand']:.3f} "
                  f"M0 vs none {C.fmt(s['m0_vs_none'])} cand vs M0 {C.fmt(s['gain_vs_m0'])}")
        print("partial info net of M0 (MAE after M0 %.3f)\n" % mb, pin.round(3))
        for k, t in reg.items():
            print(k, "\n", t.round(3))
        if "rl_adj" in out:
            q = out["rl_adj"]
            print("RL-adjusted (sens %.2f): alpha %.3f = RL channel %.3f + mapping %.3f (sd %.3f); corr(alpha, RL ch) %.2f;"
                  " acf %s; M0 on adj: vs none %s" % (q["sens"], q["alpha_mean"], q["rl_channel_mean"], q["alpha_adj_mean"],
                  q["alpha_adj_sd"], q["corr(alpha, rl_channel)"], {k: round(v, 2) for k, v in q["acf_alpha_adj"].items()},
                  C.fmt(q["M0_on_adj"]["m0_vs_none"])))
    return out


def staleness(P_strict: pd.DataFrame, P_live: pd.DataFrame, blend=C.BLEND, members=C.M_CORE) -> pd.DataFrame:
    """alpha*_strict - alpha*_live_like per day: the part of the level error due to the staler strict weather.
    Returns day-level summary stats only (mean, sd, MAE of each mode, corr of the two alphas)."""
    Ds, Dl = C.decompose(P_strict, members, blend), C.decompose(P_live, members, blend)
    days = Ds["a_star"].index.intersection(Dl["a_star"].index)
    a_s, a_l = Ds["a_star"].loc[days], Dl["a_star"].loc[days]
    ms, ml = C.daily_mae(Ds["eb"]).loc[days], C.daily_mae(Dl["eb"]).loc[days]
    res = {"n_days": len(days), "mae_strict": ms.mean(), "mae_live_like": ml.mean(),
           "mae_diff": C.block_boot((ms - ml).values),
           "alpha_strict_mean": a_s.mean(), "alpha_live_mean": a_l.mean(),
           "mean|alpha_strict|": a_s.abs().mean(), "mean|alpha_live|": a_l.abs().mean(),
           "mean|alpha_s - alpha_l|": (a_s - a_l).abs().mean(), "corr(alpha_s, alpha_l)": a_s.corr(a_l),
           "share of var(alpha_s) from staleness": 1 - (a_l.var() / a_s.var())}
    return pd.Series(res)
