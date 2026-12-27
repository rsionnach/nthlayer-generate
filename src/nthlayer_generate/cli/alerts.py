"""
CLI commands for alert evaluation and management.

Usage:
    nthlayer alerts evaluate <service-file>   # Full pipeline run
    nthlayer alerts show <service-file>       # Show effective rules
    nthlayer alerts test <service-file>       # Dry-run simulation

Exit codes:
    0 = healthy
    1 = warnings triggered
    2 = critical alerts triggered
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from nthlayer_common.manifest import ManifestLoadError, ReliabilityManifest
from rich.markup import escape
from rich.table import Table

from nthlayer_generate.cli.ref_root import add_ref_root_argument
from nthlayer_generate.cli.ux import console, error, header
from nthlayer_generate.specs.loading import load_manifest

# -------------------------------------------------------------------------
# Subcommand implementations
# -------------------------------------------------------------------------


def alerts_evaluate_command(
    service_file: str,
    output_format: str = "table",
    path: str | None = None,
    ref_root: str | None = None,
) -> int:
    """
    Evaluate alert rules against measured budget data.

    generate reads no live budgets, so with no measurements every service is
    reported as not evaluated and the command exits 2 (opensrm-zpc2); use
    ``alerts test --simulate-burn`` to see what a given burn would fire.
    If ``--path`` is given, evaluates all manifests in the directory.
    ``ref_root`` is the load root for v2 ``$ref`` paths (default: the
    manifest's directory); with ``--path``, for those inside the root.
    """
    from nthlayer_generate.slos.pipeline import AlertPipeline

    pipeline = AlertPipeline()

    if path:
        results = _evaluate_directory(pipeline, path, ref_root)
    else:
        manifest = _load_named_manifest(service_file, ref_root)
        if manifest is None:
            return 2
        results = [pipeline.evaluate_service(manifest)]

    if output_format == "json":
        print(json.dumps([r.to_dict() for r in results], indent=2))
    else:
        _print_evaluate_table(results)

    return _exit_code(results)


def alerts_show_command(
    service_file: str,
    output_format: str = "table",
    ref_root: str | None = None,
) -> int:
    """Show effective alert rules for a service (explicit + auto-generated)."""
    from nthlayer_generate.slos.pipeline import budget_alert_rules

    manifest = _load_named_manifest(service_file, ref_root)
    if manifest is None:
        return 2
    effective = budget_alert_rules(manifest)

    if output_format in ("json", "yaml"):
        data = [
            {
                "name": r.name,
                "type": r.type,
                "slo": r.slo,
                "threshold": r.threshold,
                "severity": r.severity,
                "enabled": r.enabled,
            }
            for r in effective
        ]
        if output_format == "json":
            print(json.dumps(data, indent=2))
        else:
            import yaml

            print(yaml.dump(data, default_flow_style=False))
    else:
        _print_rules_table(manifest.name, manifest.tier, effective)

    return 0


def alerts_test_command(
    service_file: str,
    simulate_burn: float = 80.0,
    ref_root: str | None = None,
) -> int:
    """Simulate budget burn and show what would fire. Nothing is sent:
    notification dispatch belongs to nthlayer-workers."""
    from nthlayer_generate.slos.pipeline import AlertPipeline

    pipeline = AlertPipeline()
    manifest = _load_named_manifest(service_file, ref_root)
    if manifest is None:
        return 2
    result = pipeline.evaluate_service(manifest, simulate_burn_pct=simulate_burn)

    console.print()
    header(f"Alert Simulation: {manifest.name}")
    console.print(f"[dim]Simulated burn: {simulate_burn}%[/dim]")
    console.print()

    if result.notifications_sent:
        console.print(f"[bold]Notifications sent:[/bold] {result.notifications_sent}")
        console.print()

    if not result.events:
        console.print("[green]No alerts would fire at this burn level.[/green]")
        return 0

    table = Table(show_header=True, header_style="bold cyan")
    table.add_column("Rule", style="bold")
    table.add_column("SLO")
    table.add_column("Severity")
    table.add_column("Message", max_width=50)

    for event in result.events:
        sev_style = {
            "warning": "yellow",
            "critical": "red bold",
            "info": "dim",
        }.get(event.severity.value, "")
        table.add_row(
            event.rule_id,
            event.slo_id,
            f"[{sev_style}]{event.severity.value.upper()}[/{sev_style}]",
            event.title,
        )

    console.print(table)
    console.print()

    if result.explanations:
        console.print("[bold]Explanations:[/bold]")
        for expl in result.explanations:
            console.print(f"  {expl.headline}")

    return _exit_code([result])


# -------------------------------------------------------------------------
# Helpers
# -------------------------------------------------------------------------


def _load_named_manifest(service_file: str, ref_root: str | None) -> ReliabilityManifest | None:
    """The manifest named on the command line, or None with the error printed.
    The caller then exits 2, "not evaluated": a traceback exits 1, which here
    says that warnings fired."""
    try:
        return load_manifest(
            service_file, suppress_deprecation_warning=True, ref_root=ref_root or None
        )
    except (OSError, ManifestLoadError, ValueError) as e:
        error(f"Error loading manifest: {e}")
        return None


def _evaluate_directory(pipeline: object, dir_path: str, ref_root: str | None = None) -> list:
    """Load all manifest files from a directory and evaluate them."""
    from nthlayer_common.manifest import ManifestFileKind, classify_manifest_file

    from nthlayer_generate.slos.pipeline import AlertPipeline, PipelineResult
    from nthlayer_generate.specs.scan import could_not_tell_line, scan_ref_root, unused_root_line

    assert isinstance(pipeline, AlertPipeline)
    results: list[PipelineResult] = []
    p = Path(dir_path)
    if not p.is_dir():
        console.print(f"[red]Not a directory: {escape(dir_path)}[/red]")
        return results

    unclassified: list[Path] = []
    scanned: list[Path] = []
    for yaml_file in sorted(p.glob("*.yaml")) + sorted(p.glob("*.yml")):
        kind = classify_manifest_file(yaml_file)
        if kind is ManifestFileKind.UNREADABLE:
            # Reported once below, after the scan (opensrm-3435); a directory
            # named like YAML is not a file, and is skipped.
            if not yaml_file.is_dir():
                unclassified.append(yaml_file)
            continue
        if kind is not ManifestFileKind.MANIFEST:
            continue
        scanned.append(yaml_file)
        try:
            manifest = load_manifest(
                yaml_file,
                suppress_deprecation_warning=True,
                ref_root=scan_ref_root(yaml_file, ref_root),
            )
            results.append(pipeline.evaluate_service(manifest))
        except Exception as exc:
            pr = PipelineResult(service=str(yaml_file))
            pr.errors.append(str(exc))
            results.append(pr)

    for line in (could_not_tell_line(unclassified), unused_root_line(scanned, ref_root)):
        if line is not None:
            # stderr, so ``--format json`` keeps stdout parseable.
            print(f"Warning: {line}", file=sys.stderr)
    return results


def _print_evaluate_table(results: list) -> None:
    console.print()
    header("Alert Evaluation Results")
    console.print()

    table = Table(show_header=True, header_style="bold cyan")
    table.add_column("Service", style="bold")
    table.add_column("SLOs", justify="right")
    table.add_column("Rules", justify="right")
    table.add_column("Alerts", justify="right")
    table.add_column("Notifications", justify="right")
    table.add_column("Status")

    for r in results:
        status_style = {
            "healthy": "green",
            "warning": "yellow",
            "critical": "red bold",
        }.get(r.worst_severity, "dim")
        table.add_row(
            escape(r.service),
            str(r.budgets_evaluated),
            str(r.rules_evaluated),
            str(r.alerts_triggered),
            str(r.notifications_sent),
            f"[{status_style}]{r.worst_severity.upper()}[/{status_style}]",
        )

    console.print(table)

    if any(r.errors for r in results):
        console.print()
        console.print("[red bold]Errors:[/red bold]")
        for r in results:
            for err in r.errors:
                console.print(f"  [red]{escape(f'{r.service}: {err}')}[/red]")

    console.print()


def _print_rules_table(service: str, tier: str, rules: list) -> None:
    console.print()
    header(f"Effective Alert Rules: {service}")
    console.print(f"[dim]Tier: {tier} | Rules: {len(rules)}[/dim]")
    console.print()

    table = Table(show_header=True, header_style="bold cyan")
    table.add_column("Name", style="bold")
    table.add_column("Type")
    table.add_column("SLO")
    table.add_column("Threshold", justify="right")
    table.add_column("Severity")
    table.add_column("Enabled")

    for r in rules:
        sev_style = {"warning": "yellow", "critical": "red"}.get(r.severity, "")
        table.add_row(
            r.name,
            r.type,
            r.slo,
            f"{r.threshold}",
            f"[{sev_style}]{r.severity}[/{sev_style}]",
            "yes" if r.enabled else "no",
        )

    console.print(table)
    console.print()


def _exit_code(results: list) -> int:
    """Determine exit code from pipeline results.

    No result, or a service that could not be evaluated, is exit 2: "could
    not evaluate" is never folded into healthy (decision fail-closed).
    """
    if not results or any(r.errors for r in results):
        return 2
    for r in results:
        if r.worst_severity == "critical":
            return 2
    for r in results:
        if r.worst_severity == "warning":
            return 1
    return 0


# -------------------------------------------------------------------------
# Parser registration (follows register_*_parser / handle_*_command pattern)
# -------------------------------------------------------------------------


def register_alerts_parser(subparsers: argparse._SubParsersAction) -> None:
    """Register the ``alerts`` subcommand group."""
    alerts_parser = subparsers.add_parser(
        "alerts",
        help="Evaluate, simulate, and test alert rules",
        description=(
            "Run alert evaluation against service specs. "
            "Exit codes: 0=healthy, 1=warning, 2=critical or not evaluated."
        ),
    )

    alerts_sub = alerts_parser.add_subparsers(dest="alerts_command")

    # evaluate
    eval_p = alerts_sub.add_parser("evaluate", help="Full pipeline evaluation")
    eval_p.add_argument("service_file", nargs="?", help="Path to service YAML file")
    eval_p.add_argument(
        "--format",
        choices=["table", "json"],
        default="table",
        help="Output format (default: table)",
    )
    eval_p.add_argument(
        "--path",
        help="Evaluate all manifests in directory",
    )
    add_ref_root_argument(eval_p)

    # show
    show_p = alerts_sub.add_parser("show", help="Show effective alert rules")
    show_p.add_argument("service_file", help="Path to service YAML file")
    add_ref_root_argument(show_p)
    show_p.add_argument(
        "--format",
        choices=["table", "json", "yaml"],
        default="table",
        help="Output format (default: table)",
    )

    # test
    test_p = alerts_sub.add_parser("test", help="Simulate burn and show what would fire")
    test_p.add_argument("service_file", help="Path to service YAML file")
    add_ref_root_argument(test_p)
    test_p.add_argument(
        "--simulate-burn",
        type=float,
        default=80.0,
        help="Percentage of budget consumed to simulate (default: 80)",
    )


def handle_alerts_command(args: argparse.Namespace) -> int:
    """Route ``nthlayer alerts <sub>`` to the correct handler."""
    sub = getattr(args, "alerts_command", None)

    if sub == "evaluate":
        return alerts_evaluate_command(
            service_file=getattr(args, "service_file", None) or "",
            output_format=getattr(args, "format", "table"),
            path=getattr(args, "path", None),
            ref_root=getattr(args, "ref_root", None),
        )

    if sub == "show":
        return alerts_show_command(
            service_file=args.service_file,
            output_format=getattr(args, "format", "table"),
            ref_root=getattr(args, "ref_root", None),
        )

    if sub == "test":
        return alerts_test_command(
            service_file=args.service_file,
            simulate_burn=getattr(args, "simulate_burn", 80.0),
            ref_root=getattr(args, "ref_root", None),
        )

    console.print("Usage: nthlayer alerts {evaluate|show|test}")
    return 1
