"""CF-FUEL: fetch gate-relevant fuel and carbon series into scratch (never into the repositories).

Sources (reachability checked 2026-12-23 from the cloud session):
  - THE gas, api.tradinghub.eu (the app's own source, predictor/model/gaspricestore.py):
      PricesEnergyImbalance            final VTP daily average per gas day (history; values are FINAL, i.e. revised)
      PricesEnergyImbalancePreliminary  yesterday / today / tomorrow preliminary EEX gas day index (now only)
    Each call to --probe appends the preliminary and the newest final values with the fetch time to
    SCRATCH/fuel/the_probe.jsonl: a forward record of first-published values and of when finals appear.
  - EUA, EEX primary-market auction reports, public.eex-group.com, one xlsx per year. One row per auction with the
    auction close time to the millisecond (about 11:00 CET); auction clearing prices are never revised.
    The EEX licence for redistribution is unclear, so the values stay in scratch.

Usage: python -m lab.research.cf.fuel.fetch_fuel [--probe] [--start 2023-01-01]
"""
import argparse
import json
import os
import urllib.request
from datetime import datetime, timezone

import pandas as pd

from predictor.model.gaspricestore import THE_API_URL, THE_USER_AGENT, parse_imbalance_prices, parse_preliminary_prices

SCRATCH = os.environ.get("CF_SCRATCH", "/tmp/claude-0/s/771386932688/scratchpad")
OUT = f"{SCRATCH}/fuel"
EUA_URL = "https://public.eex-group.com/eex/eua-auction-report/emission-spot-primary-market-auction-report-{y}-data.xlsx"


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": THE_USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def the_final(start: str, end: str) -> pd.Series:
    xml = _get(f"{THE_API_URL}/PricesEnergyImbalance?startDate={start}&endDate={end}")
    return parse_imbalance_prices(xml)


def the_preliminary() -> pd.Series:
    return parse_preliminary_prices(_get(f"{THE_API_URL}/PricesEnergyImbalancePreliminary"))


def eua_year(y: int) -> pd.DataFrame:
    path = f"{OUT}/raw/eua_{y}.xlsx"
    with open(path, "wb") as f:
        f.write(_get(EUA_URL.format(y=y)))
    raw = pd.read_excel(path, header=None)
    hdr = next(i for i in range(15) if (raw.iloc[i] == "Auction Price €/tCO2").any())
    df = pd.read_excel(path, header=hdr)
    df = df.loc[:, ~df.columns.astype(str).str.startswith("Unnamed")]
    df = df.rename(columns={"Date": "date", "Time": "time", "Auction Name": "name", "Status": "status",
                            "Auction Price €/tCO2": "price", "Auction Volume tCO2": "volume", "Cover Ratio": "cover"})
    df = df[["date", "time", "name", "status", "price", "volume", "cover"]].dropna(subset=["price"])
    # close time is local (Europe/Berlin) per EEX; keep the date and time as given
    df["close_local"] = pd.to_datetime(df["date"].astype(str).str[:10] + " " + df["time"].astype(str).str[-15:-7], errors="coerce")
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2023-01-01")
    ap.add_argument("--probe", action="store_true", help="only append a forward probe of THE values")
    a = ap.parse_args()
    os.makedirs(f"{OUT}/raw", exist_ok=True)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    end = pd.Timestamp.now().strftime("%Y-%m-%d")
    if not a.probe:
        parts = []
        for y0 in range(int(a.start[:4]), int(end[:4]) + 1):   # yearly chunks
            parts.append(the_final(f"{y0}-01-01" if y0 > int(a.start[:4]) else a.start, min(f"{y0}-12-31", end)))
        fin = pd.concat(parts).sort_index()
        fin = fin[~fin.index.duplicated(keep="last")]
        fin.rename("the_final").to_frame().to_parquet(f"{OUT}/the_final.parquet")
        print("THE final", fin.index.min().date(), fin.index.max().date(), len(fin))
        eua = pd.concat([eua_year(y) for y in range(int(a.start[:4]), int(end[:4]) + 1)]).sort_values("close_local")
        eua.to_parquet(f"{OUT}/eua_auctions.parquet")
        print("EUA auctions", eua.close_local.min(), eua.close_local.max(), len(eua))
    pre = the_preliminary()
    fin7 = the_final((pd.Timestamp.now() - pd.Timedelta(days=7)).strftime("%Y-%m-%d"), end)
    rec = {"fetched_utc": now, "preliminary": {str(k.date()): v for k, v in pre.items()},
           "final_last7": {str(k.date()): v for k, v in fin7.items()}}
    with open(f"{OUT}/the_probe.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")
    print(json.dumps(rec))


if __name__ == "__main__":
    main()
