"""Golden Principle #3: structured logging, no bare ``print()`` outside CLI output.

A call of ``print``, ``sys.stdout.write`` or ``sys.stderr.write`` is reported,
except in the modules that write a command's own output: ENTRY_POINTS, and the
library modules named in COMMAND_OUTPUT (opensrm-60xj). Anything there that is a
log line rather than output is for a reviewer to see; this check cannot.

Calls are found in the syntax tree, so a ``print()`` in a docstring's example
is not one. A call by another name (``out = print``) is missed. The files are
the ones git tracks, tests left out.

Usage: check_no_unstructured_logging.py [REPO_ROOT]. Exit 1 when a call is
reported, or COMMAND_OUTPUT names a module that prints nothing; 2 when the
check could not run: the files could not be listed, or one could not be read
or parsed. A tracked file deleted from the working tree is skipped.
"""

from __future__ import annotations

import ast
import io
import subprocess
import sys
from pathlib import Path

from check_no_orphan_todos import UnreadableFileError, tracked_files

# Directories (ending in /) and files whose print() is the program's output.
ENTRY_POINTS = (
    "examples/",
    "scripts/",
    "src/nthlayer_generate/cli/",
    "src/nthlayer_generate/config/cli.py",
    "src/nthlayer_generate/demo.py",
    "src/nthlayer_generate/providers/cli.py",
)
# Library modules that print a command's progress or report. A new one is a
# decision: return the text to the command instead if you can.
COMMAND_OUTPUT = (
    "src/nthlayer_generate/generators/alerts.py",
    "src/nthlayer_generate/orchestration/engine.py",
    "src/nthlayer_generate/orchestration/handlers.py",
    "src/nthlayer_generate/specs/custom_templates.py",
    "src/nthlayer_generate/specs/environment_alerts.py",
    "src/nthlayer_generate/specs/environment_detection.py",
    "src/nthlayer_generate/specs/environment_gates.py",
    "src/nthlayer_generate/validation/promql.py",
)
WRITERS = ("print", "sys.stdout.write", "sys.stderr.write")


def _is_entry_point(rel: str) -> bool:
    return any(rel == e or (e.endswith("/") and rel.startswith(e)) for e in ENTRY_POINTS)


def print_calls(source: bytes) -> list[tuple[int, str]]:
    """Each call of one of WRITERS in a Python source: its line, and its name."""
    return sorted(
        (node.lineno, name)
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call) and (name := ast.unparse(node.func)) in WRITERS
    )


def _calls(root: Path, rel: str) -> list[tuple[int, str]]:
    path = root / rel
    if not path.exists():
        return []
    try:
        return print_calls(path.read_bytes())  # bytes: Python reads the encoding line
    except (OSError, ValueError, SyntaxError, RecursionError) as error:  # ValueError: a NUL
        raise UnreadableFileError(rel, error) from error


def violations(root: Path, paths: list[str]) -> list[str]:
    """One message for each call reported, then for each stale COMMAND_OUTPUT entry."""
    found = []
    printing = set()
    for rel in paths:
        if not rel.endswith(".py") or rel.startswith("tests/") or _is_entry_point(rel):
            continue
        calls = _calls(root, rel)
        if calls and rel in COMMAND_OUTPUT:
            printing.add(rel)
            continue
        found += [
            f"ERROR: Unstructured logging at {rel}:{line}\n"
            f"  Found: {name}()\n"
            "  Fix: use structlog, or return the text for the command to print.\n"
            "       See docs/golden-principles.md#3-structured-logging-only"
            for line, name in calls
        ]
    found += [
        f"ERROR: {rel} is in COMMAND_OUTPUT and prints nothing\n"
        "  Fix: remove it from scripts/lint/check_no_unstructured_logging.py"
        for rel in COMMAND_OUTPUT
        if rel in paths and rel not in printing and (root / rel).exists()
    ]
    return found


def main(argv: list[str]) -> int:
    # A path that is not UTF-8 is printed escaped, not refused.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="backslashreplace")
    root = Path(argv[1] if len(argv) > 1 else ".")
    try:
        found = violations(root, tracked_files(root))
    except UnreadableFileError as error:
        print(f"ERROR: could not check {error}")
        return 2
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"ERROR: could not list the files git tracks in {root}: {error}")
        return 2
    for message in found:
        print(f"{message}\n")
    if found:
        print(f"Found {len(found)} unstructured logging violation(s).")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
