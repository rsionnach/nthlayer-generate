"""
Contract registry and dependency validation.

Implements OpenSRM spec sections 11.2 and 11.3:
- File-based contract registry (11.3 Optional)
- Dependency expectation validation (11.3 Recommended)
- Transitive feasibility check (11.3 Optional)

All validation produces warnings (not errors) per spec.
"""

from __future__ import annotations

import math
import warnings
from dataclasses import dataclass
from pathlib import Path

import structlog
from nthlayer_common.manifest import (
    Dependency,
    ReliabilityContract,
    ReliabilityManifest,
    SourceFormat,
)

from nthlayer_generate.specs.scan import could_not_tell_line, scan_ref_root

logger = structlog.get_logger()

# Decimal places for comparing and printing availabilities: enough to absorb
# float noise (99.9 / 100 is 0.9990000000000001) without hiding a real gap.
# Ratios are rounded to _RATIO_PLACES; their percentage form, which is the
# ratio times 100, to two fewer.
_RATIO_PLACES = 12
_PCT_PLACES = _RATIO_PLACES - 2


@dataclass(frozen=True)
class UnloadedRegistryFile:
    """A manifest in the registry directory that did not load.

    ``error`` is the loader's own message. Whatever contracts the file
    declares are not in the registry, so no check was made against them.
    """

    path: Path
    error: str


class ContractRegistry:
    """
    Registry of service contracts for cross-service validation.

    Stores each service's contracts (``manifest.contracts``: one for srm/v1,
    any number for v2) indexed by service name, enabling dependency
    expectation validation and transitive feasibility checks.
    """

    def __init__(self) -> None:
        self._contracts: dict[str, list[ReliabilityContract]] = {}
        self._unloaded: list[UnloadedRegistryFile] = []
        self._unclassified: list[Path] = []

    def register(self, manifest: ReliabilityManifest) -> None:
        """Register a manifest's contracts by service name.

        A manifest with no contracts is skipped, so ``has_contract`` stays
        False for it.
        """
        if manifest.contracts:
            self._contracts[manifest.name] = list(manifest.contracts)

    def get_contracts(self, name: str) -> list[ReliabilityContract]:
        """Contracts registered for a service; empty if none."""
        return list(self._contracts.get(name, []))

    def promised_availability(self, name: str) -> float | None:
        """The weakest availability a service promises, or None.

        The minimum ``promise.availability`` over the service's contracts
        that declare one: the weakest promise is the most a consumer may rely
        on (spec §5.2). None when no contract declares availability.
        """
        promised = [
            c.promise.availability
            for c in self._contracts.get(name, [])
            if c.promise.availability is not None
        ]
        return min(promised) if promised else None

    def has_contract(self, name: str) -> bool:
        """Check if a service has a registered contract."""
        return name in self._contracts

    @property
    def services(self) -> list[str]:
        """Sorted list of registered service names."""
        return sorted(self._contracts.keys())

    @property
    def unloaded(self) -> list[UnloadedRegistryFile]:
        """Files ``from_directory`` found but could not load, in scan order."""
        return list(self._unloaded)

    @property
    def unclassified(self) -> list[Path]:
        """Files ``from_directory`` could not tell were manifests, in scan order.

        classify_manifest_file's UNREADABLE (opensrm-3435): a file that could
        not be read, or does not parse while naming an OpenSRM format. Any
        contracts such a file declares are not in the registry.
        """
        return list(self._unclassified)

    @classmethod
    def from_manifests(cls, manifests: list[ReliabilityManifest]) -> ContractRegistry:
        """Build registry from a list of pre-loaded manifests."""
        registry = cls()
        for manifest in manifests:
            registry.register(manifest)
        return registry

    @classmethod
    def from_directory(
        cls, directory: str | Path, ref_root: str | Path | None = None
    ) -> ContractRegistry:
        """
        Build registry by scanning a directory for manifest files.

        Classifies each file with classify_manifest_file(): a manifest is
        loaded and its contracts registered, any other YAML is skipped, and
        a file it cannot tell about is recorded in ``unclassified``
        (opensrm-3435). ``ref_root`` is the load root for the v2 ``$ref``
        paths of the manifests inside that root (see scan_ref_root).
        """
        from nthlayer_common.manifest import (
            ManifestFileKind,
            ManifestLoadError,
            classify_manifest_file,
        )
        from nthlayer_common.manifest.target_validation import TargetConventionWarning

        from nthlayer_generate.specs.loading import load_manifest

        registry = cls()
        path = Path(directory)

        if not path.is_dir():
            logger.warning("Contract registry directory not found: %s", directory)
            return registry

        for pattern in ("*.yaml", "*.yml"):
            for file_path in sorted(path.rglob(pattern)):
                kind = classify_manifest_file(file_path)
                if kind is ManifestFileKind.UNREADABLE:
                    # A directory named like YAML is not a file at all. (One
                    # named like a manifest is MANIFEST by name, and its load
                    # error is reported below, as before.)
                    if not file_path.is_dir():
                        registry._unclassified.append(file_path)
                    continue
                if kind is not ManifestFileKind.MANIFEST:
                    continue
                try:
                    # The registry only reads contracts; a target-convention
                    # warning about a registry file is not about the file the
                    # caller is validating.
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore", TargetConventionWarning)
                        manifest = load_manifest(
                            file_path,
                            suppress_deprecation_warning=True,
                            ref_root=scan_ref_root(file_path, ref_root),
                        )
                except (ManifestLoadError, OSError, ValueError) as e:
                    # The failures validate_service_file reports for the file
                    # it is given; OSError is a file that cannot be read.
                    # Recorded, not only logged: the caller has to be able
                    # to say that this file's contracts were not checked.
                    logger.debug("Skipping %s: %s", file_path, e)
                    registry._unloaded.append(UnloadedRegistryFile(path=file_path, error=str(e)))
                    continue
                registry.register(manifest)

        return registry


def unloaded_registry_file_warnings(registry: ContractRegistry) -> list[str]:
    """One warning per registry file that did not load, then one for every
    file the scan could not classify.

    Without them a provider whose manifest is broken, or cannot be read,
    looks the same as a provider that promises nothing: the checks below
    find no contract and say nothing (opensrm-ohs1, opensrm-3435).
    """
    found = [
        f"Registry file {unloaded.path} did not load, so its contracts were not checked: "
        f"{unloaded.error}"
        for unloaded in registry.unloaded
    ]
    unclassified = could_not_tell_line(registry.unclassified)
    if unclassified is not None:
        found.append(f"Contract registry {unclassified}")
    return found


def _expected_ratio(manifest: ReliabilityManifest, dep: Dependency) -> float | None:
    """A dependency's expected availability as a ratio, or None if undeclared.

    opensrm/v2 stores ``expected_availability`` as a Ratio (0.9995, schema.json
    ``expected_availability``) and common's parser keeps it unconverted; srm/v1
    and legacy declare a percentage (99.95).
    """
    if not (dep.slo and dep.slo.availability is not None):
        return None
    value = float(dep.slo.availability)
    if manifest.source_format == SourceFormat.OPENSRM_V2:
        return value
    return value / 100.0


def _pct(ratio: float) -> float:
    """Ratio as the percentage the warnings print, rounded to hide float noise."""
    return round(ratio * 100, _PCT_PLACES)


def validate_dependency_expectations(
    manifest: ReliabilityManifest,
    registry: ContractRegistry,
) -> list[str]:
    """
    Validate that dependency SLO expectations don't exceed provider contracts.

    For each dependency with an availability expectation, checks that:
    - The expected availability doesn't exceed the provider's contract
    - Critical dependencies have a contract in the registry

    Returns list of warning strings.
    """
    warnings: list[str] = []

    for dep in manifest.dependencies:
        promised = registry.promised_availability(dep.name)

        expected = _expected_ratio(manifest, dep)
        if (
            expected is not None
            and promised is not None
            # rounded: 99.9 / 100 is 0.9990000000000001, which must not exceed 0.999
            and round(expected, _RATIO_PLACES) > round(promised, _RATIO_PLACES)
        ):
            # Both are ratios here; the message prints percentages.
            warnings.append(
                f"Dependency '{dep.name}': expected availability "
                f"({_pct(expected)}%) exceeds provider contract "
                f"({_pct(promised)}%)"
            )

        if dep.critical and not registry.has_contract(dep.name):
            warnings.append(f"Critical dependency '{dep.name}' has no contract in registry")

    return warnings


def validate_transitive_feasibility(
    manifest: ReliabilityManifest,
    registry: ContractRegistry,
) -> list[str]:
    """
    Check if the service's contracts are feasible given dependency availabilities.

    Uses a serial chain model: theoretical_max = product(dep_availabilities).
    Checks each of the manifest's contracts that declares availability; only
    runs if at least one does. With several contracts, each infeasibility
    message names its contract (spec §5.2); with one, the message is as before.

    Returns list of warning strings.
    """
    warnings: list[str] = []

    promising = [
        (contract, availability)
        for contract in manifest.contracts
        if (availability := contract.promise.availability) is not None
    ]
    if not promising:
        return warnings

    # Collect critical dep availabilities
    availabilities: list[float] = []
    unknown_deps: list[str] = []

    for dep in manifest.dependencies:
        if not dep.critical:
            continue

        # Try registry first, then fall back to expected SLO
        promised = registry.promised_availability(dep.name)
        if promised is not None:
            availabilities.append(promised)
        elif (expected := _expected_ratio(manifest, dep)) is not None:
            availabilities.append(expected)
        else:
            unknown_deps.append(dep.name)

    for dep_name in unknown_deps:
        warnings.append(
            f"Critical dependency '{dep_name}' has unknown availability "
            f"(cannot verify transitive feasibility)"
        )

    if not availabilities:
        return warnings

    # Serial chain: P(all up) = P1 * P2 * ... * Pn
    theoretical_max = math.prod(availabilities)

    for contract, availability in promising:
        if theoretical_max < availability:
            message = (
                f"Contract availability ({availability}) may be "
                f"infeasible: critical dependency chain theoretical max is "
                f"{theoretical_max:.6f}"
            )
            if len(manifest.contracts) > 1:
                message += f" (contract '{contract.name}')"
            warnings.append(message)

    return warnings
