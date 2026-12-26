"""``--ref-root``, the load root for v2 ``$ref`` paths (AUTHORING 4.3).

One definition for every command that loads a manifest (opensrm-vuxm,
opensrm-8znm).
"""

from __future__ import annotations

import argparse
import os


def _ref_root(value: str) -> str:
    """A blank value (an unset variable in a script) is refused, not read as
    the current directory or as the default (opensrm-vuxm)."""
    if not value.strip():
        raise argparse.ArgumentTypeError("--ref-root needs a directory")
    return value


def add_ref_root_argument(parser: argparse.ArgumentParser) -> None:
    """Add ``--ref-root DIR`` to a command that loads a manifest."""
    parser.add_argument(
        "--ref-root",
        type=_ref_root,
        metavar="DIR",
        help="Load root: a v2 manifest inside DIR may $ref any file inside DIR "
        "(default: the manifest's directory)",
    )


def require_ref_root_directory(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Refuse a root that is not a directory. No manifest is inside it, and a
    directory scan loads what is outside the root by the default rule, so a
    typo would look like the option not working. Checked after parsing, which
    reads no files."""
    root = getattr(args, "ref_root", None)
    if root is not None and not os.path.isdir(root):
        parser.error(f"argument --ref-root: not a directory: {root}")
