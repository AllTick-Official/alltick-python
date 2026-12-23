"""Synchronous AllTick REST and bounded WebSocket client."""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any, Literal, cast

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
    kline_bar_from_row,
    order_book_from_row,
    quote_from_row,
    readonly_mapping,
    stock_info_from_row,
    trading_status_from_row,
)
from .protocol import INTERVAL_MAP, LIMITS, ORIGIN, STOCK_EXCLUDED_INTERVALS
from .rate_limit import RateLimiter
from .routing import ResolvedSymbol, resolve_symbol
from .transport import HttpTransport
from .websocket import StreamContext

Symbols = str | Sequence[str]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _symbols(value: Symbols) -> list[str]:
    values = [value] if isinstance(value, str) else list(value)
    if not 1 <= len(values) <= int(LIMITS["symbols"]):
        raise ValidationError(f"symbols length must be between 1 and {LIMITS['symbols']}")
    return values


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _rows(payload: Mapping[str, Any], key: str) -> list[Mapping[str, Any]]:
    data = _mapping(payload.get("data"))
    value = data.get(key)
    if not isinstance(value, list):
        raise AllTickAPIError(f"Response data.{key} is not a list") from None
    return [item for item in value if isinstance(item, Mapping)]


def _meta(
    sources: Sequence[str],
    traces: Sequence[str],
    gateways: Sequence[str],
    *,
    missing: Sequence[str] = (),
    errors: Sequence[str] = (),
) -> BatchMeta:
    return BatchMeta(
        sources=tuple(sources),
        trace_ids=tuple(traces),
        fetched_at=_now(),
        missing=tuple(missing),
        gateways=tuple(gateways),
        partial_errors=tuple(errors),
    )


def _trace(payload: Mapping[str, Any]) -> str | None:
    value = payload.get("trace")
    return value if isinstance(value, str) else None


def _ensure_items(items: Sequence[str | BatchKlineItem]) -> list[BatchKlineItem]:
    if not 1 <= len(items) <= int(LIMITS["symbols"]):
        raise ValidationError(f"items length must be between 1 and {LIMITS['symbols']}")
    output: list[BatchKlineItem] = []
    for item in items:
        if isinstance(item, str):
            output.append(BatchKlineItem(item))
        else:
            output.append(item)
    return output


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
        allow_insecure: bool = False,
    ) -> None:
        credential = resolve_credential(api_key)
        if credential is None:
            raise MissingAPIKeyError(MISSING_API_KEY_MESSAGE)
        if timeout <= 0:
            raise ValidationError("timeout must be positive")
        self._credential = credential
        self._limiter = RateLimiter(pace_seconds, allow_unsafe_pace=allow_unsafe_pace)
        self._transport = HttpTransport(
            credential,
            base_url=base_url,
            timeout=timeout,
            limiter=self._limiter,
            max_retries=max_retries,
            http_client=http_client,
            allow_insecure=allow_insecure,
        )
        if not allow_insecure and not ws_base_url.lower().startswith("wss://"):
            self._transport.close()
            raise ValueError("ws_base_url must use wss")
        self._ws_base_url = ws_base_url.rstrip("/")
        self._timeout = timeout
        self._allow_insecure = allow_insecure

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

    def _resolve_grouped(
        self, values: Sequence[str]
    ) -> tuple[list[ResolvedSymbol], dict[str, list[ResolvedSymbol]]]:
        resolved: list[ResolvedSymbol] = []
        groups: dict[str, list[ResolvedSymbol]] = {}
        for value in values:
            item = resolve_symbol(value)
            resolved.append(item)
            groups.setdefault(item.http_prefix, []).append(item)
        return resolved, groups

    def quote(self, symbols: Symbols, *, isolate_invalid: bool = False) -> ResultList[Quote]:
        values = _symbols(symbols)
        _, groups = self._resolve_grouped(values)
        output: dict[str, Quote] = {}
        sources: list[str] = []
        traces: list[str] = []
        gateways: list[str] = []
        missing: list[str] = []
        partial_errors: list[str] = []
        for gateway, items in groups.items():
            path = f"/{gateway}/v1/quote"
            payload = {
                "trace": str(uuid.uuid4()),
                "data": {"symbol_list": [{"code": item.code} for item in items]},
            }
            try:
                response, _ = self._transport.request("POST", path, body=payload)
                rows = _rows(response, "tick_list")
            except AllTickAPIError as exc:
                if not isolate_invalid or exc.ret not in (600, 604):
                    raise
                rows = []
                for item in items:
                    try:
                        single = self._transport.request(
                            "POST",
                            path,
                            body={
                                "trace": str(uuid.uuid4()),
                                "data": {"symbol_list": [{"code": item.code}]},
                            },
                        )[0]
                    except AllTickAPIError as single_exc:
                        partial_errors.append(f"{item.code}: ret={single_exc.ret}")
                    else:
                        rows.extend(_rows(single, "tick_list"))
                response = {"data": {"tick_list": rows}}
            source = f"{self._transport.base_url}{path}"
            sources.append(source)
            gateways.append(gateway)
            trace = _trace(response)
            if trace:
                traces.append(trace)
            for row in rows:
                parsed = quote_from_row(row)
                output[parsed.symbol] = parsed
            for item in items:
                if item.code not in output:
                    missing.append(item.code)
        ordered = [
            output[resolve_symbol(value).code]
            for value in values
            if resolve_symbol(value).code in output
        ]
        return ResultList(
            ordered,
            _meta(sources, traces, gateways, missing=missing, errors=partial_errors),
        )

    def kline(
        self,
        symbol: str,
        *,
        interval: Interval = "1d",
        limit: int = 50,
        end: int = 0,
        adjust_type: Literal[0] = 0,
    ) -> KlineSeries:
        if (
            not isinstance(limit, int)
            or isinstance(limit, bool)
            or not 1 <= limit <= int(LIMITS["bars"])
        ):
            raise ValidationError("limit must be between 1 and 500")
        if not isinstance(end, int) or isinstance(end, bool) or end < 0:
            raise ValidationError("end must be >= 0")
        resolved = resolve_symbol(symbol)
        if interval not in INTERVAL_MAP:
            raise UnsupportedIntervalError(interval, tuple(INTERVAL_MAP))
        if resolved.market == "stock" and interval in STOCK_EXCLUDED_INTERVALS:
            allowed = tuple(key for key in INTERVAL_MAP if key not in STOCK_EXCLUDED_INTERVALS)
            raise UnsupportedIntervalError(interval, allowed)
        envelope = {
            "trace": str(uuid.uuid4()),
            "data": {
                "code": resolved.code,
                "kline_type": INTERVAL_MAP[interval],
                "kline_timestamp_end": end,
                "query_kline_num": limit,
                "adjust_type": adjust_type,
            },
        }
        payload, _ = self._transport.request(
            "GET",
            f"/{resolved.http_prefix}/v1/kline",
            query=json.dumps(envelope, separators=(",", ":")),
        )
        rows = _rows(payload, "kline_list")
        bars = tuple(kline_bar_from_row(row) for row in rows)
        return KlineSeries(
            resolved.code,
            interval,
            bars,
            _meta(
                [f"{self._transport.base_url}/{resolved.http_prefix}/v1/kline"],
                [trace] if (trace := _trace(payload)) else [],
                [resolved.http_prefix],
            ),
        )

    def batch_kline(
        self,
        items: Sequence[str | BatchKlineItem],
        *,
        interval: Interval = "1d",
        isolate_invalid: bool = False,
    ) -> ResultList[BatchKlineResult]:
        parsed_items = _ensure_items(items)
        if interval not in INTERVAL_MAP:
            raise UnsupportedIntervalError(interval, tuple(INTERVAL_MAP))
        resolved_items = [resolve_symbol(item.code) for item in parsed_items]
        for resolved, item in zip(resolved_items, parsed_items, strict=True):
            item_interval = item.interval or interval
            if item_interval not in INTERVAL_MAP:
                raise UnsupportedIntervalError(item_interval, tuple(INTERVAL_MAP))
            if resolved.market == "stock" and item_interval in STOCK_EXCLUDED_INTERVALS:
                raise UnsupportedIntervalError(
                    item_interval,
                    tuple(key for key in INTERVAL_MAP if key not in STOCK_EXCLUDED_INTERVALS),
                )
        groups: dict[str, list[tuple[ResolvedSymbol, BatchKlineItem]]] = {}
        for resolved, item in zip(resolved_items, parsed_items, strict=True):
            groups.setdefault(resolved.http_prefix, []).append((resolved, item))
        result: list[BatchKlineResult] = []
        gateways: list[str] = []
        sources: list[str] = []
        traces: list[str] = []
        partial_errors: list[str] = []
        for gateway, group in groups.items():
            path = f"/{gateway}/v1/batch-kline"
            data = {
                "symbol_list": [
                    {
                        "code": resolved.code,
                        "kline_type": INTERVAL_MAP[item.interval or interval],
                        "kline_timestamp_end": 0,
                        "query_kline_num": 2,
                        "adjust_type": 0,
                    }
                    for resolved, item in group
                ]
            }
            try:
                payload, _ = self._transport.request(
                    "POST", path, body={"trace": str(uuid.uuid4()), "data": data}
                )
            except AllTickAPIError as exc:
                if not isolate_invalid or exc.ret not in (600, 604):
                    raise
                payload = {"data": {"kline_list": []}}
                for resolved, item in group:
                    try:
                        one, _ = self._transport.request(
                            "POST",
                            path,
                            body={
                                "trace": str(uuid.uuid4()),
                                "data": {
                                    "symbol_list": [
                                        {
                                            "code": resolved.code,
                                            "kline_type": INTERVAL_MAP[item.interval or interval],
                                            "kline_timestamp_end": 0,
                                            "query_kline_num": 2,
                                            "adjust_type": 0,
                                        }
                                    ]
                                },
                            },
                        )
                    except AllTickAPIError as single_exc:
                        partial_errors.append(f"{resolved.code}: ret={single_exc.ret}")
                        continue
                    result.extend(
                        self._parse_batch_rows(
                            _rows(one, "kline_list"), resolved, item.interval or interval
                        )
                    )
            else:
                result.extend(self._parse_batch_rows(_rows(payload, "kline_list"), None, interval))
                trace = _trace(payload)
                if trace:
                    traces.append(trace)
            gateways.append(gateway)
            sources.append(f"{self._transport.base_url}{path}")
        # Gateways are requested in partitions, while the public result keeps
        # the caller's original order across those partitions.
        grouped: dict[str, list[BatchKlineResult]] = {}
        for batch_result in result:
            grouped.setdefault(batch_result.code, []).append(batch_result)
        ordered: list[BatchKlineResult] = []
        for resolved in resolved_items:
            available = grouped.get(resolved.code)
            if available:
                ordered.append(available.pop(0))
        for leftovers in grouped.values():
            ordered.extend(leftovers)
        missing = [
            item.code for item in resolved_items if item.code not in {row.code for row in ordered}
        ]
        return ResultList(
            ordered,
            _meta(sources, traces, gateways, missing=missing, errors=partial_errors),
        )

    @staticmethod
    def _parse_batch_rows(
        rows: Sequence[Mapping[str, Any]],
        resolved: ResolvedSymbol | None,
        default_interval: Interval,
    ) -> list[BatchKlineResult]:
        output: list[BatchKlineResult] = []
        for row in rows:
            code = str(row.get("code") or (resolved.code if resolved else ""))
            kline_type = row.get("kline_type")
            if not isinstance(kline_type, int):
                kline_type = INTERVAL_MAP[default_interval]
            interval = next(
                (name for name, number in INTERVAL_MAP.items() if number == kline_type),
                default_interval,
            )
            values = row.get("kline_data")
            bars = (
                tuple(kline_bar_from_row(item) for item in values if isinstance(item, Mapping))
                if isinstance(values, list)
                else ()
            )
            output.append(
                BatchKlineResult(
                    code,
                    cast(Interval, interval),
                    kline_type,
                    bars,
                    readonly_mapping(row),
                    readonly_mapping(),
                )
            )
        return output

    def depth(self, symbols: Symbols, *, isolate_invalid: bool = False) -> ResultList[OrderBook]:
        values = _symbols(symbols)
        _, groups = self._resolve_grouped(values)
        books: dict[str, OrderBook] = {}
        sources: list[str] = []
        traces: list[str] = []
        gateways: list[str] = []
        missing: list[str] = []
        partial_errors: list[str] = []
        for gateway, items in groups.items():
            path = f"/{gateway}/v1/depth"
            body = {
                "trace": str(uuid.uuid4()),
                "data": {"symbol_list": [{"code": item.code} for item in items]},
            }
            try:
                payload, _ = self._transport.request("POST", path, body=body)
            except AllTickAPIError as exc:
                if not isolate_invalid or exc.ret not in (600, 604):
                    raise
                payload = {"data": {"tick_list": []}}
                for item in items:
                    try:
                        single, _ = self._transport.request(
                            "POST",
                            path,
                            body={
                                "trace": str(uuid.uuid4()),
                                "data": {"symbol_list": [{"code": item.code}]},
                            },
                        )
                    except AllTickAPIError as single_exc:
                        missing.append(item.code)
                        partial_errors.append(f"{item.code}: ret={single_exc.ret}")
                    else:
                        for row in _rows(single, "tick_list"):
                            payload["data"]["tick_list"].append(row)
            for row in _rows(payload, "tick_list"):
                book = order_book_from_row(row)
                books[book.symbol] = book
            sources.append(f"{self._transport.base_url}{path}")
            gateways.append(gateway)
            trace = _trace(payload)
            if trace:
                traces.append(trace)
        missing.extend(item for item in values if item not in books and item not in missing)
        return ResultList(
            [
                books[resolve_symbol(value).code]
                for value in values
                if resolve_symbol(value).code in books
            ],
            _meta(sources, traces, gateways, missing=missing, errors=partial_errors),
        )

    def stock_info(
        self, symbols: Symbols, *, isolate_invalid: bool = False
    ) -> ResultList[StockInfo]:
        values = _symbols(symbols)
        resolved = [resolve_symbol(value) for value in values]
        if any(not item.equity for item in resolved):
            raise InvalidSymbolError(
                next(
                    value for value, item in zip(values, resolved, strict=True) if not item.equity
                ),
                "stock_info requires an equity symbol",
            )
        path = "/quote-stock-b-api/v1/stock-info"
        body = {
            "trace": str(uuid.uuid4()),
            "data": {"symbol_list": [{"code": item.code} for item in resolved]},
        }
        partial_errors: list[str] = []
        try:
            payload, _ = self._transport.request("POST", path, body=body)
        except AllTickAPIError as exc:
            if not isolate_invalid or exc.ret not in (600, 604):
                raise
            rows_for_result: list[Mapping[str, Any]] = []
            payload = {"data": {"static_info_list": rows_for_result}}
            for item in resolved:
                try:
                    single, _ = self._transport.request(
                        "POST",
                        path,
                        body={
                            "trace": str(uuid.uuid4()),
                            "data": {"symbol_list": [{"code": item.code}]},
                        },
                    )
                except AllTickAPIError as single_exc:
                    partial_errors.append(f"{item.code}: ret={single_exc.ret}")
                else:
                    rows_for_result.extend(_rows(single, "static_info_list"))
        rows = _rows(payload, "static_info_list")
        result: list[StockInfo] = []
        missing: list[str] = []
        for item in resolved:
            code = item.code
            requested_base, _, requested_suffix = code.rpartition(".")
            requested_base = requested_base or code
            row = next(
                (
                    row
                    for row in rows
                    if self._stock_info_row_matches(
                        row, code, requested_base, requested_suffix.upper()
                    )
                ),
                None,
            )
            if row is not None:
                result.append(stock_info_from_row(row, code))
            else:
                missing.append(code)
        return ResultList(
            result,
            _meta(
                [f"{self._transport.base_url}{path}"],
                [trace] if (trace := _trace(payload)) else [],
                ["quote-stock-b-api"],
                missing=missing,
                errors=partial_errors,
            ),
        )

    @staticmethod
    def _stock_info_row_matches(
        row: Mapping[str, Any], code: str, requested_base: str, requested_suffix: str
    ) -> bool:
        candidate = row.get("symbol", row.get("code"))
        if not isinstance(candidate, str):
            return False
        if candidate == code:
            return True
        candidate_base, separator, candidate_suffix = candidate.rpartition(".")
        if separator:
            if candidate_suffix.upper() != requested_suffix:
                return False
            candidate_base = candidate_base or candidate
        elif candidate != requested_base:
            return False
        if candidate_base != requested_base:
            return False
        exchange = row.get("exchange")
        if isinstance(exchange, str) and exchange.strip():
            exchange_upper = exchange.upper()
            return requested_suffix in exchange_upper or requested_suffix == exchange_upper
        return True

    def trading_status(
        self,
        exchange: Literal["sse", "nyse", "nasdaq"],
        *,
        page: int = 1,
        size: int = 10,
        wait: bool = False,
    ) -> TradingStatusPage:
        if exchange not in {"sse", "nyse", "nasdaq"}:
            raise ValidationError("exchange must be sse, nyse, or nasdaq")
        if (
            not isinstance(page, int)
            or isinstance(page, bool)
            or not 1 <= page <= int(LIMITS["haltMaxPage"])
        ):
            raise ValidationError("page must be between 1 and 10000")
        if (
            not isinstance(size, int)
            or isinstance(size, bool)
            or not 1 <= size <= int(LIMITS["haltMaxSize"])
        ):
            raise ValidationError("size must be between 1 and 100")
        path = f"/v1/trading-status/{exchange}/{page}/{size}"
        payload, _ = self._transport.request("GET", path, halt=True, wait_halt=wait)
        data = payload.get("data")
        rows = data if isinstance(data, list) else []
        items = tuple(trading_status_from_row(row) for row in rows if isinstance(row, Mapping))
        total = payload.get("totalCount", payload.get("total_count"))
        total_count = int(total) if isinstance(total, int) and not isinstance(total, bool) else None
        timestamp = payload.get("timestamp")
        return TradingStatusPage(
            exchange,
            page,
            size,
            total_count,
            timestamp if isinstance(timestamp, str) else None,
            items,
            _meta(
                [f"{self._transport.base_url}{path}"],
                [trace] if (trace := _trace(payload)) else [],
                ["halts"],
            ),
        )

    def stream(
        self,
        symbols: Symbols,
        *,
        channel: Literal["trade", "depth"] = "trade",
        max_events: int = 10,
        timeout: float = 10.0,
    ) -> StreamContext:
        values = _symbols(symbols)
        if channel not in {"trade", "depth"}:
            raise ValidationError("channel must be trade or depth")
        if not 1 <= max_events <= int(LIMITS["maxEvents"]):
            raise ValidationError("max_events must be between 1 and 100")
        if not 1 <= timeout <= float(LIMITS["streamSeconds"]):
            raise ValidationError("timeout must be between 1 and 30")
        return StreamContext(
            values,
            channel,
            max_events,
            timeout,
            self._credential,
            self._ws_base_url,
            self._limiter,
            self._allow_insecure,
        )
