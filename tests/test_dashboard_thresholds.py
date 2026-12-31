"""A panel is coloured by the limits its template gives (opensrm-ehc9y).

A panel that states none gets Grafana's default, green and then red from 80
(thresholds' defaultValue in public/app/core/components/OptionsUI/registry.tsx,
v11.4.0): a service whose pods were all ready was red. In the JSON, the lowest
step has no value (null is -Infinity) and the steps ascend:
https://grafana.com/docs/grafana/latest/panels-visualizations/configure-thresholds/
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_dashboard_units import TEMPLATES, _build, _defaults, _legacy

from nthlayer_generate.dashboards.panel_spec import PanelType
from nthlayer_generate.dashboards.sdk_adapter import SDKAdapter
from nthlayer_generate.dashboards.templates import IntentBasedTemplate, get_template


def _steps(panel: dict[str, Any]) -> list[tuple[float | None, str]] | None:
    thresholds = _defaults(panel).get("thresholds")
    if thresholds is None:
        return None
    assert thresholds["mode"] == "absolute"
    return [(step["value"], step["color"]) for step in thresholds["steps"]]


def _built_steps(builder: Any) -> list[tuple[float | None, str]]:
    return [(s.value, s.color) for s in builder.build().field_config.defaults.thresholds.steps]


def _drawn(panel: dict[str, Any]) -> Any:
    return _defaults(panel).get("custom", {}).get("thresholdsStyle")


def test_a_kubernetes_panel_keeps_its_thresholds_and_decimals(tmp_path: Path) -> None:
    panels = _build(tmp_path, _legacy("kubernetes"))
    readiness = panels["Pod Readiness"]
    assert _steps(readiness) == [(None, "red"), (80, "yellow"), (100, "green")]
    assert _defaults(readiness)["decimals"] == 0
    restarts = panels["Container Restarts"]
    assert _steps(restarts) == [(None, "green"), (1, "yellow"), (3, "red")]
    assert _defaults(restarts)["decimals"] == 0
    assert _drawn(restarts) == {"mode": "dashed"}  # Grafana draws none otherwise
    assert _steps(panels["OOM Kills"]) == [(None, "green"), (1, "red")]
    assert _defaults(panels["OOM Kills"])["decimals"] == 0


def test_a_kubernetes_count_is_a_count_not_a_rate(tmp_path: Path) -> None:
    """A rate of one restart in 15 minutes is 0.001: shown as 0, below every limit."""
    panels = _build(tmp_path, _legacy("kubernetes"))
    service = 'service="kubernetes"'
    restarts = f"kube_pod_container_status_restarts_total{{{service}}}"
    assert [target["expr"] for target in panels["Container Restarts"]["targets"]] == [
        f"sum(increase({restarts}[15m])) by (pod)"
    ]
    assert [target["expr"] for target in panels["OOM Kills"]["targets"]] == [
        f"sum(increase({restarts}[1h]) * on (namespace, pod, container) "
        f'kube_pod_container_status_last_terminated_reason{{{service},reason="OOMKilled"}}) '
        f"or sum(increase({restarts}[1h])) * 0"
    ]


def test_grafana_chooses_the_decimals_of_bytes(tmp_path: Path) -> None:
    """It scales them first, so with none 1.5 GiB would read 2 GiB."""
    panels = _build(tmp_path, _legacy("kubernetes"))
    for title in ("Memory Usage", "Network I/O", "Disk I/O"):
        assert _defaults(panels[title])["unit"] in ("bytes", "Bps")
        assert "decimals" not in _defaults(panels[title])


def test_a_line_with_no_limit_has_no_thresholds(tmp_path: Path) -> None:
    usage = _build(tmp_path, _legacy("kubernetes"))["CPU Usage"]
    assert (_steps(usage), _drawn(usage)) == (None, None)
    assert _defaults(usage)["decimals"] == 2


@pytest.mark.parametrize(
    ("technology", "title", "steps"),
    [
        ("redis", "Cache Hit Rate", [(None, "yellow"), (90, "green")]),
        ("postgresql", "Cache Hit Ratio", [(None, "yellow"), (99, "green")]),
        (
            "elasticsearch",
            "Cluster Health Status",
            [(None, "green"), (1, "yellow"), (2, "red")],
        ),
        ("etcd", "Has Leader", [(None, "red"), (1, "green")]),
        # Neither good nor bad, however large.
        ("redis", "Total Keys", [(None, "text")]),
        ("postgresql", "Database Size", [(None, "text")]),
        ("consul", "Raft Leader", [(None, "text")]),
        # Bad when high, which is Grafana's default.
        ("mysql", "Connection Pool Utilization", None),
        ("elasticsearch", "JVM Heap Usage", None),
    ],
)
def test_a_dependency_panel_is_coloured_by_what_it_describes(
    tmp_path: Path, technology: str, title: str, steps: list[tuple[float | None, str]] | None
) -> None:
    # No exporter is known for these two, so the user names the metric.
    named = {"etcd": "etcd.has_leader", "consul": "consul.raft_state_leader"}
    options = {}
    if technology in named:
        options["custom_metric_overrides"] = {named[technology]: "has_leader"}
    panels = _build(tmp_path, _legacy(technology), **options)
    assert _steps(panels[title]) == steps


@pytest.mark.parametrize("technology", ["http", "stream", "worker"])
def test_availability_is_green_when_high(technology: str) -> None:
    """Read from the template: the health row leaves this panel out."""
    (panel,) = [p for p in get_template(technology).get_panels("shop") if p.title == "Availability"]
    built = SDKAdapter.create_stat_panel(
        panel.title, query=SDKAdapter.create_prometheus_query("up"), thresholds=panel.thresholds
    )
    assert _built_steps(built) == [(None, "red"), (95, "yellow"), (99, "green")]


def test_each_percentage_states_its_limits_or_fills_up() -> None:
    """Red from 80 is right for what fills up. A new one belongs in this list."""
    found = {
        (template.name, spec.title): bool(spec.thresholds)
        for template in map(get_template, TEMPLATES)
        if isinstance(template, IntentBasedTemplate)
        for spec in template.get_panel_specs()
        if spec.panel_type in (PanelType.GAUGE, PanelType.STAT) and spec.unit == "percent"
    }
    assert found == {
        ("elasticsearch", "JVM Heap Usage"): False,
        ("http", "Availability"): True,
        ("mysql", "Connection Pool Utilization"): False,
        ("postgresql", "Cache Hit Ratio"): True,
        ("postgresql", "Connection Pool Utilization"): False,
        ("redis", "Cache Hit Rate"): True,
        ("stream", "Availability"): True,
        ("worker", "Availability"): True,
    }


def test_the_steps_are_sorted_and_the_lowest_has_no_value() -> None:
    steps = [{"value": 5, "color": "red"}, {"value": 1, "color": "green"}]
    panel = SDKAdapter.create_gauge_panel("g", thresholds=steps)
    assert _built_steps(panel) == [(None, "green"), (5, "red")]
    assert steps[0]["value"] == 5  # the template's own list is left alone
