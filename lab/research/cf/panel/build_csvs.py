"""Turn the panel's npz runs into publishable forecast CSVs and a per-day manifest (CF-PANEL, 2026-12-23).

Two weather modes, published as separate panels:
  strict     $LAB_SP/cf_panel/runs/<member>/<D>.npz -> $LAB_SP/cf_panel/publish/<D>/
             (data repo research/backtest_midnight/<D>/): previous-runs vintages, strict whole-day rule
  live_like  $LAB_SP/cf_panel/runs_live_like/<member>/<D>.npz -> $LAB_SP/cf_panel/publish_live_like/<D>/
             (data repo research/backtest_midnight_live_like/<D>/): the stores a live fetch at the gate would have
             seen (replay_stores.py; newest S3 run published by the gate)
Also read: the vintage record $LAB_SP/cf_panel/vintages.json (what fetched the previous-runs vintages, when, from which
host; written by the operator, see README.md) and $LAB_SP/cf_panel/model_mix.json (model_mix.py).
Output per day:
          forecast_<D>_<member>.csv   champion / matched / matchedifs: trees, timestral, market, blend (ct/kWh) plus
                                      rl_trees_GW, rl_mixed_GW (the residual load the trees and Timestral/market read) and
                                      grid_k (previous-runs vintage of the DE grid weather per slot);
                                      rl_<set>_tso_{wind,solar,load}_GW (the member's residual-load components per model
                                      set, as live forecast_<D>_all.csv names them without the member prefix) and, for
                                      matched/matchedifs, uses_d2_boosters; upstream: blend only. Header lines as the live CSVs ('#'), naming gate, cutoff,
                                      harness, lab commit and the weather sources.
          tso_<D>.csv                 TSO day-ahead load, wind, solar and rl = load - wind - solar for D (GW), as stored
                                      in the generation store: an ORACLE reference, not a gate input (published on D-1,
                                      after the midnight gate; the 2026-11-26 probe that found D's load out before the
                                      gate was at 10:22 UTC, i.e. the noon gate)
          manifest_<D>.json           non-price record: gate, cutoff, training windows, weather staging per store
                                      (vintage histogram, fallbacks), IFS use, runtimes, missing members, input vintages
          SHA256SUMS
The npz files hold the realised price (`actual`); it is never copied. The naive baseline is not published (it IS a
price series, D-7); load_panel.py computes it from prices fetched into scratch.

usage: LAB_SP=... python build_csvs.py --start D1 --end D2 [--mode strict|live_like] [--members ...]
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
MODES = {"strict": (f"{SP}/cf_panel/runs", f"{SP}/cf_panel/publish"),
         "live_like": (f"{SP}/cf_panel/runs_live_like", f"{SP}/cf_panel/publish_live_like")}
API_S3_SWITCH = date(2026, 9, 25)    # strict vintages: previous-runs API before, S3 data_run from this D on
RL_SETS = ("base", "matched", "ifsapp")
RL_TARGETS = ("tso_wind", "tso_solar", "tso_load")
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


def weather_source(d: date, mode: str) -> str:
    if mode == "live_like":
        return "s3_latest_asof_gate"
    return "s3" if d >= API_S3_SWITCH else "api"


def one_day(d: date, members, vint: dict, commit: str, mode: str = "strict", mix: dict | None = None) -> dict:
    RUNS, PUB = MODES[mode]
    D = day_index(d)
    out = f"{PUB}/{d}"
    os.makedirs(out, exist_ok=True)
    base = pd.DataFrame({"time_utc": D.strftime("%Y-%m-%dT%H:%MZ"), "time_local": D.tz_convert(TZ).strftime("%Y-%m-%dT%H:%M%z")})
    src = weather_source(d, mode)
    dmix = (mix or {}).get(str(d), {})
    man = {"D": str(d), "slots": len(D), "panel": "CF midnight-gate backtest", "weather_mode": mode,
           "weather_vintage_source": src, "lab_commit": commit,
           "built_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "weather_model_mix_DE": {"shares": dmix.get(mode), "icon_share": dmix.get(mode + "_icon_share"),
                                    "method": "model_mix.py: first BLEND model with a qualifying S3 run per hour of D (DE points)"}
           if dmix and src != "api" else None,
           "input_vintages": vint if mode == "strict" else {"source": "replay_stores.py: archive before the gate, then "
                                                             "per model the newest S3 data_run run published <= gate"},
           "tso_inputs": ("D's TSO day-ahead load, wind and solar are not model inputs: the harness cuts the generation "
                          "store at the cutoff (D-1 23:45 local, asserted per day in assert_no_leak), so "
                          "ResidualLoad.get_data uses the residual-load models' own forecast on every slot of D; "
                          "tso_<D>.csv is an oracle reference published on D-1 after the midnight gate"),
           "members": {}, "missing_members": []}
    if mode == "live_like":
        man["live_like_note"] = ("members.*.vintage ('strict') and the CSVs' grid_k are the harness's strict-rule labels, "
                                 "computed on its live path too; the weather the models read is the replay store "
                                 "(members.*.weather.<zone>.live = true), and the matched boosters' grid previous-runs "
                                 "come from the replay's grid_prev_live.parquet (values genuine at the gate only)")
    written = []
    tso = None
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
        ifs = meta.get("ifs") or {}
        if m == "matchedifs" and ifs.get("hours") and ifs.get("fallback_hours", 0) >= ifs["hours"]:
            # no IFS run for any hour of D (IFS archive starts 2026-08-29): matchedifs without its IFS features is
            # not the member; recorded as missing, not published (coordinator, 2026-12-24)
            man["missing_members"].append(m)
            man.setdefault("missing_reasons", {})[m] = (f"no IFS run for any of D's {ifs['hours']} hours "
                                                        f"(fallback_hours {ifs['fallback_hours']}; IFS archive starts 2026-08-29)")
            continue
        df = base.copy()
        if m == "upstream":
            df["blend"] = np.round(z["upstream"].astype(float), 4)
            rec = {k: meta.get(k) for k in UP_KEYS if k in meta}
        else:
            for c, k in (("trees", "trees"), ("timestral", "timestral"), ("market", "market"), ("blend", "issued"),
                         ("rl_trees_GW", "rl_trees"), ("rl_mixed_GW", "rl_mixed")):
                df[c] = np.round(z[k].astype(float), 4)
            df["grid_k"] = z["weather_k_DE"].astype(int) if "weather_k_DE" in z.files else -1
            for k in RL_SETS:
                for t in RL_TARGETS:
                    if f"rlc_{k}_{t}" in z.files and np.isfinite(z[f"rlc_{k}_{t}"]).any():
                        df[f"rl_{k}_{t}_GW"] = np.round(z[f"rlc_{k}_{t}"].astype(float), 4)
            if m in ("matched", "matchedifs") and "rlc_use_matched" in z.files:
                df["uses_d2_boosters"] = z["rlc_use_matched"].astype(int)
            if tso is None and all(f"true_{t}" in z.files for t in RL_TARGETS):
                tso = base.copy()
                for t in RL_TARGETS:
                    tso[f"{t}_GW"] = np.round(z[f"true_{t}"].astype(float), 4)
                tso["tso_rl_GW"] = np.round(z["true_tso_load"] - z["true_tso_wind"] - z["true_tso_solar"], 4)
            rec = {k: (k_summary(meta[k]) if k == "weather" else meta[k]) for k in META_KEYS if k in meta}
            if isinstance(rec.get("weather"), dict):
                rec["weather"] = {s: k_summary(v) for s, v in rec["weather"].items()}
        assert np.isfinite(df["blend"]).all(), f"{fn}: blend not finite"
        hdr = (f"# DE day-ahead forecast for {d} (BACKTEST, CF panel, midnight gate), ct/kWh, {len(D)} local quarter hours; {ROLES[m]}\n"
               f"# backtest built {man['built_utc']} UTC from lab commit {commit}; gate {meta.get('gate')} UTC, "
               f"prices/TSO/gas cut at {meta.get('cutoff')} UTC; trained to the cutoff\n"
               + (f"# weather: archive (Open-Meteo S3 rolling series, data repo inputs/weather) before the gate, previous-runs "
                  f"vintages from the gate to D+2 ({vint.get('source', 'see manifest')}), strict rule, {meta.get('latency_h', 6)} h latency; "
                  f"see manifest_{d}.json\n" if mode == "strict" else
                  f"# weather: LIVE-LIKE replay: archive before the gate, then per model the newest Open-Meteo S3 run published "
                  f"by the gate (replay_stores.py), IFS via ifs_live.py --asof gate; see manifest_{d}.json\n"))
        with open(f"{out}/forecast_{d}_{m}.csv", "w") as f:
            f.write(hdr + df.to_csv(index=False))
        written.append(f"forecast_{d}_{m}.csv")
        man["members"][m] = rec
    if tso is not None:
        with open(f"{out}/tso_{d}.csv", "w") as f:
            f.write(f"# TSO day-ahead figures for D = {d} (GW) as stored in the lab's generation store (energy-charts public "
                    f"power forecast); ORACLE reference, not a gate input: published on D-1, after the midnight gate. "
                    f"tso_rl_GW = load - wind - solar\n" + tso.to_csv(index=False))
        written.append(f"tso_{d}.csv")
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
    ap.add_argument("--mode", choices=sorted(MODES), default="strict")
    a = ap.parse_args()
    RUNS = MODES[a.mode][0]
    mf = f"{SP}/cf_panel/model_mix.json"
    mix = json.load(open(mf)) if os.path.exists(mf) else {}
    vf = f"{SP}/cf_panel/vintages.json"
    vint = json.load(open(vf)) if os.path.exists(vf) else {"source": "UNRECORDED"}
    commit = lab_commit()
    s, e = date.fromisoformat(a.start), date.fromisoformat(a.end)
    for i in range((e - s).days + 1):
        d = s + timedelta(days=i)
        if not any(os.path.exists(f"{RUNS}/{m}/{d}.npz") for m in a.members.split(",")):
            continue
        man = one_day(d, a.members.split(","), vint, commit, a.mode, mix)
        print(d, "members", sorted(man["members"]), "missing", man["missing_members"])


if __name__ == "__main__":
    main()
