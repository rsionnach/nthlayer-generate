"""Every config save reports a failure, and a failed write leaves the file whole
(opensrm-qc4c).

- `nthlayer setup` caught OSError around its save, but not the RecursionError
  a kept section too deep to dump raises (config set already caught both).
- `nthlayer config init` had no handler around its save at all.
- A write that failed part-way (disk full) left config.yaml truncated, because
  the file was opened for writing before the text was in it.
"""

from __future__ import annotations

import errno
import os
import stat
import subprocess
import sys
import textwrap
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml
from test_config_set_keeps_the_file import (
    A_HAND_WRITTEN_CONFIG,
    _a_kept_section_the_writer_cannot_dump,
)

from nthlayer_generate.cli.setup import _quick_setup
from nthlayer_generate.config.cli import (
    _KEY_EXAMPLES,
    _resolve_set_key,
    config_init_command,
    config_set_command,
)
from nthlayer_generate.config.integrations import IntegrationConfig
from nthlayer_generate.config.loader import save_config, save_failure_reason


def _home_config(home: Path, text: str) -> Path:
    path = home / ".nthlayer" / "config.yaml"
    path.parent.mkdir()
    path.write_text(text, encoding="utf-8")
    return path


class TestSetupReportsAFailedSave:
    @patch("nthlayer_generate.cli.setup.get_secret_resolver", return_value=MagicMock())
    @patch("nthlayer_generate.cli.setup._confirm", return_value=False)
    @patch("nthlayer_generate.cli.setup._prompt", return_value="http://localhost:9090")
    def test_a_kept_section_too_deep_to_write_exits_1(self, _p, _c, _r, tmp_path):
        text = _a_kept_section_the_writer_cannot_dump()
        path = _home_config(tmp_path, text)

        with patch.object(Path, "home", return_value=tmp_path):
            assert _quick_setup() == 1

        assert path.read_text(encoding="utf-8") == text


def _answer_every_prompt_with_its_default(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *a: "")


class TestConfigInitReportsAFailedSave:
    def test_an_unwritable_config_directory_exits_1(self, tmp_path, monkeypatch):
        _answer_every_prompt_with_its_default(monkeypatch)
        (tmp_path / ".nthlayer").write_text("a file where the directory goes", encoding="utf-8")
        monkeypatch.setattr(Path, "home", lambda: tmp_path)

        assert config_init_command() == 1

    def test_a_kept_section_too_deep_to_write_exits_1(self, tmp_path, monkeypatch):
        _answer_every_prompt_with_its_default(monkeypatch)
        text = _a_kept_section_the_writer_cannot_dump()
        path = _home_config(tmp_path, text)
        monkeypatch.setattr(Path, "home", lambda: tmp_path)

        assert config_init_command() == 1
        assert path.read_text(encoding="utf-8") == text

    def test_a_writable_home_saves_and_exits_0(self, tmp_path, monkeypatch):
        """Non-vacuous: the same answers save when nothing is in the way."""
        _answer_every_prompt_with_its_default(monkeypatch)
        monkeypatch.setattr(Path, "home", lambda: tmp_path)

        assert config_init_command() == 0
        saved = yaml.safe_load((tmp_path / ".nthlayer" / "config.yaml").read_text("utf-8"))
        assert saved["prometheus"]["default"] == "default"


_SAVE_UNDER_A_FILE_SIZE_LIMIT = textwrap.dedent(
    """
    import resource, signal, sys
    from nthlayer_generate.config.integrations import IntegrationConfig
    from nthlayer_generate.config.loader import save_config, save_failure_reason

    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)  # EFBIG instead of a kill
    resource.setrlimit(resource.RLIMIT_FSIZE, (64, 64))
    try:
        save_config(IntegrationConfig.default(), sys.argv[1])
    except OSError as e:
        print(e.errno)
        sys.exit(3)
    """
)


@pytest.mark.skipif(sys.platform == "win32", reason="RLIMIT_FSIZE is POSIX")
class TestAWriteThatFailsPartWayLeavesTheFileWhole:
    """A file-size limit makes the write fail after 64 bytes, as a full disk
    would, in a child process so the limit does not reach the test run."""

    def test_the_old_file_is_kept_and_no_temporary_file_is_left(self, tmp_path):
        directory = tmp_path / "config-dir"
        directory.mkdir()
        path = directory / "config.yaml"
        path.write_text(A_HAND_WRITTEN_CONFIG, encoding="utf-8")
        assert len(A_HAND_WRITTEN_CONFIG.encode()) > 64  # the limit bites

        result = subprocess.run(
            [sys.executable, "-c", _SAVE_UNDER_A_FILE_SIZE_LIMIT, str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

        assert result.returncode == 3, result.stderr  # the write really failed
        assert path.read_text(encoding="utf-8") == A_HAND_WRITTEN_CONFIG
        assert sorted(p.name for p in directory.iterdir()) == ["config.yaml"]


class TestAReplacedFileKeepsWhatItWas:
    def test_its_mode_is_kept(self, tmp_path):
        path = tmp_path / "config.yaml"
        path.write_text(A_HAND_WRITTEN_CONFIG, encoding="utf-8")
        path.chmod(0o640)

        save_config(IntegrationConfig.default(), path)

        assert stat.S_IMODE(path.stat().st_mode) == 0o640

    def test_a_new_file_gets_the_umask_mode(self, tmp_path):
        path = tmp_path / "config.yaml"
        old = os.umask(0o027)
        try:
            save_config(IntegrationConfig.default(), path)
        finally:
            os.umask(old)

        assert stat.S_IMODE(path.stat().st_mode) == 0o640

    def test_a_symlinked_file_is_written_through_the_link(self, tmp_path):
        real = tmp_path / "dotfiles" / "nthlayer.yaml"
        real.parent.mkdir()
        real.write_text(A_HAND_WRITTEN_CONFIG, encoding="utf-8")
        link = tmp_path / "config.yaml"
        link.symlink_to(real)

        save_config(IntegrationConfig.default(), link)

        assert link.is_symlink()
        saved = yaml.safe_load(real.read_text("utf-8"))
        assert saved["prometheus"] == IntegrationConfig.default().to_dict()["prometheus"]

    def test_a_dangling_symlink_creates_its_target(self, tmp_path):
        """Only a loop is refused: a link to a file not yet written is followed."""
        real = tmp_path / "dotfiles" / "nthlayer.yaml"
        real.parent.mkdir()
        link = tmp_path / "config.yaml"
        link.symlink_to(real)

        save_config(IntegrationConfig.default(), link)

        assert link.is_symlink()
        assert yaml.safe_load(real.read_text("utf-8"))["prometheus"]

    def test_a_read_only_file_is_still_refused(self, tmp_path):
        """A replace would succeed where an in-place write did not; the
        read-only bit is the owner saying no, so it still refuses."""
        path = tmp_path / "config.yaml"
        path.write_text(A_HAND_WRITTEN_CONFIG, encoding="utf-8")
        path.chmod(0o444)
        try:
            with pytest.raises(PermissionError):
                save_config(IntegrationConfig.default(), path)
        finally:
            path.chmod(0o644)

        assert path.read_text(encoding="utf-8") == A_HAND_WRITTEN_CONFIG


assert _KEY_EXAMPLES  # an empty tuple would collect nothing and pass


@pytest.mark.parametrize("key", _KEY_EXAMPLES)
def test_the_key_format_hint_names_settable_keys(key):
    _resolve_set_key(key)  # raises _ConfigSetError for a key that sets nothing


def test_the_key_format_hint_prints_the_examples(capsys):
    """The hint as printed, not only the constant behind it."""
    assert config_set_command("nodot", "x") == 1

    printed = capsys.readouterr().out.splitlines()
    (hint,) = [line for line in printed if line.startswith("Use: section.key")]
    assert all(example in hint for example in _KEY_EXAMPLES)


@pytest.fixture
def config_file(tmp_path, monkeypatch) -> Path:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / ".nthlayer" / "config.yaml"
    path.parent.mkdir()
    path.write_text(A_HAND_WRITTEN_CONFIG, encoding="utf-8")
    return path


class TestOrgIdIsAPositiveWholeNumber:
    KEY = "grafana.profiles.prod.org_id"

    @pytest.mark.parametrize("value", ["-1", "0", "١", "+3", " 2", "2_0"])
    def test_a_refused_value_exits_1_and_leaves_the_file_alone(self, value, config_file):
        assert config_set_command(self.KEY, value) == 1
        assert config_file.read_text(encoding="utf-8") == A_HAND_WRITTEN_CONFIG

    def test_the_largest_64_bit_id_is_saved_and_one_digit_more_refused(self, config_file):
        largest = "9223372036854775807"  # 19 digits: Grafana org ids are int64
        assert config_set_command(self.KEY, largest) == 0
        saved = yaml.safe_load(config_file.read_text("utf-8"))
        assert saved["grafana"]["profiles"]["prod"]["org_id"] == int(largest)

        assert config_set_command(self.KEY, largest + "0") == 1

    def test_an_org_id_too_long_to_convert_is_refused(self, config_file):
        """int() refuses past 4300 digits with a ValueError of its own."""
        assert config_set_command(self.KEY, "1" * 5000) == 1
        assert config_file.read_text(encoding="utf-8") == A_HAND_WRITTEN_CONFIG

    def test_a_positive_number_is_saved(self, config_file):
        assert config_set_command(self.KEY, "7") == 0
        saved = yaml.safe_load(config_file.read_text("utf-8"))
        assert saved["grafana"]["profiles"]["prod"]["org_id"] == 7


class TestAPathTheSaveCannotUseIsReportedAsOSError:
    """Every way the replace can fail is an OSError naming the config, so the
    (OSError, RecursionError) handlers of config set, setup and config init
    report it (opensrm-qc4c edge-cases pass)."""

    def test_a_symlink_loop_is_an_oserror(self, tmp_path):
        a, b = tmp_path / "a.yaml", tmp_path / "b.yaml"
        a.symlink_to(b)
        b.symlink_to(a)

        with pytest.raises(OSError) as raised:
            save_config(IntegrationConfig.default(), a)

        assert raised.value.errno == errno.ELOOP
        assert raised.value.filename == str(a)

    def test_config_init_reports_a_symlink_loop(self, tmp_path, monkeypatch):
        # config init always writes ~/.nthlayer/config.yaml; config set would
        # pass over a path it cannot resolve and save to another one.
        _answer_every_prompt_with_its_default(monkeypatch)
        directory = tmp_path / ".nthlayer"
        directory.mkdir()
        (directory / "config.yaml").symlink_to(directory / "loop.yaml")
        (directory / "loop.yaml").symlink_to(directory / "config.yaml")
        monkeypatch.setattr(Path, "home", lambda: tmp_path)

        assert config_init_command() == 1

    def test_a_read_only_directory_names_the_config_not_the_temporary_file(self, tmp_path):
        directory = tmp_path / "ro"
        directory.mkdir()
        path = directory / "config.yaml"
        path.write_text(A_HAND_WRITTEN_CONFIG, encoding="utf-8")
        directory.chmod(0o555)
        try:
            # the state must really refuse; as root it does not, and this fails
            with pytest.raises(OSError):
                (directory / "probe").touch()

            with pytest.raises(PermissionError) as raised:
                save_config(IntegrationConfig.default(), path)
        finally:
            directory.chmod(0o755)

        assert raised.value.filename == str(path)
        assert path.read_text(encoding="utf-8") == A_HAND_WRITTEN_CONFIG


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (RecursionError("maximum recursion depth exceeded"), "nested too deeply to write"),
        (RecursionError(), "nested too deeply to write"),
        (OSError(errno.ENOSPC, "No space left on device"), "No space left on device"),
        (OSError(), "OSError"),
    ],
)
def test_a_save_failure_is_described_so_the_user_can_act(error, reason):
    assert reason in save_failure_reason(error)
