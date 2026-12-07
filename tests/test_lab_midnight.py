"""Midnight issue time (2026-12-07): the gate helpers and the policy fallback chain of lab/live/policy_run.py."""
import ast
import json
import os
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, f"{REPO}/lab/live")
import policy_run  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")


def _load_funcs(path, names):
    """the named top-level functions of a lab script, without running the script (it needs the scratch environments)"""
    tree = ast.parse(open(path).read())
    mod = ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names], type_ignores=[])
    ns = {"pd": pd, "np": np, "date": date, "datetime": datetime, "timedelta": timedelta, "TZ": TZ}
    exec(compile(mod, path, "exec"), ns)
    return ns


HARNESS = _load_funcs(f"{REPO}/lab/harness/faithful_bt.py", {"gate_of", "run_day_of", "wanted_k"})
HARNESS["GATE_KIND"] = "midnight"
LIVE = _load_funcs(f"{REPO}/lab/live/live_forecast.py", {"gate_of"})


@pytest.mark.parametrize("d, kind, want", [
    (date(2026, 12, 9), "midnight", "2026-12-07 23:00"),    # CET
    (date(2026, 12, 9), "noon", "2026-12-08 11:00"),
    (date(2026, 7, 2), "midnight", "2026-06-30 22:00"),     # CEST
    (date(2026, 3, 30), "midnight", "2026-03-28 23:00"),    # D-1 = 03-29 is the spring DST day; its midnight is still CET
    (date(2026, 10, 26), "midnight", "2026-10-24 22:00"),   # D-1 = 10-25 is the autumn DST day; its midnight is CEST
])
def test_gate_of(d, kind, want):
    for g in (HARNESS["gate_of"](d, kind), LIVE["gate_of"](d, kind)):
        assert g == pd.Timestamp(want, tz="UTC")


def test_run_day_and_strict_vintages_at_midnight():
    d = date(2026, 12, 9)
    assert HARNESS["run_day_of"](d, "midnight") == date(2026, 12, 7)
    assert HARNESS["run_day_of"](d, "noon") == date(2026, 12, 8)
    D = pd.date_range("2026-12-08 23:00", periods=96, freq="15min", tz="UTC")
    lat = pd.Timedelta(hours=6)
    k_mid = HARNESS["wanted_k"](D, HARNESS["gate_of"](d, "midnight"), "strict", lat, None)
    k_noon = HARNESS["wanted_k"](D, HARNESS["gate_of"](d, "noon"), "strict", lat, None)
    # noon: d1 up to valid D-1 23:00 + 6 h... midnight: no slot of D is d1 any more, the evening of D is d3
    assert set(k_noon) == {1, 2} and set(k_mid) == {2, 3}
    assert (k_mid >= k_noon).all()
    k_d1 = HARNESS["wanted_k"](D, None, "d1", lat, HARNESS["run_day_of"](d, "midnight"))
    assert set(k_d1) == {2}


def _frames(n=96):
    D = pd.date_range("2026-12-08 23:00", periods=n, freq="15min", tz="UTC")
    base = pd.DataFrame({"time_utc": D.strftime("%Y-%m-%dT%H:%MZ"), "time_local": D.tz_convert(TZ).strftime("%Y-%m-%dT%H:%M%z")})
    fr = {}
    for i, name in enumerate(("app", "champion")):
        df = base.copy()
        for c in ("trees", "timestral", "market", "blend"):
            df[c] = 10.0 + i
        fr[name] = df
    return D, fr


def _repo(tmp_path, validator=None, active=None):
    repo = tmp_path / "repo"
    (repo / "lab" / "policy").mkdir(parents=True)
    if validator is not None:
        (repo / "lab" / "policy" / "validate.py").write_text(validator)
    if active is not None:
        (repo / "lab" / "policy" / "active.json").write_text(json.dumps(active))
    out = tmp_path / "out"
    out.mkdir()
    sp = tmp_path / "sp"
    sp.mkdir()
    return str(repo), str(out), str(sp)


GOOD = '''
import argparse, json, sys
import pandas as pd
ap = argparse.ArgumentParser(); ap.add_argument("cmd"); ap.add_argument("--policy"); ap.add_argument("--day")
ap.add_argument("--forecasts"); ap.add_argument("--out"); a = ap.parse_args()
p = json.load(open(a.policy))
if a.cmd == "check":
    ok = p.get("w") is not None
    print(json.dumps({"ok": ok, "errors": [] if ok else ["no w"], "policy_id": p.get("id"), "requires": ["app", "champion"]}))
    sys.exit(0 if ok else 1)
f = {r: pd.read_csv(f"{a.forecasts}/forecast_{a.day}_{r}.csv", comment="#") for r in ("app", "champion")}
out = f["champion"][["time_utc"]].copy()
out["blend"] = p["w"] * f["app"]["blend"] + (1 - p["w"]) * f["champion"]["blend"]
out.to_csv(a.out, index=False)
'''


def _write(out, d, fr):
    for n, df in fr.items():
        df.to_csv(f"{out}/forecast_{d}_{n}.csv", index=False)


def test_builtin_champion_without_policy(tmp_path):
    repo, out, sp = _repo(tmp_path)
    D, fr = _frames()
    name, team, rec = policy_run.team_forecast("2026-12-09", out, fr, {"app": True, "champion": True}, D, repo, sp, sys.executable)
    assert name == "champion" and rec["source"] == "builtin" and (team["blend"] == 11.0).all()
    assert rec["attempts"][0]["source"] == "active"


def test_active_policy_applied_and_remembered(tmp_path):
    repo, out, sp = _repo(tmp_path, GOOD, {"id": "p1", "w": 0.25})
    D, fr = _frames()
    _write(out, "2026-12-09", fr)
    name, team, rec = policy_run.team_forecast("2026-12-09", out, fr, {"app": True, "champion": True}, D, repo, sp, sys.executable)
    assert name == "policy:p1" and rec["source"] == "active"
    assert np.allclose(team["blend"], 0.25 * 10 + 0.75 * 11)
    assert json.load(open(f"{sp}/policy/last_valid.json"))["w"] == 0.25
    policy_run.write_record(out, "2026-12-09", rec)
    assert json.load(open(f"{out}/policy_2026-12-09.json"))["policy_id"] == "p1"


def test_invalid_active_falls_back_to_previous_then_champion(tmp_path):
    repo, out, sp = _repo(tmp_path, GOOD, {"id": "bad"})
    D, fr = _frames()
    _write(out, "2026-12-09", fr)
    ok = {"app": True, "champion": True}
    name, team, rec = policy_run.team_forecast("2026-12-09", out, fr, ok, D, repo, sp, sys.executable)
    assert name == "champion" and "rejected" in rec["attempts"][0]["result"]
    os.makedirs(f"{sp}/policy", exist_ok=True)
    json.dump({"id": "old", "w": 1.0}, open(f"{sp}/policy/last_valid.json", "w"))
    name, team, rec = policy_run.team_forecast("2026-12-09", out, fr, ok, D, repo, sp, sys.executable)
    assert name == "policy:old" and rec["source"] == "previous" and (team["blend"] == 10.0).all()


def test_policy_output_out_of_bounds_and_missing_validator(tmp_path):
    repo, out, sp = _repo(tmp_path, GOOD, {"id": "huge", "w": 100.0})
    D, fr = _frames()
    _write(out, "2026-12-09", fr)
    name, _, rec = policy_run.team_forecast("2026-12-09", out, fr, {"app": True, "champion": True}, D, repo, sp, sys.executable)
    assert name == "champion" and "outside" in rec["attempts"][0]["result"]
    repo2, out2, sp2 = _repo(tmp_path / "b", None, {"id": "x", "w": 0.5})
    name, _, rec = policy_run.team_forecast("2026-12-09", out2, fr, {"app": True, "champion": False}, D, repo2, sp2, sys.executable)
    assert name == "app" and "never read without it" in rec["attempts"][0]["result"]
