"""Build simulation models from OpenSRM manifests."""

from __future__ import annotations

from nthlayer_common.manifest import ReliabilityManifest

from nthlayer_generate.core.slo_kind import slo_kind
from nthlayer_generate.simulate.models import (
    DependencyModel,
    ServiceFailureModel,
    derive_failure_model,
)


def _normalize_availability(target: float) -> float:
    """Normalize availability target to a 0-1 ratio.
    Values > 1 are treated as percentages (e.g., 99.9 → 0.999).
    Values <= 1 are treated as ratios (e.g., 0.999).
    """
    if target > 1.0:
        return target / 100.0
    return target


def _get_availability_target(manifest: ReliabilityManifest) -> float:
    """The target of the manifest's one availability SLO, as a 0-1 ratio.

    Found by kind, as every other generator finds it (core.slo_kind): in v2
    an SLO's name is free text, so ``reconciliation-success-rate`` is an
    availability SLO too (opensrm-wdhy). A manifest with none cannot be
    simulated. With several, the one named ``availability`` is the service's
    own (legacy manifests pair it with per-feature success rates, and
    nthlayer-common types judgment SLOs as availability too); with several
    and none so named, it is refused, naming them, rather than simulated
    against a target picked for it (Rob's ruling, 2026-12-18).

    A judgment SLO is never a candidate, though common gives it the kind
    availability: its target bounds a judgment rate (a 5% reversal limit
    loads as 95), not the service's uptime (Rob's ruling, 2026-12-18).
    A target of 100% or more is refused: it leaves no failures to model.
    """
    found = [
        slo
        for slo in manifest.slos
        if slo_kind(slo) == "availability" and not slo.is_judgment_slo()
    ]
    if not found:
        raise ValueError(
            f"Service '{manifest.name}' has no availability SLO — required for simulation"
        )
    named = [slo for slo in found if slo.name == "availability"]
    if len(found) > 1 and len(named) == 1:
        found = named
    if len(found) > 1:
        names = ", ".join(repr(slo.name) for slo in found)
        raise ValueError(
            f"Service '{manifest.name}' has {len(found)} availability SLOs ({names}); "
            f"simulation needs exactly one"
        )
    target = _normalize_availability(found[0].target)
    if target >= 1.0:
        raise ValueError(
            f"Service '{manifest.name}' availability SLO '{found[0].name}' has a target of "
            f"100% or more, which leaves no failures to simulate"
        )
    return target


def build_failure_models(
    manifests: list[ReliabilityManifest],
    default_mttr_hours: float = 1.0,
) -> list[ServiceFailureModel]:
    """Build failure models from manifests."""
    models: list[ServiceFailureModel] = []
    for manifest in manifests:
        avail = _get_availability_target(manifest)
        model = derive_failure_model(
            name=manifest.name,
            availability_target=avail,
            mttr_hours=default_mttr_hours,
        )
        models.append(model)
    return models


def build_dependency_models(
    manifests: list[ReliabilityManifest],
) -> list[DependencyModel]:
    """Build dependency models from manifests."""
    dep_models: list[DependencyModel] = []
    for manifest in manifests:
        for dep in manifest.dependencies:
            dep_models.append(
                DependencyModel(
                    from_service=manifest.name,
                    to_service=dep.name,
                    critical=dep.critical,
                )
            )
    return dep_models
