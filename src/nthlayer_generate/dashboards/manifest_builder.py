"""Dashboard builder for ReliabilityManifest.

Adapts ReliabilityManifest to the existing DashboardBuilderSDK by converting
manifest data to ServiceContext + Resources, then delegating.

Supports both OpenSRM and legacy formats through the unified manifest model.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import structlog
from nthlayer_common.manifest import (
    Dependency,
    ReliabilityManifest,
    SLODefinition,
    SourceFormat,
)

from nthlayer_generate.core.slo_kind import slo_kind
from nthlayer_generate.core.slo_queries import has_own_queries
from nthlayer_generate.dashboards.builder_sdk import DashboardBuilderSDK
from nthlayer_generate.dashboards.templates import get_template_or_none
from nthlayer_generate.recording_rules.manifest_builder import slo_value_series_by_slo
from nthlayer_generate.specs.context import service_context_from_manifest
from nthlayer_generate.specs.helpers import dependency_technology
from nthlayer_generate.specs.models import Resource, ServiceContext

logger = structlog.get_logger()

# Dependency types drawn from a technology template, and the key each is
# listed under in the Dependencies resource.
_TECHNOLOGY_SPEC_KEYS = {"database": "databases", "cache": "caches", "queue": "queues"}

# The key a manifest declares a database's technology with, and where it
# goes, by the format it was loaded from: where nthlayer-common's parsers
# read Dependency.database_type.
# The legacy loader takes it from the entry's ``type:`` (parser/loader.py),
# the srm/v1 parser from ``database_type`` (parser/v1.py). The v2 format has
# no type key on a dependency (opensrm spec/v2 AUTHORING.md 7.5), so it loads
# as an api dependency, and the builder reads the kind from its ref instead
# (_is_untyped_resource); common refuses a v2 ``type`` key since 6.5.1
# (opensrm-fyo4.3), and v2 has no key for a technology, hence no v2 entry. The legacy key fits an entry
# under ``databases:``; one under the flat ``services:`` list has no such key.
_TECHNOLOGY_KEYS = {
    SourceFormat.LEGACY: ("type", "the database entry"),
    SourceFormat.SRM_V1: ("database_type", "the dependency"),
}

# A technology that has a dashboard template, named in the hint as an example
# of a value that yields panels and not a second skip. It is an example: the
# value to set is the database's own technology.
_EXAMPLE_TECHNOLOGY = "postgresql"

# The entity kind of a v2 dependency's ``service`` ref that names a database,
# cache or queue rather than a service (opensrm spec/v2 AUTHORING.md 7.5: "the
# entity ref kind carries it"). nthlayer-common's v2 parser accepts only the
# kinds ``component`` and ``resource``, spelled exactly so.
_RESOURCE_REF_KIND = "resource"


def _is_untyped_resource(dep: Dependency) -> bool:
    """A v2 dependency on a ``resource:`` entity.

    v2 has no dependency ``type`` key (AUTHORING 7.5; nthlayer-common refuses
    it since 6.5.1, opensrm-fyo4.3), so common loads every v2 dependency as
    ``api``, and a resource is never an API. Without this check a database
    named by its ref would get API panels (opensrm-fyo4.2). Only the v2
    parser sets ``service_ref``, so legacy and srm/v1 dependencies never
    match (opensrm-8jm7).
    """
    if not dep.service_ref:
        return False
    kind, _, _ = dep.service_ref.partition(":")
    return kind == _RESOURCE_REF_KIND


class ManifestDashboardBuilder:
    """Builds Grafana dashboards from ReliabilityManifest using Foundation SDK.

    Uses adapter pattern: converts manifest to ServiceContext + Resources,
    then delegates to DashboardBuilderSDK for actual panel generation.
    """

    def __init__(
        self,
        manifest: ReliabilityManifest,
        full_panels: bool = False,
        discovery_client: Any = None,
        enable_validation: bool = False,
        prometheus_url: Optional[str] = None,
        custom_metric_overrides: Optional[Dict[str, str]] = None,
        use_intent_templates: bool = True,
    ):
        """Initialize builder with manifest.

        Args:
            manifest: ReliabilityManifest instance
            full_panels: Has no effect: every dashboard has all template panels (opensrm-l0xo)
            discovery_client: Optional for validation
            enable_validation: Whether to validate against discovered metrics
            prometheus_url: URL for metric discovery
            custom_metric_overrides: Dict of intent -> custom metric mappings
            use_intent_templates: Whether to use intent-based templates
        """
        self.manifest = manifest

        # Convert manifest to legacy types for delegation
        context = self._manifest_to_context()
        resources = self._manifest_to_resources(context)

        # Delegate to existing builder
        self._builder = DashboardBuilderSDK(
            service_context=context,
            resources=resources,
            full_panels=full_panels,
            discovery_client=discovery_client,
            enable_validation=enable_validation,
            prometheus_url=prometheus_url,
            custom_metric_overrides=custom_metric_overrides,
            use_intent_templates=use_intent_templates,
        )

    def build(self) -> Dict[str, Any]:
        """Build dashboard JSON.

        Returns:
            Dashboard JSON dictionary ready for Grafana API.
        """
        return self._builder.build()

    def _manifest_to_context(self):
        """Convert manifest to ServiceContext."""
        return service_context_from_manifest(self.manifest)

    def _manifest_to_resources(self, context: ServiceContext) -> List[Resource]:
        """Convert manifest SLOs and dependencies to Resources."""
        resources: List[Resource] = []

        # Convert SLOs
        value_series = slo_value_series_by_slo(self.manifest)
        for slo in self.manifest.slos:
            if slo_kind(slo) is None:
                # No rule family (custom, freshness, lag): the SLO panel
                # charts a percentage against "Target: N%", and with no
                # query falls back to a request-rate default. Neither holds
                # for this SLO, so it gets no panel (opensrm-onc6).
                continue
            indicator: Dict[str, Any] = {}
            if slo.slo_type:
                indicator["type"] = slo.slo_type
            if slo.indicator_query:
                indicator["query"] = slo.indicator_query

            spec: Dict[str, Any] = {
                "objective": slo.target,
                "window": slo.window,
            }
            if indicator:
                spec["indicator"] = indicator
            # Read by the health panels (opensrm-svrf): a judgment SLO counts
            # decisions, not HTTP requests, and an SLO with its own good/bad
            # and total queries reads its own metrics, even when (bad + total)
            # nthlayer-common composes no indicator query for it.
            if slo.is_judgment_slo():
                spec["judgment_type"] = slo.judgment_type
            if has_own_queries(slo):
                spec["own_queries"] = True
            # Read by the SLO panel, which plots a 0-1 ratio as a percentage.
            if _plots_good_over_total(slo):
                spec["query_is_ratio"] = True
            # What the SLO panel plots when the SLO has no query of its own:
            # the series the recording rules write for it (opensrm-z3lx).
            if slo.name in value_series:
                spec["value_query"] = _slo_panel_query(slo, value_series[slo.name])

            resources.append(
                Resource(
                    kind="SLO",
                    name=slo.name,
                    spec=spec,
                    context=context,
                )
            )

        # Convert dependencies
        if self.manifest.dependencies:
            dep_spec: Dict[str, Any] = {
                "databases": [],
                "caches": [],
                "services": [],
                "queues": [],
            }
            for dep in self.manifest.dependencies:
                if _is_untyped_resource(dep):
                    # Not an API, and v2 has no key naming its technology, so
                    # there is no template to draw panels from (opensrm-fyo4.2).
                    logger.warning(
                        "dashboard_dependency_skipped",
                        dependency=dep.name,
                        dependency_type=None,
                        technology=None,
                        reason="resource_not_an_api",
                        service_ref=dep.service_ref,
                        hint=(
                            "a v2 resource dependency gets no panels: v2 has no "
                            "key naming its technology yet"
                        ),
                    )
                    continue
                if dep.type in _TECHNOLOGY_SPEC_KEYS:
                    # One rule set with alerts and loki (wo62.4 D5,
                    # specs.helpers.dependency_technology): the declared
                    # technology; without one, a cache or queue is inferred
                    # from its name and then defaulted, a database is not.
                    technology = dependency_technology(dep)
                    if technology is None or get_template_or_none(technology) is None:
                        # Rob, 2026-10-28, and for databases 2026-10-29 (E6,
                        # opensrm-wo62.4.16): a technology with no dashboard
                        # template is left out with a warning, as alerts skip
                        # it, rather than failing the whole dashboard.
                        skipped: Dict[str, Any] = {
                            "dependency": dep.name,
                            "dependency_type": dep.type,
                            "technology": technology,
                            "reason": "no_dashboard_template",
                        }
                        if technology is None:
                            # Nothing to look a template up by. Only a
                            # database gets here: a cache or queue is
                            # inferred from its name or defaulted.
                            skipped["reason"] = "no_technology_declared"
                            declared_with = _TECHNOLOGY_KEYS.get(self.manifest.source_format)
                            if declared_with:
                                key, where = declared_with
                                skipped["technology_key"] = key
                                skipped["example_technology"] = _EXAMPLE_TECHNOLOGY
                                skipped["hint"] = (
                                    f"set {key} on {where} to the database's technology; "
                                    f"one with a dashboard template, such as "
                                    f"{_EXAMPLE_TECHNOLOGY}, gets panels"
                                )
                        logger.warning("dashboard_dependency_skipped", **skipped)
                        continue
                    dep_spec[_TECHNOLOGY_SPEC_KEYS[dep.type]].append(
                        {
                            "name": dep.name,
                            "type": technology,
                        }
                    )
                elif dep.type == "api":
                    dep_spec["services"].append(
                        {
                            "name": dep.name,
                            "type": dep.type,
                        }
                    )
                else:
                    logger.warning(
                        "Unknown dependency type '%s' for '%s', skipping",
                        dep.type,
                        dep.name,
                    )

            resources.append(
                Resource(
                    kind="Dependencies",
                    name="dependencies",
                    spec=dep_spec,
                    context=context,
                )
            )

        return resources


def build_dashboard_from_manifest(
    manifest: ReliabilityManifest,
    full_panels: bool = False,
    prometheus_url: Optional[str] = None,
) -> Dict[str, Any]:
    """Build Grafana dashboard from ReliabilityManifest.

    Convenience wrapper: builds a ManifestDashboardBuilder for the manifest and
    returns its result.

    Args:
        manifest: ReliabilityManifest instance
        full_panels: Has no effect: every dashboard has all template panels (opensrm-l0xo)
        prometheus_url: Optional Prometheus URL for metric discovery

    Returns:
        Dashboard JSON dictionary
    """
    builder = ManifestDashboardBuilder(
        manifest=manifest,
        full_panels=full_panels,
        prometheus_url=prometheus_url,
    )
    return builder.build()


def _plots_good_over_total(slo: SLODefinition) -> bool:
    """Whether the SLO's own query is its good/total ratio, 0-1.

    nthlayer-common composes that query from a v2 ratioMetric, and this compares
    against the exact text it writes (nthlayer_common/manifest/openslo/parser.py).
    An SLO can also declare a query beside its good, bad and total ones (v2 with
    bad and total, or the legacy format), and then the panel plots that query.
    """
    composed = f"({slo.good_query}) / ({slo.total_query})"
    return has_own_queries(slo) and slo.indicator_query == composed


def _slo_panel_query(slo: Any, series: str) -> str:
    """The SLO panel's query, a percentage read against the SLO's target.

    ``series`` is the SLO's value series (``slo_value_series_by_slo``), 0-1.
    The canned error_rate ratio and a judgment ratio are bad fractions
    while the target is a good one (a v2 judgment target is stored as its
    0-100 SLI floor, nthlayer-common judgment_target_percent), so those
    panels plot 1 minus the ratio, as the error_rate budget does. srm/v1's
    mixed judgment units are not normalised (deprecated, Rob 2026-12-15).
    """
    bad_fraction = slo.is_judgment_slo() or (
        slo_kind(slo) == "error_rate" and not has_own_queries(slo)
    )
    if bad_fraction:
        return f"(1 - {series}) * 100"
    return f"{series} * 100"
