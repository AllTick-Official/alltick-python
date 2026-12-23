import os

import pytest

from alltick import AllTickClient


@pytest.mark.live
@pytest.mark.skipif(
    os.getenv("ALLTICK_LIVE") != "1" or not os.getenv("ALLTICK_API_KEY"),
    reason="Requires explicit live opt-in and an API key",
)
def test_live_quote():
    with AllTickClient() as client:
        quotes = client.quote("AAPL.US")
    assert quotes and quotes[0].symbol == "AAPL.US"
    assert quotes[0].price.is_finite()
