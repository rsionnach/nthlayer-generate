"""Environment management CLI commands.

Commands for discovering, comparing, and validating environment configurations.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import yaml
from nthlayer_common.manifest import ManifestLoadError, ReliabilityManifest
from rich.markup import escape

from nthlayer_generate.cli.ux import console, error, header, success, warning
from nthlayer_generate.specs.loading import load_manifest

# What loading a manifest raises: common's ManifestLoadError (a malformed
# resource in every format since 5.12.2, opensrm-wo62.4.28), the model's
# ValueError, and OSError. AttributeError and TypeError are no longer caught:
# from the loader they are a defect, not a bad manifest (opensrm-wo62.4.29).
_LOAD_ERRORS = (
    OSError,
    ManifestLoadError,
    yaml.YAMLError,
    KeyError,
    ValueError,
)


def list_environments_command(service_file: str | None = None, directory: str | None = None) -> int:
    """List available environments for a service or directory.

    Args:
        service_file: Optional path to service YAML file
        directory: Optional directory to search for environment files

    Returns:
        Exit code (0 for success, 1 for error)
    """
    header("NthLayer: List Environments")
    console.print()

    # Determine search location
    if service_file:
        search_path = Path(service_file).parent
        console.print(f"[cyan]Service:[/cyan] {service_file}")
    elif directory:
        search_path = Path(directory)
        console.print(f"[cyan]Directory:[/cyan] {directory}")
    else:
        search_path = Path.cwd()
        console.print(f"[cyan]Directory:[/cyan] {search_path}")

    console.print()

    # Find environments directory
    env_dir = search_path / "environments"

    if not env_dir.exists():
        error("No environments directory found")
        console.print()
        console.print(f"[muted]Expected location: {env_dir}[/muted]")
        console.print()
        console.print("[bold]To create environments:[/bold]")
        console.print(f"  [cyan]mkdir -p {env_dir}[/cyan]")
        console.print(f"  [muted]# Create environment files in {env_dir}/[/muted]")
        console.print()
        return 1

    # Find all environment files
    env_files = list(env_dir.glob("*.yaml")) + list(env_dir.glob("*.yml"))

    if not env_files:
        error("No environment files found")
        console.print()
        console.print(f"[muted]Directory exists but is empty: {env_dir}[/muted]")
        console.print()
        return 1

    # Parse environment files
    environments = {}

    for env_file in sorted(env_files):
        try:
            with open(env_file, encoding="utf-8") as f:
                data = yaml.safe_load(f)

            if not isinstance(data, dict):
                continue

            env_name = data.get("environment")
            if not env_name:
                continue

            # Check if it's a service-specific file
            filename = env_file.stem
            is_service_specific = "-" in filename and filename != env_name

            if env_name not in environments:
                environments[env_name] = {
                    "name": env_name,
                    "shared_file": None,
                    "service_files": [],
                }

            if is_service_specific:
                service_name = filename.rsplit("-", 1)[0]
                environments[env_name]["service_files"].append(
                    {"service": service_name, "file": env_file.name}
                )
            else:
                environments[env_name]["shared_file"] = env_file.name

        except (FileNotFoundError, yaml.YAMLError, KeyError, ValueError) as e:
            warning(f"Could not parse {env_file.name}: {e}")

    if not environments:
        error("No valid environment files found")
        console.print()
        return 1

    # Display environments
    console.print(f"[success]✓[/success] Found {len(environments)} environment(s):")
    console.print()

    for env_name in sorted(environments.keys()):
        env = environments[env_name]

        console.print(f"[cyan]📦 {env_name}[/cyan]")

        if env["shared_file"]:
            console.print(f"   [muted]Shared:[/muted] {env['shared_file']}")

        if env["service_files"]:
            console.print(
                f"   [muted]Service-specific:[/muted] {len(env['service_files'])} file(s)"
            )
            for svc in sorted(env["service_files"], key=lambda x: x["service"]):
                console.print(f"      [muted]•[/muted] {svc['service']}: {svc['file']}")

        console.print()

    # Show usage examples
    console.print("[bold]Usage:[/bold]")
    console.print(
        f"   [cyan]nthlayer generate-slo[/cyan] service.yaml --env {list(environments.keys())[0]}"
    )
    console.print(
        f"   [cyan]nthlayer validate[/cyan] service.yaml --env {list(environments.keys())[0]}"
    )
    console.print()

    return 0


def diff_envs_command(
    service_file: str,
    env1: str,
    env2: str,
    show_all: bool = False,
    ref_root: str | None = None,
) -> int:
    """Compare configurations between two environments.

    Args:
        service_file: Path to service YAML file
        env1: First environment name
        env2: Second environment name
        show_all: Show all fields (not just differences)
        ref_root: Load root for v2 ``$ref`` paths (default: the manifest's directory)

    Returns:
        Exit code (0 for success, 1 for error)
    """
    header("NthLayer: Compare Environments")
    console.print()

    console.print(f"[cyan]Service:[/cyan] {service_file}")
    console.print(f"[cyan]Comparing:[/cyan] {env1} vs {env2}")
    console.print()

    # Load the manifest under each environment: common applies the overlay
    # (wo62.4.1), so this compares the two merged manifests field by field
    # (wo62.4 D7), not the raw resource dicts.
    try:
        view1, view2 = _manifest_views(
            load_manifest(
                service_file,
                environment=env1,
                suppress_deprecation_warning=True,
                ref_root=ref_root or None,
            ),
            load_manifest(
                service_file,
                environment=env2,
                suppress_deprecation_warning=True,
                ref_root=ref_root or None,
            ),
        )
    except _LOAD_ERRORS as e:
        error(f"Error parsing service: {e}")
        console.print()
        return 1

    has_differences = False

    # Compare service fields (the manifest's scalars)
    console.print("[bold]Service Configuration:[/bold]")
    console.print()

    for field in view1["service"]:
        val1 = view1["service"][field]
        val2 = view2["service"][field]

        if val1 != val2:
            console.print(f"  [cyan]{field}:[/cyan]")
            console.print(f"    [muted]{env1}:[/muted] {val1}")
            console.print(f"    [muted]{env2}:[/muted] {val2}")
            console.print()
            has_differences = True
        elif show_all:
            console.print(f"  [muted]{field}: {val1} (same)[/muted]")

    if not has_differences and not show_all:
        console.print("  [success]✓[/success] All fields are identical")
        console.print()

    # Compare everything else: SLOs, thresholds and dependencies by name,
    # then ownership, observability and the other sections
    console.print("[bold]Resources:[/bold]")
    console.print()

    resource_differences = False

    for section, items1 in view1["resources"].items():
        items2 = view2["resources"][section]
        for name in sorted(set(items1) | set(items2), key=str):
            label = section if name == section else f"{section}.{name}"
            if name not in items2:
                console.print(f"  [warning]⚠[/warning] {label} (only in {env1})")
                resource_differences = True
            elif name not in items1:
                console.print(f"  [warning]⚠[/warning] {label} (only in {env2})")
                resource_differences = True
            else:
                spec_diff = _diff_dicts(items1[name], items2[name])
                if spec_diff:
                    console.print(f"  [cyan]{label}[/cyan]:")
                    # str keys: a YAML mapping can mix int and str keys.
                    for key, (v1, v2) in sorted(spec_diff.items(), key=lambda kv: str(kv[0])):
                        console.print(f"      [cyan]{key}:[/cyan]")
                        console.print(f"        [muted]{env1}:[/muted] {v1}")
                        console.print(f"        [muted]{env2}:[/muted] {v2}")
                    console.print()
                    resource_differences = True
                elif show_all:
                    console.print(f"  [success]✓[/success] {label}: identical")

    if not resource_differences and not show_all:
        console.print("  [success]✓[/success] All resources are identical")
        console.print()

    # Summary: a rule each side, not the command banner again (opensrm-pjs8)
    console.rule(style="dim")
    if has_differences or resource_differences:
        console.print("[bold yellow]Summary: Configurations differ[/bold yellow]")
    else:
        console.print("[bold green]Summary: Configurations are identical[/bold green]")
    console.rule(style="dim")
    console.print()

    return 0


def validate_env_command(
    environment: str,
    service_file: str | None = None,
    directory: str | None = None,
    strict: bool = False,
    ref_root: str | None = None,
) -> int:
    """Validate an environment configuration file.

    Args:
        environment: Environment name to validate
        service_file: Optional service file to test against
        directory: Optional directory containing environments
        strict: Treat warnings as errors
        ref_root: Load root for the service file's v2 ``$ref`` paths (default:
            its directory)

    Returns:
        Exit code (0 for valid, 1 for invalid)
    """
    header("NthLayer: Validate Environment")
    console.print()

    console.print(f"[cyan]Environment:[/cyan] {escape(environment)}")

    # Determine search location
    if service_file:
        search_path = Path(service_file).parent
        console.print(f"[cyan]Service:[/cyan] {escape(service_file)}")
    elif directory:
        search_path = Path(directory)
        console.print(f"[cyan]Directory:[/cyan] {escape(directory)}")
    else:
        search_path = Path.cwd()
        console.print(f"[cyan]Directory:[/cyan] {escape(str(search_path))}")

    console.print()

    # Find environment file
    env_dir = search_path / "environments"

    if not env_dir.exists():
        error("No environments directory found")
        console.print()
        console.print(f"[muted]Expected: {escape(str(env_dir))}[/muted]")
        console.print()
        return 1

    # Look for environment file
    env_files = [
        env_dir / f"{environment}.yaml",
        env_dir / f"{environment}.yml",
    ]

    if service_file:
        service_name = Path(service_file).stem
        env_files.insert(0, env_dir / f"{service_name}-{environment}.yaml")
        env_files.insert(1, env_dir / f"{service_name}-{environment}.yml")

    env_file = None
    for ef in env_files:
        if ef.exists():
            env_file = ef
            break

    if not env_file:
        error(f"Environment file not found: {environment}")
        console.print()
        console.print("[muted]Searched for:[/muted]")
        for ef in env_files:
            console.print(f"  [muted]•[/muted] {escape(ef.name)}")
        console.print()
        return 1

    success(f"Found: {env_file.name}")
    console.print()

    # Parse and validate
    errors = []
    warnings = []

    try:
        with open(env_file, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except yaml.YAMLError as e:
        error(f"Invalid YAML: {e}")
        console.print()
        return 1
    except (FileNotFoundError, OSError, PermissionError) as e:
        error(f"Error reading file: {e}")
        console.print()
        return 1

    # Validate structure
    if not isinstance(data, dict):
        errors.append("Environment file must be a YAML dictionary")
    else:
        # Check required fields
        if "environment" not in data:
            errors.append("Missing required field: 'environment'")
        elif data["environment"] != environment:
            warnings.append(
                f"Environment name mismatch: file contains '{data['environment']}' "
                f"but validating for '{environment}'"
            )

        # Check known fields
        valid_fields = {"environment", "service", "resources", "metadata"}
        for field in data.keys():
            if field not in valid_fields:
                warnings.append(f"Unknown field: '{field}'")

        # Validate service overrides
        if "service" in data:
            if not isinstance(data["service"], dict):
                errors.append("'service' field must be a dictionary")
            else:
                valid_service_fields = {
                    "tier",
                    "team",
                    "type",
                    "template",
                    "language",
                    "framework",
                    "metadata",
                }
                for field in data["service"].keys():
                    if field not in valid_service_fields:
                        warnings.append(f"Unknown service field: '{field}'")

        # Validate resources
        if "resources" in data:
            if not isinstance(data["resources"], list):
                errors.append("'resources' field must be a list")
            else:
                for i, resource in enumerate(data["resources"]):
                    if not isinstance(resource, dict):
                        errors.append(f"Resource {i} must be a dictionary")
                        continue

                    if "kind" not in resource:
                        warnings.append(f"Resource {i} missing 'kind' field")
                    if "name" not in resource:
                        warnings.append(f"Resource {i} missing 'name' field")
                    if "spec" not in resource:
                        warnings.append(f"Resource {i} missing 'spec' field")

    # Test with service file if provided
    if service_file and not errors:
        console.print("[cyan]Testing with service file...[/cyan]")
        try:
            manifest = load_manifest(
                service_file,
                environment=environment,
                suppress_deprecation_warning=True,
                ref_root=ref_root or None,
            )
            success(f"Successfully merged with {Path(service_file).name}")
            console.print(
                f"   [muted]Result: tier={manifest.tier}, {len(manifest.slos)} SLO(s), "
                f"{len(manifest.dependencies)} dependency(ies)"
            )
        except _LOAD_ERRORS as e:
            errors.append(f"Failed to merge with service: {e}")
        console.print()

    # Display results
    if errors:
        error("Validation failed")
        console.print()
        console.print("[bold red]Errors:[/bold red]")
        for err in errors:
            console.print(f"  [muted]•[/muted] {escape(err)}")
        console.print()
        return 1

    if warnings:
        warning("Validation warnings")
        console.print()
        console.print("[bold yellow]Warnings:[/bold yellow]")
        for warn in warnings:
            console.print(f"  [muted]•[/muted] {escape(warn)}")
        console.print()

        if strict:
            error("Validation failed (strict mode)")
            console.print()
            return 1

    if not errors and not warnings:
        success("Validation passed")
        console.print()
    elif not errors:
        success("Validation passed (with warnings)")
        console.print()

    return 0


# Not compared: what differs by construction between two loads of one file.
_UNCOMPARED = frozenset({"environment", "source_file", "source_format", "raw_data"})

# Service fields: the manifest's scalar fields, by declared type, so an unset
# optional section (observability: None) is not mistaken for one.
_SCALAR_TYPES = frozenset(
    {"str", "str | None", "int", "int | None", "float", "float | None", "bool", "bool | None"}
)
_SERVICE_FIELDS = tuple(
    f.name
    for f in dataclasses.fields(ReliabilityManifest)
    if f.name not in _UNCOMPARED and str(f.type) in _SCALAR_TYPES
)


def _manifest_views(
    m1: ReliabilityManifest, m2: ReliabilityManifest
) -> tuple[dict[str, dict[Any, Any]], dict[str, dict[Any, Any]]]:
    """Both manifests as {"service": scalars, "resources": {section: {key: dict}}}.

    Scalar fields (_SERVICE_FIELDS) are the service view; every other field
    is a section. List sections whose entries carry a ``name`` (slos,
    dependencies, ...) are keyed by it, so a reordered or extended list diffs
    per entry; a mapping section is one entry under its own name; an absent
    section is empty.
    """
    d1, d2 = (
        {k: v for k, v in dataclasses.asdict(m).items() if k not in _UNCOMPARED} for m in (m1, m2)
    )
    sections = [k for k in d1 if k not in _SERVICE_FIELDS]

    def view(data: dict[str, Any]) -> dict[str, dict[Any, Any]]:
        # Keyed by entry name, or by position for an unnamed entry.
        resources: dict[str, dict[Any, Any]] = {}
        for key in sections:
            value = data.get(key)
            if isinstance(value, list):
                resources[key] = {
                    (item["name"] if isinstance(item, dict) and item.get("name") else i): (
                        item if isinstance(item, dict) else {"value": item}
                    )
                    for i, item in enumerate(value)
                }
            elif isinstance(value, dict) and value:
                resources[key] = {key: value}
            else:
                resources[key] = {}
        service = {k: data[k] for k in _SERVICE_FIELDS}
        return {"service": service, "resources": resources}

    return view(d1), view(d2)


def _diff_dicts(d1: dict, d2: dict, prefix: str = "") -> dict[str, tuple[Any, Any]]:
    """Recursively find differences between two dictionaries.

    Args:
        d1: First dictionary
        d2: Second dictionary
        prefix: Key prefix for nested dicts

    Returns:
        Dictionary of differences {key: (value1, value2)}
    """
    differences = {}

    all_keys = set(d1.keys()) | set(d2.keys())

    for key in all_keys:
        full_key = f"{prefix}.{key}" if prefix else key

        if key not in d1:
            differences[full_key] = (None, d2[key])
        elif key not in d2:
            differences[full_key] = (d1[key], None)
        else:
            v1, v2 = d1[key], d2[key]

            # Recursively compare nested dicts
            if isinstance(v1, dict) and isinstance(v2, dict):
                nested_diff = _diff_dicts(v1, v2, full_key)
                differences.update(nested_diff)
            elif v1 != v2:
                differences[full_key] = (v1, v2)

    return differences
