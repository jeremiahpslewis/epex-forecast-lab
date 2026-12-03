"""
Outage screen for the tight regime, FIT only (docs/results/P/OUTAGES.md; HEADROOM_REGIME.md next step 4).

Stage 1 of a staged test, fixed before running: if gate-known outages could help, realised outages should help at
least as much. So the screen uses ENTSO-E A80 unavailability as finally reported (latest revisions, realised forced
outages included: $LAB_SP/out/de_outage_hourly.parquet, lignite / hard coal / gas, GW) as an upper bound, on FIT
only. HELD and EXT are not touched. The gate-time reconstruction (version histories, about 10,000 mRID queries) is
fetched only if the screen improves FIT.

Outage term: each fuel block of the curves is scaled by 1 - U_f / CAPACITY_f in both the shift history and the
clearing (so with the 7-day-mean level only week-on-week changes of U act).
Screen numbers:
  1. trigger: best F1 for price > 2 L over FIT quantiles with I_U = D - nb + U, against I = D - nb (0.435);
  2. FIT MAE on the 39 days with a triggered quarter hour (I >= tau, unchanged) and on all FIT days: control, regime
     k = 1, regime k = 1 with the outage term (term over the whole frame, taken where triggered, as the neighbour
     regime), control with the outage term always; controls: availability fixed at its FIT mean per fuel (shape only)
     and U shifted four weeks (placebo). Gate for the version-history fetch, fixed before the controls ran: the
     always-on term must beat the shape-only control with a FIT interval excluding zero;
  3. level-error regression on the 9 FIT trigger-on days: err = a + b dnb (+ c dU); does the intercept shrink?
usage: LAB_SP=... venv/bin/python lab/market/outage_screen.py [file|latest|pregate]
  file = the earlier hourly file; latest / pregate = outage_build.py's upper and lower bound (see there)
"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scarcity_bt as S  # noqa: E402
import tight_k_bt as T  # noqa: E402
from scarcity_bt import MM  # noqa: E402

SP = os.path.realpath(os.environ["LAB_SP"])
FUELS = {"lignite": "lignite", "coal": "hard coal", "gas": "gas"}


class Avail(S.Curve):
    """control (or + k*nb) with each fuel block scaled by its availability; self.a = {fuel: array}"""

    def __init__(self, k=0.0):
        super().__init__()
        self.k, self.a = k, None

    def supply(self, p, L, nb):
        tot = sum(S.fuel_block(f, p, L) * self.a[f] for f in FUELS)
        return tot + S.imports_control(p, L) + S.storage(p, L) + P["unmeasured"] + self.k * np.asarray(nb, float)


P = S.P


def forecast(f, curve, avail):
    """scarcity_bt.forecast with per-row availability"""
    curve.a = {k: v for k, v in avail.items()}
    sh = pd.Series(curve.shift(f.D, f.p, f.L, f.nb), index=f.index)
    sh = sh.where(np.isfinite(sh))
    level = sh.rolling(S.LEVEL, min_periods=S.LEVEL // 2).mean()
    first = f.groupby("date").apply(lambda g: g.index[0])
    day_level = level.shift(1).reindex(pd.DatetimeIndex(first.tolist()))
    lvl = pd.Series(day_level.to_numpy(), index=first.index).reindex(f.date).to_numpy()
    keep = (f.period == "FIT").to_numpy() & np.isfinite(lvl) & f.D.notna().to_numpy() & f.p.notna().to_numpy()
    curve.a = {k: v[keep] for k, v in avail.items()}
    pr = np.full(len(f), np.nan)
    pr[keep] = curve.clear(f.D.to_numpy()[keep], f.L.to_numpy()[keep], f.nb.fillna(0).to_numpy()[keep], lvl[keep])
    return pd.Series(pr, index=f.index)


def best_f1(x, tight):
    best = (0, None, 0, 0)
    for q in [0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 0.925, 0.95, 0.975, 0.99, 0.995]:
        t = x.quantile(q)
        pr = x >= t
        tp = (pr & tight).sum()
        prec, rec = tp / max(pr.sum(), 1), tp / max(tight.sum(), 1)
        f1 = 2 * prec * rec / max(prec + rec, 1e-9)
        if f1 > best[0]:
            best = (f1, q, prec, rec)
    return best


def main():
    f, tau = T.frame()
    src = sys.argv[1] if len(sys.argv) > 1 else "file"
    if src == "file":                                  # the earlier hourly file (drops rows; see OUTAGES.md)
        o = pd.read_parquet(f"{SP}/out/de_outage_hourly.parquet").reindex(f.index, method="ffill")
        U = {k: o[v].fillna(0).to_numpy() for k, v in FUELS.items()}
    else:                                              # outage_build.py: latest | pregate
        o = pd.read_parquet(f"{SP}/outages/unavail_qh.parquet").reindex(f.index)
        U = {k: o[f"{k}_{src}"].fillna(0).to_numpy() for k in FUELS}
    print(f"outage source: {src}")
    f["U"] = sum(U.values())
    fit = f[(f.period == "FIT") & f.I.notna() & f.p.notna()]
    print(f"FIT: realised unavailable fossil U mean {fit.U.mean():.1f} GW, sd {fit.U.std():.1f}; daily-mean sd "
          f"{fit.groupby('date').U.mean().std():.1f}; week-on-week change sd "
          f"{(fit.groupby('date').U.mean() - fit.groupby('date').U.mean().rolling(7).mean().shift(1)).std():.1f}")

    b0, b1 = best_f1(fit.I, fit.tight), best_f1(fit.I + fit.U, fit.tight)
    print(f"\n1. trigger F1 for p > 2L on FIT: I = D - nb {b0[0]:.3f} (q {b0[1]}, P {b0[2]:.2f} R {b0[3]:.2f}); "
          f"I + U {b1[0]:.3f} (q {b1[1]}, P {b1[2]:.2f} R {b1[3]:.2f})")

    one = {k: np.ones(len(f)) for k in FUELS}
    av = {k: np.clip(1 - U[k] / MM.CAPACITY[k], 0.05, 1) for k in FUELS}
    fitm = (f.period == "FIT").to_numpy()
    shape = {k: np.full(len(f), av[k][fitm].mean()) for k in FUELS}                 # availability at its FIT mean
    plac = {k: np.roll(av[k], 4 * 7 * 96) for k in FUELS}                           # U four weeks earlier
    ctl = forecast(f, Avail(0), one)
    preds = {"control": ctl,
             "regime k=1": ctl.where(~f.on, forecast(f, Avail(1), one)),
             "regime k=1 + outages in regime": ctl.where(~f.on, forecast(f, Avail(1), av)),
             "control + outages always": forecast(f, Avail(0), av),
             "  shape only (FIT-mean avail.)": forecast(f, Avail(0), shape),
             "  placebo (U 4 weeks earlier)": forecast(f, Avail(0), plac)}
    chk = (preds["control"] - S.forecast(f, S.Curve()))[f.period == "FIT"].abs().max()
    print(f"   (check: rebuilt control vs scarcity_bt control, max abs diff {chk:.2e} EUR/MWh)")
    per = f.groupby("date").period.first()
    trig = f[f.on].groupby("date").size()
    days = [d for d in trig.index if per.get(d) == "FIT"]
    print(f"\n2. FIT MAE, ct/kWh ({len(days)} triggered days | all FIT days):")
    dm = pd.DataFrame({n: S.daily_mae(f, p) for n, p in preds.items()})
    dm = dm[per.reindex(dm.index) == "FIT"]
    for n in dm.columns:
        ci = "" if n == "control" else " vs control %+.3f [%+.3f, %+.3f]" % S.block_ci(dm[n] - dm["control"])
        print(f"   {n:32s} {dm.loc[dm.index.isin(days), n].mean():.3f} | {dm[n].mean():.3f}{ci}")
    for ref in ("  shape only (FIT-mean avail.)", "  placebo (U 4 weeks earlier)"):
        print(f"   timing: outages always vs {ref.strip()}: %+.3f [%+.3f, %+.3f]" % S.block_ci(dm["control + outages always"] - dm[ref]))

    curve = S.Curve()
    sh = pd.Series(curve.shift(f.D, f.p, f.L, f.nb), index=f.index)
    sh = sh.where(np.isfinite(sh))
    first = f.groupby("date").apply(lambda g: g.index[0])
    idx = pd.DatetimeIndex(first.tolist())
    past = lambda s: pd.Series(s.rolling(S.LEVEL, min_periods=S.LEVEL // 2).mean().shift(1).reindex(idx).to_numpy(), index=first.index)  # noqa: E731
    day = pd.DataFrame({"err": sh.groupby(f.date).mean() - past(sh), "dnb": f.nb.groupby(f.date).mean() - past(f.nb),
                        "dU": f.U.groupby(f.date).mean() - past(f.U),
                        "on": f.on.groupby(f.date).mean() > 0.25, "period": per}).dropna()
    print("\n3. level error of the control (GW) on the change of nb and of U against the past week; more outages mean"
          " less supply and a higher shift, so a right outage term has a slope near +1 on dU (less when plant is idle)")
    for P_, x in (("trigger-on", day[(day.period == "FIT") & day.on]), ("trigger-off", day[(day.period == "FIT") & ~day.on])):
        for cols in (["dnb"], ["dnb", "dU"]):
            A = np.column_stack([np.ones(len(x))] + [x[c] for c in cols])
            c, *_ = np.linalg.lstsq(A, x.err, rcond=None)
            s2 = ((x.err - A @ c) ** 2).sum() / max(len(x) - A.shape[1], 1)
            se = np.sqrt(np.diag(s2 * np.linalg.inv(A.T @ A)))
            print(f"   {P_:11s} ({len(x):3d} d): a {c[0]:+.2f} ({se[0]:.2f})" + "".join(
                f", {n} {c[i + 1]:+.2f} ({se[i + 1]:.2f})" for i, n in enumerate(cols)))
        print(f"   {P_:11s} mean dU {x.dU.mean():+.2f} GW, sd {x.dU.std():.2f}")


if __name__ == "__main__":
    main()
