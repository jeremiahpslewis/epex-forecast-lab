"""Preliminary (live days): daily common level alpha_d of the blend and members vs residual-load errors.

alpha_d (blend) = median over QH of (champion_blend - price), the MAE-optimal constant shift for that day.
RL errors (GW, daily mean, forecast - TSO day-ahead) of the champion's trees RL and its load / wind / solar boosters:
  * same day D  -> ORACLE only (TSO figures for D are published on the morning of D-1, after the gate);
  * day D-1 (from D-1's own issued file) -> gate-available when D-1's TSO figures were published by the gate
    (docs/live/tso_pubtime.csv; usually, not always).
Outputs only daily aggregates (no prices) to stdout and $CFR_SP/live_alpha.csv (scratch).
"""
import os
import numpy as np, pandas as pd
import statsmodels.formula.api as smf

SP = os.environ.get("CFR_SP", "/tmp/claude-0/s/375805837647/scratchpad/cfr")
MEMBERS = ["champion_blend", "champion_trees", "champion_timestral", "champion_market", "matched_blend",
           "matchedifs_blend", "app_blend", "upstream_blend"]


def daily(p):
    rows = []
    for D, g in p.groupby("day"):
        if g.price.notna().sum() < 90 or g.champion_blend.isna().all():
            continue
        r = {"day": D}
        for m in MEMBERS:
            if m in g and g[m].notna().sum() > 90:
                e = g[m] - g.price
                r[f"alpha_{m}"] = float(np.median(e))
                r[f"mae_{m}"] = float(e.abs().mean())
                r[f"mae_after_{m}"] = float((e - np.median(e)).abs().mean())
        if g.tso_rl_GW.notna().sum() > 90:
            r["rl_err"] = float((g.champion_rl_trees_GW - g.tso_rl_GW).mean())
            r["load_err"] = float((g.champion_rl_base_tso_load_GW - g.tso_load_GW).mean())
            r["wind_err"] = float((g.champion_rl_base_tso_wind_GW - g.tso_wind_GW).mean())
            r["solar_err"] = float((g.champion_rl_base_tso_solar_GW - g.tso_solar_GW).mean())
            r["rl_err_matched"] = float((g.matched_rl_trees_GW - g.tso_rl_GW).mean()) if "matched_rl_trees_GW" in g else np.nan
            r["tso_rl"] = float(g.tso_rl_GW.mean())
        rows.append(r)
    d = pd.DataFrame(rows).set_index("day")
    d.index = pd.to_datetime(d.index)
    for c in ("rl_err", "load_err", "wind_err", "solar_err", "alpha_champion_blend"):
        if c in d:
            lag = d[c].copy(); lag.index = lag.index + pd.Timedelta(days=1)
            d[f"lag_{c}"] = lag.reindex(d.index)
    return d


def main():
    p = pd.read_parquet(f"{SP}/live_panel.parquet")
    d = daily(p)
    d.to_csv(f"{SP}/live_alpha.csv")
    cols = ["alpha_champion_blend", "mae_champion_blend", "mae_after_champion_blend", "alpha_champion_trees",
            "alpha_matched_blend", "rl_err", "load_err", "wind_err", "solar_err", "lag_rl_err"]
    print(d[[c for c in cols if c in d]].round(2).to_string())
    x = d.dropna(subset=["alpha_champion_blend", "rl_err"])
    print("\nn days with RL", len(x))
    for f in ["alpha_champion_blend ~ rl_err", "alpha_champion_blend ~ load_err + wind_err + solar_err",
              "alpha_champion_blend ~ lag_rl_err", "alpha_champion_blend ~ lag_alpha_champion_blend"]:
        y = d.dropna(subset=[t.strip() for t in f.replace("~", "+").split("+")])
        if len(y) < 6:
            continue
        r = smf.quantreg(f, y).fit(q=0.5)
        print(f, "n", len(y), r.params.round(3).to_dict())


if __name__ == "__main__":
    main()
