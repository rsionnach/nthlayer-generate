"""Every shipped alert template loads whole [opensrm-8qdb, opensrm-yaos].

Fixture provenance: the templates are the shipped files, and what each must
load is counted from its YAML. The series in the Postgres test carry the
labels postgres_exporter gives them: ``server`` on every one, the table's own
labels on pg_stat_user_tables, none of those on pg_settings.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

import nthlayer_generate.alerts
from nthlayer_generate.alerts import AlertTemplateLoader
from nthlayer_generate.alerts.models import AlertRule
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


@pytest.mark.parametrize(
    ("alert", "action", "setting"),
    [
        ("PostgresqlTableNotAutoVacuumed", "autovacuum", "vacuum"),
        ("PostgresqlTableNotAutoAnalyzed", "autoanalyze", "analyze"),
    ],
)
@pytest.mark.parametrize(("changed_rows", "fires"), [(40, False), (60, True)])
def test_the_postgres_vacuum_alerts_can_fire(
    alert: str, action: str, setting: str, changed_rows: int, fires: bool
) -> None:
    """Upstream's comparison matches no labels, so it never fired."""
    server = 'instance="db:9187",job="pg",server="db:5432"'
    table = f'{server},datname="shop",schemaname="public",relname="orders"'
    series = {
        f"pg_stat_user_tables_n_tup_del{{{table}}}": changed_rows,
        f"pg_stat_user_tables_n_tup_upd{{{table}}}": 0,
        f"pg_stat_user_tables_n_tup_hot_upd{{{table}}}": 0,
        f"pg_stat_user_tables_last_{action}{{{table}}}": 1,
        f"pg_settings_autovacuum_{setting}_threshold{{{server}}}": 50,
    }
    rules: dict[str, Any] = yaml.safe_load(
        (TEMPLATES / "databases/postgres.yaml").read_text(encoding="utf-8")
    )
    sample = [{"labels": "{}", "value": 1}] if fires else []
    test = {
        "interval": "1h",
        "input_series": [{"series": s, "values": f"{v}x300"} for s, v in series.items()],
        "promql_expr_test": [
            {
                "expr": f'count(ALERTS{{alertname="{alert}",alertstate="firing"}})',
                "eval_time": f"{11 * DAY}s",
                "exp_samples": sample,
            }
        ],
    }
    result = run_rule_tests(rules["groups"], [test], evaluation_interval="1h")
    assert result.status is PromtoolStatus.PASSED, result
