"""Tests of the EPEX META policy validator, resolver, team-forecast builder and top-line reader (lab/policy/)."""
import copy
import json
import os
import sys
from datetime import date

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lab", "policy"))
import apply as pa  # noqa: E402
import topline as tl  # noqa: E402
import validate as pv  # noqa: E402

W = pv.WINDOWS


@pytest.fixture(autouse=True)
def team_scored(monkeypatch, request):
    # the rate-limit tests assume the scorer already scores the team forecast; one test checks the guard itself
    monkeypatch.setattr(pv, "TEAM_SCORED", "guard" not in request.node.name)


def test_team_scored_guard():
    p = base("2027-01-10", "2027-01-12")
    p["team"]["16-21"] = {"champion.blend": 0.95, "matched.blend": 0.05}
    assert any("TEAM_SCORED" in x for x in pv.validate(p, [base()]))
    assert pv.validate(base("2027-01-10", "2027-01-12"), [base()]) == []


def base(pid="2026-12-07", d="2026-12-08"):
    p = pv.champion_policy()
    p.update(policy_id=pid, first_delivery_day=d, log_ref=f"docs/META_LOG.md#{pid}")
    return p


def write(dirpath, name, p):
    os.makedirs(dirpath, exist_ok=True)
    with open(os.path.join(dirpath, name), "w") as f:
        json.dump(p, f)


def test_repo_policy_valid():
    with open(pv.ACTIVE) as f:
        p = json.load(f)
    assert pv.validate(p) == []
    assert pv.is_champion_weights(p)


def test_schema_matches_constants():
    with open(os.path.join(os.path.dirname(pv.ACTIVE), "schema.json")) as f:
        s = json.load(f)
    assert s["properties"]["schema_version"]["const"] == pv.SCHEMA_VERSION
    assert s["properties"]["a_version"]["maximum"] == pv.A_VERSION
    assert sorted(s["properties"]["team"]["required"]) == sorted(W)
    assert s["properties"]["tuned"]["properties"]["train_days"]["minimum"] == pv.TUNED_BOUNDS["train_days"][0]


@pytest.mark.parametrize("mut,msg", [
    (lambda p: p.update(extra=1), "unknown keys"),
    (lambda p: p.pop("team"), "missing key"),
    (lambda p: p.update(a_version=pv.A_VERSION + 1), "a_version"),
    (lambda p: p.update(a_version=pv.A_VERSION - 1), "a_version"),
    (lambda p: p["team"].pop("06-10"), "exactly the windows"),
    (lambda p: p["team"].__setitem__("06-10", {"upstream.blend": 1.0}), "unknown component"),
    (lambda p: p["team"].__setitem__("06-10", {"champion.blend": 0.9}), "sum to"),
    (lambda p: p["team"].__setitem__("06-10", {"champion.blend": 0.503, "app.blend": 0.497}), "multiple of"),
    (lambda p: p["team"].__setitem__("06-10", {"champion.blend": float("nan")}), "finite"),
    (lambda p: p["team"].__setitem__("06-10", {"champion.blend": 1.0, "app.blend": 0.0}), "outside"),
    (lambda p: p["shadows"].__setitem__("matched", "yes"), "boolean"),
    (lambda p: p["tuned"].__setitem__("train_days", 545), "grid"),
    (lambda p: p["tuned"].__setitem__("timestral_context", 1000), "timestral_context"),
    (lambda p: p.update(log_ref="elsewhere"), "log_ref"),
])
def test_syntax_errors(mut, msg):
    p = base()
    mut(p)
    e = pv.validate(p, [])
    assert e and any(msg in x for x in e), e


def test_record_length_and_rate_limits():
    h0 = base()
    # matched has too little midnight-gate record on 2026-12-20
    p = base("2026-12-13", "2026-12-20")
    p["team"]["16-21"] = {"champion.blend": 0.95, "matched.blend": 0.05}
    assert any("days of record" in x for x in pv.validate(p, [h0]))
    # with 28+ days of record a 0.05 move is fine
    p = base("2027-01-10", "2027-01-12")
    p["team"]["16-21"] = {"champion.blend": 0.95, "matched.blend": 0.05}
    assert pv.validate(p, [h0]) == []
    # 0.10 in one step is too fast
    q = copy.deepcopy(p)
    q["team"]["16-21"] = {"champion.blend": 0.9, "matched.blend": 0.1}
    assert any("previous policy" in x for x in pv.validate(q, [h0]))
    # 0.05 + 0.05 one week apart is fine; a third 0.05 within 28 days exceeds 0.10
    p2 = base("2027-01-17", "2027-01-19")
    p2["team"]["16-21"] = {"champion.blend": 0.9, "matched.blend": 0.1}
    assert pv.validate(p2, [h0, p]) == []
    p3 = base("2027-01-24", "2027-01-26")
    p3["team"]["16-21"] = {"champion.blend": 0.85, "matched.blend": 0.15}
    assert any("days earlier" in x for x in pv.validate(p3, [h0, p, p2]))
    # cadence: two changes within 6 days
    p4 = base("2027-01-13", "2027-01-15")
    p4["team"]["16-21"] = {"champion.blend": 0.9, "matched.blend": 0.1}
    assert any("days after the previous" in x for x in pv.validate(p4, [h0, p]))
    # reverting to the champion is always allowed
    r = base("2027-01-20-revert", "2027-01-21")
    assert pv.validate(r, [h0, p, p2]) == []


def test_blend_equals_thirds_for_rate_limit():
    h0 = base()
    p = base("2027-01-10", "2027-01-12")
    p["team"]["00-06"] = {"champion.trees": 0.335, "champion.timestral": 0.33, "champion.market": 0.335}
    assert pv.validate(p, [h0]) == []


def test_shadow_switch_rules():
    h0 = base()
    p = base("2027-01-10", "2027-01-12")
    p["shadows"]["matched"] = False
    assert pv.validate(p, [h0]) == []
    q = base("2027-01-17", "2027-01-19")
    q["team"]["16-21"] = {"champion.blend": 0.95, "matched.blend": 0.05}
    q["shadows"]["matched"] = False
    assert any("switched off" in x for x in pv.validate(q, [h0, p]))
    q["shadows"]["matched"] = True   # switched back on: record restarts
    assert any("days of record" in x for x in pv.validate(q, [h0, p]))
    t = base("2027-01-10", "2027-01-12")
    t["shadows"]["tuned"] = True
    assert any("not implemented" in x for x in pv.validate(t, [h0]))
    t = base("2027-01-10", "2027-01-12")
    t["tuned"]["train_days"] = 360
    assert any("defaults" in x for x in pv.validate(t, [h0]))


def test_resolve_fallbacks(tmp_path):
    hd = str(tmp_path / "history")
    act = str(tmp_path / "active.json")
    h0 = base()
    write(hd, "2026-12-07.json", h0)
    good = base("2027-01-10", "2027-01-12")
    good["team"]["16-21"] = {"champion.blend": 0.95, "matched.blend": 0.05}
    write(hd, "2027-01-10.json", good)
    write(str(tmp_path), "active.json", good)
    p, prov = pv.resolve(date(2027, 1, 13), act, hd)
    assert prov["source"] == "active" and p["policy_id"] == "2027-01-10"
    p, prov = pv.resolve(date(2027, 1, 5), act, hd)        # before active starts: the history entry in force
    assert prov["source"] == "history" and p["policy_id"] == "2026-12-07"
    bad = copy.deepcopy(good)
    bad["policy_id"] = "2027-01-17"
    bad["first_delivery_day"] = "2027-01-19"
    bad["team"]["16-21"] = {"champion.blend": 0.5, "matched.blend": 0.5}
    write(str(tmp_path), "active.json", bad)
    p, prov = pv.resolve(date(2027, 1, 20), act, hd)
    assert prov["source"] == "fallback:previous" and p["policy_id"] == "2027-01-10" and prov["errors"]
    with open(act, "w") as f:
        f.write("{not json")
    p, prov = pv.resolve(date(2027, 1, 20), act, hd)
    assert prov["source"] == "fallback:previous"
    p, prov = pv.resolve(date(2027, 1, 20), act, str(tmp_path / "none"))
    assert prov["source"] == "fallback:champion" and pv.is_champion_weights(p)


def frame(day="2027-01-12"):
    D = pd.date_range(pd.Timestamp(day, tz="Europe/Berlin"), periods=96, freq="15min").tz_convert("UTC")
    df = pd.DataFrame({"time_utc": D.strftime("%Y-%m-%dT%H:%MZ")})
    for src, lvl in (("app", 10.0), ("champion", 20.0), ("matched", 30.0)):
        for m in ("trees", "timestral", "market", "blend"):
            df[f"{src}_{m}"] = lvl
    return df


def test_combine_and_fallbacks():
    p = base()
    p["team"]["16-21"] = {"champion.blend": 0.9, "matched.blend": 0.1}
    p["team"]["21-24"] = {"champion.blend": 0.4, "matchedifs.blend": 0.6}
    df = frame()
    out, info = pa.combine(df, p)
    h = pd.to_datetime(df.time_utc, utc=True).dt.tz_convert("Europe/Berlin").dt.hour
    assert np.allclose(out[(h >= 16) & (h < 21)], 21.0)
    assert np.allclose(out[h < 16], 20.0)
    assert np.allclose(out[h >= 21], 20.0) and any("falls back" in x for x in info["fallbacks"])
    p["team"]["21-24"] = {"champion.blend": 0.6, "matchedifs.blend": 0.4}
    out, info = pa.combine(df, p)
    assert np.allclose(out[h >= 21], 20.0) and info["weights_used"]["21-24"] == {"champion.blend": 1.0}
    df2 = df.drop(columns=[c for c in df if c.startswith("champion_")])
    out, info = pa.combine(df2, pv.champion_policy())
    assert np.allclose(out, 10.0)


def test_combine_dst_day():
    df = frame("2027-03-28")   # 92 quarter hours in Berlin; frame() builds 96 steps, enough for the mask test
    out, _ = pa.combine(df, pv.champion_policy())
    assert np.isfinite(out).all()


def test_eb_cs_behaviour():
    rng = np.random.default_rng(0)
    al = tl.alpha_k(1)
    assert abs(al - 0.10 * 6 / np.pi ** 2) < 1e-12
    cs = tl.eb_cs(list(rng.normal(-0.17, 0.08, 40)), al)
    assert cs[-1][1] < 0                     # a 0.17 gain shows within 40 blocks (median about 30, docs/DESIGN.md 1b)
    cs0 = tl.eb_cs(list(rng.normal(0.0, 0.08, 40)), al)
    assert cs0[-1][0] < 0 < cs0[-1][1]
    assert all(lo <= hi for lo, hi in cs0)
    assert all(cs0[i + 1][1] - cs0[i + 1][0] <= cs0[i][1] - cs0[i][0] + 1e-12 for i in range(39))


def test_block_means():
    rows = [(date(2026, 12, 9 + i), 0.1) for i in range(15)]
    bm = tl.block_means(rows, date(2026, 12, 9))
    assert [b[2] for b in bm] == [7, 7]


def test_history_of_earlier_versions(tmp_path):
    hd = str(tmp_path / "history")
    old = base()
    old["a_version"] = pv.A_VERSION - 1
    write(hd, "2026-12-07.json", old)
    assert pv.check_syntax(old, historic=True) == [] and pv.check_syntax(old) != []
    assert [h["policy_id"] for h in pv.valid_history(hd)] == ["2026-12-07"]
    p, prov = pv.resolve(date(2026, 12, 20), str(tmp_path / "missing.json"), hd)
    assert prov["source"] == "fallback:previous" and p["policy_id"] == "2026-12-07"


def test_topline_skips_short_rows(tmp_path):
    f = tmp_path / "s.csv"
    f.write_text("day,part,team_blend,champion_blend\n2026-12-15,prices,1.0,1.1\n2026-12-15,rl,2.0\n")
    import subprocess
    r = subprocess.run([sys.executable, tl.__file__, str(f), "--start", "2026-12-15"], capture_output=True, text=True)
    assert r.returncode == 0 and "1 scored days" in r.stdout
