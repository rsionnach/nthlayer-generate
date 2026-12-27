"""
CLI commands for SLO and error budget management.

Commands:
    nthlayer slo show <service>    - Show SLOs and current error budget
    nthlayer slo list              - List all SLOs
    nthlayer slo collect <service> - Query Prometheus, calculate budget
"""

from __future__ import annotations

import argparse
import asyncio
import os
import shlex
import sys
from pathlib import Path
from typing import Any

from nthlayer_common.manifest import ReliabilityManifest, SLODefinition, SourceFormat
from rich.markup import escape

from nthlayer_generate.cli.ref_root import add_ref_root_argument
from nthlayer_generate.cli.ux import console, header
from nthlayer_generate.core.slo_kind import slo_kind
from nthlayer_generate.specs.loading import load_manifest
from nthlayer_generate.specs.scan import scan_ref_root, unused_root_line


def _is_objective(manifest: ReliabilityManifest, slo: SLODefinition) -> bool:
    """Whether ``slo.target`` is a 0-100 objective, so an error budget exists.

    srm/v1 puts a latency, throughput or error_rate SLO's bound in target
    (200 ms, 5000 rps, 0.01), and a judgment SLO's ceiling too
    (reversal_rate: 0.05, though common types it availability); only its
    other availability SLOs carry an objective. Legacy and v2 targets are
    always objectives (v2 converts to percent on load, ceilings included).
    Rob, 2026-10-29: budget objectives only. Common does not range-check
    targets, so one outside (0, 100) is not an objective in any format: 200
    gave a negative budget that collect reported HEALTHY, and 100 a zero one
    it divided by. An SLO with no rule family (custom, freshness, lag) has
    no budget either, whatever its target: nothing says the target is a
    success percentage or the SLI a ratio (opensrm-onc6).
    """
    if slo_kind(slo) is None:
        return False
    if not 0 < slo.target < 100:
        return False
    if manifest.source_format != SourceFormat.SRM_V1:
        return True
    return slo.slo_type == "availability" and not slo.is_judgment_slo()


_NOT_AN_OBJECTIVE = "target is not a 0-100 objective"
_NO_RULE_FAMILY = "no rule family for this SLO type"


def _no_budget_reason(slo: SLODefinition) -> str:
    """Why an SLO that is not an objective has no error budget, for display."""
    return _NO_RULE_FAMILY if slo_kind(slo) is None else _NOT_AN_OBJECTIVE


def _no_budget_error(slo: SLODefinition) -> str:
    """The same reason as a collect result's ``error`` sentence."""
    reason = _no_budget_reason(slo)
    return f"{reason[0].upper()}{reason[1:]}: no error budget"


def _indicator_label(slo: SLODefinition) -> str:
    """What an SLO measures. nthlayer-common gives a judgment SLO the
    slo_type availability, so its label is its judgment type instead
    (opensrm-pjs8)."""
    if slo.is_judgment_slo():
        return f"judgment ({slo.judgment_type})"
    return slo.slo_type


def _target_label(manifest: ReliabilityManifest, slo: SLODefinition) -> str:
    """The target for display: a percentage for an objective, else the bound and unit."""
    if _is_objective(manifest, slo):
        return f"{slo.target}%"
    return f"{slo.target} {slo.unit}" if slo.unit else f"{slo.target}"


def _collect_hint(service: str, service_file: str | None, ref_root: str | None) -> str:
    """The ``slo collect`` command to run next. A manifest that needed
    ``--ref-root`` needs it, and the same file, there too (opensrm-8znm)."""
    if not ref_root:
        return f"nthlayer slo collect {service}"
    argv = ["nthlayer", "slo", "collect", service]
    if service_file:
        argv += ["--file", service_file]
    return shlex.join([*argv, "--ref-root", ref_root])


def slo_show_command(
    service: str,
    service_file: str | None = None,
    ref_root: str | None = None,
) -> int:
    """Show SLOs and current error budget for a service.

    ``ref_root`` is the load root for v2 ``$ref`` paths (default: the
    manifest's directory).
    """
    console.print()
    header(f"SLO Status: {service}")
    console.print()

    # Try to find service file
    if service_file:
        service_path = Path(service_file)
    else:
        # Look in common locations
        for pattern in [
            f"services/{service}.yaml",
            f"examples/services/{service}.yaml",
        ]:
            if Path(pattern).exists():
                service_path = Path(pattern)
                break
        else:
            console.print(f"[red]No service file found for:[/red] {service}")
            console.print()
            console.print("[dim]Specify file with:[/dim] nthlayer slo show <service> --file <path>")
            return 1

    try:
        manifest = load_manifest(
            service_path, suppress_deprecation_warning=True, ref_root=ref_root or None
        )
    except Exception as e:
        console.print(f"[red]Error parsing service file:[/red] {e}")
        return 1

    slos = manifest.slos

    if not slos:
        console.print(f"[yellow]No SLOs defined in {service_path}[/yellow]")
        console.print()
        console.print("[dim]Add an SLO. srm/v1 (spec.slos):[/dim]")
        console.print("  slos:")
        console.print("    availability:")
        console.print("      target: 99.95")
        console.print("      window: 30d")
        console.print("[dim]Legacy service.yaml (resources):[/dim]")
        console.print("  - kind: SLO")
        console.print("    name: availability")
        console.print("    spec:")
        console.print("      objective: 99.95")
        console.print("      window: 30d")
        return 1

    # Display each SLO
    for slo in slos:
        objective = slo.target
        window = slo.window

        console.print(f"[bold cyan]SLO:[/bold cyan] {slo.name}")
        if _is_objective(manifest, slo):
            window_minutes = _parse_window_minutes(window)
            error_budget_percent = 100 - objective
            error_budget_minutes = window_minutes * (error_budget_percent / 100)
            console.print(f"  [green]Objective:[/green] {objective}%")
            console.print(f"  [green]Window:[/green] {window}")
            console.print(
                f"  [green]Error Budget:[/green] {error_budget_minutes:.1f} minutes "
                f"[dim]({error_budget_percent:.2f}%)[/dim]"
            )
        else:
            console.print(f"  [green]Target:[/green] {_target_label(manifest, slo)}")
            console.print(f"  [green]Window:[/green] {window}")
            console.print(
                f"  [green]Error Budget:[/green] n/a [dim]({_no_budget_reason(slo)})[/dim]"
            )
        console.print()

        # Indicator details
        console.print(f"  [dim]Indicator:[/dim] {_indicator_label(slo)}")

        if slo.indicator_query:
            query = slo.indicator_query.strip()
            if len(query) > 60:
                query = query[:57] + "..."
            console.print(f"  [dim]Query:[/dim] {query}")

        console.print()

    console.rule(style="dim")
    console.print(f"[bold]Total:[/bold] {len(slos)} SLO(s) defined")
    console.print()
    console.print("[dim]To collect metrics and calculate actual budget:[/dim]")
    # Printed as it is: a wrapped command, or a :name: turned into an emoji,
    # does not run when pasted.
    console.print(
        f"  [cyan]{escape(_collect_hint(service, service_file, ref_root))}[/cyan]",
        soft_wrap=True,
        emoji=False,
    )
    console.print()

    return 0


def slo_list_command(ref_root: str | None = None) -> int:
    """List all SLOs across all services.

    ``ref_root`` is the load root for the v2 ``$ref`` paths of the manifests
    inside that root (see scan_ref_root).
    """
    print()
    print("=" * 70)
    print("  All SLOs")
    print("=" * 70)
    print()

    # Search for service files
    search_paths = [Path("services"), Path("examples/services")]
    all_slos: list[dict[str, Any]] = []
    unloadable: list[tuple[Path, Exception]] = []
    scanned: list[Path] = []

    for search_path in search_paths:
        if not search_path.exists():
            continue

        for service_file in search_path.glob("*.yaml"):
            scanned.append(service_file)
            try:
                manifest = load_manifest(
                    service_file,
                    suppress_deprecation_warning=True,
                    ref_root=scan_ref_root(service_file, ref_root),
                )

                for slo in manifest.slos:
                    all_slos.append(
                        {
                            "service": manifest.name,
                            "name": slo.name,
                            "objective": (
                                slo.target
                                if _is_objective(manifest, slo)
                                else _target_label(manifest, slo)
                            ),
                            "window": slo.window,
                            "file": str(service_file),
                        }
                    )
            except Exception as e:
                # Named below and fails the command: a listing that leaves a
                # manifest out silently reads as complete (opensrm-zpc2).
                unloadable.append((service_file, e))

    unused_root = unused_root_line(scanned, ref_root)
    if unused_root is not None:
        print(f"Warning: {unused_root}", file=sys.stderr)
    for unloaded, reason in unloadable:
        print(f"Could not load {unloaded}: {reason}")
    if unloadable:
        print()

    if not all_slos:
        print("No SLOs found in services/ or examples/services/")
        print()
        # The v2 shape, OpenSLO documents under spec.slo (opensrm/spec/v2
        # examples); the legacy resources: list was shown (opensrm-pjs8).
        print("Define SLOs in your service manifests (spec.slo):")
        print("  spec:")
        print("    slo:")
        print("      - apiVersion: openslo/v1")
        print("        kind: SLO")
        print("        metadata:")
        print("          name: availability")
        print("        spec:")
        print("          service: <service name>")
        print("          objectives:")
        print("            - target: 0.9995")
        return 1 if unloadable else 0

    # Print table
    print(f"{'Service':<25} {'SLO':<20} {'Objective':<12} {'Window':<10}")
    print("-" * 70)

    for slo_info in sorted(all_slos, key=lambda x: (x["service"], x["name"])):
        print(
            f"{slo_info['service']:<25} {slo_info['name']:<20} "
            f"{slo_info['objective']:<12} {slo_info['window']:<10}"
        )

    print()
    print(f"Total: {len(all_slos)} SLO(s)")
    print()

    return 1 if unloadable else 0


def slo_collect_command(
    service: str,
    prometheus_url: str | None = None,
    service_file: str | None = None,
    ref_root: str | None = None,
) -> int:
    """Collect metrics from Prometheus and calculate error budget.

    ``ref_root`` is the load root for v2 ``$ref`` paths (default: the
    manifest's directory).
    """
    # Get Prometheus URL from env or arg
    prom_url: str = (
        prometheus_url or os.environ.get("NTHLAYER_PROMETHEUS_URL") or "http://localhost:9090"
    )

    print()
    print("=" * 60)
    print(f"  Error Budget Status: {service}")
    print("=" * 60)
    print()

    # Find service file
    if service_file:
        service_path = Path(service_file)
    else:
        for pattern in [
            f"services/{service}.yaml",
            f"examples/services/{service}.yaml",
        ]:
            if Path(pattern).exists():
                service_path = Path(pattern)
                break
        else:
            print(f"No service file found for: {service}")
            return 1

    try:
        manifest = load_manifest(
            service_path, suppress_deprecation_warning=True, ref_root=ref_root or None
        )
    except Exception as e:
        print(f"Error parsing service file: {e}")
        return 1

    slos = manifest.slos

    if not slos:
        print(f"No SLOs defined in {service_path}")
        return 1

    # Query Prometheus for each SLO
    print(f"Prometheus: {prom_url}")
    print()

    try:
        results = asyncio.run(_collect_slo_metrics(manifest, prom_url))
    except Exception as e:
        print(f"Error querying Prometheus: {e}")
        print()
        print("Check that Prometheus is reachable at:")
        print(f"  {prom_url}")
        print()
        print("Set custom URL with:")
        print("  export NTHLAYER_PROMETHEUS_URL=http://your-prometheus:9090")
        return 1

    # Display results
    for result in results:
        _print_slo_result(result)

    print("-" * 60)
    budgeted = [r for r in results if r["status"] != "NOT_APPLICABLE"]
    healthy = sum(1 for r in budgeted if r["status"] == "HEALTHY")
    print(f"Summary: {healthy}/{len(budgeted)} SLOs healthy")
    unbudgeted = [r for r in results if r["status"] == "NOT_APPLICABLE"]
    if unbudgeted:
        # Name the reason only when every one of them is a bound target;
        # otherwise each SLO's own line above already gives its own.
        only_bounds = all(r["error"].lower().startswith(_NOT_AN_OBJECTIVE) for r in unbudgeted)
        why = " (not 0-100 objectives)" if only_bounds else ""
        print(f"         {len(unbudgeted)} without an error budget{why}")
    print()

    return _collect_exit_code(results)


# An SLO whose query ran and gave no answer: not measured (opensrm-zpc2).
_NOT_MEASURED = frozenset({"ERROR", "NO_DATA"})
# Measured: a budget was computed from a real SLI value.
_MEASURED = frozenset({"HEALTHY", "WARNING", "CRITICAL", "EXHAUSTED"})


def _collect_exit_code(results: list[dict[str, Any]]) -> int:
    """1 when an SLO's query could not be answered, or no SLO was measured;
    else 0. An SLO with no query of its own, or no error budget, is reported
    and not counted (opensrm-zpc2: every SLO could error and still exit 0)."""
    if any(r["status"] in _NOT_MEASURED for r in results):
        return 1
    if not any(r["status"] in _MEASURED for r in results):
        return 1
    return 0


async def _collect_slo_metrics(
    manifest: ReliabilityManifest,
    prometheus_url: str,
) -> list[dict[str, Any]]:
    """Query Prometheus for SLO metrics."""
    from nthlayer_generate.providers.prometheus import PrometheusProvider, PrometheusProviderError

    # Get auth credentials from environment (for Grafana Cloud, etc.)
    username = os.environ.get("NTHLAYER_METRICS_USER")
    password = os.environ.get("NTHLAYER_METRICS_PASSWORD")

    provider = PrometheusProvider(prometheus_url, username=username, password=password)
    results = []

    service_name = manifest.name
    for slo in manifest.slos:
        objective = slo.target
        window = slo.window

        if not _is_objective(manifest, slo):
            # Not an objective (a bound, or out of range): no budget, and the
            # SLI need not be a ratio.
            results.append(
                {
                    "name": slo.name,
                    "objective": _target_label(manifest, slo),
                    "window": window,
                    "total_budget_minutes": None,
                    "current_sli": None,
                    "burned_minutes": None,
                    "percent_consumed": None,
                    "status": "NOT_APPLICABLE",
                    "error": _no_budget_error(slo),
                }
            )
            continue

        # Calculate budget
        window_minutes = _parse_window_minutes(window)
        error_budget_percent = (100 - objective) / 100
        total_budget_minutes = window_minutes * error_budget_percent

        result: dict[str, Any] = {
            "name": slo.name,
            "objective": f"{objective}%",
            "window": window,
            "total_budget_minutes": total_budget_minutes,
            "current_sli": None,
            "burned_minutes": None,
            "percent_consumed": None,
            "status": "UNKNOWN",
            "error": None,
        }

        # Try to get SLI value from Prometheus
        query = slo.indicator_query
        if query:
            # Substitute service name in query
            query = query.replace("${service}", service_name)
            query = query.replace("$service", service_name)

            try:
                sli_value = await provider.get_sli_value(query)

                if sli_value is None:
                    result["error"] = "No data returned from Prometheus"
                    result["status"] = "NO_DATA"
                else:
                    result["current_sli"] = sli_value * 100  # Convert to percentage

                    # Calculate burn (sli_value=0.0 is total outage, not no-data)
                    error_rate = 1.0 - sli_value
                    burned_minutes = window_minutes * error_rate
                    result["burned_minutes"] = burned_minutes
                    result["percent_consumed"] = (burned_minutes / total_budget_minutes) * 100

                    # Determine status
                    if result["percent_consumed"] >= 100:
                        result["status"] = "EXHAUSTED"
                    elif result["percent_consumed"] >= 80:
                        result["status"] = "CRITICAL"
                    elif result["percent_consumed"] >= 50:
                        result["status"] = "WARNING"
                    else:
                        result["status"] = "HEALTHY"

            except PrometheusProviderError as e:
                result["error"] = str(e)
                result["status"] = "ERROR"
        else:
            result["error"] = "No query defined in SLO indicator"
            result["status"] = "NO_QUERY"

        results.append(result)

    return results


def _print_slo_result(result: dict[str, Any]) -> None:
    """Print formatted SLO result."""
    status_icons = {
        "HEALTHY": "[OK]",
        "WARNING": "[!]",
        "CRITICAL": "[!!]",
        "EXHAUSTED": "[X]",
        "NO_DATA": "[?]",
        "NO_QUERY": "[-]",
        "NOT_APPLICABLE": "[-]",
        "ERROR": "[E]",
        "UNKNOWN": "[?]",
    }

    icon = status_icons.get(result["status"], "[?]")
    print(f"{icon} SLO: {result['name']} ({result['objective']})")
    print(f"    Window: {result['window']} rolling")

    if result["current_sli"] is not None:
        print(f"    Current SLI: {result['current_sli']:.2f}%")
        print()
        print("    Error Budget:")
        print(f"      Total: {result['total_budget_minutes']:.1f} min")
        burned = result["burned_minutes"]
        pct = result["percent_consumed"]
        print(f"      Burned: {burned:.1f} min ({pct:.0f}%)")
        print(f"      Status: {result['status']}")
    elif result["error"]:
        print(f"    Error: {result['error']}")

    print()


def _parse_window_minutes(window: str) -> float:
    """Parse window string like '30d' into minutes."""
    if window.endswith("d"):
        days = int(window[:-1])
        return days * 24 * 60
    elif window.endswith("h"):
        hours = int(window[:-1])
        return hours * 60
    elif window.endswith("w"):
        weeks = int(window[:-1])
        return weeks * 7 * 24 * 60
    else:
        return 30 * 24 * 60  # Default 30 days


def register_slo_parser(subparsers: argparse._SubParsersAction) -> None:
    """Register SLO subcommand parser."""
    slo_parser = subparsers.add_parser("slo", help="SLO and error budget commands")
    slo_subparsers = slo_parser.add_subparsers(dest="slo_command")

    # slo show
    show_parser = slo_subparsers.add_parser("show", help="Show SLO details and budget")
    show_parser.add_argument("service", help="Service name")
    show_parser.add_argument("--file", help="Path to service YAML file")
    add_ref_root_argument(show_parser)

    # slo list
    list_parser = slo_subparsers.add_parser("list", help="List all SLOs")
    add_ref_root_argument(list_parser)

    # slo collect
    collect_parser = slo_subparsers.add_parser(
        "collect", help="Collect metrics and calculate error budget"
    )
    collect_parser.add_argument("service", help="Service name")
    collect_parser.add_argument("--file", help="Path to service YAML file")
    add_ref_root_argument(collect_parser)
    collect_parser.add_argument(
        "--prometheus-url",
        help="Prometheus server URL (or set NTHLAYER_PROMETHEUS_URL)",
    )


def handle_slo_command(args: argparse.Namespace) -> int:
    """Handle SLO subcommand."""
    command = getattr(args, "slo_command", None)

    if command == "show":
        return slo_show_command(
            service=args.service,
            service_file=getattr(args, "file", None),
            ref_root=getattr(args, "ref_root", None),
        )
    elif command == "list":
        return slo_list_command(ref_root=getattr(args, "ref_root", None))
    elif command == "collect":
        return slo_collect_command(
            service=args.service,
            prometheus_url=getattr(args, "prometheus_url", None),
            service_file=getattr(args, "file", None),
            ref_root=getattr(args, "ref_root", None),
        )
    else:
        print("Usage: nthlayer slo <command>")
        print()
        print("Commands:")
        print("  show <service>     Show SLO details and error budget")
        print("  list               List all SLOs")
        print("  collect <service>  Collect metrics from Prometheus")
        return 1
