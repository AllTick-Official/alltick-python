<p align="center">
  <a href="https://alltick.co/">
    <img alt="AllTick" src="https://alltick.co/images/logo.png" height="32">
  </a>
</p>

<p align="center">
  <img alt="Python 3.10 or later" src="https://img.shields.io/badge/Python-3.10%2B-2563EB?style=flat-square">
  <a href="https://github.com/AllTick-Official/alltick-python/blob/main/LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-475569?style=flat-square"></a>
  <img alt="Read-only market data" src="https://img.shields.io/badge/Mode-Read--Only-2563EB?style=flat-square">
</p>

<p align="center">
  <strong>English</strong> · <a href="https://github.com/AllTick-Official/alltick-python/blob/main/README.zh-CN.md">简体中文</a> · <a href="https://github.com/AllTick-Official/alltick-python/blob/main/README.ja-JP.md">日本語</a>
</p>

# AllTick Python SDK

`AllTick-Real-time-Market-Data-API` is the official read-only Python SDK for the AllTick market data API. Use it in applications, notebooks, and research scripts to fetch quotes, K-lines, order books, stock information, and trading halts over REST v1 or sample live trades and depth over WebSocket. It cannot place orders or change accounts.

[Get a free API key](https://alltick.co/register) · [API docs](https://alltick.co/apis/en) · [Source](https://github.com/AllTick-Official/alltick-python)

## Which official package do I need?

| Component | Install / Run | Best for |
| --- | --- | --- |
| Python SDK (this package) | `pip install AllTick-Real-time-Market-Data-API` | Python processes, Jupyter/Colab, quant research scripts |
| `alltick-mcp-server` (npm) | `npx -y alltick-mcp-server` | Read-only tool calls inside MCP clients (Cursor, Claude Code, ...) |
| `alltick-market-data` (Agent Skill) | `npx skills add AllTick-Official/alltick-ai --skill alltick-market-data` | Code generation and offline verification in coding agents |

Never run `pip install alltick-mcp-server` or `pip install alltick-market-data`; those names are not Python packages.

## Coverage

| Asset | Symbols the SDK accepts | Gateway selected | Quote | K-line | Depth | WebSocket |
| --- | --- | --- | --- | --- | --- | --- |
| Stocks | `AAPL.US`, `700.HK`, `600519.SH` | `/quote-stock-b-api` | Yes | Yes, except `2h` and `4h` | Yes | Yes, separate socket |
| Forex | `EURUSD` | `/quote-b-api` | Yes | Yes, including `2h`/`4h` | Yes | Yes |
| Crypto | `BTCUSDT` | `/quote-b-api` | Yes | Yes | Yes | Yes |
| Commodities | `GOLD`, `Silver` | `/quote-b-api` | Yes | Yes | Yes | Yes |
| Indices | Cash `.SPX.US`, `HSI.HK`; CFD `US500`, `US30` | Cash → stock gateway, CFD → other gateway | Yes | Per gateway intervals | Yes | One gateway per socket |

- All 6 REST v1 endpoints are wrapped: `quote`, `kline`, `batch_kline`, `depth`, `stock_info`, `trading_status`, plus bounded `stream`.
- Pass 1–20 instruments per request or subscription. Mixed REST lists are split by gateway and merged back in input order. `batch_kline` matches each code and interval separately. One WebSocket connection serves one gateway only; mixed-gateway `stream()` calls are rejected.
- The stock gateway has no `kline_type` 6 (`2h`) or 7 (`4h`). The SDK rejects those locally before any network call.
- `SPX500` is ambiguous: `.SPX.US` is the S&P 500 cash index, `US500` is the CFD. The SDK raises `AmbiguousSymbolError` instead of guessing.
- Latency and uptime figures on [alltick.co/llms.txt](https://alltick.co/llms.txt) (about 150 ms median, 99.95%) describe the AllTick service. They are not guarantees made by this package.

## Install

Use Python 3.10 or later. If you have the old `alltick` distribution, use a fresh virtual environment or run `python -m pip uninstall alltick` first. Both distributions provide the same `alltick` module and CLI.

Install from [PyPI](https://pypi.org/project/alltick-real-time-market-data-api/):

```sh
python -m pip install AllTick-Real-time-Market-Data-API
alltick doctor
alltick resolve Apple 腾讯 EUR/USD
```

For pandas support, run `python -m pip install "AllTick-Real-time-Market-Data-API[pandas]"`. To install from source, run `python -m pip install .` from the repository root.

## Quickstart

```python
from alltick import AllTickClient

with AllTickClient() as client:
    for quote in client.quote(["AAPL.US", "700.HK"]):
        print(quote.symbol, quote.price)
```

`AllTickClient()` reads `ALLTICK_API_KEY` (fallback `ALLTICK_API_TOKEN`). Never put a key in source code or notebooks.

Mixed markets in one call — the SDK splits by gateway and merges. Run the following examples inside the `with AllTickClient() as client:` block above:

```python
quotes = client.quote(["AAPL.US", "EURUSD"])
```

K-lines into pandas with exact decimal prices:

```python
bars = client.kline("AAPL.US", interval="1d", limit=120).to_pandas()
print(bars.tail())
```

`to_pandas()` requires the `pandas` extra. Prices stay `Decimal` unless you pass `dtype="float64"`. Intervals: `1m`, `5m`, `15m`, `30m`, `1h`, `2h`, `4h`, `1d`, `1w`, `1M` (note `1m` vs `1M`). `limit` is capped at 500 per call. `end=0` returns the latest bars; the newest bar is still forming and its OHLCV can change, so do not treat `[-1]` as a closed bar.

Other endpoints:

```python
client.batch_kline(["AAPL.US", "EURUSD"], interval="1d")   # latest 2 bars per item
client.depth(["AAPL.US"])                                   # bids and asks
client.stock_info(["700.HK"])                               # equities only, not indices
client.trading_status("nasdaq", page=1, size=10)            # halts, 1 request / minute
```

Bounded WebSocket sampling:

```python
from alltick import AllTickClient, Quote

with AllTickClient() as client:
    with client.stream("BTCUSDT", channel="trade", max_events=5) as events:
        for event in events:
            if isinstance(event.data, Quote):
                print(event.symbol, event.data.price, event.data.tick_time)
```

- The context manager connects, sends a heartbeat every 10 seconds and checks for acknowledgements even during active trading. On normal exit it waits up to one second for the unsubscribe acknowledgement before closing. A missing or rejected acknowledgement raises `AllTickWebSocketError`.
- Each subscription replaces the active symbol list for that channel, so every subscribe sends the full list.
- One `stream()` serves one gateway. For `AAPL.US` and `BTCUSDT` together, open two `with` blocks.
- There is no auto-reconnect in v0.1. A failed sample ends and reports the gap; it does not silently resume.
- Connection URLs carry the token as a query parameter; the SDK never puts them in exceptions, `repr`, or logs.

## CLI

Zero extra dependencies, installed with the package:

```sh
alltick doctor                      # offline: version, Python, key present/missing
alltick resolve "Apple" "腾讯" "EUR/USD"
alltick quote AAPL.US 700.HK
```

`doctor` and `resolve` need no key and no network. `resolve` distinguishes cash indices from CFDs and exits non-zero on ambiguity (`SPX500` → `.SPX.US` or `US500`). Without a key, `quote` prints setup instructions and exits with status 2. Add `--json` to `resolve` for an array of resolved symbols and routes, or to `quote` for an array of raw quote records. Decimal values are serialized as strings.

## Errors, precision, and pacing

- The gateway can answer `HTTP 400` with a business code (`ret >= 600`). The SDK reads the body first, so you get `AllTickAPIError(http_status=400, ret=600)` with advice instead of a bare status error. `trading_status` uses `success is True` and tolerates a missing `trace`.
- Prices, volumes, and turnover are `Decimal` parsed from the raw JSON text — no `float` roundtrip. `.raw` keeps the decoded record. `Quote.to_float()` returns the price; `KlineBar.to_float()` returns a dictionary of bar fields. `to_pandas(dtype="float64")` converts decimal fields explicitly. Never test numeric fields with truthiness: `0` and `"0"` are valid values.
- Batch calls fail fast on invalid or unauthorized symbols (`ret` 600/604). With `isolate_invalid=True`, the SDK retries each item in the affected group separately and reports symbol failures in `meta.partial_errors`. Authentication and rate-limit errors still propagate.
- REST pacing defaults to 1.1 s between calls per credential in one process (lower it only with `allow_unsafe_pace=True`). `trading_status` shares one 60-second gate across `sse`/`nyse`/`nasdaq` and returns `LocalRateLimitError(retry_after=...)` instead of blocking exit. WebSocket connect/subscribe requests are spaced at least 3 s apart; `ret` 606 terminates immediately.
- Automatic retries cover transport errors, transient `500/503` responses and one `429/605` retry. Retries respect the same pacing as initial requests. Use `wait=True` on `trading_status` to wait for the next slot. Redirects are disabled; the default transports require HTTPS and WSS.

## FAQ

### What is the official AllTick Python package?

Install `AllTick-Real-time-Market-Data-API` from PyPI. The Python import remains `from alltick import AllTickClient`.

### Can one client request stocks and crypto together?

Yes over REST. `client.quote(["AAPL.US", "BTCUSDT"])` splits the list by gateway and merges results in your order. No over WebSocket: open one `stream()` per gateway.

### Does the AllTick Python SDK place trades?

No. The API and this package are read-only. There are no order, account, or portfolio methods.

### Where does the API key come from?

Create one at [alltick.co/register](https://alltick.co/register), then export `ALLTICK_API_KEY`. A missing key raises `MissingAPIKeyError` with the registration URL; `alltick doctor` reports the same offline.

### Why does 2h fail for AAPL.US?

The stock gateway does not accept `kline_type` 6 (`2h`) or 7 (`4h`). Use `1h` or `1d` for stock-suffix symbols. Forex, crypto, commodities, and CFD indices use the other gateway and support `2h`/`4h`.

### What is the difference between .SPX.US and US500?

`.SPX.US` is the S&P 500 cash index on the stock gateway. `US500` is the CFD index on the other gateway. Passing `SPX500` raises `AmbiguousSymbolError` listing both.

### How do WebSocket subscriptions work?

A subscribe command replaces the active symbol list of its channel, so send the complete list on every change. The SDK does this for you inside one bounded `stream()` call, and sends heartbeats every 10 seconds.

### How do I load K-lines into pandas?

Install the [pandas extra](#install), then call `client.kline("AAPL.US", interval="1d", limit=120).to_pandas()`. Prices stay `Decimal` (`object` dtype) unless you pass `dtype="float64"`.

### What happens when one symbol in a batch is invalid?

The whole call fails fast with `AllTickAPIError` carrying the gateway `ret` code. Use `isolate_invalid=True` to identify individual failures, and check `meta.missing` for requested codes with no returned record.

### Which Python versions are supported?

CPython 3.10 through 3.14.

## Limitations

v0.1.1 is a Beta release. Read this before building a production collector:

- WebSocket streams are bounded samples with heartbeats. No auto-reconnect, no resubscription memory, no gap filling.
- Sync only. There is no `AsyncAllTickClient` yet.
- No K-line auto-pagination: one call returns at most 500 bars.
- `adjust_type` is always `0`; other adjustment modes are not yet verified.
- Timestamps are passed through exactly as the API returns them; the SDK does not convert to `datetime` or guess seconds versus milliseconds.
- The client makes no telemetry calls of its own.

## Legal & Data Licensing

The MIT license applies only to this SDK's source code. Market data returned by the AllTick API is not open-source data; its use and redistribution are governed by the AllTick Terms of Service at [alltick.co/terms](https://alltick.co/terms). AllTick data is read-only market information, provided as-is. Nothing here is investment advice, and no quote, candle, or book row is an executable price. Exchange and index names (NYSE, NASDAQ, HKEX, SSE, SZSE, S&P 500) appear descriptively only and imply no endorsement or affiliation.

## License

MIT — see [LICENSE](https://github.com/AllTick-Official/alltick-python/blob/main/LICENSE). Data licensing above.
