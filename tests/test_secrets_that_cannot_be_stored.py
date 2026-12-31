"""A secret that cannot be stored is reported, and loses no other one (opensrm-att4)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
import yaml
from structlog.testing import capture_logs

from nthlayer_generate.config import cli as config_cli
from nthlayer_generate.config.secrets import (
    FileSecretBackend,
    SecretBackend,
    SecretConfig,
    SecretModeError,
    SecretResolver,
)

# "café" in Latin-1: 0xE9 starts a three-byte sequence in UTF-8 and no
# continuation byte follows (RFC 3629, section 3).
LATIN_1 = "name: café\n".encode("latin-1")


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    return tmp_path


@pytest.mark.parametrize(
    ("contents", "reason"),
    [
        (b"grafana: {api_key: kept}\n" + LATIN_1, "not UTF-8"),
        (b"grafana: {api_key: kept\n", "not valid YAML at line 2"),
        (b"- kept\n", "not a mapping"),
    ],
    ids=["latin-1", "not-yaml", "not-a-mapping"],
)
def test_storing_a_secret_leaves_a_credentials_file_it_cannot_read(
    tmp_path: Path, contents: bytes, reason: str
) -> None:
    path = tmp_path / "credentials.yaml"
    path.write_bytes(contents)
    with capture_logs() as logs, pytest.raises(OSError) as raised:
        FileSecretBackend(path).set_secret("slack/webhook_url", "new")  # not read before
    assert path.read_bytes() == contents
    # the reason quotes nothing: a YAML error's own message shows the line, and its secret
    assert str(raised.value) == (f"{path} could not be read ({reason}); fix or remove it first")
    assert logs == [
        {"event": "failed_to_load_credentials", "error": reason, "log_level": "warning"}
    ]

    backend = FileSecretBackend(path)
    assert backend.get_secret("grafana/api_key") is None
    assert backend.list_secrets() == []
    with pytest.raises(OSError):
        backend.set_secret("slack/webhook_url", "new")
    assert path.read_bytes() == contents


def test_a_secret_whose_write_failed_is_not_written_with_the_next(tmp_path: Path) -> None:
    path = tmp_path / "home" / "credentials.yaml"
    backend = FileSecretBackend(path)
    path.parent.write_text("", encoding="utf-8")  # a file where the directory goes
    with pytest.raises(OSError):
        backend.set_secret("grafana/api_key", "failed")
    assert backend.get_secret("grafana/api_key") is None
    path.parent.unlink()
    assert backend.set_secret("slack/webhook_url", "new")
    assert yaml.safe_load(path.read_text(encoding="utf-8")) == {"slack": {"webhook_url": "new"}}


@pytest.mark.parametrize("step", ["pathlib.Path.mkdir", "yaml.dump"])
def test_a_failed_secret_in_an_existing_section_is_not_written_with_the_next(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    path = tmp_path / "credentials.yaml"
    path.write_text("grafana: {api_key: kept}\n", encoding="utf-8")
    backend = FileSecretBackend(path)

    def full(*args: object, **kwargs: object) -> None:
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(step, full)
        with pytest.raises(OSError, match="No space left"):
            backend.set_secret("grafana/other", "failed")
    assert backend.set_secret("slack/webhook_url", "new")
    saved = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert saved == {"grafana": {"api_key": "kept"}, "slack": {"webhook_url": "new"}}


def test_secrets_stored_one_after_another_are_all_kept(tmp_path: Path) -> None:
    """As `config init` does: one backend stores each secret in turn."""
    path = tmp_path / "credentials.yaml"
    backend = FileSecretBackend(path)
    secrets = {"grafana/api_key": "1", "slack/webhook_url": "2", "grafana/other": "3"}
    for secret, value in secrets.items():
        assert backend.set_secret(secret, value)
    assert {secret: backend.get_secret(secret) for secret in secrets} == secrets
    assert yaml.safe_load(path.read_text(encoding="utf-8")) == {
        "grafana": {"api_key": "1", "other": "3"},
        "slack": {"webhook_url": "2"},
    }


def test_a_secret_whose_mode_could_not_be_set_is_kept_by_the_next(
    tmp_path: Path, filesystem_gives_mode: Callable[[int], None]
) -> None:
    path = tmp_path / "credentials.yaml"
    backend = FileSecretBackend(path)
    filesystem_gives_mode(0o755)
    for secret, value in {"grafana/api_key": "1", "slack/webhook_url": "2"}.items():
        with pytest.raises(SecretModeError):  # stored, but not as 0600
            backend.set_secret(secret, value)
        assert backend.get_secret(secret) == value
    assert yaml.safe_load(path.read_text(encoding="utf-8")) == {
        "grafana": {"api_key": "1"},
        "slack": {"webhook_url": "2"},
    }


def test_storing_a_secret_in_an_empty_credentials_file(tmp_path: Path) -> None:
    path = tmp_path / "credentials.yaml"
    path.write_text("# none yet\n", encoding="utf-8")
    assert FileSecretBackend(path).set_secret("slack/webhook_url", "new")
    assert yaml.safe_load(path.read_text(encoding="utf-8")) == {"slack": {"webhook_url": "new"}}


def test_storing_a_secret_keeps_the_others(tmp_path: Path) -> None:
    path = tmp_path / "credentials.yaml"
    path.write_text("grafana: {api_key: kept}\n", encoding="utf-8")
    assert FileSecretBackend(path).set_secret("slack/webhook_url", "new")
    saved = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert saved == {"grafana": {"api_key": "kept"}, "slack": {"webhook_url": "new"}}


class _Backend:
    """A backend whose writes fail as ``raised`` says; False: nothing is stored."""

    def __init__(self, raised: Exception | None | bool) -> None:
        self.raised = raised
        self.stored: dict[str, str] = {}

    def supports_write(self) -> bool:
        return True

    def list_secrets(self) -> list[str]:
        return ["grafana/api_key"]

    def get_secret(self, path: str) -> str | None:
        return "value"

    def set_secret(self, path: str, value: str) -> bool:
        if self.raised is False:
            return False
        if self.raised is not None and not isinstance(self.raised, SecretModeError):
            raise self.raised
        self.stored[path] = value
        if self.raised is not None:
            raise self.raised
        return True


def _resolver(backend: _Backend) -> SecretResolver:
    resolver = SecretResolver(SecretConfig(backend=SecretBackend.FILE))
    resolver._backends[SecretBackend.FILE] = backend  # type: ignore[assignment]
    return resolver


READ_ONLY = PermissionError(13, "Permission denied", "credentials.yaml")
MODE = SecretModeError(1, "Operation not permitted", "credentials.yaml")


@pytest.fixture
def backend(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> _Backend:
    failing = _Backend(request.param)
    resolver = _resolver(failing)
    monkeypatch.setattr(config_cli, "get_secret_resolver", lambda: resolver)
    return failing


@pytest.mark.parametrize("backend", [READ_ONLY], indirect=True)
def test_secrets_set_reports_a_store_that_fails(
    backend: _Backend, capsys: pytest.CaptureFixture[str]
) -> None:
    assert config_cli.secrets_set_command("grafana/api_key", "v") == 1
    assert capsys.readouterr().out == f"Could not store the secret grafana/api_key: {READ_ONLY}\n"


@pytest.mark.parametrize(("named", "stored_in"), [("vault", "vault"), (None, "file")])
def test_secrets_set_stores_in_the_backend_it_is_given(
    monkeypatch: pytest.MonkeyPatch, named: str | None, stored_in: str
) -> None:
    backends = {"file": _Backend(None), "vault": _Backend(None)}
    resolver = _resolver(backends["file"])
    resolver._backends[SecretBackend.VAULT] = backends["vault"]  # type: ignore[assignment]
    monkeypatch.setattr(config_cli, "get_secret_resolver", lambda: resolver)
    assert config_cli.secrets_set_command("grafana/api_key", "v", backend=named) == 0
    assert {name for name, backend in backends.items() if backend.stored} == {stored_in}


@pytest.mark.parametrize("backend", [None], indirect=True)
def test_secrets_set_refuses_a_backend_it_does_not_know(
    backend: _Backend, capsys: pytest.CaptureFixture[str]
) -> None:
    assert config_cli.secrets_set_command("grafana/api_key", "v", backend="safe") == 1
    assert capsys.readouterr().out == "Unknown backend: safe\n"
    assert backend.stored == {}


@pytest.mark.parametrize("backend", [False], indirect=True)
def test_secrets_set_reports_a_backend_that_stored_nothing(
    backend: _Backend, capsys: pytest.CaptureFixture[str]
) -> None:
    assert config_cli.secrets_set_command("grafana/api_key", "v") == 1
    assert capsys.readouterr().out == (
        "Failed to store secret: grafana/api_key\n"
        "Ensure the backend supports writing (file, vault)\n"
    )


@pytest.mark.parametrize("backend", [READ_ONLY], indirect=True)
def test_config_set_does_not_say_a_secret_was_stored_when_it_was_not(
    backend: _Backend, workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert config_cli.config_set_command("grafana.profiles.default.api_key", "v", secret=True) == 1
    out = capsys.readouterr().out
    assert out == f"Could not store the secret grafana/default/api_key: {READ_ONLY}\n"


@pytest.mark.parametrize("backend", [None], indirect=True)
def test_config_set_stores_no_secret_when_the_config_cannot_be_read(
    backend: _Backend, workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config_file = workdir / "home" / ".nthlayer" / "config.yaml"
    config_file.parent.mkdir(parents=True)
    config_file.write_bytes(LATIN_1)
    assert config_cli.config_set_command("grafana.profiles.default.api_key", "v", secret=True) == 1
    assert f"Cannot update the configuration: {config_file}" in capsys.readouterr().out
    assert backend.stored == {}
    assert config_file.read_bytes() == LATIN_1


@pytest.mark.parametrize("backend", [MODE], indirect=True)
def test_secrets_set_warns_when_only_the_mode_failed(
    backend: _Backend, capsys: pytest.CaptureFixture[str]
) -> None:
    assert config_cli.secrets_set_command("grafana/api_key", "v") == 0
    out = capsys.readouterr().out
    assert out.splitlines() == [
        "Stored the secret grafana/api_key in credentials.yaml, but could not set its mode "
        "to 0600 (Operation not permitted). Others may be able to read it: use another secrets "
        "backend, or a home directory on a filesystem that keeps modes.",
        "Secret stored: grafana/api_key",
    ]


@pytest.mark.parametrize("backend", [None], indirect=True)
def test_secrets_set_says_only_that_the_secret_was_stored(
    backend: _Backend, capsys: pytest.CaptureFixture[str]
) -> None:
    assert config_cli.secrets_set_command("grafana/api_key", "v") == 0
    assert capsys.readouterr().out == "Secret stored: grafana/api_key\n"
    assert backend.stored == {"grafana/api_key": "v"}


@pytest.mark.parametrize(
    ("backend", "code", "line"),
    [(READ_ONLY, 1, "FAIL grafana/api_key"), (MODE, 0, "OK   grafana/api_key")],
    indirect=["backend"],
)
def test_a_migration_counts_a_store_that_fails(
    backend: _Backend, code: int, line: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert config_cli.secrets_migrate_command("file", "file") == code
    out = capsys.readouterr().out
    assert line in out
    assert f"{1 - code} migrated, {code} failed" in out


# One wizard run per secret it can store: which "Configure ...?" questions get a yes,
# besides "Configure API key?", which _answer decides.
WIZARD_SECRETS = {
    "grafana/api_key": [],
    "pagerduty/api_key": ["Configure PagerDuty?"],
    "slack/webhook_url": ["Configure Slack?", "Configure webhook URL?"],
}


def _answer(monkeypatch: pytest.MonkeyPatch, secret: str) -> None:
    yes = WIZARD_SECRETS[secret]
    seen_pagerduty = []

    def answer(prompt: str = "") -> str:
        if "Configure PagerDuty?" in prompt:
            seen_pagerduty.append(True)
        if prompt.startswith("Configure API key?"):
            # the Grafana question and the PagerDuty one read the same
            wanted = secret == ("pagerduty/api_key" if seen_pagerduty else "grafana/api_key")
            return "y" if wanted else ""
        return "y" if any(prompt.startswith(question) for question in yes) else ""

    monkeypatch.setattr("builtins.input", answer)
    monkeypatch.setattr("getpass.getpass", lambda prompt="": "s3cr3t")


@pytest.mark.parametrize("secret", ["grafana/api_key", "pagerduty/api_key", "slack/webhook_url"])
@pytest.mark.parametrize("backend", [READ_ONLY], indirect=True)
def test_the_wizard_stops_when_a_secret_cannot_be_stored(
    backend: _Backend,
    secret: str,
    workdir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _answer(monkeypatch, secret)
    assert config_cli.config_init_command() == 1
    out = capsys.readouterr().out
    assert f"Could not store the secret {secret}" in out
    assert out.endswith(
        "\nThe configuration was not saved; a secret entered before this one may have been stored.\n"
    )
    assert not (workdir / "home" / ".nthlayer" / "config.yaml").exists()


@pytest.mark.parametrize("secret", ["grafana/api_key", "pagerduty/api_key", "slack/webhook_url"])
@pytest.mark.parametrize("backend", [MODE], indirect=True)
def test_the_wizard_goes_on_when_only_the_mode_failed(
    backend: _Backend,
    secret: str,
    workdir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _answer(monkeypatch, secret)
    assert config_cli.config_init_command() == 0
    out = capsys.readouterr().out
    assert "Others may be able to read it: " in out
    assert "was not saved" not in out
    assert backend.stored == {secret: "s3cr3t"}
    saved = (workdir / "home" / ".nthlayer" / "config.yaml").read_text(encoding="utf-8")
    assert secret in saved
