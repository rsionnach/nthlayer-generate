"""CLI smoke test helpers — subprocess runner and manifest paths."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Example manifests used across smoke tests
CHECKOUT_SERVICE = str(PROJECT_ROOT / "examples" / "services" / "checkout-service.yaml")
# payment-api has a postgres dependency (reaches the alert template loader);
# api-minimal has none.
PAYMENT_API = str(PROJECT_ROOT / "examples" / "services" / "payment-api.yaml")
API_MINIMAL = str(PROJECT_ROOT / "examples" / "services" / "api-minimal.yaml")
# analytics-stream's SLOs have no indicator_query, so apply logs a %-style
# warning per SLO (generators/sloth.py).
ANALYTICS_STREAM = str(PROJECT_ROOT / "examples" / "services" / "analytics-stream.yaml")
PAYMENT_API_OPENSRM = str(PROJECT_ROOT / "examples" / "uat" / "payment-api.reliability.yaml")


@dataclass(frozen=True)
class CLIResult:
    """Captured result from a CLI subprocess invocation."""

    exit_code: int
    stdout: str
    stderr: str
    command: list[str]

    def __repr__(self) -> str:
        cmd_str = " ".join(self.command)
        return (
            f"CLIResult(exit_code={self.exit_code}, command={cmd_str!r})\n"
            f"--- stdout ---\n{self.stdout[:500]}\n"
            f"--- stderr ---\n{self.stderr[:500]}"
        )


def run_nthlayer(*args: str, timeout: int = 30) -> CLIResult:
    """Run ``uv run [--frozen] nthlayer <args>`` as a subprocess and return the result.

    ``--frozen``: without it uv re-locks when a path-source sibling's
    requirements have moved, rewriting the tracked uv.lock mid-test. uv
    refuses it beside ``--no-sources``, so a run with UV_NO_SOURCES set (a
    local opt-in; CI keeps sources on since opensrm-nzs2.6) drops it, and
    with no path sources there is nothing to re-lock against.
    """
    no_sources = os.environ.get("UV_NO_SOURCES", "").strip().lower() in {"1", "true", "yes", "on"}
    frozen = [] if no_sources else ["--frozen"]
    cmd = ["uv", "run", *frozen, "nthlayer", *args]
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=str(PROJECT_ROOT),
    )
    return CLIResult(
        exit_code=result.returncode,
        stdout=result.stdout,
        stderr=result.stderr,
        command=cmd,
    )
