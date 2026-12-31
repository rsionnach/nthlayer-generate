"""replace_file writes a file whole or not at all (opensrm-qc4c, opensrm-gf7sq)."""

from __future__ import annotations

import errno
import os
import stat
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from structlog.testing import capture_logs

from nthlayer_generate.config.atomic_write import replace_file
from nthlayer_generate.config.integrations import IntegrationConfig
from nthlayer_generate.config.loader import ConfigLoader


@pytest.fixture(params=[0o000, 0o027], ids=["umask-000", "umask-027"])
def umask(request: pytest.FixtureRequest) -> Iterator[int]:
    before = os.umask(request.param)
    yield request.param
    os.umask(before)


def test_a_new_file_takes_the_umask_and_leaves_it_alone(tmp_path: Path, umask: int) -> None:
    assert replace_file(tmp_path / "f.yaml", "a: 1\n") == 0o666 & ~umask
    assert stat.S_IMODE((tmp_path / "f.yaml").stat().st_mode) == 0o666 & ~umask
    after = os.umask(umask)
    assert after == umask


def test_the_text_is_on_disk_before_the_file_is_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "f.yaml"
    path.write_text("old\n", encoding="utf-8")
    steps = []

    def fsync(fd: int) -> None:
        (beside,) = tmp_path.glob(".f.yaml.*.tmp")
        steps.append((beside.read_text(encoding="utf-8"), path.read_text(encoding="utf-8")))

    monkeypatch.setattr("os.fsync", fsync)
    replace_file(path, "new\n")
    assert steps == [("new\n", "old\n")]
    assert path.read_text(encoding="utf-8") == "new\n"


def test_a_directory_that_takes_no_file_is_reported_by_the_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def denied(*args: object, **kwargs: object) -> None:
        raise PermissionError(errno.EACCES, "Permission denied", ".f.yaml.x.tmp")

    monkeypatch.setattr("tempfile.mkstemp", denied)
    path = tmp_path / "f.yaml"
    with pytest.raises(PermissionError) as raised:
        replace_file(path, "new\n")
    assert str(raised.value) == (
        f"[Errno {errno.EACCES}] Permission denied (writing beside it): '{path}'"
    )


# EBUSY: what rename(2) answers when the target is a mount point.
@pytest.mark.parametrize(
    ("step", "code", "advice"),
    [
        ("os.fsync", errno.ENOSPC, ""),
        ("os.fchmod", errno.EPERM, ""),
        (
            "os.replace",
            errno.EBUSY,
            " (if it is mounted by itself, mount its directory instead)",
        ),
    ],
)
def test_a_step_that_fails_is_reported_by_the_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step: str, code: int, advice: str
) -> None:
    def failed(*args: object, **kwargs: object) -> None:
        raise OSError(code, os.strerror(code), ".f.yaml.x.tmp", None, "f.yaml")

    path = tmp_path / "f.yaml"
    path.write_text("old\n", encoding="utf-8")
    monkeypatch.setattr(step, failed)
    with pytest.raises(OSError) as raised:
        replace_file(path, "new\n")
    assert type(raised.value) is type(OSError(code, ""))
    assert str(raised.value) == f"[Errno {code}] {os.strerror(code)}{advice}: '{path}'"
    assert path.read_text(encoding="utf-8") == "old\n"
    assert list(tmp_path.glob("*f.yaml*")) == [path]


class _Owned:
    """``path`` belongs to another user and group; ``refused`` ids cannot be given."""

    def __init__(self, path: Path, monkeypatch: pytest.MonkeyPatch, *refused: str) -> None:
        self.owner = {"uid": os.getuid() + 1, "gid": os.getgid() + 1}
        self.refused = refused
        self.given: dict[str, int] = {}
        self.path = path
        self._stat, self._replace = os.stat, os.replace
        monkeypatch.setattr("os.stat", self.stat)
        monkeypatch.setattr("os.fchown", self.fchown)
        monkeypatch.setattr("os.replace", self.replace)

    def stat(self, path: object, **kwargs: bool) -> os.stat_result:
        found = self._stat(path, **kwargs)  # type: ignore[call-overload]
        if str(path) != str(self.path):
            return found
        fields = list(found)
        fields[stat.ST_UID], fields[stat.ST_GID] = self.owner["uid"], self.owner["gid"]
        return os.stat_result(fields)

    def fchown(self, fd: int, uid: int, gid: int) -> None:
        for name, value in {"uid": uid, "gid": gid}.items():
            if value == -1:  # chown(2): leave this one as it is
                continue
            if name in self.refused:
                raise PermissionError(errno.EPERM, "Operation not permitted")
            self.given[name] = value
            self.inode = os.fstat(fd).st_ino

    def replace(self, src: str, dst: str) -> None:
        self.at_replace = dict(self.given)
        self._replace(src, dst)


@pytest.mark.parametrize("private", [True, False])
def test_a_file_keeps_the_owner_and_group_it_had(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, private: bool
) -> None:
    path = tmp_path / "f.yaml"
    path.write_text("old\n", encoding="utf-8")
    owned = _Owned(path, monkeypatch)
    replace_file(path, "new\n", private=private)
    assert owned.at_replace == owned.owner
    assert path.read_text(encoding="utf-8") == "new\n"


def test_the_mode_is_set_before_the_file_is_given_away(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """chmod(2) needs the owner or CAP_FOWNER, which one who may chown can lack."""
    path = tmp_path / "f.yaml"
    path.write_text("old\n", encoding="utf-8")
    owned = _Owned(path, monkeypatch)
    fchmod = os.fchmod

    def chmod_of_ones_own(fd: int, mode: int) -> None:
        if "uid" in owned.given:
            raise PermissionError(errno.EPERM, "Operation not permitted")
        fchmod(fd, mode)

    monkeypatch.setattr("os.fchmod", chmod_of_ones_own)
    replace_file(path, "new\n")
    assert owned.at_replace == owned.owner
    assert path.read_text(encoding="utf-8") == "new\n"


def test_a_temporary_file_that_cannot_be_removed_does_not_hide_the_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(path: str) -> None:
        raise PermissionError(errno.EPERM, "Operation not permitted", path)

    def full(fd: int) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    path = tmp_path / "f.yaml"
    monkeypatch.setattr("os.unlink", refused)
    monkeypatch.setattr("os.fsync", full)
    with pytest.raises(OSError) as raised:
        replace_file(path, "new\n")
    assert str(raised.value) == f"[Errno {errno.ENOSPC}] No space left on device: '{path}'"


def test_a_private_file_its_owner_would_lose_is_not_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "f.yaml"
    path.write_text("old\n", encoding="utf-8")
    _Owned(path, monkeypatch, "uid", "gid")
    with pytest.raises(PermissionError) as raised:
        replace_file(path, "new\n", private=True)
    assert str(raised.value) == (
        f"[Errno {errno.EPERM}] Operation not permitted (keeping its owner): '{path}'"
    )
    assert path.read_text(encoding="utf-8") == "old\n"
    assert list(tmp_path.glob("*f.yaml*")) == [path]


@pytest.mark.parametrize(
    ("private", "refused", "kept"),
    [(True, ["gid"], ["uid"]), (False, ["uid"], ["gid"]), (False, ["uid", "gid"], [])],
    ids=["private-group", "shared-owner", "shared-both"],
)
def test_a_file_its_readers_keep_is_replaced_all_the_same(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    private: bool,
    refused: list[str],
    kept: list[str],
) -> None:
    """Only the owner reads a private file, so its group is nothing to refuse for."""
    path = tmp_path / "f.yaml"
    path.write_text("old\n", encoding="utf-8")
    owned = _Owned(path, monkeypatch, *refused)
    replace_file(path, "new\n", private=private)
    assert owned.at_replace == {name: owned.owner[name] for name in kept}
    assert path.read_text(encoding="utf-8") == "new\n"


def test_a_link_put_in_the_temporary_files_place_changes_no_other_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Root saving where another user can write: the link must not win them a file."""
    path, other = tmp_path / "f.yaml", tmp_path / "other"
    for file, mode in ((path, 0o666), (other, 0o600)):
        file.write_text("old\n", encoding="utf-8")
        file.chmod(mode)

    def swap(fd: int) -> None:
        (beside,) = tmp_path.glob(".f.yaml.*.tmp")
        beside.unlink()
        beside.symlink_to(other)

    owned = _Owned(path, monkeypatch)
    monkeypatch.setattr("os.fsync", swap)
    replace_file(path, "new\n")
    assert owned.given == owned.owner
    assert owned.inode != other.stat().st_ino
    assert stat.S_IMODE(other.stat().st_mode) == 0o600
    assert other.read_text(encoding="utf-8") == "old\n"


@pytest.mark.parametrize("private", [False, True])
def test_a_save_needs_no_fchmod(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, private: bool
) -> None:
    monkeypatch.delattr("os.fchmod")  # as on Windows before Python 3.13
    replace_file(tmp_path / "f.yaml", "new\n", private=private)
    assert (tmp_path / "f.yaml").read_text(encoding="utf-8") == "new\n"


def test_the_mode_returned_is_the_written_files_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not that of a link put in the temporary file's place, nor the mode asked for."""
    other = tmp_path / "other"
    other.write_text("", encoding="utf-8")
    other.chmod(0o604)

    def swap(fd: int) -> None:
        (beside,) = tmp_path.glob(".f.yaml.*.tmp")
        beside.unlink()
        beside.symlink_to(other)

    monkeypatch.setattr("os.fsync", swap)
    assert replace_file(tmp_path / "f.yaml", "new\n", private=True) == 0o600


def test_a_kept_mode_is_the_one_returned(tmp_path: Path) -> None:
    path = tmp_path / "f.yaml"
    path.write_text("old\n", encoding="utf-8")
    path.chmod(0o640)
    assert replace_file(path, "new\n") == 0o640
    assert stat.S_IMODE(path.stat().st_mode) == 0o640


# None: the filesystem takes the mode. ZFS does, though aclinherit=passthrough
# gives a new file the mode of the ACL entries it inherits (zfsprops(7)).
@pytest.mark.parametrize("refusal", [None, errno.EPERM, errno.EOPNOTSUPP])
def test_a_private_file_the_filesystem_gives_a_wider_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refusal: int | None
) -> None:
    """It is made private before the text is in it, or the mode it kept is returned."""
    mkstemp = tempfile.mkstemp
    fchmod = os.fchmod
    sizes = []

    def wider(*args: Any, **kwargs: Any) -> tuple[int, str]:
        fd, name = mkstemp(*args, **kwargs)
        os.chmod(name, 0o644)
        return fd, name

    def chmod(fd: int, mode: int) -> None:
        sizes.append(os.fstat(fd).st_size)
        if refusal is not None:
            raise OSError(refusal, os.strerror(refusal))
        fchmod(fd, mode)

    monkeypatch.setattr("tempfile.mkstemp", wider)
    monkeypatch.setattr("os.fchmod", chmod)
    path = tmp_path / "f.yaml"
    mode = 0o600 if refusal is None else 0o644
    assert replace_file(path, "new\n", private=True) == mode
    assert stat.S_IMODE(path.stat().st_mode) == mode
    assert path.read_text(encoding="utf-8") == "new\n"
    assert sizes == [0]


def test_ones_own_file_is_given_to_nobody(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "f.yaml"
    path.write_text("old\n", encoding="utf-8")
    owned = _Owned(path, monkeypatch, "uid", "gid")
    owned.owner = {"uid": os.getuid(), "gid": path.parent.stat().st_gid}
    replace_file(path, "new\n", private=True)
    assert owned.at_replace == {}


def test_an_interrupted_write_leaves_no_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupted(*args: object, **kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("os.fsync", interrupted)
    with pytest.raises(KeyboardInterrupt):
        replace_file(tmp_path / "f.yaml", "new\n")
    assert list(tmp_path.glob("*f.yaml*")) == []


def test_a_read_only_file_is_not_replaced(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "f.yaml"
    path.write_text("old\n", encoding="utf-8")
    # what the kernel answers for a 0444 file, to anyone but root
    monkeypatch.setattr("os.access", lambda target, mode: mode != os.W_OK)
    with pytest.raises(PermissionError) as raised:
        replace_file(path, "new\n")
    assert str(raised.value) == f"[Errno {errno.EACCES}] Permission denied: '{path}'"
    assert path.read_text(encoding="utf-8") == "old\n"
    assert list(tmp_path.glob("*f.yaml*")) == [path]


@pytest.mark.parametrize("damaged", [False, True], ids=["no-file-yet", "unreadable-file"])
def test_a_save_logs_the_keys_it_could_not_keep(tmp_path: Path, damaged: bool) -> None:
    path = tmp_path / "config.yaml"
    if damaged:
        path.write_text("- a list\n", encoding="utf-8")
    with capture_logs() as logs:
        ConfigLoader(path).save(IntegrationConfig())
    not_kept = {
        "event": "config_keys_not_kept",
        "path": str(path),
        "error": f"{path} must hold a mapping, not a list",
        "log_level": "warning",
    }
    saved = {"event": "saved_config", "path": str(path), "log_level": "info"}
    assert logs == [not_kept, saved] if damaged else logs == [saved]
    assert path.read_text(encoding="utf-8").startswith("version: 1\nprometheus:\n")


def test_a_save_that_fails_is_not_logged_as_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*args: object, **kwargs: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr("os.fsync", full)
    with capture_logs() as logs, pytest.raises(OSError, match="No space left"):
        ConfigLoader(tmp_path / "config.yaml").save(IntegrationConfig())
    assert logs == []
