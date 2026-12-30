"""scripts/lint/check-no-unstructured-logging.sh enforces golden principle 3
(opensrm-60xj): a library module logs with structlog, and only the modules that
write a command's own output call ``print()``. Also here: which files the
exception check reads, which had the same fault, and every lint on this
repository.
"""

from __future__ import annotations

import importlib
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "lint" / "check-no-unstructured-logging.sh"
LIBRARY = "src/nthlayer_generate/dashboards/builder_sdk.py"
PRINTS_OUTPUT = "src/nthlayer_generate/orchestration/engine.py"


@pytest.fixture(autouse=True)
def _own_repository(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(name, raising=False)


def _run(root: Path, files: dict[str, str | bytes]) -> tuple[int, list[str]]:
    """The script's exit code and its ERROR lines, on a repository of *files*."""
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode() if isinstance(text, str) else text)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
    return _check(root)


def _check(root: Path) -> tuple[int, list[str]]:
    ran = subprocess.run(["bash", str(SCRIPT), str(root)], capture_output=True, text=True)
    assert ran.stderr == ""
    return ran.returncode, [line for line in ran.stdout.splitlines() if line.startswith("ERROR")]


@pytest.mark.parametrize(
    "call", ["print('x')", "print()", "sys.stdout.write('x')", "sys.stderr.write('x')"]
)
def test_a_library_module_that_prints_is_reported(tmp_path: Path, call: str) -> None:
    source = f"import sys\n\n\ndef f() -> None:\n    if sys.argv:\n        {call}\n    {call}\n"
    assert _run(tmp_path, {LIBRARY: source}) == (
        1,
        [
            f"ERROR: Unstructured logging at {LIBRARY}:6",
            f"ERROR: Unstructured logging at {LIBRARY}:7",
        ],
    )


def test_what_only_looks_like_a_print_is_not_reported(tmp_path: Path) -> None:
    source = (
        '"""Example:\n\nprint(result)\n"""\n'
        "# print('x')\n"
        "import sys\n"
        "console.print('x')\n"
        "pprint('x')\n"
        "text = 'print(1)'\n"
        "handler = sys.stdout\n"
    )
    assert _run(tmp_path, {LIBRARY: source}) == (0, [])


@pytest.mark.parametrize(
    "rel",
    [
        "src/nthlayer_generate/cli/slo.py",
        "src/nthlayer_generate/config/cli.py",
        "src/nthlayer_generate/demo.py",
        "src/nthlayer_generate/providers/cli.py",
        "scripts/lint/tool.py",
        "examples/mock.py",
        "tests/test_x.py",
        PRINTS_OUTPUT,
    ],
)
def test_a_module_that_writes_a_commands_output_may_print(tmp_path: Path, rel: str) -> None:
    assert _run(tmp_path, {rel: "print('x')\n"}) == (0, [])


@pytest.mark.parametrize(
    "rel",
    [
        "src/nthlayer_generate/slos/cli.py",
        "src/nthlayer_generate/demo.py.py",
        "src/nthlayer_generate/scripts/x.py",
        "src/nthlayer_generate/testing.py",
    ],
)
def test_a_name_like_an_exempt_one_is_not_exempt(tmp_path: Path, rel: str) -> None:
    assert _run(tmp_path, {rel: "print('x')\n"}) == (
        1,
        [f"ERROR: Unstructured logging at {rel}:1"],
    )


def test_an_exempt_module_that_no_longer_prints_is_reported(tmp_path: Path) -> None:
    assert _run(tmp_path, {PRINTS_OUTPUT: "x = 1\n", LIBRARY: "print('x')\n"}) == (
        1,
        [
            f"ERROR: Unstructured logging at {LIBRARY}:1",
            f"ERROR: {PRINTS_OUTPUT} is in COMMAND_OUTPUT and prints nothing",
        ],
    )


@pytest.mark.parametrize("source", [b"print('x'\n", b"x = '\xe9'\n", b"x = 1\x00\n"])
def test_a_file_that_cannot_be_parsed_exits_2(tmp_path: Path, source: bytes) -> None:
    code, errors = _run(tmp_path, {LIBRARY: source})
    assert code == 2
    assert [error.partition(".py: ")[0] for error in errors] == [
        f"ERROR: could not check {LIBRARY.removesuffix('.py')}"
    ]


def test_a_file_nested_too_deeply_to_read_exits_2(tmp_path: Path) -> None:
    code, errors = _run(tmp_path, {LIBRARY: "a" + ".b" * 100_000 + "()\n"})
    assert code == 2
    assert [error.partition(".py: ")[0] for error in errors] == [
        f"ERROR: could not check {LIBRARY.removesuffix('.py')}"
    ]


@pytest.mark.parametrize(
    "source",
    [b"\xef\xbb\xbfprint('x')\n", b"# coding: latin-1\nx = '\xe9'; print('x')\n"],
    ids=["byte-order-mark", "encoding-line"],
)
def test_a_file_is_read_in_the_encoding_python_reads_it_in(tmp_path: Path, source: bytes) -> None:
    line = source.count(b"\n")
    assert _run(tmp_path, {LIBRARY: source}) == (
        1,
        [f"ERROR: Unstructured logging at {LIBRARY}:{line}"],
    )


def test_a_tracked_file_deleted_from_the_tree_is_skipped(tmp_path: Path) -> None:
    files = {LIBRARY: "print('x')\n", PRINTS_OUTPUT: "print('x')\n"}
    assert _run(tmp_path, files)[0] == 1
    for rel in files:
        (tmp_path / rel).unlink()
    assert _check(tmp_path) == (0, [])


def test_a_tracked_file_that_cannot_be_opened_exits_2(tmp_path: Path) -> None:
    linked = tmp_path / "src" / "linked.py"
    linked.parent.mkdir()
    linked.symlink_to(tmp_path, target_is_directory=True)  # reading it is an OSError
    code, errors = _run(tmp_path, {})
    assert code == 2
    assert errors[0].startswith("ERROR: could not check src/linked.py: ")


def test_a_file_whose_name_is_not_utf8_is_reported(tmp_path: Path) -> None:
    with open(os.fsencode(tmp_path) + b"/caf\xe9.py", "wb") as f:
        f.write(b"print('x')\n")
    assert _run(tmp_path, {}) == (1, ["ERROR: Unstructured logging at caf\\udce9.py:1"])


def test_the_report_from_the_current_directory(tmp_path: Path) -> None:
    assert _run(tmp_path, {LIBRARY: "print('x')\nprint('y')\n"})[0] == 1
    ran = subprocess.run(["bash", str(SCRIPT)], cwd=tmp_path, capture_output=True, text=True)
    advice = (
        "  Found: print()\n"
        "  Fix: use structlog, or return the text for the command to print.\n"
        "       See docs/golden-principles.md#3-structured-logging-only\n"
        "\n"
    )
    assert (ran.returncode, ran.stdout) == (
        1,
        f"ERROR: Unstructured logging at {LIBRARY}:1\n{advice}"
        f"ERROR: Unstructured logging at {LIBRARY}:2\n{advice}"
        "Found 2 unstructured logging violation(s).\n",
    )


def test_a_root_git_cannot_list_exits_2(tmp_path: Path) -> None:
    code, errors = _check(tmp_path / "absent")
    assert code == 2
    assert errors[0].startswith(
        f"ERROR: could not list the files git tracks in {tmp_path / 'absent'}: Command '['git'"
    )


def test_every_module_the_check_names_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    """A renamed or removed module would leave its entry behind."""
    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    check = importlib.import_module("check_no_unstructured_logging")
    names = [*check.ENTRY_POINTS, *check.COMMAND_OUTPUT]
    assert PRINTS_OUTPUT in names
    assert [name for name in names if not (ROOT / name).exists()] == []


def test_this_repository_passes_every_lint() -> None:
    ran = subprocess.run(
        ["bash", str(SCRIPT.with_name("run-all.sh"))], cwd=ROOT, capture_output=True, text=True
    )
    assert (ran.returncode, ran.stdout) == (0, "")


SWALLOWS = "try:\n    f()\nexcept OSError:\n    pass\n"


def _exception_check(root: str, **kwargs: Any) -> tuple[int, list[str]]:
    ran = subprocess.run(
        ["bash", str(SCRIPT.with_name("check-exception-handling.sh")), root],
        capture_output=True,
        text=True,
        **kwargs,
    )
    return ran.returncode, [line for line in ran.stdout.splitlines() if "WARNING" in line]


def test_the_exception_check_reads_the_modules_git_tracks(tmp_path: Path) -> None:
    """pytest's own directory has "test" in its path, as a checkout's may."""
    _run(tmp_path, {LIBRARY: SWALLOWS, "caf\xe9.py": SWALLOWS, "tests/test_x.py": SWALLOWS})
    for rel in (".venv312/made.py", "build/made.py"):  # not added
        (tmp_path / rel).parent.mkdir()
        (tmp_path / rel).write_text(SWALLOWS, encoding="utf-8")
    assert _exception_check(str(tmp_path)) == (
        1,
        [
            "WARNING: Silently swallowed exception at caf\xe9.py:3",
            f"WARNING: Silently swallowed exception at {LIBRARY}:3",
        ],
    )


def test_the_exception_check_reads_the_directory_it_is_given(tmp_path: Path) -> None:
    """Not one of that name in CDPATH."""
    _run(tmp_path / "here" / "repo", {LIBRARY: SWALLOWS})
    _run(tmp_path / "elsewhere" / "repo", {LIBRARY: "x = 1\n"})
    env = {**os.environ, "CDPATH": str(tmp_path / "elsewhere")}
    assert _exception_check("repo", cwd=tmp_path / "here", env=env)[0] == 1


def test_the_exception_check_exits_2_where_git_lists_nothing(tmp_path: Path) -> None:
    env = {**os.environ, "GIT_CEILING_DIRECTORIES": str(tmp_path.parent)}
    assert _exception_check(str(tmp_path), env=env) == (2, [])
    assert _exception_check(str(tmp_path / "absent")) == (2, [])
