"""How this package loads a manifest: common's loader, with errors that name
the option to use (opensrm-monp). Import load_manifest from here, not from
common."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from nthlayer_common import manifest as common
from nthlayer_common.manifest import ManifestLoadError, ReliabilityManifest

# common's words for a $ref outside the load root (parser/_refs.py).
_OUTSIDE_ROOT = "resolves outside"


def load_manifest(
    file_path: str | Path, *, ref_root: str | Path | None = None, **options: Any
) -> ReliabilityManifest:
    """``nthlayer_common.manifest.load_manifest``, except that a refusal the
    load root causes names ``--ref-root``. common knows only its own
    ``ref_root`` parameter, so a user was not told the option exists.

    A file that cannot be read is a ManifestLoadError too, so a command that
    reports load errors reports it. FileNotFoundError is left for the commands
    that word it themselves."""
    path = Path(file_path)
    # common makes the same check, but its ValueError names the parameter.
    if ref_root is not None and not path.parent.resolve().is_relative_to(Path(ref_root).resolve()):
        raise ManifestLoadError(f"--ref-root {ref_root} does not hold the manifest {file_path}")
    try:
        return common.load_manifest(file_path, ref_root=ref_root, **options)
    except FileNotFoundError:
        raise
    except (OSError, UnicodeDecodeError) as e:
        raise ManifestLoadError(f"Cannot read {file_path} or a file it refers to: {e}") from e
    except ManifestLoadError as e:
        if _OUTSIDE_ROOT not in str(e):
            raise
        raise ManifestLoadError(
            f"{e}; pass --ref-root a directory that holds both the manifest and that file"
        ) from e
