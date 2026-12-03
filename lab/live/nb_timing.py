"""
Publication-timing log for the neighbours' day-ahead forecasts (docs/results/P/HEADROOM_REGIME.md, "Decision and next
steps" 2): at the time of the run, which of the ENTSO-E day-ahead load forecasts (A65) and wind and solar forecasts
(A69) for delivery day D are already published, per zone?

For D (default: tomorrow, Europe/Berlin) and each of FR, NL, BE, AT, PL, CZ, CH, DK_1, DK_2: queries ENTSO-E, counts
the quarter hours of D covered (hourly series count 4 per hour), and appends one JSON line per run to
$LAB_SP/live/nb_timing.jsonl ({run_utc, day, minutes_to_gate, zone, series, slots, of}). The fetched series are kept in
$LAB_SP/live/<D>/nb/ for a later shadow. The key is read from $LAB_SP/entsoe/key and never printed. Data stay in
scratch (DATA_LICENCES.md: ENTSO-E wind/solar forecasts are not on the CC BY list).
usage: LAB_SP=... python lab/live/nb_timing.py [--day D]
"""
import argparse
import json
import os
from datetime import date, datetime, timedelta, timezone

import pandas as pd

SP = os.path.realpath(os.environ["LAB_SP"])
ZONES = ["FR", "NL", "BE", "AT", "PL", "CZ", "CH", "DK_1", "DK_2"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--day")
    a = ap.parse_args()
    now = datetime.now(timezone.utc)
    d = date.fromisoformat(a.day) if a.day else (pd.Timestamp(now).tz_convert("Europe/Berlin").date() + timedelta(days=1))
    start = pd.Timestamp(d.isoformat(), tz="Europe/Berlin")
    end = start + pd.Timedelta(days=1)
    n_qh = int((end - start) / pd.Timedelta(minutes=15))
    gate = (start - pd.Timedelta(days=1)).replace(hour=12)
    to_gate = round((gate - pd.Timestamp(now)).total_seconds() / 60)
    from entsoe import EntsoePandasClient
    cl = EntsoePandasClient(api_key=open(f"{SP}/entsoe/key").read().strip())
    out = f"{SP}/live/{d}/nb"
    os.makedirs(out, exist_ok=True)
    rows = []
    for z in ZONES:
        for s in ("load", "ws"):
            slots, err = 0, None
            try:
                x = cl.query_load_forecast(z, start=start, end=end) if s == "load" else \
                    cl.query_wind_and_solar_forecast(z, start=start, end=end)
                x = x.to_frame() if isinstance(x, pd.Series) else x
                x = x[(x.index >= start) & (x.index < end)].dropna(how="all")
                step = pd.Series(x.index).diff().median() if len(x) > 1 else pd.Timedelta(minutes=15)
                slots = int(len(x) * max(1, step / pd.Timedelta(minutes=15)))
                x.to_parquet(f"{out}/{z}_{s}_{now:%H%M}.parquet")
            except Exception as e:  # noqa: BLE001  (NoMatchingDataError when nothing is published yet)
                err = type(e).__name__
            rows.append({"run_utc": now.isoformat(timespec="seconds"), "day": str(d), "minutes_to_gate": to_gate,
                         "zone": z, "series": s, "slots": min(slots, n_qh), "of": n_qh, **({"error": err} if err else {})})
    with open(f"{SP}/live/nb_timing.jsonl", "a") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    full = [f"{r['zone']}:{r['series']}" for r in rows if r["slots"] >= r["of"]]
    part = [f"{r['zone']}:{r['series']}({r['slots']}/{r['of']})" for r in rows if 0 < r["slots"] < r["of"]]
    none = [f"{r['zone']}:{r['series']}" for r in rows if r["slots"] == 0]
    print(f"D={d}, run {now:%H:%M} UTC, {to_gate} min before the gate")
    print("  complete:", " ".join(full) or "-")
    print("  partial: ", " ".join(part) or "-")
    print("  missing: ", " ".join(none) or "-")


if __name__ == "__main__":
    main()
