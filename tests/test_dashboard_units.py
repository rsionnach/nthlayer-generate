"""Every panel says what it measures, and its query is on that scale (opensrm-v5t1).

Grafana's ``percent`` is 0-100 and ``percentunit`` 0-1
(https://grafana.com/docs/grafana/latest/panels-visualizations/configure-standard-options/#unit).
A Prometheus metric names its base unit, seconds or bytes
(https://prometheus.io/docs/practices/naming/).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from golden._corpus import V2_EXAMPLES
from nthlayer_common.manifest import load_manifest

from nthlayer_generate.dashboards.manifest_builder import ManifestDashboardBuilder
from nthlayer_generate.dashboards.templates import (
    TECHNOLOGY_TEMPLATES,
    IntentBasedTemplate,
    get_template,
)

TEMPLATES = sorted(TECHNOLOGY_TEMPLATES)
assert TEMPLATES


def _panels(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """Every panel that queries something, by descent into rows."""
    found = []
    for panel in dashboard.get("panels", []):
        found += _panels(panel)
        if panel.get("targets"):
            found.append(panel)
    return found


def _defaults(panel: dict[str, Any]) -> dict[str, Any]:
    return panel["fieldConfig"]["defaults"]


def _build(tmp_path: Path, manifest: dict[str, Any], **options: Any) -> dict[str, dict[str, Any]]:
    path = tmp_path / "service.yaml"
    path.write_text(yaml.safe_dump(manifest), encoding="utf-8")
    loaded = load_manifest(path, suppress_deprecation_warning=True)
    dashboard = ManifestDashboardBuilder(loaded, **options).build()["dashboard"]
    return {panel["title"]: panel for panel in _panels(dashboard)}


def _legacy(*databases: str, **service: Any) -> dict[str, Any]:
    """The legacy format is the one that names a dependency's technology."""
    entries = [{"name": f"{d}-main", "type": d} for d in databases]
    return {
        "service": {"name": "shop", "team": "t", "tier": "high", "type": "api", **service},
        "resources": [{"kind": "Dependencies", "name": "deps", "spec": {"databases": entries}}],
    }


def test_each_technology_panel_carries_its_unit(tmp_path: Path) -> None:
    panels = _build(tmp_path, _legacy("postgresql", "redis", "mysql", "elasticsearch"))
    units = {title: _defaults(panel).get("unit") for title, panel in panels.items()}
    assert units["Error Rate"] == "percent"
    assert units["Request Rate"] == "reqps"
    assert units["Request Latency (p95)"] == "s"
    assert units["Database Size"] == "bytes"  # a stat
    assert units["Cache Hit Rate"] == "percent"  # a gauge
    assert units["Connected Clients"] == "short"
    assert None not in units.values()


def test_a_gauge_runs_over_its_whole_scale(tmp_path: Path) -> None:
    """Without a maximum, Grafana draws a gauge up to the largest value it saw."""
    panels = _build(tmp_path, _legacy("postgresql", "redis", "elasticsearch"))
    gauges = [panel for panel in panels.values() if panel["type"] == "gauge"]
    assert len(gauges) == 4
    for panel in gauges:
        assert (_defaults(panel)["min"], _defaults(panel)["max"]) == (0, 100)


@pytest.mark.parametrize("technology", TEMPLATES)
def test_a_percent_panel_plots_0_to_100(technology: str) -> None:
    template = get_template(technology)
    if isinstance(template, IntentBasedTemplate):
        queries = [(s, q.query_template) for s in template.get_panel_specs() for q in s.queries]
    else:
        queries = [(p, target.expr) for p in template.get_panels() for target in p.targets]
    assert queries
    for panel, query in queries:
        assert query.rstrip().endswith("* 100") == (panel.unit == "percent"), panel.title


def test_a_ratio_plotted_0_to_1_is_a_percentunit(tmp_path: Path) -> None:
    """HAProxy's error rate is the one template panel left as a fraction."""
    options = {"custom_metric_overrides": {"haproxy.http_responses_total": "lb_responses_total"}}
    panel = _build(tmp_path, _legacy("haproxy"), **options)["Error Rate"]
    assert "lb_responses_total" in panel["targets"][0]["expr"]
    assert not panel["targets"][0]["expr"].endswith("* 100")
    assert _defaults(panel)["unit"] == "percentunit"


def test_a_template_with_fixed_metrics_keeps_its_units(tmp_path: Path) -> None:
    """The Kubernetes template writes its panels itself, without an intent."""
    panels = _build(tmp_path, _legacy("kubernetes"))
    readiness = panels["Pod Readiness"]
    assert readiness["type"] == "gauge"
    assert readiness["targets"][0]["expr"].endswith("* 100")
    scale = {key: _defaults(readiness)[key] for key in ("unit", "min", "max")}
    assert scale == {"unit": "percent", "min": 0, "max": 100}
    assert _defaults(panels["Memory Usage"])["unit"] == "bytes"


@pytest.mark.parametrize(
    ("service_type", "units"),
    [
        (
            "api",
            {"Request Rate": "reqps", "Error Rate": "percent", "Request Latency (p95)": "s"},
        ),
        (
            "stream",
            {"Event Rate": "short", "Error Rate": "percent", "Processing Latency (p95)": "s"},
        ),
        (
            "worker",
            {
                "Notification Rate": "short",
                "Error Rate": "percent",
                "Processing Latency (p95)": "s",
            },
        ),
    ],
)
def test_the_health_panels_without_intents_carry_their_units(
    tmp_path: Path, service_type: str, units: dict[str, str]
) -> None:
    manifest = _legacy(type=service_type)
    panels = _build(tmp_path, manifest, use_intent_templates=False)
    assert {title: _defaults(panel)["unit"] for title, panel in panels.items()} == units


def _query(query: str) -> dict[str, Any]:
    return {"metricSource": {"type": "Prometheus", "spec": {"query": query}}}


def _v2(name: str, indicator: dict[str, Any], **objective: Any) -> dict[str, Any]:
    """The spec's v2 stream example with one inline OpenSLO SLO of its own."""
    doc = yaml.safe_load((V2_EXAMPLES / "services" / "stream.yaml").read_text(encoding="utf-8"))
    doc["spec"]["slo"] = [
        {
            "apiVersion": "openslo/v1",
            "kind": "SLO",
            "metadata": {"name": name},
            "spec": {
                "service": doc["spec"]["service"]["name"],
                "indicator": {"metadata": {"name": name}, "spec": indicator},
                "timeWindow": [{"duration": "30d", "isRolling": True}],
                "objectives": [{"target": 0.99, **objective}],
            },
        }
    ]
    return doc


def test_an_slo_of_good_and_total_queries_plots_a_percentage(tmp_path: Path) -> None:
    """It is read against "Target: 99.0%", as the recorded SLOs are."""
    ratio = {"counter": True, "good": _query("sum(up) or vector(0)"), "total": _query("count(up)")}
    panel = _build(tmp_path, _v2("probes", {"ratioMetric": ratio}))["probes"]
    assert panel["description"] == "Target: 99.0%"
    assert panel["targets"][0]["expr"] == "((sum(up) or vector(0)) / (count(up))) * 100"
    assert _defaults(panel)["unit"] == "percent"


def test_a_recorded_slo_is_a_percentage(tmp_path: Path) -> None:
    """nthlayer-common composes no query for bad and total, so the panel reads
    the 0-1 series the recording rules write."""
    ratio = {"counter": True, "bad": _query("sum(up == 0)"), "total": _query("count(up)")}
    panel = _build(tmp_path, _v2("probes", {"ratioMetric": ratio}))["probes"]
    assert panel["targets"][0]["expr"].startswith("slo:sli:ratio{")
    assert panel["targets"][0]["expr"].endswith("} * 100")
    assert _defaults(panel)["unit"] == "percent"


def test_an_slo_of_one_query_is_plotted_as_written(tmp_path: Path) -> None:
    """The query may be a duration or a rate, and nothing says which."""
    query = "max(stream_consumer_lag_seconds)"
    indicator = {"thresholdMetric": _query(query)}
    doc = _v2("throughput", indicator, op="gte", value=30)
    panel = _build(tmp_path, doc)["throughput"]
    assert panel["targets"][0]["expr"] == query
    assert "unit" not in _defaults(panel)


P99 = "histogram_quantile(0.99, sum by (le) (rate(rpc_seconds_bucket[5m])))"


def test_a_v2_query_beside_a_bad_ratio_is_plotted_as_written(tmp_path: Path) -> None:
    """The SLO has a ratio, but its panel plots the other query."""
    ratio = {"counter": True, "bad": _query("sum(up == 0)"), "total": _query("count(up)")}
    doc = _v2("probes", {"ratioMetric": ratio, "query": P99})
    panel = _build(tmp_path, doc)["probes"]
    assert panel["targets"][0]["expr"] == P99
    assert "unit" not in _defaults(panel)


def test_a_legacy_query_beside_a_success_ratio_is_plotted_as_written(tmp_path: Path) -> None:
    manifest = _legacy()
    ratio = {"good_query": "sum(up)", "total_query": "count(up)"}
    spec = {"objective": 99, "indicator": {"query": P99}, "indicators": [{"success_ratio": ratio}]}
    manifest["resources"].append({"kind": "SLO", "name": "latency", "spec": spec})
    panel = _build(tmp_path, manifest)["latency"]
    assert panel["targets"][0]["expr"] == P99
    assert "unit" not in _defaults(panel)


@pytest.mark.parametrize(
    ("intent", "metric", "title", "unit"),
    [
        ("http.request_duration", "rpc_duration_seconds_bucket", "Request Latency (p95)", "s"),
        # OpenTelemetry's older HTTP metric, in milliseconds.
        ("http.request_duration", "http_server_duration_bucket", "Request Latency (p95)", "short"),
        ("http.request_duration", "rpc_milliseconds_bucket", "Request Latency (p95)", "short"),
        ("redis.memory", "cache_memory_bytes", "Redis Memory Usage", "bytes"),
        ("redis.memory", "cache_memory_megabytes", "Redis Memory Usage", "short"),
        ("redis.memory", "redis_used_memory", "Redis Memory Usage", "short"),
        ("mongodb.query_duration", "db_seconds_bucket", "MongoDB Query Duration (p95)", "ms"),
        (
            "mongodb.query_duration",
            "db_milliseconds_bucket",
            "MongoDB Query Duration (p95)",
            "short",
        ),
        ("mongodb.query_duration", "db_latency_bucket", "MongoDB Query Duration (p95)", "short"),
        ("nats.bytes", "nats_in_bytes", "Bytes/sec", "Bps"),
        ("nats.bytes", "nats_in_megabytes", "Bytes/sec", "short"),
        ("nats.bytes", "nats_in_traffic", "Bytes/sec", "short"),
        # A count of messages.
        ("kafka.consumer_lag", "kafka_consumergroup_lag", "Kafka Consumer Lag", "short"),
        # A ratio or a rate is one whatever the metric is called.
        ("http.requests_total", "hits", "Error Rate", "percent"),
        ("http.requests_total", "hits", "Request Rate", "reqps"),
    ],
)
def test_a_time_or_size_unit_needs_a_metric_that_names_it(
    tmp_path: Path, intent: str, metric: str, title: str, unit: str
) -> None:
    manifest = _legacy("redis", "kafka", "mongodb", "nats")
    panel = _build(tmp_path, manifest, custom_metric_overrides={intent: metric})[title]
    assert metric in panel["targets"][0]["expr"]
    assert _defaults(panel)["unit"] == unit
