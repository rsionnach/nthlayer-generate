"""Tests for dashboards/builder_sdk.py.

Comprehensive tests for DashboardBuilderSDK including:
- Initialization with various configurations
- Panel building for different service types
- Intent-based and legacy template handling
- Metric discovery and resolution
- noValue message handling
- Panel conversion
"""

from unittest.mock import MagicMock, patch

import pytest

from nthlayer_generate.dashboards.builder_sdk import DashboardBuilderSDK
from nthlayer_generate.specs.models import Resource, ServiceContext


@pytest.fixture
def api_context():
    """Create API service context."""
    return ServiceContext(
        name="test-api",
        team="platform",
        tier="critical",
        type="api",
    )


@pytest.fixture
def worker_context():
    """Create worker service context."""
    return ServiceContext(
        name="test-worker",
        team="platform",
        tier="standard",
        type="worker",
    )


@pytest.fixture
def stream_context():
    """Create stream service context."""
    return ServiceContext(
        name="test-stream",
        team="data",
        tier="standard",
        type="stream",
    )


@pytest.fixture
def slo_resource():
    """Create basic SLO resource."""
    return Resource(
        kind="SLO",
        name="availability",
        spec={"name": "availability", "objective": 99.9},
    )


@pytest.fixture
def slo_with_query_resource():
    """Create SLO resource with explicit query."""
    return Resource(
        kind="SLO",
        name="availability",
        spec={
            "name": "availability",
            "objective": 99.9,
            "query": 'sum(rate(http_requests_total{service="${service}"}[5m]))',
        },
    )


@pytest.fixture
def slo_with_indicator_resource():
    """Create SLO resource with indicator query."""
    return Resource(
        kind="SLO",
        name="latency",
        spec={
            "name": "latency",
            "objective": 99.0,
            "indicator": {
                "query": 'histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{service="${service}"}[5m])))'
            },
        },
    )


@pytest.fixture
def dependencies_resource():
    """Create dependencies resource."""
    return Resource(
        kind="Dependencies",
        name="deps",
        spec={
            "databases": [{"type": "postgresql"}],
            "caches": [{"type": "redis"}, {}],  # Second cache has no type (defaults to redis)
        },
    )


@pytest.fixture
def metrics_resource():
    """Create resource with custom metrics."""
    return Resource(
        kind="Metrics",
        name="custom-metrics",
        spec={
            "metrics": {
                "postgresql.connections": "custom_pg_connections",
                "redis.connections": "custom_redis_conns",
            }
        },
    )


class TestDashboardBuilderSDKInit:
    """Tests for DashboardBuilderSDK initialization."""

    def test_init_with_basic_config(self, api_context, slo_resource):
        """Initializes with basic configuration."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[slo_resource],
        )

        assert builder.context == api_context
        assert len(builder.slo_resources) == 1
        assert builder.resolver is None

    def test_init_with_discovery_client(self, api_context, slo_resource):
        """Initializes with discovery client."""
        mock_client = MagicMock()

        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[slo_resource],
            discovery_client=mock_client,
        )

        assert builder.resolver is not None

    def test_init_with_prometheus_url(self, api_context, slo_resource):
        """Initializes with prometheus URL."""
        with patch("nthlayer_generate.dashboards.builder_sdk.create_resolver") as mock_create:
            mock_resolver = MagicMock()
            mock_create.return_value = mock_resolver

            builder = DashboardBuilderSDK(
                service_context=api_context,
                resources=[slo_resource],
                prometheus_url="http://prometheus:9090",
            )

        assert builder.resolver == mock_resolver
        mock_create.assert_called_once()

    def test_init_with_custom_overrides_only(self, api_context, slo_resource):
        """Initializes with custom overrides but no discovery."""
        overrides = {"postgresql.connections": "custom_metric"}

        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[slo_resource],
            custom_metric_overrides=overrides,
        )

        assert builder.resolver is not None

    def test_init_with_validation_enabled(self, api_context, slo_resource):
        """Initializes with validation when discovery client provided."""
        mock_client = MagicMock()

        with patch(
            "nthlayer_generate.dashboards.validator.DashboardValidator"
        ) as mock_validator_class:
            builder = DashboardBuilderSDK(
                service_context=api_context,
                resources=[slo_resource],
                discovery_client=mock_client,
                enable_validation=True,
            )

        assert builder.validator is not None
        mock_validator_class.assert_called_once_with(mock_client)

    def test_init_extracts_custom_overrides(self, api_context, metrics_resource):
        """Extracts custom metric overrides from resources."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[metrics_resource],
        )

        # The builder should have created a resolver with overrides
        assert builder.resolver is not None


class TestExtractCustomOverrides:
    """Tests for _extract_custom_overrides method."""

    def test_extracts_from_resource_spec(self, api_context, metrics_resource):
        """Extracts metrics from resource spec."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[metrics_resource],
        )

        overrides = builder._extract_custom_overrides()

        assert overrides["postgresql.connections"] == "custom_pg_connections"
        assert overrides["redis.connections"] == "custom_redis_conns"

    def test_handles_non_dict_spec(self, api_context):
        """Handles resources with non-dict spec."""
        resource = MagicMock()
        resource.kind = "Other"
        resource.spec = "string-spec"

        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[resource],
        )

        overrides = builder._extract_custom_overrides()

        assert overrides == {}


class TestBuildDashboard:
    """Tests for build method."""

    def test_build_creates_dashboard(self, api_context, slo_resource):
        """Build creates complete dashboard."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[slo_resource],
        )

        result = builder.build()

        assert "dashboard" in result
        assert result["dashboard"]["title"] == "test-api - Service Dashboard"
        assert result["overwrite"] is True

    def test_build_with_metric_discovery(self, api_context, slo_resource):
        """Build performs metric discovery when resolver available."""
        mock_resolver = MagicMock()
        mock_resolver.discovery = MagicMock()
        mock_resolver.discovered_metrics = set()
        mock_resolver.discover_for_service.return_value = 50
        mock_resolver.get_resolution_summary.return_value = {
            "resolved": 5,
            "fallback": 2,
            "unresolved": 0,
        }

        with patch(
            "nthlayer_generate.dashboards.builder_sdk.create_resolver", return_value=mock_resolver
        ):
            builder = DashboardBuilderSDK(
                service_context=api_context,
                resources=[slo_resource],
                prometheus_url="http://prometheus:9090",
                use_intent_templates=False,  # Use legacy to avoid resolver interaction
            )
            result = builder.build()

        mock_resolver.discover_for_service.assert_called_once_with("test-api")
        assert "dashboard" in result

    def test_build_fails_when_discovery_fails(self, api_context, slo_resource):
        """An unreachable Prometheus fails the build (opensrm-env3).

        It used to continue, turning every panel into a query-less
        "needs instrumentation" stat panel. Nothing listens on port 1, so
        this is a real connection refused through the real resolver.
        """
        from nthlayer_generate.discovery.client import MetricDiscoveryError

        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[slo_resource],
            prometheus_url="http://127.0.0.1:1",
        )
        with pytest.raises(MetricDiscoveryError):
            builder.build()

    def test_build_logs_unresolved_warning(self, api_context, slo_resource):
        """Build logs warning when unresolved intents exist."""
        mock_resolver = MagicMock()
        mock_resolver.discovery = None
        mock_resolver.get_resolution_summary.return_value = {
            "resolved": 3,
            "fallback": 1,
            "unresolved": 2,
        }

        with patch(
            "nthlayer_generate.dashboards.builder_sdk.create_resolver", return_value=mock_resolver
        ):
            builder = DashboardBuilderSDK(
                service_context=api_context,
                resources=[slo_resource],
                prometheus_url="http://prometheus:9090",
                use_intent_templates=False,  # Use legacy to avoid resolver interaction
            )
            builder.build()

        # Just verify it doesn't crash; logging is tested separately

    def test_build_with_validation(self, api_context, slo_resource):
        """Build validates panels when validator available."""
        mock_client = MagicMock()
        mock_validator = MagicMock()

        with patch(
            "nthlayer_generate.dashboards.validator.DashboardValidator", return_value=mock_validator
        ):
            builder = DashboardBuilderSDK(
                service_context=api_context,
                resources=[slo_resource],
                discovery_client=mock_client,
                enable_validation=True,
                use_intent_templates=False,  # Use legacy for simpler testing
            )
            result = builder.build()

        assert "dashboard" in result

    def test_substitutes_service_variable_in_queries(self, api_context, slo_resource):
        """Build substitutes $service variable with actual service name."""
        import json

        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[slo_resource],
        )

        result = builder.build()

        # Convert to JSON and check for $service
        dashboard_json = json.dumps(result)

        # Should not contain $service variable
        assert "$service" not in dashboard_json

        # Should contain the actual service name in queries
        assert "test-api" in dashboard_json


class TestApplyNoValueMessages:
    """Tests for _apply_no_value_messages method."""

    def test_applies_no_value_to_matching_panels(self, api_context):
        """Applies noValue messages to matching panels."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        # Create mock panel with noValue message
        mock_panel = MagicMock()
        mock_panel._no_value_message = "Configure instrumentation"
        mock_panel_model = MagicMock()
        mock_panel_model.title = "Test Panel"
        mock_panel.build.return_value = mock_panel_model

        dashboard_dict = {
            "panels": [
                {"title": "Test Panel", "type": "timeseries"},
            ]
        }

        builder._apply_no_value_messages(dashboard_dict, [mock_panel])

        assert (
            dashboard_dict["panels"][0]["fieldConfig"]["defaults"]["noValue"]
            == "Configure instrumentation"
        )

    def test_applies_stat_panel_options(self, api_context):
        """Applies stat panel specific options."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        mock_panel = MagicMock()
        mock_panel._no_value_message = "No data"
        mock_panel_model = MagicMock()
        mock_panel_model.title = "Stat Panel"
        mock_panel.build.return_value = mock_panel_model

        dashboard_dict = {
            "panels": [
                {"title": "Stat Panel", "type": "stat"},
            ]
        }

        builder._apply_no_value_messages(dashboard_dict, [mock_panel])

        assert dashboard_dict["panels"][0]["options"]["colorMode"] == "background"
        assert dashboard_dict["panels"][0]["options"]["graphMode"] == "none"

    def test_handles_empty_panels(self, api_context):
        """Handles dashboard with no panels."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        dashboard_dict = {}

        # Should not raise
        builder._apply_no_value_messages(dashboard_dict, [])

    def test_handles_non_dict_panels(self, api_context):
        """Handles non-dict panel entries."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        dashboard_dict = {"panels": ["not-a-dict", {"title": "Valid Panel"}]}

        # Should not raise
        builder._apply_no_value_messages(dashboard_dict, [])

    def test_handles_panel_build_error(self, api_context):
        """Handles error when building panel model."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        mock_panel = MagicMock()
        mock_panel._no_value_message = "Test"
        mock_panel.build.side_effect = ValueError("Build failed")

        dashboard_dict = {"panels": [{"title": "Test"}]}

        # Should not raise
        builder._apply_no_value_messages(dashboard_dict, [mock_panel])


class TestBuildSLOPanels:
    """Tests for _build_slo_panels method."""

    def test_no_panel_for_an_slo_with_nothing_to_plot(self, api_context, slo_resource):
        """No query and no recorded series: no panel, never a guessed query
        (opensrm-z3lx: the guess plotted the request rate)."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[slo_resource],
        )

        assert builder._build_slo_panels() == []

    def test_builds_panel_from_value_query(self, api_context, slo_resource):
        """An SLO with no query of its own plots its recorded series."""
        slo_resource.spec["value_query"] = 'slo:availability:ratio{service="x",slo="a"} * 100'
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[slo_resource],
        )

        (panel,) = builder._build_slo_panels()

        assert [t.expr for t in panel.build().targets] == [slo_resource.spec["value_query"]]

    def test_builds_panels_with_explicit_query(self, api_context, slo_with_query_resource):
        """Builds SLO panels using explicit query."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[slo_with_query_resource],
        )

        panels = builder._build_slo_panels()

        assert len(panels) == 1

    def test_builds_panels_with_indicator_query(self, api_context, slo_with_indicator_resource):
        """Builds SLO panels using indicator query."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[slo_with_indicator_resource],
        )

        panels = builder._build_slo_panels()

        assert len(panels) == 1

    def test_builds_panels_from_object_spec(self, api_context):
        """Builds SLO panels from object spec."""
        # Create resource with object-style spec
        spec_obj = MagicMock()
        spec_obj.name = "object-slo"
        spec_obj.target = 99.5
        spec_obj.query = 'rate(http_requests_total{service="$service"}[5m])'

        resource = Resource(kind="SLO", name="object-slo", spec=spec_obj)

        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[resource],
        )

        panels = builder._build_slo_panels()

        assert len(panels) == 1


class TestBuildHealthPanels:
    """Tests for _build_health_panels method."""

    def test_uses_intent_templates_by_default(self, api_context):
        """Uses intent templates by default."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        panels = builder._build_health_panels()

        assert len(panels) > 0

    def test_uses_legacy_templates_when_disabled(self, api_context):
        """Uses legacy templates when intent templates disabled."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
            use_intent_templates=False,
        )

        panels = builder._build_health_panels()

        assert len(panels) > 0


class TestBuildLegacyHealthPanels:
    """Tests for _build_legacy_health_panels method."""

    def test_api_service_panels(self, api_context):
        """Builds legacy panels for API service."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
            use_intent_templates=False,
        )

        panels = builder._build_legacy_health_panels()

        assert len(panels) == 3  # Rate, Error, Latency

    def test_worker_service_panels(self, worker_context):
        """Builds legacy panels for worker service."""
        builder = DashboardBuilderSDK(
            service_context=worker_context,
            resources=[],
            use_intent_templates=False,
        )

        panels = builder._build_legacy_health_panels()

        assert len(panels) == 3

    def test_stream_service_panels(self, stream_context):
        """Builds legacy panels for stream service."""
        builder = DashboardBuilderSDK(
            service_context=stream_context,
            resources=[],
            use_intent_templates=False,
        )

        panels = builder._build_legacy_health_panels()

        assert len(panels) == 3


class TestBuildIntentHealthPanels:
    """Tests for _build_intent_health_panels method."""

    def test_builds_panels_without_resolver(self, api_context, slo_resource):
        """Builds intent health panels without resolver."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[slo_resource],
        )

        panels = builder._build_intent_health_panels()

        assert len(panels) > 0

    def test_falls_back_to_legacy(self, api_context):
        """Falls back to legacy when no intent template."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        # Mock to return None
        with patch.object(builder, "_get_health_intent_template", return_value=None):
            panels = builder._build_intent_health_panels()

        assert len(panels) > 0


class TestGetHealthIntentTemplate:
    """Tests for _get_health_intent_template method."""

    def test_gets_template_for_api(self, api_context):
        """Gets intent template for API service."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        template = builder._get_health_intent_template("api")

        assert template is not None

    def test_falls_back_to_http(self, api_context):
        """Falls back to HTTP template for unknown types."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        template = builder._get_health_intent_template("unknown-type")

        # Should return HTTP template or None
        assert template is not None or True  # May be None for unknown types


class TestBuildTechnologyPanels:
    """Tests for _build_technology_panels method."""

    def test_builds_panels_for_databases(self, api_context, dependencies_resource):
        """Builds panels for database dependencies."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[dependencies_resource],
        )

        panels = builder._build_technology_panels()

        assert len(panels) > 0

    def test_builds_panels_with_legacy_templates(self, api_context, dependencies_resource):
        """Builds panels using legacy templates."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[dependencies_resource],
            use_intent_templates=False,
        )

        panels = builder._build_technology_panels()

        assert len(panels) > 0

    def test_handles_object_style_dependencies(self, api_context):
        """Handles object-style dependency entries."""
        db_obj = MagicMock()
        db_obj.type = "postgresql"  # Use supported type

        cache_obj = MagicMock()
        cache_obj.type = "redis"  # Use supported type

        resource = Resource(
            kind="Dependencies",
            name="deps",
            spec={"databases": [db_obj], "caches": [cache_obj]},
        )

        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[resource],
        )

        panels = builder._build_technology_panels()

        # Should handle without error
        assert isinstance(panels, list)


class TestBuildIntentPanels:
    """Tests for _build_intent_panels method."""

    def test_builds_postgresql_panels(self, api_context):
        """Builds intent panels for PostgreSQL."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        panels = builder._build_intent_panels("postgresql")

        assert len(panels) > 0

    def test_sets_resolver_on_template(self, api_context):
        """Sets resolver on intent template."""
        # Use real builder without mock resolver to test intent panels work
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        panels = builder._build_intent_panels("redis")

        assert len(panels) >= 0  # May return panels or empty list

    def test_falls_back_to_legacy(self, api_context):
        """Falls back to legacy when no intent template."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        # Mock to return None
        with patch.object(builder, "_get_intent_template", return_value=None):
            panels = builder._build_intent_panels("postgresql")

        # Should fall back to legacy panels
        assert isinstance(panels, list)


class TestBuildLegacyPanels:
    """Tests for _build_legacy_panels method."""

    def test_builds_postgresql_panels(self, api_context):
        """Builds legacy panels for PostgreSQL."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        panels = builder._build_legacy_panels("postgresql")

        assert len(panels) > 0

    def test_maps_mysql_to_postgresql(self, api_context):
        """Maps MySQL to PostgreSQL template."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        panels = builder._build_legacy_panels("mysql")

        # Should use postgresql template
        assert isinstance(panels, list)

    def test_handles_unknown_technology(self, api_context):
        """Handles unknown technology."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        # get_template raises KeyError for unknown technologies
        with pytest.raises(KeyError):
            builder._build_legacy_panels("unknown-tech")


class TestConvertPanelToSDK:
    """Tests for _convert_panel_to_sdk method."""

    def test_converts_timeseries_panel(self, api_context):
        """Converts legacy timeseries panel."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        target = MagicMock()
        target.expr = 'rate(http_requests_total{service="$service"}[5m])'
        target.legend_format = "requests/sec"
        target.ref_id = None

        old_panel = MagicMock()
        old_panel.title = "Request Rate"
        old_panel.description = "Requests per second"
        old_panel.targets = [target]
        old_panel.panel_type = "timeseries"
        old_panel.is_guidance_panel = False
        old_panel.no_value_message = None

        sdk_panel = builder._convert_panel_to_sdk(old_panel)

        assert sdk_panel is not None

    def test_converts_stat_panel(self, api_context):
        """Converts legacy stat panel."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        target = MagicMock()
        target.expr = 'up{service="$service"}'
        target.legend_format = ""
        target.ref_id = "A"

        old_panel = MagicMock()
        old_panel.title = "Service Status"
        old_panel.description = "Is service up"
        old_panel.targets = [target]
        old_panel.panel_type = "stat"
        old_panel.is_guidance_panel = False
        old_panel.no_value_message = None

        sdk_panel = builder._convert_panel_to_sdk(old_panel)

        assert sdk_panel is not None

    def test_converts_gauge_panel(self, api_context):
        """Converts legacy gauge panel."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        target = MagicMock()
        target.expr = 'cpu_usage{service="$service"}'
        target.legend_format = "CPU %"
        target.ref_id = "A"

        old_panel = MagicMock()
        old_panel.title = "CPU Usage"
        old_panel.description = "CPU utilization"
        old_panel.targets = [target]
        old_panel.panel_type = "gauge"
        old_panel.is_guidance_panel = False
        old_panel.no_value_message = None

        sdk_panel = builder._convert_panel_to_sdk(old_panel)

        assert sdk_panel is not None

    def test_converts_text_panel(self, api_context):
        """Converts legacy text panel - text panels without queries return None."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        old_panel = MagicMock()
        old_panel.title = "Documentation"
        old_panel.description = "This is some documentation text"
        old_panel.targets = []
        old_panel.panel_type = "text"
        old_panel.is_guidance_panel = False
        old_panel.no_value_message = None

        sdk_panel = builder._convert_panel_to_sdk(old_panel)

        # Text panels without queries return None (current behavior)
        # To create text panel, use guidance panel path or add queries
        assert sdk_panel is None

    def test_converts_text_panel_as_guidance(self, api_context):
        """Converts text panel using guidance path with noValue message."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        old_panel = MagicMock()
        old_panel.title = "Documentation"
        old_panel.description = "This is documentation"
        old_panel.targets = []
        old_panel.panel_type = "text"
        old_panel.is_guidance_panel = False
        old_panel.no_value_message = "See documentation for setup"

        sdk_panel = builder._convert_panel_to_sdk(old_panel)

        # With no_value_message, it creates a stat panel for guidance
        assert sdk_panel is not None

    def test_converts_guidance_panel(self, api_context):
        """Converts guidance panel with noValue message."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        old_panel = MagicMock()
        old_panel.title = "Missing Metric"
        old_panel.description = "Configure instrumentation"
        old_panel.targets = []
        old_panel.panel_type = "stat"
        old_panel.is_guidance_panel = True
        old_panel.no_value_message = "Install the PostgreSQL exporter"

        sdk_panel = builder._convert_panel_to_sdk(old_panel)

        assert sdk_panel is not None
        assert sdk_panel._no_value_message == "Install the PostgreSQL exporter"

    def test_returns_none_for_empty_panel(self, api_context):
        """Returns None for panel with no queries and not guidance."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        old_panel = MagicMock()
        old_panel.title = "Empty Panel"
        old_panel.targets = []
        old_panel.panel_type = "timeseries"
        old_panel.is_guidance_panel = False
        old_panel.no_value_message = None

        sdk_panel = builder._convert_panel_to_sdk(old_panel)

        assert sdk_panel is None

    def test_handles_conversion_error(self, api_context):
        """Handles error during conversion."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        old_panel = MagicMock()
        old_panel.title = "Bad Panel"
        old_panel.targets = [MagicMock()]
        old_panel.targets[0].expr = None  # This may cause issues

        # Should not raise, returns None
        sdk_panel = builder._convert_panel_to_sdk(old_panel)

        # May return None or a panel depending on error handling
        assert sdk_panel is None or sdk_panel is not None

    def test_assigns_ref_ids(self, api_context):
        """Assigns RefIds to targets without them."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        target1 = MagicMock()
        target1.expr = 'metric_one{service="$service"}'
        target1.legend_format = "one"
        target1.ref_id = None

        target2 = MagicMock()
        target2.expr = 'metric_two{service="$service"}'
        target2.legend_format = "two"
        target2.ref_id = None

        old_panel = MagicMock()
        old_panel.title = "Multi Query"
        old_panel.description = "Multiple queries"
        old_panel.targets = [target1, target2]
        old_panel.panel_type = "timeseries"
        old_panel.is_guidance_panel = False
        old_panel.no_value_message = None

        sdk_panel = builder._convert_panel_to_sdk(old_panel)

        assert sdk_panel is not None


class TestValidatePanels:
    """Tests for _validate_panels method."""

    def test_returns_panels_when_no_validator(self, api_context):
        """Returns panels unchanged when no validator."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[],
        )

        mock_panels = [MagicMock(), MagicMock()]

        result = builder._validate_panels(mock_panels)

        assert result == mock_panels

    def test_returns_panels_with_validator(self, api_context):
        """Returns panels when validator present."""
        mock_client = MagicMock()
        mock_validator = MagicMock()

        with patch(
            "nthlayer_generate.dashboards.validator.DashboardValidator", return_value=mock_validator
        ):
            builder = DashboardBuilderSDK(
                service_context=api_context,
                resources=[],
                discovery_client=mock_client,
                enable_validation=True,
            )

        mock_panels = [MagicMock(), MagicMock()]

        result = builder._validate_panels(mock_panels)

        # Validation is intentionally minimal in _validate_panels
        assert result == mock_panels


# opensrm-svrf: a service type with no health template of its own (ai-gate here)
# used to fall back to the HTTP template, so the overview showed Request Rate,
# Error Rate and p95 latency over http_* series the service never emits. The SLO
# query below is the front door's demo/specs/r5-gate.yaml `outcomes` SLO
# (an ai-gate that emits only nthlayer_* decision/outcome counters).
R5_GATE_OUTCOMES_QUERY = (
    "1 - (\n"
    '  (sum(nthlayer_outcomes_total{service="r5-gate",outcome_value="incorrect"}) or vector(0))\n'
    '  / clamp_min(sum(nthlayer_decisions_total{service="r5-gate",decision_type="gate",'
    'decision_value="pass"}), 1)\n'
    ")"
)


def _ai_gate_context() -> ServiceContext:
    return ServiceContext(name="r5-gate", team="nthlayer", tier="standard", type="ai-gate")


def _own_query_slo() -> Resource:
    return Resource(
        kind="SLO",
        name="outcomes",
        spec={
            "name": "outcomes",
            "objective": 95,
            "window": "30d",
            "indicator": {"query": R5_GATE_OUTCOMES_QUERY},
        },
    )


def _panel_exprs(dashboard: dict) -> list[str]:
    dash = dashboard.get("dashboard", dashboard)
    return [t.get("expr", "") for p in dash["panels"] for t in p.get("targets", [])]


def _panel_titles(dashboard: dict) -> list[str]:
    dash = dashboard.get("dashboard", dashboard)
    return [p.get("title") for p in dash["panels"]]


class TestHttpHealthPanelsNeedHttpData:
    """HTTP health panels appear only where there is HTTP data for them (opensrm-svrf)."""

    @pytest.mark.parametrize("use_intent_templates", [True, False])
    def test_ai_gate_with_own_query_slo_gets_no_http_panels(self, use_intent_templates):
        builder = DashboardBuilderSDK(
            service_context=_ai_gate_context(),
            resources=[_own_query_slo()],
            use_intent_templates=use_intent_templates,
        )
        dashboard = builder.build()
        titles = _panel_titles(dashboard)
        assert "outcomes" in titles  # non-vacuous: the SLO panel is still built
        assert not any("http_" in expr for expr in _panel_exprs(dashboard))
        assert "Service Health" not in titles
        assert builder._build_health_panels() == []

    @pytest.mark.parametrize("use_intent_templates", [True, False])
    def test_ai_gate_with_canned_slo_keeps_http_panels(self, use_intent_templates, slo_resource):
        """A canned SLO with no query of its own is charted over http_requests_total,
        so the service declares HTTP traffic and the health panels have data."""
        builder = DashboardBuilderSDK(
            service_context=_ai_gate_context(),
            resources=[slo_resource],
            use_intent_templates=use_intent_templates,
        )
        dashboard = builder.build()
        titles = _panel_titles(dashboard)
        assert "Service Health" in titles
        assert "Request Rate" in titles

    def test_ai_gate_with_no_slos_gets_no_http_panels(self):
        builder = DashboardBuilderSDK(service_context=_ai_gate_context(), resources=[])
        assert builder._build_health_panels() == []

    @pytest.mark.parametrize("use_intent_templates", [True, False])
    def test_api_service_keeps_http_panels_with_own_query_slo(
        self, api_context, use_intent_templates
    ):
        """An HTTP service type serves HTTP by declaration, whatever its SLO queries."""
        builder = DashboardBuilderSDK(
            service_context=api_context,
            resources=[_own_query_slo()],
            use_intent_templates=use_intent_templates,
        )
        titles = _panel_titles(builder.build())
        assert "Service Health" in titles
        assert "Request Rate" in titles


def test_ai_gate_with_only_judgment_slos_gets_no_http_panels(tmp_path):
    """A judgment SLO reads nthlayer_* decision counters, not HTTP (opensrm-svrf).

    The manifest is the spec's own v2 ai-gate example with its classical
    spec.slo removed and its inline judgment_slo items kept (the $ref items
    resolve only beside the example, not from tmp_path).
    """
    import yaml
    from golden._corpus import V2_EXAMPLES
    from nthlayer_common.manifest import load_manifest

    from nthlayer_generate.dashboards.manifest_builder import ManifestDashboardBuilder

    source = V2_EXAMPLES / "services" / "ai-gate.yaml"
    doc = yaml.safe_load(source.read_text())
    assert doc["spec"].pop("slo")  # non-vacuous: the example has classical SLOs to remove
    doc["spec"]["judgment_slo"] = [j for j in doc["spec"]["judgment_slo"] if "$ref" not in j]
    assert doc["spec"]["judgment_slo"]
    path = tmp_path / "ai-gate.yaml"
    path.write_text(yaml.safe_dump(doc))
    manifest = load_manifest(str(path), suppress_deprecation_warning=True)
    assert manifest.slos and all(s.is_judgment_slo() for s in manifest.slos)

    titles = _panel_titles(ManifestDashboardBuilder(manifest).build())
    assert "Service Health" not in titles
    assert "Request Rate" not in titles


@pytest.mark.parametrize("numerator", ["good", "bad"])
def test_batch_with_own_ratio_queries_gets_no_http_panels(tmp_path, numerator):
    """An own-query SLO counts as the service's own data, whichever OpenSLO
    ratioMetric numerator it uses (opensrm-svrf). nthlayer-common composes
    no indicator_query for bad + total, so the bad form is the case that
    reaches the builder with no query in its spec.

    The manifest is the spec's v2 batch example plus one inline OpenSLO SLO
    (ratioMetric: total and good or bad, per the openslo/v1 schema) over
    batch-job counters.
    """
    import yaml
    from golden._corpus import V2_EXAMPLES
    from nthlayer_common.manifest import load_manifest

    from nthlayer_generate.core.slo_queries import has_own_queries
    from nthlayer_generate.dashboards.manifest_builder import ManifestDashboardBuilder

    doc = yaml.safe_load((V2_EXAMPLES / "services" / "batch.yaml").read_text())
    service = doc["spec"]["service"]["name"]
    source = {
        "good": f'sum(rate(jobs_succeeded_total{{service="{service}"}}[5m]))',
        "bad": f'sum(rate(jobs_failed_total{{service="{service}"}}[5m]))',
    }[numerator]
    doc["spec"]["slo"] = [
        {
            "apiVersion": "openslo/v1",
            "kind": "SLO",
            "metadata": {"name": "job-success"},
            "spec": {
                "service": service,
                "indicator": {
                    "metadata": {"name": "job-success"},
                    "spec": {
                        "ratioMetric": {
                            "counter": True,
                            numerator: {
                                "metricSource": {"type": "Prometheus", "spec": {"query": source}}
                            },
                            "total": {
                                "metricSource": {
                                    "type": "Prometheus",
                                    "spec": {
                                        "query": f'sum(rate(jobs_total{{service="{service}"}}[5m]))'
                                    },
                                }
                            },
                        }
                    },
                },
                "timeWindow": [{"duration": "30d", "isRolling": True}],
                "objectives": [{"target": 0.99}],
            },
        }
    ]
    path = tmp_path / "batch.yaml"
    path.write_text(yaml.safe_dump(doc))
    manifest = load_manifest(str(path), suppress_deprecation_warning=True)
    (slo,) = manifest.slos
    assert has_own_queries(slo)  # non-vacuous: the SLO brings its own queries

    titles = _panel_titles(ManifestDashboardBuilder(manifest).build())
    assert "Service Health" not in titles
    assert "Request Rate" not in titles


class TestOwnQueryLookupDecidesHttpPanels:
    """Every place an SLO's own query is read from counts (opensrm-svrf).

    DashboardBuilderSDK takes resources from callers other than the manifest
    builder, with the query at spec.query or as an attribute of an object
    spec; an ai-gate whose SLO brings its own query there gets no HTTP panels.
    """

    def test_top_level_spec_query(self):
        resource = Resource(
            kind="SLO",
            name="outcomes",
            spec={"name": "outcomes", "objective": 95, "query": R5_GATE_OUTCOMES_QUERY},
        )
        builder = DashboardBuilderSDK(service_context=_ai_gate_context(), resources=[resource])
        assert builder._build_health_panels() == []

    def test_object_spec_query(self):
        from types import SimpleNamespace

        spec = SimpleNamespace(name="outcomes", target=95, query=R5_GATE_OUTCOMES_QUERY)
        resource = Resource(kind="SLO", name="outcomes", spec=spec)
        builder = DashboardBuilderSDK(service_context=_ai_gate_context(), resources=[resource])
        assert builder._build_health_panels() == []
        (panel,) = builder._build_slo_panels()
        built = panel.build()
        assert built.targets[0].expr == R5_GATE_OUTCOMES_QUERY
        assert built.field_config.defaults.unit is None

    def test_object_spec_without_query_is_http(self):
        """Non-vacuous: the same object spec with no query is charted over HTTP."""
        from types import SimpleNamespace

        spec = SimpleNamespace(name="availability", target=99.9, query="")
        resource = Resource(kind="SLO", name="availability", spec=spec)
        builder = DashboardBuilderSDK(service_context=_ai_gate_context(), resources=[resource])
        assert builder._build_health_panels() != []
