from __future__ import annotations

from decimal import Decimal

import pytest

pd = pytest.importorskip("pandas")

from alltick.models import KlineBar, KlineSeries, Quote, ResultList  # noqa: E402


@pytest.mark.pandas
def test_result_list_decimal_and_float_conversion() -> None:
    item = Quote(
        "AAPL.US",
        Decimal("10.123456789"),
        Decimal("0"),
        None,
        0,
        "0",
        0,
        {},
        {},
    )
    decimal_frame = ResultList([item]).to_pandas()
    assert decimal_frame.loc[0, "price"] == Decimal("10.123456789")
    assert decimal_frame["price"].dtype == object
    float_frame = ResultList([item]).to_pandas(dtype="float64")
    assert float_frame.loc[0, "price"] == pytest.approx(10.123456789)


@pytest.mark.pandas
def test_kline_series_to_pandas() -> None:
    bar = KlineBar(
        0,
        Decimal("1"),
        Decimal("2"),
        Decimal("0"),
        Decimal("1.5"),
        Decimal("0"),
        None,
        {},
        {},
    )
    frame = KlineSeries("AAPL.US", "1d", (bar,)).to_pandas()
    assert frame.loc[0, "timestamp"] == 0
    assert frame.loc[0, "close_price"] == Decimal("1.5")
