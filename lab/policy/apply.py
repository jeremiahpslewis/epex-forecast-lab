"""Build the team forecast A for delivery day D from the members the nightly run computed, under the policy in force.

Interface for EPEX DAILY (docs/DESIGN.md section 1b, docs/META_PROCEDURE.md "Interface with the nightly run"):

    from lab.policy.apply import team_forecast        # or: sys.path.insert(0, "lab/policy"); from apply import ...
    team, info = team_forecast(all_df, day)           # all_df = forecast_<D>_all.csv read with comment="#"

`team` is a float array of the issued blend per quarter hour of D (ct/kWh), `info` a JSON-able dict for the input log:
policy id, sha256 and provenance (from validate.resolve), the weights actually used per window, and every fallback
taken. Rules, in order, per window:

1. Components with weight > 0 whose column is missing or not finite on any quarter hour of the window are dropped and
   the remaining weights renormalised, if the remaining weight is at least MIN_KEPT_WEIGHT.
2. Otherwise the window falls back to champion.blend, and if that is missing too, to app.blend (the existing rule).
3. If neither exists the function raises, and the run's existing failure path applies.

Pure function apart from reading the policy files; deterministic given the CSV and lab/policy/.
"""
from __future__ import annotations

import os
import sys
from datetime import date

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from validate import WINDOW_HOURS, WINDOWS, resolve  # noqa: E402

MIN_KEPT_WEIGHT = 0.5


def column(src_member: str) -> str:
    src, mem = src_member.split(".")
    return f"{src}_{mem}"


def window_masks(all_df: pd.DataFrame) -> dict[str, np.ndarray]:
    t = pd.to_datetime(all_df["time_utc"], utc=True).dt.tz_convert("Europe/Berlin")
    h = t.dt.hour.to_numpy()
    return {w: (h >= lo) & (h < hi) for w, (lo, hi) in WINDOW_HOURS.items()}


def combine(all_df: pd.DataFrame, policy: dict) -> tuple[np.ndarray, dict]:
    masks = window_masks(all_df)
    out = np.full(len(all_df), np.nan)
    used, fallbacks = {}, []
    for w in WINDOWS:
        m = masks[w]
        if not m.any():
            continue
        wts = dict(policy["team"][w])
        ok = {}
        for k, v in wts.items():
            c = column(k)
            if c in all_df and np.isfinite(all_df.loc[m, c].to_numpy(float)).all():
                ok[k] = v
            else:
                fallbacks.append(f"{w}: {k} missing or not finite, dropped")
        kept = sum(ok.values())
        if kept < MIN_KEPT_WEIGHT - 1e-9:
            for fb in ("champion.blend", "app.blend"):
                c = column(fb)
                if c in all_df and np.isfinite(all_df.loc[m, c].to_numpy(float)).all():
                    ok = {fb: 1.0}
                    fallbacks.append(f"{w}: kept weight {kept:.3f} < {MIN_KEPT_WEIGHT}, window falls back to {fb}")
                    break
            else:
                raise RuntimeError(f"window {w}: neither the policy's components nor champion/app blends are usable")
        s = sum(ok.values())
        ok = {k: v / s for k, v in ok.items()}
        out[m] = sum(v * all_df.loc[m, column(k)].to_numpy(float) for k, v in ok.items())
        used[w] = {k: round(v, 6) for k, v in ok.items()}
    if not np.isfinite(out).all():
        raise RuntimeError("team forecast has non-finite quarter hours")
    return out, {"weights_used": used, "fallbacks": fallbacks}


def team_forecast(all_df: pd.DataFrame, day: date, active: str | None = None, hdir: str | None = None):
    kw = {k: v for k, v in (("active", active), ("hdir", hdir)) if v}
    policy, prov = resolve(day, **kw)
    arr, info = combine(all_df, policy)
    return arr, {"policy_id": policy["policy_id"], "policy_sha256": prov["sha256"], "provenance": prov, **info}
