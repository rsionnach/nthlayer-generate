"""replace_file writes a file whole or not at all (opensrm-qc4c, opensrm-gf7sq)."""

from __future__ import annotations

import errno
import os
import stat
from collections.abc import Iterator
from pathlib import Path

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
    replace_file(tmp_path / "f.yaml", "a: 1\n")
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
