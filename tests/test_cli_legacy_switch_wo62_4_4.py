"""wo62.4.4's own fixes, beyond moving the commands onto nthlayer-common.

- opensrm-2ykh: validate-slo read spec.query / spec.objectives[0]...query,
  which no shipped legacy manifest has, so every SLO validated an empty query.
- wo62.4 D6: ownership passed getattr(context, "owner"), which ServiceContext
  never had, so the declared owner was always None.
- diff-envs must report, not raise, on a resource spec common's loader cannot
  read (opensrm-wo62.4.10), through common's ManifestLoadError since generate
  stopped catching AttributeError/TypeError (opensrm-wo62.4.29). The legacy
  path exited 0 on these.

Manifests are committed examples unless stated.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from golden._corpus import V2_EXAMPLES

from nthlayer_generate.cli.environments import diff_envs_command
from nthlayer_generate.cli.ownership import ownership_command
from nthlayer_generate.cli.validate_slo import (
    SLOValidationResult,
    extract_metric_names,
    validate_slo_command,
)

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


# =============================================================================
# opensrm-2ykh: validate-slo validates the SLO's real query
# =============================================================================


def test_validate_slo_checks_each_slos_indicator_query():
    """examples/services/payment-api.yaml: availability and latency-p95 carry
    spec.indicator.query; latency-p99 has none, so it is checked against its canned series. The
    legacy read gave "" for all."""
    seen: dict[str, str] = {}
    matchers: dict[str, str] = {}

    async def record(slo_name, query, prometheus_url=None, matcher=""):
        seen[slo_name] = query
        matchers[slo_name] = matcher
        return SLOValidationResult(slo_name=slo_name, query=query, metrics=[])

    with patch("nthlayer_generate.cli.validate_slo.validate_slo_metrics", side_effect=record):
        validate_slo_command(
            str(EXAMPLES / "services" / "payment-api.yaml"),
            output_format="json",
            prometheus_url="http://prometheus.invalid",
        )

    assert set(seen) == {
        "payment-api-availability",
        "payment-api-latency-p95",
        "payment-api-latency-p99",
    }
    # No query of its own: the canned series generate's rules count, asked
    # for this service (opensrm-ay7d); an own query is asked as written.
    assert matchers == {
        "payment-api-availability": "",
        "payment-api-latency-p95": "",
        "payment-api-latency-p99": '{service="payment-api"}',
    }
    assert extract_metric_names(seen["payment-api-latency-p99"]) == {
        "http_request_duration_seconds_bucket",
        "http_request_duration_seconds_count",
    }
    # ${service} is substituted by common's loader, and the metrics are real.
    assert 'service="payment-api"' in seen["payment-api-latency-p95"]
    assert extract_metric_names(seen["payment-api-availability"]) == {"http_requests"}
    assert extract_metric_names(seen["payment-api-latency-p95"]) == {
        "http_request_duration_seconds_bucket"
    }


# =============================================================================
# wo62.4 D6: ownership's declared owner is the manifest's ownership email
# =============================================================================


@pytest.mark.parametrize(
    ("path", "owner"),
    [
        # srm/v1 spec.ownership.email
        pytest.param(
            EXAMPLES / "opensrm" / "api-critical.reliability.yaml",
            "payments-oncall@example.com",
            id="srm-v1-email",
        ),
        # no email declared
        pytest.param(EXAMPLES / "services" / "payment-api.yaml", None, id="legacy-none"),
    ],
)
def test_ownership_passes_the_declared_owner(path, owner):
    # The resolver fails after recording its arguments; the command reports
    # that as exit 2, so no provider or output path runs.
    resolve = AsyncMock(side_effect=RuntimeError("stop after the call"))
    with patch("nthlayer_generate.cli.ownership.OwnershipResolver") as resolver_cls:
        resolver_cls.return_value.resolve = resolve
        assert ownership_command(str(path), output_format="json") == 2

    assert resolve.call_args.kwargs["declared_owner"] == owner


def test_ownership_forwards_the_environment(tmp_path):
    """--env reaches load_manifest: an overlay's service block is deep-merged
    (examples/environments/dev.yaml overlays service.tier the same way), so a
    prod overlay setting service.team changes the declared team. No committed
    overlay changes a field ownership reports, so the env golden cannot see
    this."""
    (tmp_path / "environments").mkdir()
    (tmp_path / "svc.yaml").write_text(
        "service:\n  name: svc\n  team: platform\n  tier: standard\n  type: api\n"
    )
    (tmp_path / "environments" / "svc-prod.yaml").write_text(
        "environment: prod\nservice:\n  team: platform-oncall\n"
    )
    resolve = AsyncMock(side_effect=RuntimeError("stop after the call"))
    with patch("nthlayer_generate.cli.ownership.OwnershipResolver") as resolver_cls:
        resolver_cls.return_value.resolve = resolve
        assert (
            ownership_command(str(tmp_path / "svc.yaml"), environment="prod", output_format="json")
            == 2
        )

    assert resolve.call_args.kwargs["declared_team"] == "platform-oncall"


# =============================================================================
# diff-envs on a malformed resource spec
# =============================================================================
#
# Negatives derived from where common's legacy loader fails (wo62.4.10), not
# from a rule of the legacy format: they test the command's error boundary.

_MALFORMED = {
    "dependencies-spec-str": "  - kind: Dependencies\n    name: upstream\n    spec: oops\n",
    "database-entry-str": (
        "  - kind: Dependencies\n    name: upstream\n    spec:\n      databases: [pg]\n"
    ),
    "resources-str": None,
}
MALFORMED = [pytest.param(resources, id=name) for name, resources in _MALFORMED.items()]
assert MALFORMED


@pytest.mark.parametrize("resources", MALFORMED)
def test_diff_envs_reports_a_malformed_spec(resources, tmp_path):
    head = "service:\n  name: bad-service\n  team: platform\n  tier: standard\n  type: api\n"
    body = "resources: oops\n" if resources is None else "resources:\n" + resources
    path = tmp_path / "bad-service.yaml"
    path.write_text(head + body)

    assert diff_envs_command(str(path), "dev", "prod") == 1


# =============================================================================
# slo show / list / collect: an error budget only for an objective
# =============================================================================
#
# Rob, 2026-10-29 (wo62.4.4 correctness): srm/v1 puts a latency, throughput or
# error_rate SLO's bound in target, so treating it as a 0-100 objective
# printed "Objective: 5000.0%" and a negative budget, with exit 0.


def _load(path: Path):
    import warnings

    from nthlayer_common.manifest import load_manifest

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return load_manifest(path)


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        # srm/v1: availability 99.95 (objective), throughput 5000 rps, error_rate 0.01
        pytest.param(
            EXAMPLES / "opensrm" / "stream.reliability.yaml",
            {"availability": True, "throughput": False, "error_rate": False},
            id="srm-v1",
        ),
        # srm/v1 ai-gate: judgment ceilings (reversal_rate 0.05, typed
        # availability by common) are bounds; latency 100 ms is a bound
        pytest.param(
            EXAMPLES / "opensrm" / "ai-gate.reliability.yaml",
            {
                "availability": True,
                "latency": False,
                "reversal_rate": False,
                "high_confidence_failure": False,
            },
            id="srm-v1-ai-gate",
        ),
        # legacy: every target is the objective percentage
        pytest.param(
            EXAMPLES / "services" / "payment-api.yaml",
            {"availability": True, "latency-p95": True, "latency-p99": True},
            id="legacy",
        ),
        # v2 converts every target to percent on load (latency 99.0, unit ms)
        pytest.param(
            V2_EXAMPLES / "migration" / "api-full-v2.yaml",
            {
                "payment-api-availability": True,
                "payment-api-latency": True,
                "payment-api-error-rate": True,
                "payment-api-throughput": True,
            },
            id="v2",
        ),
    ],
)
def test_which_targets_are_objectives(path, expected):
    from nthlayer_generate.cli.slo import _is_objective

    manifest = _load(path)

    assert {s.name: _is_objective(manifest, s) for s in manifest.slos} == expected


def test_collect_gives_a_bound_no_budget():
    from nthlayer_generate.cli.slo import _collect_slo_metrics

    manifest = _load(EXAMPLES / "opensrm" / "stream.reliability.yaml")
    with patch("nthlayer_generate.providers.prometheus.PrometheusProvider"):
        results = asyncio.run(_collect_slo_metrics(manifest, "http://prometheus.invalid"))

    by_name = {r["name"]: r for r in results}
    assert by_name["throughput"]["status"] == "NOT_APPLICABLE"
    assert by_name["throughput"]["objective"] == "5000.0 rps"
    assert by_name["throughput"]["total_budget_minutes"] is None
    assert by_name["error_rate"]["status"] == "NOT_APPLICABLE"
    # availability is an objective; it has no query in this example
    assert by_name["availability"]["status"] == "NO_QUERY"
    assert by_name["availability"]["total_budget_minutes"] > 0


@pytest.mark.parametrize("target", [200.0, 100.0, 0.0], ids=["above-100", "exactly-100", "zero"])
def test_a_target_outside_0_100_has_no_budget(target):
    """Common does not range-check targets. stream.reliability's availability
    SLO (99.95, an objective) with its target replaced: 200 gave a negative
    budget that collect reported HEALTHY, 100 a zero budget it divided by."""
    import dataclasses

    from nthlayer_generate.cli.slo import _collect_slo_metrics, _is_objective

    manifest = _load(EXAMPLES / "opensrm" / "stream.reliability.yaml")
    slos = [
        dataclasses.replace(s, target=target) if s.name == "availability" else s
        for s in manifest.slos
    ]
    manifest = dataclasses.replace(manifest, slos=slos)
    availability = next(s for s in manifest.slos if s.name == "availability")

    assert not _is_objective(manifest, availability)
    with patch("nthlayer_generate.providers.prometheus.PrometheusProvider"):
        results = asyncio.run(_collect_slo_metrics(manifest, "http://prometheus.invalid"))
    assert {r["name"]: r["status"] for r in results}["availability"] == "NOT_APPLICABLE"


def test_every_manifest_field_is_classified_for_diff_envs():
    """A scalar field typed in a way _SCALAR_TYPES misses would become an empty
    section and never be compared. Every field must be a service field, a
    section, or deliberately uncompared, and every scalar-looking type a
    service field."""
    import dataclasses
    import re

    from nthlayer_common.manifest import ReliabilityManifest

    from nthlayer_generate.cli.environments import _SERVICE_FIELDS, _UNCOMPARED

    scalar = re.compile(r"(str|int|float|bool)( \| None)?")
    for field in dataclasses.fields(ReliabilityManifest):
        if field.name in _UNCOMPARED:
            continue
        assert (field.name in _SERVICE_FIELDS) == bool(scalar.fullmatch(str(field.type))), (
            field.name,
            field.type,
        )
