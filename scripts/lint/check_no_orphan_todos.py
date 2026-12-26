"""Golden Principle #6: every TODO comment references a Beads issue.

A marker (TODO, FIXME, HACK or XXX, as a whole word) in a comment must be
followed by a bead reference in parentheses: ``TODO(opensrm-xxxx)`` or
``TODO(bd-xxxx)`` (CLAUDE.md hard rule 6, opensrm-o7tn).

Only comments count, as the rule says. Python comments are read with
``tokenize``, so a marker inside a string literal (a placeholder that a
generator writes into its output, say) is not a comment. YAML, TOML and
shell comments start at a ``#`` at the start of the line or after
whitespace. That reading is a heuristic with two known gaps: a `` #`` inside
a quoted value or a YAML block scalar is read as a comment (a false
positive), and a comment right after a non-space character (``a=1;# x``) is
missed. Prose in Markdown is not scanned: a sentence about TODOs is not
a TODO. The files are the ones git tracks, so nothing generated or ignored
is read.

Usage: check_no_orphan_todos.py [REPO_ROOT]. Exit 1 when any marker is
untagged; 2 when the check could not run: the files could not be listed, or
a tracked file could not be read as UTF-8 or, for Python, tokenized. A
tracked file deleted from the working tree is skipped: there is nothing in
it to check.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import tokenize
from pathlib import Path

MARKERS = ("TODO", "FIXME", "HACK", "XXX")
BEAD_PREFIXES = ("opensrm-", "bd-")
HASH_COMMENT_SUFFIXES = (".yaml", ".yml", ".toml", ".sh")
SUFFIXES = (".py", *HASH_COMMENT_SUFFIXES)


def _is_word_char(char: str) -> bool:
    return char.isalnum() or char == "_"


def _names_a_bead(rest: str) -> bool:
    """True when ``rest`` starts with ``(<prefix><id>)``: a bead prefix and a
    non-empty id of letters, digits and dots, as in ``(opensrm-ab12)`` or a
    child bead's ``(opensrm-ab12.3)``."""
    if not rest.startswith("(") or ")" not in rest:
        return False
    reference = rest[1 : rest.index(")")]
    for prefix in BEAD_PREFIXES:
        if not reference.startswith(prefix):
            continue
        bead_id = reference[len(prefix) :]
        if bead_id and all(c.isalnum() or c == "." for c in bead_id):
            return True
    return False


def untagged_markers(comment: str) -> list[str]:
    """The markers in ``comment`` with no bead reference right after them."""
    found = []
    for marker in MARKERS:
        start = comment.find(marker)
        while start != -1:
            end = start + len(marker)
            before = comment[start - 1] if start else ""
            after = comment[end] if end < len(comment) else ""
            if not _is_word_char(before) and not _is_word_char(after):
                if not _names_a_bead(comment[end:]):
                    found.append(marker)
            start = comment.find(marker, end)
    return found


def python_comments(source: str) -> list[tuple[int, str]]:
    """Each comment in a Python source, with its line number."""
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    return [(tok.start[0], tok.string) for tok in tokens if tok.type == tokenize.COMMENT]


def hash_comments(source: str) -> list[tuple[int, str]]:
    """Each ``#`` comment in a YAML, TOML or shell file: from a ``#`` at the
    start of a line or after whitespace to the end of the line."""
    comments = []
    for number, line in enumerate(source.splitlines(), start=1):
        for index, char in enumerate(line):
            if char == "#" and (index == 0 or line[index - 1].isspace()):
                comments.append((number, line[index:]))
                break
    return comments


class UnreadableFileError(Exception):
    """A tracked file the check could not read or tokenize."""

    def __init__(self, rel: str, error: Exception) -> None:
        super().__init__(f"{rel}: {error}")
        self.rel = rel


def _comments(root: Path, rel: str) -> list[tuple[int, str]]:
    """The comments in one tracked file; none when it was deleted."""
    path = root / rel
    if not path.exists():
        return []
    try:
        source = path.read_text(encoding="utf-8")
        return python_comments(source) if rel.endswith(".py") else hash_comments(source)
    except (OSError, UnicodeDecodeError, SyntaxError, tokenize.TokenError) as error:
        raise UnreadableFileError(rel, error) from error


def violations(root: Path, paths: list[str]) -> list[tuple[str, int, str]]:
    """``(path, line, comment)`` for each comment holding an untagged marker.

    Raises UnreadableFileError for a file it cannot read or tokenize.
    """
    found = []
    for rel in paths:
        comments = _comments(root, rel)
        for line, comment in comments:
            if untagged_markers(comment):
                found.append((rel, line, comment.strip()))
    return found


def tracked_files(root: Path) -> list[str]:
    listed = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"],
        capture_output=True,
        check=True,
    )
    # Paths are bytes; decode them as the OS does, so a name that is not
    # UTF-8 still opens.
    paths = (os.fsdecode(p) for p in listed.stdout.split(b"\0") if p)
    return sorted(p for p in paths if p.endswith(SUFFIXES))


def main(argv: list[str]) -> int:
    # A path that is not UTF-8 is printed escaped, not refused.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="backslashreplace")
    root = Path(argv[1] if len(argv) > 1 else ".")
    try:
        paths = tracked_files(root)
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"ERROR: could not list the files git tracks in {root}: {error}")
        return 2
    try:
        found = violations(root, paths)
    except UnreadableFileError as error:
        print(f"ERROR: could not check {error}")
        return 2
    for rel, line, comment in found:
        print(f"ERROR: Orphaned TODO at {rel}:{line}")
        print(f"  Found: {comment}")
        print("  Fix: add a bead reference, # TODO(opensrm-xxxx): description,")
        print("       or remove the TODO. See docs/golden-principles.md#6-no-orphaned-todos")
        print("")
    if found:
        print(f"Found {len(found)} orphaned TODO(s) without a bead reference.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
