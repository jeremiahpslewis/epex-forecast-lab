"""Live-day panel (preliminary sample): the issued forecasts of every member for D (data repo forecasts/<D>/) joined
with DE prices and TSO day-ahead figures from scratch. Output only to scratch: $CFR_SP/live_panel.parquet.
Issue times are taken from each file's header ('issued ... gate ...').
usage: python live_panel.py --data /home/user/epex-forecast-data [--first 2026-12-10]
"""
import argparse, glob, os, re
import pandas as pd

SP = os.environ.get("CFR_SP", "/tmp/claude-0/s/375805837647/scratchpad/cfr")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--data"); ap.add_argument("--first", default="2026-12-10"); a = ap.parse_args()
    price = pd.read_parquet(f"{SP}/ec/price_DE.parquet")["price"]
    tso = pd.read_parquet(f"{SP}/ec/tso.parquet")
    tso["wind"] = tso.wind_onshore + tso.wind_offshore
    tso["rl"] = tso.load - tso.wind - tso.solar
    out = []
    for f in sorted(glob.glob(f"{a.data}/forecasts/*/forecast_*_all.csv")):
        D = re.search(r"forecast_(\d{4}-\d\d-\d\d)_all", f).group(1)
        if D < a.first:
            continue
        hdr = [l for l in open(f) if l.startswith("#")]
        m = re.search(r"issued (\S+) UTC, gate (\S+ \S+) UTC", "".join(hdr))
        df = pd.read_csv(f, comment="#")
        df["time_utc"] = pd.to_datetime(df.time_utc, utc=True)
        df = df.set_index("time_utc")
        df["day"] = D
        df["issued_utc"] = m.group(1) if m else None
        df["price"] = price.reindex(df.index)
        for c in ("load", "wind", "solar", "rl"):
            df[f"tso_{c}_GW"] = tso[c].reindex(df.index) / 1000.0
        out.append(df)
    p = pd.concat(out)
    p.to_parquet(f"{SP}/live_panel.parquet")
    print(p.groupby("day")[["price", "champion_blend", "tso_rl_GW"]].count())


if __name__ == "__main__":
    main()
