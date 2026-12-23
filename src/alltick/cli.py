"""Minimal standard-library command line interface."""

from __future__ import annotations

import argparse
import json
import platform
import sys
from collections.abc import Sequence
from dataclasses import asdict

from ._version import __version__
from .client import AllTickClient
from .credentials import MISSING_API_KEY_MESSAGE, SETUP_HELP, resolve_credential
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
            print(SETUP_HELP if credential else MISSING_API_KEY_MESSAGE)
            return 0
        if args.command == "resolve":
            values = [resolve_symbol(item) for item in args.text]
            if args.json:
                print(json.dumps([asdict(item) for item in values], ensure_ascii=False))
            else:
                for item in values:
                    print(f"{item.input} -> {item.code} ({item.market})")
            return 0
        if args.command == "quote":
            with AllTickClient() as client:
                quotes = client.quote(args.symbol)
            if args.json:
                print(
                    json.dumps([dict(item.raw) for item in quotes], ensure_ascii=False, default=str)
                )
            else:
                for quote in quotes:
                    print(f"{quote.symbol} {quote.price}")
            return 0
    except (MissingAPIKeyError, AmbiguousSymbolError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except AllTickError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 2
