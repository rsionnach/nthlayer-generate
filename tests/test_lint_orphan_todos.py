"""scripts/lint/check-no-orphan-todos.sh enforces golden principle 6
(opensrm-o7tn): every TODO comment references a bead, ``TODO(opensrm-xxxx)``
or ``TODO(bd-xxxx)``, as CLAUDE.md hard rule 6 and docs/golden-principles.md
state it. Only comments count; prose and string literals are not TODOs.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LINT = ROOT / "scripts" / "lint"

_spec = importlib.util.spec_from_file_location(
    "check_no_orphan_todos", LINT / "check_no_orphan_todos.py"
)
assert _spec is not None and _spec.loader is not None
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)


@pytest.mark.parametrize(
    "comment",
    [
        "# TODO(opensrm-t13c): drop the srm/v1 case",
        "# TODO(bd-a1b2): description",
        "# FIXME(opensrm-ev8r) after the parser lands",
        "# HACK(bd-x9): until common releases",
        "# XXX(opensrm-8th0)",
        "# TODO(opensrm-6kqs.11): a child bead",
        "# PXXXXXX is a PagerDuty id placeholder",  # not a whole word
        "# TODOs rot when untracked",  # prose: not the marker word
        "# MY_TODO and TODO_LIST are identifiers",  # _ is a word character
    ],
)
def test_a_tagged_marker_or_no_marker_passes(comment: str) -> None:
    assert check.untagged_markers(comment) == []


@pytest.mark.parametrize(
    ("comment", "marker"),
    [
        ("# TODO: description", "TODO"),
        ("# FIXME later", "FIXME"),
        ("# HACK around the parser", "HACK"),
        ("# XXX broken", "XXX"),
        ("# TODO() nothing named", "TODO"),
        ("# TODO(opensrm-) no id", "TODO"),
        ("# TODO(PROJ-12) not a bead", "TODO"),
        ("# TODO (opensrm-ab12) space before the reference", "TODO"),
        ("# TODO(opensrm-a b) a space in the id", "TODO"),
        ("# TODO(opensrm-ab/12) a slash in the id", "TODO"),
        ("# TODO(opensrm-ab12 never closed", "TODO"),
        ("# TODO(opensrm-ab12", "TODO"),  # the reference must close
    ],
)
def test_an_untagged_marker_is_reported(comment: str, marker: str) -> None:
    assert check.untagged_markers(comment) == [marker]


def test_every_occurrence_of_a_marker_is_checked() -> None:
    """A tagged TODO earlier in the comment does not cover a later one."""
    assert check.untagged_markers("# TODO(opensrm-ab12) done, TODO: this one") == ["TODO"]


@pytest.mark.parametrize(
    ("comment", "marker"),
    [
        ("# TODO_LIST fine, but TODO: not this", "TODO"),
    ],
)
def test_an_identifier_does_not_hide_a_later_marker(comment: str, marker: str) -> None:
    assert check.untagged_markers(comment) == [marker]


def test_python_reads_comments_not_string_literals() -> None:
    source = (
        'lines.append("<!-- TODO: Add runbook link -->")\n'
        '"""A docstring that says TODO."""\n'
        "x = 1  # TODO: tag me\n"
    )
    assert check.python_comments(source) == [(3, "# TODO: tag me")]


def test_hash_comments_start_at_a_hash_after_whitespace() -> None:
    source = '# TODO: top\nkey: "a#TODO"\nother: x  # TODO: inline\n'
    assert check.hash_comments(source) == [(1, "# TODO: top"), (3, "# TODO: inline")]


def _repo(tmp_path: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    return tmp_path


def _run(root: Path) -> int:
    return subprocess.run(
        ["bash", str(LINT / "check-no-orphan-todos.sh"), str(root)], capture_output=True
    ).returncode


def test_the_script_fails_on_an_orphan_and_passes_once_tagged(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"pkg/mod.py": "x = 1  # TODO: tag me\n", "README.md": "TODO list\n"})
    assert _run(root) == 1
    (root / "pkg" / "mod.py").write_text("x = 1  # TODO(opensrm-ab12): tagged\n", encoding="utf-8")
    assert _run(root) == 0


@pytest.mark.parametrize("rel", ["ci.yml", "conf.yaml", "pyproject.toml", "run.sh"])
def test_a_hash_comment_orphan_fails_the_script(tmp_path: Path, rel: str) -> None:
    root = _repo(tmp_path, {rel: "# TODO: tag me\n"})
    assert _run(root) == 1


def test_a_tracked_file_deleted_from_the_tree_is_skipped(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"pkg/mod.py": "x = 1\n", "gone.py": "# TODO(opensrm-ab12): ok\n"})
    (root / "gone.py").unlink()
    assert _run(root) == 0


@pytest.mark.parametrize(
    ("rel", "content"),
    [
        ("latin1.py", "# caf\xe9\n".encode("latin-1")),
        ("latin1.yaml", "k: caf\xe9\n".encode("latin-1")),
        ("broken.py", b'x = """never closed\n'),
        ("dedent.py", b"if x:\n        y = 1\n    z = 2\n"),
    ],
)
def test_a_file_that_cannot_be_checked_exits_2(tmp_path: Path, rel: str, content: bytes) -> None:
    root = _repo(tmp_path, {"pkg/mod.py": "x = 1\n"})
    (root / rel).write_bytes(content)
    subprocess.run(["git", "-C", str(root), "add", rel], check=True)
    result = subprocess.run(
        ["bash", str(LINT / "check-no-orphan-todos.sh"), str(root)], capture_output=True
    )
    assert result.returncode == 2
    assert result.stderr == b""  # reported, not a traceback


def test_a_tracked_file_whose_name_is_not_utf8_is_checked(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"pkg/mod.py": "x = 1\n"})
    name = os.fsencode(str(root)) + b"/caf\xe9.py"
    with open(name, "wb") as handle:
        handle.write(b"# TODO: tag me\n")
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
    result = subprocess.run(
        ["bash", str(LINT / "check-no-orphan-todos.sh"), str(root)], capture_output=True
    )
    assert (result.returncode, result.stderr) == (1, b"")


def test_a_tracked_file_that_cannot_be_opened_exits_2(tmp_path: Path) -> None:
    """A tracked name that is a directory (here a symlink to one) raises an
    OSError on read: reported, exit 2."""
    root = _repo(tmp_path, {"pkg/mod.py": "x = 1\n"})
    (root / "linked.py").symlink_to(root / "pkg", target_is_directory=True)
    subprocess.run(["git", "-C", str(root), "add", "linked.py"], check=True)
    result = subprocess.run(
        ["bash", str(LINT / "check-no-orphan-todos.sh"), str(root)], capture_output=True
    )
    assert (result.returncode, result.stderr) == (2, b"")


def test_a_root_git_cannot_list_exits_2(tmp_path: Path) -> None:
    (tmp_path / "mod.py").write_text("# TODO: here\n", encoding="utf-8")
    assert _run(tmp_path) == 2


@pytest.mark.parametrize(("source", "code"), [("x = 1\n", 0), ("x = 1  # TODO: tag me\n", 1)])
def test_the_wrapper_checks_the_current_directory_by_default(
    tmp_path: Path, source: str, code: int
) -> None:
    root = _repo(tmp_path, {"pkg/mod.py": source})
    result = subprocess.run(
        ["bash", str(LINT / "check-no-orphan-todos.sh")], capture_output=True, cwd=root
    )
    assert result.returncode == code


def test_an_untracked_file_is_not_read(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"pkg/mod.py": "x = 1\n"})
    (root / "scratch.py").write_text("# TODO: untracked\n", encoding="utf-8")
    assert _run(root) == 0


def test_the_repository_has_no_orphaned_todos() -> None:
    assert check.violations(ROOT, check.tracked_files(ROOT)) == []
