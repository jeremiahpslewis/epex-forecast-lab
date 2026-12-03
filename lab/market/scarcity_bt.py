"""
Backtest of three changes to the top of the market model's curves (docs/results/P/SCARCITY_CURVES.md):

  1. imports level off: lo + (hi - lo) * Phi((p/L - c) / w) - step(p), where the ceiling hi = h0 + h1 * nb falls when the
     neighbours' published residual loads are high (nb = marketmodel.neighbour_imports, GW);
  2. gas plant: the share that responds to the price is refitted to the observed gas output (capacity stays 33 GW);
  3. demand answers the price above a threshold: E * Phi((p/L - k) / s) GW less demand.

Protocol (fixed before any held-out day was scored):
  * data: $LAB_SP/out/star_data.parquet (quarter hours to 2026-11-08 local), plus the extension frame from
    scarcity_ext.py when it exists (2026-11-09 .. 2026-12-03, same columns);
  * slim inputs as marketroute.py: demand = published residual load - 8 GW, carbon 75 EUR/t, gas lagged 192 quarter
    hours, prices EUR/MWh; L = marketmodel.cost_index;
  * FIT = local dates 2024-03-01 .. 2025-11-30: all parameters (1: least squares of the import block on net imports;
    2: least squares of the gas block on gas output; both weighted to give each 0.25-wide bin of p/L equal weight, so
    that the few scarcity hours count as much as the many ordinary ones; 3: grid over E, k, s by FIT MAE of the forecast below);
  * HELD = 2025-12-01 .. 2026-11-08 (and the extension, reported apart): scored once per variant;
  * forecast of day D (the core forecast of marketroute.py, without Timestral): supply shift level = mean shift of the
    672 quarter hours before D (prices of D-1 are known before the gate of D-1), cleared with D's published residual
    load. The residual load is the published one for every variant, so the comparison isolates the curves;
  * score: MAE in ct/kWh over D's quarter hours; per variant: mean daily MAE, by month, on tight quarter hours
    (actual p/L > 2) and on the 10 HELD days with the highest mean price; paired difference to the control with a
    95% interval over 7-day blocks.
usage: python lab/market/scarcity_bt.py   (seconds; writes $LAB_SP/scarcity/*.parquet and prints the tables)
"""
import os
import sys

import numpy as np
import pandas as pd
from scipy.optimize import least_squares
from scipy.special import ndtr

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
from predictor.model import marketmodel as MM  # noqa: E402

SP = os.path.realpath(os.environ.get("LAB_SP", os.path.join(REPO, "scratch")))
OUT = f"{SP}/scarcity"
P = MM.PARAMETERS
CARBON, OTHER, GAS_LAG, LEVEL = 75.0, 8.0, 192, 672
PMIN, PMAX = -500.0, 4000.0
FIT = ("2024-03-01", "2025-11-30")
HELD = ("2025-12-01", "2026-11-08")
NB = ["rl_fr", "rl_nl", "rl_be", "rl_at", "rl_pl", "rl_cz", "rl_ch", "rl_dk"]


def load() -> pd.DataFrame:
    S = pd.read_parquet(f"{SP}/out/star_data.parquet")
    S = S[S.index < pd.Timestamp("2026-11-08 23:00", tz="UTC")]
    ext = f"{OUT}/ext.parquet"
    if os.path.exists(ext):
        E = pd.read_parquet(ext)
        S = pd.concat([S, E[E.index > S.index.max()]])
    f = pd.DataFrame(index=S.index)
    f["p"] = S.p_de.astype(float)
    f["D"] = S.rl_de.astype(float) - OTHER
    gas = S.gas.astype(float).ffill()
    f["gas"] = gas.shift(GAS_LAG).fillna(gas.dropna().iloc[0]).to_numpy()
    f["L"] = MM.cost_index(f.gas.to_numpy(), CARBON)
    f["x"] = S.x_sum.astype(float)
    f["g_gas"] = S.g_de_gas.astype(float)
    f["nb"] = MM.neighbour_imports(S[NB].astype(float).to_numpy())
    loc = f.index.tz_convert("Europe/Berlin")
    f["date"] = loc.tz_localize(None).normalize()
    f["month"] = loc.month
    f["period"] = np.where((f.date >= FIT[0]) & (f.date <= FIT[1]), "FIT",
                           np.where((f.date >= HELD[0]) & (f.date <= HELD[1]), "HELD",
                                    np.where(f.date > HELD[1], "EXT", "")))
    return f


# ---------------------------------------------------------------- blocks
def step(p):
    return P["import_step"] * (1.0 - ndtr((np.asarray(p, float) - P["import_step_price"]) / P["import_step_width"]))


def fuel_block(fuel, p, L, responsive=None, mustrun=None, width=None):
    cost = {"lignite": P["lignite_cost"] + CARBON, "coal": P["coal_cost"] + MM.COAL_CARBON * CARBON,
            "gas": P["gas_cost_factor"] * L}[fuel]
    m = P[f"{fuel}_mustrun"] if mustrun is None else mustrun
    r = P[f"{fuel}_responsive"] if responsive is None else responsive
    w = P[f"{fuel}_width"] if width is None else width
    return MM.CAPACITY[fuel] * (m + (1 - m) * r * ndtr((np.asarray(p, float) / cost - 1.0) / w))


def storage(p, L):
    return P["storage_range"] * (2.0 * ndtr((np.asarray(p, float) / L - P["storage_centre"]) / P["storage_width"]) - 1.0)


def imports_control(p, L, nb=0.0, th=None):
    return P["import_level"] + P["import_slope"] * (np.asarray(p, float) / L - 1.0) - step(p)


def imports_bounded(p, L, nb, th):
    lo, h0, h1, c, w = th
    hi = h0 + h1 * nb
    return lo + (hi - lo) * ndtr((np.asarray(p, float) / L - c) / w) - step(p)


def imports_tapered(p, L, nb, th):
    """the control's import line up to p/L = r0, above it bending smoothly (same slope at r0) towards a ceiling cap"""
    r0, h0, h1 = th
    r = np.asarray(p, float) / L
    lin = P["import_level"] + P["import_slope"] * (r - 1.0)
    x0 = P["import_level"] + P["import_slope"] * (r0 - 1.0)
    cap = np.maximum(h0 + h1 * np.asarray(nb, float), x0 + 0.5)
    room = cap - x0
    top = x0 + room * (1.0 - np.exp(-P["import_slope"] * np.maximum(r - r0, 0.0) / room))
    return np.where(r <= r0, lin, top) - step(p)


def stopped(p):
    p = np.asarray(p, float)
    return P["stops_below_zero"] * ((p < -MM.ZERO_BAND) + 0.5 * (np.abs(p) <= MM.ZERO_BAND))


class Curve:
    """Supply (GW) and price-dependent demand reduction (GW) of one variant."""

    def __init__(self, bounded=None, gas=None, demand=None, tapered=None):
        self.bounded, self.gas, self.demand, self.tapered = bounded, gas, demand, tapered

    def supply(self, p, L, nb):
        tot = fuel_block("lignite", p, L) + fuel_block("coal", p, L)
        tot = tot + (fuel_block("gas", p, L, *self.gas) if self.gas is not None else fuel_block("gas", p, L))
        if self.tapered is not None:
            imp = imports_tapered(p, L, nb, self.tapered)
        elif self.bounded is not None:
            imp = imports_bounded(p, L, nb, self.bounded)
        else:
            imp = imports_control(p, L)
        return tot + imp + storage(p, L) + P["unmeasured"]

    def response(self, p, L):
        if self.demand is None:
            return 0.0
        if self.demand[0] == "linear":                   # open-ended: b GW less demand per unit of p/L above k
            _, b, k = self.demand
            return b * np.maximum(np.asarray(p, float) / L - k, 0.0)
        E, k, s = self.demand
        return E * ndtr((np.asarray(p, float) / L - k) / s)

    def shift(self, D, p, L, nb):
        """GW of supply more than the curves say at the observed price (demand net of its response)"""
        return (np.asarray(D, float) - self.response(p, L)) - (self.supply(p, L, nb) - stopped(p))

    def clear(self, D, L, nb, extra):
        D = np.asarray(D, float)
        L = np.broadcast_to(np.asarray(L, float), D.shape)
        nb = np.broadcast_to(np.asarray(nb, float), D.shape)
        extra = np.broadcast_to(np.asarray(extra, float), D.shape)
        K, zb = P["stops_below_zero"], MM.ZERO_BAND

        def ex(p, s):
            return self.supply(p, L, nb) + extra - s - (D - self.response(p, L))
        above = ex(np.full(D.shape, zb), 0.0) < 0
        below = ex(np.full(D.shape, -zb), K) > 0
        low, high = np.where(above, zb, PMIN), np.where(above, PMAX, -zb)
        st = np.where(below, K, 0.0)
        for _ in range(60):
            mid = 0.5 * (low + high)
            short = ex(mid, st) < 0
            low, high = np.where(short, mid, low), np.where(short, high, mid)
        return np.where(above | below, 0.5 * (low + high), 0.0)


def check_control(f):
    """The rebuilt control equals predictor.model.marketmodel"""
    g = f.dropna(subset=["p", "D"]).sample(4000, random_state=0)
    c = Curve()
    d1 = np.abs(c.supply(g.p, g.L, 0.0) - MM.supply(g.p, g.gas, CARBON)).max()
    lvl = np.random.default_rng(0).normal(0, 4, len(g))
    a, b = c.clear(g.D, g.L, 0.0, lvl), MM.clearing_price(g.D, g.gas, CARBON, shift=lvl)
    ok = (b > PMIN) & (b < PMAX)
    return d1, np.abs(a - b)[ok].max()


# ---------------------------------------------------------------- fits on FIT
def bin_weights(g):
    """equal weight per 0.25-wide bin of p/L (so that the few scarcity hours count as much as the many ordinary ones)"""
    b = np.floor(np.clip(g.p / g.L, -1, 6) / 0.25)
    return np.sqrt(1.0 / b.map(b.value_counts()))


def fit_imports(f):
    g = f[(f.period == "FIT")].dropna(subset=["p", "x", "nb"])
    wt = bin_weights(g)
    r = lambda th: (imports_bounded(g.p, g.L, g.nb, th) - g.x) * wt  # noqa: E731
    sol = least_squares(r, x0=[-8.0, 14.0, 1.0, 1.0, 0.5], bounds=([-25, 0, -5, 0, 0.05], [10, 40, 5, 5, 5]))
    hi = g.p / g.L > 2
    fitted = imports_bounded(g.p, g.L, g.nb, sol.x)
    return sol.x, (np.abs(fitted - g.x).mean(), np.abs(fitted - g.x)[hi].mean()), \
        (np.abs(imports_control(g.p, g.L) - g.x).mean(), np.abs(imports_control(g.p, g.L) - g.x)[hi].mean())


def fit_ceiling(f, r0):
    """ceiling h0 + h1*nb of the tapered import block: least squares on FIT quarter hours with p/L > r0 + 1"""
    g = f[(f.period == "FIT") & (f.p / f.L > r0 + 1.0)].dropna(subset=["x", "nb"])
    A = np.vstack([np.ones(len(g)), g.nb.to_numpy()]).T
    h, *_ = np.linalg.lstsq(A, g.x.to_numpy(), rcond=None)
    return float(h[0]), float(h[1]), len(g)


def fit_gas(f):
    g = f[(f.period == "FIT")].dropna(subset=["p", "g_gas"])
    wt = bin_weights(g)
    r = lambda th: (fuel_block("gas", g.p, g.L, *th) - g.g_gas) * wt  # noqa: E731
    sol = least_squares(r, x0=[P["gas_responsive"], P["gas_mustrun"], P["gas_width"]], bounds=([0, 0, 0.05], [1, 0.5, 3]))
    hi = g.p / g.L > 2
    fitted, ctrl = fuel_block("gas", g.p, g.L, *sol.x), fuel_block("gas", g.p, g.L)
    return sol.x, (np.abs(fitted - g.g_gas).mean(), np.abs(fitted - g.g_gas)[hi].mean()), \
        (np.abs(ctrl - g.g_gas).mean(), np.abs(ctrl - g.g_gas)[hi].mean())


# ---------------------------------------------------------------- forecast and score
def forecast(f, curve, periods=("FIT", "HELD", "EXT")):
    """Core forecast per day: level = mean shift of the LEVEL quarter hours before the day, cleared with the day's demand"""
    sh = pd.Series(curve.shift(f.D, f.p, f.L, f.nb), index=f.index)
    sh = sh.where(np.isfinite(sh))
    level = sh.rolling(LEVEL, min_periods=LEVEL // 2).mean()
    first = f.groupby("date").apply(lambda g: g.index[0])                 # first quarter hour of each local day
    day_level = level.shift(1).reindex(pd.DatetimeIndex(first.tolist()))   # mean up to the quarter hour before the day
    lvl = pd.Series(day_level.to_numpy(), index=first.index).reindex(f.date).to_numpy()
    keep = f.period.isin(periods).to_numpy() & np.isfinite(lvl) & f.D.notna().to_numpy() & f.p.notna().to_numpy()
    pr = np.full(len(f), np.nan)
    pr[keep] = curve.clear(f.D.to_numpy()[keep], f.L.to_numpy()[keep], f.nb.fillna(0).to_numpy()[keep], lvl[keep])
    return pd.Series(pr, index=f.index)


def daily_mae(f, pred):
    e = ((pred - f.p).abs() / 10).rename("ae")
    return pd.DataFrame({"ae": e, "date": f.date}).dropna().groupby("date").ae.mean()


def block_ci(d):
    """mean and 95% interval of a daily difference over 7-day block means"""
    # point estimate: the plain mean of the daily differences. Until 2026-12-03 (evening) it was the mean of the block
    # means, which over-weights a short last block (EXT: 24 days = 3 x 7 + 3, so 2026-12-03 counted about twice).
    # Half-width: standard error of the block means, as before.
    d = d.dropna()
    b = d.groupby(np.arange(len(d)) // 7).mean()
    m, s = d.mean(), b.std(ddof=1) / np.sqrt(len(b))
    return m, m - 1.96 * s, m + 1.96 * s


def main():
    os.makedirs(OUT, exist_ok=True)
    f = load()
    print("rows", len(f), "periods", f.period.value_counts().to_dict())
    print("control rebuilt vs marketmodel: max |supply| diff %.2e, max |clear| diff %.2e" % check_control(f))

    th_imp, mae_imp, ctrl_imp = fit_imports(f)
    print(f"1 imports (FIT): lo {th_imp[0]:.2f}, ceiling {th_imp[1]:.2f} + {th_imp[2]:.2f}*nb GW, centre {th_imp[3]:.2f}, width {th_imp[4]:.2f}; "
          f"MAE of net imports {mae_imp[0]:.2f} GW (p/L>2: {mae_imp[1]:.2f}) vs control {ctrl_imp[0]:.2f} ({ctrl_imp[1]:.2f})")
    th_gas, mae_gas, ctrl_gas = fit_gas(f)
    print(f"2 gas (FIT): responsive {th_gas[0]:.3f} (was {P['gas_responsive']:.3f}), mustrun {th_gas[1]:.3f} (was {P['gas_mustrun']:.3f}), "
          f"width {th_gas[2]:.3f} (was {P['gas_width']:.3f}); max output {MM.CAPACITY['gas'] * (th_gas[1] + (1 - th_gas[1]) * th_gas[0]):.1f} GW "
          f"(was {MM.CAPACITY['gas'] * (P['gas_mustrun'] + (1 - P['gas_mustrun']) * P['gas_responsive']):.1f}); MAE {mae_gas[0]:.2f} GW (p/L>2: {mae_gas[1]:.2f}) vs control {ctrl_gas[0]:.2f} ({ctrl_gas[1]:.2f})")

    # 3: grid on FIT days only
    base = Curve(bounded=th_imp, gas=th_gas)
    fit_days = f.period == "FIT"
    best = None
    for E in (2.0, 4.0, 8.0):
        for k in (1.5, 2.0, 3.0):
            for s in (0.3, 1.0):
                c = Curve(bounded=th_imp, gas=th_gas, demand=(E, k, s))
                m = daily_mae(f[fit_days], forecast(f, c, periods=("FIT",))[fit_days]).mean()
                if best is None or m < best[0]:
                    best = (m, (E, k, s))
    m12 = daily_mae(f[fit_days], forecast(f, base, periods=("FIT",))[fit_days]).mean()
    print(f"3 demand response (FIT grid): E {best[1][0]} GW, threshold {best[1][1]} x cost index, width {best[1][2]}; FIT MAE {best[0]:.3f} vs 1+2 {m12:.3f}")

    # round 2 (after round 1 failed on FIT: a bounded import block over the whole range steepens the ordinary range):
    # the control's import line up to r0, bending towards a ceiling above it, plus open-ended demand response;
    # chosen by FIT MAE over r0 in (1.5, 2, 2.5), b in (4, 8, 16) GW per unit of p/L, k in (2, 3)
    best2 = None
    for r0 in (1.5, 2.0, 2.5):
        h0, h1, _ = fit_ceiling(f, r0)
        for b in (4.0, 8.0, 16.0):
            for k in (2.0, 3.0):
                c = Curve(tapered=(r0, h0, h1), demand=("linear", b, k))
                m = daily_mae(f[fit_days], forecast(f, c, periods=("FIT",))[fit_days]).mean()
                if best2 is None or m < best2[0]:
                    best2 = (m, (r0, h0, h1), (b, k))
    print(f"round 2 (FIT grid): taper from p/L {best2[1][0]}, ceiling {best2[1][1]:.2f} + {best2[1][2]:.2f}*nb GW; "
          f"demand response {best2[2][0]} GW per unit of p/L above {best2[2][1]}; FIT MAE {best2[0]:.3f}")
    variants = {
        "control": Curve(),
        "taper+DR (round 2)": Curve(tapered=best2[1], demand=("linear",) + best2[2]),
        "taper only": Curve(tapered=best2[1]),
        "1 imports": Curve(bounded=th_imp),
        "2 gas": Curve(gas=th_gas),
        "1+2": base,
        "1+2+3": Curve(bounded=th_imp, gas=th_gas, demand=best[1]),
    }
    preds = {k: forecast(f, c) for k, c in variants.items()}
    pd.DataFrame(preds).to_parquet(f"{OUT}/preds.parquet")
    pd.Series({"imports": list(th_imp), "gas": list(th_gas), "demand": list(best[1]), "taper": list(best2[1]), "dr": list(best2[2])}).to_json(f"{OUT}/params.json")

    act = f.p
    tight = (f.p / f.L > 2)
    for per in ("FIT", "HELD", "EXT"):
        sel = f.period == per
        if not sel.any():
            continue
        dm = {k: daily_mae(f[sel], v[sel]) for k, v in preds.items()}
        top = f[sel].groupby("date").p.mean().nlargest(10).index
        print(f"\n{per}: {len(dm['control'])} days; tight quarter hours {int((sel & tight).sum())}")
        print("| variant | MAE | vs control [95%] | tight q.h. MAE | top-10 price days MAE |")
        for k, d in dm.items():
            diff = (d - dm["control"]) if k != "control" else None
            ci = "" if diff is None else "%+.3f [%+.3f, %+.3f]" % block_ci(diff)
            tq = ((preds[k] - act).abs()[sel & tight] / 10).mean()
            print(f"| {k} | {d.mean():.3f} | {ci} | {tq:.2f} | {d.reindex(top).mean():.2f} |")
        if per == "HELD":
            mon = pd.DataFrame({k: d for k, d in dm.items()})
            print(mon.groupby(mon.index.to_period("M")).mean().round(3).to_string())
    for day in ("2024-12-12", "2026-12-03"):
        sel = f.date == pd.Timestamp(day)
        if sel.any():
            print(f"\n{day}: actual mean {act[sel].mean() / 10:.1f} ct/kWh, max {act[sel].max() / 10:.1f}; " + "; ".join(
                f"{k} mean {preds[k][sel].mean() / 10:.1f} max {preds[k][sel].max() / 10:.1f} MAE {((preds[k] - act).abs()[sel] / 10).mean():.2f}"
                for k in preds))


if __name__ == "__main__":
    main()
