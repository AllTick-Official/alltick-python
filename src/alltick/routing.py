"""Deterministic symbol normalization and gateway routing."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .errors import AmbiguousSymbolError, InvalidSymbolError
from .protocol import ALIASES, CFDS, INDICES, ROUTES, SUFFIXES


@dataclass(frozen=True, slots=True)
class ResolvedSymbol:
    input: str
    code: str
    market: str
    http_prefix: str
    ws_prefix: str
    equity: bool
    confidence: str
    note: str | None = None


_ALIAS_KEYS = {unicodedata.normalize("NFKC", key).upper(): value for key, value in ALIASES.items()}
_SYMBOL_RE = re.compile(r"^\.?[A-Za-z0-9][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)*$")
_FX_SLASH_RE = re.compile(r"^([A-Za-z]{3})/([A-Za-z]{3,4})$")
_HK_ZERO_RE = re.compile(r"^0+(\d+\.HK)$", re.IGNORECASE)
_CFDS = frozenset(item.casefold() for item in CFDS)
_INDICES = frozenset(item.casefold() for item in INDICES)
_EXCHANGE_MARKETS = {
    "NASDAQ": "US",
    "NYSE": "US",
    "AMEX": "US",
    "HKEX": "HK",
    "SEHK": "HK",
    "SSE": "SH",
    "SZSE": "SZ",
}


def _canonical_code(normalized: str) -> tuple[str, bool]:
    key = normalized.upper()
    alias = _ALIAS_KEYS.get(key) or _ALIAS_KEYS.get(key.replace("/", ""))
    if alias is not None:
        return alias, True
    code = normalized
    slash = _FX_SLASH_RE.fullmatch(code)
    if slash:
        code = f"{slash.group(1)}{slash.group(2)}"
    return _HK_ZERO_RE.sub(r"\1", code), False


def resolve_symbol(symbol: str) -> ResolvedSymbol:
    if not isinstance(symbol, str):
        raise InvalidSymbolError(str(symbol), "Symbol must be a string")
    normalized = unicodedata.normalize("NFKC", symbol).strip()
    if normalized.upper() == "SPX500":
        raise AmbiguousSymbolError("SPX500", (".SPX.US", "US500"))
    if not normalized:
        raise InvalidSymbolError(symbol)
    code, was_alias = _canonical_code(normalized)
    if not _SYMBOL_RE.fullmatch(code) or len(code) > 40:
        raise InvalidSymbolError(symbol)
    suffix = code.rsplit(".", 1)[-1].upper() if "." in code else ""
    is_cfd = code.casefold() in _CFDS
    is_stock = "." in code and suffix in SUFFIXES and not is_cfd
    market = "stock" if is_stock else "other"
    equity = is_stock and code.casefold() not in _INDICES
    note = None if was_alias else "Inferred route only. Verify the code in the instrument catalog."
    return ResolvedSymbol(
        input=symbol,
        code=code,
        market=market,
        http_prefix=ROUTES[market]["http"],
        ws_prefix=ROUTES[market]["ws"],
        equity=equity,
        confidence="recognized" if was_alias or is_stock or is_cfd else "inferred",
        note=note,
    )


def stock_info_match(
    rows: Sequence[Mapping[str, Any]], code: str, ambiguous: bool
) -> Mapping[str, Any] | None:
    base, _, suffix = code.rpartition(".")
    fallback = None
    for row in rows:
        candidate = row.get("symbol") or row.get("code")
        if candidate == code:
            return row
        if candidate != base:
            continue
        exchange = str(row.get("exchange") or "").strip().upper()
        if exchange and _EXCHANGE_MARKETS.get(exchange, exchange) != suffix.upper():
            continue
        if exchange or not ambiguous:
            fallback = row
    return fallback
