"""Gate-available market features for delivery day D (midnight gate, D-1 00:00 Berlin). Scratch-only outputs.

Every feature is built from day-ahead prices of delivery days <= D-1 (SDAC results for D-1 published 13:01-13:37
Berlin on D-2, Nord Pool updatedAt 2026-10-22..12-24; documented lag: known by D-2 14:00 Berlin) and from our own
forecasts for days <= D (issued at their gates). `lag` shifts every price-derived input by extra days: lag=1 is the
one-day-later sensitivity (as if D-1's DA were unknown at the gate).

Daily features (one row per D):
  a1, a_med3, a_med7    blend's own daily median error on D-1 (and rolling medians over D-1..D-3 / D-7)
  lvl1                  mean DE-LU DA on D-1 (ct/kWh)
  dlvl                  mean DA(D-1) - mean DA(D-2)
  move                  mean F_D(blend) - mean DA(D-1): how far the forecast moves from yesterday's cleared level
  spr_<z>               mean DA_DE(D-1) - mean DA_z(D-1), neighbour spreads
  dspr_<z>              change of that spread D-1 vs D-2
  nordic                mean of NO2, SE4 on D-1 (hydro-side level)
  trend7                mean DA(D-1) - mean of the 7 daily means DA(D-8..D-2)   [pre-registered CF-MARKETS-001]
  wd_change             1 if D's day type (Mon-Fri / Sat / Sun-or-holiday) differs from D-1's
"""
import glob
import os

import numpy as np
import pandas as pd

SP = os.environ.get("CF_SP", "/tmp/claude-0/s/820544288991/scratchpad/cf")
NEIGH = ["AT", "BE", "CH", "CZ", "DK1", "DK2", "FR", "NL", "PL", "NO2", "SE4"]
BER = "Europe/Berlin"


def load_zone(z):
    parts = [pd.read_parquet(f) for f in sorted(glob.glob(f"{SP}/ec/price_{z}_*.parquet"))]
    parts = [x for x in parts if len(x)]
    if not parts:
        return None
    s = pd.concat(parts)["price"].sort_index()
    s = s[~s.index.duplicated(keep="last")] / 10.0
    return s


def daily_mean(s):
    loc = s.tz_convert(BER)
    return loc.groupby(loc.index.date).mean()


def day_type(d, holidays=()):
    d = pd.Timestamp(d)
    if d.date() in holidays or d.weekday() == 6:
        return 2
    return 1 if d.weekday() == 5 else 0


def build(alpha_blend: pd.Series, fmean_blend: pd.Series, lag=0, holidays=()):
    """alpha_blend, fmean_blend: indexed by delivery date (datetime.date). Returns daily feature frame."""
    de = daily_mean(load_zone("DE-LU"))
    dm = {z: daily_mean(s) for z in NEIGH if (s := load_zone(z)) is not None}
    days = sorted(set(alpha_blend.index) | set(fmean_blend.index))
    rows = {}
    a = alpha_blend
    for D in days:
        D = pd.Timestamp(D).date()
        k1 = D - pd.Timedelta(days=1 + lag); k2 = D - pd.Timedelta(days=2 + lag)
        r = {}
        r["a1"] = a.get(k1, np.nan)
        r["a_med3"] = np.nanmedian([a.get(D - pd.Timedelta(days=i + lag), np.nan) for i in (1, 2, 3)])
        r["a_med7"] = np.nanmedian([a.get(D - pd.Timedelta(days=i + lag), np.nan) for i in range(1, 8)])
        r["lvl1"] = de.get(k1, np.nan)
        r["dlvl"] = de.get(k1, np.nan) - de.get(k2, np.nan)
        r["move"] = fmean_blend.get(D, np.nan) - de.get(k1, np.nan)
        for z, m in dm.items():
            r[f"spr_{z}"] = de.get(k1, np.nan) - m.get(k1, np.nan)
            r[f"dspr_{z}"] = r[f"spr_{z}"] - (de.get(k2, np.nan) - m.get(k2, np.nan))
        prev7 = [de.get(D - pd.Timedelta(days=i + lag), np.nan) for i in range(2, 9)]
        r["trend7"] = de.get(k1, np.nan) - (np.mean(prev7) if not np.isnan(prev7).any() else np.nan)
        nd = [dm[z].get(k1, np.nan) for z in ("NO2", "SE4") if z in dm]
        r["nordic"] = np.nanmean(nd) if nd else np.nan
        r["wd_change"] = float(day_type(D, holidays) != day_type(D - pd.Timedelta(days=1), holidays))
        rows[D] = r
    return pd.DataFrame(rows).T.astype(float)


def build_shape(P, blend="champion.blend", lag=0):
    """Per-window shape surprise for D (gate-available): for each window w of decomp.WINDOWS,
         shp_w = (DA_{D-1-lag, w} - mean DA_{D-1-lag}) - (F_{D,w} - mean F_D)
    i.e. how far our forecast's intraday shape for D departs from the last cleared shape. Columns shp_<w>."""
    sys_path_decomp()
    import decomp as C
    de = load_zone("DE-LU").tz_convert(BER)
    dl = pd.DataFrame({"p": de.values, "d": de.index.date, "h": de.index.hour + de.index.minute / 60})
    dl["w"] = C.window_of(dl["h"]).values
    da_w = dl.groupby(["d", "w"])["p"].mean().unstack() .sub(dl.groupby("d")["p"].mean(), axis=0)
    f = P[blend]; w = C.window_of(P["hour_local"])
    fw = pd.DataFrame({"f": f.values, "w": w.values, "d": P.index.get_level_values(0)})
    f_w = fw.groupby(["d", "w"])["f"].mean().unstack().sub(fw.groupby("d")["f"].mean(), axis=0)
    out = {}
    for D in f_w.index:
        k = D - pd.Timedelta(days=1 + lag)
        if k in da_w.index:
            out[D] = (da_w.loc[k] - f_w.loc[D]).add_prefix("shp_")
    return pd.DataFrame(out).T.astype(float)


def sys_path_decomp():
    import sys
    p = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "decomp"))
    if p not in sys.path:
        sys.path.insert(0, p)
