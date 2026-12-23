"""Public exception hierarchy with secret-safe messages."""

from __future__ import annotations

from typing import Any

from .credentials import redact_text


class AllTickError(Exception):
    def __init__(self, message: str = "AllTick error", *, secret: Any = None) -> None:
        self._safe_message = redact_text(str(message), secret)
        super().__init__(self._safe_message)

    def __str__(self) -> str:
        return self._safe_message

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self._safe_message!r})"


class MissingAPIKeyError(AllTickError):
    pass


class ValidationError(AllTickError):
    pass


class InvalidSymbolError(ValidationError):
    def __init__(self, symbol: str, message: str | None = None) -> None:
        self.symbol = symbol
        super().__init__(message or f"Invalid symbol: {symbol}")


class AmbiguousSymbolError(ValidationError):
    def __init__(
        self, symbol: str, candidates: tuple[str, ...], message: str | None = None
    ) -> None:
        self.symbol = symbol
        self.candidates = candidates
        super().__init__(
            message or f"Ambiguous symbol {symbol}; choose one of {', '.join(candidates)}"
        )


class UnsupportedIntervalError(ValidationError):
    def __init__(self, interval: str, allowed_intervals: tuple[str, ...]) -> None:
        self.interval = interval
        self.allowed_intervals = allowed_intervals
        super().__init__(
            f"Unsupported interval {interval}; allowed intervals: {', '.join(allowed_intervals)}"
        )


class LocalRateLimitError(AllTickError):
    def __init__(self, retry_after: float) -> None:
        self.retry_after = retry_after
        super().__init__(f"Local rate limit reached; retry after {retry_after:.3f} seconds")


class AllTickTransportError(AllTickError):
    pass


class AllTickAPIError(AllTickError):
    def __init__(
        self,
        message: str,
        *,
        http_status: int | None = None,
        ret: int | None = None,
        reason: str = "request",
        advice: str = "Check the documented return code and contact support with a sanitized trace ID.",
        trace_id: str | None = None,
        retryable: bool = False,
        secret: Any = None,
    ) -> None:
        self.http_status = http_status
        self.ret = ret
        self.reason = reason
        self.advice = advice
        self.trace_id = trace_id
        self.retryable = retryable
        super().__init__(message, secret=secret)


class AllTickWebSocketError(AllTickError):
    pass
