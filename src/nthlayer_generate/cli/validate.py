"""
Validate command.
"""

from __future__ import annotations

from pathlib import Path

from nthlayer_generate.cli.ux import console, error, header, literal, success, warning
from nthlayer_generate.specs.validator import validate_service_file


def _bullet(style: str, message: str) -> str:
    """Console markup for one finding: a styled bullet, then ``message`` as written.

    A finding quotes file paths and values from the manifest. Unescaped, Rich
    reads ``[prod]`` in a path as a style tag and drops it, and raises on a
    stray ``[/x]`` (opensrm-ohs1).
    """
    return f"  [{style}]•[/{style}] {literal(message)}"


def _registry_line(registry_dir: str) -> str:
    """Console markup naming the registry directory as it was given."""
    return f"[info]Contract registry:[/info] {literal(registry_dir)}"


def validate_command(
    service_file: str,
    environment: str | None = None,
    strict: bool = False,
    registry_dir: str | None = None,
    policies: str | None = None,
    ref_root: str | None = None,
) -> int:
    """
    Validate service definition file.

    Args:
        service_file: Path to service YAML file
        environment: Optional environment name (dev, staging, prod)
        strict: Treat warnings as errors
        registry_dir: Optional directory to scan for contract registry
        policies: Optional path to policies YAML file
        ref_root: Load root for v2 ``$ref`` paths (default: the manifest's directory)

    Returns:
        Exit code (0 = valid, 1 = invalid)
    """
    header("Validate Service Definition")
    console.print()

    if environment:
        console.print(f"[info]Environment:[/info] {environment}")
        console.print()

    contract_registry = None
    if registry_dir:
        from nthlayer_generate.specs.contracts import ContractRegistry

        console.print(_registry_line(registry_dir))
        contract_registry = ContractRegistry.from_directory(registry_dir, ref_root=ref_root)
        console.print(f"[info]Registered contracts:[/info] {len(contract_registry.services)}")
        console.print()

    result = validate_service_file(
        service_file,
        environment=environment,
        strict=strict,
        contract_registry=contract_registry,
        ref_root=ref_root,
    )

    if result.valid:
        success("Valid service definition")
        console.print()
        console.print(f"[bold]Service:[/bold] {result.service}")
        console.print(f"[bold]Resources:[/bold] {result.resource_count}")
        console.print()

        if result.warnings:
            warning("Warnings:")
            for warn in result.warnings:
                console.print(_bullet("warning", warn))
            console.print()

            if strict:
                error("Validation failed (strict mode treats warnings as errors)")
                return 1

        # Run policy evaluation if policies file provided
        if policies:
            policy_exit = _evaluate_policies(service_file, policies, ref_root)
            if policy_exit != 0:
                return policy_exit

        success("Ready to generate SLOs")
        console.print()
        return 0

    else:
        error("Invalid service definition")
        console.print()

        if result.errors:
            console.print("[bold]Errors:[/bold]")
            for err in result.errors:
                console.print(_bullet("error", err))
            console.print()

        return 1


def _evaluate_policies(service_file: str, policies_path: str, ref_root: str | None = None) -> int:
    """Evaluate policy rules against a service manifest.

    Returns:
        Exit code (0 = pass, 1 = fail)
    """
    from nthlayer_generate.policies.engine import PolicyEngine
    from nthlayer_generate.specs.loading import load_manifest

    console.print("[bold]Policy Evaluation:[/bold]")

    policy_file = Path(policies_path)
    if not policy_file.exists():
        error(f"Policies file not found: {policies_path}")
        return 1

    try:
        engine = PolicyEngine.from_yaml(policy_file)
    except ValueError as e:
        error(str(e))
        return 1
    # "" is the default, as in plan and apply, not Path("") = cwd.
    manifest = load_manifest(
        service_file, suppress_deprecation_warning=True, ref_root=ref_root or None
    )
    report = engine.evaluate(manifest)

    for v in report.violations:
        if v.severity.value == "error":
            console.print(f"  [error]\u274c[/error] {literal(f'[{v.rule_name}] {v.message}')}")
        else:
            console.print(
                f"  [warning]\u26a0\ufe0f[/warning] {literal(f'[{v.rule_name}] {v.message}')}"
            )

    if report.passed:
        success(f"Policy evaluation: {report.rules_evaluated} rules passed")
        console.print()
        return 0
    else:
        error(
            f"Policy evaluation failed: {report.error_count} errors, "
            f"{report.warning_count} warnings"
        )
        console.print()
        return 1
