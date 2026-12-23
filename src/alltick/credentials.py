"""Credential resolution and redaction helpers."""

from __future__ import annotations

import re
from urllib.parse import quote, quote_plus


class SecretString:
    """A string whose representation never reveals its value."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def __repr__(self) -> str:
        return "<redacted>"

    def __str__(self) -> str:
        return "<redacted>"

    def get_secret_value(self) -> str:
        return self._value


def _usable(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned or (cleaned.startswith("${") and cleaned.endswith("}")):
        return None
    return cleaned


def resolve_credential(api_key: str | None = None) -> SecretString | None:
    """Resolve an explicit key, then the documented environment fallbacks."""

    import os

    for value in (api_key, os.environ.get("ALLTICK_API_KEY"), os.environ.get("ALLTICK_API_TOKEN")):
        usable = _usable(value)
        if usable is not None:
            return SecretString(usable)
    return None


SETUP_HELP = (
    "Create a key at https://alltick.co/register. Offline now: alltick doctor or alltick resolve."
)
MISSING_API_KEY_MESSAGE = (
    "AllTick API key is missing. Set ALLTICK_API_KEY (ALLTICK_API_TOKEN is also accepted). "
    + SETUP_HELP
)

_TOKEN_PATTERN = re.compile(r"(?i)(token\s*=\s*)([^\s&'\"}]+)")
_HEADER_PATTERN = re.compile(r"(?i)((?:x-api-key|authorization)\s*[:=]\s*)([^\s,;}'\"]+)")


def redact_text(text: str, secret: SecretString | str | None = None) -> str:
    """Remove a credential and common URL/header forms from arbitrary text."""

    value = text
    key = secret.get_secret_value() if isinstance(secret, SecretString) else secret
    if key:
        for representation in (key, quote(key, safe=""), quote_plus(key)):
            if representation:
                value = value.replace(representation, "[redacted]")
    value = _TOKEN_PATTERN.sub(r"\1[redacted]", value)
    value = _HEADER_PATTERN.sub(r"\1[redacted]", value)
    return value
