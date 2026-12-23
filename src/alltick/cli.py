"""Minimal standard-library command line interface."""

from __future__ import annotations

import argparse
import json
import platform
import sys
from collections.abc import Sequence

from ._version import __version__
from .client import AllTickClient
from .credentials import MISSING_API_KEY_MESSAGE, resolve_credential
from .errors import AllTickError, AmbiguousSymbolError, MissingAPIKeyError
from .routing import resolve_symbol


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="alltick")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor")
    resolve = sub.add_parser("resolve")
    resolve.add_argument("text", nargs="+")
    resolve.add_argument("--json", action="store_true")
    quote = sub.add_parser("quote")
    quote.add_argument("symbol", nargs="+")
    quote.add_argument("--json", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "doctor":
            credential = resolve_credential()
            print(f"alltick {__version__}")
            print(f"Python {platform.python_version()}")
            print(f"ALLTICK_API_KEY: {'present' if credential else 'missing'}")
            if credential is None:
                print(MISSING_API_KEY_MESSAGE)
            return 0
        if args.command == "resolve":
            values = [resolve_symbol(item) for item in args.text]
            rows = [
                {
                    "input": item.input,
                    "code": item.code,
                    "market": item.market,
                    "http_prefix": item.http_prefix,
                    "ws_prefix": item.ws_prefix,
                    "equity": item.equity,
                    "confidence": item.confidence,
                    "note": item.note,
                }
                for item in values
            ]
            if args.json:
                print(json.dumps(rows, ensure_ascii=False))
            else:
                for row in rows:
                    print(f"{row['input']} -> {row['code']} ({row['market']})")
            return 0
        if args.command == "quote":
            with AllTickClient() as client:
                quotes = client.quote(args.symbol)
            if args.json:
                print(
                    json.dumps([dict(item.raw) for item in quotes], ensure_ascii=False, default=str)
                )
            else:
                for item in quotes:
                    print(f"{item.symbol} {item.price}")
            return 0
    except (MissingAPIKeyError, AmbiguousSymbolError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except AllTickError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 2
