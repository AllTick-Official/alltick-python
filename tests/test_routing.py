from __future__ import annotations

import pytest

from alltick.errors import AmbiguousSymbolError, InvalidSymbolError
from alltick.routing import resolve_symbol


def test_routes_alias_and_mixed_case():
    assert resolve_symbol("Apple").code == "AAPL.US"
    assert resolve_symbol("Silver").code == "Silver"
    assert resolve_symbol("EUR/USD").code == "EURUSD"
    assert resolve_symbol("00005.HK").code == "5.HK"
    assert resolve_symbol("00005.hk").code == "5.hk"
    assert resolve_symbol("000001.SH").code == "000001.SH"
    assert resolve_symbol("AAPL.US").http_prefix == "quote-stock-b-api"
    assert resolve_symbol("BTCUSDT").http_prefix == "quote-b-api"


def test_rejects_ambiguity_and_injection():
    with pytest.raises(AmbiguousSymbolError) as info:
        resolve_symbol("SPX500")
    assert info.value.candidates == (".SPX.US", "US500")
    with pytest.raises(InvalidSymbolError):
        resolve_symbol("AAA?token=secret")
