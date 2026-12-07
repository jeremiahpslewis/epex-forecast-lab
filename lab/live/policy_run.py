"""The issued team forecast, produced according to the policy file lab/policy/active.json (owned by EPEX META).

The policy is read only through META's validator, lab/policy/validate.py, run as a separate process with a time limit
(it can neither stop nor delay the issue for long). Proposed interface (to be agreed with META through the coordinator):

  validate.py check --policy FILE
      prints one JSON object {"ok": bool, "errors": [str], "policy_id": str, "requires": [run names]}; exit 0 iff ok
  validate.py apply --policy FILE --day D --forecasts DIR --out CSV
      reads DIR/forecast_<D>_<run>.csv for the runs it requires (columns time_utc, time_local, trees, timestral, market,
      blend; '#' header lines) and writes CSV with time_utc and blend (ct/kWh), optionally trees, timestral, market;
      no network, at most POLICY_TIMEOUT_S seconds; exit 0 on success

Order of attempts, each logged (DESIGN section 7, fail-safe):
  1. active    lab/policy/active.json through the validator (check, then apply);
  2. previous  the last policy that was valid and applied: $LAB_SP/policy/last_valid.json, else the newest
               forecasts/<D'>/policy_<D'>.json in the data repository (--data or EPEX_DATA_DIR) whose source was a policy file;
  3. champion  the frozen champion's forecast (37978d1, rl base) as it is: the built-in policy until META delivers;
  4. app       the deployed app path, if the champion failed.
A policy result is used only if it has one finite value per quarter hour of D, inside -50..400 ct/kWh.
The policy used is written next to the forecast as policy_<D>.json (hashed in SHA256SUMS, exported with it), so the
record shows for every issued day which settings produced it.
"""
import hashlib
import json
import os
import shutil
import subprocess

import numpy as np
import pandas as pd

POLICY_TIMEOUT_S = 60
BUILTIN = {"policy_id": "builtin-champion", "kind": "champion",
           "note": "team forecast = the frozen champion (37978d1, rl base); built in until EPEX META delivers a policy"}


def _sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _run(cmd, cwd, env):
    p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=POLICY_TIMEOUT_S)
    return p.returncode, p.stdout, p.stderr


def _usable(df: pd.DataFrame, D: pd.DatetimeIndex, bounds) -> str | None:
    if "time_utc" not in df or "blend" not in df:
        return "output lacks time_utc or blend"
    t = pd.to_datetime(df["time_utc"], utc=True)
    if len(df) != len(D) or not (t.to_numpy() == D.to_numpy()).all():
        return f"output index does not match D ({len(df)} rows)"
    b = pd.to_numeric(df["blend"], errors="coerce").to_numpy(float)
    if not (np.isfinite(b).all() and (b >= bounds[0]).all() and (b <= bounds[1]).all()):
        return f"output not finite or outside {bounds} ct/kWh"
    return None


def _previous(sp: str, data: str | None, d) -> str | None:
    fn = f"{sp}/policy/last_valid.json"
    if os.path.exists(fn):
        return fn
    if data and os.path.isdir(f"{data}/forecasts"):
        for day in sorted(os.listdir(f"{data}/forecasts"), reverse=True):
            if day >= str(d):
                continue
            f = f"{data}/forecasts/{day}/policy_{day}.json"
            if os.path.exists(f):
                try:
                    rec = json.load(open(f))
                except ValueError:
                    continue
                if rec.get("source") in ("active", "previous") and isinstance(rec.get("policy"), dict):
                    return f
    return None


def team_forecast(d, out: str, frames: dict, ok: dict, D: pd.DatetimeIndex, repo: str, sp: str, py: str,
                  bounds=(-50.0, 400.0), data: str | None = None) -> tuple[str, pd.DataFrame, dict]:
    """returns (source label, team frame with time_utc, time_local, source, trees, timestral, market, blend, policy record)"""
    data = data or os.environ.get("EPEX_DATA_DIR")
    pdir = f"{repo}/lab/policy"
    validator, active = f"{pdir}/validate.py", f"{pdir}/active.json"
    env = dict(os.environ, LAB_SP=sp, PYTHONDONTWRITEBYTECODE="1")
    attempts = []
    base = frames[next(iter(frames))][["time_utc", "time_local"]].copy()

    def from_policy(label, pfile):
        rec = {"source": label, "file": os.path.relpath(pfile, repo) if pfile.startswith(repo) else os.path.basename(pfile),
               "sha256": _sha(pfile)}
        try:
            policy = json.load(open(pfile))
            if label == "previous" and "policy" in policy and "source" in policy:   # a stored record: unwrap it
                policy = policy["policy"]
            tmp = f"{out}/.policy_check.json"
            with open(tmp, "w") as f:
                json.dump(policy, f, indent=1)
            rc, so, se = _run([py, validator, "check", "--policy", tmp], pdir, env)
            try:
                chk = json.loads(so.strip().splitlines()[-1]) if so.strip() else {}
            except ValueError:
                chk = {}
            rec["check"] = {"exit": rc, **{k: chk.get(k) for k in ("ok", "errors", "policy_id", "requires")}}
            if rc != 0 or chk.get("ok") is not True:
                raise RuntimeError(f"validator rejected it: exit {rc}, errors {chk.get('errors') or se.strip()[-300:]}")
            missing = [r for r in (chk.get("requires") or []) if not ok.get(r)]
            if missing:
                raise RuntimeError(f"required runs failed or missing: {missing}")
            res = f"{out}/.policy_team.csv"
            if os.path.exists(res):
                os.remove(res)
            rc, so, se = _run([py, validator, "apply", "--policy", tmp, "--day", str(d), "--forecasts", out, "--out", res], pdir, env)
            if rc != 0 or not os.path.exists(res):
                raise RuntimeError(f"apply failed: exit {rc}: {(se or so).strip()[-300:]}")
            df = pd.read_csv(res, comment="#")
            why = _usable(df, D, bounds)
            if why:
                raise RuntimeError(why)
            team = base.copy()
            for c in ("trees", "timestral", "market", "blend"):
                team[c] = np.round(pd.to_numeric(df[c], errors="coerce").to_numpy(float), 4) if c in df else np.nan
            rec |= {"policy_id": chk.get("policy_id"), "policy": policy}
            os.makedirs(f"{sp}/policy", exist_ok=True)
            with open(f"{sp}/policy/last_valid.json", "w") as f:
                json.dump(policy, f, indent=1)
            return team, rec
        finally:
            for f in (f"{out}/.policy_check.json", f"{out}/.policy_team.csv"):
                if os.path.exists(f):
                    os.remove(f)

    for label, pfile in (("active", active if os.path.exists(active) else None), ("previous", None)):
        if label == "previous":
            pfile = _previous(sp, data, d)
        if pfile is None:
            attempts.append({"source": label, "result": "no policy file" if label == "previous" else "lab/policy/active.json absent"})
            continue
        if not os.path.exists(validator):
            attempts.append({"source": label, "result": "lab/policy/validate.py absent: a policy file is never read without it"})
            continue
        try:
            team, rec = from_policy(label, pfile)
            rec["attempts"] = attempts
            name = f"policy:{rec.get('policy_id') or label}"
            team.insert(2, "source", name)
            return name, team, rec
        except (Exception, subprocess.TimeoutExpired) as e:  # noqa: BLE001 - any failure falls back, logged
            attempts.append({"source": label, "file": os.path.basename(pfile), "result": f"FAILED: {str(e)[:400]}"})
    for name in ("champion", "app"):
        if ok.get(name):
            team = frames[name].copy()
            team.insert(2, "source", name)
            rec = {"source": "builtin" if name == "champion" else "fallback-app", "policy_id": BUILTIN["policy_id"],
                   "policy": BUILTIN, "attempts": attempts}
            if name == "app":
                rec["attempts"].append({"source": "champion", "result": "champion failed or missed its hard stop"})
            return name, team, rec
    raise RuntimeError("no forecast succeeded")


def fallback_note(rec: dict) -> str:
    """one line for the input log: which policy produced the team forecast and every fallback on the way"""
    tries = "; ".join(f"{a['source']}: {a['result']}" for a in rec.get("attempts", []))
    return f"policy {rec.get('policy_id')} (source {rec.get('source')})" + (f"; before it: {tries}" if tries else "")


def write_record(out: str, d, rec: dict):
    """policy_<D>.json next to the forecast (hashed and exported with it)"""
    keep = {k: rec.get(k) for k in ("source", "policy_id", "file", "sha256", "check", "attempts", "policy")}
    tmp = f"{out}/policy_{d}.json.tmp"
    with open(tmp, "w") as f:
        json.dump(keep, f, indent=1, default=str)
        f.write("\n")
    shutil.move(tmp, f"{out}/policy_{d}.json")
