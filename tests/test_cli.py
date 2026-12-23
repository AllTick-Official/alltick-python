from __future__ import annotations

from alltick.cli import main


def test_doctor_without_key(monkeypatch, capsys):
    monkeypatch.delenv("ALLTICK_API_KEY", raising=False)
    monkeypatch.delenv("ALLTICK_API_TOKEN", raising=False)
    assert main(["doctor"]) == 0
    output = capsys.readouterr().out
    assert "https://alltick.co/register" in output
    assert "missing" in output


def test_resolve_ambiguous_exit(capsys):
    assert main(["resolve", "SPX500"]) == 2
    assert "SPX500" in capsys.readouterr().err


def test_doctor_with_key_includes_offline_help(monkeypatch, capsys):
    monkeypatch.setenv("ALLTICK_API_KEY", "sample-key")
    assert main(["doctor"]) == 0
    output = capsys.readouterr().out
    assert "https://alltick.co/register" in output and "alltick resolve" in output
    assert "sample-key" not in output
