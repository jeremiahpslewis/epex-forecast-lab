"""Publication-time evidence for SDAC day-ahead results: Nord Pool data portal `updatedAt` per delivery day.

Writes only timestamps (no prices) to $CF_SP/np_pubtime.csv: delivery day, version, updatedAt (UTC), and the margin to
the midnight gate for D+1 (D-1 00:00 Berlin of the *next* day, i.e. the gate at which this day's prices are used as
'D-1 prices'). The unauthenticated portal serves only recent days (401 before about two months back).
usage: python lab/research/cf/markets/np_pubtime.py --start 2026-10-20 --end 2026-12-24
"""
import argparse, csv, json, os, time, urllib.request
from datetime import date, datetime, time as dtime, timedelta
from zoneinfo import ZoneInfo

SP = os.environ.get("CF_SP", "/tmp/claude-0/s/820544288991/scratchpad/cf")
BER = ZoneInfo("Europe/Berlin")

ap = argparse.ArgumentParser(); ap.add_argument("--start"); ap.add_argument("--end"); a = ap.parse_args()
d, end = date.fromisoformat(a.start), date.fromisoformat(a.end)
rows = []
while d <= end:
    url = (f"https://dataportal-api.nordpoolgroup.com/api/DayAheadPrices?date={d}&market=DayAhead"
           f"&deliveryArea=GER&currency=EUR")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-client"}), timeout=60) as r:
            j = json.load(r)
        up = datetime.fromisoformat(j["updatedAt"].replace("Z", "+00:00")[:26] + "+00:00" if "." in j["updatedAt"] else j["updatedAt"].replace("Z", "+00:00"))
        # these prices are 'D-1 prices' at the gate for delivery day d+1: gate = d 00:00 Berlin
        gate = datetime.combine(d, dtime(0), BER)
        rows.append([d, j.get("version"), up.isoformat(), up.astimezone(BER).strftime("%Y-%m-%d %H:%M"),
                     round((gate - up).total_seconds() / 3600, 2)])
    except Exception as ex:
        rows.append([d, None, None, None, str(ex)[:60]])
    d += timedelta(days=1); time.sleep(2)
with open(f"{SP}/np_pubtime.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["delivery_day", "version", "updated_utc", "updated_berlin", "hours_before_gate_of_next_day"]); w.writerows(rows)
print(*rows, sep="\n")
