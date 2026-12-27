"""
Generate SLO command.
"""

from __future__ import annotations

from pathlib import Path

from nthlayer_common.manifest import ManifestLoadError

from nthlayer_generate.cli.ux import console, error, header, info, success
from nthlayer_generate.generators.sloth import generate_sloth_from_manifest
from nthlayer_generate.specs.loading import load_manifest


def generate_slo_command(
    service_file: str,
    output_dir: str = "generated",
    format: str = "sloth",
    environment: str | None = None,
    dry_run: bool = False,
    ref_root: str | None = None,
) -> int:
    """
    Generate SLO configs from service definition.

    Args:
        service_file: Path to service YAML file
        output_dir: Output directory for generated files
        format: Output format; sloth is the only one
        environment: Environment name (dev, staging, prod) - optional
        dry_run: Preview without writing files
        ref_root: Load root for v2 ``$ref`` paths (default: the manifest's directory)

    Returns:
        Exit code (0 = success, 1 = error)
    """
    header("Generate SLOs")
    console.print()

    if environment:
        console.print(f"[info]Environment:[/info] {environment}")
        console.print()

    if dry_run:
        info("DRY RUN MODE - No files will be written")
        console.print()

    # Only sloth is written; the parser offers no other (opensrm-0khv: it
    # offered prometheus and openslo, and this refused them).
    if format != "sloth":
        error(f"Unsupported format: {format}")
        console.print("   [muted]Supported formats: sloth[/muted]")
        console.print()
        return 1

    # Generate based on format
    if format == "sloth":
        output_path = Path(output_dir) / "sloth"

        if dry_run:
            console.print(f"Would generate Sloth spec to: {output_path}")
            console.print()
            return 0

        try:
            manifest = load_manifest(
                service_file,
                environment=environment,
                suppress_deprecation_warning=True,
                ref_root=ref_root or None,
            )
        except (OSError, ManifestLoadError, ValueError) as e:
            # OSError covers FileNotFoundError and a directory or unreadable
            # path. ValueError: the manifest model's own checks (tier, type).
            # A malformed resource is a ManifestLoadError in every format
            # since nthlayer-common 5.12.2 (opensrm-wo62.4.28), so anything
            # else is a loader defect and reaches the caller (opensrm-wo62.4.29).
            error(f"Generation failed: {e}")
            console.print()
            return 1

        result = generate_sloth_from_manifest(manifest, output_path)

        if not result.success:
            error(f"Generation failed: {result.error}")
            console.print()
            return 1

        if result.output_file is None:
            # Every SLO was skipped (opensrm-onc6): nothing to write, and
            # the manifest is not at fault.
            info(f"No Sloth spec written for {result.service}: none of its SLOs has a rule family")
            console.print()
            return 0

        success(f"Generated SLOs for {result.service}")
        console.print(f"   [muted]SLO count:[/muted] {result.slo_count}")
        console.print(f"   [muted]Output:[/muted] {result.output_file}")
        console.print()
        console.print("[bold]Generated SLOs:[/bold]")

        # Read and display SLO names
        import yaml

        if result.output_file:
            with open(result.output_file, encoding="utf-8") as f:
                sloth_spec = yaml.safe_load(f)
                for slo in sloth_spec.get("slos", []):
                    name = slo.get("name", "unknown")
                    objective = slo.get("objective", 0)
                    console.print(
                        f"   [success]•[/success] {result.service}-{name} "
                        f"[muted]({objective}%)[/muted]"
                    )

        console.print()
        console.print("[bold]Next steps:[/bold]")
        console.print(f"   [muted]1.[/muted] Review generated spec: {result.output_file}")
        console.print(
            f"   [muted]2.[/muted] Generate Prometheus rules: "
            f"[info]sloth generate -i {result.output_file}[/info]"
        )
        console.print("   [muted]3.[/muted] Deploy rules to Prometheus")
        console.print()

    return 0
