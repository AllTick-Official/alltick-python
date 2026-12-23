"""Bounded synchronous WebSocket stream implementation."""

from __future__ import annotations

import contextlib
import json
import logging
import queue
import threading
import time
import uuid
from collections.abc import Iterator, Sequence
from decimal import Decimal
from typing import Any, cast
from urllib.parse import quote

from websockets.sync.client import connect

from .credentials import SecretString, redact_text
from .errors import AllTickWebSocketError
from .models import StreamEvent, order_book_from_row, quote_from_row
from .protocol import LIMITS, USER_AGENT, WS_COMMANDS, WS_HEARTBEAT_SECONDS
from .rate_limit import RateLimiter
from .routing import resolve_symbol

_LOGGER = logging.getLogger("alltick.websocket")
_LOGGER.addHandler(logging.NullHandler())
_LOGGER.propagate = False
_HEARTBEAT_ACK_TIMEOUT = 2 * WS_HEARTBEAT_SECONDS


class StreamContext:
    def __init__(
        self,
        symbols: Sequence[str],
        *,
        channel: str,
        max_events: int,
        timeout: float,
        credential: SecretString,
        ws_base_url: str,
        limiter: RateLimiter,
    ) -> None:
        self._channel = channel
        self._parse_event = order_book_from_row if channel == "depth" else quote_from_row
        self._max_events = max_events
        self._timeout = timeout
        self._credential = credential
        self._ws_base_url = ws_base_url
        self._limiter = limiter
        self._connection: Any = None
        self._heartbeat_stop = threading.Event()
        self._heartbeat: threading.Thread | None = None
        self._send_lock = threading.Lock()
        self._seq = 0
        self._last_heartbeat_ack = 0.0
        self._queue: queue.Queue[StreamEvent] = queue.Queue(maxsize=256)
        self._resolved = [resolve_symbol(item) for item in symbols]
        if len({item.market for item in self._resolved}) != 1:
            raise AllTickWebSocketError("WebSocket symbols must use one gateway")
        if not ws_base_url.lower().startswith("wss://"):
            raise AllTickWebSocketError("WebSocket origin must use wss")
        self._gateway = self._resolved[0].market
        self._prefix = self._resolved[0].ws_prefix

    def __enter__(self) -> Iterator[StreamEvent]:
        try:
            self._limiter.reserve_ws(self._credential.get_secret_value(), self._gateway)
            self._connection = self._connect()
            self._last_heartbeat_ack = time.monotonic()
            self._heartbeat = threading.Thread(
                target=self._heartbeat_loop, name="alltick-heartbeat", daemon=True
            )
            self._heartbeat.start()
            self._subscribe()
            return self._iterate()
        except BaseException:
            self._disconnect()
            raise

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if exc_type is None:
            self.close()
        else:
            self._disconnect()

    def _connect(self) -> Any:
        key = self._credential.get_secret_value()
        uri = f"{self._ws_base_url}/{self._prefix}?token={quote(key, safe='')}"
        try:
            return connect(
                uri,
                logger=_LOGGER,
                user_agent_header=USER_AGENT,
                open_timeout=self._timeout,
                close_timeout=min(1.0, self._timeout),
            )
        except Exception as exc:
            safe = redact_text(str(exc), self._credential)
            del uri, key
            raise AllTickWebSocketError(safe, secret=self._credential) from None

    def _send(self, cmd_id: int, data: dict[str, Any]) -> None:
        with self._send_lock:
            if self._connection is None:
                raise AllTickWebSocketError("WebSocket is not connected")
            self._seq += 1
            envelope = {
                "cmd_id": cmd_id,
                "seq_id": self._seq,
                "trace": str(uuid.uuid4()),
                "data": data,
            }
            try:
                self._connection.send(json.dumps(envelope, separators=(",", ":")))
            except Exception as exc:
                raise AllTickWebSocketError(str(exc), secret=self._credential) from None

    def _symbols_data(self) -> list[dict[str, Any]]:
        options = {"depth_level": 5} if self._channel == "depth" else {}
        return [{"code": item.code, **options} for item in self._resolved]

    def _subscribe(self) -> None:
        self._limiter.reserve_ws(self._credential.get_secret_value(), self._gateway)
        self._send(WS_COMMANDS[self._channel], {"symbol_list": self._symbols_data()})
        self._await_ack(self._channel + "Ack", min(10.0, self._timeout))

    def replace(self, symbols: Sequence[str]) -> None:
        """Replace the channel subscription with a complete symbol list."""
        if self._connection is None:
            raise AllTickWebSocketError("WebSocket is not connected")
        if not 1 <= len(symbols) <= int(LIMITS["symbols"]):
            raise AllTickWebSocketError(f"symbols length must be between 1 and {LIMITS['symbols']}")
        resolved = [resolve_symbol(item) for item in symbols]
        if {item.market for item in resolved} != {self._gateway}:
            raise AllTickWebSocketError("WebSocket symbols must use one gateway")
        self._resolved = resolved
        self._subscribe()

    def _heartbeat_loop(self) -> None:
        while not self._heartbeat_stop.wait(float(WS_HEARTBEAT_SECONDS)):
            try:
                self._send(WS_COMMANDS["heartbeat"], {})
            except AllTickWebSocketError:
                self._heartbeat_stop.set()
                return

    def _receive(self, deadline: float, *, closing: bool = False) -> dict[str, Any] | None:
        while time.monotonic() < deadline:
            until = deadline
            if not closing:
                if self._heartbeat_stop.is_set():
                    raise AllTickWebSocketError("WebSocket heartbeat sender stopped")
                until = min(until, self._last_heartbeat_ack + _HEARTBEAT_ACK_TIMEOUT)
            remaining = until - time.monotonic()
            if remaining <= 0:
                if until == deadline:
                    return None
                raise AllTickWebSocketError("WebSocket heartbeat acknowledgement timed out")
            try:
                raw = self._connection.recv(timeout=remaining)
            except TimeoutError:
                if until < deadline:
                    raise AllTickWebSocketError(
                        "WebSocket heartbeat acknowledgement timed out"
                    ) from None
                return None
            except Exception as exc:
                raise AllTickWebSocketError(str(exc), secret=self._credential) from None
            try:
                message = json.loads(raw, parse_float=Decimal)
            except (TypeError, ValueError):
                raise AllTickWebSocketError("Invalid WebSocket message") from None
            if not isinstance(message, dict):
                raise AllTickWebSocketError("Invalid WebSocket envelope")
            if message.get("ret") == 606:
                raise AllTickWebSocketError(
                    "WebSocket rate limited (ret=606); wait at least 3 seconds"
                )
            if message.get("cmd_id") != WS_COMMANDS["heartbeatAck"]:
                return cast(dict[str, Any], message)
            if message.get("ret", 200) != 200:
                raise AllTickWebSocketError("WebSocket heartbeat rejected")
            self._last_heartbeat_ack = time.monotonic()
        return None

    def _await_ack(self, name: str, timeout: float) -> None:
        deadline = time.monotonic() + timeout
        while (message := self._receive(deadline, closing=name == "unsubscribeAck")) is not None:
            if message.get("cmd_id") != WS_COMMANDS[name]:
                continue
            if message.get("ret") != 200:
                raise AllTickWebSocketError(
                    f"WebSocket {name} rejected with ret={message.get('ret')}",
                    secret=self._credential,
                )
            return
        raise AllTickWebSocketError(f"WebSocket {name} timed out")

    def _iterate(self) -> Iterator[StreamEvent]:
        deadline = time.monotonic() + self._timeout
        expected = WS_COMMANDS[self._channel + "Push"]
        count = 0
        while count < self._max_events:
            message = self._receive(deadline)
            if message is None:
                break
            data = message.get("data")
            if message.get("cmd_id") != expected or not isinstance(data, dict):
                continue
            parsed = self._parse_event(data)
            event = StreamEvent(
                self._gateway, self._channel, expected, parsed.symbol, parsed, message
            )
            self._queue.put_nowait(event)
            count += 1
            yield self._queue.get_nowait()

    def close(self) -> None:
        self._heartbeat_stop.set()
        try:
            if self._connection is not None:
                self._send(WS_COMMANDS["unsubscribe"], {"symbol_list": self._symbols_data()})
                self._await_ack("unsubscribeAck", min(1.0, self._timeout))
        finally:
            self._disconnect()

    def _disconnect(self) -> None:
        self._heartbeat_stop.set()
        if self._connection is not None:
            with contextlib.suppress(Exception):
                self._connection.close()
            self._connection = None
        if self._heartbeat is not None and self._heartbeat.is_alive():
            self._heartbeat.join(timeout=1.0)
