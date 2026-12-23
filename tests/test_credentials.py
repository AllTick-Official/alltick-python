from __future__ import annotations

from alltick.credentials import redact_text, resolve_credential


def test_resolve_credential_priority(monkeypatch):
    monkeypatch.setenv("ALLTICK_API_KEY", " primary ")
    monkeypatch.setenv("ALLTICK_API_TOKEN", "fallback")
    value = resolve_credential()
    assert value is not None
    assert value.get_secret_value() == "primary"
    assert str(value) == "<redacted>"
    assert repr(value) == "<redacted>"


def test_placeholder_and_redaction(monkeypatch):
    monkeypatch.setenv("ALLTICK_API_KEY", "${env:ALLTICK_API_KEY}")
    monkeypatch.setenv("ALLTICK_API_TOKEN", "secret-token")
    value = resolve_credential()
    assert value is not None
    assert value.get_secret_value() == "secret-token"
    text = "token=secret-token X-API-Key: secret-token Authorization=secret-token"
    assert "secret-token" not in redact_text(text, value)
    assert "token=[redacted]" in redact_text(text, value)
