"""Typed, immutable public response models."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from typing import Any, Literal, TypeVar, cast, overload

from .errors import AllTickAPIError
from .protocol import INTERVAL_MAP

Interval = Literal["1m", "5m", "15m", "30m", "1h", "2h", "4h", "1d", "1w", "1M"]
T = TypeVar("T")
PandasDtype = Literal["decimal", "float64"]
_INTERVALS = {kind: cast(Interval, name) for name, kind in INTERVAL_MAP.items()}


def readonly_mapping(value: Mapping[str, Any] | None = None) -> Mapping[str, Any]:
    return MappingProxyType(dict(value or {}))


def parse_decimal(value: Any, field: str) -> Decimal:
    if isinstance(value, bool):
        raise ValueError(f"{field} must not be bool")
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        raise ValueError(f"{field} must not be float")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, str) and value.strip():
        try:
            return Decimal(value)
        except InvalidOperation as exc:
            raise ValueError(f"{field} is not a decimal") from exc
    raise ValueError(f"{field} is missing or blank")


def maybe_decimal(value: Any, field: str) -> Decimal | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return parse_decimal(value, field)


def _integer(value: Any, field: str) -> int:
    if isinstance(value, str) and value.isdecimal():
        return int(value)
    if type(value) is not int:
        raise AllTickAPIError(f"Invalid integer field: {field}")
    return value


def _extra(value: Mapping[str, Any], known: set[str]) -> Mapping[str, Any]:
    return readonly_mapping({key: item for key, item in value.items() if key not in known})


def _first(row: Mapping[str, Any], *names: str) -> Any:
    for name in names:
        if name in row:
            return row[name]
    return None


def _text_or_empty(value: Any) -> str:
    return "" if value is None else str(value)


@dataclass(frozen=True, slots=True)
class BatchMeta:
    sources: tuple[str, ...] = ()
    trace_ids: tuple[str, ...] = ()
    fetched_at: str = ""
    missing: tuple[str, ...] = ()
    gateways: tuple[str, ...] = ()
    partial_errors: tuple[str, ...] = ()


class _Records(Sequence[T]):
    __slots__ = ()

    @property
    def _records(self) -> tuple[T, ...]:
        raise NotImplementedError

    @overload
    def __getitem__(self, index: int) -> T: ...

    @overload
    def __getitem__(self, index: slice) -> tuple[T, ...]: ...

    def __getitem__(self, index: int | slice) -> T | tuple[T, ...]:
        return self._records[index]

    def __len__(self) -> int:
        return len(self._records)

    def __iter__(self) -> Iterator[T]:
        return iter(self._records)

    def to_pandas(self, dtype: PandasDtype = "decimal") -> Any:
        from .pandas_ext import result_list_to_pandas

        return result_list_to_pandas(self._records, dtype=dtype)


@dataclass(frozen=True, slots=True)
class ResultList(_Records[T]):
    _items: tuple[T, ...]
    meta: BatchMeta = BatchMeta()

    def __init__(self, items: Iterable[T] = (), meta: BatchMeta | None = None) -> None:
        object.__setattr__(self, "_items", tuple(items))
        object.__setattr__(self, "meta", meta or BatchMeta())

    @property
    def _records(self) -> tuple[T, ...]:
        return self._items


@dataclass(frozen=True, slots=True)
class Quote:
    symbol: str
    price: Decimal
    volume: Decimal | None
    turnover: Decimal | None
    tick_time: str | int | None
    seq: str | int | None
    trade_direction: int | None
    raw: Mapping[str, Any]
    extra: Mapping[str, Any]

    def to_float(self) -> float:
        return float(self.price)


@dataclass(frozen=True, slots=True)
class KlineBar:
    timestamp: str | int
    open_price: Decimal
    high_price: Decimal
    low_price: Decimal
    close_price: Decimal
    volume: Decimal | None
    turnover: Decimal | None
    raw: Mapping[str, Any]
    extra: Mapping[str, Any]

    def to_float(self) -> dict[str, float | str | int | None]:
        return {
            "timestamp": self.timestamp,
            "open_price": float(self.open_price),
            "high_price": float(self.high_price),
            "low_price": float(self.low_price),
            "close_price": float(self.close_price),
            "volume": float(self.volume) if self.volume is not None else None,
            "turnover": float(self.turnover) if self.turnover is not None else None,
        }


@dataclass(frozen=True, slots=True)
class KlineSeries(_Records[KlineBar]):
    code: str
    interval: Interval
    bars: tuple[KlineBar, ...]
    meta: BatchMeta = BatchMeta()

    @property
    def _records(self) -> tuple[KlineBar, ...]:
        return self.bars


@dataclass(frozen=True, slots=True)
class BatchKlineItem:
    code: str
    interval: Interval | None = None


@dataclass(frozen=True, slots=True)
class BatchKlineResult:
    code: str
    interval: Interval
    kline_type: int
    bars: tuple[KlineBar, ...]
    raw: Mapping[str, Any]
    extra: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class OrderBookLevel:
    price: Decimal
    volume: Decimal
    raw: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class OrderBook:
    symbol: str
    bids: tuple[OrderBookLevel, ...]
    asks: tuple[OrderBookLevel, ...]
    tick_time: str | int | None
    seq: str | int | None
    raw: Mapping[str, Any]
    extra: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class StockInfo:
    symbol: str
    requested_code: str
    name_en: str | None
    name_cn: str | None
    name_hk: str | None
    exchange: str | None
    currency: str | None
    board: str | None
    lot_size: Decimal | None
    total_shares: Decimal | None
    circulating_shares: Decimal | None
    hk_shares: Decimal | None
    eps: Decimal | None
    eps_ttm: Decimal | None
    bps: Decimal | None
    dividend_yield: Decimal | None
    raw: Mapping[str, Any]
    extra: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class TradingStatusItem:
    symbol: str | None
    symbol_name: str | None
    halt_date: str | None
    halt_time: str | None
    halt_date_time: str | None
    halt_period: str | None
    source_exchange: str | None
    halt_reason: str | None
    pause_threshold_price: Decimal | None
    resume_date: str | None
    resume_time: str | None
    resume_date_time: str | None
    publish_date: str | None
    raw: Mapping[str, Any]
    extra: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class TradingStatusPage(_Records[TradingStatusItem]):
    exchange: str
    page: int
    size: int
    total_count: int | None
    timestamp: str | None
    items: tuple[TradingStatusItem, ...]
    meta: BatchMeta = BatchMeta()

    @property
    def _records(self) -> tuple[TradingStatusItem, ...]:
        return self.items


@dataclass(frozen=True, slots=True)
class StreamEvent:
    gateway: str
    channel: str
    cmd_id: int
    symbol: str | None
    data: Quote | OrderBook
    raw: Mapping[str, Any]


def quote_from_row(row: Mapping[str, Any]) -> Quote:
    known = {
        "code",
        "symbol",
        "price",
        "volume",
        "turnover",
        "tick_time",
        "timestamp",
        "seq",
        "trade_direction",
    }
    return Quote(
        symbol=_text_or_empty(_first(row, "code", "symbol")),
        price=parse_decimal(row.get("price"), "price"),
        volume=maybe_decimal(row.get("volume"), "volume"),
        turnover=maybe_decimal(row.get("turnover"), "turnover"),
        tick_time=_first(row, "tick_time", "timestamp"),
        seq=row.get("seq"),
        trade_direction=_integer(row["trade_direction"], "trade_direction")
        if row.get("trade_direction") is not None
        else None,
        raw=readonly_mapping(row),
        extra=_extra(row, known),
    )


def kline_bar_from_row(row: Mapping[str, Any]) -> KlineBar:
    known = {
        "timestamp",
        "time",
        "open_price",
        "high_price",
        "low_price",
        "close_price",
        "volume",
        "turnover",
    }
    close = _first(row, "close_price", "open_price", "high_price", "low_price")
    timestamp = _first(row, "timestamp", "time")
    return KlineBar(
        timestamp="" if timestamp is None else timestamp,
        open_price=parse_decimal(row.get("open_price", close), "open_price"),
        high_price=parse_decimal(row.get("high_price", close), "high_price"),
        low_price=parse_decimal(row.get("low_price", close), "low_price"),
        close_price=parse_decimal(close, "close_price"),
        volume=maybe_decimal(row.get("volume"), "volume"),
        turnover=maybe_decimal(row.get("turnover"), "turnover"),
        raw=readonly_mapping(row),
        extra=_extra(row, known),
    )


def batch_kline_from_row(row: Mapping[str, Any]) -> BatchKlineResult:
    kind = _integer(row.get("kline_type"), "kline_type")
    values = row.get("kline_data")
    if kind not in _INTERVALS or not isinstance(values, list):
        raise AllTickAPIError("Invalid batch K-line interval or data")
    return BatchKlineResult(
        code=_text_or_empty(row.get("code")),
        interval=_INTERVALS[kind],
        kline_type=kind,
        bars=tuple(kline_bar_from_row(item) for item in values if isinstance(item, Mapping)),
        raw=readonly_mapping(row),
        extra=_extra(row, {"code", "kline_type", "kline_data"}),
    )


def _book_levels(values: Any) -> tuple[OrderBookLevel, ...]:
    if not isinstance(values, list):
        return ()
    result: list[OrderBookLevel] = []
    for item in values:
        if not isinstance(item, Mapping):
            continue
        result.append(
            OrderBookLevel(
                price=parse_decimal(_first(item, "price", "price_level"), "depth.price"),
                volume=parse_decimal(_first(item, "volume", "quantity", "amount"), "depth.volume"),
                raw=readonly_mapping(item),
            )
        )
    return tuple(result)


def order_book_from_row(row: Mapping[str, Any]) -> OrderBook:
    known = {"code", "symbol", "bids", "asks", "tick_time", "timestamp", "seq"}
    return OrderBook(
        symbol=_text_or_empty(_first(row, "code", "symbol")),
        bids=_book_levels(row.get("bids")),
        asks=_book_levels(row.get("asks")),
        tick_time=_first(row, "tick_time", "timestamp"),
        seq=row.get("seq"),
        raw=readonly_mapping(row),
        extra=_extra(row, known),
    )


def stock_info_from_row(row: Mapping[str, Any], requested_code: str) -> StockInfo:
    known = {
        "symbol",
        "code",
        "name_en",
        "name_cn",
        "name_hk",
        "exchange",
        "currency",
        "board",
        "lot_size",
        "total_shares",
        "circulating_shares",
        "hk_shares",
        "eps",
        "eps_ttm",
        "bps",
        "dividend_yield",
    }
    return StockInfo(
        symbol=_text_or_empty(_first(row, "symbol", "code")),
        requested_code=requested_code,
        name_en=row.get("name_en"),
        name_cn=row.get("name_cn"),
        name_hk=row.get("name_hk"),
        exchange=row.get("exchange"),
        currency=row.get("currency"),
        board=row.get("board"),
        lot_size=maybe_decimal(row.get("lot_size"), "lot_size"),
        total_shares=maybe_decimal(row.get("total_shares"), "total_shares"),
        circulating_shares=maybe_decimal(row.get("circulating_shares"), "circulating_shares"),
        hk_shares=maybe_decimal(row.get("hk_shares"), "hk_shares"),
        eps=maybe_decimal(row.get("eps"), "eps"),
        eps_ttm=maybe_decimal(row.get("eps_ttm"), "eps_ttm"),
        bps=maybe_decimal(row.get("bps"), "bps"),
        dividend_yield=maybe_decimal(row.get("dividend_yield"), "dividend_yield"),
        raw=readonly_mapping(row),
        extra=_extra(row, known),
    )


def trading_status_from_row(row: Mapping[str, Any]) -> TradingStatusItem:
    known = {
        "symbol",
        "symbolName",
        "symbol_name",
        "haltDate",
        "halt_date",
        "haltTime",
        "halt_time",
        "haltDateTime",
        "halt_date_time",
        "haltPeriod",
        "halt_period",
        "sourceExchange",
        "source_exchange",
        "haltReason",
        "halt_reason",
        "pauseThresholdPrice",
        "pause_threshold_price",
        "resumeDate",
        "resume_date",
        "resumeTime",
        "resume_time",
        "resumeDateTime",
        "resume_date_time",
        "publishDate",
        "publish_date",
    }
    return TradingStatusItem(
        symbol=_first(row, "symbol"),
        symbol_name=_first(row, "symbolName", "symbol_name"),
        halt_date=_first(row, "haltDate", "halt_date"),
        halt_time=_first(row, "haltTime", "halt_time"),
        halt_date_time=_first(row, "haltDateTime", "halt_date_time"),
        halt_period=_first(row, "haltPeriod", "halt_period"),
        source_exchange=_first(row, "sourceExchange", "source_exchange"),
        halt_reason=_first(row, "haltReason", "halt_reason"),
        pause_threshold_price=maybe_decimal(
            _first(row, "pauseThresholdPrice", "pause_threshold_price"),
            "pauseThresholdPrice",
        ),
        resume_date=_first(row, "resumeDate", "resume_date"),
        resume_time=_first(row, "resumeTime", "resume_time"),
        resume_date_time=_first(row, "resumeDateTime", "resume_date_time"),
        publish_date=_first(row, "publishDate", "publish_date"),
        raw=readonly_mapping(row),
        extra=_extra(row, known),
    )
