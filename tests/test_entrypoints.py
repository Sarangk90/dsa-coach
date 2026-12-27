"""Tests for the single-interface DSA Coach Studio entrypoint."""

from __future__ import annotations

import sys

import coach
from dsa_coach import main as package_main


def test_coach_main_help_prints_usage(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["coach.py", "-h"])
    coach.main()
    out = capsys.readouterr().out
    assert "DSA Coach Studio entrypoint" in out


def test_package_main_help_prints_usage(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["dsa-coach", "--help"])
    package_main.main()
    out = capsys.readouterr().out
    assert "Package CLI entrypoint for DSA Coach Studio" in out


def test_coach_main_launches_web_studio_by_default(monkeypatch):
    calls = {}

    def fake_web(*, port: int, open_browser: bool, phone: bool):
        calls["port"] = port
        calls["open_browser"] = open_browser
        assert phone is False

    monkeypatch.setattr(coach, "cmd_web", fake_web)
    monkeypatch.setattr(sys, "argv", ["coach.py"])
    coach.main()

    assert calls == {"port": 8000, "open_browser": True}


def test_coach_main_accepts_port_no_browser_and_web_alias(monkeypatch):
    calls = {}

    def fake_web(*, port: int, open_browser: bool, phone: bool):
        calls["port"] = port
        calls["open_browser"] = open_browser
        assert phone is False

    monkeypatch.setattr(coach, "cmd_web", fake_web)
    monkeypatch.setattr(
        sys, "argv", ["coach.py", "web", "--port", "8123", "--no-browser"]
    )
    coach.main()

    assert calls == {"port": 8123, "open_browser": False}


def test_package_main_delegates_to_studio(monkeypatch):
    calls = {}

    def fake_web(*, port: int, open_browser: bool, phone: bool):
        calls["port"] = port
        calls["open_browser"] = open_browser
        assert phone is False

    monkeypatch.setattr(coach, "cmd_web", fake_web)
    monkeypatch.setattr(sys, "argv", ["dsa-coach", "--port", "9001", "--no-browser"])
    package_main.main()

    assert calls == {"port": 9001, "open_browser": False}
