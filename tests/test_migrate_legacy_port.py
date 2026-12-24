"""cli.migrate._legacy_to_srm_v1 is a faithful port of to_dict (opensrm-wo62.1, D7).

The expected document for each legacy example is the ``cli_migrate`` golden,
read from disk, never restated. Until Checkpoint C those goldens were what
``nthlayer migrate`` wrote with generate's own ``ReliabilityManifest.to_dict``,
and this test allowed exactly one difference, spec §6.3 G5 (common's legacy
loader reads ``Dependencies.spec.services``, so six manifests gained
dependencies). Checkpoint C re-pinned the goldens on common's model, with that
G5 difference recorded in the approved list (checkpoint-C-golden-diff.md), so
the port must now equal every golden exactly.

Since opensrm-h2zs (batch opensrm-p3g9) the goldens are migrate's v2 output,
so the golden comparison is of ``legacy_to_v2``, which composes this port
with common's ``convert_v1_to_v2``. The port's own checks below stay.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from nthlayer_common.manifest import load_manifest

from nthlayer_generate.cli.migrate import _legacy_to_srm_v1, legacy_to_v2

REPO = Path(__file__).resolve().parents[1]
GOLDENS = REPO / "tests" / "golden" / "data" / "cli_migrate"


def _migrated_goldens() -> list[tuple[str, Path, Any]]:
    """(golden id, example path, migrated document) for every golden that
    wrote a file — the legacy examples; srm/v1 ones write nothing."""
    cases = []
    for golden in sorted(GOLDENS.glob("*.json")):
        files = json.loads(golden.read_text(encoding="utf-8"))["files"]
        if not files:
            continue
        ((_name, text),) = files.items()
        folder, stem = golden.stem.split("__", 1)
        cases.append(
            (golden.stem, REPO / "examples" / folder / f"{stem}.yaml", yaml.safe_load(text))
        )
    return cases


CASES = _migrated_goldens()
# At import, so a moved golden directory fails collection instead of
# parametrising over nothing; test_every_legacy_golden_is_covered pins the count.
assert CASES, f"no cli_migrate goldens with a migrated file under {GOLDENS}"


def test_every_legacy_golden_is_covered() -> None:
    # 20 loadable legacy examples: checkpoint-B-coverage.md §1's 19, plus
    # analytics-stream since nthlayer-common 5.7.0 aliased stream-processor
    # (opensrm-wo62.4.7 R3). Guards against a moved golden directory silently
    # emptying the parametrisation.
    assert len(CASES) == 20


@pytest.mark.parametrize(("mid", "path", "golden"), CASES, ids=[c[0] for c in CASES])
def test_v2_conversion_matches_the_cli_migrate_golden(mid: str, path: Path, golden: Any) -> None:
    migrated = legacy_to_v2(load_manifest(path, suppress_deprecation_warning=True))

    assert migrated.document == golden


def test_port_writes_the_resolved_type(tmp_path: Path) -> None:
    """A written file carries the canonical spelling the spec accepts
    (README "Upgrading": "manifests rewritten by `nthlayer migrate`" carry
    x-web). Fixture: examples/services/api-minimal.yaml @0331eff with ``service.type``
    rewritten to the alias ``web``."""
    source = REPO / "examples" / "services" / "api-minimal.yaml"
    data = yaml.safe_load(source.read_text(encoding="utf-8"))
    data["service"]["type"] = "web"
    path = tmp_path / "api-minimal.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    ported = _legacy_to_srm_v1(load_manifest(path, suppress_deprecation_warning=True))

    assert ported["spec"]["type"] == "x-web"


# Every shipped legacy manifest: the 17 under examples/services/ plus the three
# legacy files under examples/uat/ (the srm/v1 one there is excluded by name).
_SHIPPED_LEGACY = sorted((REPO / "examples" / "services").glob("*.yaml")) + [
    REPO / "examples" / "uat" / n
    for n in ("payment-api.yaml", "payment-api-with-slas.yaml", "payment-api-partial-slas.yaml")
]
# Every one loads: examples/services/analytics-stream.yaml's
# ``type: stream-processor`` was rejected until nthlayer-common 5.7.0 aliased it
# to ``stream`` (opensrm-wo62.4.7 R3). Not filtered by catching errors, so an
# unloadable example fails the loop below instead of vanishing.
_ROUND_TRIP = _SHIPPED_LEGACY
# At import, for the same reason; the count is pinned in
# test_round_trip_covers_every_loadable_legacy_example.
assert _ROUND_TRIP, "no shipped legacy examples found under examples/"
ANALYTICS_STREAM = REPO / "examples" / "services" / "analytics-stream.yaml"


def test_round_trip_covers_every_loadable_legacy_example() -> None:
    assert all(p.is_file() for p in _SHIPPED_LEGACY)
    assert len(_ROUND_TRIP) >= 20
    analytics = load_manifest(ANALYTICS_STREAM, suppress_deprecation_warning=True)
    assert (analytics.type, analytics.authored_type) == ("stream", "stream-processor")
    # Template-only examples (api-minimal, ...) declare no SLOs, so the SLO
    # assertion below is vacuous for them; most examples must still carry some.
    with_slos = [p for p in _ROUND_TRIP if load_manifest(p, suppress_deprecation_warning=True).slos]
    assert len(with_slos) >= 10


def _slo_set(manifest: Any) -> set[tuple[str, str, float, str, str | None]]:
    return {(s.name, s.slo_type, s.target, s.window, s.unit) for s in manifest.slos}


def _expected_after_migration(legacy: Any) -> set[tuple[str, str, float, str, str | None]]:
    """What the migrated file must load as (opensrm-wo62.4.9, Rob 2026-11-16).

    srm/v1 carries a latency SLO's bound in ``target`` with a unit (common's
    SLODefinition.threshold_ms note; examples/opensrm/api-critical.reliability.yaml
    writes ``target: 200, unit: ms``), so a legacy latency SLO comes back with
    its bound as the target, and one that loaded with no bound is not written.
    Every other SLO comes back as it was.
    """
    expected = set()
    for s in legacy.slos:
        if s.slo_type != "latency":
            expected.add((s.name, s.slo_type, s.target, s.window, s.unit))
        elif s.threshold_ms is not None:
            expected.add((s.name, "latency", s.threshold_ms, s.window, "ms"))
    return expected


@pytest.mark.parametrize(
    "path", _ROUND_TRIP, ids=[f"{p.parent.name}/{p.stem}" for p in _ROUND_TRIP]
)
def test_migrated_file_loads_in_common_with_the_same_slos(path: Path, tmp_path: Path) -> None:
    """opensrm-wo62.1 correctness C1: common's srm/v1 parser requires an SLO
    ``type`` it cannot infer from the name (parser/v1.py ``_infer_slo_type``),
    so the written file must carry it or ``load_manifest`` rejects it."""
    legacy = load_manifest(path, suppress_deprecation_warning=True)

    out = tmp_path / f"{legacy.name}.reliability.yaml"
    out.write_text(yaml.safe_dump(_legacy_to_srm_v1(legacy), sort_keys=False), encoding="utf-8")
    migrated = load_manifest(out)

    assert _slo_set(migrated) == _expected_after_migration(legacy)


# --- legacy latency SLOs (opensrm-wo62.4.9) ---------------------------------
#
# Rulings (Rob, 2026-11-16): a legacy latency SLO's bound is written as the
# srm/v1 target with unit ms and its objective is reported as not carried; one
# that loaded with no bound is left out and reported. Both examples are
# committed files, loaded unmodified; the values are what the files declare.

AUTH_API = REPO / "examples" / "services" / "auth-api.yaml"
CHECKOUT_SERVICE = REPO / "examples" / "services" / "checkout-service.yaml"


def test_latency_bound_is_written_as_the_srm_v1_target() -> None:
    """examples/services/auth-api.yaml: latency-p95 is "99.5% of requests under
    200ms" (threshold_ms: 200, objective: 99.5) and token-generation-latency
    "99% under 100ms" (indicator.threshold_ms: 100, objective: 99.0, window
    30d). The migrated file used to say target 99.5 and 99.0, which srm/v1
    reads as bounds."""
    lost: list[str] = []

    doc = _legacy_to_srm_v1(load_manifest(AUTH_API, suppress_deprecation_warning=True), lost)

    slos = doc["spec"]["slos"]
    assert slos["latency-p95"] == {"type": "latency", "target": 200, "unit": "ms", "window": "30d"}
    assert slos["token-generation-latency"] == {
        "type": "latency",
        "target": 100,
        "unit": "ms",
        "window": "30d",
    }
    # An integral bound is written as srm/v1 examples write it: 200, not 200.0.
    assert isinstance(slos["latency-p95"]["target"], int)
    # The availability SLO is untouched.
    assert slos["availability"] == {"type": "availability", "target": 99.9, "window": "30d"}
    # The objective srm/v1 has no form for is not reported: the port is only
    # legacy_to_v2's intermediate, which writes it (opensrm-zwvy).
    assert lost == []


def test_latency_bound_declared_in_the_plural_indicators_list_is_written() -> None:
    """examples/services/checkout-service.yaml declares latency-p95 and
    latency-p99 with their bound under the plural ``indicators[]``, which
    nthlayer-common reads since 5.12.1 (opensrm-wo62.4.24)."""
    legacy = load_manifest(CHECKOUT_SERVICE, suppress_deprecation_warning=True)

    slos = _legacy_to_srm_v1(legacy)["spec"]["slos"]

    assert (slos["latency-p95"]["target"], slos["latency-p95"]["unit"]) == (800, "ms")
    assert (slos["latency-p99"]["target"], slos["latency-p99"]["unit"]) == (1500, "ms")


def test_latency_slo_that_loaded_with_no_bound_is_left_out_and_reported(tmp_path: Path) -> None:
    """Derived: checkout-service.yaml with ``threshold_ms`` removed from
    latency-p95 and latency-p99. A legacy file need not declare the bound, and
    no committed example leaves it out, so both then load with none. Written
    with the objective as the target they would read as bounds of 99.0 and
    95.0."""
    doc = yaml.safe_load(CHECKOUT_SERVICE.read_text(encoding="utf-8"))
    for resource in doc["resources"]:
        if resource.get("name") in ("latency-p95", "latency-p99"):
            for indicator in resource["spec"]["indicators"]:
                del indicator["threshold_ms"]
    path = tmp_path / "checkout-service.yaml"
    path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    legacy = load_manifest(path, suppress_deprecation_warning=True)
    loaded = {s.name: s for s in legacy.slos}
    assert loaded["latency-p95"].threshold_ms is None
    assert loaded["latency-p99"].threshold_ms is None
    lost: list[str] = []

    doc = _legacy_to_srm_v1(legacy, lost)

    assert set(doc["spec"]["slos"]) == {"availability"}
    assert lost == [
        "latency-p95: latency SLO objective=99.0 window='30d' (no latency bound was loaded "
        "for it, and a v2 latency SLO is defined by its bound)",
        "latency-p99: latency SLO objective=95.0 window='30d' (no latency bound was loaded "
        "for it, and a v2 latency SLO is defined by its bound)",
    ]


def test_fractional_latency_bound_is_written_as_it_is() -> None:
    """Derived: auth-api's token-generation-latency with its bound set to
    2.5 ms, which a legacy file can declare (threshold_ms is any number)."""
    legacy = load_manifest(AUTH_API, suppress_deprecation_warning=True)
    slos = [
        dataclasses.replace(s, threshold_ms=2.5) if s.name == "token-generation-latency" else s
        for s in legacy.slos
    ]

    doc = _legacy_to_srm_v1(dataclasses.replace(legacy, slos=slos))

    assert doc["spec"]["slos"]["token-generation-latency"]["target"] == 2.5


def test_migrated_ai_gate_judgment_slos_load_as_thresholds(tmp_path: Path) -> None:
    """opensrm-wo62.1 R5 edge-cases: srm/v1 lifts ``calibration`` and
    ``feedback_latency`` into JudgmentThresholds and rejects an explicit
    ``type`` on them (SRM_V1_JUDGMENT_THRESHOLD_TYPES, nthlayer_common
    manifest/models.py; "srm/v1 'calibration' does not take 'type'",
    manifest/thresholds.py). Fixture: the legacy ``resources: - kind: SLO``
    shape of examples/services/payment-api.yaml with ``service.type: ai-gate``
    and SLO names/values from examples/opensrm/ai-gate.reliability.yaml
    (calibration 0.05 / 30d, feedback_latency 3600 / 30d)."""
    data = yaml.safe_load(
        (REPO / "examples" / "services" / "payment-api.yaml").read_text(encoding="utf-8")
    )
    data["service"]["type"] = "ai-gate"
    data["resources"] = [
        {
            "kind": "SLO",
            "name": name,
            "spec": {
                "objective": objective,
                "window": "30d",
                "indicator": {"type": name, "query": f'{name}{{service="${{service}}"}}'},
            },
        }
        for name, objective in (("calibration", 0.05), ("feedback_latency", 3600))
    ]
    src = tmp_path / "gate.yaml"
    src.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    legacy = load_manifest(src, suppress_deprecation_warning=True)
    out = tmp_path / "gate.reliability.yaml"
    out.write_text(yaml.safe_dump(_legacy_to_srm_v1(legacy), sort_keys=False), encoding="utf-8")
    migrated = load_manifest(out)

    assert {t.type for t in migrated.get_judgment_thresholds()} == {
        "calibration",
        "feedback_latency",
    }


def _legacy_ai_gate(tmp_path: Path, calibration_window: str = "30d") -> Path:
    """Same fixture provenance as the test above: payment-api.yaml's legacy shape
    with ai-gate.reliability.yaml's calibration 0.05 / 30d and feedback_latency 3600 / 30d.
    *calibration_window* replaces calibration's 30d."""
    data = yaml.safe_load(
        (REPO / "examples" / "services" / "payment-api.yaml").read_text(encoding="utf-8")
    )
    data["service"]["type"] = "ai-gate"
    data["resources"] = [
        {"kind": "SLO", "name": name, "spec": {"objective": objective, "window": window}}
        for name, objective, window in (
            ("calibration", 0.05, calibration_window),
            ("feedback_latency", 3600, "30d"),
        )
    ]
    src = tmp_path / "gate.yaml"
    src.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return src


# 30d is the srm/v1 calibration window default (common's srm_v1_threshold:
# ``config.get("window", "30d")``), so it alone cannot show the window is
# carried. 7d is another Duration (schema.json ``^[0-9]+(ms|s|m|h|d|w)$``),
# which the srm/v1 calibration ``window`` field accepts (srm_v1_threshold:
# "window must be a duration").
@pytest.mark.parametrize("calibration_window", ["30d", "7d"])
def test_migrated_thresholds_round_trip_with_equal_bounds_and_window(
    tmp_path: Path, calibration_window: str
):
    legacy = load_manifest(
        _legacy_ai_gate(tmp_path, calibration_window), suppress_deprecation_warning=True
    )
    assert legacy.judgment_thresholds, "fixture no longer yields thresholds"
    (calibration,) = [t for t in legacy.judgment_thresholds if t.type == "calibration"]
    assert calibration.measurement.window == calibration_window
    lost: list[str] = []
    out = tmp_path / "gate.reliability.yaml"
    out.write_text(
        yaml.safe_dump(_legacy_to_srm_v1(legacy, lost), sort_keys=False), encoding="utf-8"
    )

    migrated = load_manifest(out)

    assert lost == []
    assert migrated.judgment_thresholds == legacy.judgment_thresholds


def test_threshold_srm_v1_cannot_carry_is_reported_not_dropped(tmp_path: Path):
    import dataclasses

    legacy = load_manifest(_legacy_ai_gate(tmp_path), suppress_deprecation_warning=True)
    (latency,) = [t for t in legacy.judgment_thresholds if t.type == "feedback_latency"]
    legacy.judgment_thresholds = [
        dataclasses.replace(latency, bounds={**latency.bounds, "maximum_p95": "2h"})
    ]
    lost: list[str] = []

    doc = _legacy_to_srm_v1(legacy, lost)

    assert doc["spec"]["slos"]["feedback_latency"]["target"] == 3600
    assert len(lost) == 1
    assert "feedback_latency" in lost[0] and "maximum_p95" in lost[0]


def _legacy_gate_with(tmp_path: Path, resources: list[dict[str, Any]]) -> Path:
    """payment-api.yaml's legacy shape (service.type ai-gate), with *resources*
    as its only ``kind: SLO`` resources."""
    data = yaml.safe_load(
        (REPO / "examples" / "services" / "payment-api.yaml").read_text(encoding="utf-8")
    )
    data["service"]["type"] = "ai-gate"
    data["resources"] = resources
    src = tmp_path / "gate.yaml"
    src.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return src


# (target, unit) for a legacy feedback_latency resource. The unit is any of
# schema.json's Duration units (``^[0-9]+(ms|s|m|h|d|w)$``), which common's
# srm/v1 lift (thresholds._srm_v1_feedback_latency_bound) accepts and writes
# back as ``f"{int(target)}{unit}"``; 10**15 d is under the lift's 2**53 cap
# but 8.64e19 seconds, past it.
_FEEDBACK_LATENCY_CASES = [(90, "m"), (1500, "ms"), (24, "h"), (1, "d"), (10**15, "d")]


@pytest.mark.parametrize(("target", "unit"), _FEEDBACK_LATENCY_CASES)
def test_feedback_latency_round_trips_in_its_own_unit(
    tmp_path: Path, target: int, unit: str
) -> None:
    """R5 correctness (opensrm-wo62.1): migrate must invert the lift exactly,
    so ``90m`` is written as target 90 unit m, not re-spelled as 5400s."""
    src = _legacy_gate_with(
        tmp_path,
        [
            {
                "kind": "SLO",
                "name": "feedback_latency",
                "spec": {"objective": target, "unit": unit, "window": "30d"},
            }
        ],
    )
    legacy = load_manifest(src, suppress_deprecation_warning=True)
    assert [t.bounds for t in legacy.judgment_thresholds] == [{"maximum_p50": f"{target}{unit}"}], (
        "fixture no longer yields the threshold"
    )
    lost: list[str] = []
    out = tmp_path / "gate.reliability.yaml"
    out.write_text(
        yaml.safe_dump(_legacy_to_srm_v1(legacy, lost), sort_keys=False), encoding="utf-8"
    )

    migrated = load_manifest(out)

    assert lost == []
    assert migrated.judgment_thresholds == legacy.judgment_thresholds


@pytest.mark.parametrize("name", ["stability", "segments", "audit_backlog"])
def test_slo_name_srm_v1_rejects_is_reported_and_omitted(tmp_path: Path, name: str) -> None:
    """R5 correctness (opensrm-wo62.1): common's legacy loader keeps
    stability/segments/audit_backlog as classical SLOs (loader.py
    _extract_slos_from_resources), but srm/v1 routes every
    V2_JUDGMENT_THRESHOLD_TYPES name to srm_v1_threshold, which rejects these
    three (manifest/thresholds.py). Fixture: objective 0.02 / window 14d, the
    ``max_increase`` and ``lookback`` of opensrm/spec/v1/specification.md §5.8."""
    src = _legacy_gate_with(
        tmp_path,
        [
            {"kind": "SLO", "name": name, "spec": {"objective": 0.02, "window": "14d"}},
            {
                "kind": "SLO",
                "name": "feedback_latency",
                "spec": {"objective": 3600, "window": "30d"},
            },
        ],
    )
    legacy = load_manifest(src, suppress_deprecation_warning=True)
    assert [s.name for s in legacy.slos] == [name], "fixture no longer yields the SLO"
    lost: list[str] = []
    doc = _legacy_to_srm_v1(legacy, lost)
    out = tmp_path / "gate.reliability.yaml"
    out.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")

    migrated = load_manifest(out)

    assert name not in doc["spec"]["slos"]
    assert migrated.judgment_thresholds == legacy.judgment_thresholds
    assert len(lost) == 1 and name in lost[0]


def test_non_duration_maximum_p50_is_reported_once(tmp_path: Path) -> None:
    import dataclasses

    legacy = load_manifest(_legacy_ai_gate(tmp_path), suppress_deprecation_warning=True)
    (latency,) = [t for t in legacy.judgment_thresholds if t.type == "feedback_latency"]
    legacy.judgment_thresholds = [dataclasses.replace(latency, bounds={"maximum_p50": 3600})]
    lost: list[str] = []

    doc = _legacy_to_srm_v1(legacy, lost)

    assert "slos" not in doc["spec"]
    assert len(lost) == 1 and "maximum_p50" in lost[0]


@pytest.mark.parametrize("name", ["calibration", "feedback_latency"])
def test_threshold_description_and_labels_are_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """common's lift accepts and drops ``description`` and ``labels``
    (thresholds._SRM_V1_THRESHOLD_KEYS: "accepted and dropped"), so the
    JudgmentThreshold migrate serialises no longer has them; migrate reports
    them from the source. Fixture: _legacy_ai_gate's values, with the
    description/labels keys every legacy SLO resource may carry."""
    from nthlayer_generate.cli import migrate

    objective = 0.05 if name == "calibration" else 3600
    src = _legacy_gate_with(
        tmp_path,
        [
            {
                "kind": "SLO",
                "name": name,
                "spec": {
                    "objective": objective,
                    "window": "30d",
                    "description": "judgment quality",
                    "labels": {"team": "payments"},
                },
            }
        ],
    )
    messages: list[str] = []
    monkeypatch.setattr(migrate, "warning", messages.append)

    assert migrate.migrate_command(str(src), output_dir=str(tmp_path / "out")) == 0

    lost = [m for m in messages if name in m]
    assert any("description" in m for m in lost)
    assert any("labels" in m for m in lost)


def test_calibration_bins_srm_v1_cannot_carry_are_reported(tmp_path: Path) -> None:
    """Defensive: common's lift always sets bins 10 (srm/v1 fixes them), so only
    a hand-built threshold reaches this guard."""
    import dataclasses

    legacy = load_manifest(_legacy_ai_gate(tmp_path), suppress_deprecation_warning=True)
    (calibration,) = [t for t in legacy.judgment_thresholds if t.type == "calibration"]
    legacy.judgment_thresholds = [
        dataclasses.replace(
            calibration,
            measurement=dataclasses.replace(calibration.measurement, bins=20),
        )
    ]
    lost: list[str] = []

    doc = _legacy_to_srm_v1(legacy, lost)

    assert doc["spec"]["slos"]["calibration"]["target"] == 0.05
    assert len(lost) == 1 and "calibration" in lost[0] and "bins=20" in lost[0]


def test_feedback_latency_past_the_srm_v1_cap_is_reported(tmp_path: Path) -> None:
    """Defensive: common's lift refuses a target over 2**53, so only a
    hand-built threshold reaches this guard. 2**53 + 1 seconds is a Duration."""
    import dataclasses

    legacy = load_manifest(_legacy_ai_gate(tmp_path), suppress_deprecation_warning=True)
    (latency,) = [t for t in legacy.judgment_thresholds if t.type == "feedback_latency"]
    bound = f"{2**53 + 1}s"
    legacy.judgment_thresholds = [dataclasses.replace(latency, bounds={"maximum_p50": bound})]
    lost: list[str] = []

    doc = _legacy_to_srm_v1(legacy, lost)

    assert "slos" not in doc["spec"]
    assert len(lost) == 1 and bound in lost[0]


def _auth_api_with(tmp_path: Path, edit: Any) -> Any:
    """examples/services/auth-api.yaml with *edit* applied to its parsed
    YAML, written out and loaded through common's legacy loader."""
    data = yaml.safe_load(AUTH_API.read_text(encoding="utf-8"))
    edit(data)
    path = tmp_path / "auth-api.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return load_manifest(path, suppress_deprecation_warning=True)


# A bound on an SLO that is not typed ``latency``. Both shapes come from
# nthlayer-common's legacy loader, not from migrate: it fills threshold_ms for
# every SLO (parser/loader.py, the legacy SLO construction), types `errors-p99`
# by its name ("`errors-p99` with a threshold stays error_rate",
# _infer_legacy_slo_type), and keeps an indicator.type as written.
_NON_LATENCY_BOUNDS = [
    pytest.param(
        {
            "kind": "SLO",
            "name": "errors-p99",
            "spec": {"objective": 99, "window": "30d", "threshold_ms": 300},
        },
        "error_rate",
        id="typed-by-name",
    ),
    pytest.param(
        {
            "kind": "SLO",
            "name": "p99",
            "spec": {
                "objective": 99,
                "window": "30d",
                "indicator": {"type": "Latency", "threshold_ms": 300},
            },
        },
        "Latency",
        id="type-as-written",
    ),
]


@pytest.mark.parametrize(("resource", "loaded_type"), _NON_LATENCY_BOUNDS)
def test_bound_on_a_non_latency_slo_is_reported(
    resource: dict[str, Any], loaded_type: str, tmp_path: Path
) -> None:
    """srm/v1 has a bound only on a latency SLO, so the SLO is written as
    before and its bound is reported, not dropped silently."""
    legacy = _auth_api_with(tmp_path, lambda data: data["resources"].append(resource))
    name = resource["name"]
    (loaded,) = [s for s in legacy.slos if s.name == name]
    assert (loaded.slo_type, loaded.threshold_ms) == (loaded_type, 300.0), "fixture drifted"
    lost: list[str] = []

    doc = _legacy_to_srm_v1(legacy, lost)

    assert doc["spec"]["slos"][name] == {"type": loaded_type, "target": 99.0, "window": "30d"}
    assert (
        f"{name}: threshold_ms=300.0 (v2 carries a bound only on a latency SLO, "
        f"and this one is typed {loaded_type!r})"
    ) in lost


def test_unit_declared_beside_a_latency_bound_is_reported(tmp_path: Path) -> None:
    """Derived: auth-api's latency-p95 (threshold_ms: 200) with ``unit: s``
    added, which the legacy loader keeps (spec.unit). The bound is in
    milliseconds by its key, so the file says ms; the declared unit is
    reported."""

    def add_unit(data: Any) -> None:
        (slo,) = [r for r in data["resources"] if r.get("name") == "latency-p95"]
        slo["spec"]["unit"] = "s"

    legacy = _auth_api_with(tmp_path, add_unit)
    assert {s.name: s.unit for s in legacy.slos}["latency-p95"] == "s", "fixture drifted"
    lost: list[str] = []

    doc = _legacy_to_srm_v1(legacy, lost)

    slo = doc["spec"]["slos"]["latency-p95"]
    assert (slo["target"], slo["unit"]) == (200, "ms")
    assert "latency-p95: unit='s' (the bound is threshold_ms, written in ms)" in lost


def test_unit_ms_declared_beside_a_latency_bound_is_not_reported(tmp_path: Path) -> None:
    """Derived, as the test above, with ``unit: ms``: the written unit is the
    declared one, so there is nothing to report about it. Only the objective
    is not carried."""

    def add_unit(data: Any) -> None:
        (slo,) = [r for r in data["resources"] if r.get("name") == "latency-p95"]
        slo["spec"]["unit"] = "ms"

    legacy = _auth_api_with(tmp_path, add_unit)
    assert {s.name: s.unit for s in legacy.slos}["latency-p95"] == "ms", "fixture drifted"
    lost: list[str] = []

    doc = _legacy_to_srm_v1(legacy, lost)

    slo = doc["spec"]["slos"]["latency-p95"]
    assert (slo["target"], slo["unit"]) == (200, "ms")
    assert [item for item in lost if item.startswith("latency-p95:")] == []
