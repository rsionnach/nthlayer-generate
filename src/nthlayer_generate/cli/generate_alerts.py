"""CLI command for generating alerts from awesome-prometheus-alerts."""

from pathlib import Path

import structlog
from nthlayer_common.errors import NthLayerError
from nthlayer_common.manifest import ManifestLoadError

from nthlayer_generate.cli.ux import console, error, header
from nthlayer_generate.specs.loading import load_manifest

logger = structlog.get_logger()
from nthlayer_generate.generators.alerts import generate_alerts_from_manifest
from nthlayer_generate.specs.environment_alerts import explain_alert_filtering


def generate_alerts_command(
    service_file: str,
    output: str | None = None,
    environment: str | None = None,
    dry_run: bool = False,
    runbook_url: str = "",
    notification_channel: str = "",
    grafana_url: str = "",
    ref_root: str | None = None,
) -> int:
    """Generate alerts for a service based on dependencies.

    Automatically generates production-ready alert rules from awesome-prometheus-alerts
    based on the service's declared dependencies.

    Args:
        service_file: Path to service YAML file
        output: Output path (default: generated/alerts/{service}.yaml)
        environment: Optional environment name (dev, staging, prod)
        dry_run: Preview alerts without writing file
        runbook_url: Base URL for runbook links
        notification_channel: Notification channel (pagerduty, slack, etc.)
        grafana_url: Base URL for Grafana dashboard links
        ref_root: Load root for v2 ``$ref`` paths (default: the manifest's directory)

    Returns:
        Exit code (0 for success, 1 for error)

    Example:
        >>> generate_alerts_command("payment-api.yaml")
        0
    """
    service_path = Path(service_file)

    # Validate input file exists
    if not service_path.exists():
        error(f"Service file not found: {service_file}")
        return 1

    # Determine output path
    if not output:
        service_name = service_path.stem
        output = f"generated/alerts/{service_name}.yaml"

    output_path = None if dry_run else Path(output)

    # Print header
    header("Generate Alerts")
    console.print()
    console.print(f"[cyan]Service:[/cyan] {service_path}")
    if environment:
        console.print(f"[cyan]Environment:[/cyan] {environment}")
    if dry_run:
        console.print("[muted]Mode: Dry run (preview only)[/muted]")
    else:
        console.print(f"[cyan]Output:[/cyan] {output}")
    console.print()

    try:
        manifest = load_manifest(
            service_path,
            environment=environment,
            suppress_deprecation_warning=True,
            ref_root=ref_root or None,
        )

        # Show alert filtering strategy if environment specified
        if environment:
            explain_alert_filtering(environment, manifest.tier)

        alerts = generate_alerts_from_manifest(
            manifest,
            output_path,
            runbook_url=runbook_url,
            notification_channel=notification_channel,
            grafana_url=grafana_url,
        )

        if not alerts:
            # Why, not a legacy resources: example (opensrm-0khv). A v2
            # dependency names no technology (spec/v2/schema.json Dependency),
            # so only SLOs give a v2 manifest alerts.
            console.print(
                "\n[bold]No alerts:[/bold] the manifest has no SLOs to alert on and no "
                "database, cache or queue dependency with alert templates."
            )
            console.print("[muted]   Declare SLOs under spec.slo (OpenSLO documents).[/muted]")
            return 1

        if dry_run:
            console.print("\n[muted]Dry run - alerts not written to file[/muted]")
            console.print("\n[bold]Sample alerts generated:[/bold]")
            for i, alert in enumerate(alerts[:5], 1):
                console.print(
                    f"   [cyan]{i}.[/cyan] {alert.name} ({alert.severity}, {alert.technology})"
                )

            if len(alerts) > 5:
                console.print(f"   [muted]... and {len(alerts) - 5} more[/muted]")

            console.print(f"\n[muted]Run without --dry-run to write to {output}[/muted]")
        else:
            console.print("\n[bold]Next steps:[/bold]")
            console.print(f"   [cyan]1.[/cyan] Review generated alerts: cat {output}")
            console.print(f"   [cyan]2.[/cyan] Deploy to Prometheus: kubectl apply -f {output}")
            console.print("   [cyan]3.[/cyan] Verify alerts are firing: check Prometheus UI")

        return 0

    except ManifestLoadError as e:  # the user's to fix: no traceback
        error(f"Error generating alerts: {e}")
        return 1
    except (
        NthLayerError,  # a dependency's template could not be loaded (opensrm-env3)
        ValueError,
        KeyError,
        TypeError,
        OSError,
    ) as e:
        error(f"Error generating alerts: {e}")
        logger.error("alert_generation_failed", err=str(e), exc_info=True)
        return 1
