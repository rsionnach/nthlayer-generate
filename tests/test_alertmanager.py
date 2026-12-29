"""Tests for Alertmanager configuration generation."""

import re
from pathlib import Path

import pytest
import yaml

from nthlayer_generate.alertmanager import (
    AlertmanagerConfig,
    InhibitRule,
    PagerDutyReceiver,
    Receiver,
    Route,
    generate_alertmanager_config,
)
from nthlayer_generate.alerts.validator import SHORT_LIVED_ALERTS

# An empty list would leave the tests below with nothing to run.
SHORT_LIVED = sorted(SHORT_LIVED_ALERTS)
assert SHORT_LIVED


class TestPagerDutyReceiver:
    """Tests for PagerDutyReceiver."""

    def test_to_dict_minimal(self):
        """Test minimal receiver config."""
        receiver = PagerDutyReceiver(service_key="abc123")
        result = receiver.to_dict()

        assert result["service_key"] == "abc123"
        assert result["send_resolved"] is True
        assert "url" not in result  # Default URL not included

    def test_to_dict_full(self):
        """Test full receiver config."""
        receiver = PagerDutyReceiver(
            service_key="abc123",
            severity="critical",
            class_="database",
            component="payment-api",
            group="platform",
        )
        result = receiver.to_dict()

        assert result["service_key"] == "abc123"
        assert result["severity"] == "critical"
        assert result["class"] == "database"
        assert result["component"] == "payment-api"
        assert result["group"] == "platform"


class TestReceiver:
    """Tests for Receiver."""

    def test_to_dict(self):
        """Test receiver to dict."""
        receiver = Receiver(
            name="platform-pagerduty",
            pagerduty_configs=[PagerDutyReceiver(service_key="abc123")],
        )
        result = receiver.to_dict()

        assert result["name"] == "platform-pagerduty"
        assert len(result["pagerduty_configs"]) == 1
        assert result["pagerduty_configs"][0]["service_key"] == "abc123"


class TestRoute:
    """Tests for Route."""

    def test_to_dict_minimal(self):
        """Test minimal route config."""
        route = Route(receiver="default")
        result = route.to_dict()

        assert result["receiver"] == "default"
        assert result["group_by"] == ["alertname", "service"]

    def test_to_dict_with_matchers(self):
        """Test route with matchers."""
        route = Route(
            receiver="platform-pagerduty",
            matchers=['service="payment-api"', 'severity="critical"'],
        )
        result = route.to_dict()

        assert result["receiver"] == "platform-pagerduty"
        assert len(result["matchers"]) == 2

    def test_to_dict_with_nested_routes(self):
        """Test route with nested routes."""
        child_route = Route(receiver="child", matchers=['routing="sre"'])
        parent_route = Route(receiver="parent", routes=[child_route])
        result = parent_route.to_dict()

        assert result["receiver"] == "parent"
        assert len(result["routes"]) == 1
        assert result["routes"][0]["receiver"] == "child"


class TestInhibitRule:
    """Tests for InhibitRule."""

    def test_to_dict(self):
        """Test inhibit rule to dict."""
        rule = InhibitRule(
            source_matchers=['severity="critical"'],
            target_matchers=['severity="warning"'],
            equal=["alertname", "service"],
        )
        result = rule.to_dict()

        assert result["source_matchers"] == ['severity="critical"']
        assert result["target_matchers"] == ['severity="warning"']
        assert result["equal"] == ["alertname", "service"]


class TestAlertmanagerConfig:
    """Tests for AlertmanagerConfig."""

    def test_to_dict(self):
        """Test full config to dict."""
        config = AlertmanagerConfig(
            route=Route(receiver="default"),
            receivers=[Receiver(name="default")],
            inhibit_rules=[
                InhibitRule(
                    source_matchers=['severity="critical"'],
                    target_matchers=['severity="warning"'],
                )
            ],
        )
        result = config.to_dict()

        assert "route" in result
        assert "receivers" in result
        assert "inhibit_rules" in result

    def test_to_yaml(self):
        """Test config to YAML."""
        config = AlertmanagerConfig(
            route=Route(receiver="default"),
            receivers=[Receiver(name="default")],
        )
        yaml_output = config.to_yaml()

        assert "route:" in yaml_output
        assert "receivers:" in yaml_output


class TestGenerateAlertmanagerConfig:
    """Tests for generate_alertmanager_config function."""

    def test_basic_config(self):
        """Test basic config generation."""
        config = generate_alertmanager_config(
            service_name="payment-api",
            team="platform",
            pagerduty_integration_key="abc123",
        )

        assert len(config.receivers) == 1
        assert config.receivers[0].name == "platform-pagerduty"
        assert config.route.receiver == "platform-pagerduty"

    def test_config_with_sre_routing(self):
        """Test config with SRE integration key."""
        config = generate_alertmanager_config(
            service_name="payment-api",
            team="platform",
            pagerduty_integration_key="abc123",
            sre_integration_key="sre456",
        )

        assert len(config.receivers) == 2
        receiver_names = [r.name for r in config.receivers]
        assert "platform-pagerduty" in receiver_names
        assert "sre-pagerduty" in receiver_names

        # Check SRE route exists
        sre_routes = [r for r in config.route.routes if r.receiver == "sre-pagerduty"]
        assert len(sre_routes) == 1
        assert 'routing="sre"' in sre_routes[0].matchers

    def test_tier_affects_timing(self):
        """Test that tier affects timing settings."""
        critical_config = generate_alertmanager_config(
            service_name="payment-api",
            team="platform",
            pagerduty_integration_key="abc123",
            tier="critical",
        )

        low_config = generate_alertmanager_config(
            service_name="payment-api",
            team="platform",
            pagerduty_integration_key="abc123",
            tier="low",
        )

        # Critical tier should have shorter repeat interval
        critical_route = next(
            r for r in critical_config.route.routes if 'service="payment-api"' in r.matchers
        )
        low_route = next(
            r for r in low_config.route.routes if 'service="payment-api"' in r.matchers
        )

        assert critical_route.repeat_interval == "1h"
        assert low_route.repeat_interval == "12h"

    def test_inhibit_rules_created(self):
        """Test that inhibit rules are created."""
        config = generate_alertmanager_config(
            service_name="payment-api",
            team="platform",
            pagerduty_integration_key="abc123",
        )

        assert len(config.inhibit_rules) == 1
        rule = config.inhibit_rules[0]
        assert 'severity="critical"' in rule.source_matchers
        assert 'severity="warning"' in rule.target_matchers


def _route_for(route: dict, labels: dict[str, str]) -> dict:
    """The route Alertmanager picks: the first child that matches, all the way
    down (https://prometheus.io/docs/alerting/latest/configuration/#route)."""
    for child in route.get("routes", []):
        if all(_matches(matcher, labels) for matcher in child["matchers"]):
            return _route_for(child, labels)
    return route


def _matches(matcher: str, labels: dict[str, str]) -> bool:
    """``name="value"``, or ``name=~"regex"``, which is anchored at both ends."""
    name, regex, value = re.fullmatch(r'(\w+)=(~?)"(.*)"', matcher).groups()
    # A backslash would need escaping again inside the quotes.
    assert "\\" not in value
    label = labels.get(name, "")
    return re.fullmatch(value, label) is not None if regex else label == value


@pytest.mark.parametrize("alert", SHORT_LIVED)
@pytest.mark.parametrize("tier", ["critical", "high", "standard", "low"])
@pytest.mark.parametrize("routing", ["self", "sre"])
def test_a_short_lived_alert_is_sent_before_it_is_over(alert: str, tier: str, routing: str) -> None:
    """Alertmanager never sends an alert that is over when its group is next sent:
    after ``group_wait`` for the group's first alert, ``group_interval`` later for
    any other. So the wait is short, and each instance has its own group."""
    config = generate_alertmanager_config("api", "team", "key", tier=tier, sre_integration_key="s")
    route = config.to_dict()["route"]
    labels = {"service": "api", "routing": routing, "alertname": alert}
    chosen = _route_for(route, labels)
    assert chosen["group_wait"] == "10s"
    assert chosen["group_by"] == ["alertname", "service", "instance"]

    # Otherwise it is routed as the service's other alerts are. group_interval is
    # also how long Alertmanager retries a failed notification, so it stays long.
    assert chosen["group_interval"] == "5m"
    other = _route_for(route, {**labels, "alertname": "HaproxyDown"})
    assert chosen["receiver"] == ("sre-pagerduty" if routing == "sre" else "team-pagerduty")
    for key in ("receiver", "group_interval", "repeat_interval"):
        assert chosen[key] == other[key]


@pytest.mark.parametrize(
    ("tier", "wait"), [("critical", "10s"), ("high", "30s"), ("standard", "30s"), ("low", "5m")]
)
@pytest.mark.parametrize("alert", ["HaproxyDown", "PostgresqlRestartedOften", "XMysqlRestarted"])
def test_every_other_alert_keeps_its_tiers_wait(alert: str, tier: str, wait: str) -> None:
    config = generate_alertmanager_config("api", "team", "key", tier=tier)
    route = _route_for(config.to_dict()["route"], {"service": "api", "alertname": alert})
    assert route["group_wait"] == wait
    assert route["group_by"] == ["alertname", "service"]


def test_the_written_file_has_no_yaml_anchors(tmp_path: Path) -> None:
    """A list that two routes share would be written as an anchor and an alias."""
    config = generate_alertmanager_config("api", "team", "key", sre_integration_key="s")
    config.write(tmp_path / "alertmanager.yaml")
    text = (tmp_path / "alertmanager.yaml").read_text(encoding="utf-8")
    assert not [token for token in yaml.scan(text) if isinstance(token, yaml.AnchorToken)]
    assert yaml.safe_load(text) == config.to_dict()
