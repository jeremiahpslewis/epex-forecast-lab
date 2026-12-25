"""December screen for the ICON return, scored exactly as pre-registered in docs/research/cf/ICON_RETURN.md §7.

Primary: mean over D = 12-04..12-22 of the daily blend MAE difference (native - ifs), upper bound = 95th percentile
of 10,000 iid day-bootstrap resamples (seed 0). Rule: < +0.10 pass; >= +0.10 and RL MAE not lower for native
(two-sided 90 % interval not below 0) abandon; >= +0.10 and RL MAE lower inconclusive.
Secondary (not used for the decision): without 12-04..12-06; RL MAE; member MAEs; matched / matchedifs and the
matchedifs - matched blend MAE difference per arm. Backtest; aggregates only.
Usage: python screen_summary.py LAB_SP
"""
import sys
import numpy as np
import pandas as pd

B = sys.argv[1]
DAYS = [f"2026-12-{d:02d}" for d in range(4, 23)]
OUTLIERS = {"2026-12-04", "2026-12-05", "2026-12-06"}
ARMS = {"native": "ab_dnative", "ifs": "ab_difs"}
OUT = {"champion": "out", "matched": "out_matched", "matchedifs": "out_matchedifs"}


def day_stats(arm, member, d):
    try:
        z = np.load(f"{B}/{ARMS[arm]}/{OUT[member]}/{d}.npz", allow_pickle=True)
    except FileNotFoundError:
        return None
    a = z["actual"]
    r = {f"mae_{k}": float(np.nanmean(np.abs(z[k] - a))) for k in ("issued", "trees", "timestral", "market")}
    r["rl_mae"] = float(np.nanmean(np.abs(z["rl_trees"] - z["rl_true"])))
    r["level"] = float(np.nanmedian(z["issued"] - a))
    return r


def table(member):
    rows = []
    for d in DAYS:
        n, f = day_stats("native", member, d), day_stats("ifs", member, d)
        if n is None or f is None:
            continue
        rows.append({"D": d, **{f"{k}_nat": v for k, v in n.items()}, **{f"{k}_ifs": v for k, v in f.items()}})
    return pd.DataFrame(rows).set_index("D") if rows else pd.DataFrame()


def boot(x, B_=10000, seed=0):
    x = np.asarray(x, float)
    rng = np.random.default_rng(seed)
    m = x[rng.integers(0, len(x), (B_, len(x)))].mean(1)
    return x.mean(), np.percentile(m, 5), np.percentile(m, 95)


def report(T, label):
    d = T.mae_issued_nat - T.mae_issued_ifs
    m, lo, hi = boot(d)
    r = T.rl_mae_nat - T.rl_mae_ifs
    rm, rlo, rhi = boot(r)
    print(f"{label}: n={len(T)}  blend dMAE (native-ifs) {m:+.3f} [90 %: {lo:+.3f}, {hi:+.3f}]   "
          f"MAE native {T.mae_issued_nat.mean():.3f} ifs {T.mae_issued_ifs.mean():.3f}")
    print(f"   RL MAE (GW) native {T.rl_mae_nat.mean():.2f} ifs {T.rl_mae_ifs.mean():.2f}  d {rm:+.2f} [90 %: {rlo:+.2f}, {rhi:+.2f}]")
    for k in ("trees", "timestral", "market"):
        x = T[f"mae_{k}_nat"] - T[f"mae_{k}_ifs"]
        mm, l2, h2 = boot(x)
        print(f"   {k:9s} dMAE {mm:+.3f} [90 %: {l2:+.3f}, {h2:+.3f}]")
    print(f"   level (median error) native {T.level_nat.mean():+.2f} ifs {T.level_ifs.mean():+.2f}")
    return m, hi, rhi


C = table("champion")
print("=== PRIMARY: champion ===")
if len(C) < len(DAYS):
    print(f"WARNING: {len(C)} of {len(DAYS)} days present: {sorted(set(DAYS) - set(C.index))}")
m, hi, rhi = report(C, "all days")
if len(C) == len(DAYS):
    verdict = "PASS" if hi < 0.10 else ("INCONCLUSIVE" if rhi < 0 else "ABANDON")
    print(f"   DECISION (pre-registered rule): upper bound {hi:+.3f} -> {verdict}")
print("\n--- secondary ---")
report(C[~C.index.isin(OUTLIERS)], "champion without 12-04..12-06")
print("per day blend dMAE:", " ".join(f"{d[5:]}:{v:+.2f}" for d, v in (C.mae_issued_nat - C.mae_issued_ifs).items()))
for mem in ("matched", "matchedifs"):
    T = table(mem)
    if len(T):
        print()
        report(T, mem)
M, X = table("matched"), table("matchedifs")
if len(M) and len(X):
    ix = M.index.intersection(X.index)
    for arm in ("nat", "ifs"):
        g = X.loc[ix, f"mae_issued_{arm}"] - M.loc[ix, f"mae_issued_{arm}"]
        mm, lo, h = boot(g)
        print(f"matchedifs - matched blend MAE, arm {arm}: {mm:+.3f} [90 %: {lo:+.3f}, {h:+.3f}] n={len(ix)}")
