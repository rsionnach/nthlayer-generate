"""A save keeps the keys the loader does not read, inside its own sections (opensrm-att4).

Ruling (Rob, 2026-12-21): a save writes the keys the configuration has, and
keeps the ones ``from_dict`` does not read. A known key that was cleared is
still removed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from nthlayer_generate.config.cli import config_set_command
from nthlayer_generate.config.integrations import (
    OLD_KEY_NAMES,
    DatadogConfig,
    GrafanaConfig,
    GrafanaProfile,
    IntegrationConfig,
    PagerDutyConfig,
    PrometheusConfig,
    PrometheusProfile,
    SlackConfig,
)
from nthlayer_generate.config.loader import load_config, save_config

# Every key marked "ours" is one no from_dict reads, one per level.
HAND_WRITTEN = """\
prometheus:
  default: prod
  timeout: ours
  profiles:
    prod:
      url: https://metrics.example.test
      ca_file: ours
grafana:
  default: prod
  folder: {name: ours}
  profiles:
    prod: {url: https://dashboards.example.test, team: ours}
alerting:
  opsgenie: {api_key_secret: ours}
  pagerduty: {enabled: true, region: ours}
  slack: {default_channel: "#sre", username: ours}
  datadog: {site: datadoghq.eu, tags: [ours]}
"""


@pytest.fixture
def config_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    path = tmp_path / ".nthlayer" / "config.yaml"
    path.parent.mkdir()
    path.write_text(HAND_WRITTEN, encoding="utf-8")
    return path


def _read(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_a_change_keeps_an_unread_key_at_every_level(config_file: Path) -> None:
    assert config_set_command("grafana.profiles.prod.org_id", "7") == 0
    saved = _read(config_file)
    assert saved["grafana"]["profiles"]["prod"]["org_id"] == 7
    assert saved["prometheus"]["timeout"] == "ours"
    assert saved["prometheus"]["profiles"]["prod"]["ca_file"] == "ours"
    assert saved["grafana"]["folder"] == {"name": "ours"}
    assert saved["grafana"]["profiles"]["prod"]["team"] == "ours"
    assert saved["alerting"]["opsgenie"] == {"api_key_secret": "ours"}
    assert saved["alerting"]["pagerduty"]["region"] == "ours"
    assert saved["alerting"]["slack"]["username"] == "ours"
    assert saved["alerting"]["datadog"]["tags"] == ["ours"]


def test_kept_keys_follow_the_written_ones_in_the_file_s_order(config_file: Path) -> None:
    config_file.write_text("prometheus: {zone: 1, area: 2}\nteam: a\nadded: b\n", encoding="utf-8")
    save_config(IntegrationConfig(), config_file)
    saved = _read(config_file)
    assert list(saved) == [*IntegrationConfig().to_dict(), "team", "added"]
    assert list(saved["prometheus"]) == ["default", "profiles", "zone", "area"]


def test_a_known_key_that_held_a_mapping_takes_its_new_value(config_file: Path) -> None:
    config_file.write_text("alerting: {slack: {default_channel: {a: b}}}\n", encoding="utf-8")
    assert config_set_command("alerting.slack.channel", "#sre") == 0
    assert _read(config_file)["alerting"]["slack"]["default_channel"] == "#sre"


def test_a_second_save_changes_nothing(config_file: Path) -> None:
    save_config(load_config(config_file), config_file)
    first = config_file.read_text(encoding="utf-8")
    save_config(load_config(config_file), config_file)
    assert config_file.read_text(encoding="utf-8") == first


def test_a_profile_the_configuration_no_longer_has_is_removed(config_file: Path) -> None:
    """Profile names are read, so a missing one was taken out, not unknown."""
    config = load_config(config_file)
    del config.grafana.profiles["prod"]
    save_config(config, config_file)
    assert _read(config_file)["grafana"]["profiles"] == {}


def test_a_section_that_is_not_a_mapping_is_replaced(config_file: Path) -> None:
    """`config init` starts from the defaults, whatever the file holds."""
    config_file.write_text("prometheus: [a]\nalerting: {slack: null}\n", encoding="utf-8")
    save_config(IntegrationConfig.default(), config_file)
    assert _read(config_file) == IntegrationConfig.default().to_dict()


def test_a_file_with_an_impossible_date_is_reported_and_left(
    config_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config_file.write_text("since: 2026-13-45\n", encoding="utf-8")
    assert config_set_command("alerting.slack.channel", "#sre") == 1
    assert f"{config_file} could not be read: month must be in 1..12" in capsys.readouterr().out
    assert config_file.read_text(encoding="utf-8") == "since: 2026-13-45\n"


@pytest.mark.parametrize(
    ("section", "old", "new"),
    [
        ("prometheus.profiles.p", "password", "password_secret"),
        ("grafana.profiles.p", "api_key", "api_key_secret"),
        ("alerting.pagerduty", "api_key", "api_key_secret"),
        ("alerting.slack", "webhook_url", "webhook_url_secret"),
        ("alerting.datadog", "api_key", "api_key_secret"),
        ("alerting.datadog", "app_key", "app_key_secret"),
    ],
)
def test_an_old_key_name_moves_to_the_new_one(
    config_file: Path, section: str, old: str, new: str
) -> None:
    """Kept as well, it would bring a cleared secret back on the next load."""
    document: Any = {old: "a/path"}
    for key in reversed(section.split(".")):
        document = {key: document}
    config_file.write_text(yaml.safe_dump(document), encoding="utf-8")

    config = load_config(config_file)
    save_config(config, config_file)
    saved = _read(config_file)
    for key in section.split("."):
        saved = saved[key]
    assert saved[new] == "a/path"
    assert old not in saved


class _Recorder(dict):
    """A mapping that notes every key it is asked for."""

    def __init__(self) -> None:
        super().__init__()
        self.asked: set[str] = set()

    def get(self, key: str, default: Any = None) -> Any:
        self.asked.add(key)
        return default


@pytest.mark.parametrize(
    ("path", "read", "written"),
    [
        ((), IntegrationConfig.from_dict, IntegrationConfig()),
        (("prometheus",), PrometheusConfig.from_dict, PrometheusConfig()),
        (("grafana",), GrafanaConfig.from_dict, GrafanaConfig()),
        (
            ("prometheus", "profiles", "*"),
            lambda data: PrometheusProfile.from_dict("p", data),
            PrometheusProfile("p"),
        ),
        (
            ("grafana", "profiles", "*"),
            lambda data: GrafanaProfile.from_dict("p", data),
            GrafanaProfile("p"),
        ),
        (("alerting", "pagerduty"), PagerDutyConfig.from_dict, PagerDutyConfig()),
        (("alerting", "slack"), SlackConfig.from_dict, SlackConfig()),
        (("alerting", "datadog"), DatadogConfig.from_dict, DatadogConfig()),
    ],
)
def test_every_key_from_dict_reads_is_written_or_an_old_name(
    path: tuple[str, ...], read: Any, written: Any
) -> None:
    recorder = _Recorder()
    read(recorder)
    assert recorder.asked
    old_names = OLD_KEY_NAMES.get(path, frozenset())
    assert recorder.asked - set(written.to_dict()) == old_names
