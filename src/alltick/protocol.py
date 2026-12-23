"""Constants loaded from the vendored AllTick contract."""

from __future__ import annotations

import json
from importlib.resources import files
from typing import Any, cast

from ._version import __version__


def _load_spec() -> dict[str, Any]:
    resource = files("alltick._spec").joinpath("alltick-api.json")
    return cast(dict[str, Any], json.loads(resource.read_text(encoding="utf-8")))


SPEC = _load_spec()
INTERVAL_MAP = cast(dict[str, int], SPEC["intervals"])
STOCK_EXCLUDED_INTERVALS = tuple(
    SPEC["marketIntervalLimits"]["quote-stock-b-api"]["excludedIntervals"]
)
WS_COMMANDS = cast(dict[str, int], SPEC["ws"]["commands"])
WS_HEARTBEAT_SECONDS = int(SPEC["ws"]["heartbeatSeconds"])
EXCHANGES = tuple(cast(list[str], SPEC["exchanges"]))
LIMITS = cast(dict[str, Any], SPEC["limits"])
ENDPOINTS = cast(dict[str, dict[str, str]], SPEC["endpoints"])
ERROR_ADVICE = cast(dict[str, str], SPEC["errors"])
USER_AGENT = f"alltick-python/{__version__}"
ORIGIN = cast(str, SPEC["origin"])
ROUTES = cast(dict[str, dict[str, str]], SPEC["routes"])
ALIASES = cast(dict[str, str], SPEC["aliases"])
INDICES = tuple(cast(list[str], SPEC["routing"]["indices"]))
SUFFIXES = tuple(cast(list[str], SPEC["routing"]["suffixes"]))
CFDS = tuple(cast(list[str], SPEC["routing"]["cfd"]))
