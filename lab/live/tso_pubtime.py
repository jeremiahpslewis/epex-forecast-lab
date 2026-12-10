"""Publication-time record of the TSO day-ahead wind/solar/load forecasts for a delivery day (coordinator, 2026-12-10).

At the midnight gate (D-1 00:00 Berlin) the champion needs D-1's TSO day-ahead figures, which energy-charts serves
"some time" on D-2. On 12-09 and 12-10 wind and solar were still missing at 22:30 UTC. This probe records, per call,
how many quarter hours of a given local day each source serves for each series, so that repeated calls (before the issue,
after it, at the watchdog, in the morning) bound the publication time. It stores counts and times only, no values.

Sources: energy-charts public_power_forecast (the champion's source, MW) and SMARD chart_data (BNetzA, the same TSO
figures in MWh per quarter hour: identical to energy-charts x 1/4, checked 12-08..12-10).

Appends to docs/live/tso_pubtime.csv in the lab checkout (checked_utc, day, source, series, slots, of).
usage: python lab/live/tso_pubtime.py [--day YYYY-MM-DD]     (default: D-1 of tonight's D, i.e. Berlin tomorrow)
"""
import argparse
import csv
import json
import os
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
OUT = f"{REPO}/docs/live/tso_pubtime.csv"
TZ = ZoneInfo("Europe/Berlin")
EC = ("wind_onshore", "wind_offshore", "solar", "load")
SMARD = {"wind_onshore": 123, "wind_offshore": 3791, "solar": 125}


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            txt = r.read().decode()
    except urllib.error.HTTPError as e:   # energy-charts answers "no content available" with an HTTP error status
        txt = e.read().decode(errors="replace")
        if "no content available" not in txt:
            raise
    return None if "no content available" in txt else json.loads(txt)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--day")
    a = ap.parse_args()
    d = date.fromisoformat(a.day) if a.day else (datetime.now(TZ) + timedelta(days=1)).date()
    s = datetime(d.year, d.month, d.day, tzinfo=TZ).astimezone(timezone.utc)
    e = datetime.combine(d + timedelta(days=1), datetime.min.time(), tzinfo=TZ).astimezone(timezone.utc)
    n = int((e - s).total_seconds() // 900)
    lo, hi = int(s.timestamp() * 1000), int(e.timestamp() * 1000)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = []
    for t in EC:
        try:
            j = get(f"https://api.energy-charts.info/public_power_forecast?country=de&production_type={t}&forecast_type=day-ahead"
                    f"&start={s:%Y-%m-%dT%H:%MZ}&end={(e - timedelta(minutes=15)):%Y-%m-%dT%H:%MZ}")
            k = 0 if j is None else sum(1 for ts, v in zip(j["unix_seconds"], j["forecast_values"])
                                        if v is not None and lo <= ts * 1000 < hi)
        except Exception as ex:  # noqa: BLE001 - a record, never fatal
            k = f"error {type(ex).__name__}"
        rows.append([now, str(d), "energy-charts", t, k, n])
    for t, f in SMARD.items():
        try:
            idx = get(f"https://www.smard.de/app/chart_data/{f}/DE/index_quarterhour.json")["timestamps"]
            ts0 = max(x for x in idx if x <= lo)
            ser = []
            for x in [y for y in idx if ts0 <= y < hi]:
                ser += get(f"https://www.smard.de/app/chart_data/{f}/DE/{f}_DE_quarterhour_{x}.json")["series"]
            k = sum(1 for ts, v in ser if v is not None and lo <= ts < hi)
        except Exception as ex:  # noqa: BLE001
            k = f"error {type(ex).__name__}"
        rows.append([now, str(d), "smard", t, k, n])
    new = not os.path.exists(OUT)
    with open(OUT, "a", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["checked_utc", "day", "source", "series", "slots", "of"])
        w.writerows(rows)
    print("; ".join(f"{r[2]} {r[3]} {r[4]}/{r[5]}" for r in rows))


if __name__ == "__main__":
    main()
