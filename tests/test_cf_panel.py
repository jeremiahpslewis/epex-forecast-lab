"""CF-PANEL loader and CSV builder (lab/research/cf/panel): offline, synthetic prices, no network."""
import os
import sys
from datetime import date

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lab", "research", "cf", "panel"))
import load_panel as lp  # noqa: E402


def synthetic_prices(first: date, last: date) -> pd.Series:
    idx = pd.date_range(lp.day_index(first)[0], lp.day_index(last)[-1], freq="15min")
    return pd.Series(10 + np.arange(len(idx)) * 0.01, index=idx)


def write_member(data, d, member, values, cols=("trees", "timestral", "market", "blend"), mode="strict"):
    idx = lp.day_index(d)
    df = pd.DataFrame({"time_utc": idx.strftime("%Y-%m-%dT%H:%MZ"), "time_local": idx.tz_convert(lp.TZ).strftime("%Y-%m-%dT%H:%M%z")})
    for i, c in enumerate(cols):
        df[c] = values + i
    if "trees" in cols:
        df["rl_trees_GW"] = 40.0
    p = f"{data}/{lp.PANEL_DIRS[mode]}/{d}"
    os.makedirs(p, exist_ok=True)
    with open(f"{p}/forecast_{d}_{member}.csv", "w") as f:
        f.write(f"# DE day-ahead forecast for {d} (BACKTEST, midnight gate)\n# gate x\n" + df.to_csv(index=False))


@pytest.fixture
def panel(tmp_path, monkeypatch):
    data = tmp_path / "data"
    monkeypatch.setenv("CF_PANEL_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(lp, "_fetch_prices", synthetic_prices)
    days = [date(2026, 10, 24), date(2026, 10, 25), date(2026, 10, 26)]   # 10-25: the 100-slot DST day
    for d in days:
        n = len(lp.day_index(d))
        write_member(str(data), d, "champion", np.full(n, 20.0))
        write_member(str(data), d, "upstream", np.full(n, 30.0), cols=("blend",))
        write_tso_and_manifest(str(data), d)
    write_member(str(data), days[0], "champion", np.full(len(lp.day_index(days[0])), 50.0), mode="live_like")
    return str(data), days


def write_tso_and_manifest(data, d):
    import json
    idx = lp.day_index(d)
    p = f"{data}/{lp.PANEL_DIRS['strict']}/{d}"
    t = pd.DataFrame({"time_utc": idx.strftime("%Y-%m-%dT%H:%MZ"), "tso_wind_GW": 10.0, "tso_solar_GW": 2.0,
                      "tso_load_GW": 50.0, "tso_rl_GW": 38.0})
    with open(f"{p}/tso_{d}.csv", "w") as f:
        f.write("# TSO oracle\n" + t.to_csv(index=False))
    man = {"D": str(d), "weather_mode": "strict", "weather_vintage_source": "s3",
           "weather_model_mix_DE": {"shares": {"dwd_icon_eu": 0.75, "dwd_icon_d2": 0.25}, "icon_share": 1.0},
           "members": {"champion": {"gate": "g", "cutoff": "c"}, "upstream": {}}, "missing_members": ["matched"]}
    json.dump(man, open(f"{p}/manifest_{d}.json", "w"))


def test_wide_layout(panel):
    data, days = panel
    P = lp.load_panel(data)
    assert P.index.names == ["day", "qh"]
    for c in ("actual", "hour_local", "champion.trees", "champion.blend", "upstream.blend", "naive",
              "champion.rl_trees_GW", "tso_rl_GW"):
        assert c in P.columns, c
    assert len(P.loc[date(2026, 10, 25)]) == 100
    assert np.allclose(P["champion.rl_trees_GW"] - P["tso_rl_GW"], 2.0)
    loc = pd.DatetimeIndex(P["time_utc"]).tz_convert(lp.TZ)
    assert np.allclose(P["hour_local"], loc.hour + loc.minute / 60.0)
    ll = lp.load_panel(data, "live_like")
    assert list(ll.index.get_level_values("day").unique()) == [days[0]] and np.allclose(ll["champion.trees"], 50.0)


def test_manifest_frame(panel):
    data, days = panel
    M = lp.load_manifest(data)
    assert list(M.index) == days
    assert (M["weather_vintage_source"] == "s3").all() and (M["icon_share_DE"] == 1.0).all()
    assert M["share_dwd_icon_eu"].iloc[0] == 0.75 and M["missing_members"].iloc[0] == "matched"


def test_shape_and_errors(panel):
    data, days = panel
    df = lp.load_tidy(data)
    assert set(df["member"]) == {"champion", "upstream", "naive"}
    n = {d: len(lp.day_index(d)) for d in days}
    assert n[date(2026, 10, 25)] == 100
    for m in ("champion", "upstream", "naive"):
        sub = df[df["member"] == m]
        assert sub.groupby("D").size().to_dict() == n
    price = synthetic_prices(date(2026, 10, 17), days[-1])   # the loader asks for D-7 .. last
    ch = df[df["member"] == "champion"]
    assert np.allclose(ch["actual"], price.reindex(pd.DatetimeIndex(ch["time_utc"])).to_numpy())
    assert np.allclose(ch["error"], ch["forecast"] - ch["actual"])
    assert np.allclose(df[df["member"] == "upstream"]["forecast"], 30.0)


def test_components(panel):
    data, _ = panel
    df = lp.load_tidy(data, members=["champion"], components=True, naive=False)
    assert set(df["member"]) == {"champion", "champion.trees", "champion.timestral", "champion.market"}
    assert np.allclose(df[df["member"] == "champion.trees"]["forecast"], 20.0)
    assert np.allclose(df[df["member"] == "champion"]["forecast"], 23.0)   # blend column


def test_naive_is_same_local_qh_a_week_earlier(panel):
    data, _ = panel
    df = lp.load_tidy(data, members=["champion"])
    price = synthetic_prices(date(2026, 10, 17), date(2026, 10, 26))
    nv = df[(df["member"] == "naive") & (df["D"] == date(2026, 10, 26))]
    # 10-26 00:00 local (CET) is 10-25 23:00 UTC; a week earlier 10-19 00:00 local is CEST, 10-18 22:00 UTC
    assert nv["forecast"].iloc[0] == pytest.approx(price[pd.Timestamp("2026-10-18 22:00", tz="UTC")])
    assert np.isfinite(df[df["member"] == "naive"]["forecast"]).all()


def test_cache_refused_inside_repository(monkeypatch):
    monkeypatch.setenv("CF_PANEL_CACHE", os.path.join(lp.REPO, "lab", "cache_here"))
    with pytest.raises(AssertionError):
        lp.cache_dir()


def test_local_store_fallback_when_fetch_fails(panel, tmp_path, monkeypatch):
    data, days = panel
    def down(first, last):
        raise OSError("HTTP 503")
    monkeypatch.setattr(lp, "_fetch_prices", down)
    monkeypatch.setattr(lp, "_smard_prices", lambda first, last: None)   # offline: SMARD not reachable
    monkeypatch.setenv("CF_PANEL_CACHE", str(tmp_path / "cache2"))
    sp = tmp_path / "sp"
    (sp / "live" / "stores").mkdir(parents=True)
    st = synthetic_prices(date(2026, 10, 1), date(2026, 10, 31))
    st.rename("price").to_frame().to_json(sp / "live" / "stores" / "prices_v3_DE_LU.json.gz", compression="gzip")
    monkeypatch.setenv("LAB_SP", str(sp))
    P = lp.load_panel(data, naive=True)
    assert np.allclose(P["actual"], st.reindex(pd.DatetimeIndex(P["time_utc"])).to_numpy())
    assert np.isfinite(P["naive"]).all()
    monkeypatch.delenv("LAB_SP")
    import shutil
    shutil.rmtree(tmp_path / "cache2")
    with pytest.raises(OSError):
        lp.load_panel(data)


def test_smard_used_only_with_full_coverage(panel, tmp_path, monkeypatch):
    data, days = panel
    def down(first, last):
        raise OSError("HTTP 503")
    monkeypatch.setattr(lp, "_fetch_prices", down)
    monkeypatch.delenv("LAB_SP", raising=False)
    monkeypatch.setenv("CF_PANEL_CACHE", str(tmp_path / "cache3"))
    full = synthetic_prices(date(2026, 10, 1), date(2026, 10, 31))
    pages = {}

    class Resp:
        def __init__(self, b): self.b = b
        def read(self): return self.b
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def fake_urlopen(url, timeout=None):
        import json
        if url.endswith("index_quarterhour.json"):
            weeks = pd.date_range("2026-09-28", "2026-11-02", freq="7D", tz="UTC")
            return Resp(json.dumps({"timestamps": [int(t.value // 10**6) for t in weeks]}).encode())
        ser = [[int(t.value // 10**6), (None if t in pages.get("holes", []) else v * 10)] for t, v in full.items()]
        return Resp(json.dumps({"series": ser}).encode())
    monkeypatch.setattr(lp.urllib.request, "urlopen", fake_urlopen)
    # every weekly file returns the whole month here; the loader de-duplicates
    s = lp._smard_prices(date(2026, 10, 17), date(2026, 10, 26))
    assert s is not None and np.allclose(s.to_numpy(), full.reindex(s.index).to_numpy())
    pages["holes"] = [full.index[1700]]   # 2026-10-18, inside the requested days
    assert lp._smard_prices(date(2026, 10, 17), date(2026, 10, 26)) is None
