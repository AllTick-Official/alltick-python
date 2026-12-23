# AllTick Market Data

AllTick provides market observations, not order execution. These terms distinguish the data a developer can request.

## Language

**Instrument code**:
The identifier for a specific instrument, such as `.SPX.US` for the S&P 500 cash index or `US500` for its CFD. A name such as `SPX500` does not distinguish the two.

**Quote**:
The latest reported trade for an instrument. It is not a guaranteed execution price or a bid or ask from the **order book**.

**K-line**:
A summary of trading during one interval, including the open, high, low, and close. The current interval can still change.

**Order book**:
The bid and ask prices and quantities available at each reported price level. Market depth describes these levels, not executed trades.
