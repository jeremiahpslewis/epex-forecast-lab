"""Tests for the fixes of the security review (S, 2026-12-02): credentials kept out of logs, bounded API parameters,
the eval-plot cache's limits, and explicit Timestral revisions (the last ones are in test_timestralblend.py)."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from predictor.api.evalplotcache import EvalPlotCache
from predictor.api.priceapi import PricesModel, PricesModelShort, app
from predictor.model.priceregion import PriceRegionName
from predictor.model.redact import describe_exception, redact

DUMMY = "dummy-0123456789-abcdef"


class TestRedact:
    def test_security_token_is_redacted(self):
        url = f"https://web-api.tp.entsoe.eu/api?documentType=A44&securityToken={DUMMY}&in_Domain=10Y1001A1001A82H"
        out = redact(f"HTTPError 401 for url: {url}")
        assert DUMMY not in out
        assert "securityToken=***" in out
        assert "in_Domain=10Y1001A1001A82H" in out

    def test_other_token_names(self):
        for name in ("token", "api_key", "apikey"):
            assert DUMMY not in redact(f"x?{name}={DUMMY}&y=1")

    def test_describe_exception_names_the_class(self):
        assert describe_exception(ValueError(f"bad securityToken={DUMMY}")) == "ValueError: bad securityToken=***"


class TestNoTokenInLogs:
    @pytest.mark.asyncio
    async def test_entsoe_price_failure_logs_no_token(self, sample_region, monkeypatch, caplog):
        from predictor.model import pricestore

        monkeypatch.setenv("EPEXPREDICTOR_ENTSOE_API_KEY", DUMMY)
        store = pricestore.PriceStore(sample_region)
        store.region = MagicMock(bidding_zone_entsoe="DE_LU")

        class Client:
            def __init__(self, api_key=None, timeout=None):
                assert timeout == 60   # explicit timeout (P2)

            def query_day_ahead_prices(self, *a, **k):
                raise RuntimeError(f"401 Client Error for url https://web-api.tp.entsoe.eu/api?securityToken={DUMMY}")

        monkeypatch.setattr(pricestore.entsoe, "EntsoePandasClient", Client)
        with caplog.at_level(logging.ERROR):
            now = datetime.now(timezone.utc)
            assert await store.fetch_prices_entsoe(now - timedelta(days=1), now) is None
        assert "failed to fetch prices from entso-e" in caplog.text
        assert DUMMY not in caplog.text
        assert "securityToken=***" in caplog.text

    @pytest.mark.asyncio
    async def test_entsoe_load_failure_logs_no_token(self, sample_region, monkeypatch, caplog):
        from predictor.model import entsoedatastore

        monkeypatch.setenv("EPEXPREDICTOR_ENTSOE_API_KEY", DUMMY)
        store = entsoedatastore.EntsoeDataStore(sample_region)
        store.region = MagicMock(bidding_zone_entsoe="DE_LU", use_entsoe_load_forecast=True)

        class Client:
            def __init__(self, api_key=None, timeout=None):
                assert timeout == 60

            def __getattr__(self, name):
                def fail(*a, **k):
                    raise RuntimeError(f"HTTPSConnectionPool: url /api?securityToken={DUMMY}&documentType=A65")
                return fail

        monkeypatch.setattr(entsoedatastore.entsoe, "EntsoePandasClient", Client)
        with caplog.at_level(logging.ERROR):
            now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
            assert await store.refresh_range(now - timedelta(days=2), now) is False
        assert "Failed to fetch Entso-E" in caplog.text
        assert DUMMY not in caplog.text


@pytest.fixture
def client():
    return TestClient(app)


def _mock_prices():
    m = MagicMock()
    m.prices = AsyncMock(side_effect=lambda *a, **k: (
        PricesModelShort(s=[], t=[]) if k.get("format") is not None and k["format"].name == "SHORT"
        else PricesModel(prices=[], known_until=datetime(2025, 11, 1, tzinfo=timezone.utc))))
    return m


class TestQueryBounds:
    @pytest.mark.parametrize("query", [
        "hours=-2", f"hours={24 * 400 + 1}", "surcharge=1e9", "surcharge=nan", "surcharge=inf",
        "taxPercent=-101", "taxPercent=1e6", "taxPercent=nan", "fixedPrice=1e9",
    ])
    def test_out_of_range_is_rejected(self, client, query):
        with patch("predictor.api.priceapi.prices_handler", _mock_prices()):
            assert client.get(f"/prices?{query}").status_code == 422

    @pytest.mark.parametrize("query", ["hours=-1", "hours=48", "surcharge=12.5", "taxPercent=19", "fixedPrice=-3"])
    def test_normal_values_pass(self, client, query):
        with patch("predictor.api.priceapi.prices_handler", _mock_prices()):
            assert client.get(f"/prices?{query}").status_code == 200

    @pytest.mark.parametrize("start", ["1900-01-01T00:00:00Z", "2999-01-01T00:00:00Z"])
    def test_start_ts_out_of_range(self, client, start):
        with patch("predictor.api.priceapi.prices_handler", _mock_prices()):
            assert client.get(f"/prices?startTs={start}").status_code == 400
            assert client.get(f"/prices_short?startTs={start}").status_code == 400

    def test_start_ts_recent_passes(self, client):
        start = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with patch("predictor.api.priceapi.prices_handler", _mock_prices()):
            assert client.get(f"/prices?startTs={start}").status_code == 200

    def test_eval_plot_size_is_capped(self, client):
        assert client.get("/eval_plot?width=4097").status_code == 422
        assert client.get("/eval_plot?height=10000").status_code == 422


class TestEvalPlotCache:
    @staticmethod
    def frame():
        return pd.DataFrame({"predicted": [1.0]})

    @pytest.mark.asyncio
    async def test_keys_snap_to_whole_days(self):
        calls = []

        async def trainer(name, region, s, e):
            calls.append((s, e))
            return TestEvalPlotCache.frame()

        cache = EvalPlotCache(trainer)
        s = datetime(2026, 11, 1, 7, 13, tzinfo=timezone.utc)
        await cache.get(PriceRegionName.DE, s, s + timedelta(days=3))
        await cache.get(PriceRegionName.DE, s + timedelta(hours=5), s + timedelta(days=3, hours=1))
        assert len(calls) == 1

    @pytest.mark.asyncio
    async def test_lru_cap(self):
        async def trainer(name, region, s, e):
            return TestEvalPlotCache.frame()

        cache = EvalPlotCache(trainer)
        s = datetime(2026, 1, 1, tzinfo=timezone.utc)
        for i in range(EvalPlotCache.MAX_ENTRIES + 10):
            await cache.get(PriceRegionName.DE, s + timedelta(days=i), s + timedelta(days=i + 2))
        assert len(cache._cache) == EvalPlotCache.MAX_ENTRIES
        # the most recent ones are kept
        assert EvalPlotCache._key(PriceRegionName.DE, s + timedelta(days=41), s + timedelta(days=43)) in cache._cache

    @pytest.mark.asyncio
    async def test_one_training_at_a_time(self):
        running, peak = 0, 0

        async def trainer(name, region, s, e):
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.01)
            running -= 1
            return TestEvalPlotCache.frame()

        cache = EvalPlotCache(trainer)
        s = datetime(2026, 1, 1, tzinfo=timezone.utc)
        await asyncio.gather(*(cache.get(PriceRegionName.DE, s + timedelta(days=i), s + timedelta(days=i + 1)) for i in range(4)))
        assert peak == 1
