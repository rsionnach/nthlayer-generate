"""``--ref-root``, the load root for v2 ``$ref`` paths (AUTHORING 4.3).

One definition for every command that loads a manifest (opensrm-vuxm,
opensrm-8znm).
"""

from __future__ import annotations

import argparse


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
        help="Directory every v2 $ref must stay inside (default: the manifest's directory)",
    )
