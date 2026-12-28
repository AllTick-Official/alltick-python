# Changelog

All notable changes to the AllTick Python SDK will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.1] - 2026-12-28

### Changed
- The PyPI distribution name changed from `alltick` to `AllTick-Real-time-Market-Data-API`. The Python import and CLI remain `alltick`. Replace the old dependency in your project and install in a fresh virtual environment.

## [0.1.0] - 2026-12-23

### Added
- Official read-only synchronous Python client (`AllTickClient`) covering all 6 AllTick REST v1 endpoints:
  - `quote`, `kline`, `batch_kline`, `depth`, `stock_info`, `trading_status`
- Automatic dual-gateway routing (`/quote-stock-b-api` vs `/quote-b-api`), mixed-market REST batching returning order-preserving `ResultList[T]` with `.meta` diagnostics, alias resolution (`resolve_symbol`), and explicit `AmbiguousSymbolError` on `SPX500`.
- Bounded synchronous WebSocket sampling (`stream()`) via `websockets.sync.client` with full protocol envelopes (`22000`–`22999`), 10-second background heartbeat, `22001` ack liveness checking, replace-list semantics, `>= 3s` connect/subscribe spacing, and Jupyter/running-event-loop compatibility (no `asyncio.run()`).
- Exact `Decimal` price/volume/turnover parsing from raw JSON tokens (preserving `.raw`, zero float roundtrip) and optional `[pandas]` extra (`KlineSeries.to_pandas()`, `ResultList.to_pandas()`).
- Strict credential hygiene: `SecretString`, `from None` exception redaction covering raw / percent-encoded / plus-encoded token forms, `${env:...}` placeholder rejection, and `follow_redirects=False`.
- Zero-dependency stdlib CLI (`alltick doctor`, `alltick resolve`, `alltick quote`).
- Vendored AllTick API contract (`src/alltick/_spec/alltick-api.json` synced from `AllTick-Official/alltick-ai@8599f95f`).
