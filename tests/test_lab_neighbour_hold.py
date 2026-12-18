"""Neighbour-zone price fallback of lab/live/live_forecast.py (2026-12-18, after energy-charts answered 404 for NL's
prices of 12-19): a non-DE zone whose prices end before the cutoff, but are complete for D-2, gets its D-1 quarter hours
from D-2 at the same local time, in the snapshot only. DE is never filled; a zone that lacks D-2 too is left alone."""
import ast
import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TZ = ZoneInfo("Europe/Berlin")


def _load_funcs(path, names):
    """the named top-level functions of a lab script, without running the script (it needs the scratch environments)"""
    tree = ast.parse(open(path).read())
    mod = ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names], type_ignores=[])
    ns = {"pd": pd, "np": np, "os": os, "date": date, "datetime": datetime, "timedelta": timedelta, "TZ": TZ}
    exec(compile(mod, path, "exec"), ns)
    return ns


LIVE = _load_funcs(f"{REPO}/lab/live/live_forecast.py", {"hold_neighbour_prices", "day_index", "read_store"})
hold, day_index, read_store = LIVE["hold_neighbour_prices"], LIVE["day_index"], LIVE["read_store"]


def _write(st, zone, start, end):
    """a synthetic price store (not market data): price = local hour + minute/100, so a held value shows its source slot"""
    end = pd.Timestamp(end).tz_convert("UTC")
    idx = pd.date_range(pd.Timestamp(start, tz="UTC"), end, freq="15min")
    loc = idx.tz_convert(TZ)
    df = pd.DataFrame({"price": (loc.hour + loc.minute / 100 + 0.001 * loc.day).to_numpy(float)},
                      index=idx.tz_localize(None))
    df.to_json(f"{st}/prices_v3_{zone}.json.gz", compression="gzip")


def _snapshot(tmp_path, d, short=("NL",), d2_missing=()):
    st = tmp_path / "stores"
    st.mkdir()
    cutoff = day_index(d - timedelta(days=1))[-1]
    d2_first = day_index(d - timedelta(days=2))[0]
    for z in ("DE_LU", "AT", "BE", "FR", "NL", "SE_4", "DK_1", "DK_2"):
        end = cutoff
        if z in short:
            d1_first = day_index(d - timedelta(days=1))[0]
            end = (d2_first if z in d2_missing else d1_first) - pd.Timedelta(minutes=15)
        _write(st, z, "2026-01-01 00:00", end)
    return str(st), cutoff


def test_short_neighbour_zone_is_held_from_d2(tmp_path):
    d = date(2026, 12, 20)
    st, cutoff = _snapshot(tmp_path, d)
    before = {f: open(f"{st}/{f}", "rb").read() for f in os.listdir(st)}
    out = hold(d, st)
    assert set(out) == {"NL"} and out["NL"]["held"] is True and out["NL"]["slots_held"] == 96
    s = read_store(f"{st}/prices_v3_NL.json.gz")["price"]
    assert s.index.max() == cutoff and not (s.index > cutoff).any()   # the strict leak check still holds
    D1, D2 = day_index(d - timedelta(days=1)), day_index(d - timedelta(days=2))
    held = s.loc[D1].to_numpy()
    assert np.allclose(held, s.loc[D2].to_numpy())                    # D-1 = D-2, same local quarter hour
    assert np.allclose(held % 1, (D1.tz_convert(TZ).minute / 100 + 0.001 * 18).to_numpy())   # values of 12-18, not 12-19
    assert s.loc[: D2[-1]].equals(read_store(f"{st}/prices_v3_NL.json.gz")["price"].loc[: D2[-1]])
    for f, b in before.items():                                       # no other store touched
        if f != "prices_v3_NL.json.gz":
            assert open(f"{st}/{f}", "rb").read() == b


def test_de_is_never_held(tmp_path):
    d = date(2026, 12, 20)
    st, cutoff = _snapshot(tmp_path, d, short=("DE_LU",))
    before = open(f"{st}/prices_v3_DE_LU.json.gz", "rb").read()
    assert hold(d, st) == {}
    assert open(f"{st}/prices_v3_DE_LU.json.gz", "rb").read() == before
    assert read_store(f"{st}/prices_v3_DE_LU.json.gz").index.max() < cutoff


def test_zone_missing_d2_as_well_is_not_held(tmp_path):
    d = date(2026, 12, 20)
    st, cutoff = _snapshot(tmp_path, d, short=("NL",), d2_missing=("NL",))
    before = open(f"{st}/prices_v3_NL.json.gz", "rb").read()
    out = hold(d, st)
    assert out["NL"]["held"] is False and "D-2 incomplete" in out["NL"]["reason"]
    assert open(f"{st}/prices_v3_NL.json.gz", "rb").read() == before


def test_hold_disabled_and_complete_zones(tmp_path):
    d = date(2026, 12, 20)
    st, _ = _snapshot(tmp_path, d, short=("NL", "SE_4"))
    out = hold(d, st, hold=False)
    assert set(out) == {"NL", "SE_4"} and not any(v["held"] for v in out.values())
    full = tmp_path / "full"
    full.mkdir()
    st2, _ = _snapshot(full, d, short=())
    assert hold(d, st2) == {}


@pytest.mark.parametrize("d, n1", [(date(2026, 10, 26), 100), (date(2026, 3, 30), 92), (date(2026, 10, 27), 96)])
def test_dst_days(tmp_path, d, n1):
    # D-1 = 10-25 (100 slots) and 03-29 (92 slots); D-1 = 10-26 after a 100-slot D-2
    st, cutoff = _snapshot(tmp_path, d)
    out = hold(d, st)
    assert out["NL"]["held"] is True and out["NL"]["slots_held"] == n1
    s = read_store(f"{st}/prices_v3_NL.json.gz")["price"]
    D1 = day_index(d - timedelta(days=1))
    assert len(D1) == n1 and D1.isin(s.index).all() and s.index.max() == cutoff and np.isfinite(s.loc[D1]).all()


def test_second_pass_on_a_filled_snapshot_finds_nothing_to_hold(tmp_path):
    # live_forecast.py keeps the first pass's record in <out>/neighbour_price_hold.json for a --skip-fetch rerun,
    # because a second pass over the filled snapshot sees a complete zone and returns nothing
    d = date(2026, 12, 20)
    st, _ = _snapshot(tmp_path, d)
    assert hold(d, st)["NL"]["held"] is True
    assert hold(d, st) == {}
    src = open(f"{REPO}/lab/live/live_forecast.py").read()
    assert 'neighbour_price_hold.json' in src and "held = json.load(open(hold_rec))" in src
