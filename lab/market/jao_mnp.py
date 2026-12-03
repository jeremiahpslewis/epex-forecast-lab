"""
Fetch JAO Core flow-based maximum net positions (publicationtool.jao.eu/core, endpoint maxNetPos: the min/max net
position per bidding zone of the final flow-based domain, published about 10:30 on D-1, before the 12:00 gate), one
request per delivery day, into $LAB_SP/jao/mnp/<day>.json, then $LAB_SP/jao/mnp.parquet (DE columns only).
With --netpos: the Core net positions (endpoint netPos, hub_DE*: positive = export) into $LAB_SP/jao/np/ and np.parquet.
Data stay in scratch (docs/DATA_LICENCES.md: JAO terms unverified).
usage: LAB_SP=... python lab/market/jao_mnp.py 2024-03-01 2026-12-04 [--netpos]
"""
import json
import os
import sys
import time
import urllib.request
from datetime import date, timedelta

import pandas as pd

SP = os.path.realpath(os.environ["LAB_SP"])
NETPOS = "--netpos" in sys.argv
OUT = f"{SP}/jao/{'np' if NETPOS else 'mnp'}"
UA = os.getenv("EPEXPREDICTOR_USER_AGENT", "epex-forecast-lab/1.0 (research data fetch)")
URL = "https://publicationtool.jao.eu/core/api/data/" + ("netPos" if NETPOS else "maxNetPos") + "?FromUtc={a}T22:00:00.000Z&ToUtc={b}T22:00:00.000Z"


def fetch(d):
    fn = f"{OUT}/{d}.json"
    if os.path.exists(fn):
        return "kept"
    # local day d spans [d-1 22:00/23:00 UTC, d 22:00/23:00 UTC); take a 2-hour margin each side, trimmed later
    a, b = d - timedelta(days=1), d
    req = urllib.request.Request(URL.format(a=a - timedelta(days=0), b=b + timedelta(days=0)).replace("T22", "T21"),
                                 headers={"User-Agent": UA})
    for k in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.load(r)
            json.dump(data, open(fn, "w"))
            return len(data.get("data", []))
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(5 * (k + 1))
    return f"error {err}"


def main():
    d0, d1 = date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])
    os.makedirs(OUT, exist_ok=True)
    d = d0
    while d <= d1:
        r = fetch(d)
        if r != "kept":
            print(d, r, flush=True)
            time.sleep(0.5)
        d += timedelta(days=1)
    rows = []
    for fn in sorted(os.listdir(OUT)):
        for x in json.load(open(f"{OUT}/{fn}")).get("data", []):
            rows.append({"t": x["dateTimeUtc"], **{k: x.get(k) for k in x if k.startswith(("minDE", "maxDE", "hub_DE"))}})
    m = pd.DataFrame(rows)
    m["t"] = pd.to_datetime(m.t, utc=True)
    m = m.drop_duplicates("t").set_index("t").sort_index().astype(float) / 1000.0
    # integrity: days with an unusual number of rows (empty answers are cached too)
    n = m.groupby(m.index.tz_convert("Europe/Berlin").date).size()
    print("days with row count not in 23-25 (hourly) or 92-100 (15 min):", [str(d) for d, k in n.items() if k not in (23, 24, 25, 92, 96, 100)])
    m.to_parquet(f"{SP}/jao/{'np' if NETPOS else 'mnp'}.parquet")
    print(len(m), "rows", m.index.min(), m.index.max())
    print(m.describe().round(2).to_string())


if __name__ == "__main__":
    main()
