"""Opt-in, manually-run live schema capture with redacted output."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from alltick import AllTickClient
from alltick.credentials import redact_text, resolve_credential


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
            "quote": [dict(item.raw) for item in client.quote("AAPL.US")],
            "kline": [dict(item.raw) for item in client.kline("AAPL.US", limit=2)],
            "batch_kline": [dict(item.raw) for item in client.batch_kline(["AAPL.US"])],
            "depth": [dict(item.raw) for item in client.depth("AAPL.US")],
            "stock_info": [dict(item.raw) for item in client.stock_info("AAPL.US")],
            "trading_status": [dict(item.raw) for item in client.trading_status("nasdaq", size=1)],
        }
        try:
            with client.stream("AAPL.US", max_events=1, timeout=10) as stream:
                result["ws"] = [dict(event.raw) for event in stream]
        except Exception as exc:
            result["ws_error"] = type(exc).__name__
        result["trading_status_by_exchange"] = {}
        for index, exchange in enumerate(("sse", "nyse", "nasdaq")):
            if index:
                time.sleep(60.0)
            try:
                page = client.trading_status(exchange, size=1, wait=True)
                result["trading_status_by_exchange"][exchange] = [dict(item.raw) for item in page]
            except Exception as exc:
                result["trading_status_by_exchange"][exchange] = type(exc).__name__
    text = redact_text(json.dumps(result, ensure_ascii=False, default=str), credential)
    output.write_text(text, encoding="utf-8")
    print(f"Wrote redacted schemas to {output}")


if __name__ == "__main__":
    main()
