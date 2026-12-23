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


def write_member(data, d, member, values, cols=("trees", "timestral", "market", "blend")):
    idx = lp.day_index(d)
    df = pd.DataFrame({"time_utc": idx.strftime("%Y-%m-%dT%H:%MZ"), "time_local": idx.tz_convert(lp.TZ).strftime("%Y-%m-%dT%H:%M%z")})
    for i, c in enumerate(cols):
        df[c] = values + i
    p = f"{data}/{lp.PANEL_DIR}/{d}"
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
    return str(data), days


def test_shape_and_errors(panel):
    data, days = panel
    df = lp.load_panel(data)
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
    df = lp.load_panel(data, members=["champion"], components=True, naive=False)
    assert set(df["member"]) == {"champion", "champion.trees", "champion.timestral", "champion.market"}
    assert np.allclose(df[df["member"] == "champion.trees"]["forecast"], 20.0)
    assert np.allclose(df[df["member"] == "champion"]["forecast"], 23.0)   # blend column


def test_naive_is_same_local_qh_a_week_earlier(panel):
    data, _ = panel
    df = lp.load_panel(data, members=["champion"])
    price = synthetic_prices(date(2026, 10, 17), date(2026, 10, 26))
    nv = df[(df["member"] == "naive") & (df["D"] == date(2026, 10, 26))]
    # 10-26 00:00 local (CET) is 10-25 23:00 UTC; a week earlier 10-19 00:00 local is CEST, 10-18 22:00 UTC
    assert nv["forecast"].iloc[0] == pytest.approx(price[pd.Timestamp("2026-10-18 22:00", tz="UTC")])
    assert np.isfinite(df[df["member"] == "naive"]["forecast"]).all()


def test_cache_refused_inside_repository(monkeypatch):
    monkeypatch.setenv("CF_PANEL_CACHE", os.path.join(lp.REPO, "lab", "cache_here"))
    with pytest.raises(AssertionError):
        lp.cache_dir()
