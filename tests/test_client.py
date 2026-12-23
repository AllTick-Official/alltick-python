from __future__ import annotations

import json
from decimal import Decimal

import httpx
import pytest
import respx

from alltick import AllTickClient, BatchKlineItem
from alltick.errors import (
    AllTickAPIError,
    LocalRateLimitError,
    UnsupportedIntervalError,
    ValidationError,
)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ALLTICK_API_KEY", "sample-key")
    with AllTickClient(pace_seconds=0, allow_unsafe_pace=True) as sdk:
        yield sdk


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
def test_kline_single_encoding(client):
    route = respx.get("https://quote.alltick.co/quote-b-api/v1/kline").mock(
        return_value=httpx.Response(
            200, json={"ret": 200, "data": {"kline_list": [{"open_price": "1.10"}]}}
        )
    )
    result = client.kline("BTCUSDT", interval="1h", limit=3)
    assert result[0].open_price == Decimal("1.10")
    query = json.loads(route.calls[0].request.url.params["query"])
    assert query["data"]["code"] == "BTCUSDT"
    assert query["data"]["query_kline_num"] == 3


@respx.mock
def test_batch_shape(client):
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


@respx.mock
def test_same_symbol_distinct_intervals(client):
    rows = [{"code": "AAPL.US", "kline_type": kind, "kline_data": []} for kind in (8, 1)]
    respx.post("https://quote.alltick.co/quote-stock-b-api/v1/batch-kline").respond(
        200, json={"ret": 200, "data": {"kline_list": rows}}
    )
    result = client.batch_kline(
        [BatchKlineItem("Apple", "1m"), "AAPL.US", BatchKlineItem("Apple", "1h")]
    )
    assert [row.interval for row in result] == ["1m", "1d"]
    assert result.meta.missing == ("AAPL.US",)


@respx.mock
def test_equity_response_without_suffix_respects_exchange(client):
    rows = [
        {"symbol": "AAPL", "exchange": "HK"},
        {"symbol": "AAPL", "exchange": "NASDAQ"},
        {"symbol": "700"},
    ]
    respx.post("https://quote.alltick.co/quote-stock-b-api/v1/stock-info").respond(
        200, json={"ret": 200, "data": {"static_info_list": rows}}
    )
    result = client.stock_info(["Apple", "腾讯"])
    assert [item.requested_code for item in result] == ["AAPL.US", "700.HK"]
    assert result[0].exchange == "NASDAQ"
    assert not result.meta.missing


@respx.mock
def test_depth_alias_not_missing(client):
    respx.post("https://quote.alltick.co/quote-stock-b-api/v1/depth").respond(
        200, json={"ret": 200, "data": {"tick_list": [{"code": "AAPL.US"}]}}
    )
    result = client.depth(["Apple", "腾讯"])
    assert result[0].symbol == "AAPL.US"
    assert result.meta.missing == ("700.HK",)


@respx.mock
def test_isolation_keeps_single_traces_and_propagates_non_symbol_errors(client):
    route = respx.post("https://quote.alltick.co/quote-stock-b-api/v1/quote")
    invalid = httpx.Response(400, json={"ret": 600})
    valid = httpx.Response(
        200,
        json={"ret": 200, "trace": "ok", "data": {"tick_list": [{"code": "AAPL.US", "price": 1}]}},
    )
    route.mock(side_effect=[invalid, valid, invalid, invalid, httpx.Response(403)])
    result = client.quote(["Apple", "BAD.US"], isolate_invalid=True)
    assert result.meta.missing == ("BAD.US",)
    assert result.meta.trace_ids == ("ok",)
    assert result.meta.partial_errors == ("BAD.US: ret=600",)
    with pytest.raises(AllTickAPIError) as error:
        client.quote(["Apple", "BAD.US"], isolate_invalid=True)
    assert error.value.http_status == 403


@respx.mock
@pytest.mark.parametrize(
    "endpoint,field,row",
    [
        ("quote", "tick_list", {"code": "AAPL.US", "price": 1, "trade_direction": True}),
        ("batch-kline", "kline_list", {"code": "AAPL.US", "kline_type": True}),
    ],
)
def test_reject_boolean_numeric_fields(client, endpoint, field, row):
    respx.post(f"https://quote.alltick.co/quote-stock-b-api/v1/{endpoint}").respond(
        200, json={"ret": 200, "data": {field: [row]}}
    )
    with pytest.raises(AllTickAPIError):
        if endpoint == "quote":
            client.quote("Apple")
        else:
            client.batch_kline(["Apple"])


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
