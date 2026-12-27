"""CLI command for generating Grafana dashboards."""

import json
import warnings
from pathlib import Path
from typing import Any, Optional

import structlog
import yaml
from nthlayer_common.manifest import ManifestLoadError

from nthlayer_generate.cli.ux import console, error, header
from nthlayer_generate.core.dashboard_uid import dashboard_uid
from nthlayer_generate.specs.loading import load_manifest

logger = structlog.get_logger()
from nthlayer_generate.dashboards.manifest_builder import build_dashboard_from_manifest
from nthlayer_generate.discovery.client import MetricDiscoveryError


def _panel_count(dashboard: dict[str, Any]) -> int:
    """Panels on the dashboard: row headers are not panels, and a collapsed
    row holds its panels inside it (opensrm-l0xo)."""
    count = 0
    for panel in dashboard.get("panels", []):
        if panel.get("type") == "row":
            count += len(panel.get("panels", []))
        else:
            count += 1
    return count


def generate_dashboard_command(
    service_file: str,
    output: Optional[str] = None,
    environment: Optional[str] = None,
    dry_run: bool = False,
    full_panels: bool = False,
    quiet: bool = False,
    prometheus_url: Optional[str] = None,
    ref_root: Optional[str] = None,
) -> int:
    """Generate Grafana dashboard from service specification.

    Args:
        service_file: Path to service YAML file
        output: Output file path (default: generated/dashboards/{service}.json)
        environment: Environment name (dev, staging, prod)
        dry_run: Print dashboard JSON without writing file
        full_panels: Has no effect (every dashboard has all template panels);
            accepted for old scripts with a FutureWarning (opensrm-l0xo)
        quiet: Suppress output (for use in orchestrator)
        prometheus_url: Optional Prometheus URL for metric discovery
        ref_root: Load root for v2 ``$ref`` paths (default: the manifest's directory)

    Returns:
        Exit code (0 for success, 1 for error)
    """

    if full_panels:
        warnings.warn(
            "generate-dashboard --full has no effect (every dashboard has all "
            "template panels) and will be removed",
            FutureWarning,
            stacklevel=2,
        )

    def log(msg: str) -> None:
        if not quiet:
            console.print(msg)

    if not quiet:
        header("Generate Grafana Dashboard")
    log("")

    # Show configuration
    log(f"Service: {service_file}")
    if environment:
        log(f"Environment: {environment}")
    if dry_run:
        log("Mode: Dry run (preview only)")
    else:
        log(f"Output: {output or 'generated/dashboards/{service}.json'}")
    log("")

    try:
        # Parse service file
        log("Parsing service specification...")
        manifest = load_manifest(
            service_file,
            environment=environment,
            suppress_deprecation_warning=True,
            ref_root=ref_root or None,
        )

        log(f"   Service: {manifest.name}")
        log(f"   Team: {manifest.team}")
        log(f"   Tier: {manifest.tier}")
        log(f"   Type: {manifest.type}")
        log("")

        log(f"   SLOs: {len(manifest.slos)}")
        log(f"   Dependencies: {len(manifest.dependencies)}")
        log("")

        # Build dashboard
        log("Building dashboard...")
        if prometheus_url:
            log(f"   Discovery: {prometheus_url}")
        # Grafana's import wrapper; the dashboard is its "dashboard" key
        # (opensrm-l0xo: reading the wrapper reported 0 panels).
        wrapper = build_dashboard_from_manifest(
            manifest, full_panels=full_panels, prometheus_url=prometheus_url
        )
        dashboard = wrapper["dashboard"]
        title = dashboard.get("title", manifest.name)
        uid = dashboard.get("uid", dashboard_uid(manifest.name))
        panel_count = _panel_count(dashboard)

        log(f"   Title: {title}")
        log(f"   UID: {uid}")
        log(f"   Panels: {panel_count}")
        log("")

        json_str = json.dumps(wrapper, indent=2, sort_keys=True)

        if dry_run:
            # Print JSON to stdout (always print for dry run)
            print("Dashboard JSON (dry run):")
            print()
            print(json_str)
            print()
            log("Dashboard generated successfully (dry run)")
            return 0

        # Determine output path
        if output:
            output_path = Path(output)
        else:
            output_dir = Path("generated") / "dashboards"
            output_dir.mkdir(parents=True, exist_ok=True)
            output_path = output_dir / f"{manifest.name}.json"

        # Write to file
        log(f"Writing dashboard to {output_path}...")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json_str, encoding="utf-8")

        log("")
        log("Dashboard generated successfully!")
        log("")

        return 0

    except FileNotFoundError:
        error(f"Service file not found: {service_file}")
        return 1
    except ManifestLoadError as e:  # the user's to fix: no traceback
        error(f"Error generating dashboard: {e}")
        return 1
    except (
        MetricDiscoveryError,  # --prometheus-url given and not answerable (opensrm-env3)
        yaml.YAMLError,
        ValueError,
        KeyError,
        TypeError,
        OSError,
    ) as e:
        error(f"Error generating dashboard: {e}")
        logger.error("dashboard_generation_failed", err=str(e), exc_info=True)
        return 1
