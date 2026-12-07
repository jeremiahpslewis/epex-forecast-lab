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
    fr, allc = {}, base.copy()
    for i, name in enumerate(("app", "champion")):
        df = base.copy()
        for c in ("trees", "timestral", "market", "blend"):
            df[c] = 10.0 + i + {"trees": 0.1, "timestral": 0.2, "market": 0.3, "blend": 0.0}[c]
            allc[f"{name}_{c}"] = df[c]
        fr[name] = df
    return D, fr, allc


def _out(tmp_path, allc, d="2026-12-09"):
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    allc.to_csv(out / f"forecast_{d}_all.csv", index=False)
    return str(out)


def test_meta_policy_in_force_gives_champion_blend(tmp_path):
    """the policy on main (2026-12-07) is champion.blend in every window: A must equal the champion's blend"""
    D, fr, allc = _frames()
    out = _out(tmp_path, allc)
    name, team, rec = policy_run.team_forecast("2026-12-09", out, fr, {"app": True, "champion": True}, D, REPO, sys.executable)
    assert name.startswith("policy:") and rec["source"] == "policy" and rec["policy_id"]
    assert np.allclose(team["blend"], 11.0) and np.allclose(team["trees"], 11.1)   # members are the champion's
    assert list(team.columns) == ["time_utc", "time_local", "source", "trees", "timestral", "market", "blend"]
    assert rec["policy_sha256"] and set(rec["weights_used"]) == {"00-06", "06-10", "10-16", "16-21", "21-24"}
    policy_run.write_record(out, "2026-12-09", rec)
    assert json.load(open(f"{out}/policy_2026-12-09.json"))["policy_id"] == rec["policy_id"]
    assert "fallback" not in policy_run.fallback_note(rec).split(";")[0]


def test_failed_champion_column_is_not_offered(tmp_path):
    """a champion that failed tonight: its columns are withheld, the policy's window fallback goes to app.blend"""
    D, fr, allc = _frames()
    out = _out(tmp_path, allc)
    name, team, rec = policy_run.team_forecast("2026-12-09", out, fr, {"app": True, "champion": False}, D, REPO, sys.executable)
    assert np.allclose(team["blend"], 10.0) and rec["members_from"] == "app"
    assert any("app.blend" in f for f in rec["fallbacks"])


def test_policy_code_failure_falls_back_to_champion(tmp_path):
    D, fr, allc = _frames()
    out = _out(tmp_path, allc)
    fake = tmp_path / "repo"
    (fake / "lab" / "policy").mkdir(parents=True)   # no apply.py: the policy process fails
    name, team, rec = policy_run.team_forecast("2026-12-09", out, fr, {"app": True, "champion": True}, D, str(fake), sys.executable)
    assert name == "champion" and rec["source"] == "fallback-champion" and np.allclose(team["blend"], 11.0)
    name, team, rec = policy_run.team_forecast("2026-12-09", out, fr, {"app": True, "champion": False}, D, str(fake), sys.executable)
    assert name == "app" and np.allclose(team["blend"], 10.0)


def test_out_of_bounds_policy_output_is_refused(tmp_path):
    D, fr, allc = _frames()
    allc["champion_blend"] = 999.0
    out = _out(tmp_path, allc)
    name, _, rec = policy_run.team_forecast("2026-12-09", out, fr, {"app": True, "champion": True}, D, REPO, sys.executable)
    assert name == "champion" and "unusable" in rec["fallbacks"][0]
