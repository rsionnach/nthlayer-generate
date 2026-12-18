"""What a directory scan says about files it could not classify (opensrm-3435).

nthlayer-common's ``classify_manifest_file`` answers UNREADABLE when it cannot
tell whether a file is a manifest: the file cannot be read, or it does not
decode or parse while its raw text names an OpenSRM format. A scan must not
skip those without a word (Rob's ruling, opensrm-chd5), and one line for all
of them is easier to act on than one per file.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path


def could_not_tell_line(paths: Sequence[Path]) -> str | None:
    """The one line reporting every file a scan could not classify, or None."""
    if not paths:
        return None
    noun = "file" if len(paths) == 1 else "files"
    names = ", ".join(str(p) for p in paths)
    return (
        f"could not tell: {len(paths)} {noun} (unreadable, or YAML that does not decode or "
        f"parse though it names an OpenSRM format; fix it, or name a manifest "
        f"<service>.reliability.yaml to see its own load error): {names}"
    )
