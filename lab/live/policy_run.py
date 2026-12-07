"""The issued team forecast A for D, built by EPEX META's policy code (lab/policy/apply.team_forecast, which resolves the
policy in force through lab/policy/validate.resolve; docs/META_PROCEDURE.md, "Interface with the nightly run").
This module never reads lab/policy/active.json itself.

META's functions run in a separate process with a time limit (POLICY_TIMEOUT_S), so a hang or crash in policy code can
neither stop nor delay the issue for long. Inside META's code the fallback chain is: active policy -> the policy in force
from lab/policy/history/ -> the built-in champion policy; per window a failed component falls back to champion.blend,
then app.blend. On this side, if the policy process fails or its output is unusable (not one finite value per quarter
hour of D inside the auction limits), the team forecast is the frozen champion, else the app; that fallback is logged.

Output, as agreed: team_forecast_<D>.csv keeps its layout, blend = A, source = policy:<policy_id>, member columns =
the champion's (the app's if the champion failed); policy_<D>.json holds the policy block (policy_id, policy_sha256,
the resolver's provenance, the weights used per window, the fallbacks) and the policy itself, hashed in SHA256SUMS.
"""
import json
import os
import subprocess

import numpy as np
import pandas as pd

POLICY_TIMEOUT_S = 60
_CHILD = r'''
import json, sys
from datetime import date
import pandas as pd
sys.path.insert(0, sys.argv[1])
from apply import team_forecast
from validate import resolve
d = date.fromisoformat(sys.argv[3])
all_df = pd.read_csv(sys.argv[2], comment="#")
bad = json.loads(sys.argv[5])   # runs that failed or were out of bounds tonight: their columns are not offered to the policy
all_df = all_df[[c for c in all_df.columns if not any(c.startswith(b + "_") for b in bad)]]
arr, info = team_forecast(all_df, d)
policy, _ = resolve(d)
json.dump({"team": [float(x) for x in arr], "info": info, "policy": policy}, open(sys.argv[4], "w"), default=str)
'''


def team_forecast(d, out: str, frames: dict, ok: dict, D: pd.DatetimeIndex, repo: str, py: str,
                  bounds=(-50.0, 400.0)) -> tuple[str, pd.DataFrame, dict]:
    """(source label, team frame: time_utc, time_local, source, trees, timestral, market, blend; policy record)"""
    members = next((n for n in ("champion", "app") if ok.get(n) and n in frames), None)
    if members is None:
        raise RuntimeError("neither champion nor app succeeded")
    team = frames[members].copy()
    res = f"{out}/.policy_result.json"
    rec: dict = {"members_from": members}
    try:
        if os.path.exists(res):
            os.remove(res)
        p = subprocess.run([py, "-c", _CHILD, f"{repo}/lab/policy", f"{out}/forecast_{d}_all.csv", str(d), res,
                            json.dumps(sorted(n for n, v in ok.items() if not v))],
                           cwd=f"{repo}/lab/policy", capture_output=True, text=True, timeout=POLICY_TIMEOUT_S,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        if p.returncode != 0 or not os.path.exists(res):
            raise RuntimeError(f"policy process exit {p.returncode}: {(p.stderr or p.stdout).strip()[-400:]}")
        r = json.load(open(res))
        a = np.asarray(r["team"], dtype=float)
        if len(a) != len(D) or not np.isfinite(a).all() or (a < bounds[0]).any() or (a > bounds[1]).any():
            raise RuntimeError(f"policy output unusable: {len(a)} values for {len(D)} quarter hours, finite and in {bounds}: "
                               f"{bool(np.isfinite(a).all() and (a >= bounds[0]).all() and (a <= bounds[1]).all())}")
        info = r["info"]
        team["blend"] = np.round(a, 4)
        name = f"policy:{info['policy_id']}"
        rec |= {"source": "policy", **info, "policy": r["policy"]}
    except (Exception, subprocess.TimeoutExpired) as e:  # noqa: BLE001 - any failure: the frozen champion, else the app
        name = members
        rec |= {"source": f"fallback-{members}", "policy_id": None,
                "fallbacks": [f"policy code failed, team forecast = {members}: {str(e)[:400]}"]}
    finally:
        if os.path.exists(res):
            os.remove(res)
    team.insert(2, "source", name)
    return name, team, rec


def fallback_note(rec: dict) -> str:
    """one line for the input log and the CSV header"""
    fb = rec.get("fallbacks") or []
    prov = rec.get("provenance") or {}
    src = prov.get("source") or prov.get("from") or rec.get("source")
    return (f"policy {rec.get('policy_id')} (resolved from {src}; sha256 {str(rec.get('policy_sha256'))[:12]}); "
            f"members from {rec.get('members_from')}" + (f"; fallbacks: {'; '.join(map(str, fb))}" if fb else "; no fallback"))


def write_record(out: str, d, rec: dict):
    """policy_<D>.json next to the forecast (hashed in SHA256SUMS and exported with it)"""
    tmp = f"{out}/policy_{d}.json.tmp"
    with open(tmp, "w") as f:
        json.dump(rec, f, indent=1, default=str)
        f.write("\n")
    os.replace(tmp, f"{out}/policy_{d}.json")
