"""An SLO panel plots the series the recording rules write for that SLO (opensrm-z3lx).

A panel for an SLO with no query of its own used to guess one from the SLO's
name; a manifest's SLO carries no name in the panel spec, so every guess fell
through to the service's request rate, plotted under the SLO's title. The
checks here read the dashboard and the recording rules built from the same
shipped manifest and match one against the other: the expected series comes
from the rule file, not from the code that picks the panel's query.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from nthlayer_common.manifest import ManifestLoadError

from nthlayer_generate.dashboards.manifest_builder import build_dashboard_from_manifest
from nthlayer_generate.recording_rules.manifest_builder import (
    build_recording_rules_from_manifest,
)

from ._corpus import EX, LEGACY, SRM_V1, V2, V2_EXAMPLES, _load, manifest_id

# A panel that plots a recorded series is "<selector> * 100", or
# "(1 - <selector>) * 100" for a bad fraction (error_rate, judgment).
_BAD_FRACTION = ("(1 - ", ") * 100")
_GOOD_FRACTION = ("", " * 100")


def _loads(path: Path) -> bool:
    try:
        _load(path)
    except ManifestLoadError:
        return False
    return True


CASES = [p for p in SRM_V1 + LEGACY + V2 if _loads(p)]
# Collection-time guard: an empty list would collect no case and stay green.
assert CASES
assert len(CASES) >= len(SRM_V1)


def _panels(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    return dashboard.get("dashboard", dashboard).get("panels", [])


def _split_selector(selector: str) -> tuple[str, dict[str, str]]:
    """``metric{a="x",b="y"}`` -> ``("metric", {"a": "x", "b": "y"})``."""
    metric, _, body = selector.partition("{")
    matchers = {}
    for pair in body.removesuffix("}").split(","):
        key, _, value = pair.partition("=")
        matchers[key] = value.removeprefix('"').removesuffix('"')
    return metric, matchers


def _recorded_selector(expr: str) -> str | None:
    for prefix, suffix in (_BAD_FRACTION, _GOOD_FRACTION):
        if expr.startswith(prefix) and expr.endswith(suffix):
            inner = expr[len(prefix) : len(expr) - len(suffix)]
            if "{" in inner and "(" not in inner:
                return inner
    return None


def _slo_panel_exprs(manifest: Any) -> dict[str, str]:
    """SLO name -> its panel's query, for every SLO that has a panel."""
    names = {slo.name for slo in manifest.slos}
    return {
        p["title"]: p["targets"][0]["expr"]
        for p in _panels(build_dashboard_from_manifest(manifest))
        if p.get("title") in names and p.get("targets")
    }


@pytest.mark.parametrize("path", CASES, ids=[manifest_id(p) for p in CASES])
def test_every_slo_panel_without_its_own_query_plots_a_recorded_series(path: Path) -> None:
    manifest = _load(path)
    own_query = {slo.name for slo in manifest.slos if slo.indicator_query}
    records = [
        (rule.record, rule.labels or {})
        for group in build_recording_rules_from_manifest(manifest)
        for rule in group.rules
    ]

    for slo_name, expr in _slo_panel_exprs(manifest).items():
        if slo_name in own_query:
            continue
        selector = _recorded_selector(expr)
        assert selector is not None, f"{slo_name}: {expr} is not a recorded series"
        metric, matchers = _split_selector(selector)
        assert any(
            record == metric and all(labels.get(k) == v for k, v in matchers.items())
            for record, labels in records
        ), f"{slo_name}: no recording rule writes {selector}"


def test_the_corpus_has_slo_panels_on_recorded_series() -> None:
    # Guards the parametrized check above against passing on nothing.
    checked = 0
    for path in CASES:
        manifest = _load(path)
        own_query = {slo.name for slo in manifest.slos if slo.indicator_query}
        checked += sum(1 for name in _slo_panel_exprs(manifest) if name not in own_query)
    assert checked >= 30  # 41 when written


def test_a_latency_slo_panel_plots_its_latency_ratio_not_the_request_rate() -> None:
    # examples/services/payment-api.yaml declares SLO latency-p99 with no query.
    exprs = _slo_panel_exprs(_load(EX / "services" / "payment-api.yaml"))

    assert exprs["latency-p99"] == (
        'slo:latency:ratio{service="payment-api",slo="latency-p99"} * 100'
    )


def test_an_error_rate_panel_plots_the_good_fraction() -> None:
    # The canned error_rate ratio is failed/total; the objective is the good
    # fraction, so the panel plots 1 minus it, as the error budget does.
    manifest = _load(EX / "opensrm" / "api-critical.reliability.yaml")
    error_rate = [s.name for s in manifest.slos if s.slo_type == "error_rate"]
    assert error_rate
    exprs = _slo_panel_exprs(manifest)

    for name in error_rate:
        assert exprs[name].startswith("(1 - slo:error_rate:ratio{"), exprs[name]


def test_a_v2_judgment_panel_reads_against_its_floor() -> None:
    # spec/v2/examples/service-manifest-full.yaml: maximum_reversal_rate 0.05,
    # so at least 95% of decisions stand; the panel plots the share that do.
    manifest = _load(V2_EXAMPLES / "service-manifest-full.yaml")
    panel = next(
        p
        for p in _panels(build_dashboard_from_manifest(manifest))
        if p.get("title") == "payment-service-reversal_rate"
    )

    assert panel["targets"][0]["expr"] == (
        '(1 - ai_gate:reversal_rate:ratio{service="payment-service"}) * 100'
    )
    assert panel["description"] == "Target: 95.0%"


def test_an_own_query_error_rate_panel_plots_its_good_ratio(tmp_path: Path) -> None:
    # No shipped manifest has an error_rate SLO with its own queries, so this
    # one is the shipped v2 worker example with its success-rate SLO rewritten
    # to OpenSLO's {bad, total} ratioMetric (OpenSLO v1 RatioMetric: good or
    # bad, plus total). Its own-query record, slo:sli:ratio, is good/total
    # (nthlayer-common fills good = total - bad), so the panel plots it as
    # is, not 1 minus it as the canned error_rate ratio.
    source = (V2_EXAMPLES / "services" / "worker.yaml").read_text()
    for old, new in (
        ("name: reconciliation-success-rate", "name: reconciliation-error-rate"),
        (
            "good:\n                metricSource:\n                  type: Prometheus\n"
            "                  spec:\n                    query: sum(rate(reconciliation_jobs_total"
            '{outcome="success"}[5m]))',
            "bad:\n                metricSource:\n                  type: Prometheus\n"
            "                  spec:\n                    query: sum(rate(reconciliation_jobs_total"
            '{outcome="failure"}[5m]))',
        ),
    ):
        assert source.count(old) == 1, old
        source = source.replace(old, new)
    manifest_file = tmp_path / "worker.yaml"
    manifest_file.write_text(source)
    manifest = _load(manifest_file)
    (slo,) = [s for s in manifest.slos if s.name == "reconciliation-error-rate"]
    assert slo.bad_query and not slo.good_query

    exprs = _slo_panel_exprs(manifest)

    assert exprs["reconciliation-error-rate"] == (
        'slo:sli:ratio{service="invoice-reconciler",slo="reconciliation-error-rate"} * 100'
    )
