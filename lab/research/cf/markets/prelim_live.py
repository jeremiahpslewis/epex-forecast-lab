"""Preliminary MAE-consistent check on live days (scratch inputs; prints aggregates only).

alpha_D(blend) = median_h(F - A) of the team blend. Gate-available level corrections for D:
  lag1   alpha_{D-1}: D-1's forecast was issued at D-2 00:00 Berlin and D-1's DA cleared ~13:05 Berlin on D-2
         (Nord Pool updatedAt, 64 days), so it is known 11 h before D's gate.
  lag2   alpha_{D-2} (the one-day-later timestamp: as if D-1's DA were unknown at the gate)
  med3   median of the last three known alphas (D-1..D-3)
  half1  0.5 * alpha_{D-1}
Corrected forecast = F - c. Gain = MAE(corrected) - MAE(F) per day; mean over days with a 7-day block bootstrap.
"""
import os
import numpy as np
import pandas as pd

SP = os.environ.get("CF_SP", "/tmp/claude-0/s/820544288991/scratchpad/cf")


def block_boot(x, b=7, n=4000, seed=0):
    x = np.asarray(x, float); rng = np.random.default_rng(seed); T = len(x)
    if T == 0:
        return np.nan, np.nan
    k = int(np.ceil(T / b)); out = []
    for _ in range(n):
        st = rng.integers(0, T, k)
        idx = np.concatenate([(s + np.arange(b)) % T for s in st])[:T]
        out.append(x[idx].mean())
    return np.percentile(out, [2.5, 97.5])


def main():
    p = pd.read_parquet(f"{SP}/live_err.parquet")
    p["e"] = p["team_blend"] - p["actual"]
    days = sorted(p["day"].unique())
    alpha = p.groupby("day")["e"].median()
    dts = pd.to_datetime(pd.Series(days))
    al = pd.Series(alpha.values, index=dts)
    def lag(k):
        return al.reindex(al.index - pd.Timedelta(days=k)).values
    c = pd.DataFrame(index=al.index)
    c["lag1"] = lag(1); c["lag2"] = lag(2)
    c["med3"] = np.nanmedian(np.vstack([lag(1), lag(2), lag(3)]), axis=0)
    c["half1"] = 0.5 * c["lag1"]
    c["oracle"] = al.values
    res = {}
    for k in c:
        g = []
        for d, cv in zip(days, c[k].values):
            if np.isnan(cv):
                continue
            x = p[p.day == d]
            g.append((x.e - cv).abs().mean() - x.e.abs().mean())
        lo, hi = block_boot(g)
        res[k] = dict(n=len(g), gain=np.mean(g), lo=lo, hi=hi)
    print(pd.DataFrame(res).T.round(3).to_string())
    print("\nalpha_D vs lag1: spearman", round(pd.Series(al.values).corr(pd.Series(c.lag1.values), method="spearman"), 2),
          " mean alpha", round(al.mean(), 2), " share>0", round((al > 0).mean(), 2))


if __name__ == "__main__":
    main()
