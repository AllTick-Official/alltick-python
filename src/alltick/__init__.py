"""Official AllTick Python SDK."""

from ._version import __version__
from .client import AllTickClient
from .credentials import SecretString
from .errors import (
    AllTickAPIError,
    AllTickError,
    AllTickTransportError,
    AllTickWebSocketError,
    AmbiguousSymbolError,
    InvalidSymbolError,
    LocalRateLimitError,
    MissingAPIKeyError,
    UnsupportedIntervalError,
    ValidationError,
)
from .models import (
    BatchKlineItem,
    BatchKlineResult,
    BatchMeta,
    KlineBar,
    KlineSeries,
    OrderBook,
    OrderBookLevel,
    Quote,
    ResultList,
    StockInfo,
    StreamEvent,
    TradingStatusItem,
    TradingStatusPage,
)
from .routing import ResolvedSymbol, resolve_symbol

__all__ = [
    "AllTickAPIError",
    "AllTickClient",
    "AllTickError",
    "AllTickTransportError",
    "AllTickWebSocketError",
    "AmbiguousSymbolError",
    "BatchKlineItem",
    "BatchKlineResult",
    "BatchMeta",
    "InvalidSymbolError",
    "KlineBar",
    "KlineSeries",
    "LocalRateLimitError",
    "MissingAPIKeyError",
    "OrderBook",
    "OrderBookLevel",
    "Quote",
    "ResolvedSymbol",
    "ResultList",
    "SecretString",
    "StockInfo",
    "StreamEvent",
    "TradingStatusItem",
    "TradingStatusPage",
    "UnsupportedIntervalError",
    "ValidationError",
    "__version__",
    "resolve_symbol",
]
