"""
CLI command for validating service specs against OPA policies.

Uses conftest when available, falls back to native validation.
"""

from pathlib import Path

import yaml
from rich.markup import escape

from nthlayer_generate.cli.ux import console, error, header, success, warning
from nthlayer_generate.validation import Severity, is_conftest_available
from nthlayer_generate.validation.conftest import ConftestValidator, ValidationResult


def validate_spec_command(
    file_path: str,
    policy_dir: str | None = None,
    verbose: bool = False,
) -> int:
    """
    Validate service spec against OPA policies.

    Args:
        file_path: Path to service.yaml file or directory
        policy_dir: Optional custom policy directory
        verbose: Show detailed output

    Returns:
        Exit code (0 for success, 1 for warnings, 2 for errors)
    """
    header("Validate Service Spec")
    console.print()

    path = Path(file_path)

    if not path.exists():
        error(f"File not found: {file_path}")
        return 2

    # Show validation mode
    if is_conftest_available():
        console.print("[muted]Validator:[/muted] conftest (OPA)")
    else:
        console.print("[muted]Validator:[/muted] native (install conftest for full OPA support)")

    if policy_dir:
        if not Path(policy_dir).is_dir():
            # A policy directory that is not there would leave conftest
            # unused and every file checked natively, silently (fail-closed).
            error(f"Policy directory not found: {policy_dir}")
            return 2
        console.print(f"[muted]Policy dir:[/muted] {policy_dir}")
    console.print()

    # Collect files to validate: the policies read the legacy service: and
    # resources: shape only, so any other file is outside what they check.
    candidates = (
        sorted(path.glob("**/*.yaml")) + sorted(path.glob("**/*.yml")) if path.is_dir() else [path]
    )
    files = []
    for f in candidates:
        try:
            if _is_legacy_spec(f.read_text(encoding="utf-8")):
                files.append(f)
        except (OSError, UnicodeDecodeError) as e:
            warning(f"Skipping {escape(str(f))}: cannot read it ({escape(str(e))})")

    if not files:
        # Nothing was checked, so this is not a pass (opensrm-0rnn): an srm/v2
        # directory used to report "No service spec files found" and exit 0.
        error(f"No legacy service spec (top-level service: and resources:) in {file_path}")
        console.print(
            "  [muted]validate-spec checks the legacy shape only; "
            "for an OpenSRM manifest run: nthlayer validate <file>[/muted]"
        )
        return 2

    console.print(f"[muted]Files to validate:[/muted] {len(files)}")
    console.print()

    # Run validation
    validator = ConftestValidator(policy_dir=policy_dir)
    all_results: list[ValidationResult] = []

    for f in files:
        result = validator.validate_file(f)
        all_results.append(result)
        _print_result(result, verbose)

    # Summary
    console.print()
    total_errors = sum(r.error_count for r in all_results)
    total_warnings = sum(r.warning_count for r in all_results)

    if total_errors == 0 and total_warnings == 0:
        success("All specs passed validation")
        return 0
    elif total_errors == 0:
        warning(f"{total_warnings} warnings found")
        return 1
    else:
        error(f"{total_errors} errors, {total_warnings} warnings")
        return 2


def _is_legacy_spec(text: str) -> bool:
    """Whether ``text`` is a legacy NthLayer spec: a YAML mapping with top-level
    ``service`` and ``resources`` keys, the shape the policies read.

    Text that does not parse (a syntax error, several documents) is kept when
    it names both keys, in any quoting or style, so the validator reports it as invalid YAML instead of
    the file being dropped and its directory passing without it.
    """
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return "service" in text and "resources" in text
    return isinstance(data, dict) and "service" in data and "resources" in data


def _print_result(result: ValidationResult, verbose: bool) -> None:
    """Print validation result for a single file."""
    if result.passed and not result.issues:
        console.print(f"[success]✓[/success] {escape(result.file_path.name)}")
    elif result.passed:
        console.print(f"[warning]⚠[/warning] {escape(result.file_path.name)}")
    else:
        console.print(f"[error]✗[/error] {escape(result.file_path.name)}")

    if result.issues:
        for issue in result.issues:
            if issue.severity == Severity.ERROR:
                icon = "[error]✗[/error]"
            elif issue.severity == Severity.WARNING:
                icon = "[warning]⚠[/warning]"
            else:
                icon = "[info]ℹ[/info]"

            rule_info = f" [muted]({escape(issue.rule_name)})[/muted]" if issue.rule_name else ""
            # Escape brackets in message to prevent Rich markup interpretation
            safe_message = escape(issue.message)
            console.print(f"  {icon} {rule_info} {safe_message}")

            if verbose and issue.suggestion:
                console.print(f"      [muted]→ {escape(issue.suggestion)}[/muted]")


def register_validate_spec_parser(subparsers) -> None:
    """Register the validate-spec subcommand."""
    parser = subparsers.add_parser(
        "validate-spec",
        help="Validate service.yaml against OPA policies",
    )
    parser.add_argument(
        "file_path",
        help="Path to service.yaml file or directory",
    )
    parser.add_argument(
        "--policy-dir",
        help="Custom policy directory (default: the policies shipped with nthlayer)",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Show detailed output",
    )


def handle_validate_spec_command(args) -> int:
    """Handle the validate-spec subcommand."""
    return validate_spec_command(
        file_path=args.file_path,
        policy_dir=getattr(args, "policy_dir", None),
        verbose=getattr(args, "verbose", False),
    )
