"""
CLI command for applying (generating) all service resources.
"""

import contextlib
import json
import sys
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

import yaml
from rich.markup import escape

from nthlayer_generate.cli.plan import plan_command
from nthlayer_generate.cli.ux import console
from nthlayer_generate.orchestration.results import LOAD_FAILED_PREFIX
from nthlayer_generate.orchestrator import ApplyResult, ServiceOrchestrator

# The heading over apply's error list.
ERRORS_HEADING = "Errors:"


def print_apply_summary(result: ApplyResult, verbose: bool = False) -> None:
    """Print clean apply summary with rich formatting."""
    console.print()

    # Resource type display config: (label, detail_fn)
    resource_config = {
        "slos": ("SLOs", lambda c: f"{c} created"),
        "alerts": ("Alerts", lambda c: f"{c} generated"),
        "dashboard": ("Dashboard", lambda c: f"{c} generated"),
        "recording-rules": ("Recording", lambda c: f"{c} rules"),
        "pagerduty": ("PagerDuty", lambda c: "configured"),
    }

    warning_types = _get_warning_types(result)

    # Print each resource on one line with rich styling
    for resource_type, count in result.resources_created.items():
        config = resource_config.get(resource_type)
        if config:
            label, detail_fn = config
            detail = detail_fn(count)
        else:
            label = resource_type.replace("-", " ").title()
            detail = f"{count} created"

        if resource_type in warning_types:
            console.print(f"  [yellow]⚠ {label:<12}[/yellow] {detail}")
        else:
            console.print(f"  [green]✓ {label:<12}[/green] {detail}")

    # Summary line
    console.print()
    duration = f" in {result.duration_seconds:.1f}s" if result.duration_seconds > 0 else ""
    if result.success:
        console.print(
            f"[bold green]Applied {result.total_resources} resources{duration}[/bold green] "
            f"→ [cyan]{result.output_dir}/[/cyan]"
        )
    else:
        console.print(
            f"[bold yellow]Applied {result.total_resources} resources "
            f"with errors{duration}[/bold yellow]"
        )

    # Show the errors at the end (grouped). Each one failed the run
    # (ApplyResult.success is "no errors"), so they are not warnings
    # (opensrm-6sz0).
    if result.errors:
        console.print()
        console.print(f"[red]{ERRORS_HEADING}[/red]")
        for err in result.errors:
            # Truncate long errors in non-verbose mode, but not a load error:
            # its end says what to do about it (opensrm-monp).
            if not verbose and len(err) > 80 and not err.startswith(LOAD_FAILED_PREFIX):
                err = err[:77] + "..."
            console.print(f"  [dim]•[/dim] {escape(err)}")

    # Only show file list in verbose mode
    if verbose and result.output_dir.exists():
        console.print()
        console.print("[bold]Generated files:[/bold]")
        for file in sorted(result.output_dir.iterdir()):
            if file.is_file():
                size = file.stat().st_size
                size_str = f"{size:,}B" if size < 1024 else f"{size / 1024:.1f}KB"
                console.print(f"  [dim]•[/dim] {file.name} [dim]({size_str})[/dim]")

    console.print()


def _get_warning_types(result: ApplyResult) -> set:
    """Get resource types that had warnings."""
    warning_types = set()
    for error in result.errors:
        error_lower = error.lower()
        if "pagerduty" in error_lower:
            warning_types.add("pagerduty")
        elif "dashboard" in error_lower:
            warning_types.add("dashboard")
        elif "alert" in error_lower:
            warning_types.add("alerts")
    return warning_types


def print_apply_json(result: ApplyResult) -> None:
    """Print apply result in JSON format."""
    output = {
        "service_name": result.service_name,
        "resources_created": result.resources_created,
        "total_resources": result.total_resources,
        "duration_seconds": result.duration_seconds,
        "output_dir": str(result.output_dir),
        "errors": result.errors,
        "success": result.success,
    }
    print(json.dumps(output, indent=2, sort_keys=True))


def apply_command(
    service_yaml: str,
    env: Optional[str] = None,
    output_dir: Optional[str] = None,
    dry_run: bool = False,
    skip: Optional[List[str]] = None,
    only: Optional[List[str]] = None,
    force: bool = False,
    verbose: bool = False,
    output_format: str = "text",
    push_grafana: bool = False,
    push_ruler: bool = False,
    lint: bool = False,
    prometheus_url: Optional[str] = None,
    ref_root: Optional[str] = None,
) -> int:
    """
    Generate all resources for a service.

    Args:
        service_yaml: Path to service YAML file
        env: Environment name (dev, staging, prod)
        output_dir: Output directory for generated files
        dry_run: Preview without writing files (same as plan)
        skip: Resource types to skip (e.g., ['alerts', 'pagerduty'])
        only: Only generate specific resource types
        force: Has no effect (apply keeps no cache); accepted for old scripts
            with a FutureWarning (opensrm-6sz0)
        verbose: Show detailed progress
        output_format: Output format (text, json)
        push_grafana: Push dashboard to Grafana Cloud
        push_ruler: Push this run's recording rules and alerts to the
            Mimir/Cortex Ruler API
        lint: Validate generated alerts with pint
        prometheus_url: Prometheus URL for metric discovery
        ref_root: Load root for v2 ``$ref`` paths (default: the manifest's directory)

    Returns:
        Exit code (0 for success, 1 for error)
    """
    if force:
        warnings.warn(
            "apply --force has no effect (apply keeps no cache) and will be removed",
            FutureWarning,
            stacklevel=2,
        )

    # Dry-run delegates to plan command. apply's --output json maps to plan's
    # --format json; text maps to plan's default table (opensrm-wlt1).
    if dry_run:
        plan_format = "json" if output_format == "json" else "table"
        return plan_command(
            service_yaml,
            env=env,
            output_format=plan_format,
            verbose=verbose,
            ref_root=ref_root,
        )

    # Create orchestrator
    orchestrator = ServiceOrchestrator(
        Path(service_yaml),
        env=env,
        push_to_grafana=push_grafana,
        prometheus_url=prometheus_url,
        ref_root=Path(ref_root) if ref_root else None,
    )

    # Override output directory if specified
    if output_dir:
        orchestrator.output_dir = Path(output_dir)

    # Apply. With --output json, stdout must carry only the JSON report, so
    # every print() during apply goes to stderr: the -v progress lines and
    # the handlers' unconditional warnings (opensrm-f751). Text mode keeps
    # them on stdout, where users and goldens expect them.
    stdout_guard = (
        contextlib.redirect_stdout(sys.stderr)
        if output_format == "json"
        else contextlib.nullcontext()
    )
    with stdout_guard:
        result = orchestrator.apply(skip=skip, only=only, verbose=verbose)

    # Print result
    if output_format == "json":
        print_apply_json(result)
    else:  # text (default)
        print_apply_summary(result, verbose=verbose)

    # --lint and --push-ruler act on this run's files only. A file in the
    # output directory from an earlier run is not this run's: with none
    # generated now (no step for it, or one that produced nothing), nothing
    # is linted or pushed, which fails (opensrm-env3).
    if lint and result.success and not result.resources_created.get("alerts"):
        console.print()
        console.print("  [red]✗ --lint: this run generated no alerts, so nothing was linted[/red]")
        return 1

    # Recording rules first: the alerts read the slo:* series they record
    # (opensrm-pm33).
    rule_files = [name for kind, name in _RULER_FILES if result.resources_created.get(kind)]
    if push_ruler and result.success and not rule_files:
        console.print()
        console.print(
            "  [red]✗ --push-ruler: this run generated no recording rules or alerts, "
            "so nothing was pushed[/red]"
        )
        return 1

    # Lint generated alerts if requested
    if lint and result.success:
        lint_exit_code = _lint_generated_alerts(result.output_dir, verbose=verbose)
        if lint_exit_code != 0:
            return lint_exit_code

    # Push alerts to Mimir/Cortex Ruler if requested
    if push_ruler and result.success:
        ruler_exit_code = _push_to_mimir_ruler(
            result.output_dir, result.service_name, rule_files, verbose=verbose
        )
        if ruler_exit_code != 0:
            return ruler_exit_code

    return 0 if result.success else 1


def _lint_generated_alerts(output_dir: Path, verbose: bool = False) -> int:
    """Lint generated alerts with pint.

    --lint asks for the alerts to be checked, so a run that checks nothing
    fails: no alerts.yaml, or no pint (decision fail-closed, opensrm-env3).
    """
    from nthlayer_generate.validation import PintLinter, is_pint_available

    alerts_file = output_dir / "alerts.yaml"
    if not alerts_file.exists():
        console.print()
        console.print("  [red]✗ --lint: no alerts.yaml was generated, so nothing was linted[/red]")
        return 1

    if not is_pint_available():
        console.print()
        console.print("  [red]✗ --lint: pint is not installed, so the alerts were not linted[/red]")
        console.print("    [dim]Install: brew install cloudflare/cloudflare/pint[/dim]")
        console.print(
            "    [dim]Or download from: https://github.com/cloudflare/pint/releases[/dim]"
        )
        return 1

    console.print()
    console.print("[bold]Validating alerts with pint...[/bold]")

    linter = PintLinter()
    result = linter.lint_file(alerts_file)

    console.print(f"  {result.summary()}")

    if result.issues:
        for issue in result.issues:
            if issue.is_error:
                icon = "[red]✗[/red]"
            elif issue.is_warning:
                icon = "[yellow]⚠[/yellow]"
            else:
                icon = "[blue]ℹ[/blue]"
            line_info = f":{issue.line}" if issue.line else ""
            console.print(
                f"    {icon} [dim]{escape(f'[{issue.check}]')}{line_info}[/dim] {escape(issue.message)}"
            )

    if not result.passed:
        console.print()
        console.print("  [red]Alert validation failed. Fix issues before deploying.[/red]")
        return 1

    return 0


# The rule files --push-ruler sends, by the resource that writes them, in
# push order (opensrm-pm33).
_RULER_FILES = (("recording-rules", "recording-rules.yaml"), ("alerts", "alerts.yaml"))


def _group_names(rules_yaml: str) -> list[str]:
    """The group names of a rules file, for the cross-file name check.

    A file this cannot read yields none: the push refuses it with the
    ruler client's own message before any request.
    """
    try:
        document = yaml.safe_load(rules_yaml)
    except yaml.YAMLError:
        return []
    groups = document.get("groups") if isinstance(document, dict) else None
    if not isinstance(groups, list):
        return []
    return [str(g["name"]) for g in groups if isinstance(g, dict) and g.get("name") is not None]


@dataclass(frozen=True)
class RulerPushFailure:
    """Why a --push-ruler file failed, and what was left unsent (opensrm-pm33)."""

    file: str
    reason: str
    # The groups the ruler refused (RulerPushResult.failed_groups); empty
    # when the whole file failed.
    refused_groups: tuple[str, ...]
    # The later files the push stopped before sending.
    not_pushed: tuple[str, ...]


def _report_push_failure(failure: RulerPushFailure) -> None:
    skipped = f" ({', '.join(failure.not_pushed)} not pushed)" if failure.not_pushed else ""
    console.print(f"  [red]✗ {escape(f'{failure.file}: {failure.reason}{skipped}')}[/red]")
    if failure.refused_groups:
        console.print(f"    [dim]Refused groups: {escape(', '.join(failure.refused_groups))}[/dim]")


def _push_to_mimir_ruler(
    output_dir: Path, service_name: str, rule_files: List[str], verbose: bool = False
) -> int:
    """Push this run's rule files to the Mimir/Cortex Ruler API, in order.

    Every group goes to one namespace, the service's. A requested push that
    did not happen fails: a missing file, no MIMIR_RULER_URL (decision
    fail-closed, opensrm-env3), two files naming the same group (the second
    would replace the first on the ruler), or a refused group (opensrm-pm33).
    A file that fails stops the push, so alerts are never sent without the
    recording rules they read.
    """
    import asyncio
    import os

    from nthlayer_generate.providers.mimir import (
        MIMIR_RULES_API_PATH,
        MimirRulerError,
        MimirRulerProvider,
    )

    missing = [name for name in rule_files if not (output_dir / name).exists()]
    if missing:
        console.print()
        console.print(
            f"  [red]✗ --push-ruler: {', '.join(missing)} was not generated, "
            "so nothing was pushed[/red]"
        )
        return 1

    # Get Mimir configuration from environment
    ruler_url = os.environ.get("MIMIR_RULER_URL")
    if not ruler_url:
        console.print()
        console.print(
            "  [red]✗ --push-ruler: MIMIR_RULER_URL is not set, so nothing was pushed[/red]"
        )
        console.print("    [dim]Set: export MIMIR_RULER_URL=https://your-mimir:8080[/dim]")
        return 1

    tenant_id = os.environ.get("MIMIR_TENANT_ID")
    api_key = os.environ.get("MIMIR_API_KEY")
    username = os.environ.get("MIMIR_USERNAME")
    password = os.environ.get("MIMIR_PASSWORD")
    # Cortex serves the ruler API at /api/v1/rules (opensrm-nn35).
    rules_api_path = os.environ.get("MIMIR_RULES_API_PATH") or MIMIR_RULES_API_PATH

    texts = {name: (output_dir / name).read_text(encoding="utf-8") for name in rule_files}
    owner: dict[str, str] = {}
    for name, text in texts.items():
        for group in _group_names(text):
            if group in owner and owner[group] != name:
                console.print()
                console.print(
                    f"  [red]✗ --push-ruler: rule group '{escape(group)}' is in both "
                    f"{owner[group]} and {name}, so nothing was pushed[/red]"
                )
                return 1
            owner.setdefault(group, name)

    console.print()
    console.print("[bold]Pushing rules to Mimir Ruler...[/bold]")
    console.print(f"  [dim]URL: {ruler_url}{rules_api_path}[/dim]")
    if tenant_id:
        console.print(f"  [dim]Tenant: {tenant_id}[/dim]")

    provider = MimirRulerProvider(
        ruler_url=ruler_url,
        tenant_id=tenant_id,
        api_key=api_key,
        username=username,
        password=password,
        rules_api_path=rules_api_path,
    )

    for position, (name, text) in enumerate(texts.items()):
        not_sent = tuple(list(texts)[position + 1 :])
        try:
            result = asyncio.run(provider.push_rules(service_name, text))
        except MimirRulerError as e:
            _report_push_failure(RulerPushFailure(name, f"Mimir error: {e}", (), not_sent))
            return 1
        if not result.success:
            _report_push_failure(
                RulerPushFailure(name, result.message, tuple(result.failed_groups), not_sent)
            )
            return 1
        console.print(
            f"  [green]✓ {name}: pushed {result.groups_pushed} rule group(s) "
            f"to namespace '{result.namespace}'[/green]"
        )
    return 0
