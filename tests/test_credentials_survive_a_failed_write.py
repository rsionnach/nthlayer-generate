"""A store that fails leaves credentials.yaml as it was, and says why (opensrm-gf7sq)."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest
import yaml

from nthlayer_generate.cli import setup
from nthlayer_generate.config import cli as config_cli
from nthlayer_generate.config.secrets import FileSecretBackend, SecretModeError
from nthlayer_generate.policies.engine import PolicyEngine

BEFORE = "# mine\ngrafana: {api_key: kept}\n"


@pytest.fixture
def path(tmp_path: Path) -> Path:
    path = tmp_path / "credentials.yaml"
    path.write_text(BEFORE, encoding="utf-8")
    return path


def _full(*args: object, **kwargs: object) -> None:
    raise OSError(28, "No space left on device")


# fsync is where a full disk can first be reported; replace is the last step.
@pytest.mark.parametrize("step", ["os.fsync", "os.replace"])
def test_a_write_that_fails_leaves_the_file_and_nothing_beside_it(
    path: Path, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    backend = FileSecretBackend(path)
    with monkeypatch.context() as patch:
        patch.setattr(step, _full)
        with pytest.raises(OSError, match="No space left"):
            backend.set_secret("slack/webhook_url", "new")
    assert path.read_text(encoding="utf-8") == BEFORE
    assert list(path.parent.glob("*credentials*")) == [path]
    assert backend.get_secret("slack/webhook_url") is None


@pytest.mark.parametrize("before", [None, 0o644], ids=["new-file", "was-readable-by-all"])
def test_the_file_is_private_from_the_moment_it_appears(
    path: Path, monkeypatch: pytest.MonkeyPatch, before: int | None
) -> None:
    if before is None:
        path.unlink()
    else:
        path.chmod(before)
    modes = []
    replace = os.replace

    def spy(src: str, dst: str) -> None:
        modes.append(stat.S_IMODE(os.stat(src).st_mode))
        replace(src, dst)

    monkeypatch.setattr("os.replace", spy)
    assert FileSecretBackend(path).set_secret("slack/webhook_url", "new")
    assert modes == [0o600]
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_a_secret_is_stored_where_no_mode_can_be_set(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(*args: object, **kwargs: object) -> None:
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr("os.chmod", refused)
    with pytest.raises(SecretModeError) as raised:
        FileSecretBackend(path).set_secret("slack/webhook_url", "new")
    assert raised.value.filename == str(path)
    assert yaml.safe_load(path.read_text(encoding="utf-8")) == {
        "grafana": {"api_key": "kept"},
        "slack": {"webhook_url": "new"},
    }


def test_a_linked_credentials_file_stays_a_link(path: Path, tmp_path: Path) -> None:
    link = tmp_path / "link.yaml"
    link.symlink_to(path)
    assert FileSecretBackend(link).set_secret("slack/webhook_url", "new")
    assert link.is_symlink()
    assert "webhook_url: new" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("contents", "secret", "holder"),
    [
        ("grafana: s3cr3t\n", "grafana/api_key", "grafana"),
        ("grafana: {api_key: s3cr3t}\n", "grafana/api_key/old", "grafana/api_key"),
        ("grafana: s3cr3t\n", "grafana/api_key/old", "grafana"),
        ("grafana: [s3cr3t]\n", "grafana/api_key", "grafana"),
    ],
    ids=["a-value", "a-value-further-down", "a-value-further-up", "a-list"],
)
def test_a_secret_below_a_value_is_refused(
    path: Path, contents: str, secret: str, holder: str
) -> None:
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(OSError) as raised:
        FileSecretBackend(path).set_secret(secret, "new")
    assert str(raised.value) == f"{path} holds a value at {holder}, not a section"
    assert path.read_text(encoding="utf-8") == contents


@pytest.mark.parametrize("section", ["grafana", "slack/old"])
def test_a_secret_does_not_replace_a_section(path: Path, section: str) -> None:
    before = BEFORE + "slack: {old: {webhook_url: kept}}\n"
    path.write_text(before, encoding="utf-8")
    with pytest.raises(OSError) as raised:
        FileSecretBackend(path).set_secret(section, "new")
    assert str(raised.value) == f"{path} holds a section at {section}, not a value"
    assert path.read_text(encoding="utf-8") == before


def test_the_file_and_its_directories_are_created_one_secret_to_a_line(tmp_path: Path) -> None:
    path = tmp_path / "home" / ".nthlayer" / "credentials.yaml"
    assert FileSecretBackend(path).set_secret("slack/webhook_url", "new")
    assert path.read_text(encoding="utf-8") == "slack:\n  webhook_url: new\n"


@pytest.mark.parametrize("secret", ["grafana/api_key", "grafana/a/b"])
def test_an_empty_section_is_filled(path: Path, secret: str) -> None:
    path.write_text("grafana:\nslack: {webhook_url: kept}\n", encoding="utf-8")
    backend = FileSecretBackend(path)
    assert backend.set_secret(secret, "new")
    again = FileSecretBackend(path)
    assert (again.get_secret(secret), again.get_secret("slack/webhook_url")) == ("new", "kept")


@pytest.mark.parametrize(
    ("contents", "reason"),
    [
        (b"grafana: {api_key: s3cr3t}\nslack: {a: s3cr3t\n", "not valid YAML at line 3"),
        (b"grafana: s3cr3t\x00\n", "not valid YAML"),
        ("grafana: s3cr3t-é\n".encode("latin-1"), "not UTF-8"),
        (b"- s3cr3t\n", "not a mapping"),
        (b"a: 2026-13-45\n", "ValueError"),
    ],
    ids=["yaml", "yaml-without-a-line", "latin-1", "list", "bad-date"],
)
def test_why_the_file_cannot_be_read_is_said_without_its_secrets(
    path: Path, contents: bytes, reason: str
) -> None:
    path.write_bytes(contents)
    with pytest.raises(OSError) as raised:
        FileSecretBackend(path).set_secret("slack/webhook_url", "new")
    assert str(raised.value) == f"{path} could not be read ({reason}); fix or remove it first"
    assert path.read_bytes() == contents


@pytest.mark.parametrize("step", ["builtins.open", "pathlib.Path.exists"])
def test_a_file_that_may_not_be_read_is_reported_as_that(
    path: Path, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    def denied(*args: object, **kwargs: object) -> None:
        raise PermissionError(13, "Permission denied")

    backend = FileSecretBackend(path)
    with monkeypatch.context() as patch:
        patch.setattr(step, denied)
        with pytest.raises(OSError) as raised:
            backend.set_secret("slack/webhook_url", "new")
    assert str(raised.value) == (
        f"{path} could not be read (Permission denied); fix or remove it first"
    )
    assert path.read_text(encoding="utf-8") == BEFORE


def test_an_interrupted_load_does_not_pass_for_an_empty_file(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupted(*args: object, **kwargs: object) -> None:
        raise KeyboardInterrupt

    backend = FileSecretBackend(path)
    with monkeypatch.context() as patch:
        patch.setattr("yaml.safe_load", interrupted)
        with pytest.raises(KeyboardInterrupt):
            backend.get_secret("grafana/api_key")
    assert backend.set_secret("slack/webhook_url", "new")
    assert FileSecretBackend(path).get_secret("grafana/api_key") == "kept"


def test_a_read_error_without_a_reason_is_still_one(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failed(*args: object, **kwargs: object) -> None:
        raise OSError("no errno, so no strerror")

    backend = FileSecretBackend(path)
    with monkeypatch.context() as patch:
        patch.setattr("builtins.open", failed)
        assert backend.get_secret("grafana/api_key") is None
    with pytest.raises(OSError) as raised:
        backend.set_secret("slack/webhook_url", "new")
    assert str(raised.value) == f"{path} could not be read (OSError); fix or remove it first"
    assert path.read_text(encoding="utf-8") == BEFORE


class _Refuses:
    def set_secret(self, *args: object) -> bool:
        return False


class _Raises:
    def __init__(self, error: OSError) -> None:
        self.error = error

    def set_secret(self, *args: object) -> bool:
        raise self.error


NOT_SAVED = (
    "The configuration was not saved; a secret entered before this one may have been stored. "
    "Fix the cause named above and re-run `nthlayer setup`."
)


@pytest.mark.parametrize(
    ("backend", "stored", "said"),
    [
        (
            _Refuses(),
            False,
            "✗ Could not store the secret grafana/api_key: the backend did not store it; "
            f"check that it is set up and can write {NOT_SAVED}",
        ),
        (
            _Raises(OSError(28, "No space left on device")),
            False,
            "✗ Could not store the secret grafana/api_key: [Errno 28] No space left on device "
            f"{NOT_SAVED}",
        ),
        (
            _Raises(SecretModeError(1, "Operation not permitted", "c.yaml")),
            True,
            "⚠ Stored the secret grafana/api_key in c.yaml, but could not set its mode to 0600 "
            "(Operation not permitted). Restrict it yourself: chmod 600 c.yaml",
        ),
    ],
    ids=["stored-nothing", "failed", "mode-only"],
)
def test_setup_says_what_became_of_a_secret(
    backend: _Refuses | _Raises,
    stored: bool,
    said: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("nthlayer_generate.cli.ux.has_gum", lambda: False)
    assert setup._store_secret(backend, "grafana/api_key", "v") is stored  # type: ignore[arg-type]
    assert " ".join(capsys.readouterr().out.split()) == said


def test_config_init_says_the_configuration_was_not_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(config_cli, "get_secret_resolver", _Refuses)
    monkeypatch.setattr(
        "builtins.input", lambda prompt="": "y" if "Configure API key?" in prompt else ""
    )
    monkeypatch.setattr("getpass.getpass", lambda prompt="": "v")
    assert config_cli.config_init_command() == 1
    assert (
        "The configuration was not saved; a secret entered before this one may have been stored."
        in capsys.readouterr().out.splitlines()
    )


RULE = "{name: r, type: required_fields, params: }"


def test_a_rule_with_empty_params_has_none(tmp_path: Path) -> None:
    path = tmp_path / "policies.yaml"
    path.write_text(f"rules: [{RULE}]\n", encoding="utf-8")
    assert [rule.params for rule in PolicyEngine.from_yaml(path)._rules] == [{}]


def test_a_policies_file_nested_too_deeply_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "policies.yaml"
    path.write_text("a: " + "[" * 5000, encoding="utf-8")
    with pytest.raises(ValueError) as raised:
        PolicyEngine.from_yaml(path)
    assert str(raised.value) == f"Cannot read the policies file {path}: it is nested too deeply"
