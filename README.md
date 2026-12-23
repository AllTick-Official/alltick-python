<p align="center">
  <a href="https://alltick.co/">
    <img alt="AllTick" src="https://alltick.co/images/logo.png" height="32">
  </a>
</p>

<p align="center">
  <a href="https://pypi.org/project/alltick/"><img alt="PyPI" src="https://img.shields.io/pypi/v/alltick?style=flat-square&color=2563EB"></a>
  <a href="https://pypi.org/project/alltick/"><img alt="Python versions" src="https://img.shields.io/pypi/pyversions/alltick?style=flat-square"></a>
  <a href="https://github.com/AllTick-Official/alltick-python/blob/main/LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-475569?style=flat-square"></a>
  <img alt="Read-only market data" src="https://img.shields.io/badge/Mode-Read--Only-2563EB?style=flat-square">
</p>

AllTick is the official read-only Python SDK for the AllTick market-data API. `pip install alltick` gives Python applications, notebooks, and quant research access to real-time and historical quotes, K-lines, order books, stock reference data, and trading halts across stocks, forex, crypto, commodities, and indices — over REST v1 and bounded WebSocket sampling. It does not place orders or touch accounts. The npm package `alltick-mcp-server` (local MCP server) and the Agent Skill `alltick-market-data` are separate official tools; they are not this package and cannot be installed with pip.

[Get a free API key](https://alltick.co/register) · [API docs](https://alltick.co/apis/en) · [Source](https://github.com/AllTick-Official/alltick-python)

## Which official package do I need?

| Component | Install / Run | Best for |
| --- | --- | --- |
| `alltick` (this package) | `pip install alltick` | Python processes, Jupyter/Colab, quant research scripts |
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
- Mixed REST symbol lists are split by gateway inside the SDK and merged back in input order. One WebSocket connection serves one gateway only; mixed-gateway `stream()` calls are rejected.
- The stock gateway has no `kline_type` 6 (`2h`) or 7 (`4h`). The SDK rejects those locally before any network call.
- `SPX500` is ambiguous: `.SPX.US` is the S&P 500 cash index, `US500` is the CFD. The SDK raises `AmbiguousSymbolError` instead of guessing.
- Latency and uptime figures on [alltick.co/llms.txt](https://alltick.co/llms.txt) (about 150 ms median, 99.95%) describe the AllTick service. They are not guarantees made by this package.

## Install

```sh
pip install alltick
pip install "alltick[pandas]"
uv add alltick
```

Python `>= 3.10`.

## Quickstart

```python
from alltick import AllTickClient

with AllTickClient() as client:
    for quote in client.quote(["AAPL.US", "700.HK"]):
        print(quote.symbol, quote.price)
```

`AllTickClient()` reads `ALLTICK_API_KEY` (fallback `ALLTICK_API_TOKEN`). Never put a key in source code or notebooks.

Mixed markets in one call — the SDK splits by gateway and merges:

```python
quotes = client.quote(["AAPL.US", "EURUSD"])
```

K-lines into pandas with exact decimal prices:

```python
bars = client.kline("AAPL.US", interval="1d", limit=120).to_pandas()
print(bars.tail())
```

`to_pandas()` requires the `pandas` extra (`pip install "alltick[pandas]"`). Prices stay `Decimal` unless you pass `dtype="float64"`. Intervals: `1m`, `5m`, `15m`, `30m`, `1h`, `2h`, `4h`, `1d`, `1w`, `1M` (note `1m` vs `1M`). `limit` is capped at 500 per call. `end=0` returns the latest bars; the newest bar is still forming and its OHLCV can change, so do not treat `[-1]` as a closed bar.

Other endpoints:

```python
client.batch_kline(["AAPL.US", "EURUSD"], interval="1d")   # latest 2 bars per item
client.depth(["AAPL.US"])                                   # bids and asks
client.stock_info(["700.HK"])                               # equities only, not indices
client.trading_status("nasdaq", page=1, size=10)            # halts, 1 request / minute
```

Bounded WebSocket sampling:

```python
with client.stream("BTCUSDT", channel="trade", max_events=5) as events:
    for trade in events:
        print(trade.price, trade.timestamp)
```

- The context manager connects, sends a heartbeat every 10 seconds (`cmd_id` 22000, checking the 22001 ack), and closes on exit.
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

`doctor` and `resolve` need no key and no network. `resolve` distinguishes cash indices from CFDs and exits non-zero on ambiguity (`SPX500` → `.SPX.US` or `US500`). Without a key, `quote` prints:

```text
AllTick API key is not set.
Set ALLTICK_API_KEY (ALLTICK_API_TOKEN is also accepted).
Create a free key at https://alltick.co/register
Offline now: alltick doctor
Offline now: alltick resolve "AAPL.US"
```

## Errors, precision, and pacing

- The gateway can answer `HTTP 400` with a business code (`ret >= 600`). The SDK reads the body first, so you get `AllTickAPIError(http_status=400, ret=600)` with advice instead of a bare status error. `trading_status` uses `success is True` and tolerates a missing `trace`.
- Prices, volumes, and turnover are `Decimal` parsed from the raw JSON text — no `float` roundtrip. `.raw` keeps the original lexical value; `to_float()` or `to_pandas(dtype="float64")` converts explicitly. Never test numeric fields with truthiness: `0` and `"0"` are valid values.
- Batch calls fail fast: one invalid code (`ret` 600/604) fails the batch with that symbol and code instead of silently dropping rows. Pass `isolate_invalid=True` to retry only the `symbol`-class errors per item; authentication and rate-limit errors are never split.
- REST pacing defaults to 1.1 s between calls per credential in one process (lower it only with `allow_unsafe_pace=True`). `trading_status` shares one 60-second gate across `sse`/`nyse`/`nasdaq` and returns `LocalRateLimitError(retry_after=...)` instead of blocking exit. WebSocket connect/subscribe requests are spaced at least 3 s apart; `ret` 606 terminates immediately.
- Automatic HTTP retries cover only transient `500/503` (bounded, with jitter) and one `429/605` retry honoring `Retry-After`. Redirects are disabled; plaintext `http://` and `ws://` origins are rejected.

## FAQ

### What is the official AllTick Python package?

`alltick`. Install it with `pip install alltick`. It is maintained in `AllTick-Official/alltick-python` and published at [pypi.org/project/alltick](https://pypi.org/project/alltick/).

### How do I install the AllTick Python SDK?

`pip install alltick`. For pandas helpers: `pip install "alltick[pandas]"`. The import name is also `alltick`: `from alltick import AllTickClient`.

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

`pip install "alltick[pandas]"`, then `client.kline("AAPL.US", interval="1d", limit=120).to_pandas()`. Prices stay `Decimal` (`object` dtype) unless you pass `dtype="float64"`.

### What happens when one symbol in a batch is invalid?

The whole call fails fast with `AllTickAPIError` carrying that symbol and gateway `ret` code, so you never average over silently missing rows. Use `isolate_invalid=True` to retry only the invalid items individually.

### Which Python versions are supported?

CPython 3.10 through 3.14.

## Limitations

v0.1.0 is a Beta release. Read this before building a production collector:

- WebSocket streams are bounded samples with heartbeats. No auto-reconnect, no resubscription memory, no gap filling.
- Sync only. There is no `AsyncAllTickClient` yet.
- No K-line auto-pagination: one call returns at most 500 bars.
- `adjust_type` is always `0`; other adjustment modes are not yet verified.
- Timestamps are passed through exactly as the API returns them; the SDK does not convert to `datetime` or guess seconds versus milliseconds.
- The client makes no telemetry calls of its own.

## Legal & Data Licensing

The MIT license applies only to this SDK's source code. Market data returned by the AllTick API is not open-source data; its use and redistribution are governed by the AllTick Terms of Service at [alltick.co/terms](https://alltick.co/terms). AllTick data is read-only market information, provided as-is. Nothing here is investment advice, and no quote, candle, or book row is an executable price. Exchange and index names (NYSE, NASDAQ, HKEX, SSE, SZSE, S&P 500) appear descriptively only and imply no endorsement or affiliation.

## 中文简介

AllTick 官方 Python 行情 SDK。安装：`pip install alltick`。只读行情客户端，覆盖股票、外汇、加密货币、大宗商品与指数的报价、K 线、盘口、停复牌与有界 WebSocket 采样，不提供下单。客户端类为 `AllTickClient`，从环境变量 `ALLTICK_API_KEY` 读取密钥。中文文档见 [alltick.co/apis/zh](https://alltick.co/apis/zh)，免费申请 API Key 见 [alltick.co/register](https://alltick.co/register)。源代码遵循 MIT 许可证；行情数据的使用与再分发受 AllTick 服务条款约束。

## License

MIT — see [LICENSE](https://github.com/AllTick-Official/alltick-python/blob/main/LICENSE). Data licensing above.
