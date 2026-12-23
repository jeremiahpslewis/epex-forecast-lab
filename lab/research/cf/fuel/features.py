"""CF-FUEL: gate-available fuel and carbon features per delivery day D (midnight gate, D-1 00:00 Europe/Berlin).

Timestamp rules (see docs/research/cf/FUEL.md for the evidence):
  gas, conservative ('cons'): FINAL THE value of gas day D-3 (ended D-2 06:00 local; its final was seen published by
      19:10 local the day after a gas day ends in the probe of 2026-12-23, i.e. ~13 h after the gas day; to be checked
      by the forward probe). Lag variant 'lag1': gas day D-4.
  gas, as used by the members ('used'): THE gas day D-1 as at the gate is a PRELIMINARY value; history keeps only the
      final, so 'used' is proxied by the final of D-1 (look-ahead: preliminary was 0.1-0.6 EUR/MWh above final on the
      five live days that can be checked). Used only for the 'gap' diagnostic, never as a predictor.
  EUA: last EEX primary auction that closed (11:00 local) on day D-2 or earlier (results are out within the hour;
      13 h margin before the gate). Lag variant: D-3 or earlier. Auction prices are not revised.
Windows: 7 and 28 days, and 540 days (the members' training window) ending at the feature's own date.
"""
import os

import numpy as np
import pandas as pd

SCRATCH = os.environ.get("CF_SCRATCH", "/tmp/claude-0/s/771386932688/scratchpad")
TZ = "Europe/Berlin"
CCGT_GAS, CCGT_CO2 = 1.85, 0.37     # the market route's cost index (marketmodel.cost_index)
COAL_CO2 = 0.85 * 0.37 / 0.37       # not used for a coal price (none reachable); kept for a dark-spread variant
FROZEN_CO2 = 75.0                   # marketroute.CARBON_PRICE


def load_series():
    g = pd.read_parquet(f"{SCRATCH}/fuel/the_final.parquet")["the_final"]
    g.index = g.index.tz_localize(None).normalize()          # gas day start date
    g = g.asfreq("D").ffill()
    eua = pd.read_parquet(f"{SCRATCH}/fuel/eua_auctions.parquet")
    eua = eua[eua.status.astype(str).str.lower().str.startswith("success")]
    # one value per calendar day: the volume-weighted mean of that day's auctions (normally one)
    eua["d"] = eua.close_local.dt.normalize()
    e = eua.groupby("d").apply(lambda x: np.average(x.price, weights=x.volume), include_groups=False)
    e = e.asfreq("D").ffill()                                  # carry the last auction over weekends and breaks
    return g, e


def features(days, lag=0):
    g, e = load_series()
    out = []
    for D in pd.to_datetime(days):
        gd = D - pd.Timedelta(days=3 + lag)                    # newest gas day with a final at the gate
        ed = D - pd.Timedelta(days=2 + lag)                    # newest auction day before the gate
        gw, ew = g.loc[:gd], e.loc[:ed]
        r = {"day": D.strftime("%Y-%m-%d"), "gas": gw.iloc[-1], "eua": ew.iloc[-1]}
        for n in (7, 28, 540):
            r[f"dgas{n}"] = gw.iloc[-1] - gw.iloc[-n:].mean()
            r[f"deua{n}"] = ew.iloc[-1] - ew.iloc[-n:].mean()
        srmc = CCGT_GAS * gw + CCGT_CO2 * ew.reindex(gw.index).ffill()
        for n in (7, 28, 540):
            r[f"dsrmc{n}"] = srmc.iloc[-1] - srmc.iloc[-n:].mean()
        r["srmc"] = srmc.iloc[-1]
        r["co2gap"] = CCGT_CO2 * (ew.iloc[-1] - FROZEN_CO2)    # market route's cost-index error from frozen carbon
        # the trees carry no carbon: their gas-relative half learns price/gas, so it implicitly assumes the training
        # window's mean EUA/gas ratio. Gap in EUR/MWh of CCGT cost between the actual and the implied carbon cost.
        ratio = (ew.reindex(gw.index).ffill() / gw).iloc[-540:].mean()
        r["co2ratio_gap"] = CCGT_CO2 * (ew.iloc[-1] - gw.iloc[-1] * ratio)
        # how far gas sits outside the training window's range (tree models cannot extrapolate), EUR/MWh
        lo, hi = gw.iloc[-540:-1].min(), gw.iloc[-540:-1].max()
        r["gas_out_of_range"] = max(gw.iloc[-1] - hi, 0) + min(gw.iloc[-1] - lo, 0)
        # oracle diagnostics (NOT gate-available): gas day D and D-1 finals
        r["oracle_gas_D_minus_used"] = g.get(D, np.nan) - g.get(D - pd.Timedelta(days=1), np.nan)
        r["oracle_gas_D_minus_cons"] = g.get(D, np.nan) - gw.iloc[-1]
        out.append(r)
    return pd.DataFrame(out).set_index("day")
