"""What the directory scans share.

``split_manifests`` tells the manifests among the files a scan found from those
it could not classify (opensrm-m8q8); ``could_not_tell_line`` is what it says
about the latter (opensrm-3435); ``scan_ref_root`` is the load root it gives
each manifest (opensrm-8znm); ``unused_root_line`` is what it says of a root
that holds none of them (opensrm-e2rd).

nthlayer-common's ``classify_manifest_file`` answers UNREADABLE when it cannot
tell whether a file is a manifest: the file cannot be read, or it does not
decode or parse while its raw text names an OpenSRM format. A scan must not
skip those without a word (Rob's ruling, opensrm-chd5), and one line for all
of them is easier to act on than one per file.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path

from nthlayer_common.manifest import ManifestFileKind, classify_manifest_file


def split_manifests(paths: Iterable[Path]) -> tuple[list[Path], list[Path]]:
    """``(manifests, unclassified)``: the manifests among *paths*, and the files
    that could not be classified, each in the order given.

    Any other file is left out. So is a directory named like YAML, which is no
    file at all; one named like a manifest is a manifest by its name, and the
    caller reports its load error.
    """
    manifests: list[Path] = []
    unclassified: list[Path] = []
    for path in paths:
        kind = classify_manifest_file(path)
        if kind is ManifestFileKind.MANIFEST:
            manifests.append(path)
        elif kind is ManifestFileKind.UNREADABLE and not path.is_dir():
            unclassified.append(path)
    return manifests, unclassified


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


def scan_ref_root(path: Path, ref_root: str | Path | None) -> str | Path | None:
    """The ``--ref-root`` to load a scanned *path* with: *ref_root* when it holds
    the file, else None, the file's own directory.

    common refuses to load a file its root does not hold, whatever the format.
    That is right for a manifest the user named along with the root, but a scan
    finds files nobody named: the root widens what those inside it may
    ``$ref``, and the others load as they do without it (opensrm-8znm).
    """
    if not ref_root:
        return None
    # path.parent, resolved, as common's loader compares them.
    if path.parent.resolve().is_relative_to(Path(ref_root).resolve()):
        return ref_root
    return None


def unused_root_line(paths: Sequence[Path], ref_root: str | Path | None) -> str | None:
    """The line for a ``--ref-root`` that holds none of the scanned manifests,
    or None. For a scan that uses the root for nothing else: the option was
    accepted and changed nothing, which looks like it not working."""
    if not ref_root or not paths or any(scan_ref_root(p, ref_root) for p in paths):
        return None
    return f"--ref-root {ref_root} holds none of the manifests scanned, so it has no effect"
