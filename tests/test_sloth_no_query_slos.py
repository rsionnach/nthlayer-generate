"""SLOs that declare no query of any kind in the Sloth spec (opensrm-u8l4).

Such an SLO used to reach Sloth with ``error_query`` and ``total_query`` both
empty, which Sloth cannot run. It now gets the recording rules' canned series
exactly when the recording rules give it a canned error budget, and is left
out of the Sloth spec, with a structured warning, when they give it none
(Rob, 2026-12-01). What the canned queries count is evaluated in
tests/test_sloth_events_evaluated.py; these tests pin which SLOs are kept.

Fixture provenance: shipped manifests, unmodified. examples/opensrm (srm/v1)
writes error_rate targets as maxima (``0.01``) and latency targets as bounds
(``200``), which budget_skip_reason refuses; the OpenSRM spec's v2
api-full-v2.yaml declares a latency SLO with no threshold_ms and a
throughput SLO; ai-gate's reversal_rate is a judgment SLO, its target
also set to 60 in one case;
checkout-service's legacy success_ratio SLO is set to 0.999. The uat
payment-api.reliability.yaml latency-p95 is shipped as is. The agreement test reads every manifest the golden corpus
generates from.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import pytest
import structlog
import yaml
from golden._corpus import CASES, V2_EXAMPLES
from nthlayer_common.manifest import (
    ERROR_BUDGET_REMAINING,
    ManifestLoadError,
    ReliabilityManifest,
    load_manifest,
)

from nthlayer_generate.generators.sloth import generate_sloth_from_manifest
from nthlayer_generate.recording_rules.manifest_builder import (
    budget_skip_reason,
    build_recording_rules_from_manifest,
    has_own_queries,
)

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
API_BASIC = EXAMPLES / "opensrm" / "api-basic.reliability.yaml"
STREAM = EXAMPLES / "opensrm" / "stream.reliability.yaml"
API_FULL_V2 = V2_EXAMPLES / "migration" / "api-full-v2.yaml"
AI_GATE = EXAMPLES / "opensrm" / "ai-gate.reliability.yaml"
CHECKOUT = EXAMPLES / "services" / "checkout-service.yaml"
UAT_PAYMENT_API = EXAMPLES / "uat" / "payment-api.reliability.yaml"
EVENT = "sloth_slo_skipped"


def test_the_fixtures_exist() -> None:
    for path in (API_BASIC, STREAM, API_FULL_V2, AI_GATE, CHECKOUT, UAT_PAYMENT_API):
        assert path.is_file(), path


def _load(path: Path) -> ReliabilityManifest:
    return load_manifest(path, suppress_deprecation_warning=True)


def _generate(manifest: ReliabilityManifest, out: Path) -> tuple[set[str], list[dict[str, Any]]]:
    """The SLO names in the Sloth spec, and every warning logged.

    Every warning, not only the skip events: the "has no indicator_query"
    warning this bead removed must not come back for a canned SLO.
    """
    with structlog.testing.capture_logs() as logs:
        result = generate_sloth_from_manifest(manifest, out)
    assert result.success, result.error
    names: set[str] = set()
    if result.output_file is not None:
        spec = yaml.safe_load(result.output_file.read_text(encoding="utf-8"))
        names = {s["name"] for s in spec["slos"]}
    return names, [entry for entry in logs if entry["log_level"] == "warning"]


@pytest.mark.parametrize(
    ("path", "kept", "skipped"),
    [
        # srm/v1: availability 99.9 is kept; latency's target 200 is a bound.
        (API_BASIC, {"availability"}, {"latency": "objective_not_a_success_percentage"}),
        # srm/v1: throughput is no request ratio; error_rate 0.01 is a maximum.
        (
            STREAM,
            {"availability"},
            {
                "throughput": "not_a_request_ratio",
                "error_rate": "objective_not_a_success_percentage",
            },
        ),
        # v2: latency declares no threshold_ms; throughput is no request ratio.
        (
            API_FULL_V2,
            {"payment-api-availability", "payment-api-error-rate"},
            {
                "payment-api-latency": "latency_bound_not_declared",
                "payment-api-throughput": "not_a_request_ratio",
            },
        ),
    ],
    ids=["srm-v1-api-basic", "srm-v1-stream", "v2-api-full"],
)
def test_slos_without_a_budget_are_left_out_with_a_warning(
    path: Path, kept: set[str], skipped: dict[str, str], tmp_path: Path
) -> None:
    manifest = _load(path)
    names, events = _generate(manifest, tmp_path)
    assert names == kept
    assert events == [
        {
            "event": EVENT,
            "log_level": "warning",
            "slo": name,
            "manifest": manifest.name,
            "reason": reason,
        }
        for name, reason in skipped.items()
    ]


@pytest.mark.parametrize("target", [None, 60.0], ids=["shipped-target", "success-percentage"])
def test_a_judgment_slo_is_left_out_whatever_its_target(
    target: float | None, tmp_path: Path
) -> None:
    # ai-gate's reversal_rate is a judgment SLO (decisions a human
    # reversed): the recording rules give it no canned rules, so neither
    # may Sloth. Its shipped target (0.05) would be refused anyway; at 60,
    # a success percentage, only the judgment check leaves it out.
    manifest = _load(AI_GATE)
    if target is not None:
        slos = [
            dataclasses.replace(s, target=target) if s.name == "reversal_rate" else s
            for s in manifest.slos
        ]
        manifest = dataclasses.replace(manifest, slos=slos)
    (slo,) = [s for s in manifest.slos if s.name == "reversal_rate"]
    assert slo.is_judgment_slo() and not slo.indicator_query and not has_own_queries(slo)
    names, events = _generate(manifest, tmp_path)
    assert "reversal_rate" not in names
    assert "reversal_rate" not in _budgeted_slos(manifest)
    skips = {e["slo"]: e["reason"] for e in events if e["event"] == EVENT}
    assert skips["reversal_rate"] == "judgment_slo"


def test_an_slo_with_its_own_queries_is_not_screened(tmp_path: Path) -> None:
    # The screen applies only to an SLO with no query at all; one with its
    # own good and total queries keeps them, whatever its target. Here
    # checkout-service's legacy success_ratio SLO (good and total, no
    # indicator query) at a target of 0.999: the recording rules give it no
    # budget (budget_skip_reason), yet Sloth keeps it, as it has since
    # opensrm-2no9. That mismatch is filed separately; this pins that the
    # no-query screen does not reach it.
    shipped = _load(CHECKOUT)
    slos = [
        dataclasses.replace(s, target=0.999) if s.name == "availability" else s
        for s in shipped.slos
    ]
    manifest = dataclasses.replace(shipped, slos=slos)
    (slo,) = [s for s in manifest.slos if s.name == "availability"]
    assert has_own_queries(slo) and not slo.indicator_query
    names, warnings = _generate(manifest, tmp_path)
    assert "availability" in names
    assert [w for w in warnings if w["event"] == EVENT] == []


def test_an_slo_with_an_indicator_query_is_not_screened(tmp_path: Path) -> None:
    # The uat payment-api's latency-p95 declares an indicator query but no
    # threshold_ms, so budget_skip_reason refuses it; the screen is for SLOs
    # with no query at all, so Sloth keeps it on the indicator path (the
    # mismatch with the recording rules is opensrm-h66s).
    manifest = _load(UAT_PAYMENT_API)
    (slo,) = [s for s in manifest.slos if s.name == "latency-p95"]
    assert (slo.indicator_query or "").strip() and not has_own_queries(slo)
    assert budget_skip_reason(slo) == "latency_bound_not_declared"
    names, warnings = _generate(manifest, tmp_path)
    assert "latency-p95" in names
    assert [w for w in warnings if w["event"] == EVENT] == []


def _sloth_events(manifest: ReliabilityManifest, out: Path) -> dict[str, Any]:
    result = generate_sloth_from_manifest(manifest, out)
    assert result.success and result.output_file is not None, result.error
    spec = yaml.safe_load(result.output_file.read_text(encoding="utf-8"))
    return {s["name"]: s["sli"]["events"] for s in spec["slos"]}


@pytest.mark.parametrize("blank", [" ", "\n", "\t \n"], ids=["space", "newline", "mixed"])
def test_a_blank_indicator_query_is_no_query(blank: str, tmp_path: Path) -> None:
    # A YAML `query: " "` (or a block scalar left empty) is a string, so
    # common keeps it; it holds no PromQL. The recording rules budget the
    # SLO from its canned series, and so must Sloth; latency (target 200, a
    # bound) stays left out, blank or not.
    shipped = _load(API_BASIC)
    slos = [dataclasses.replace(s, indicator_query=blank) for s in shipped.slos]
    blanked = dataclasses.replace(shipped, slos=slos)
    canned = _sloth_events(shipped, tmp_path / "shipped")
    assert set(canned) == {"availability"}
    assert canned["availability"]["error_query"] and canned["availability"]["total_query"]
    with structlog.testing.capture_logs() as logs:
        assert _sloth_events(blanked, tmp_path / "blank") == canned
    # Canned events are no numerator fallback: no warning says they are.
    assert [e for e in logs if e["event"] == "sloth_error_query_is_the_numerator"] == []


def _no_query_slos(manifest: ReliabilityManifest) -> set[str]:
    return {
        s.name
        for s in manifest.slos
        if not (s.indicator_query or "").strip() and not has_own_queries(s)
    }


def _budgeted_slos(manifest: ReliabilityManifest) -> set[str]:
    return {
        rule.labels["slo"]
        for group in build_recording_rules_from_manifest(manifest)
        for rule in group.rules
        if rule.record == ERROR_BUDGET_REMAINING.metric
    }


def _loadable_cases() -> list[tuple[str, Path]]:
    cases = []
    for case_id, path in CASES:
        try:
            _load(path)
        except ManifestLoadError:
            continue
        cases.append((case_id, path))
    return cases


LOADABLE = _loadable_cases()
assert LOADABLE
# The corpus manifests common refuses (v2 files that are not one service's
# manifest, or that this parser does not read); pinned so the agreement test
# cannot quietly cover fewer manifests.
REFUSED = {
    "v2__minimal",
    "v2__service-manifest-full",
    "v2__services__ai-gate",
    "v2__services__api",
    "v2__template-extension",
    "v2__x-service-type",
}
assert {case_id for case_id, _ in CASES} - {case_id for case_id, _ in LOADABLE} == REFUSED


@pytest.mark.parametrize(("case_id", "path"), LOADABLE, ids=[i for i, _ in LOADABLE])
def test_sloth_keeps_exactly_the_no_query_slos_the_recording_rules_budget(
    case_id: str, path: Path, tmp_path: Path
) -> None:
    # Ruling: Sloth and the recording rules agree on every SLO. For an SLO
    # with no query, Sloth's events and the budget come from the same canned
    # series, so one exists exactly when the other does.
    manifest = _load(path)
    no_query = _no_query_slos(manifest)
    # A manifest with no SLOs at all is refused by generate ("No SLOs found
    # in manifest"), and has no budget either.
    names = _generate(manifest, tmp_path)[0] if manifest.slos else set()
    assert names & no_query == _budgeted_slos(manifest) & no_query
