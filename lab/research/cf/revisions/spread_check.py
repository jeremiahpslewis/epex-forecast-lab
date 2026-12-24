"""matchedifs ICON-IFS wind spread features: ICON regime vs IFS-only regime (research only; daily aggregates).

In the IFS-only regime the store's 120 m wind is IFS 100 m x (1.2)^(1/7) (s3_weather.stored_vars), so the served
spread is 0.0264 x IFS w100. Here: spreads from the A/B arms' grid vintages (k = lead day), ICON side = icon/native
arm w120, IFS side = ifs arm w120 / 1.2**(1/7) (= IFS w100).
Usage: python spread_check.py LAB_SP PANEL89 MANIFEST89"""
import sys
import numpy as np
import pandas as pd
sys.path.insert(0, ".")
from predictor.model.priceregion import PriceRegionName  # noqa: E402

SP, PAN, MAN = sys.argv[1:4]
reg = PriceRegionName.DE.to_region()
lats = np.array(reg.generation_latitudes + reg.generation_offshore_latitudes)
n = len(lats); ons = np.arange(n) < len(reg.generation_latitudes); north = ons & (lats >= 52.0)
F = 1.2 ** (1 / 7)


def spreads(icon_dir, ifs_dir, k):
    a = pd.read_parquet(f"{SP}/{icon_dir}/grid_prev.parquet"); b = pd.read_parquet(f"{SP}/{ifs_dir}/grid_prev.parquet")
    ix = a.index.intersection(b.index)
    I = np.column_stack([a.loc[ix, f"w120_{i}_d{k}"] for i in range(n)])
    S = np.column_stack([b.loc[ix, f"w120_{i}_d{k}"] for i in range(n)]) / F
    d = I - S
    out = pd.DataFrame({"spread_onshore": d[:, ons].mean(1), "spread_north": d[:, north].mean(1),
                        "spread_offshore": d[:, ~ons].mean(1), "absdiff_onshore": np.abs(d[:, ons]).mean(1),
                        "served_ifsonly_onshore": (S * (F - 1))[:, ons].mean(1),
                        "served_ifsonly_absdiff": np.abs(S * (F - 1))[:, ons].mean(1)}, index=ix)
    return out


def q(s):
    return " ".join(f"{p}:{np.nanpercentile(s, p):+.2f}" for p in (5, 25, 50, 75, 95))


for lab, (i_dir, s_dir) in {"Nov ICON (regular) vs IFS": ("arm_icon", "arm_ifs"),
                            "Dec native ICON vs IFS": ("darm_native", "darm_ifs")}.items():
    for k in (2, 1):
        s = spreads(i_dir, s_dir, k)
        print(f"\n{lab}, d{k}, hourly {s.index.min():%m-%d}..{s.index.max():%m-%d} (n={len(s)})")
        for c in s.columns:
            print(f"  {c:24s} {q(s[c])}")
        if lab.startswith("Dec") and k == 2:
            dec = s
        if lab.startswith("Nov") and k == 2:
            nov = s

# fraction of December served hours inside the Nov ICON-regime 5-95 % range
for c, cs in (("spread_onshore", "served_ifsonly_onshore"), ("absdiff_onshore", "served_ifsonly_absdiff")):
    lo, hi = np.nanpercentile(nov[c], [5, 95])
    v = dec[cs]
    print(f"\nserved Dec {c}: share of hours within Nov 5-95% [{lo:+.2f},{hi:+.2f}]: {((v >= lo) & (v <= hi)).mean():.2f};"
          f" below 5%: {(v < lo).mean():.2f}")

# day by day: matchedifs - matched MAE gap vs what the spread would have been (|native - IFS|)
P = pd.read_parquet(PAN); g = P.groupby(level=0)
gap = g.apply(lambda x: (x["matchedifs.blend"] - x["actual"]).abs().mean() - (x["matched.blend"] - x["actual"]).abs().mean())
gap.index = pd.to_datetime(gap.index)
dd = dec.copy(); dd.index = dd.index.tz_convert("Europe/Berlin").normalize().tz_localize(None)
day = dd.groupby(level=0).mean()
J = pd.concat([gap.rename("gap"), day[["absdiff_onshore", "spread_onshore"]]], axis=1, join="inner")
J["miss"] = J.absdiff_onshore - dd.groupby(level=0)["served_ifsonly_absdiff"].mean().reindex(J.index)
print("\nDec days (IFS regime), gap vs lost spread:")
print(J.round(3).to_string())
print("corr(gap, absdiff lost) = %.2f, corr(gap, |spread_onshore|) = %.2f, n=%d" %
      (J.gap.corr(J.miss), J.gap.corr(J.spread_onshore.abs()), len(J)))
