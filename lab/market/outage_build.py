"""
Unavailable fossil capacity in DE_LU per quarter hour from the ENTSO-E A80 answers of outage_fetch.py
(docs/results/P/OUTAGES.md). Raw input and output in scratch only.

Parsing as the fork's team/I/pivotal_parse.py: one row per (document version, available-capacity step).
Two series per fuel (lignite B02, hard coal B05, gas B04), GW, on the quarter hours of scarcity_bt's frame:
  * latest: every document in its latest version (as the bulk query returns it), cancelled ones (A09) dropped. Uses
    what was known later (realised forced outages, revisions after the gate): an upper bound on gate-known
    information, with leakage;
  * pregate: only documents whose latest version was created before the gate of the quarter hour's day. Those
    versions were in force at the gate, so there is no leakage; documents revised after the gate are dropped, so this
    is a lower bound. Gate = 09:00 UTC on D-1, about the time the live forecast runs (before the 12:00 Berlin gate).
  * gate: each document in the version in force at the gate (the latest version created before it; a cancelled
    version removes it), using the version histories fetched with MODE=hist for the documents covering 90% of the
    MW-hours of those revised after a gate they cover (outage_fetch.py). The other revised documents count only when
    their latest version precedes the gate, as in pregate. This is the series a live forecast could have used.
Variants *_latestx / *_pregatex exclude units outside the market fleet (fixed before the controls in OUTAGES.md were
run): units fully out (>= 90% of nominal) in more than 60% of the frame's quarter hours, units PIVOTAL.md found
non-operating in the SMARD list, and the four network-reserve hard-coal plants it names (Bergkamen, Bexbach, Weiher,
Herne 4). The list is written to $LAB_SP/outages/excluded.csv (scratch).
Per unit and quarter hour the unavailable MW is the largest (nominal - available) over the documents in force, so
overlapping messages are not double counted. No fleet list: capacity is the A80 nominal.
usage: LAB_SP=... venv/bin/python lab/market/outage_build.py   (writes $LAB_SP/outages/a80.parquet, unavail_qh.parquet)
"""
import glob
import io
import os
import sys
import zipfile
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd

SP = os.path.realpath(os.environ["LAB_SP"])
OUT = f"{SP}/outages"
NS = "{urn:iec62325.351:tc57wg16:451-6:outagedocument:3:0}"
RES = {"PT1M": pd.Timedelta(minutes=1), "PT15M": pd.Timedelta(minutes=15), "PT60M": pd.Timedelta(hours=1)}
PSR = {"B02": "lignite", "B05": "coal", "B04": "gas"}


def tx(el, path):
    x = el.find("/".join(NS + p for p in path.split("/")))
    return None if x is None else (x.text or "").strip()


def parse_doc(raw):
    root = ET.fromstring(raw)
    rows = []
    mrid, rev, created = tx(root, "mRID"), int(tx(root, "revisionNumber")), tx(root, "createdDateTime")
    status = tx(root, "docStatus/value") or "A05"
    for ts in root.findall(NS + "TimeSeries"):
        psr = tx(ts, "production_RegisteredResource.pSRType.psrType")
        if psr not in PSR:
            continue
        base = dict(mrid=mrid, rev=rev, created=created, status=status, btype=tx(ts, "businessType"), psr=psr,
                    unit_eic=tx(ts, "production_RegisteredResource.pSRType.powerSystemResources.mRID"),
                    nominal=float(tx(ts, "production_RegisteredResource.pSRType.powerSystemResources.nominalP") or "nan"))
        for ap in ts.findall(NS + "Available_Period"):
            s, e = pd.Timestamp(tx(ap, "timeInterval/start")), pd.Timestamp(tx(ap, "timeInterval/end"))
            res = RES.get(tx(ap, "resolution"), pd.Timedelta(minutes=1))
            pts = sorted((int(p.find(NS + "position").text), float(p.find(NS + "quantity").text)) for p in ap.findall(NS + "Point"))
            for k, (pos, q) in enumerate(pts):
                ps = s + (pos - 1) * res
                pe = s + (pts[k + 1][0] - 1) * res if k + 1 < len(pts) else e
                rows.append(dict(base, start=ps, end=min(pe, e), avail=q))
    return rows


def parse_all():
    rows = []
    for f in sorted(glob.glob(f"{OUT}/raw/A80_*.bin")) + sorted(glob.glob(f"{OUT}/raw/hist_*.bin")):
        b = open(f, "rb").read()
        if b == b"NODATA":
            continue
        if b[:2] == b"PK":
            z = zipfile.ZipFile(io.BytesIO(b))
            for n in z.namelist():
                rows += parse_doc(z.read(n))
        else:
            rows += parse_doc(b)
    A = pd.DataFrame(rows)
    A["created"] = pd.to_datetime(A.created, utc=True)
    A["start"] = pd.to_datetime(A.start, utc=True)
    A["end"] = pd.to_datetime(A.end, utc=True)
    A = A.drop_duplicates(subset=["mrid", "rev", "unit_eic", "start", "end", "avail", "status"])
    A.to_parquet(f"{OUT}/a80.parquet")
    print(len(A), "rows,", A.mrid.nunique(), "fossil documents,", A.unit_eic.nunique(), "units")
    return A


RESERVE = ("BERGKAMEN", "BEXBACH", "WEIHER", "HERNE")


def excluded(A, idx):
    """unit EICs outside the market fleet (see docstring)"""
    last = A.groupby("mrid").rev.transform("max")
    B = A[(A.rev == last) & (A.status != "A09")]
    out = set()
    for unit, g in B.groupby("unit_eic"):
        x = np.zeros(len(idx))
        for s, e, lost in zip(g.start, g.end, (g.nominal - g.avail).clip(lower=0)):
            i, j = idx.searchsorted(s), idx.searchsorted(e)
            x[i:j] = np.maximum(x[i:j], lost)
        if (x >= 0.9 * g.nominal.max()).mean() > 0.6:
            out.add(unit)
    um = f"{SP}/team/I/pivotal/unit_match.csv"
    if os.path.exists(um):
        M = pd.read_csv(um)
        out |= set(M[M.match == "non-operating in SMARD"].unit_eic)
        out |= set(M[M.unit.str.upper().str.contains("|".join(RESERVE)) | M.plant.str.upper().str.contains("|".join(RESERVE))].unit_eic)
    return out


def build(A, idx, tag=""):
    last = A.groupby("mrid").rev.transform("max")
    A = A[(A.rev == last) & (A.status != "A09")].copy()
    A["lost"] = (A.nominal - A.avail).clip(lower=0)
    loc = idx.tz_convert("Europe/Berlin").tz_localize(None).normalize()
    gate = (pd.DatetimeIndex(loc) - pd.Timedelta(days=1) + pd.Timedelta(hours=9)).tz_localize("UTC")  # D-1 09:00 UTC
    out = {}
    for fuel in PSR.values():
        tot = {"latest": np.zeros(len(idx)), "pregate": np.zeros(len(idx))}
        for unit, g in A[A.psr.map(PSR) == fuel].groupby("unit_eic"):
            u = {"latest": np.zeros(len(idx)), "pregate": np.zeros(len(idx))}
            cap = g.nominal.max()
            for s, e, lost, c in zip(g.start, g.end, g.lost, g.created):
                i, j = idx.searchsorted(s), idx.searchsorted(e)
                if j <= i or not np.isfinite(lost):
                    continue
                u["latest"][i:j] = np.maximum(u["latest"][i:j], lost)
                m = gate[i:j] > c
                u["pregate"][i:j] = np.where(m, np.maximum(u["pregate"][i:j], lost), u["pregate"][i:j])
            for k in tot:
                tot[k] += np.minimum(u[k], cap)
        for k in tot:
            out[f"{fuel}_{k}{tag}"] = tot[k] / 1000.0
    return pd.DataFrame(out, index=idx)


def build_gate(A, idx, tag=""):
    """version in force at the gate: version v of a document counts for a gate g with created_v < g <= created_next"""
    A = A.copy()
    A["lost"] = (A.nominal - A.avail).clip(lower=0)
    vc = A.groupby(["mrid", "rev"]).created.max().reset_index().sort_values(["mrid", "rev"])
    vc["nxt"] = vc.groupby("mrid").created.shift(-1).fillna(pd.Timestamp("2100-01-01", tz="UTC"))
    vc["nxt"] = vc.groupby("mrid").nxt.transform(lambda x: x[::-1].cummin()[::-1])   # equal or out-of-order stamps
    A = A.merge(vc[["mrid", "rev", "nxt"]], on=["mrid", "rev"])
    A = A[A.status != "A09"]
    loc = idx.tz_convert("Europe/Berlin").tz_localize(None).normalize()
    gate = (pd.DatetimeIndex(loc) - pd.Timedelta(days=1) + pd.Timedelta(hours=9)).tz_localize("UTC")
    out = {}
    for fuel in PSR.values():
        tot = np.zeros(len(idx))
        for unit, g in A[A.psr.map(PSR) == fuel].groupby("unit_eic"):
            u = np.zeros(len(idx))
            for s, e, lost, c, n in zip(g.start, g.end, g.lost, g.created, g.nxt):
                i, j = idx.searchsorted(s), idx.searchsorted(e)
                if j <= i or not np.isfinite(lost):
                    continue
                m = (gate[i:j] > c) & (gate[i:j] <= n)
                u[i:j] = np.where(m, np.maximum(u[i:j], lost), u[i:j])
            tot += np.minimum(u, g.nominal.max())
        out[f"{fuel}_gate{tag}"] = tot / 1000.0
    return pd.DataFrame(out, index=idx)


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import scarcity_bt as S
    A = parse_all()
    f = S.load()
    ex = excluded(A, f.index)
    pd.DataFrame({"unit_eic": sorted(ex)}).to_csv(f"{OUT}/excluded.csv", index=False)
    print(len(ex), "units excluded in the x variants")
    U = pd.concat([build(A, f.index), build(A[~A.unit_eic.isin(ex)], f.index, "x"),
                   build_gate(A, f.index), build_gate(A[~A.unit_eic.isin(ex)], f.index, "x")], axis=1)
    U.to_parquet(f"{OUT}/unavail_qh.parquet")
    m = U.groupby(f.period).mean()
    print(m.round(2).to_string())
