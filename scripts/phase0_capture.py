"""Opt-in, manually-run live schema capture with redacted output."""

from __future__ import annotations

import json
import os
from pathlib import Path

from alltick import AllTickClient
from alltick.credentials import redact_text, resolve_credential
from alltick.protocol import EXCHANGES


def raw_rows(records):
    return [dict(record.raw) for record in records]


def main() -> None:
    if os.environ.get("ALLTICK_LIVE") != "1":
        raise SystemExit("Set ALLTICK_LIVE=1 to run the manual capture")
    credential = resolve_credential()
    if credential is None:
        raise SystemExit("ALLTICK_API_KEY is required")
    output = Path(os.environ.get("ALLTICK_CAPTURE_OUTPUT", "tmp/phase0-schemas.json"))
    output.parent.mkdir(parents=True, exist_ok=True)
    with AllTickClient() as client:
        result = {
            "quote": raw_rows(client.quote("AAPL.US")),
            "kline": raw_rows(client.kline("AAPL.US", limit=2)),
            "batch_kline": raw_rows(client.batch_kline(["AAPL.US"])),
            "depth": raw_rows(client.depth("AAPL.US")),
            "stock_info": raw_rows(client.stock_info("AAPL.US")),
            "trading_status": raw_rows(client.trading_status("nasdaq", size=1)),
        }
        try:
            with client.stream("AAPL.US", max_events=1, timeout=10) as stream:
                result["ws"] = raw_rows(stream)
        except Exception as exc:
            result["ws_error"] = type(exc).__name__
        result["trading_status_by_exchange"] = {"nasdaq": result["trading_status"]}
        for exchange in EXCHANGES:
            if exchange == "nasdaq":
                continue
            try:
                page = client.trading_status(exchange, size=1, wait=True)
                result["trading_status_by_exchange"][exchange] = raw_rows(page)
            except Exception as exc:
                result["trading_status_by_exchange"][exchange] = type(exc).__name__
    text = redact_text(json.dumps(result, ensure_ascii=False, default=str), credential)
    output.write_text(text, encoding="utf-8")
    print(f"Wrote redacted schemas to {output}")


if __name__ == "__main__":
    main()
