"""Write a file whole or not at all."""

from __future__ import annotations

import contextlib
import errno
import os
import stat
import tempfile
from pathlib import Path


def replace_file(path: Path, text: str, *, private: bool = False) -> None:
    """Write ``text`` to ``path`` whole or not at all (opensrm-qc4c).

    Opening the file for writing truncated it first, so a write that failed
    part-way (a full disk) left it cut short. The text goes to a temporary
    file beside the target, which then replaces it in one rename. A symlink
    is followed, so the link stays and its target is replaced. The file keeps
    its mode; a new one gets the umask's. ``private`` leaves either readable by
    its owner alone, the mode the temporary file is created with. A read-only
    file is refused as an in-place write was: the rename would succeed where
    the write did not.

    Every failure is an OSError naming ``path``, which the callers' handlers
    report: a symlink loop makes ``resolve()`` raise RuntimeError, and a
    failure of the temporary file would otherwise name that file. One is a
    ``path`` that is itself a mount point, as a single file mounted into a
    container is: it cannot be replaced (EBUSY).
    """
    try:
        target = path.resolve()
    except RuntimeError:  # how 3.11 and 3.12 report a symlink loop
        raise OSError(errno.ELOOP, os.strerror(errno.ELOOP), str(path)) from None
    if path.is_symlink():
        # 3.13+ resolve() a loop without raising; stat() raises ELOOP on every
        # version. A dangling link is fine: its target is created.
        with contextlib.suppress(FileNotFoundError):
            os.stat(path)
    if target.exists():
        mode = stat.S_IMODE(target.stat().st_mode)
        if not os.access(target, os.W_OK):
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
    else:
        umask = os.umask(0)
        os.umask(umask)
        mode = 0o666 & ~umask
    try:
        fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    except OSError as e:
        raise type(e)(e.errno, f"{e.strerror} (writing beside it)", str(path)) from e
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if not private:
            os.chmod(tmp_name, mode)
        os.replace(tmp_name, target)
    except BaseException as e:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp_name)
        if isinstance(e, OSError):  # it names the temporary file, or none
            raise type(e)(e.errno, e.strerror, str(path)) from e
        raise
