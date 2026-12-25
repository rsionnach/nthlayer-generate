"""Which SLOs the Sloth spec keeps (opensrm-u8l4, opensrm-h66s).

An SLO with no query used to reach Sloth with ``error_query`` and
``total_query`` both empty, which Sloth cannot run. It now gets the recording rules' canned series
exactly when the recording rules give it a canned error budget, and is left
out of the Sloth spec, with a structured warning, when they give it none
(Rob, 2026-12-01). opensrm-h66s widened the rule to every SLO, whatever
queries it declares: Sloth keeps exactly the SLOs the recording rules budget
(Rob, 2026-12-06). What the canned queries count is evaluated in
tests/test_sloth_events_evaluated.py; these tests pin which SLOs are kept.

Fixture provenance: shipped manifests, unmodified. examples/opensrm (srm/v1)
writes error_rate targets as maxima (``0.01``) and latency targets as bounds
(``200``), which budget_skip_reason refuses. The OpenSRM spec's v2
api-full-v2.yaml declares a 200ms bound on its latency SLO in the
opensrm.nthlayer.io/latency-threshold annotation (opensrm-8jpp), so that
SLO gets a budget; its throughput SLO does not. ai-gate's reversal_rate is
a judgment SLO, its target also set to 60 in one case;
checkout-service's legacy success_ratio SLO is set to 0.999. The uat
payment-api.reliability.yaml latency-p95 is shipped as is. The judgment and
throughput SLOs with a query are legacy SLO resources in the shape
documentation/SCHEMA.md documents, loaded through common's parser. The
agreement test reads every manifest the golden corpus generates from.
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

from nthlayer_generate.core.slo_queries import budget_skip_reason, has_own_queries
from nthlayer_generate.generators.sloth import generate_sloth_from_manifest
from nthlayer_generate.recording_rules.manifest_builder import (
    build_recording_rules_from_manifest,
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
        # v2: latency declares its bound (the annotation); throughput is no request ratio.
        (
            API_FULL_V2,
            {"payment-api-availability", "payment-api-error-rate", "payment-api-latency"},
            {"payment-api-throughput": "not_a_request_ratio"},
        ),
    ],
    ids=["srm-v1-api-basic", "srm-v1-stream", "v2-api-full"],
)
def test_slos_without_a_budget_are_left_out_with_a_warning(
    path: Path, kept: set[str], skipped: dict[str, str], tmp_path: Path
) -> None:
    manifest = _load(path)
    names, warnings = _generate(manifest, tmp_path)
    assert names == kept
    assert warnings == [
        {
            "event": EVENT,
            "log_level": "warning",
            "slo": name,
            "manifest": manifest.name,
            "reason": reason,
        }
        for name, reason in skipped.items()
    ]


def test_a_v2_latency_slo_without_the_annotation_gets_no_budget(tmp_path: Path) -> None:
    # CORE §4.2.1 (opensrm-8jpp): with no opensrm.nthlayer.io/latency-threshold
    # annotation a v2 latency SLO declares no bound, so it gets no budget,
    # rather than one on a guessed bound. The spec's api-full-v2 example
    # carries the annotation, so this strips it from a copy.
    doc = yaml.safe_load(API_FULL_V2.read_text(encoding="utf-8"))
    stripped = []
    for item in doc["spec"]["slo"]:
        annotations = item.get("metadata", {}).get("annotations", {})
        if annotations.pop("opensrm.nthlayer.io/latency-threshold", None) is not None:
            stripped.append(item["metadata"]["name"])
    assert stripped == ["payment-api-latency"]
    copy = tmp_path / "api-full-v2.yaml"
    copy.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    manifest = _load(copy)
    (slo,) = (s for s in manifest.slos if s.name == "payment-api-latency")
    assert (slo.slo_type, slo.threshold_ms) == ("latency", None)
    assert budget_skip_reason(slo) == "latency_bound_not_declared"
    names, events = _generate(manifest, tmp_path / "out")
    assert "payment-api-latency" not in names
    assert {"slo": "payment-api-latency", "reason": "latency_bound_not_declared"} in [
        {"slo": e["slo"], "reason": e["reason"]} for e in events if e["event"] == EVENT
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


def test_an_slo_with_its_own_queries_and_no_budget_is_left_out(tmp_path: Path) -> None:
    # checkout-service's legacy success_ratio SLO (good and total, no
    # indicator query) at a target of 0.999: the recording rules give it no
    # budget (budget_skip_reason), so Sloth leaves it out too, whatever its
    # queries (opensrm-h66s; Rob, 2026-12-06).
    shipped = _load(CHECKOUT)
    slos = [
        dataclasses.replace(s, target=0.999) if s.name == "availability" else s
        for s in shipped.slos
    ]
    manifest = dataclasses.replace(shipped, slos=slos)
    (slo,) = [s for s in manifest.slos if s.name == "availability"]
    assert has_own_queries(slo) and not slo.indicator_query
    names, warnings = _generate(manifest, tmp_path)
    assert "availability" not in names
    assert "availability" not in _budgeted_slos(manifest)
    skips = {w["slo"]: w["reason"] for w in warnings if w["event"] == EVENT}
    assert skips["availability"] == "objective_not_a_success_percentage"


def test_an_slo_with_its_own_queries_and_a_budget_is_kept(tmp_path: Path) -> None:
    # The same SLO as shipped (99.95): budgeted, so Sloth keeps it.
    manifest = _load(CHECKOUT)
    names, warnings = _generate(manifest, tmp_path)
    assert "availability" in names and "availability" in _budgeted_slos(manifest)
    assert "availability" not in {w["slo"] for w in warnings if w["event"] == EVENT}


def test_an_slo_with_an_indicator_query_and_no_budget_is_left_out(tmp_path: Path) -> None:
    # The uat payment-api's latency-p95 declares an indicator query but no
    # threshold_ms, so the recording rules give it no budget; neither does
    # Sloth (opensrm-h66s).
    manifest = _load(UAT_PAYMENT_API)
    (slo,) = [s for s in manifest.slos if s.name == "latency-p95"]
    assert (slo.indicator_query or "").strip() and not has_own_queries(slo)
    assert budget_skip_reason(slo) == "latency_bound_not_declared"
    names, warnings = _generate(manifest, tmp_path)
    assert "latency-p95" not in names
    assert "latency-p95" not in _budgeted_slos(manifest)
    skips = {w["slo"]: w["reason"] for w in warnings if w["event"] == EVENT}
    assert skips["latency-p95"] == "latency_bound_not_declared"


# A legacy SLO resource as documentation/SCHEMA.md documents it ("Example:
# Availability SLO": objective, window, a required indicator with type and
# query). common's legacy loader reads indicator.query on any SLO, keys a
# judgment SLO by its name (judgment_slo_fields), and takes an explicit
# indicator.type as the SLO's type.
_LEGACY_WITH_QUERY = """\
apiVersion: nthlayer.dev/v1
kind: Service
service:
  name: query-service
  team: platform
  tier: critical
  type: api
resources:
  - kind: SLO
    name: availability
    spec:
      objective: 99.9
      window: 30d
      indicator:
        type: availability
        query: |
          sum(rate(http_requests_total{{service="query-service",code!~"5.."}}[5m]))
          /
          sum(rate(http_requests_total{{service="query-service"}}[5m]))
  - kind: SLO
    name: {name}
    spec:
      objective: 99.0
      window: 30d
      indicator:
        type: {type}
        query: sum(rate(decisions_total{{service="query-service"}}[5m]))
"""


@pytest.mark.parametrize(
    ("name", "slo_type", "reason"),
    [
        ("reversal_rate", "availability", "judgment_slo"),
        ("requests", "throughput", "not_a_request_ratio"),
    ],
    ids=["judgment", "throughput"],
)
def test_an_unbudgeted_kind_with_a_query_is_left_out(
    name: str, slo_type: str, reason: str, tmp_path: Path
) -> None:
    # A judgment or throughput SLO gets no budget from the recording rules,
    # query or not, at a target (99.0) that is a success percentage: only
    # its kind leaves it out (opensrm-h66s).
    path = tmp_path / "query-service.yaml"
    path.write_text(_LEGACY_WITH_QUERY.format(name=name, type=slo_type), encoding="utf-8")
    manifest = _load(path)
    (slo,) = [s for s in manifest.slos if s.name == name]
    assert (slo.indicator_query or "").strip()
    assert slo.is_judgment_slo() == (reason == "judgment_slo")
    names, warnings = _generate(manifest, tmp_path / "out")
    assert names == {"availability"} == _budgeted_slos(manifest)
    skips = {w["slo"]: w["reason"] for w in warnings if w["event"] == EVENT}
    assert skips == {name: reason}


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
# cannot quietly cover fewer manifests. service-manifest-full and services/api
# load since their $ref'd OpenSLO documents exist (opensrm-b0uy, opensrm-et1h).
# minimal and x-service-type declare no tier label and load as standard since
# nthlayer-common 6.1.0 (opensrm-ely6, opensrm-p9rw).
REFUSED = {
    "v2__services__ai-gate",
    "v2__template-extension",
}
assert {case_id for case_id, _ in CASES} - {case_id for case_id, _ in LOADABLE} == REFUSED


@pytest.mark.parametrize(("case_id", "path"), LOADABLE, ids=[i for i, _ in LOADABLE])
def test_sloth_keeps_exactly_the_slos_the_recording_rules_budget(
    case_id: str, path: Path, tmp_path: Path
) -> None:
    # Ruling (u8l4, widened by h66s on 2026-12-06): Sloth and the recording
    # rules agree on every SLO, whatever its query shape. Sloth's objective
    # and burn-rate alerts exist exactly when the error budget does.
    manifest = _load(path)
    # A manifest with no SLOs at all is refused by generate ("No SLOs found
    # in manifest"), and has no budget either.
    names = _generate(manifest, tmp_path)[0] if manifest.slos else set()
    assert names == _budgeted_slos(manifest)


@pytest.mark.parametrize(("case_id", "path"), LOADABLE, ids=[i for i, _ in LOADABLE])
def test_the_plan_promises_exactly_the_slos_sloth_writes(
    case_id: str, path: Path, tmp_path: Path
) -> None:
    # The plan must not promise an SLO generate() leaves out (opensrm-onc6);
    # h66s widened the skip to every SLO with no budget, so the plan follows.
    from nthlayer_generate.orchestration.handlers import SloHandler
    from nthlayer_generate.orchestration.registry import OrchestratorContext

    manifest = _load(path)
    ctx = OrchestratorContext(
        service_yaml=path,
        manifest=manifest,
        service_name=manifest.name,
        output_dir=tmp_path,
        env=None,
    )
    planned = {entry["name"] for entry in SloHandler().plan(ctx)}
    names = _generate(manifest, tmp_path / "gen")[0] if manifest.slos else set()
    assert planned == names
