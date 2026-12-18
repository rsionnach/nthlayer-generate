"""Tests for building simulation models from manifests."""

from __future__ import annotations

import pytest
from nthlayer_common.manifest import (
    Dependency,
    ReliabilityManifest,
    SLODefinition,
)

from nthlayer_generate.simulate.graph import (
    build_dependency_models,
    build_failure_models,
)


def _make_manifest(
    name: str,
    avail_target: float = 99.9,
    deps: list[Dependency] | None = None,
) -> ReliabilityManifest:
    return ReliabilityManifest(
        name=name,
        team="test",
        tier="standard",
        type="api",
        # slo_type: srm/v1 SLOs are keyed by type
        # (opensrm spec/v1/schema.json @859424a /definitions/SLOs, additionalProperties: false)
        slos=[
            SLODefinition(
                name="availability", target=avail_target, slo_type="availability", window="30d"
            )
        ],
        dependencies=deps or [],
    )


class TestBuildFailureModels:
    def test_single_manifest(self):
        manifest = _make_manifest("svc-a", avail_target=99.9)
        models = build_failure_models([manifest])
        assert len(models) == 1
        assert models[0].name == "svc-a"
        assert models[0].availability_target == pytest.approx(0.999)

    def test_availability_as_percentage_vs_ratio(self):
        manifest = _make_manifest("svc", avail_target=99.95)
        models = build_failure_models([manifest])
        assert models[0].availability_target == pytest.approx(0.9995)

    def test_availability_as_ratio(self):
        manifest = _make_manifest("svc", avail_target=0.999)
        models = build_failure_models([manifest])
        assert models[0].availability_target == pytest.approx(0.999)

    def test_no_availability_slo_raises(self):
        manifest = ReliabilityManifest(name="svc", team="t", tier="standard", type="api", slos=[])
        with pytest.raises(ValueError, match="availability"):
            build_failure_models([manifest])


class TestBuildDependencyModels:
    def test_critical_dependency(self):
        deps = [Dependency(name="db", type="database", critical=True)]
        manifest = _make_manifest("svc", deps=deps)
        dep_models = build_dependency_models([manifest])
        assert len(dep_models) == 1
        assert dep_models[0].from_service == "svc"
        assert dep_models[0].to_service == "db"
        assert dep_models[0].critical is True

    def test_non_critical_dependency(self):
        deps = [Dependency(name="cache", type="cache", critical=False)]
        manifest = _make_manifest("svc", deps=deps)
        dep_models = build_dependency_models([manifest])
        assert dep_models[0].critical is False

    def test_multiple_manifests(self):
        m1 = _make_manifest("a", deps=[Dependency(name="b", type="api", critical=True)])
        m2 = _make_manifest("b")
        dep_models = build_dependency_models([m1, m2])
        assert len(dep_models) == 1


# --- the availability SLO is found by kind (opensrm-wdhy) ----------------------
#
# Shapes from what the manifest parsers produce, not from simulate: a v2 SLO's
# name is free text and its kind separate (worker.yaml's
# reconciliation-success-rate loads as kind availability, target 99.5:
# tests/golden/data/load/v2__services__worker.json); legacy manifests pair an
# SLO named "availability" with per-feature success rates (mobile-api.yaml's
# auth-success-rate), and common types judgment SLOs as availability too
# (ai-gate.reliability.yaml's reversal_rate, target 0.05).


def _with_slos(*slos: SLODefinition) -> ReliabilityManifest:
    return ReliabilityManifest(name="svc", team="t", tier="standard", type="api", slos=list(slos))


def _slo(name: str, target: float, slo_type: str | None = "availability") -> SLODefinition:
    return SLODefinition(name=name, target=target, slo_type=slo_type, window="30d")


class TestTheAvailabilitySloIsFoundByKind:
    def test_a_v2_availability_slo_with_another_name_is_simulated(self):
        manifest = _with_slos(
            _slo("reconciliation-success-rate", 99.5),
            _slo("reconciliation-processing-time", 95.0, slo_type="latency"),
        )
        assert build_failure_models([manifest])[0].availability_target == pytest.approx(0.995)

    def test_an_slo_named_availability_wins_over_other_availability_kinds(self):
        manifest = _with_slos(
            _slo("auth-success-rate", 99.0),
            _slo("availability", 99.9),
            _slo("reversal_rate", 0.05),
        )
        assert build_failure_models([manifest])[0].availability_target == pytest.approx(0.999)

    def test_several_availability_kinds_none_named_so_are_refused_by_name(self):
        manifest = _with_slos(_slo("success-rate", 95.0), _slo("data-quality", 99.0))
        with pytest.raises(ValueError, match="2 availability SLOs") as refused:
            build_failure_models([manifest])
        assert "'success-rate'" in str(refused.value)
        assert "'data-quality'" in str(refused.value)

    def test_a_latency_slo_named_availability_is_not_the_availability_slo(self):
        # The kind decides, not the name: before, this was simulated as 95%.
        manifest = _with_slos(_slo("availability", 95.0, slo_type="latency"))
        with pytest.raises(ValueError, match="has no availability SLO"):
            build_failure_models([manifest])

    def test_a_kindless_slo_named_availability_is_found_by_its_name(self):
        # slo_kind reads the name when an SLO has no type (core/slo_kind.py).
        manifest = _with_slos(_slo("availability", 99.0, slo_type=None))
        assert build_failure_models([manifest])[0].availability_target == pytest.approx(0.99)

    def test_a_judgment_slo_is_never_the_availability_slo(self):
        # common loads a v2 reversal_rate SLO (maximum 0.05) as kind
        # availability, target 95 (service-manifest-full.yaml's judgment_slo).
        judgment = _slo("payment-service-reversal_rate", 95.0)
        judgment.judgment_type = "reversal_rate"
        with pytest.raises(ValueError, match="has no availability SLO"):
            build_failure_models([_with_slos(judgment)])

    def test_judgment_slos_do_not_make_an_availability_slo_one_of_several(self):
        judgment = _slo("payment-service-hcf", 98.0)
        judgment.judgment_type = "high_confidence_failure"
        manifest = _with_slos(_slo("payment-availability", 99.95), judgment)
        assert build_failure_models([manifest])[0].availability_target == pytest.approx(0.9995)

    @pytest.mark.parametrize("target", [100.0, 1.0], ids=["percent", "ratio"])
    def test_a_target_of_100_percent_is_refused_naming_the_slo(self, target: float):
        manifest = _with_slos(_slo("reconciliation-success-rate", target))
        with pytest.raises(ValueError, match="'reconciliation-success-rate'"):
            build_failure_models([manifest])
