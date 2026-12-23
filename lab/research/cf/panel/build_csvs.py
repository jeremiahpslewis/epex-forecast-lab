"""Turn the panel's npz runs into publishable forecast CSVs and a per-day manifest (CF-PANEL, 2026-12-23).

Input:  $LAB_SP/cf_panel/runs/<member>/<D>.npz (wave.py), and the vintage record $LAB_SP/cf_panel/vintages.json
        (what fetched the previous-runs vintages, when, from which host; written by the operator, see README.md).
Output: $LAB_SP/cf_panel/publish/<D>/
          forecast_<D>_<member>.csv   champion / matched / matchedifs: trees, timestral, market, blend (ct/kWh) plus
                                      rl_trees_GW, rl_mixed_GW (the residual load the trees and Timestral/market read) and
                                      grid_k (previous-runs vintage of the DE grid weather per slot);
                                      upstream: blend only. Header lines as the live CSVs ('#'), naming gate, cutoff,
                                      harness, lab commit and the weather sources.
          manifest_<D>.json           non-price record: gate, cutoff, training windows, weather staging per store
                                      (vintage histogram, fallbacks), IFS use, runtimes, missing members, input vintages
          SHA256SUMS
The npz files hold the realised price (`actual`); it is never copied. The naive baseline is not published (it IS a
price series, D-7); load_panel.py computes it from prices fetched into scratch.

usage: LAB_SP=... python build_csvs.py --start D1 --end D2 [--members ...]
"""
import argparse
import hashlib
import json
import os
import subprocess
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd

SP = os.path.realpath(os.environ["LAB_SP"])
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))
RUNS = f"{SP}/cf_panel/runs"
PUB = f"{SP}/cf_panel/publish"
TZ = "Europe/Berlin"
MEMBERS = ("champion", "matched", "matchedifs", "upstream")
ROLES = {"champion": "frozen champion 37978d1 (faithful harness, rl base)",
         "matched": "shadow matched (rl matched, lean: stored-only boosters skipped, fed RL unchanged)",
         "matchedifs": "shadow matchedifs (rl matched + ECMWF IFS features, I008)",
         "upstream": "comparison: upstream EpexPredictor 9c0c17c on the champion's staging (blend = upstream's forecast)"}
META_KEYS = ("gate", "gate_kind", "cutoff", "weather", "ifs", "rl_variant", "blended", "forecasters", "train_rows_stage1_DE",
             "train_first_DE", "train_last_DE", "train_rows_stage2", "vintage", "latency_h", "secs")
UP_KEYS = ("gate", "cutoff", "secs", "train_first", "train_last", "n_features", "mode", "gas")


def lab_commit() -> str:
    r = subprocess.run(["git", "-C", REPO, "rev-parse", "--short=12", "HEAD"], capture_output=True, text=True)
    dirty = subprocess.run(["git", "-C", REPO, "status", "--porcelain", "--", "lab/harness", "lab/upstream", "predictor"],
                           capture_output=True, text=True).stdout.strip()
    return r.stdout.strip() + ("+dirty" if dirty else "")


def day_index(d: date) -> pd.DatetimeIndex:
    s = pd.Timestamp(d.isoformat(), tz=TZ)
    return pd.date_range(s, pd.Timestamp((d + timedelta(days=1)).isoformat(), tz=TZ), freq="15min", inclusive="left").tz_convert("UTC")


def k_summary(st) -> dict:
    """the harness's per-store staging record, kept as it is when it is small and contains no arrays"""
    if isinstance(st, dict):
        return {k: v for k, v in st.items() if not (isinstance(v, list) and len(v) > 50)}
    return st


def one_day(d: date, members, vint: dict, commit: str) -> dict:
    D = day_index(d)
    out = f"{PUB}/{d}"
    os.makedirs(out, exist_ok=True)
    base = pd.DataFrame({"time_utc": D.strftime("%Y-%m-%dT%H:%MZ"), "time_local": D.tz_convert(TZ).strftime("%Y-%m-%dT%H:%M%z")})
    man = {"D": str(d), "slots": len(D), "panel": "CF midnight-gate backtest", "lab_commit": commit,
           "built_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "input_vintages": vint, "members": {},
           "missing_members": []}
    written = []
    for m in members:
        fn = f"{RUNS}/{m}/{d}.npz"
        if not os.path.exists(fn):
            man["missing_members"].append(m)
            continue
        z = np.load(fn, allow_pickle=False)
        raw = z["idx"]
        idx = pd.DatetimeIndex(pd.to_datetime(raw, unit="us" if abs(int(raw[0])) < 10**17 else "ns", utc=True))
        assert len(idx) == len(D) and (idx == D).all(), f"{fn}: index != local day"
        meta = json.loads(str(z["meta"]))
        df = base.copy()
        if m == "upstream":
            df["blend"] = np.round(z["upstream"].astype(float), 4)
            rec = {k: meta.get(k) for k in UP_KEYS if k in meta}
        else:
            for c, k in (("trees", "trees"), ("timestral", "timestral"), ("market", "market"), ("blend", "issued"),
                         ("rl_trees_GW", "rl_trees"), ("rl_mixed_GW", "rl_mixed")):
                df[c] = np.round(z[k].astype(float), 4)
            df["grid_k"] = z["weather_k_DE"].astype(int) if "weather_k_DE" in z.files else -1
            rec = {k: (k_summary(meta[k]) if k == "weather" else meta[k]) for k in META_KEYS if k in meta}
            if isinstance(rec.get("weather"), dict):
                rec["weather"] = {s: k_summary(v) for s, v in rec["weather"].items()}
        assert np.isfinite(df["blend"]).all(), f"{fn}: blend not finite"
        hdr = (f"# DE day-ahead forecast for {d} (BACKTEST, CF panel, midnight gate), ct/kWh, {len(D)} local quarter hours; {ROLES[m]}\n"
               f"# backtest built {man['built_utc']} UTC from lab commit {commit}; gate {meta.get('gate')} UTC, "
               f"prices/TSO/gas cut at {meta.get('cutoff')} UTC; trained to the cutoff\n"
               f"# weather: archive (Open-Meteo S3 rolling series, data repo inputs/weather) before the gate, previous-runs "
               f"vintages from the gate to D+2 ({vint.get('source', 'see manifest')}), strict rule, {meta.get('latency_h', 6)} h latency; "
               f"see manifest_{d}.json\n")
        with open(f"{out}/forecast_{d}_{m}.csv", "w") as f:
            f.write(hdr + df.to_csv(index=False))
        written.append(f"forecast_{d}_{m}.csv")
        man["members"][m] = rec
    with open(f"{out}/manifest_{d}.json", "w") as f:
        json.dump(man, f, indent=1, default=str)
    written.append(f"manifest_{d}.json")
    with open(f"{out}/SHA256SUMS", "w") as f:
        for n in written:
            f.write(f"{hashlib.sha256(open(f'{out}/{n}', 'rb').read()).hexdigest()}  {n}\n")
    return man


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--members", default=",".join(MEMBERS))
    a = ap.parse_args()
    vf = f"{SP}/cf_panel/vintages.json"
    vint = json.load(open(vf)) if os.path.exists(vf) else {"source": "UNRECORDED"}
    commit = lab_commit()
    s, e = date.fromisoformat(a.start), date.fromisoformat(a.end)
    for i in range((e - s).days + 1):
        d = s + timedelta(days=i)
        if not any(os.path.exists(f"{RUNS}/{m}/{d}.npz") for m in a.members.split(",")):
            continue
        man = one_day(d, a.members.split(","), vint, commit)
        print(d, "members", sorted(man["members"]), "missing", man["missing_members"])


if __name__ == "__main__":
    main()
