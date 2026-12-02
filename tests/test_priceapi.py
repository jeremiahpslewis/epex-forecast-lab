"""Tests for predictor.api.priceapi module."""

from datetime import datetime, timedelta, timezone
import pandas as pd
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from predictor.model.priceregion import PriceRegionName
from predictor.api.priceapi import (
    OutputFormat,
    PriceModel,
    PricesModel,
    PricesModelShort,
    PriceUnit,
    RegionPriceManager,
    app,
    base_models,
)


@pytest.fixture
def client():
    """Create a test client for the FastAPI app."""
    return TestClient(app)


@pytest.fixture
def mock_region_manager(sample_region):
    """Create a mock RegionPriceManager."""
    manager = RegionPriceManager(PriceRegionName.DE, sample_region)
    return manager


class TestPriceUnit:
    """Tests for PriceUnit enum."""

    def test_ct_per_kwh_no_conversion(self):
        """Test CT_PER_KWH returns value as-is."""
        unit = PriceUnit.CT_PER_KWH
        assert unit.convert(10.0) == pytest.approx(10.0)

    def test_eur_per_kwh_conversion(self):
        """Test EUR_PER_KWH divides by 100."""
        unit = PriceUnit.EUR_PER_KWH
        assert unit.convert(100.0) == pytest.approx(1.0)
        assert unit.convert(10.0) == pytest.approx(0.1)

    def test_eur_per_mwh_conversion(self):
        """Test EUR_PER_MWH converts correctly."""
        unit = PriceUnit.EUR_PER_MWH
        # 10 ct/kWh = 0.1 EUR/kWh = 100 EUR/MWh
        assert unit.convert(10.0) == pytest.approx(100.0)


class TestOutputFormat:
    """Tests for OutputFormat enum."""

    def test_long_format_exists(self):
        """Test LONG format exists."""
        assert OutputFormat.LONG.value == "LONG"

    def test_short_format_exists(self):
        """Test SHORT format exists."""
        assert OutputFormat.SHORT.value == "SHORT"


class TestPriceModels:
    """Tests for Pydantic models."""

    def test_price_model_creation(self):
        """Test PriceModel can be created."""
        model = PriceModel(
            starts_at=datetime(2025, 11, 1, tzinfo=timezone.utc),
            total=10.5
        )
        assert model.total == pytest.approx(10.5)

    def test_prices_model_creation(self):
        """Test PricesModel can be created."""
        prices = [
            PriceModel(starts_at=datetime(2025, 11, 1, tzinfo=timezone.utc), total=10.5),
            PriceModel(starts_at=datetime(2025, 11, 1, 0, 15, tzinfo=timezone.utc), total=11.0),
        ]
        model = PricesModel(
            prices=prices,
            known_until=datetime(2025, 11, 2, tzinfo=timezone.utc)
        )
        assert len(model.prices) == 2

    def test_prices_model_short_creation(self):
        """Test PricesModelShort can be created."""
        model = PricesModelShort(
            s=[1730419200, 1730420100],
            t=[10.5, 11.0]
        )
        assert len(model.s) == 2
        assert len(model.t) == 2


class TestPriceModelSerializationAliases:
    """Tests for backward-compatible JSON serialization aliases."""

    def test_price_model_serializes_starts_at_as_camel_case(self):
        """Test PriceModel serializes starts_at as 'startsAt' for backward compatibility."""
        model = PriceModel(
            starts_at=datetime(2025, 11, 1, 12, 0, tzinfo=timezone.utc),
            total=10.5
        )
        json_dict = model.model_dump(by_alias=True)
        assert "startsAt" in json_dict
        assert "starts_at" not in json_dict

    def test_price_model_internal_name_still_works(self):
        """Test PriceModel can still be accessed via internal snake_case name."""
        model = PriceModel(
            starts_at=datetime(2025, 11, 1, 12, 0, tzinfo=timezone.utc),
            total=10.5
        )
        assert model.starts_at == datetime(2025, 11, 1, 12, 0, tzinfo=timezone.utc)

    def test_prices_model_serializes_known_until_as_camel_case(self):
        """Test PricesModel serializes known_until as 'knownUntil' for backward compatibility."""
        model = PricesModel(
            prices=[],
            known_until=datetime(2025, 11, 2, tzinfo=timezone.utc)
        )
        json_dict = model.model_dump(by_alias=True)
        assert "knownUntil" in json_dict
        assert "known_until" not in json_dict

    def test_full_response_uses_camel_case_aliases(self):
        """Test complete response structure uses camelCase for API backward compatibility."""
        price = PriceModel(
            starts_at=datetime(2025, 11, 1, 12, 0, tzinfo=timezone.utc),
            total=10.5
        )
        model = PricesModel(
            prices=[price],
            known_until=datetime(2025, 11, 2, tzinfo=timezone.utc)
        )
        json_dict = model.model_dump(by_alias=True)

        # Top level should have knownUntil
        assert "knownUntil" in json_dict
        # Nested price should have startsAt
        assert "startsAt" in json_dict["prices"][0]
        assert json_dict["prices"][0]["startsAt"] is not None


class TestRegionPriceManagerFormatShort:
    """Tests for RegionPriceManager.format_short method."""

    def test_format_short(self, sample_region):
        """Test format_short converts to short format."""
        manager = RegionPriceManager(PriceRegionName.DE, sample_region)

        prices = [
            PriceModel(starts_at=datetime(2025, 11, 1, tzinfo=timezone.utc), total=10.5),
            PriceModel(starts_at=datetime(2025, 11, 1, 0, 15, tzinfo=timezone.utc), total=11.0),
        ]

        result = manager.format_short(prices)

        assert isinstance(result, PricesModelShort)
        assert len(result.s) == 2
        assert len(result.t) == 2
        assert result.t[0] == pytest.approx(10.5)
        assert result.t[1] == pytest.approx(11.0)


class TestAPIEndpointRoot:
    """Tests for root endpoint."""

    def test_root_redirects_to_docs(self, client):
        """Test that root endpoint redirects to /docs."""
        response = client.get("/", follow_redirects=False)
        assert response.status_code == 307
        assert "/docs" in response.headers.get("location", "")


class TestAPIEndpointPrices:
    """Tests for /prices endpoint."""

    def test_prices_endpoint_exists(self, client):
        """Test that /prices endpoint returns 200 with mocked handler."""
        with patch("predictor.api.priceapi.prices_handler") as mock_handler:
            mock_handler.prices = AsyncMock(
                return_value=PricesModel(
                    prices=[],
                    known_until=datetime(2025, 11, 1, tzinfo=timezone.utc)
                )
            )
            response = client.get("/prices")
            assert response.status_code == 200

    def test_prices_with_hours_parameter(self, client):
        """Test /prices with hours parameter returns 200."""
        with patch("predictor.api.priceapi.prices_handler") as mock_handler:
            mock_handler.prices = AsyncMock(
                return_value=PricesModel(
                    prices=[],
                    known_until=datetime(2025, 11, 1, tzinfo=timezone.utc)
                )
            )
            response = client.get("/prices?hours=24")
            assert response.status_code == 200

    def test_prices_with_country_parameter(self, client):
        """Test /prices with country parameter returns 200."""
        with patch("predictor.api.priceapi.prices_handler") as mock_handler:
            mock_handler.prices = AsyncMock(
                return_value=PricesModel(
                    prices=[],
                    known_until=datetime(2025, 11, 1, tzinfo=timezone.utc)
                )
            )
            response = client.get("/prices?country=DE")
            assert response.status_code == 200

    def test_prices_with_unit_parameter(self, client):
        """Test /prices with unit parameter returns 200."""
        with patch("predictor.api.priceapi.prices_handler") as mock_handler:
            mock_handler.prices = AsyncMock(
                return_value=PricesModel(
                    prices=[],
                    known_until=datetime(2025, 11, 1, tzinfo=timezone.utc)
                )
            )
            response = client.get("/prices?unit=EUR_PER_KWH")
            assert response.status_code == 200


class TestAPIEndpointPricesShort:
    """Tests for /prices_short endpoint."""

    def test_prices_short_endpoint_exists(self, client):
        """Test that /prices_short endpoint returns 200."""
        with patch("predictor.api.priceapi.prices_handler") as mock_handler:
            mock_handler.prices = AsyncMock(
                return_value=PricesModelShort(s=[], t=[])
            )
            response = client.get("/prices_short")
            assert response.status_code == 200


class TestRegionPriceManagerPrices:
    """Tests for RegionPriceManager.prices method."""

    @pytest.mark.asyncio
    async def test_prices_applies_fixed_price(self, sample_region):
        """Test that fixed price is added to all prices."""
        manager = RegionPriceManager(PriceRegionName.DE, sample_region)

        # Add cached prices
        base_time = datetime(2025, 11, 1, tzinfo=timezone.utc)
        manager.cachedprices = pd.DataFrame({"price": [10.0, 11.0]}, index=pd.to_datetime([base_time, base_time + timedelta(minutes=15)]))
        manager.last_known_price = base_time - timedelta(minutes=15)   # all slots are forecasts

        # Mock update_in_background to do nothing
        manager.update_in_background = AsyncMock()

        result = await manager.prices(
            hours=1,
            surcharge=5.0,
            tax_percent=0.0,
            format=OutputFormat.LONG
        )

        assert isinstance(result, PricesModel)
        # Prices should have fixed price added
        for price in result.prices:
            assert price.total >= 15.0  # 10 + 5 or 11 + 5

    @pytest.mark.asyncio
    async def test_prices_applies_tax(self, sample_region):
        """Test that tax is applied to prices."""
        manager = RegionPriceManager(PriceRegionName.DE, sample_region)

        # Add cached prices
        base_time = datetime(2025, 11, 1, tzinfo=timezone.utc)
        manager.cachedprices = pd.DataFrame({"price": [10.0]}, index=pd.to_datetime([base_time,]))
        manager.last_known_price = base_time - timedelta(minutes=15)   # all slots are forecasts

        manager.update_in_background = AsyncMock()

        result = await manager.prices(
            hours=1,
            surcharge=0.0,
            tax_percent=19.0,
            format=OutputFormat.LONG
        )

        assert isinstance(result, PricesModel)
        # Price should be 10 * 1.19 = 11.9
        if result.prices:
            assert result.prices[0].total == pytest.approx(11.9, rel=0.01)

    @pytest.mark.asyncio
    async def test_prices_hourly_averaging(self, sample_region):
        """Test that hourly mode averages 15-minute prices."""
        manager = RegionPriceManager(PriceRegionName.DE, sample_region)

        # Add 4 prices for one hour (15-min intervals)
        base_time = datetime(2025, 11, 1, tzinfo=timezone.utc)
        manager.cachedprices = pd.DataFrame({"price": [10.0, 12.0, 14.0, 16.0]}, index=pd.to_datetime([
            base_time,
            base_time + timedelta(minutes=15),
            base_time + timedelta(minutes=30),
            base_time + timedelta(minutes=45)
        ]))
        manager.last_known_price = base_time - timedelta(minutes=15)   # all slots are forecasts

        manager.update_in_background = AsyncMock()

        result = await manager.prices(
            hours=1,
            surcharge=0.0,
            tax_percent=0.0,
            hourly=True,
            format=OutputFormat.LONG
        )

        assert isinstance(result, PricesModel)
        # Should have 1 hourly price (average of 10, 12, 14, 16 = 13)
        if result.prices:
            assert result.prices[0].total == pytest.approx(13.0, rel=0.01)


    @pytest.mark.asyncio
    async def test_prices_leaves_out_times_without_price(self, sample_region):
        """Test that times with neither a known price nor a forecast are not part of the output."""
        manager = RegionPriceManager(PriceRegionName.DE, sample_region)

        base_time = datetime(2025, 11, 1, tzinfo=timezone.utc)
        nan = float("nan")
        manager.cachedprices = pd.DataFrame(
            {"price": [10.0, 12.0, 14.0, 16.0, nan, nan, nan, nan]},
            index=pd.to_datetime([base_time + timedelta(minutes=15 * i) for i in range(8)])
        )
        manager.last_known_price = base_time - timedelta(minutes=15)   # all slots are forecasts
        manager.update_in_background = AsyncMock()

        long = await manager.prices(start_ts=base_time, format=OutputFormat.LONG)
        short = await manager.prices(start_ts=base_time, format=OutputFormat.SHORT)
        hourly = await manager.prices(start_ts=base_time, hourly=True, format=OutputFormat.LONG)

        assert isinstance(long, PricesModel) and isinstance(short, PricesModelShort) and isinstance(hourly, PricesModel)
        assert [p.total for p in long.prices] == [10.0, 12.0, 14.0, 16.0]
        assert short.t == [10.0, 12.0, 14.0, 16.0]
        assert [p.total for p in hourly.prices] == [13.0]


class TestForecastsOnly:
    """Realised prices are never served unless EPEXPREDICTOR_SERVE_ACTUALS=1 (docs/DATA_LICENCES.md)."""

    @staticmethod
    def _manager(sample_region):
        manager = RegionPriceManager(PriceRegionName.DE, sample_region)
        base_time = datetime(2025, 11, 1, tzinfo=timezone.utc)
        idx = pd.to_datetime([base_time + timedelta(minutes=15 * i) for i in range(8)])
        manager.cachedprices = pd.DataFrame({"price": [1.0, 2.0, 3.0, 4.0, 10.0, 12.0, 14.0, 16.0]}, index=idx)
        manager.cachedeval = manager.cachedprices.copy()
        manager.last_known_price = base_time + timedelta(minutes=45)   # first four slots are known prices
        manager.update_in_background = AsyncMock()
        return manager, base_time

    @pytest.mark.asyncio
    async def test_known_prices_are_left_out(self, sample_region):
        manager, base_time = self._manager(sample_region)
        long = await manager.prices(start_ts=base_time, format=OutputFormat.LONG)
        short = await manager.prices(start_ts=base_time, format=OutputFormat.SHORT)
        hourly = await manager.prices(start_ts=base_time, hourly=True, format=OutputFormat.LONG)
        assert [p.total for p in long.prices] == [10.0, 12.0, 14.0, 16.0]
        assert short.t == [10.0, 12.0, 14.0, 16.0]
        assert [p.total for p in hourly.prices] == [13.0]

    @pytest.mark.asyncio
    async def test_evaluation_mode_is_refused(self, sample_region):
        from fastapi import HTTPException
        manager, base_time = self._manager(sample_region)
        with pytest.raises(HTTPException) as e:
            await manager.prices(start_ts=base_time, evaluation=True)
        assert e.value.status_code == 400

    def test_eval_plot_is_disabled(self, client):
        assert client.get("/eval_plot").status_code == 404

    @pytest.mark.asyncio
    async def test_serve_actuals_restores_known_prices(self, sample_region, monkeypatch):
        import predictor.api.priceapi as api
        monkeypatch.setattr(api, "SERVE_ACTUALS", True)
        manager, base_time = self._manager(sample_region)
        long = await manager.prices(start_ts=base_time, format=OutputFormat.LONG)
        assert [p.total for p in long.prices] == [1.0, 2.0, 3.0, 4.0, 10.0, 12.0, 14.0, 16.0]

    def test_description_has_no_entsoe_price_claim(self):
        assert "ENTSO-E" not in app.description and "SMARD" in app.description


class TestRegionPriceManagerUpdateDataIfNeeded:
    """Tests for RegionPriceManager.update_data_if_needed method."""

    @pytest.mark.asyncio
    async def test_update_retrains_when_stale(self, sample_region):
        """Test that update retrains the stage-2 model when its data is stale."""
        manager = RegionPriceManager(PriceRegionName.DE, sample_region)

        # Make the stage-2 model look stale so a retrain is triggered
        manager.predictor.last_data_update = MagicMock(
            return_value=datetime.now(timezone.utc)
        )
        manager.predictor.train = AsyncMock()
        manager.predictor.predict = AsyncMock(
            return_value=MagicMock(empty=False)
        )
        manager.predictor.pricestore.get_last_known = MagicMock(
            return_value=datetime.now(timezone.utc)
        )
        manager.predictor.cleanup = MagicMock()

        await manager.update_data_if_needed()

        # The stage-2 model should have been retrained
        assert manager.predictor.train.called
        assert manager.predictor.predict.called


class TestRegionPriceManagerThreeForecasters:
    """The forecast update with Timestral and the market model switched on."""

    @pytest.mark.asyncio
    async def test_update_mixes_three_forecasters_and_logs_them(self, sample_region, tmp_path, monkeypatch):
        import pandas as pd

        from predictor.api import priceapi
        from predictor.model.forecastlog import ForecastLog
        from predictor.model.timestralblend import SLOT, TimestralBlend

        last_known = pd.Timestamp("2025-11-01T22:45:00Z")
        index = pd.date_range(last_known - 8 * SLOT, periods=9 + 192, freq="15min")
        future = index[index > last_known]

        def trees():
            return pd.DataFrame({"price": 12.0}, index=index)

        timestral = TimestralBlend("some-model")
        timestral.forecast = AsyncMock(return_value=pd.Series(18.0, index=future, name="price"))
        market = MagicMock()
        market.forecast = AsyncMock(return_value=pd.Series(24.0, index=future, name="price"))
        market.last_core = pd.Series(30.0, index=future, name="price")
        published = last_known - 4 * SLOT
        timestral.load = MagicMock()
        timestral.load.comparison = AsyncMock(return_value=(published, {"trees": pd.Series(40.0, index=index), "timestral": pd.Series(42.0, index=index)}))
        monkeypatch.setattr(priceapi, "timestral", timestral)
        monkeypatch.setattr(priceapi, "market_route", market)

        manager = RegionPriceManager(PriceRegionName.DE, sample_region)
        manager.forecastlog = ForecastLog(str(tmp_path), "DE_LU")
        manager.loadforecastlog = ForecastLog(str(tmp_path), "DE_LU", "loadforecastlog", ("trees", "timestral"))
        manager.coreforecastlog = ForecastLog(str(tmp_path), "DE_LU", "coreforecastlog", ("trees", "market", "core"))
        monkeypatch.setattr(priceapi.base_models, "get_base", MagicMock(return_value=MagicMock()))
        manager.predictor.last_data_update = MagicMock(return_value=datetime.now(timezone.utc))
        manager.predictor.train = AsyncMock()
        manager.predictor.predict = AsyncMock(side_effect=lambda *args, **kwargs: trees())
        manager.predictor.pricestore.get_last_known = MagicMock(return_value=last_known)
        manager.predictor.cleanup = MagicMock()

        await manager.update_data_if_needed()

        # a third each right after the last known price, the tree models alone before it
        assert manager.cachedprices.loc[future[0], "price"] == pytest.approx(18.0)
        assert manager.cachedprices.loc[last_known, "price"] == pytest.approx(12.0)
        assert manager.cachedeval.loc[future[0], "price"] == pytest.approx(18.0)

        logged = ForecastLog.read(manager.forecastlog.path)
        assert len(logged) == ForecastLog.HORIZON
        assert (logged["last_known"] == last_known).all()
        first = logged.iloc[0]
        assert (first["trees"], first["timestral"], first["market"], first["price"]) == pytest.approx((12.0, 18.0, 24.0, 18.0))

        # the two forecasts of the residual load, after the last published figure
        loads = ForecastLog.read(manager.loadforecastlog.path)
        assert list(loads.columns) == ["time", "issued", "last_known", "trees", "timestral"]
        assert loads["time"].min() == published + SLOT and len(loads) == ForecastLog.HORIZON
        assert (loads["trees"] == 40.0).all() and (loads["timestral"] == 42.0).all()

        # the core of the market model, beside the tree models and the market model it is the core of
        cores = ForecastLog.read(manager.coreforecastlog.path)
        assert list(cores.columns) == ["time", "issued", "last_known", "trees", "market", "core"]
        assert len(cores) == ForecastLog.HORIZON and (cores["core"] == 30.0).all() and (cores["market"] == 24.0).all()

    @pytest.mark.asyncio
    async def test_update_without_the_market_model(self, sample_region, tmp_path, monkeypatch):
        import pandas as pd

        from predictor.api import priceapi
        from predictor.model.forecastlog import ForecastLog
        from predictor.model.timestralblend import SLOT, TimestralBlend

        last_known = pd.Timestamp("2025-11-01T22:45:00Z")
        index = pd.date_range(last_known - 8 * SLOT, periods=9 + 192, freq="15min")
        future = index[index > last_known]

        timestral = TimestralBlend("some-model")
        timestral.forecast = AsyncMock(return_value=pd.Series(18.0, index=future, name="price"))
        monkeypatch.setattr(priceapi, "timestral", timestral)
        monkeypatch.setattr(priceapi, "market_route", None)

        manager = RegionPriceManager(PriceRegionName.DE, sample_region)
        manager.forecastlog = ForecastLog(str(tmp_path), "DE_LU")
        manager.loadforecastlog = ForecastLog(str(tmp_path), "DE_LU", "loadforecastlog", ("trees", "timestral"))
        manager.coreforecastlog = ForecastLog(str(tmp_path), "DE_LU", "coreforecastlog", ("trees", "market", "core"))
        monkeypatch.setattr(priceapi.base_models, "get_base", MagicMock(return_value=MagicMock()))
        manager.predictor.last_data_update = MagicMock(return_value=datetime.now(timezone.utc))
        manager.predictor.train = AsyncMock()
        manager.predictor.predict = AsyncMock(side_effect=lambda *args, **kwargs: pd.DataFrame({"price": 12.0}, index=index))
        manager.predictor.pricestore.get_last_known = MagicMock(return_value=last_known)
        manager.predictor.cleanup = MagicMock()

        await manager.update_data_if_needed()

        assert manager.cachedprices.loc[future[0], "price"] == pytest.approx(15.0)
        first = ForecastLog.read(manager.forecastlog.path).iloc[0]
        assert (first["trees"], first["timestral"], first["price"]) == pytest.approx((12.0, 18.0, 15.0))
        assert pd.isna(first["market"])
