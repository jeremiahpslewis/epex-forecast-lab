"""
Stronger tight regime: a neighbour multiplier k inside the tightness regime (docs/results/P/TIGHT_REGIME_K.md;
follows docs/results/P/HEADROOM_REGIME.md, next step 3). Small-sample by construction.

Fixed before any HELD or EXT number was produced:
  * trigger unchanged: I = D - nb >= tau, tau = 60.7 GW chosen on FIT by F1 (headroom_bt.frame-equivalent);
  * one parameter: inside the regime the supply term is k * nb, both in the shift history and in the clearing (the
    core level is the mean shift of the 672 quarter hours before D, so this is the control plus k times the change of
    nb against the past week). Outside the regime: the control. k = 1 is HEADROOM_REGIME.md's regime;
  * k chosen on FIT only, from the grid K below, by FIT MAE over days with at least one triggered quarter hour. The
    whole profile is printed;
  * information check: FIT before 2025-10 uses the neighbours' residual loads as published; HELD/EXT hold the late
    series at their mean. k is refitted on FIT with the zones that have a late series (FR, NL, PL, CH, DK) held at
    their FIT mean in the k-term (trigger unchanged), and both are reported. If they differ, the before-gate one is used;
  * robustness of k: chosen k with each triggered FIT day left out, and without 2024-12-12; the level-error regression
    on FIT days with > 25% triggered q.h. with intercept and slope standard error;
  * criterion: as HEADROOM_REGIME.md (HELD upper 95% bound vs control <= +0.05; EXT better than the control; EXT
    without 2026-12-03 not worse than the control), plus HELD triggered q.h. not worse than k = 1. 2026-12-03
    motivated this test and is reported but is not evidence for k; the discriminating figures are HELD and EXT
    without 2026-12-03;
  * reported: forecasts pinned at the clearing bounds, maximum forecast, share of triggered q.h. where nb is above its
    past-week mean (there k pushes the price down);
  * no other variant is scored on EXT.
usage: LAB_SP=... venv/bin/python lab/market/tight_k_bt.py   (seconds per k)
"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scarcity_bt as S  # noqa: E402
from scarcity_bt import MM  # noqa: E402

SP = os.path.realpath(os.environ["LAB_SP"])
K = [1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0, 8.0]
LATE_ZONES = ["rl_fr", "rl_nl", "rl_pl", "rl_ch", "rl_dk"]
D1203, D1212 = pd.Timestamp("2026-12-03"), pd.Timestamp("2024-12-12")


class Scaled(S.Curve):
    def __init__(self, k):
        super().__init__()
        self.k = k

    def supply(self, p, L, nb):
        return super().supply(p, L, nb) + self.k * np.asarray(nb, float)


def frame():
    f = S.load()
    raw = pd.read_parquet(f"{SP}/out/star_data.parquet")[S.NB].astype(float)
    ext = f"{S.OUT}/ext.parquet"
    if os.path.exists(ext):
        e = pd.read_parquet(ext)
        raw = pd.concat([raw, e[e.index > raw.index.max()][S.NB].astype(float)])
    raw = raw.reindex(f.index)
    new = MM.neighbour_imports(pd.read_parquet(f"{SP}/entsoe/neighbours/nb_rl_drop.parquet")[S.NB].reindex(f.index).to_numpy())
    nb = f.nb.to_numpy().copy()
    ok = np.isfinite(new)
    nb[ok] = new[ok]
    f["nb"] = pd.Series(nb, index=f.index).fillna(0.0)
    # before-gate proxy for FIT: zones with a late series at their FIT mean
    held = raw.copy()
    fitm = raw[(f.period == "FIT").to_numpy()].mean()
    for c in LATE_ZONES:
        held[c] = fitm[c]
    pg = MM.neighbour_imports(held.to_numpy())
    f["nb_pg"] = np.where(ok, f.nb, pd.Series(pg, index=f.index).fillna(0.0))
    f["I"] = f.D - f.nb
    f["tight"] = f.p > 2 * f.L
    fit = f[(f.period == "FIT") & f.I.notna() & f.p.notna()]
    best = None
    for q in [0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 0.925, 0.95, 0.975, 0.99, 0.995]:
        t = fit.I.quantile(q)
        pr = fit.I >= t
        tp = (pr & fit.tight).sum()
        prec, rec = tp / max(pr.sum(), 1), tp / max(fit.tight.sum(), 1)
        f1 = 2 * prec * rec / max(prec + rec, 1e-9)
        if best is None or f1 > best[0]:
            best = (f1, t)
    f["on"] = f.I >= best[1]
    return f, best[1]


def regime(f, k, col="nb"):
    g = f.assign(nb=f[col])
    return S.forecast(f, S.Curve()).where(~f.on, S.forecast(g, Scaled(k)))


def main():
    f, tau = frame()
    print(f"tau {tau:.1f} GW")
    ctl = S.forecast(f, S.Curve())
    dctl = S.daily_mae(f, ctl)
    per = f.groupby("date").period.first()
    trig = f[f.on].groupby("date").size()
    fitdays = [d for d in trig.index if per.get(d) == "FIT" and d in dctl.index]
    print(f"FIT days with a triggered q.h.: {len(fitdays)}")

    prof = {}
    for col in ("nb", "nb_pg"):
        rows = {}
        for k in K:
            rows[k] = S.daily_mae(f, regime(f, k, col)).reindex(fitdays)
        prof[col] = pd.DataFrame(rows)
        m = prof[col].mean()
        print(f"\nFIT profile ({'as published' if col == 'nb' else 'before-gate proxy'}), MAE on the {len(fitdays)} "
              f"triggered days (control {dctl.reindex(fitdays).mean():.3f}):")
        print("  " + "  ".join(f"k={k:g}: {v:.3f}" for k, v in m.items()))
        print(f"  chosen k = {m.idxmin():g}")
    kpub, kpg = prof["nb"].mean().idxmin(), prof["nb_pg"].mean().idxmin()
    kk = kpg  # before-gate one is the primary
    print(f"\nprimary k = {kk:g} (before-gate proxy); as published {kpub:g}")

    loo = {d: prof["nb_pg"].drop(index=d).mean().idxmin() for d in fitdays}
    print("leave-one-day-out k (before-gate proxy): " + ", ".join(f"{v:g}" for v in sorted(loo.values())))
    print(f"  without 2024-12-12: {loo.get(D1212, 'n/a')}; days whose removal changes k: "
          + ", ".join(f"{pd.Timestamp(d).date()}->{v:g}" for d, v in loo.items() if v != kk))

    # level-error regression on FIT trigger-on days, with intercept and SE
    curve = S.Curve()
    sh = pd.Series(curve.shift(f.D, f.p, f.L, f.nb), index=f.index)
    sh = sh.where(np.isfinite(sh))
    first = f.groupby("date").apply(lambda g: g.index[0])
    idx = pd.DatetimeIndex(first.tolist())
    lv = sh.rolling(S.LEVEL, min_periods=S.LEVEL // 2).mean().shift(1).reindex(idx)
    nbp = f.nb.rolling(S.LEVEL, min_periods=S.LEVEL // 2).mean().shift(1).reindex(idx)
    day = pd.DataFrame({"err": sh.groupby(f.date).mean() - pd.Series(lv.to_numpy(), index=first.index),
                        "dnb": f.nb.groupby(f.date).mean() - pd.Series(nbp.to_numpy(), index=first.index),
                        "on": f.on.groupby(f.date).mean() > 0.25, "period": per}).dropna()
    x = day[(day.period == "FIT") & day.on]
    A = np.vstack([np.ones(len(x)), x.dnb]).T
    c, res, *_ = np.linalg.lstsq(A, x.err, rcond=None)
    s2 = ((x.err - A @ c) ** 2).sum() / max(len(x) - 2, 1)
    se = np.sqrt(np.diag(s2 * np.linalg.inv(A.T @ A)))
    print(f"\nFIT trigger-on days ({len(x)}): level error = {c[0]:+.2f} ({se[0]:.2f}) + {c[1]:+.2f} ({se[1]:.2f}) * dnb")

    # scoring with the chosen k (and k = 1 for reference)
    preds = {"control": ctl, "regime k=1": regime(f, 1.0), f"regime k={kk:g}": regime(f, kk)}
    if kpub != kk:
        preds[f"regime k={kpub:g} (as published)"] = regime(f, kpub)
    dm = pd.DataFrame({n: S.daily_mae(f, p) for n, p in preds.items()})
    pdm = per.reindex(dm.index)
    wk = (f.nb - f.nb.rolling(S.LEVEL, min_periods=S.LEVEL // 2).mean().shift(1))
    for P in ("FIT", "HELD", "EXT"):
        m = pdm == P
        s = f[f.period == P]
        print(f"\n{P}: {int(m.sum())} days; triggered q.h. {s.on.mean():.3f}; triggered q.h. with nb above its past-week "
              f"mean {(wk[(f.period == P) & f.on] > 0).mean():.2f}")
        for n in dm.columns:
            ci = "" if n == "control" else " vs control %+.3f [%+.3f, %+.3f]" % S.block_ci(dm.loc[m, n] - dm.loc[m, "control"])
            e = (preds[n] - f.p).abs() / 10
            print(f"  {n:28s} MAE {dm.loc[m, n].mean():.3f}{ci}; tight q.h. {e[(f.period == P) & f.tight].mean():.2f}; "
                  f"triggered q.h. {e[(f.period == P) & f.on].mean():.2f}; without 12-03 {dm.loc[m, n].drop(D1203, errors='ignore').mean():.3f}")
    for n, p in preds.items():
        q = p[f.period.isin(["HELD", "EXT"])]
        print(f"  {n:28s} HELD+EXT: at PMAX {int((q >= S.PMAX - 1).sum())}, at PMIN {int((q <= S.PMIN + 1).sum())}, max {q.max() / 10:.1f} ct/kWh")
    sel = f.date == D1203
    print("\n2026-12-03 (motivating day, not evidence): actual mean %.1f; " % (f.p[sel].mean() / 10) + "; ".join(
        f"{n} mean {preds[n][sel].mean() / 10:.1f} MAE {dm.loc[D1203, n]:.2f}" for n in preds))
    out = pd.DataFrame({n: p for n, p in preds.items()}).assign(on=f.on, date=f.date, period=f.period)
    out[f.period.isin(["HELD", "EXT"])].to_parquet(f"{S.OUT}/tight_k.parquet")


if __name__ == "__main__":
    main()
