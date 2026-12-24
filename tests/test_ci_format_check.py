"""CI's lint job checks formatting with the locked ruff (opensrm-uji1).

Before this, CI ran `ruff check` only, so 65 files drifted from `ruff
format` unnoticed, and running the formatter on one touched file pulled
unrelated reflows into its diff.
"""

from __future__ import annotations

import shlex
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / ".github" / "workflows" / "ci.yml"


def _lint_steps() -> list[dict]:
    workflow = yaml.safe_load(CI.read_text(encoding="utf-8"))
    return workflow["jobs"]["lint"]["steps"]


def _lint_runs() -> list[list[str]]:
    return [shlex.split(s["run"]) for s in _lint_steps() if "run" in s]


def test_the_lint_job_checks_formatting_of_what_it_lints() -> None:
    runs = _lint_runs()
    assert ["uv", "run", "ruff", "check", "src/", "tests/"] in runs
    assert ["uv", "run", "ruff", "format", "--check", "src/", "tests/"] in runs


def test_the_format_check_runs_with_the_synced_dev_tools() -> None:
    """After `uv sync --extra dev`, so it is the locked ruff, not whatever
    a runner has on PATH."""
    runs = _lint_runs()
    sync = runs.index(["uv", "sync", "--extra", "dev"])
    check = runs.index(["uv", "run", "ruff", "format", "--check", "src/", "tests/"])
    assert sync < check


def test_a_format_failure_fails_the_job() -> None:
    """Neither the step nor its job may swallow the check's exit, and the
    step runs on every push (no ``if:``)."""
    workflow = yaml.safe_load(CI.read_text(encoding="utf-8"))
    assert not workflow["jobs"]["lint"].get("continue-on-error", False)
    (step,) = [
        s
        for s in _lint_steps()
        if "run" in s and shlex.split(s["run"])[:4] == ["uv", "run", "ruff", "format"]
    ]
    assert not step.get("continue-on-error", False)
    assert "if" not in step
