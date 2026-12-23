"""Synchronous AllTick REST and bounded WebSocket client."""

from __future__ import annotations

import json
import uuid
from collections import Counter, defaultdict, deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal, TypeVar

import httpx

from .credentials import MISSING_API_KEY_MESSAGE, resolve_credential
from .errors import (
    AllTickAPIError,
    InvalidSymbolError,
    MissingAPIKeyError,
    UnsupportedIntervalError,
    ValidationError,
)
from .models import (
    BatchKlineItem,
    BatchKlineResult,
    BatchMeta,
    Interval,
    KlineSeries,
    OrderBook,
    Quote,
    ResultList,
    StockInfo,
    TradingStatusPage,
    batch_kline_from_row,
    kline_bar_from_row,
    order_book_from_row,
    quote_from_row,
    stock_info_from_row,
    trading_status_from_row,
)
from .protocol import ENDPOINTS, EXCHANGES, INTERVAL_MAP, LIMITS, ORIGIN, STOCK_EXCLUDED_INTERVALS
from .rate_limit import RateLimiter
from .routing import ResolvedSymbol, resolve_symbol, stock_info_match
from .transport import HttpTransport
from .websocket import StreamContext

Symbols = str | Sequence[str]
Snapshot = TypeVar("Snapshot", Quote, OrderBook)
Row = Mapping[str, Any]


def _check_range(name: str, value: int, maximum: int) -> None:
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValidationError(f"{name} must be between 1 and {maximum}")


def _symbols(value: Symbols) -> list[str]:
    values = [value] if isinstance(value, str) else list(value)
    _check_range("symbols length", len(values), LIMITS["symbols"])
    return values


def _kline_type(symbol: ResolvedSymbol, interval: Interval) -> int:
    if interval not in INTERVAL_MAP:
        raise UnsupportedIntervalError(interval, tuple(INTERVAL_MAP))
    if symbol.market == "stock" and interval in STOCK_EXCLUDED_INTERVALS:
        allowed = tuple(key for key in INTERVAL_MAP if key not in STOCK_EXCLUDED_INTERVALS)
        raise UnsupportedIntervalError(interval, allowed)
    return INTERVAL_MAP[interval]


@dataclass
class _Batch:
    sources: list[str] = field(default_factory=list)
    gateways: list[str] = field(default_factory=list)
    traces: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    rows: list[Row] = field(default_factory=list)

    def collect(self, payload: Row, endpoint: str) -> None:
        trace = payload.get("trace")
        if isinstance(trace, str) and trace:
            self.traces.append(trace)
        data = payload.get("data")
        key = ENDPOINTS[endpoint]["result"]
        rows = data.get(key) if isinstance(data, Mapping) else data
        if not isinstance(rows, list):
            raise AllTickAPIError(f"Response data.{key} is not a list")
        self.rows.extend(row for row in rows if isinstance(row, Mapping))

    def meta(self, missing: Sequence[str] = ()) -> BatchMeta:
        return BatchMeta(
            sources=tuple(self.sources),
            gateways=tuple(self.gateways),
            trace_ids=tuple(self.traces),
            fetched_at=datetime.now(timezone.utc).isoformat(),
            missing=tuple(missing),
            partial_errors=tuple(self.errors),
        )


class AllTickClient:
    """Synchronous client for the AllTick REST v1 and bounded WebSocket APIs."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        timeout: float = 8.0,
        pace_seconds: float = 1.1,
        allow_unsafe_pace: bool = False,
        max_retries: int = 2,
        base_url: str = ORIGIN,
        ws_base_url: str = "wss://quote.alltick.co",
        http_client: httpx.Client | None = None,
    ) -> None:
        credential = resolve_credential(api_key)
        if credential is None:
            raise MissingAPIKeyError(MISSING_API_KEY_MESSAGE)
        if timeout <= 0:
            raise ValidationError("timeout must be positive")
        if not ws_base_url.lower().startswith("wss://"):
            raise ValueError("ws_base_url must use wss")
        self._ws_base_url = ws_base_url.rstrip("/")
        self._credential = credential
        self._limiter = RateLimiter(pace_seconds, allow_unsafe_pace=allow_unsafe_pace)
        self._transport = HttpTransport(
            credential,
            base_url=base_url,
            timeout=timeout,
            limiter=self._limiter,
            max_retries=max_retries,
            http_client=http_client,
        )

    def __enter__(self) -> AllTickClient:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        self._transport.close()

    @property
    def api_key_present(self) -> bool:
        return bool(self._credential.get_secret_value())

    def resolve(self, symbol: str) -> ResolvedSymbol:
        return resolve_symbol(symbol)

    def _batch(
        self,
        endpoint: str,
        symbols: Sequence[ResolvedSymbol],
        isolate_invalid: bool,
        *,
        kline_types: Sequence[int] | None = None,
    ) -> _Batch:
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for index, symbol in enumerate(symbols):
            item: dict[str, Any] = {"code": symbol.code}
            if kline_types is not None:
                item.update(
                    kline_type=kline_types[index],
                    kline_timestamp_end=0,
                    query_kline_num=LIMITS["batchBars"],
                    adjust_type=0,
                )
            groups[symbol.http_prefix].append(item)
        batch = _Batch()
        for gateway, items in groups.items():
            path = ENDPOINTS[endpoint]["path"].format(market=gateway)
            batch.sources.append(self._transport.url(path))
            batch.gateways.append(gateway)
            try:
                batch.collect(self._post(path, items), endpoint)
            except AllTickAPIError as exc:
                if not isolate_invalid or exc.ret not in (600, 604):
                    raise
                for item in items:
                    try:
                        batch.collect(self._post(path, [item]), endpoint)
                    except AllTickAPIError as single_exc:
                        if single_exc.ret not in (600, 604):
                            raise
                        batch.errors.append(f"{item['code']}: ret={single_exc.ret}")
        return batch

    def _post(self, path: str, items: list[dict[str, Any]]) -> Row:
        body = {"trace": str(uuid.uuid4()), "data": {"symbol_list": items}}
        return self._transport.request("POST", path, body=body)

    def _snapshots(
        self,
        endpoint: str,
        symbols: Symbols,
        isolate_invalid: bool,
        parse: Callable[[Row], Snapshot],
    ) -> ResultList[Snapshot]:
        resolved = [resolve_symbol(value) for value in _symbols(symbols)]
        batch = self._batch(endpoint, resolved, isolate_invalid)
        snapshots = {item.symbol: item for item in map(parse, batch.rows)}
        missing = [item.code for item in resolved if item.code not in snapshots]
        return ResultList(
            (snapshots[item.code] for item in resolved if item.code in snapshots),
            batch.meta(missing),
        )

    def quote(self, symbols: Symbols, *, isolate_invalid: bool = False) -> ResultList[Quote]:
        return self._snapshots("quote", symbols, isolate_invalid, quote_from_row)

    def depth(self, symbols: Symbols, *, isolate_invalid: bool = False) -> ResultList[OrderBook]:
        return self._snapshots("depth", symbols, isolate_invalid, order_book_from_row)

    def kline(
        self,
        symbol: str,
        *,
        interval: Interval = "1d",
        limit: int = 50,
        end: int = 0,
        adjust_type: Literal[0] = 0,
    ) -> KlineSeries:
        _check_range("limit", limit, LIMITS["bars"])
        if type(end) is not int or end < 0:
            raise ValidationError("end must be >= 0")
        if type(adjust_type) is not int or adjust_type != 0:
            raise ValidationError("adjust_type must be 0")
        resolved = resolve_symbol(symbol)
        envelope = {
            "trace": str(uuid.uuid4()),
            "data": {
                "code": resolved.code,
                "kline_type": _kline_type(resolved, interval),
                "kline_timestamp_end": end,
                "query_kline_num": limit,
                "adjust_type": adjust_type,
            },
        }
        path = ENDPOINTS["kline"]["path"].format(market=resolved.http_prefix)
        payload = self._transport.request(
            "GET", path, query=json.dumps(envelope, separators=(",", ":"))
        )
        batch = _Batch([self._transport.url(path)], [resolved.http_prefix])
        batch.collect(payload, "kline")
        bars = tuple(kline_bar_from_row(row) for row in batch.rows)
        return KlineSeries(resolved.code, interval, bars, batch.meta())

    def batch_kline(
        self,
        items: Sequence[str | BatchKlineItem],
        *,
        interval: Interval = "1d",
        isolate_invalid: bool = False,
    ) -> ResultList[BatchKlineResult]:
        _check_range("items length", len(items), LIMITS["symbols"])
        if interval not in INTERVAL_MAP:
            raise UnsupportedIntervalError(interval, tuple(INTERVAL_MAP))
        resolved = []
        kinds = []
        for value in items:
            item = BatchKlineItem(value) if isinstance(value, str) else value
            symbol = resolve_symbol(item.code)
            kinds.append(_kline_type(symbol, item.interval or interval))
            resolved.append(symbol)
        batch = self._batch("batch-kline", resolved, isolate_invalid, kline_types=kinds)
        grouped: dict[tuple[str, int], deque[BatchKlineResult]] = defaultdict(deque)
        for row in batch.rows:
            result = batch_kline_from_row(row)
            grouped[result.code, result.kline_type].append(result)
        ordered = []
        missing = []
        for symbol, kind in zip(resolved, kinds, strict=True):
            available = grouped[symbol.code, kind]
            if available:
                ordered.append(available.popleft())
            else:
                missing.append(symbol.code)
        return ResultList(ordered, batch.meta(missing))

    def stock_info(
        self, symbols: Symbols, *, isolate_invalid: bool = False
    ) -> ResultList[StockInfo]:
        resolved = [resolve_symbol(value) for value in _symbols(symbols)]
        for symbol in resolved:
            if not symbol.equity:
                raise InvalidSymbolError(symbol.input, "stock_info requires an equity symbol")
        batch = self._batch("stock-info", resolved, isolate_invalid)
        bases = Counter(code.rpartition(".")[0] for code in {item.code for item in resolved})
        result = []
        missing = []
        for symbol in resolved:
            ambiguous = bases[symbol.code.rpartition(".")[0]] > 1
            row = stock_info_match(batch.rows, symbol.code, ambiguous)
            if row is None:
                missing.append(symbol.code)
            else:
                result.append(stock_info_from_row(row, symbol.code))
        return ResultList(result, batch.meta(missing))

    def trading_status(
        self,
        exchange: Literal["sse", "nyse", "nasdaq"],
        *,
        page: int = 1,
        size: int = 10,
        wait: bool = False,
    ) -> TradingStatusPage:
        if exchange not in EXCHANGES:
            raise ValidationError(f"exchange must be one of {EXCHANGES}")
        _check_range("page", page, LIMITS["haltMaxPage"])
        _check_range("size", size, LIMITS["haltMaxSize"])
        path = ENDPOINTS["halts"]["path"].format(exchange=exchange, page=page, size=size)
        payload = self._transport.request("GET", path, halt=True, wait_halt=wait)
        batch = _Batch([self._transport.url(path)], ["halts"])
        batch.collect(payload, "halts")
        total = payload.get("totalCount", payload.get("total_count"))
        timestamp = payload.get("timestamp")
        return TradingStatusPage(
            exchange,
            page,
            size,
            total if type(total) is int else None,
            timestamp if isinstance(timestamp, str) else None,
            tuple(trading_status_from_row(row) for row in batch.rows),
            batch.meta(),
        )

    def stream(
        self,
        symbols: Symbols,
        *,
        channel: Literal["trade", "depth"] = "trade",
        max_events: int = 10,
        timeout: float = 10.0,
    ) -> StreamContext:
        if channel not in {"trade", "depth"}:
            raise ValidationError("channel must be trade or depth")
        _check_range("max_events", max_events, LIMITS["maxEvents"])
        if isinstance(timeout, bool) or not 1 <= timeout <= float(LIMITS["streamSeconds"]):
            raise ValidationError("timeout must be between 1 and 30")
        return StreamContext(
            _symbols(symbols),
            channel=channel,
            max_events=max_events,
            timeout=timeout,
            credential=self._credential,
            ws_base_url=self._ws_base_url,
            limiter=self._limiter,
        )
