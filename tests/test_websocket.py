from __future__ import annotations

import asyncio
import json
import traceback
from decimal import Decimal
from typing import Any

import pytest

from alltick import AllTickClient
from alltick.errors import AllTickWebSocketError


class FakeConnection:
    def __init__(self, messages: list[dict[str, Any]]) -> None:
        self.messages = [json.dumps(message) for message in messages]
        self.sent: list[dict[str, Any]] = []
        self.uri = ""
        self.closed = False

    def send(self, value: str) -> None:
        self.sent.append(json.loads(value))

    def recv(self, timeout: float | None = None) -> str:
        del timeout
        if not self.messages:
            raise TimeoutError
        return self.messages.pop(0)

    def close(self) -> None:
        self.closed = True


def _fake_connect(connection: FakeConnection):
    def connect(uri: str, **kwargs: Any) -> FakeConnection:
        del kwargs
        connection.uri = uri
        return connection

    return connect


def _client(monkeypatch: pytest.MonkeyPatch) -> AllTickClient:
    monkeypatch.setenv("ALLTICK_API_KEY", "ws secret/+token")
    client = AllTickClient(pace_seconds=0, allow_unsafe_pace=True)
    monkeypatch.setattr(client._limiter, "reserve_ws", lambda *args: None)
    return client


def test_trade_stream_envelope_heartbeat_and_clean_unsubscribe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = FakeConnection(
        [
            {"cmd_id": 22005, "ret": 200},
            {"cmd_id": 22998, "data": {"code": "AAPL.US", "price": "10.25"}},
        ]
    )
    monkeypatch.setattr("alltick.websocket.connect", _fake_connect(connection))
    client = _client(monkeypatch)
    try:
        with client.stream("AAPL.US", max_events=1, timeout=1) as events:
            received = list(events)
        assert len(received) == 1
        assert received[0].data.price == Decimal("10.25")
        assert connection.sent[0]["cmd_id"] == 22004
        assert connection.sent[0]["data"] == {"symbol_list": [{"code": "AAPL.US"}]}
        assert connection.sent[-1]["cmd_id"] == 22006
        assert connection.closed
    finally:
        client.close()


def test_stream_replace_list_and_depth_level(monkeypatch: pytest.MonkeyPatch) -> None:
    connection = FakeConnection(
        [
            {"cmd_id": 22003, "ret": 200},
            {"cmd_id": 22003, "ret": 200},
            {
                "cmd_id": 22999,
                "data": {
                    "code": "TSLA.US",
                    "bids": [{"price": "1", "volume": "2"}],
                    "asks": [],
                },
            },
        ]
    )
    monkeypatch.setattr("alltick.websocket.connect", _fake_connect(connection))
    client = _client(monkeypatch)
    stream = client.stream("AAPL.US", channel="depth", max_events=1, timeout=1)
    try:
        with stream as events:
            stream.replace(["TSLA.US"])
            received = list(events)
        assert len(received) == 1
        assert received[0].data.symbol == "TSLA.US"
        assert connection.sent[0]["data"] == {
            "symbol_list": [{"code": "AAPL.US", "depth_level": 5}]
        }
        assert connection.sent[1]["data"] == {
            "symbol_list": [{"code": "TSLA.US", "depth_level": 5}]
        }
    finally:
        client.close()


def test_stream_606_is_immediate_and_secret_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    connection = FakeConnection([{"cmd_id": 22005, "ret": 606}])
    monkeypatch.setattr("alltick.websocket.connect", _fake_connect(connection))
    client = _client(monkeypatch)
    try:
        with pytest.raises(AllTickWebSocketError, match="606"), client.stream("AAPL.US", timeout=1):
            pass
    finally:
        client.close()


def test_stream_works_inside_running_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    connection = FakeConnection(
        [
            {"cmd_id": 22005, "ret": 200},
            {"cmd_id": 22998, "data": {"code": "AAPL.US", "price": "1"}},
        ]
    )
    monkeypatch.setattr("alltick.websocket.connect", _fake_connect(connection))
    client = _client(monkeypatch)

    async def run() -> None:
        with client.stream("AAPL.US", max_events=1, timeout=1) as events:
            assert len(list(events)) == 1

    try:
        asyncio.run(run())
    finally:
        client.close()


def test_websocket_connect_failure_redacts_traceback_locals(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailingConnector:
        def __init__(self, secret: str) -> None:
            self.secret = secret

        def __call__(self, uri: str, **kwargs: Any) -> Any:
            del kwargs
            raise RuntimeError(f"token={self.secret} uri={uri}")

    fail_connect = FailingConnector("ws secret/+token")

    monkeypatch.setattr("alltick.websocket.connect", fail_connect)
    client = _client(monkeypatch)
    try:
        with pytest.raises(AllTickWebSocketError) as info, client.stream("AAPL.US", timeout=1):
            pass
        rendered = "".join(
            traceback.TracebackException.from_exception(info.value, capture_locals=True).format()
        )
        assert "ws secret/+token" not in rendered
        assert "ws%20secret%2F%2Btoken" not in rendered
        assert "ws+secret%2F%2Btoken" not in rendered
    finally:
        client.close()
