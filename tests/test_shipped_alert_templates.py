"""Every shipped alert template loads whole [opensrm-8qdb, opensrm-yaos].

Fixture provenance: the templates are the shipped files, and what each must
load is counted from its YAML. The series carry the labels their exporters
declare: prometheus-community/postgres_exporter (collector/pg_locks.go,
pg_replication.go, pg_stat_user_tables.go, and the ``server`` label of its older
queries) and gesellix/couchdb-prometheus-exporter (lib/exporter.go).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

import nthlayer_generate.alerts
from nthlayer_generate.alerts import AlertTemplateLoader
from nthlayer_generate.alerts.models import AlertRule
from nthlayer_generate.alerts.validator import SHORT_LIVED_ALERTS
from nthlayer_generate.validation.promtool import PromtoolStatus, run_rule_tests

TEMPLATES = Path(nthlayer_generate.alerts.__file__).parent / "templates"
SHIPPED = sorted(TEMPLATES.rglob("*.yaml"))
# A collection-time list that came out empty would skip its tests, not fail them.
assert SHIPPED

DAY = 24 * 60 * 60


@pytest.mark.parametrize("path", SHIPPED, ids=lambda p: p.stem)
def test_every_alert_in_a_template_loads(path: Path) -> None:
    """The loader skips a rule it cannot read with only a log line."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    expected = [rule["alert"] for group in raw["groups"] for rule in group["rules"]]
    assert expected

    alerts = AlertTemplateLoader().load_technology(path.stem)
    assert [alert.name for alert in alerts] == expected
    assert {alert.category for alert in alerts} == {path.parent.name}


def _as_generated(technology: str) -> list[dict[str, Any]]:
    """The technology's rules as generate writes them."""
    return [
        rule.customize_for_service("api", "t", "critical").validate_and_fix()[0].to_prometheus()
        for rule in AlertTemplateLoader().load_technology(technology)
    ]


@pytest.mark.parametrize("path", SHIPPED, ids=lambda p: p.stem)
def test_prometheus_accepts_every_generated_rule(path: Path) -> None:
    """One expression that does not parse makes Prometheus refuse the whole file."""
    group = {"name": "g", "rules": _as_generated(path.stem)}
    loads = {"expr": "vector(1)", "eval_time": "0m", "exp_samples": [{"labels": "{}", "value": 1}]}
    result = run_rule_tests([group], [{"interval": "1m", "promql_expr_test": [loads]}])
    assert result.status is PromtoolStatus.PASSED, result


@pytest.mark.parametrize("groups", ["", " []", "\n- name: X\n  rules:", "\n- name: X\n  rules: []"])
def test_a_template_with_no_rules_loads_as_no_alerts(tmp_path: Path, groups: str) -> None:
    (tmp_path / "c").mkdir()
    (tmp_path / "c" / "x.yaml").write_text(f"groups:{groups}\n", encoding="utf-8")
    assert AlertTemplateLoader(tmp_path).load_technology("x") == []


def test_the_runbook_link_escapes_the_alert_name() -> None:
    """Upstream names carry ``/``, ``%`` and ``>``, which a URL path cannot."""
    alert = AlertRule(name="ListErrors/watch(>80%)", expr="up == 0", severity="warning")
    customized = alert.customize_for_service("api", "t", "critical", runbook_url="https://rb")
    assert customized.annotations["runbook"] == "https://rb/api/ListErrors%2Fwatch%28%3E80%25%29"


TARGET = 'instance="db:9187",job="pg"'
TABLE = f'{TARGET},datname="shop",schemaname="public",relname="orders"'
SERVER = ',server="db:5432"'
# postgres_exporter put "server" on every series up to 0.12, then moved its
# metrics one by one to collectors without it, the settings only in 0.20:
# (label on the settings, label on the locks).
LABEL_LAYOUTS = {"every": (SERVER, SERVER), "settings": (SERVER, ""), "none": ("", "")}
assert LABEL_LAYOUTS


def _fires(technology: str, alert: str, series: dict[str, str], *, step: str) -> bool:
    """Whether ``alert`` fires, as generate writes it, within 30 steps."""
    rules = [rule for rule in _as_generated(technology) if rule["alert"] == alert]
    assert len(rules) == 1
    query = f'count_over_time(ALERTS{{alertname="{alert}",alertstate="firing"}}[30d]) > bool 0'

    def outcome(samples: list[dict[str, Any]]) -> bool:
        test = {
            "interval": step,
            "input_series": [{"series": s, "values": v} for s, v in series.items()],
            "promql_expr_test": [
                {
                    "expr": f"max({query})",
                    "eval_time": f"{30 * int(step[:-1])}{step[-1]}",
                    "exp_samples": samples,
                }
            ],
        }
        result = run_rule_tests([{"name": "g", "rules": rules}], [test], evaluation_interval=step)
        assert result.status is not PromtoolStatus.UNAVAILABLE, result
        return result.status is PromtoolStatus.PASSED

    fired, quiet = outcome([{"labels": "{}", "value": 1}]), outcome([])
    assert fired != quiet
    return fired


@pytest.mark.parametrize("layout", LABEL_LAYOUTS)
@pytest.mark.parametrize(
    # 64 locks for each of 100 connections: 20% is 1280, on one server.
    ("locks", "fires"),
    [((1300, 0), True), ((1200, 0), False), ((700, 700), False)],
)
def test_the_postgres_locks_alert(locks: tuple[int, int], fires: bool, layout: str) -> None:
    on_settings, on_locks = LABEL_LAYOUTS[layout]
    series = {}
    for instance, count in zip(("db1:9187", "db2:9187"), locks, strict=True):
        target = f'instance="{instance}",job="pg"'
        lock = f'{target}{on_locks},datname="shop",mode="rowexclusivelock"'
        series |= {
            f"pg_locks_count{{{lock}}}": f"{count}x30",
            f"pg_settings_max_locks_per_transaction{{{target}{on_settings}}}": "64x30",
            f"pg_settings_max_connections{{{target}{on_settings}}}": "100x30",
        }
    assert _fires("postgres", "PostgresqlTooManyLocksAcquired", series, step="1m") is fires


# pg_replication_is_replica never had "server"; the slots lost it in 0.20.
@pytest.mark.parametrize("server", [SERVER, ""], ids=["server on slots", "none"])
@pytest.mark.parametrize(("replica", "fires"), [(0, True), (1, False)])
def test_the_postgres_unused_slot_alert(replica: int, fires: bool, server: str) -> None:
    """Beside another instance that is a primary with no slot: not that one's."""
    slot = f'{TARGET}{server},slot_name="standby",database="shop"'
    series = {
        f"pg_replication_slots_active{{{slot}}}": "0x30",
        f"pg_replication_is_replica{{{TARGET}}}": f"{replica}x30",
        'pg_replication_is_replica{instance="other:9187",job="pg"}': "0x30",
    }
    assert _fires("postgres", "PostgresqlUnusedReplicationSlot", series, step="1m") is fires


@pytest.mark.parametrize(
    ("alert", "metric"),
    [
        ("PostgresqlTableNotAutoVacuumed", "pg_stat_user_tables_last_autovacuum"),
        ("PostgresqlTableNotAutoAnalyzed", "pg_stat_user_tables_last_autoanalyze"),
    ],
)
@pytest.mark.parametrize(
    ("last_run", "fires"),
    [(1, True), (25 * DAY, False), (0, False)],
    ids=["old", "recent", "never"],
)
def test_the_postgres_vacuum_alerts(alert: str, metric: str, last_run: int, fires: bool) -> None:
    """The clock starts at 0 and runs 30 days; the exporter writes 0 for "never"."""
    series = {f"{metric}{{{TABLE}}}": f"{last_run}x30"}
    assert _fires("postgres", alert, series, step="1d") is fires


@pytest.mark.parametrize(("values", "fires"), [("0x9 1x20", True), ("1x30", False)])
def test_a_postgres_failover_alerts_after_the_raised_duration(values: str, fires: bool) -> None:
    """generate raises ``for: 0m`` to 1m, which a one-minute window cannot outlast."""
    series = {f"pg_replication_is_replica{{{TARGET}}}": values}
    assert _fires("postgres", "PostgresqlReplicationRoleChanged", series, step="1m") is fires


@pytest.mark.parametrize(("errors", "fires"), [(6, True), (4, False)])
def test_the_couchdb_error_ratio_can_match(errors: int, fires: bool) -> None:
    """Two 5xx codes together against 5% of 100 requests a minute."""
    node = 'instance="c:9984",job="couchdb",node_name="n1"'
    series = {
        f'couchdb_httpd_status_codes{{{node},code="500"}}': f"0+{errors / 2:g}x30",
        f'couchdb_httpd_status_codes{{{node},code="503"}}': f"0+{errors / 2:g}x30",
        f'couchdb_httpd_status_codes{{{node},code="200"}}': "0+94x30",
        f"couchdb_httpd_requests{{{node}}}": "0+100x30",
    }
    assert _fires("couchdb", "Couchdb5xxErrorRatioHigh", series, step="1m") is fires


def _shipped_with_zero_for() -> dict[str, str]:
    """Each alert upstream gives ``for: 0m``, and its expression."""
    return {
        rule["alert"]: rule["expr"]
        for path in SHIPPED
        for group in yaml.safe_load(path.read_text(encoding="utf-8"))["groups"]
        for rule in group["rules"]
        if rule["for"] == "0m"
    }


# The uptime or start time that Lusitaniae/apache_exporter, node_exporter,
# percona/mongodb_exporter, mysqld_exporter and postgres_exporter
# (collector/pg_postmaster.go) expose. HostRebooted and
# MongodbInstanceRecentlyRestarted last longer than a minute, so generate raises
# them and they still fire; the other three keep their zero.
RESTARTS = {
    "ApacheRestart": ("apache", "apache_uptime_seconds_total", "uptime"),
    "HostRebooted": ("host", "node_boot_time_seconds", "started"),
    "MongodbInstanceRecentlyRestarted": ("mongodb", "mongodb_ss_uptime", "uptime"),
    "MysqlRestarted": ("mysql", "mysql_global_status_uptime", "uptime"),
    "PostgresqlRestarted": ("postgres", "pg_postmaster_start_time_seconds", "started"),
}
assert RESTARTS


@pytest.mark.parametrize("alert", RESTARTS)
def test_a_restart_alert_fires(alert: str) -> None:
    """At minute 5 the process restarts: its uptime is 0, or its start is 300 s."""
    technology, metric, kind = RESTARTS[alert]
    values = "9000+60x4 0+60x24" if kind == "uptime" else "-9000x4 300x24"
    series = {f'{metric}{{instance="i",job="j"}}': values}
    assert _fires(technology, alert, series, step="1m")


def test_every_shipped_restart_alert_is_tested() -> None:
    clock = re.compile("uptime|postmaster_start|boot_time")
    assert {name for name, expr in _shipped_with_zero_for().items() if clock.search(expr)} == set(
        RESTARTS
    )


@pytest.mark.parametrize(
    ("technology", "alert", "series", "values"),
    [
        ("coredns", "CorednsPanicCount", "coredns_panics_total", "0x9 1x20"),
        ("redis", "RedisReplicationBroken", "redis_connected_slaves", "2x9 1x20"),
    ],
)
@pytest.mark.parametrize(("step", "fires"), [("15s", True), ("30s", True), ("1m", False)])
def test_an_event_in_a_one_minute_window_fires(
    technology: str, alert: str, series: str, values: str, step: str, fires: bool
) -> None:
    """At a one-minute scrape the window holds one sample, as the docs say."""
    labelled = {f'{series}{{instance="i",job="j"}}': values}
    assert _fires(technology, alert, labelled, step=step) is fires


@pytest.mark.parametrize(
    ("alert", "step", "fires"),
    [
        ("CassandraHintsCount", "10s", True),
        ("CassandraHintsCount", "15s", False),
        ("CassandraStorageExceptions(criteo)", "20s", True),
        ("CassandraStorageExceptions(criteo)", "30s", False),
    ],
)
def test_two_alerts_need_a_shorter_scrape_interval(alert: str, step: str, fires: bool) -> None:
    """They count changes in the minute; the counter rises at every scrape."""
    name = {
        "CassandraHintsCount": "org:apache:cassandra:metrics:storage:totalhints:count",
        "CassandraStorageExceptions(criteo)": (
            "org:apache:cassandra:metrics:storage:exceptions:count"
        ),
    }[alert]
    series = {f'cassandra_stats{{instance="i",job="j",name="{name}"}}': "0+1x30"}
    assert _fires("cassandra", alert, series, step=step) is fires


def test_the_short_lived_alerts_are_the_ones_that_keep_their_zero() -> None:
    """A single event leaves such a window before a ``for: 1m`` is over."""
    short = {
        name
        for name, expr in _shipped_with_zero_for().items()
        if re.search(r"\[(1m|[1-5]?\ds|60s)\]", expr)
    }
    assert short
    generated = {
        rule["alert"]: rule["for"] for path in SHIPPED for rule in _as_generated(path.stem)
    }
    assert {name: generated[name] for name in short} == dict.fromkeys(short, "0m")
    # Nothing else keeps a zero but the restarts that last a minute.
    kept = {name for name, duration in generated.items() if duration == "0m"}
    assert kept - short == {"ApacheRestart", "MysqlRestarted", "PostgresqlRestarted"}
    assert kept == SHORT_LIVED_ALERTS


@pytest.mark.parametrize(("values", "fires"), [("1x9 0 1x19", False), ("1x9 0x20", True)])
def test_a_single_bad_scrape_does_not_page(values: str, fires: bool) -> None:
    """Why every other ``for: 0m`` is raised."""
    series = {'haproxy_up{instance="i",job="j"}': values}
    assert _fires("haproxy", "HaproxyDown", series, step="1m") is fires
