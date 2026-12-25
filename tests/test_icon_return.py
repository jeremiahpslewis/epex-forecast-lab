"""ICON return (docs/research/cf/ICON_RETURN.md): native ICON-EU in the S3 blend, the IFS fallback and its label.

Offline: the S3 reads are replaced by synthetic values.
"""
import ast
import importlib
import json
import os
import sys
from datetime import date

import numpy as np
import pandas as pd
import pytest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, f"{REPO}/lab/inputs")
import s3_weather as sw  # noqa: E402


def _load_funcs(path, names):
    tree = ast.parse(open(path).read())
    mod = ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names], type_ignores=[])
    ns = {"pd": pd, "np": np, "date": date, "json": json}
    exec(compile(mod, path, "exec"), ns)
    return ns


LF = _load_funcs(f"{REPO}/lab/live/live_fetch.py", {"weather_regime"})


OLD = ["dwd_icon_d2", "dwd_icon_eu", "dwd_icon", "ecmwf_ifs025"]
NEW = ["dwd_icon_d2", "dwd_icon_eu", "dwd_icon", "dwd_icon_eu_native_model_level", "dwd_icon_eu_native", "ecmwf_ifs025"]


def test_blend_order_opt_in_and_rollback(monkeypatch):
    monkeypatch.delenv("S3W_ICON_NATIVE", raising=False)
    assert sw.blend() == OLD                       # default: the pre-change blend (native ICON is opt-in)
    monkeypatch.setenv("S3W_ICON_NATIVE", "1")
    assert sw.blend() == NEW
    assert importlib.reload(sw).BLEND == NEW
    monkeypatch.setenv("S3W_ICON_NATIVE", "0")
    assert sw.blend() == OLD                       # rollback
    monkeypatch.delenv("S3W_ICON_NATIVE")
    importlib.reload(sw)


def test_nearest_native_cell():
    lat = np.array([50.0, 52.5, 54.0, 47.9])
    lon = np.array([8.0, 13.4, 7.0, 11.0])
    xyz = sw.unit_xyz(lat, lon)
    assert sw.nearest_native([(52.4, 13.5), (47.8, 11.1), (54.2, 6.9)], xyz) == [(0, 1), (0, 3), (0, 2)]


def test_cells_native_branch(monkeypatch):
    xyz = sw.unit_xyz(np.array([50.0, 53.0]), np.array([10.0, 10.0]))
    monkeypatch.setattr(sw, "native_xyz", lambda: xyz)
    for m in sw.NATIVE:
        assert sw.cells(m, [(52.9, 10.0)]) == [(0, 1)]


def _fake_rolling(missing_native_days=()):
    """native ICON = 10, IFS = 20; native lacks values on the given UTC dates (ICON missing at the gate)"""
    def f(model, var, yx, start, end, t_dst):
        v = np.full((len(yx), len(t_dst)), np.nan, np.float32)
        if model in sw.NATIVE:
            want = "wind" in var if model == "dwd_icon_eu_native_model_level" else "wind" not in var
            if want:
                v[:] = 10
                v[:, pd.Index(t_dst.date).isin(missing_native_days)] = np.nan
        elif model == "ecmwf_ifs025":
            v[:] = 20
        return v, {"source": f"data/{model} (rolling, now)"}
    return f


@pytest.mark.parametrize("missing,regime_d", [((), "icon"), ((date(2026, 12, 27),), "ifs_fallback")])
def test_fallback_to_ifs_and_label(monkeypatch, missing, regime_d):
    monkeypatch.setenv("S3W_ICON_NATIVE", "1")
    monkeypatch.setattr(sw, "model_var_rolling", _fake_rolling(missing))
    monkeypatch.setattr(sw, "cells", lambda m, pts: [(0, i) for i in range(len(pts))])
    pts = [(52.0, 10.0), (53.0, 11.0)]
    df = sw.fetch(pts, sw.GRID_VARS, "2026-12-26", "2026-12-28", "hourly", "rolling", models=sw.blend())
    d = df.loc["2026-12-27"]
    assert d.notna().all().all()
    expect = 20 if missing else 10
    assert (d.to_numpy() == expect).all()
    assert (df.loc["2026-12-26"].to_numpy() == 10).all()      # other days keep ICON
    log = df.attrs["s3_log"]
    lab = LF["weather_regime"](log, [date(2026, 12, 27)])
    assert lab["regime"] == regime_d
    assert lab["icon_share"] == (0.0 if missing else 1.0)
    assert LF["weather_regime"](log, [date(2026, 12, 26), date(2026, 12, 27), date(2026, 12, 28)])["regime"] == (
        "mixed" if missing else "icon")


def test_regime_label_edge_cases():
    assert LF["weather_regime"]({}, [date(2026, 12, 27)]) == {"icon_share": None, "regime": "none", "days": ["2026-12-27"]}
    log = {"models": {"dwd_icon_eu_native": {"t": {"filled_by_day": {"2026-12-27": 96}}},
                      "ecmwf_ifs025": {"t": {"filled_by_day": {"2026-12-27": 4}}}}}
    assert LF["weather_regime"](log, ["2026-12-27"])["regime"] == "icon"       # 0.96 >= 0.95


def test_vintage_log_is_kept(monkeypatch):
    def fake_fetch(pts, variables, start, end, res, mode, k=None, models=None, colfmt=""):
        idx = pd.date_range("2026-12-27", periods=2, freq="1h", tz="UTC")
        df = pd.DataFrame({colfmt.format(name=n, i=0): [1.0, 2.0] for n in variables.values()}, index=idx)
        df.attrs["s3_log"] = {"models": {"dwd_icon_eu_native": {v: {"filled_by_day": {"2026-12-27": 2}} for v in variables}}}
        return df
    monkeypatch.setattr(sw, "fetch", fake_fetch)
    monkeypatch.setattr(sw, "store_points", lambda s: [(52.0, 10.0)])
    df = sw.vintage_frame("GRID", [1, 2], "2026-12-27", "2026-12-27")
    m = df.attrs["s3_log"]["models"]["dwd_icon_eu_native"]
    assert {"wind_speed_120m_d1", "wind_speed_120m_d2"} <= set(m)
    assert LF["weather_regime"](df.attrs["s3_log"], ["2026-12-27"])["regime"] == "icon"


def test_stopped_model_not_used_after_its_last_run(monkeypatch):
    """a model that stopped (newest run > 36 h old) must not fill days ahead with its last run's forecast"""
    last = pd.Timestamp("2026-11-30 12:00", tz="UTC")
    monkeypatch.setattr(sw, "last_run_init", lambda m: last if m == "dwd_icon_eu" else pd.Timestamp("2026-12-25 12:00", tz="UTC"))
    assert sw.stale_cut("dwd_icon_eu", pd.Timestamp("2026-12-25 21:30", tz="UTC")) == last
    assert sw.stale_cut("dwd_icon_eu", pd.Timestamp("2026-12-01 12:00", tz="UTC")) is None     # 24 h old: still current
    assert sw.stale_cut("dwd_icon_eu_native", pd.Timestamp("2026-12-25 21:30", tz="UTC")) is None
    t_dst = pd.date_range("2026-11-30", "2026-12-02 23:00", freq="1h", tz="UTC")
    monkeypatch.setattr(sw, "rolling_raw", lambda m, n, yx, s, e: (t_dst, np.ones((len(yx), len(t_dst)), np.float32)))
    v, info = sw.model_var_rolling("dwd_icon_eu", "temperature_2m", [(0, 0)], t_dst[0], t_dst[-1], t_dst,
                                   now=pd.Timestamp("2026-12-25 21:30", tz="UTC"))
    assert np.isnan(v[0, t_dst > last]).all() and (v[0, t_dst <= last] == 1).all()
    assert info["stale_after"] == str(last)
