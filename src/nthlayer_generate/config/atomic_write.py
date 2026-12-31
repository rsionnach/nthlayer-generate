"""Write a file whole or not at all."""

from __future__ import annotations

import contextlib
import errno
import os
import stat
import tempfile
from pathlib import Path


def replace_file(path: Path, text: str, *, private: bool = False) -> int:
    """Write ``text`` to ``path`` whole or not at all (opensrm-qc4c).

    Opening the file for writing truncated it first, so a write that failed
    part-way (a full disk) left it cut short. The text goes to a temporary
    file beside the target, which then replaces it in one rename. A symlink
    is followed, so the link stays and its target is replaced. A read-only
    file is refused as an in-place write was: the rename would succeed where
    the write did not. The file keeps its mode, and its owner and group where
    the system allows it; a new one gets the umask's mode.

    A ``private`` file is readable by its owner alone, new or not, from before
    the text is in it. If its owner cannot be kept, the write
    is refused, as they could no longer read it.

    Returns the mode the file has. Where the filesystem keeps no modes (vfat)
    that may not be 0600 for a private file: its caller checks, and says so.

    Every failure is an OSError naming ``path``, which the callers' handlers
    report: a symlink loop makes ``resolve()`` raise RuntimeError, and a
    failure of the temporary file would otherwise name that file. One is a
    ``path`` that is itself a mount point, as a single file mounted into a
    container is: it cannot be replaced (EBUSY), and the error says what to do.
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
    before = target.stat() if target.exists() else None
    if before is not None:
        mode = stat.S_IMODE(before.st_mode)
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
            if private and hasattr(os, "fchmod"):
                # A filesystem may give a new file a mode of its own and still
                # take this one (ZFS with aclinherit=passthrough). One that
                # refuses is the caller's to report.
                with contextlib.suppress(OSError):
                    os.fchmod(f.fileno(), 0o600)
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
            # Through the open file, never by name: where another user can write
            # to the directory, a link put in the temporary file's place would
            # give them whatever file it points to. The mode first: once given
            # away, the file may no longer be ours to change.
            if not private and hasattr(os, "fchmod"):  # not on Windows before 3.13
                os.fchmod(f.fileno(), mode)
            if before is not None:
                _keep_owner(f.fileno(), before, required=private)
            made = stat.S_IMODE(os.fstat(f.fileno()).st_mode)
        os.replace(tmp_name, target)
    except BaseException as e:
        with contextlib.suppress(OSError):  # ``e`` is the one to report
            os.unlink(tmp_name)
        if isinstance(e, OSError):  # it names the temporary file, or none
            why = e.strerror
            if e.errno == errno.EBUSY:
                why = f"{why} (if it is mounted by itself, mount its directory instead)"
            raise type(e)(e.errno, why, str(path)) from e
        raise
    return made


def _keep_owner(fd: int, before: os.stat_result, *, required: bool) -> None:
    """Give the open temporary file the owner and group the target had.

    It belongs to whoever runs the command: to root, say, in a container that
    has a user's ``~/.nthlayer`` mounted (opensrm-gf7sq). An owner that cannot
    be given is an error only if ``required``; a group never is.
    """
    made = os.fstat(fd)
    if made.st_gid != before.st_gid:
        with contextlib.suppress(OSError):
            os.fchown(fd, -1, before.st_gid)
    if made.st_uid != before.st_uid:
        try:
            os.fchown(fd, before.st_uid, -1)
        except OSError as e:
            if required:
                raise type(e)(e.errno, f"{e.strerror} (keeping its owner)") from e
