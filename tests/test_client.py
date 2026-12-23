from __future__ import annotations

from decimal import Decimal

import httpx
import pytest
import respx

from alltick import AllTickClient
from alltick.errors import (
    AllTickAPIError,
    LocalRateLimitError,
    UnsupportedIntervalError,
    ValidationError,
)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ALLTICK_API_KEY", "sample-key")
    return AllTickClient(pace_seconds=0, allow_unsafe_pace=True)


@respx.mock
def test_quote_mixed_market_and_raw(client):
    stock = respx.post("https://quote.alltick.co/quote-stock-b-api/v1/quote").mock(
        return_value=httpx.Response(
            200,
            json={
                "ret": 200,
                "trace": "stock",
                "data": {
                    "tick_list": [
                        {"code": "AAPL.US", "price": "10.123", "volume": "0", "unknown": "x"}
                    ]
                },
            },
        )
    )
    other = respx.post("https://quote.alltick.co/quote-b-api/v1/quote").mock(
        return_value=httpx.Response(
            200,
            json={
                "ret": 200,
                "trace": "other",
                "data": {"tick_list": [{"code": "BTCUSDT", "price": "1.20"}]},
            },
        )
    )
    result = client.quote(["AAPL.US", "BTCUSDT"])
    assert stock.called and other.called
    assert [item.symbol for item in result] == ["AAPL.US", "BTCUSDT"]
    assert result[0].price == Decimal("10.123")
    assert result[0].volume == Decimal("0")
    assert result.meta.gateways == ("quote-stock-b-api", "quote-b-api")


@respx.mock
def test_http_400_ret_is_preserved(client):
    respx.post("https://quote.alltick.co/quote-stock-b-api/v1/quote").mock(
        return_value=httpx.Response(400, json={"ret": 600, "msg": "code invalid"})
    )
    with pytest.raises(AllTickAPIError) as info:
        client.quote("AAPL.US")
    assert info.value.http_status == 400
    assert info.value.ret == 600
    assert info.value.reason == "symbol"


@respx.mock
def test_kline_single_encoding_and_batch_shape(client):
    route = respx.get("https://quote.alltick.co/quote-b-api/v1/kline").mock(
        return_value=httpx.Response(
            200, json={"ret": 200, "data": {"kline_list": [{"open_price": "1.10"}]}}
        )
    )
    result = client.kline("BTCUSDT", interval="1h", limit=3)
    assert result[0].open_price == Decimal("1.10")
    assert route.calls[0].request.url.params["query"]
    batch = respx.post("https://quote.alltick.co/quote-stock-b-api/v1/batch-kline").mock(
        return_value=httpx.Response(
            200,
            json={
                "ret": 200,
                "data": {
                    "kline_list": [
                        {
                            "code": "AAPL.US",
                            "kline_type": 8,
                            "kline_data": [{"timestamp": "1", "close_price": "10"}],
                        }
                    ]
                },
            },
        )
    )
    rows = client.batch_kline(["AAPL.US"])
    assert batch.called and rows[0].bars[0].close_price == Decimal("10")


def test_stock_interval_and_limits(client):
    with pytest.raises(UnsupportedIntervalError):
        client.kline("AAPL.US", interval="2h")
    with pytest.raises(ValidationError):
        client.kline("AAPL.US", limit=501)


@respx.mock
def test_halts_schema_and_nonblocking_gate(client):
    respx.get("https://quote.alltick.co/v1/trading-status/nasdaq/1/2").mock(
        return_value=httpx.Response(
            200,
            json={
                "success": True,
                "totalCount": 1,
                "data": [{"symbol": "AAPL", "pauseThresholdPrice": "0"}],
            },
        )
    )
    result = client.trading_status("nasdaq", size=2)
    assert result.total_count == 1
    assert result[0].pause_threshold_price == Decimal("0")
    with pytest.raises(LocalRateLimitError):
        client.trading_status("sse")
