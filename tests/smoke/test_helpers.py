"""run_nthlayer's choice of ``uv run --frozen`` (opensrm-env3).

``--frozen`` keeps a test run from rewriting uv.lock, but uv refuses it
beside ``--no-sources``, which CI sets with UV_NO_SOURCES=1 (CI run on PR
171 failed every smoke test that way). uv reads the variable as a boolean.
"""

from __future__ import annotations

from types import SimpleNamespace

import _helpers
import pytest


@pytest.mark.parametrize(
    ("value", "frozen"),
    [
        (None, True),
        ("", True),
        ("0", True),
        ("false", True),
        ("1", False),
        ("true", False),
        ("TRUE ", False),
        ("yes", False),
        ("on", False),
    ],
)
def test_frozen_only_without_no_sources(
    monkeypatch: pytest.MonkeyPatch, value: str | None, frozen: bool
) -> None:
    if value is None:
        monkeypatch.delenv("UV_NO_SOURCES", raising=False)
    else:
        monkeypatch.setenv("UV_NO_SOURCES", value)
    commands: list[list[str]] = []

    def fake_run(cmd: list[str], **_: object) -> SimpleNamespace:
        commands.append(cmd)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(_helpers.subprocess, "run", fake_run)

    _helpers.run_nthlayer("--version")

    assert ("--frozen" in commands[0]) is frozen
