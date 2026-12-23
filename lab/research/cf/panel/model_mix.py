"""Which weather model supplied the DE rows of day D, per weather mode, reconstructed from S3 run metadata.

The S3 vintage and replay frames carry no per-row model tag: s3_weather blends dwd_icon_d2 > dwd_icon_eu > dwd_icon >
ecmwf_ifs025 and the first model with a value wins. This script repeats s3_weather's run picker on the run listings and
meta.json files only (no data files read) and records, for each hourly valid time of D, the first model in BLEND order
that has a qualifying run:

  strict     vintage mode, k = the smallest of 1, 2, 3 with t - 24 h k <= gate - 6 h (faithful_bt's strict rule),
             newest run with init <= t - 24 h k, lead < 24 h (k + 1), forecast reaching t;
  live_like  latest mode, newest run with init <= t, published (created_at) <= gate, forecast reaching t.

Approximation: a model counts as supplying t if it has such a run; spatial coverage is not checked. That is exact for
the DE zone points (all inside the ICON-D2 domain) and an upper bound on ICON for grid points outside it. Values per
model are shares of D's hours. Output: $LAB_SP/cf_panel/model_mix.json (merged, one entry per day).

usage: LAB_SP=... omvenv/bin/python -I model_mix.py --start D --end D
"""
import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

SP = os.path.realpath(os.environ["LAB_SP"])
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))
sys.path.insert(0, f"{REPO}/lab/inputs")
import s3_weather as s3  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
OUT = f"{SP}/cf_panel/model_mix.json"
LATENCY = pd.Timedelta(hours=6)


def gate_of(d: date) -> pd.Timestamp:
    return pd.Timestamp(datetime.combine(d - timedelta(days=1), datetime.min.time(), tzinfo=TZ)).tz_convert("UTC")


def hours_of(d: date) -> pd.DatetimeIndex:
    a = pd.Timestamp(datetime.combine(d, datetime.min.time(), tzinfo=TZ)).tz_convert("UTC")
    b = pd.Timestamp(datetime.combine(d + timedelta(days=1), datetime.min.time(), tzinfo=TZ)).tz_convert("UTC")
    return pd.date_range(a, b, freq="h", inclusive="left")


def runs_with_end(model, start, end, asof):
    out = []
    for r in s3.list_runs(model, start, end):
        m = s3.run_meta(model, r)
        if m is None or pd.Timestamp(m["created_at"]) > asof:
            continue
        out.append((r, pd.Timestamp(m["valid_times"][-1])))
    return out


def strict_k(t, gate):
    for k in (1, 2, 3):
        if t - pd.Timedelta(hours=24 * k) <= gate - LATENCY:
            return k
    return None


def day_mix(d: date) -> dict:
    gate = gate_of(d)
    H = hours_of(d)
    now = pd.Timestamp.now(tz="UTC")
    res = {"gate": str(gate), "hours": len(H)}
    for mode in ("strict", "live_like"):
        asof = gate if mode == "live_like" else now
        cand = {m: runs_with_end(m, H[0] - pd.Timedelta(hours=30 + 24 * 3), H[-1], asof) for m in s3.BLEND}
        win = []
        for t in H:
            w = None
            k = strict_k(t, gate) if mode == "strict" else 0
            for m in s3.BLEND:
                ok = [r for r, e in cand[m] if e >= t and (
                    (mode == "live_like" and r <= t) or
                    (mode == "strict" and k is not None and r <= t - pd.Timedelta(hours=24 * k) and t - r < pd.Timedelta(hours=24 * (k + 1))))]
                if ok:
                    w = m
                    break
            win.append(w or "none")
        s = pd.Series(win)
        res[mode] = {m: round(float((s == m).mean()), 4) for m in list(s3.BLEND) + ["none"] if (s == m).any()}
        res[mode + "_icon_share"] = round(float(s.str.startswith("dwd_icon").mean()), 4)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    a = ap.parse_args()
    allm = json.load(open(OUT)) if os.path.exists(OUT) else {}
    d = date.fromisoformat(a.start)
    while d <= date.fromisoformat(a.end):
        allm[d.isoformat()] = day_mix(d)
        print(d, allm[d.isoformat()]["strict"], allm[d.isoformat()]["live_like"], flush=True)
        d += timedelta(days=1)
        json.dump(dict(sorted(allm.items())), open(OUT + ".tmp", "w"), indent=1)
        os.replace(OUT + ".tmp", OUT)


if __name__ == "__main__":
    main()
