from __future__ import annotations

import asyncio
import json
import threading
import time
import traceback
from decimal import Decimal
from typing import Any

import pytest

from alltick import AllTickClient, AllTickWebSocketError


class FakeConnection:
    def __init__(self):
        self.messages = []
        self.sent = []
        self.times = []
        self.closed = False
        self.heartbeat = threading.Event()

    def connect(self, uri, **kwargs):
        self.times.append(time.monotonic())
        return self

    def send(self, value):
        message = json.loads(value)
        self.sent.append(message)
        self.times.append(time.monotonic())
        if message["cmd_id"] == 22000:
            self.heartbeat.set()

    def recv(self, timeout=None):
        if not self.messages:
            raise TimeoutError
        return json.dumps(self.messages.pop(0))

    def close(self):
        self.closed = True


@pytest.fixture
def connection(monkeypatch):
    socket = FakeConnection()
    monkeypatch.setattr("alltick.websocket.connect", socket.connect)
    return socket


@pytest.fixture
def client(monkeypatch, request):
    now = [100.0]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    monkeypatch.setattr(time, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds))
    with AllTickClient(request.node.name) as sdk:
        yield sdk


def test_trade_envelope_pacing_and_unsubscribe_ack(client, connection):
    connection.messages = [
        {"cmd_id": 22005, "ret": 200},
        {"cmd_id": 22998, "data": {"code": "AAPL.US", "price": "10.25"}},
        {"cmd_id": 22007, "ret": 200},
    ]
    with client.stream("AAPL.US", max_events=1, timeout=1) as events:
        received = list(events)
    assert len(received) == 1
    assert received[0].data.price == Decimal("10.25")
    assert connection.sent[0]["cmd_id"] == 22004
    assert connection.sent[0]["data"] == {"symbol_list": [{"code": "AAPL.US"}]}
    assert connection.sent[-1]["cmd_id"] == 22006
    assert connection.closed and not connection.messages
    assert connection.times[1] - connection.times[0] >= 3


def test_stream_replace_list_and_depth_level(client, connection):
    connection.messages = [
        {"cmd_id": 22003, "ret": 200},
        {"cmd_id": 22003, "ret": 200},
        {"cmd_id": 22999, "data": {"code": "TSLA.US", "bids": [{"price": "1", "volume": "2"}]}},
        {"cmd_id": 22007, "ret": 200},
    ]
    stream = client.stream("AAPL.US", channel="depth", max_events=1, timeout=1)
    with stream as events:
        stream.replace(["TSLA.US"])
        received = list(events)
    assert len(received) == 1
    assert received[0].data.symbol == "TSLA.US"
    for message, code in zip(connection.sent[:2], ["AAPL.US", "TSLA.US"], strict=True):
        assert message["data"] == {"symbol_list": [{"code": code, "depth_level": 5}]}
    assert connection.times[2] - connection.times[1] >= 3


@pytest.mark.parametrize("command,subscribed", [(22005, False), (999, False), (999, True)])
def test_stream_606_is_immediate(client, connection, command, subscribed):
    if subscribed:
        connection.messages.append({"cmd_id": 22005, "ret": 200})
    connection.messages.extend([{"cmd_id": command, "ret": 606}, {"cmd_id": 22005, "ret": 400}])
    with pytest.raises(AllTickWebSocketError, match="606"), client.stream("AAPL.US") as events:
        next(events)
    assert connection.closed
    assert connection.messages[-1]["ret"] == 400


def test_heartbeat_expiry_during_continuous_quotes(client, connection):
    connection.messages = [{"cmd_id": 22005, "ret": 200}] + [
        {"cmd_id": 22998, "data": {"code": "AAPL.US", "price": "1"}}
    ] * 3
    with (
        pytest.raises(AllTickWebSocketError, match="heartbeat"),
        client.stream("Apple", timeout=30) as events,
    ):
        next(events)
        time.sleep(21)
        next(events)


def test_heartbeat_sender_and_ack(client, connection, monkeypatch):
    monkeypatch.setattr("alltick.websocket.WS_HEARTBEAT_SECONDS", 0.05)
    connection.messages = [
        {"cmd_id": 22005, "ret": 200},
        {"cmd_id": 22001, "ret": 200},
        {"cmd_id": 22998, "data": {"code": "AAPL.US", "price": "1"}},
        {"cmd_id": 22007, "ret": 200},
    ]
    with client.stream("Apple") as events:
        assert connection.heartbeat.wait(1)
        assert next(events).symbol == "AAPL.US"
    assert not connection.messages


def test_unsubscribe_rejection_closes_socket(client, connection):
    connection.messages = [{"cmd_id": 22005, "ret": 200}, {"cmd_id": 22007, "ret": 400}]
    with pytest.raises(AllTickWebSocketError, match="400"), client.stream("Apple"):
        pass
    assert connection.closed


def test_stream_works_inside_running_event_loop(client, connection):
    connection.messages = [
        {"cmd_id": 22005, "ret": 200},
        {"cmd_id": 22998, "data": {"code": "AAPL.US", "price": "1"}},
        {"cmd_id": 22007, "ret": 200},
    ]

    async def run():
        with client.stream("AAPL.US", max_events=1, timeout=1) as events:
            assert len(list(events)) == 1

    asyncio.run(run())


def test_websocket_connect_failure_redacts_traceback_locals(monkeypatch):
    class FailingConnector:
        def __init__(self, secret: str) -> None:
            self.secret = secret

        def __call__(self, uri: str, **kwargs: Any) -> Any:
            raise RuntimeError(f"token={self.secret} uri={uri}")

    monkeypatch.setattr("alltick.websocket.connect", FailingConnector("ws secret/+token"))
    with AllTickClient("ws secret/+token") as sdk:
        with pytest.raises(AllTickWebSocketError) as info, sdk.stream("AAPL.US", timeout=1):
            pass
        rendered = "".join(
            traceback.TracebackException.from_exception(info.value, capture_locals=True).format()
        )
        assert "ws secret/+token" not in rendered
        assert "ws%20secret%2F%2Btoken" not in rendered
        assert "ws+secret%2F%2Btoken" not in rendered
