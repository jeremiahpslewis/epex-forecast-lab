"""ENTSO-E A80 fetch for the outage test of the tight regime (docs/results/P/OUTAGES.md). Ported from the fork's
team/I/pivotal_fetch.py (PIVOTAL.md). Resumable: every raw answer is cached under $LAB_SP/outages/raw and skipped on a
rerun. The key is read from $LAB_SP/entsoe/key and never printed or logged. Raw data stay in scratch (ENTSO-E terms).

  A80 (unavailability of generation units, 15.1.A/B), DE_LU, outage periods overlapping 7-day chunks
      2024-02-12..2026-12-14, paged with offset (200 documents per answer). The bulk answer holds the latest version
      of each document only.
  A68 (installed capacity per production type, 14.1.A), DE_LU, 2026.
  MODE=hist: all versions of each document listed in $LAB_SP/outages/hist_todo.json (mRID query; window of 360
      days around the document, the API's limit being one year).
usage: LAB_SP=... python lab/market/outage_fetch.py [MAXREQ]   (MODE=hist for the version history)
"""
import io, os, sys, time, zipfile, re, json
import requests
import pandas as pd

SP = os.path.realpath(os.environ["LAB_SP"]); MAXREQ = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
OUT = f"{SP}/outages"; RAW = f"{OUT}/raw"; os.makedirs(RAW, exist_ok=True)
KEY = open(f"{SP}/entsoe/key").read().strip()
DE = "10Y1001A1001A82H"; URL = "https://web-api.tp.entsoe.eu/api"
nreq = 0


def get(fn, params):
    """cached GET; returns bytes or None (no data)"""
    global nreq
    path = f"{RAW}/{fn}"
    if os.path.exists(path):
        b = open(path, "rb").read(); return None if b == b"NODATA" else b
    if nreq >= MAXREQ:
        print("request budget reached, rerun to continue", flush=True); sys.exit(0)
    for att in range(5):
        try:
            r = requests.get(URL, params=dict(params, securityToken=KEY), timeout=90); nreq += 1
        except Exception as ex:
            print(fn, "error", type(ex).__name__, flush=True); time.sleep(10 + 20 * att); continue
        if r.status_code == 200 or (r.status_code in (400, 404) and b"No matching data" in r.content):
            if b"Acknowledgement_MarketDocument" in r.content[:600] and b"No matching data" in r.content:
                open(path, "wb").write(b"NODATA"); return None
            if r.status_code == 200:
                open(path, "wb").write(r.content); time.sleep(0.5); return r.content
        print(fn, "status", r.status_code, re.findall(rb"<text>([^<]{0,120})", r.content)[:1], flush=True)
        if r.status_code == 400: return None
        time.sleep(10 + 20 * att)
    raise SystemExit(f"giving up on {fn}")


def ndocs(b):
    if b is None: return 0
    if b[:2] == b"PK": return len(zipfile.ZipFile(io.BytesIO(b)).namelist())
    return b.count(b"<Unavailability_MarketDocument")


mode = os.environ.get("MODE", "chunks")
if mode == "chunks":
    get("A68_2026.xml", {"documentType": "A68", "processType": "A33", "in_Domain": DE,
                         "periodStart": "202512312300", "periodEnd": "202612312300"})
    edges = pd.date_range("2024-02-12", "2026-12-14", freq="7D", tz="UTC")

    def chunk(ab):                       # pages of one 7-day chunk, in order
        a, b = ab
        off = 0
        while True:
            fn = f"A80_{a:%Y%m%d}_{off:04d}.bin"
            c = get(fn, {"documentType": "A80", "BiddingZone_Domain": DE, "periodStart": f"{a:%Y%m%d%H%M}",
                         "periodEnd": f"{b:%Y%m%d%H%M}", "offset": off})
            n = ndocs(c)
            print(fn, n, flush=True)
            if n < 200 or off >= 4800:
                return
            off += 200
    from concurrent.futures import ThreadPoolExecutor   # the API answers slowly (~15 s); 4 chunks in parallel
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(chunk, zip(edges[:-1], edges[1:])))
elif mode == "hist":
    from concurrent.futures import ThreadPoolExecutor   # the API answers mRID queries slowly (10 s to minutes); 12 in parallel
    # hist_todo.json: {mRID: first outage start (ISO)}. The API limits the query window to one year, so the window
    # is set around each document: 30 days before its first start to 330 days after.
    todo = json.load(open(f"{OUT}/hist_todo.json"))
    todo = [(m, t) for m, t in todo.items() if not os.path.exists(f"{RAW}/hist_{m}.bin")][:MAXREQ]

    def one(mt):
        m, t = mt
        a = pd.Timestamp(t).tz_convert("UTC") - pd.Timedelta(days=30)
        b = a + pd.Timedelta(days=360)
        return m, ndocs(get(f"hist_{m}.bin", {"documentType": "A80", "BiddingZone_Domain": DE, "mRID": m,
                                               "periodStart": f"{a:%Y%m%d%H%M}", "periodEnd": f"{b:%Y%m%d%H%M}"}))
    with ThreadPoolExecutor(12) as ex:
        for m, n in ex.map(one, todo): print(m, n, flush=True)
print("done", nreq, "requests", flush=True)
