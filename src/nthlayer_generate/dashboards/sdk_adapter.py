"""
SDK Adapter - Bridge between NthLayer abstractions and Grafana Foundation SDK.

This module converts NthLayer service specifications into Grafana Foundation SDK
builders, providing type-safe dashboard generation with official Grafana support.
"""

from typing import Any, Dict, List, Optional

from grafana_foundation_sdk.builders import (
    common,
    dashboard,
    gauge,
    prometheus,
    stat,
    timeseries,
)
from grafana_foundation_sdk.builders.dashboard import Row
from grafana_foundation_sdk.cog.encoder import JSONEncoder
from grafana_foundation_sdk.models import common as common_models
from grafana_foundation_sdk.models import dashboard as dashboard_models

from nthlayer_generate.core.dashboard_uid import dashboard_uid
from nthlayer_generate.dashboards.models import Panel, TemplateVariable
from nthlayer_generate.specs.models import ServiceContext

# A single step, for a value that is neither good nor bad. A panel with no
# thresholds gets Grafana's default, green and then red from 80 (opensrm-ehc9y).
_NEUTRAL: List[Dict[str, Any]] = [{"value": 0, "color": "text"}]


def _thresholds(steps: List[Dict[str, Any]]) -> dashboard.ThresholdsConfig:
    """``steps`` in ascending order. Grafana gives the lowest one no value: it
    is the colour of everything below the second."""
    ordered = sorted(steps, key=lambda step: step["value"])
    return (
        dashboard.ThresholdsConfig()
        .mode(dashboard_models.ThresholdsMode.ABSOLUTE)
        .steps(
            [
                dashboard_models.Threshold(value=step["value"] if i else None, color=step["color"])
                for i, step in enumerate(ordered)
            ]
        )
    )


class SDKAdapter:
    """Adapter to convert NthLayer models to Grafana Foundation SDK builders."""

    @staticmethod
    def create_dashboard(
        service: ServiceContext, uid: Optional[str] = None, editable: bool = True
    ) -> dashboard.Dashboard:
        """
        Create Grafana dashboard from service context.

        Args:
            service: Service context with metadata
            uid: Optional dashboard UID (defaults to dashboard_uid(service.name))
            editable: Whether dashboard is editable

        Returns:
            Dashboard builder configured with service metadata
        """
        dash = dashboard.Dashboard(f"{service.name} - Service Dashboard")

        # Set UID
        dash_uid = uid or dashboard_uid(service.name)
        dash.uid(dash_uid)

        # Add service metadata as tags
        tags = [service.team, service.tier, service.type]
        if hasattr(service, "environment") and service.environment:
            tags.append(service.environment)
        dash.tags(tags)

        # Set description
        description = f"Auto-generated dashboard for {service.name} service"
        if hasattr(service, "description") and service.description:
            description = service.description
        dash.description(description)

        # Configure dashboard settings
        if editable:
            dash.editable()
        else:
            dash.readonly()

        # Set time range (default: 6 hours)
        dash.time("now-6h", "now")

        # Set timezone to browser
        dash.timezone("browser")

        return dash

    @staticmethod
    def create_row(title: str, collapsed: bool = False) -> Row:
        """
        Create a dashboard row for organizing panels.

        Args:
            title: Row title (e.g., "SLO Metrics", "Service Health", "Dependencies")
            collapsed: Whether the row should be collapsed by default

        Returns:
            Row builder
        """
        row = Row(title)
        if collapsed:
            row.collapsed(True)
        return row

    @staticmethod
    def create_timeseries_panel(
        title: str,
        description: str = "",
        queries: Optional[List[prometheus.Dataquery]] = None,
        unit: Optional[str] = None,
        legend_format: Optional[str] = None,
        decimals: Optional[int] = None,
        thresholds: Optional[List[Dict[str, Any]]] = None,
    ) -> timeseries.Panel:
        """
        Create timeseries panel with Prometheus queries.

        Args:
            title: Panel title
            description: Panel description
            queries: List of Prometheus queries
            unit: Grafana unit id (short, percent, bytes, etc.); None sets no unit
            legend_format: Format for legend labels
            decimals: Decimals shown; None lets Grafana choose
            thresholds: {"value", "color"} steps, each but the lowest a dashed line

        Returns:
            Timeseries panel builder
        """
        panel = timeseries.Panel()
        panel.title(title)

        if description:
            panel.description(description)

        # Add queries
        if queries:
            for query in queries:
                if legend_format and not hasattr(query, "legend_format"):
                    query.legend_format(legend_format)
                panel.with_target(query)

        if unit:
            panel.unit(unit)
        if decimals is not None:
            panel.decimals(decimals)
        if thresholds:
            panel.thresholds(_thresholds(thresholds))
            panel.thresholds_style(  # Grafana draws none of them by default
                common.GraphThresholdsStyleConfig().mode(
                    common_models.GraphTresholdsStyleMode.DASHED
                )
            )

        return panel

    @staticmethod
    def create_stat_panel(
        title: str,
        description: str = "",
        query: Optional[prometheus.Dataquery] = None,
        unit: Optional[str] = None,
        decimals: Optional[int] = None,
        thresholds: Optional[List[Dict[str, Any]]] = None,
    ) -> stat.Panel:
        """
        Create stat panel for single value display.

        Args:
            title: Panel title
            description: Panel description
            query: Prometheus query
            unit: Grafana unit id; None sets no unit
            decimals: Decimals shown; None lets Grafana choose
            thresholds: {"value", "color"} steps; without them the value has no colour

        Returns:
            Stat panel builder
        """
        panel = stat.Panel()
        panel.title(title)

        if description:
            panel.description(description)

        if query:
            panel.with_target(query)
            # A guidance panel has no query, so no value to colour.
            panel.thresholds(_thresholds(thresholds or _NEUTRAL))

        if unit:
            panel.unit(unit)
        if decimals is not None:
            panel.decimals(decimals)

        return panel

    @staticmethod
    def create_gauge_panel(
        title: str,
        description: str = "",
        query: Optional[prometheus.Dataquery] = None,
        unit: Optional[str] = None,
        minimum: Optional[float] = None,
        maximum: Optional[float] = None,
        decimals: Optional[int] = None,
        thresholds: Optional[List[Dict[str, Any]]] = None,
    ) -> gauge.Panel:
        """
        Create gauge panel for percentage/ratio display.

        Args:
            title: Panel title
            description: Panel description
            query: Prometheus query
            unit: Grafana unit id; None sets no unit
            minimum: Value at the start of the gauge
            maximum: Value at its end; without one Grafana uses the largest value
            decimals: Decimals shown; None lets Grafana choose
            thresholds: {"value", "color"} steps; without them Grafana's default,
                red from 80, which suits a gauge that fills up

        Returns:
            Gauge panel builder
        """
        panel = gauge.Panel()
        panel.title(title)

        if description:
            panel.description(description)

        if query:
            panel.with_target(query)

        if unit:
            panel.unit(unit)
        if minimum is not None:
            panel.min(minimum)
        if maximum is not None:
            panel.max(maximum)
        if decimals is not None:
            panel.decimals(decimals)
        if thresholds:
            panel.thresholds(_thresholds(thresholds))

        return panel

    @staticmethod
    def create_text_panel(title: str, content: str = "", mode: str = "markdown") -> Any:
        """
        Create text panel for guidance/documentation.

        Args:
            title: Panel title
            content: Markdown or HTML content
            mode: Content mode ("markdown" or "html")

        Returns:
            Text panel builder (or fallback to dict if SDK doesn't support)
        """
        try:
            from grafana_foundation_sdk.builders import text

            p: Any = text.Panel()
            p.title(title)
            if hasattr(p, "content"):
                p.content(content)
            if hasattr(p, "mode"):
                p.mode(mode)
            return p
        except ImportError:
            # Fallback: create a stat panel with the title indicating guidance
            p = stat.Panel()
            p.title(f"{title}")
            p.description(content)
            return p

    @staticmethod
    def create_guidance_panel(
        title: str, missing_intents: list, exporter_recommendation: str = "", technology: str = ""
    ) -> Any:
        """
        Create a guidance panel with noValue message for missing metrics.

        Uses Grafana's built-in "No data" message configuration to provide
        clear instructions when metrics are unavailable.

        Args:
            title: Panel title
            missing_intents: List of unresolved intent names
            exporter_recommendation: Helm/docker command to install exporter
            technology: Technology name for context

        Returns:
            Stat panel configured with noValue guidance message
        """
        # Build guidance message for noValue
        if exporter_recommendation:
            no_value_msg = f"Install {technology} exporter: {exporter_recommendation}"
        else:
            intent_list = ", ".join(missing_intents[:3])
            if len(missing_intents) > 3:
                intent_list += f" (+{len(missing_intents) - 3} more)"
            no_value_msg = f"Missing metrics: {intent_list}. Add instrumentation."

        # Create stat panel with noValue configuration
        panel = stat.Panel()
        panel.title(f"{title}")
        panel.description(
            f"This panel requires metrics that aren't currently available.\n\n"
            f"**Missing:** {', '.join(missing_intents)}\n\n"
            f"**Solution:** {exporter_recommendation or 'Add custom metrics to service YAML'}"
        )

        # Note: The noValue configuration will be added post-build
        # since the SDK may not support all options directly
        return panel, no_value_msg

    @staticmethod
    def create_prometheus_query(
        expr: str,
        legend_format: Optional[str] = None,
        interval: Optional[str] = None,
        ref_id: str = "A",
    ) -> prometheus.Dataquery:
        """
        Create Prometheus query for panels.

        Args:
            expr: PromQL expression
            legend_format: Legend format (e.g., "{{method}}")
            interval: Query interval (e.g., "30s")
            ref_id: Query reference ID

        Returns:
            Prometheus dataquery
        """
        query = prometheus.Dataquery()
        query.expr(expr)

        if legend_format:
            query.legend_format(legend_format)

        if interval:
            query.interval(interval)

        # Set ref_id if available
        if hasattr(query, "ref_id"):
            query.ref_id(ref_id)

        return query

    @staticmethod
    def convert_panel_to_sdk(panel: Panel) -> Any:
        """
        Convert NthLayer Panel to SDK panel builder.

        Args:
            panel: NthLayer Panel model

        Returns:
            SDK panel builder (timeseries, stat, or gauge)
        """
        # Determine panel type from NthLayer panel
        panel_type = getattr(panel, "type", "timeseries")

        # Create queries
        queries = []
        for target in panel.targets:
            query = SDKAdapter.create_prometheus_query(
                expr=target.expr, legend_format=getattr(target, "legend_format", None)
            )
            queries.append(query)

        # Create appropriate panel type
        sdk_panel: Any
        if panel_type == "stat":
            sdk_panel = SDKAdapter.create_stat_panel(
                title=panel.title,
                description=getattr(panel, "description", ""),
                query=queries[0] if queries else None,
            )
        elif panel_type == "gauge":
            sdk_panel = SDKAdapter.create_gauge_panel(
                title=panel.title,
                description=getattr(panel, "description", ""),
                query=queries[0] if queries else None,
            )
        else:
            # Default to timeseries
            sdk_panel = SDKAdapter.create_timeseries_panel(
                title=panel.title, description=getattr(panel, "description", ""), queries=queries
            )

        return sdk_panel

    @staticmethod
    def serialize_dashboard(dash: dashboard.Dashboard) -> str:
        """
        Serialize dashboard to Grafana JSON.

        Args:
            dash: Dashboard builder

        Returns:
            JSON string for Grafana import
        """
        model = dash.build()
        encoder = JSONEncoder(sort_keys=True, indent=2)
        return encoder.encode(model)

    @staticmethod
    def add_template_variables(
        dash: dashboard.Dashboard, variables: List[TemplateVariable]
    ) -> dashboard.Dashboard:
        """
        Add template variables to dashboard.

        Note: This is a placeholder for future SDK variable support.
        The grafana-foundation-sdk's variable API is not yet fully integrated.
        Dashboard generation currently works without template variables.

        Args:
            dash: Dashboard builder
            variables: List of template variables

        Returns:
            Dashboard unchanged (variables not yet supported)
        """
        # grafana-foundation-sdk variable API integration pending.
        # Variables are not critical for basic dashboard generation.
        return dash


# Convenience functions for common patterns
# Note: These functions are not currently used by the main dashboard
# generation flow (DashboardBuilderSDK.build()). They exist as helpers
# for potential future use cases or direct SDK usage.
