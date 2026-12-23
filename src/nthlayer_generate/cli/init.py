"""CLI command for initializing new NthLayer services.

init writes an opensrm.nthlayer.io/v2 manifest (opensrm-hzc3). It composes the
service as the legacy ``service:``/``resources:`` document it always has, so
template expansion stays common's legacy loader's, then converts it with
migrate's ``legacy_to_v2``: one conversion for both commands.
"""

import os
import tempfile
from pathlib import Path

import yaml
from nthlayer_common.manifest import ManifestLoadError, load_manifest
from nthlayer_common.manifest.models import resolve_service_type

from nthlayer_generate.cli._yaml import yaml_scalar
from nthlayer_generate.cli.migrate import V2Migration, is_ref_name, legacy_to_v2
from nthlayer_generate.cli.ux import (
    console,
    error,
    header,
    info,
    multi_select,
    select,
    success,
    text_input,
    warning,
)
from nthlayer_generate.core.tiers import TIER_CONFIGS
from nthlayer_generate.specs.custom_templates import CustomTemplateLoader
from nthlayer_generate.specs.names import is_valid_service_name

# The service-type menu. INVARIANT: every key is a value a manifest can
# store verbatim — nothing here is translated on the way out (opensrm-8qpd).
#
# The friendly wording is the description beside each key, never the key
# itself. These are never typed: the menu renders as `key - description` in
# an interactive list, so the spec spelling costs the user nothing, while a
# key of `web` against a file saying `x-web` would cost them a translation.
#
# There is deliberately no `ml` entry and no alias for one: an ML service
# that makes decisions is an `ai-gate`, one serving inference over HTTP is
# an `api`, and nothing here knows which.
SERVICE_TYPES = {
    "api": "REST/GraphQL API service",
    "worker": "Background job processor",
    "stream": "Stream processing service (Kafka, etc.)",
    "batch": "Batch processing job",
    "database": "Managed datastore or data service",
    "ai-gate": "AI/LLM service that makes or gates decisions",
    "x-web": "Web application (frontend) - NthLayer extension type",
}

# Tier descriptions derived from centralized config
TIERS = {name: config.display_name for name, config in TIER_CONFIGS.items()}

# Common dependencies
DEPENDENCIES = [
    "postgresql",
    "mysql",
    "redis",
    "mongodb",
    "elasticsearch",
    "kafka",
    "rabbitmq",
    "dynamodb",
]


# The commands init suggests after step 1 (review the file), each run on the
# written manifest. Step 4 was setup-pagerduty, which reads no v2 manifest
# (opensrm-hzc3).
NEXT_STEP_COMMANDS: tuple[tuple[str, str], ...] = (
    ("Validate", "validate"),
    ("Generate SLOs", "generate-slo"),
    ("Generate alerts", "generate-alerts"),
)


def init_command(
    service_name: str | None = None,
    team: str | None = None,
    template: str | None = None,
    interactive: bool = True,
) -> int:
    """Initialize new NthLayer service.

    Creates a service YAML file from template and sets up project structure.

    Args:
        service_name: Service name (lowercase-with-hyphens)
        team: Team name
        template: Template name (critical-api, standard-api, etc.)
        interactive: Whether to prompt for missing values

    Returns:
        Exit code (0 for success, 1 for error)
    """
    header("Initialize NthLayer Service")
    console.print()
    if interactive:
        console.print("[muted]Create a new <service-name>.yaml with interactive prompts[/muted]")
    else:
        console.print("[muted]Create a new <service-name>.yaml from the given flags[/muted]")
    console.print()

    # Load templates (built-in + custom)
    try:
        registry = CustomTemplateLoader.load_all_templates()
    except Exception as e:
        error(f"Error loading templates: {e}")
        return 1

    # Interactive prompts using questionary/gum
    if not service_name and interactive:
        service_name = text_input(
            "Service name",
            placeholder="lowercase-with-hyphens (e.g., payment-api)",
        )

    if not service_name:
        error("Service name is required")
        if not interactive:
            console.print(
                "   [muted]Pass it as the first argument: nthlayer init <service-name>[/muted]"
            )
        return 1

    # Validate service name format
    if not _is_valid_service_name(service_name):
        error(f"Invalid service name '{service_name}'")
        console.print(
            "   [muted]Service name must be lowercase with hyphens (e.g., payment-api)[/muted]"
        )
        return 1

    if not team and interactive:
        team = text_input("Team name", placeholder="e.g., platform, payments")

    # `not team` first: team is `str | None` here, so `.strip()` alone would
    # raise on None and also lose the narrowing the calls below rely on. The
    # `.strip()` half is what catches a whitespace-only --team here, where the
    # message fits it, rather than at the ref-name check below, whose
    # message would be false for it.
    if not team or not team.strip():
        error("Team name is required")
        if not interactive:
            console.print("   [muted]Pass it with --team <team>[/muted]")
        return 1

    # is_ref_name admits only [A-Za-z0-9._-], so it also refuses every
    # character is_valid_team did (line breaks, tabs, NUL).
    if not is_ref_name(team):
        error("Invalid team name")
        console.print(
            "   [muted]The team becomes the owner group:default/<team>: use letters, digits, "
            "'.', '_' or '-', starting with a letter or digit[/muted]"
        )
        return 1

    # Select service tier using interactive menu
    tier = None
    if interactive:
        tier_choices = [f"{k} - {v}" for k, v in TIERS.items()]
        selected_tier = select("Service tier", tier_choices, default=tier_choices[1])
        tier = selected_tier.split(" - ")[0]

    # Select service type using interactive menu
    service_type = None
    if interactive:
        type_choices = [f"{k} - {v}" for k, v in SERVICE_TYPES.items()]
        selected_type = select("Service type", type_choices, default=type_choices[0])
        service_type = selected_type.split(" - ")[0]

    # Select dependencies using multi-select
    dependencies = []
    if interactive:
        console.print()
        console.print(
            "[muted]Select service dependencies (space to toggle, enter to confirm)[/muted]"
        )
        dependencies = multi_select("Dependencies", DEPENDENCIES)

    # Template selection (optional - filter by service type if selected)
    if not template and interactive:
        templates = registry.list()
        # Filter templates by service type if one was selected
        if service_type and templates:
            # Plain equality: ServiceTemplate resolves its declared type
            # through the same rule a manifest does, so both sides of this
            # comparison are already canonical (opensrm-8qpd).
            templates = [t for t in templates if t.type == service_type]
        if templates:
            template_choices = [f"{t.name} - {t.description}" for t in templates]
            template_choices.insert(0, "none - Generate from selections above")
            selected = select("Use template?", template_choices)
            if not selected.startswith("none"):
                template = selected.split(" - ")[0]

    # Get template object if specified
    template_obj = None
    if template:
        if not registry.exists(template):
            error(f"Unknown template '{template}'")
            console.print(
                f"   [muted]Available templates: {', '.join(registry.templates.keys())}[/muted]"
            )
            return 1
        template_obj = registry.get(template)
        # Use template's tier and type if not explicitly selected
        if template_obj:
            if not tier:
                tier = template_obj.tier
            if not service_type:
                service_type = template_obj.type

    # Default values if still not set
    tier = tier or "standard"
    service_type = service_type or "api"

    # Create service file
    service_file = Path(f"{service_name}.yaml")
    # is_symlink() first: exists() follows the link, and raises for one into
    # a directory that cannot be searched (opensrm-wqzn).
    if service_file.is_symlink() or service_file.exists():
        _report_existing_service_file(service_file)
        return 1

    # Generate service YAML content
    legacy_content = _generate_service_yaml_v2(
        service_name, team, tier, service_type, dependencies, template_obj
    )
    try:
        migration = legacy_text_to_v2(legacy_content, service_file.parent)
    except (ManifestLoadError, ValueError, OSError) as e:
        error(f"Could not build the v2 manifest: {e}")
        return 1
    service_content = render_v2_manifest(service_name, migration)

    # Mode "x" makes create-or-fail one atomic step (opensrm-may6). The
    # `exists()` guard above is only the early, friendly path: a file that
    # appears after it, or a dangling symlink (for which `exists()` is False),
    # is refused here instead of being truncated or written through.
    #
    # encoding="utf-8" explicitly, and UnicodeError caught alongside OSError
    # (opensrm-t4rd): with the locale's encoding an accented team name raised
    # UnicodeEncodeError, which is a ValueError, and left a zero-byte manifest
    # that blocked every later run.
    #
    # Rollback: a run that fails must not leave a partial manifest, and must
    # remove only what it made. The create and the write are separate steps so
    # the unlink is reachable only after "x" has succeeded: it can never take
    # a file or symlink that was already there.
    try:
        handle = open(service_file, "x", encoding="utf-8")
    except FileExistsError:
        _report_existing_service_file(service_file)
        return 1
    except OSError as e:
        error(f"Error creating service file: {e}")
        return 1

    try:
        with handle:
            handle.write(service_content)
    except (OSError, UnicodeError) as e:
        error(f"Error creating service file: {e}")
        try:
            service_file.unlink(missing_ok=True)
        except OSError:
            pass  # intentionally ignored: best-effort cleanup; the write error is reported
        return 1

    # Create .nthlayer directory
    nthlayer_dir = Path(".nthlayer")
    try:
        nthlayer_dir.mkdir(exist_ok=True)
    except OSError as e:
        warning(f"Could not create .nthlayer directory: {e}")

    # Create config file if it doesn't exist.
    #
    # `is_file()`, NOT `exists()` -- the same confusion this bead fixed for
    # `nthlayer_dir` below. With `.nthlayer/config.yaml` present as a DIRECTORY,
    # `exists()` is True because it is a directory, so the write was skipped and
    # init reported success for a config it had never written, with no warning.
    config_file = nthlayer_dir / "config.yaml"
    if not config_file.is_file():
        config_content = _generate_config_yaml()
        try:
            config_file.write_text(config_content, encoding="utf-8")
        except (OSError, UnicodeError) as e:
            warning(f"Could not create config file: {e}")

    # Success message
    console.print()
    success(f"Created {service_file}")
    # is_dir(), NOT exists() (opensrm-t4rd): with .nthlayer a regular FILE,
    # exists() is True *because it is a file*, so init claimed to have created
    # a directory it had not.
    if nthlayer_dir.is_dir():
        success(f"Created {nthlayer_dir}/")
    else:
        # NOT fatal, including under --no-interactive. Decided deliberately
        # (opensrm-t4rd acceptance): the manifest is the primary artifact and it
        # was written correctly, so a CI gate keying on the exit code is right to
        # pass. What was wrong before was claiming the directory had been created;
        # the warning below states plainly that it was not, and names the fix.
        # Making it fatal would fail runs whose manifest is perfectly good merely
        # because .nthlayer could not be created (read-only parent, a stray file).
        warning(
            f"{nthlayer_dir}/ was not created — config was not written. "
            f"It already exists as a file, or the parent is not writable."
        )

    console.print()
    console.print("[bold]Next steps:[/bold]")
    console.print(f"  [muted]1.[/muted] Review {service_file} and customize if needed")
    for number, (label, command) in enumerate(NEXT_STEP_COMMANDS, start=2):
        console.print(
            f"  [muted]{number}.[/muted] {label}: [info]nthlayer {command} {service_file}[/info]"
        )
    console.print()
    info("Pro tip: Run 'nthlayer --help' to see all commands")

    return 0


def legacy_text_to_v2(legacy_content: str, directory: Path) -> V2Migration:
    """Load *legacy_content* as common's legacy loader would load it from
    *directory*, then convert it to v2.

    The file sits in *directory*, where the manifest will be written, so a
    custom template is found from the same place (``.nthlayer/templates``
    walking up, or ``templates/`` beside it), and it is removed whatever
    happens.
    """
    fd, name = tempfile.mkstemp(prefix=".nthlayer-init-", suffix=".yaml", dir=directory)
    path = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(legacy_content)
        manifest = load_manifest(path, format="legacy", suppress_deprecation_warning=True)
    finally:
        path.unlink(missing_ok=True)
    return legacy_to_v2(manifest)


def _comment_line(*parts: str) -> str:
    """One YAML comment line: each part's whitespace, line breaks included,
    collapsed to single spaces, so no part can end the comment early."""
    return "# " + " ".join(" ".join(part.split()) for part in parts)


def render_v2_manifest(service_name: str, migration: V2Migration) -> str:
    """The manifest file: a header, then the v2 document.

    What v2 cannot carry from the composed service (a template's
    single-query SLO, a dependency's type) is listed in the header rather
    than dropped without a word.
    """
    lines = [
        _comment_line(service_name, "service manifest (opensrm.nthlayer.io/v2)"),
        _comment_line("Generated by NthLayer"),
    ]
    lines.extend(_comment_line("Not carried into v2:", item) for item in migration.lost)
    lines.extend(_comment_line("Check:", note) for note in migration.notes)
    lines.extend(
        [
            "",
            yaml.safe_dump(
                migration.document, default_flow_style=False, sort_keys=False, allow_unicode=True
            ),
        ]
    )
    return "\n".join(lines)


def _report_existing_service_file(service_file: Path) -> None:
    """Say why init will not write ``service_file``: something is already there.

    A symlink that does not resolve (its target is missing, or it loops) is
    named as one, because ``exists()`` is False for it and "already exists"
    alone would not explain the refusal; so is one ``exists()`` cannot follow.
    """
    console.print()
    detail = ""
    if service_file.is_symlink():
        try:
            if not service_file.exists():
                detail = " (a symbolic link that does not resolve)"
        except OSError as e:
            # its target's directory cannot be searched (opensrm-wqzn)
            detail = f" (a symbolic link that cannot be followed: {e.strerror})"
    error(f"{service_file} already exists{detail}")
    console.print("   [muted]Remove the existing file or choose a different service name[/muted]")


def _is_valid_service_name(name: str) -> bool:
    """Delegates to the one service-name rule; see specs/names for why."""
    return is_valid_service_name(name)


def _generate_service_yaml_v2(
    service_name: str,
    team: str,
    tier: str,
    service_type: str,
    dependencies: list[str],
    template=None,
) -> str:
    """Generate service YAML content with all parameters.

    Args:
        service_name: Service name
        team: Team name
        tier: Service tier (critical, standard, low)
        service_type: Service type (api, worker, stream, etc.)
        dependencies: List of dependency names
        template: Optional ServiceTemplate object

    Returns:
        YAML content as string
    """
    # Resolve ONCE, here, so every consumer below sees the same spelling.
    service_type = _resolve_manifest_type(service_type)

    # Build resources section
    resources_yaml = _build_resources_yaml(service_name, tier, service_type, dependencies)

    # Template line if using a template
    template_line = f"  template: {yaml_scalar(template.name)}\n" if template else ""

    return f"""# {service_name} Service Definition
# Generated by NthLayer

service:
  name: {yaml_scalar(service_name)}
  team: {yaml_scalar(team)}
  tier: {tier}
  type: {service_type}
{template_line}
resources:
{resources_yaml}
"""


def _resolve_manifest_type(service_type: str) -> str:
    """Resolve an authored type to the value a manifest may store.

    Since opensrm-8qpd the menu and the template registry both supply
    already-canonical values, so for them this is identity. It stays as the
    boundary guard for the one input that is not canonical by construction:
    a `service_type` argument passed straight to _generate_service_yaml_v2,
    which today means the tests and, if opensrm-noc6 adds it, `--type`.

    Resolving once here is hard rule 1 — the alternative is every consumer
    below _generate_service_yaml_v2 learning both spellings, which is the
    regression opensrm-z3ab's correctness pass found when only the `type:`
    interpolation was resolved and the latency-SLO branch was not.

    Falls back to the raw value when it does not resolve, so an
    unresolvable type fails loudly at validation rather than being silently
    mapped to something plausible.
    """
    return resolve_service_type(service_type) or service_type


def _build_resources_yaml(
    service_name: str,
    tier: str,
    service_type: str,
    dependencies: list[str],
) -> str:
    """Build the resources YAML section.

    Args:
        service_name: Service name
        tier: Service tier
        service_type: Service type
        dependencies: List of dependency names

    Returns:
        YAML content for resources
    """
    resources = []

    # Add SLO based on tier
    if tier == "critical":
        resources.append(
            """  # Availability SLO - critical tier
  - kind: SLO
    name: availability
    spec:
      objective: 99.95
      window: 30d
      indicator:
        type: availability"""
        )
    else:
        resources.append(
            """  # Availability SLO
  - kind: SLO
    name: availability
    spec:
      objective: 99.9
      window: 30d
      indicator:
        type: availability"""
        )

    # Add latency SLO for API types
    if service_type in ("api", "x-web"):
        resources.append(
            """
  # Latency SLO - p95
  - kind: SLO
    name: latency-p95
    spec:
      objective: 99.0
      window: 30d
      indicator:
        type: latency
        percentile: 95
        threshold_ms: 500"""
        )

    # Add PagerDuty for critical tier
    if tier == "critical":
        resources.append(
            """
  # PagerDuty integration
  - kind: PagerDuty
    name: primary
    spec:
      urgency: high
      auto_create: true"""
        )

    # Add dependencies if selected
    if dependencies:
        db_deps = [d for d in dependencies if d in ("postgresql", "mysql", "mongodb", "dynamodb")]
        cache_deps = [d for d in dependencies if d in ("redis", "elasticsearch")]
        queue_deps = [d for d in dependencies if d in ("kafka", "rabbitmq")]

        deps_yaml = """
  # Service dependencies
  - kind: Dependencies
    name: infrastructure
    spec:"""

        if db_deps:
            deps_yaml += "\n      databases:"
            for db in db_deps:
                deps_yaml += f"""
        - name: {service_name}-{db}
          type: {db}
          criticality: high"""

        if cache_deps:
            deps_yaml += "\n      caches:"
            for cache in cache_deps:
                deps_yaml += f"""
        - name: {service_name}-{cache}
          type: {cache}
          criticality: medium"""

        if queue_deps:
            deps_yaml += "\n      queues:"
            for queue in queue_deps:
                deps_yaml += f"""
        - name: {service_name}-{queue}
          type: {queue}
          criticality: high"""

        resources.append(deps_yaml)

    return "\n".join(resources)


def _generate_service_yaml(service_name: str, team: str, template) -> str:
    """Generate service YAML content (legacy).

    Args:
        service_name: Service name
        team: Team name
        template: ServiceTemplate object

    Returns:
        YAML content as string
    """
    return f"""# {service_name} Service Definition
# Generated by NthLayer

service:
  name: {yaml_scalar(service_name)}
  team: {yaml_scalar(team)}
  tier: {template.tier}     # critical | standard | low
  type: {template.type}     # api | worker | stream | batch | database | ai-gate | x-web
  template: {yaml_scalar(template.name)}

# Template provides:
{_format_template_resources(template)}

# Optional: Override template defaults or add new resources
# resources:
#   - kind: SLO
#     name: latency-p95
#     spec:
#       threshold_ms: 300  # Override template default
#
#   - kind: Dependencies
#     name: upstream
#     spec:
#       services:
#         - name: user-service
#           criticality: high
"""


def _format_template_resources(template) -> str:
    """Format template resources as comments.

    Args:
        template: ServiceTemplate object

    Returns:
        Formatted comment block
    """
    lines = []
    for resource in template.resources:
        # A comment, but still a line in the document: `resource.kind` and
        # `resource.name` come from a template file on disk with no
        # validation, so a newline in either would escape the `#` and land
        # at top level. `yaml_scalar` escapes it instead, and leaves the
        # ordinary values (`SLO`, `availability`) unquoted.
        lines.append(f"#   - {yaml_scalar(resource.kind)}: {yaml_scalar(resource.name)}")
    return "\n".join(lines) if lines else "#   (no resources)"


def _generate_config_yaml() -> str:
    """Generate .nthlayer/config.yaml content.

    Returns:
        YAML content as string
    """
    return """# NthLayer Configuration
# This file configures project-wide settings for NthLayer

# Error budget configuration
error_budgets:
  # Enable inherited impact attribution (enterprise feature)
  # When true, attributes error budget burn to upstream service failures
  inherited_attribution: false

  # Minimum correlation confidence for attribution (0.0 to 1.0)
  min_correlation_confidence: 0.8

  # Time window for correlating incidents and deployments (minutes)
  time_window_minutes: 5

# Deployment gate thresholds (optional overrides)
# deployment_gates:
#   critical:
#     block_threshold: 0.10   # Block deploys if >10% budget consumed
#     warn_threshold: 0.20    # Warn if >20% consumed
#   standard:
#     warn_threshold: 0.20
"""
