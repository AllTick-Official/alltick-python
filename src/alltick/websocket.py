"""Bounded synchronous WebSocket stream implementation."""

from __future__ import annotations

import contextlib
import inspect
import json
import logging
import queue
import threading
import time
import uuid
from collections.abc import Iterator, Sequence
from typing import Any, cast
from urllib.parse import quote

from websockets.exceptions import ConnectionClosed, WebSocketException
from websockets.sync.client import connect

from .credentials import SecretString, redact_text
from .errors import AllTickWebSocketError
from .models import OrderBook, Quote, StreamEvent, order_book_from_row, quote_from_row
from .protocol import LIMITS, USER_AGENT, WS_COMMANDS, WS_HEARTBEAT_SECONDS
from .rate_limit import RateLimiter
from .routing import resolve_symbol

_LOGGER = logging.getLogger("alltick.websocket")
_LOGGER.addHandler(logging.NullHandler())
_LOGGER.propagate = False


class StreamContext:
    def __init__(
        self,
        symbols: Sequence[str],
        channel: str,
        max_events: int,
        timeout: float,
        credential: SecretString,
        ws_base_url: str,
        limiter: RateLimiter,
        allow_insecure: bool = False,
    ) -> None:
        self._symbols = tuple(symbols)
        self._channel = channel
        self._max_events = max_events
        self._timeout = timeout
        self._credential = credential
        self._ws_base_url = ws_base_url.rstrip("/")
        self._limiter = limiter
        self._allow_insecure = allow_insecure
        self._connection: Any = None
        self._heartbeat_stop = threading.Event()
        self._heartbeat: threading.Thread | None = None
        self._send_lock = threading.Lock()
        self._seq = 0
        self._last_heartbeat_ack = time.monotonic()
        self._events: list[StreamEvent] = []
        self._queue: queue.Queue[StreamEvent] = queue.Queue(maxsize=256)
        self._resolved = [resolve_symbol(item) for item in symbols]
        gateways = {item.market for item in self._resolved}
        if len(gateways) != 1:
            raise AllTickWebSocketError("WebSocket symbols must use one gateway")
        if not allow_insecure and not self._ws_base_url.startswith("wss://"):
            raise AllTickWebSocketError("WebSocket origin must use wss")
        self._gateway = self._resolved[0].market
        self._prefix = self._resolved[0].ws_prefix

    def __enter__(self) -> Iterator[StreamEvent]:
        try:
            self._limiter.reserve_ws(self._credential.get_secret_value(), self._gateway)
            self._connection = self._connect()
            self._heartbeat = threading.Thread(
                target=self._heartbeat_loop, name="alltick-heartbeat", daemon=True
            )
            self._heartbeat.start()
            self._send_subscribe()
            self._await_subscription_ack()
            return self._iterate()
        except AllTickWebSocketError:
            self.close()
            raise
        except Exception as exc:
            self.close()
            raise AllTickWebSocketError(
                redact_text(str(exc), self._credential), secret=self._credential
            ) from None

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def _connect(self) -> Any:
        key = self._credential.get_secret_value()
        uri = f"{self._ws_base_url}/{self._prefix}?token={quote(key, safe='')}"
        try:
            signature = inspect.signature(connect)
            kwargs: dict[str, Any] = {
                "logger": _LOGGER,
                "user_agent_header": USER_AGENT,
                "open_timeout": self._timeout,
            }
            if "additional_headers" in signature.parameters:
                kwargs["additional_headers"] = {"User-Agent": USER_AGENT}
            elif "extra_headers" in signature.parameters:
                kwargs["extra_headers"] = {"User-Agent": USER_AGENT}
            return connect(uri, **kwargs)
        except Exception as exc:
            safe = redact_text(str(exc), self._credential)
            # Remove token-bearing locals before raising.  This matters when
            # callers render tracebacks with pytest's ``--showlocals``.
            del uri, key
            raise AllTickWebSocketError(safe, secret=self._credential) from None

    def _envelope(self, cmd_id: int, data: dict[str, Any]) -> dict[str, Any]:
        self._seq += 1
        return {"cmd_id": cmd_id, "seq_id": self._seq, "trace": str(uuid.uuid4()), "data": data}

    def _send(self, cmd_id: int, data: dict[str, Any]) -> None:
        if self._connection is None:
            raise AllTickWebSocketError("WebSocket is not connected")
        with self._send_lock:
            try:
                self._connection.send(
                    json.dumps(self._envelope(cmd_id, data), separators=(",", ":"))
                )
            except Exception as exc:
                raise AllTickWebSocketError(
                    redact_text(str(exc), self._credential), secret=self._credential
                ) from None

    def _symbols_data(self) -> list[dict[str, Any]]:
        return [
            {"code": item.code, **({"depth_level": 5} if self._channel == "depth" else {})}
            for item in self._resolved
        ]

    def _send_subscribe(self) -> None:
        command = WS_COMMANDS["depth"] if self._channel == "depth" else WS_COMMANDS["trade"]
        self._send(command, {"symbol_list": self._symbols_data()})

    def _await_subscription_ack(self) -> None:
        deadline = time.monotonic() + min(10.0, self._timeout)
        expected = WS_COMMANDS["depthAck"] if self._channel == "depth" else WS_COMMANDS["tradeAck"]
        while time.monotonic() < deadline:
            try:
                raw = self._connection.recv(timeout=max(0.1, deadline - time.monotonic()))
            except TimeoutError:
                continue
            except (ConnectionClosed, OSError, WebSocketException) as exc:
                raise AllTickWebSocketError(
                    redact_text(str(exc), self._credential), secret=self._credential
                ) from None
            except Exception as exc:
                raise AllTickWebSocketError(
                    redact_text(str(exc), self._credential), secret=self._credential
                ) from None
            message = self._parse(raw)
            command = message.get("cmd_id")
            if command == expected:
                if message.get("ret") != 200:
                    self._raise_ack_error(message)
                return
            if command == WS_COMMANDS["heartbeatAck"]:
                if message.get("ret", 200) != 200:
                    raise AllTickWebSocketError("WebSocket heartbeat rejected")
                self._last_heartbeat_ack = time.monotonic()
        raise AllTickWebSocketError("WebSocket subscription acknowledgement timed out")

    def _raise_ack_error(self, message: dict[str, Any]) -> None:
        ret = message.get("ret")
        text = f"WebSocket subscription rejected with ret={ret}"
        if ret == 606:
            text += "; wait at least 3 seconds before another connection or subscription"
        raise AllTickWebSocketError(text)

    def replace(self, symbols: Sequence[str]) -> None:
        """Replace the channel subscription with a complete symbol list."""

        if self._connection is None:
            raise AllTickWebSocketError("WebSocket is not connected")
        if not 1 <= len(symbols) <= int(LIMITS["symbols"]):
            raise AllTickWebSocketError("symbols length must be between 1 and 20")
        resolved = [resolve_symbol(item) for item in symbols]
        if {item.market for item in resolved} != {self._gateway}:
            raise AllTickWebSocketError("WebSocket symbols must use one gateway")
        self._limiter.reserve_ws(self._credential.get_secret_value(), self._gateway)
        self._symbols = tuple(symbols)
        self._resolved = resolved
        self._send_subscribe()
        self._await_subscription_ack()

    def _parse(self, raw: Any) -> dict[str, Any]:
        try:
            value = json.loads(raw.decode() if isinstance(raw, bytes) else raw, parse_float=str)
        except (TypeError, ValueError):
            raise AllTickWebSocketError("Invalid WebSocket message") from None
        if not isinstance(value, dict):
            raise AllTickWebSocketError("Invalid WebSocket envelope")
        return cast(dict[str, Any], value)

    def _heartbeat_loop(self) -> None:
        while not self._heartbeat_stop.wait(float(WS_HEARTBEAT_SECONDS)):
            try:
                self._send(WS_COMMANDS["heartbeat"], {})
            except (ConnectionClosed, OSError, WebSocketException):
                return
            except Exception:
                return

    def _iterate(self) -> Iterator[StreamEvent]:
        deadline = time.monotonic() + self._timeout
        while len(self._events) < self._max_events and time.monotonic() < deadline:
            try:
                raw = self._connection.recv(timeout=max(0.1, deadline - time.monotonic()))
            except TimeoutError:
                if time.monotonic() - self._last_heartbeat_ack > float(LIMITS["streamSeconds"]):
                    raise AllTickWebSocketError(
                        "WebSocket heartbeat acknowledgement timed out"
                    ) from None
                continue
            except (ConnectionClosed, OSError, WebSocketException) as exc:
                raise AllTickWebSocketError(
                    redact_text(str(exc), self._credential), secret=self._credential
                ) from None
            except Exception as exc:
                raise AllTickWebSocketError(
                    redact_text(str(exc), self._credential), secret=self._credential
                ) from None
            message = self._parse(raw)
            command = message.get("cmd_id")
            if command == WS_COMMANDS["heartbeatAck"]:
                if message.get("ret", 200) != 200:
                    raise AllTickWebSocketError("WebSocket heartbeat rejected")
                self._last_heartbeat_ack = time.monotonic()
                continue
            if command == WS_COMMANDS["unsubscribeAck"] and message.get("ret") != 200:
                self._raise_ack_error(message)
            expected_push = (
                WS_COMMANDS["depthPush"] if self._channel == "depth" else WS_COMMANDS["tradePush"]
            )
            if command != expected_push:
                continue
            data = message.get("data")
            if not isinstance(data, dict):
                continue
            if self._channel == "depth":
                parsed: Quote | OrderBook = order_book_from_row(data)
                symbol = parsed.symbol
            else:
                parsed = quote_from_row(data)
                symbol = parsed.symbol
            event = StreamEvent(self._gateway, self._channel, int(command), symbol, parsed, message)
            try:
                self._queue.put_nowait(event)
            except queue.Full:
                raise AllTickWebSocketError(
                    "WebSocket event queue exceeded its 256-event bound"
                ) from None
            self._events.append(event)
            yield self._queue.get_nowait()

    def close(self) -> None:
        self._heartbeat_stop.set()
        try:
            if self._connection is not None:
                with contextlib.suppress(Exception):
                    self._send(WS_COMMANDS["unsubscribe"], {"symbol_list": self._symbols_data()})
                with contextlib.suppress(Exception):
                    self._connection.close()
        finally:
            if self._heartbeat is not None and self._heartbeat.is_alive():
                self._heartbeat.join(timeout=1.0)
            self._connection = None
