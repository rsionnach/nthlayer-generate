"""
Interactive setup wizard for NthLayer.

Provides a simplified first-time setup experience with connection testing
and guided service creation.

Commands:
    nthlayer setup              # Interactive first-time setup
    nthlayer setup --quick      # Skip advanced options (default)
    nthlayer setup --advanced   # Full configuration wizard
    nthlayer setup --test       # Test connections only
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from nthlayer_common.manifest import ManifestLoadError

# Shared with init, not copied (opensrm-h9fq); they live in cli/_yaml.py so
# neither command imports the other's privates (opensrm-d5ce).
from nthlayer_generate.cli._yaml import yaml_scalar

# init's v2 conversion, public so setup writes v2 the same way (opensrm-uoue).
from nthlayer_generate.cli.init import legacy_text_to_v2, render_v2_manifest
from nthlayer_generate.cli.migrate import is_ref_name
from nthlayer_generate.cli.ux import (
    confirm,
    console,
    error,
    header,
    info,
    literal,
    password_input,
    select,
    success,
    text_input,
    warning,
)
from nthlayer_generate.config.integrations import (
    GrafanaProfile,
    GrafanaType,
    IntegrationConfig,
    PrometheusProfile,
    PrometheusType,
)
from nthlayer_generate.config.loader import (
    get_config_path,
    load_config,
    save_config,
    save_failure_reason,
)
from nthlayer_generate.config.secrets import SecretModeError, SecretResolver, get_secret_resolver
from nthlayer_generate.specs.names import is_valid_service_name


def setup_command(
    quick: bool = True,
    test_only: bool = False,
    skip_service: bool = False,
) -> int:
    """
    Interactive first-time setup wizard.

    Args:
        quick: Use simplified setup (default True)
        test_only: Only test connections, don't configure
        skip_service: Skip first service creation prompt

    Returns:
        Exit code (0 for success)
    """
    if test_only:
        return _test_connections()

    _print_welcome_banner()

    # Check if already configured
    config_path = get_config_path()
    if config_path and config_path.exists():
        warning(f"Existing configuration found at: {config_path}")
        if not _confirm("Overwrite existing configuration?", default=False):
            info("Setup cancelled. Use 'nthlayer config show' to view current config.")
            return 0

    if quick:
        result = _quick_setup()
    else:
        # Import and use existing advanced wizard
        from nthlayer_generate.config.cli import config_init_command

        result = config_init_command()

    if result != 0:
        return result

    # Test connections after setup
    print()
    _test_connections()

    # Offer to create first service.
    #
    # The return value is PROPAGATED (opensrm-h9fq). It used to be discarded,
    # so every failure inside printed `error(...)` and then this function
    # printed "Setup Complete!" and returned 0. The configuration above IS
    # saved by this point, so the message says what actually happened rather
    # than claiming either total success or total failure.
    service_rc = 0
    if not skip_service:
        print()
        if _confirm("Create your first service?", default=True):
            service_rc = _create_first_service()

    if service_rc != 0:
        console.print()
        warning("Configuration was saved, but the first service was not created.")
        return service_rc

    _print_next_steps()
    return 0


def _print_welcome_banner() -> None:
    """Print welcome banner."""
    console.print()
    header("Welcome to NthLayer!")
    console.print(
        "[muted]The missing layer of reliability - 20 hours of SRE work in 5 minutes[/muted]"
    )
    console.print()


def _quick_setup() -> int:
    """
    Simplified setup for most users.

    Configures:
    1. Prometheus URL
    2. Grafana URL + API key (optional)
    3. PagerDuty API key (optional)
    """
    config = IntegrationConfig.default()
    resolver = get_secret_resolver()

    # Create the config directory BEFORE asking anything (opensrm-mnzi).
    #
    # `exist_ok=True` does not cover a non-directory last component, so a
    # `~/.nthlayer` FILE or dangling symlink raised FileExistsError and a
    # read-only home raised PermissionError: the traceback opensrm-h9fq removed
    # from `services/` below, still live here. It is checked first because the
    # secrets entered below are written into the same directory, so a failure
    # found only at the final save would come after the user had typed them.
    config_dir = Path.home() / ".nthlayer"
    config_path = config_dir / "config.yaml"
    try:
        config_dir.mkdir(exist_ok=True)
    except OSError as e:
        error(f"Could not create {config_dir}: {e}")
        _print_config_dir_hint(config_dir, config_path)
        return 1

    console.print("[bold]Quick Setup[/bold]")
    console.print("[muted]─[/muted]" * 40)
    console.print("We'll configure the essentials to get you started.")
    console.print("You can always run 'nthlayer config init' for advanced options.\n")

    # 1. Prometheus
    console.print("[bold cyan]1. Prometheus Configuration[/bold cyan]")
    console.print("   NthLayer queries Prometheus for SLO metrics and metric discovery.\n")

    prom_url = _prompt("   Prometheus URL", default="http://localhost:9090")

    prom_profile = PrometheusProfile(
        name="default",
        type=PrometheusType.PROMETHEUS,
        url=prom_url,
    )

    # Check if auth needed
    if _confirm("   Does Prometheus require authentication?", default=False):
        prom_profile.username = _prompt("   Username")
        prom_password = _prompt_secret("   Password")
        if not _store_secret(resolver, "prometheus/password", prom_password):
            return 1
        prom_profile.password_secret = "prometheus/password"

    config.prometheus.profiles["default"] = prom_profile
    config.prometheus.default = "default"
    console.print()

    # 2. Grafana (optional)
    console.print("[bold cyan]2. Grafana Configuration[/bold cyan] [muted](optional)[/muted]")
    console.print("   NthLayer can push dashboards directly to Grafana.\n")

    if _confirm("   Configure Grafana?", default=True):
        grafana_url = _prompt("   Grafana URL", default="http://localhost:3000")

        grafana_profile = GrafanaProfile(
            name="default",
            type=GrafanaType.GRAFANA,
            url=grafana_url,
        )

        grafana_key = _prompt_secret("   API Key (press Enter to skip)")
        if grafana_key:
            if not _store_secret(resolver, "grafana/api_key", grafana_key):
                return 1
            grafana_profile.api_key_secret = "grafana/api_key"

        config.grafana.profiles["default"] = grafana_profile
        config.grafana.default = "default"
    console.print()

    # 3. PagerDuty (optional)
    console.print("[bold cyan]3. PagerDuty Configuration[/bold cyan] [muted](optional)[/muted]")
    console.print("   NthLayer can create teams, schedules, and escalation policies.\n")

    if _confirm("   Configure PagerDuty?", default=False):
        config.alerting.pagerduty.enabled = True

        pd_key = _prompt_secret("   API Key (with full access)")
        if pd_key:
            if not _store_secret(resolver, "pagerduty/api_key", pd_key):
                return 1
            config.alerting.pagerduty.api_key_secret = "pagerduty/api_key"

        policy = _prompt("   Default escalation policy (optional)", default="")
        if policy:
            config.alerting.pagerduty.default_escalation_policy = policy
    console.print()

    # Save configuration. The directory exists by now, but the write can still
    # fail (config.yaml is a directory, the directory is not writable), and
    # that is fatal: the configuration is what this function is for.
    try:
        save_config(config, config_path)
    except (OSError, RecursionError) as e:
        # RecursionError: a kept section nested too deeply to dump (opensrm-qc4c)
        error(f"Could not save configuration to {config_path}: {save_failure_reason(e)}")
        _print_config_dir_hint(config_dir, config_path)
        return 1
    success(f"Configuration saved to: {config_path}")

    return 0


def _print_config_dir_hint(config_dir: Path, config_path: Path) -> None:
    """Say what the config directory has to look like for setup to work."""
    console.print(
        f"   [muted]{config_dir} must be a directory you can write to, and "
        f"{config_path.name} inside it a regular file. Fix that and re-run "
        "`nthlayer setup`.[/muted]"
    )


def _store_secret(resolver: SecretResolver, name: str, value: str) -> bool:
    """Store one secret; report a failure, raised or returned as False.

    A secret that was written but whose file could not be set to 0600
    (SecretModeError) is stored: setup warns and goes on (opensrm-820z).

    The file backend writes ``credentials.yaml`` beside the configuration, so
    an unwritable config directory fails here first (opensrm-mnzi).
    """
    try:
        if not resolver.set_secret(name, value):
            raise OSError("the backend did not store it; check that it is set up and can write")
    except SecretModeError as e:
        # Stored; only the 0600 mode failed (opensrm-820z).
        warning(
            f"Stored the secret {name} in {e.filename}, but could not set its mode "
            f"to 0600 ({e.strerror}). Others may be able to read it: use another secrets "
            "backend, or a home directory on a filesystem that keeps modes."
        )
    except OSError as e:
        error(f"Could not store the secret {name}: {e}")
        console.print(
            "   [muted]The configuration was not saved; a secret entered before "
            "this one may have been stored. Fix the cause named above and re-run "
            "`nthlayer setup`.[/muted]"
        )
        return False
    return True


def _test_connections() -> int:
    """Test all configured connections."""
    console.print("[bold]Testing Connections[/bold]")
    console.print("[muted]─[/muted]" * 40)

    config = load_config()
    all_ok = True

    # Test Prometheus
    prom_profile = config.prometheus.profiles.get(config.prometheus.default)
    if prom_profile:
        console.print(f"\n  [cyan]Prometheus[/cyan] ({prom_profile.url})")
        prom_ok, prom_msg = _test_prometheus(prom_profile)
        if prom_ok:
            console.print(f"    [success]✓[/success] {literal(prom_msg)}")
        else:
            console.print(f"    [error]✗[/error] {literal(prom_msg)}")
            all_ok = False
    else:
        console.print("\n  [cyan]Prometheus:[/cyan] [muted]Not configured[/muted]")

    # Test Grafana
    grafana_profile = config.grafana.profiles.get(config.grafana.default)
    if grafana_profile:
        console.print(f"\n  [cyan]Grafana[/cyan] ({grafana_profile.url})")
        grafana_ok, grafana_msg = _test_grafana(grafana_profile)
        if grafana_ok:
            console.print(f"    [success]✓[/success] {literal(grafana_msg)}")
        else:
            console.print(f"    [error]✗[/error] {literal(grafana_msg)}")
            all_ok = False
    else:
        console.print("\n  [cyan]Grafana:[/cyan] [muted]Not configured[/muted]")

    # Test PagerDuty
    if config.alerting.pagerduty.enabled:
        console.print("\n  [cyan]PagerDuty[/cyan]")
        pd_ok, pd_msg = _test_pagerduty(config)
        if pd_ok:
            console.print(f"    [success]✓[/success] {literal(pd_msg)}")
        else:
            console.print(f"    [error]✗[/error] {literal(pd_msg)}")
            all_ok = False
    else:
        console.print("\n  [cyan]PagerDuty:[/cyan] [muted]Not configured[/muted]")

    console.print()
    if all_ok:
        success("All configured services are operational!")
    else:
        error("Some connections failed. Check your configuration.")

    return 0 if all_ok else 1


def _test_prometheus(profile: PrometheusProfile) -> tuple[bool, str]:
    """Test Prometheus connection."""
    try:
        import httpx

        # Build auth if needed
        auth = None
        if profile.username:
            password = profile.get_password() or ""
            auth = (profile.username, password)

        with httpx.Client(timeout=10.0) as client:
            # Try to get build info
            response = client.get(
                f"{profile.url}/api/v1/status/buildinfo",
                auth=auth,
            )

            if response.status_code == 200:
                data = response.json()
                version = data.get("data", {}).get("version", "unknown")
                return True, f"Connected (Prometheus {version})"
            elif response.status_code == 401:
                return False, "Authentication required"
            else:
                return False, f"HTTP {response.status_code}"

    except httpx.ConnectError:
        return False, "Connection refused - is Prometheus running?"
    except httpx.TimeoutException:
        return False, "Connection timed out"
    except Exception as e:
        return False, str(e)


def _test_grafana(profile: GrafanaProfile) -> tuple[bool, str]:
    """Test Grafana connection."""
    try:
        import httpx

        headers = {}
        api_key = profile.get_api_key()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        with httpx.Client(timeout=10.0) as client:
            # Try to get health
            response = client.get(
                f"{profile.url}/api/health",
                headers=headers,
            )

            if response.status_code == 200:
                # Try to get org info if we have an API key
                if api_key:
                    org_response = client.get(
                        f"{profile.url}/api/org",
                        headers=headers,
                    )
                    if org_response.status_code == 200:
                        org_name = org_response.json().get("name", "Unknown")
                        return True, f"Connected - Org: {org_name}"
                return True, "Connected (no API key - limited access)"
            elif response.status_code == 401:
                return False, "Invalid API key"
            else:
                return False, f"HTTP {response.status_code}"

    except httpx.ConnectError:
        return False, "Connection refused - is Grafana running?"
    except httpx.TimeoutException:
        return False, "Connection timed out"
    except Exception as e:
        return False, str(e)


def _test_pagerduty(config: IntegrationConfig) -> tuple[bool, str]:
    """Test PagerDuty connection."""
    try:
        resolver = get_secret_resolver()
        api_key = resolver.resolve(config.alerting.pagerduty.api_key_secret or "pagerduty/api_key")

        if not api_key:
            # Try environment variable
            api_key = os.environ.get("PAGERDUTY_API_KEY")

        if not api_key:
            return False, "No API key configured"

        import httpx

        headers = {
            "Authorization": f"Token token={api_key}",
            "Content-Type": "application/json",
        }

        with httpx.Client(timeout=10.0) as client:
            response = client.get(
                "https://api.pagerduty.com/abilities",
                headers=headers,
            )

            if response.status_code == 200:
                # Get escalation policy count
                policies_response = client.get(
                    "https://api.pagerduty.com/escalation_policies",
                    headers=headers,
                    params={"limit": 1},
                )
                if policies_response.status_code == 200:
                    total = policies_response.json().get("total", 0)
                    return True, f"Connected - {total} escalation policies"
                return True, "Connected"
            elif response.status_code == 401:
                return False, "Invalid API key"
            else:
                return False, f"HTTP {response.status_code}"

    except Exception as e:
        return False, str(e)


# The wizard's three tier tables, lifted to module level so a test can assert
# they AGREE (opensrm-h9fq). While they were function-locals, adding a value to
# `tier_map` with no matching config was an undetectable drift -- the provenance
# pass mutated exactly that and the suite stayed green.
TIER_CHOICES = [
    "critical - 99.95% availability, 5min escalation",
    "standard - 99.9% availability, 15min escalation",
    "low - 99.5% availability, 30min escalation",
]
TIER_MAP = {"critical": 1, "standard": 2, "low": 3}
TIER_CONFIGS_BY_INDEX = {
    1: {"availability": 99.95, "latency_ms": 200, "tier_name": "critical"},
    2: {"availability": 99.9, "latency_ms": 500, "tier_name": "standard"},
    3: {"availability": 99.5, "latency_ms": 1000, "tier_name": "low"},
}


def _create_first_service() -> int:
    """Guide user through creating their first service.

    Returns 0 on success OR on a deliberate skip, and 1 on failure, so the
    caller can key an exit code on it (opensrm-h9fq). It returned None while
    every failure path printed `error(...)` and the command then printed
    "Setup Complete!" and exited 0 -- which is this bead's own defect in its
    exit-code half, and `specs/names.py` says plainly that an exit code is
    what a CI gate keys on.

    A user declining is NOT a failure: choosing not to create a service, or
    declining an overwrite, returns 0.
    """
    console.print()
    console.print("[bold]Create Your First Service[/bold]")
    console.print("[muted]─[/muted]" * 40)

    # Get service details
    service_name = _prompt("Service name (e.g., payment-api)")
    if not service_name:
        info("Skipping service creation.")
        return 0

    # Validate name
    if not _is_valid_service_name(service_name):
        error(f"Invalid service name: {service_name}")
        console.print("   [muted]Use lowercase letters, numbers and hyphens only[/muted]")
        return 1

    team = _prompt("Team name", default="platform")

    # Gated and quoted for the same reason as init (opensrm-t4rd, opensrm-h9fq):
    # `team` is free text and was interpolated raw, so a colon broke the document
    # and a newline injected a sibling field that validated clean. `yaml_scalar`
    # makes the document safe; this check turns a newline into a clear error
    # rather than a silently escaped one.
    if not team or not team.strip():
        error("Team name is required")
        return 1
    # The team becomes the v2 owner group:default/<team> (opensrm-uoue), as in
    # init; is_ref_name also refuses line breaks, tabs and NUL.
    if not is_ref_name(team):
        error("Invalid team name")
        console.print(
            "   [muted]The team becomes the owner group:default/<team>: use letters, digits, "
            "'.', '_' or '-', starting with a letter or digit[/muted]"
        )
        return 1

    # Service type selection using interactive menu
    type_choices = [
        "api - HTTP/REST API service",
        "worker - Background job processor",
        "stream - Stream/event processor",
    ]
    selected_type = select("Service type", type_choices, default=type_choices[0])
    service_type = selected_type.split(" - ")[0]

    # Service tier selection using interactive menu
    tier_choices = list(TIER_CHOICES)
    selected_tier = select("Service tier", tier_choices, default=tier_choices[1])
    tier_name = selected_tier.split(" - ")[0]
    tier_map = dict(TIER_MAP)
    tier = tier_map.get(tier_name, 2)

    # All three of the following mirror cli/init.py's hardening from
    # opensrm-t4rd (opensrm-h9fq). This bead imported init's quoting HELPERS and
    # left the file IO beside them unhardened, so t4rd's defects were still live
    # here verbatim.
    #
    # `exist_ok=True` does not cover a non-directory last component, so a
    # `services` FILE or dangling symlink raised FileExistsError, and a
    # read-only cwd raised PermissionError -- a traceback where init gives a
    # message. Not fatal, as in init: the wizard has nothing else to write.
    services_dir = Path("services")
    try:
        services_dir.mkdir(exist_ok=True)
    except OSError as e:
        error(f"Could not create {services_dir}/: {e}")
        console.print(
            "   [muted]It may already exist as a file, or the parent may not be "
            "writable. Remove or rename it and re-run.[/muted]"
        )
        return 1

    # Compose the service as a legacy document, then write it as v2 the way
    # init does (opensrm-uoue): one conversion, cli.migrate.legacy_to_v2.
    try:
        migration = legacy_text_to_v2(
            _generate_service_yaml(service_name, team, service_type, tier), services_dir
        )
    except (ManifestLoadError, ValueError, OSError) as e:
        error(f"Could not build the v2 manifest: {e}")
        return 1
    service_content = render_v2_manifest(service_name, migration)

    # `is_file()`, NOT `exists()`. With a DIRECTORY at the target, `exists()` was
    # True, so the user was asked to confirm an overwrite and then got
    # IsADirectoryError. The same confusion t4rd corrected in init.
    service_file = services_dir / f"{service_name}.yaml"
    if service_file.is_file():
        if not _confirm(f"{service_file} exists. Overwrite?", default=False):
            info("Skipping service creation.")
            return 0
    elif service_file.exists():
        error(f"{service_file} exists but is not a regular file")
        console.print("   [muted]Remove it, or choose a different service name.[/muted]")
        return 1

    # ENCODE BEFORE OPENING ANYTHING. `write_text` opens with "w", which
    # truncates immediately, so an encoding failure lands AFTER the file is
    # already empty. Measured: a 38-byte manifest went to 0 bytes and the user
    # was told it had been left unchanged. Encoding first moves the whole
    # UnicodeError class in front of any file descriptor, so on that path
    # nothing is touched and saying so is true.
    #
    # DEFENSIVE ONLY: no known wizard input reaches this handler, and the
    # provenance pass confirmed it cannot be kill-checked. Kept because a field
    # added later without `yaml_scalar` would make it reachable (opensrm-h9fq).
    try:
        payload = service_content.encode("utf-8")
    except UnicodeError as e:
        error(f"Could not encode the manifest: {e}")
        info(f"{service_file} was not touched.")
        return 1

    # `is_symlink()` as well as `is_file()`. A symlink whose victim is missing
    # is neither a file nor `exists()`, so without this the rollback below
    # deleted a symlink this run did not create -- the same mistake as deleting
    # a pre-existing regular file, one shape over.
    #
    pre_existing = service_file.is_file() or service_file.is_symlink()
    try:
        service_file.write_bytes(payload)
    except OSError as e:
        error(f"Error creating {service_file}: {e}")
        if pre_existing:
            # Deliberately not "unchanged": an OSError at open leaves it intact,
            # but one raised mid-write leaves it partial, and this cannot tell
            # them apart. Atomic replacement is opensrm-may6's scope; until then
            # the message must not promise more than it knows.
            info(
                f"{service_file} was not removed, but may be incomplete. "
                f"Check it with `nthlayer validate {service_file}`, or re-run "
                f"`nthlayer setup`."
            )
        else:
            try:
                service_file.unlink(missing_ok=True)
            except OSError:
                # intentionally ignored: the write already failed and the
                # manifest is the only artifact, so a failed cleanup has
                # nothing left to report and must not mask the real error
                # (hard rule 4).
                pass
        return 1
    console.print()
    success(f"Created {service_file}")
    return 0


def _generate_service_yaml(
    name: str,
    team: str,
    service_type: str,
    tier: int,
) -> str:
    """The service as a legacy document, which _create_first_service converts
    to v2 (opensrm-uoue)."""
    # Tier-based defaults
    tier_configs = TIER_CONFIGS_BY_INDEX
    # Raise rather than defaulting (opensrm-h9fq). The hazard is a STRING tier:
    # init's sibling `_generate_service_yaml_v2` takes `tier: str`, so now that
    # the emitted field is a name, a caller passing the name would otherwise get
    # a wrong-but-valid manifest. Unreachable today, since `tier_map` clamps the
    # menu to 1-3, so this is a loud guard on a latent silent-wrong rather than
    # a live fix. The cases are enumerated in TestUnknownTierIsLoud.
    if tier not in tier_configs:
        raise ValueError(f"Unknown tier {tier!r}; expected one of {sorted(tier_configs)}")
    config = tier_configs[tier]

    return f"""# {name} Service Definition
# Generated by NthLayer setup wizard

service:
  name: {yaml_scalar(name)}
  team: {yaml_scalar(team)}
  tier: {config["tier_name"]}
  type: {service_type}

resources:
  # SLO: Availability
  - kind: SLO
    name: availability
    spec:
      objective: {config["availability"]}
      window: 30d
      # good over total, not one precomputed ratio: v2 gives a raw ratio no
      # error budget (opensrm-uoue, opensrm-kr8h)
      indicators:
        - type: availability
          success_ratio:
            good_query: sum(rate(http_requests_total{{service="{name}",status!~"5.."}}[5m]))
            total_query: sum(rate(http_requests_total{{service="{name}"}}[5m]))

  # SLO: Latency (p99)
  - kind: SLO
    name: latency-p99
    spec:
      objective: 99.0
      window: 30d
      threshold_ms: {config["latency_ms"]}
      indicator:
        type: latency
        percentile: 99
        query: |
          histogram_quantile(0.99,
            sum by (le) (rate(http_request_duration_seconds_bucket{{service="{name}"}}[5m]))
          )

  # PagerDuty integration
  - kind: PagerDuty
    name: alerting
    spec:
      urgency: {"high" if tier == 1 else "low"}
      auto_create: true

  # Dependencies (customize as needed)
  # - kind: Dependencies
  #   name: deps
  #   spec:
  #     databases:
  #       - type: postgresql
  #       - type: redis
"""


def _is_valid_service_name(name: str) -> bool:
    """Delegates to the one service-name rule; see specs/names for why.

    This was the third private copy (opensrm-h9fq).
    """
    return is_valid_service_name(name)


def _print_next_steps() -> None:
    """Print next steps after setup."""
    console.print()
    header("Setup Complete!")
    console.print()
    console.print("[bold]Next steps:[/bold]")
    console.print("  [cyan]1.[/cyan] nthlayer plan services/<service>.yaml")
    console.print("  [cyan]2.[/cyan] nthlayer apply services/<service>.yaml")
    console.print("  [cyan]3.[/cyan] nthlayer slo collect <service> --file services/<service>.yaml")
    console.print()
    console.print("[bold]Useful commands:[/bold]")
    console.print("  nthlayer config show    [muted]# View current configuration[/muted]")
    console.print("  nthlayer setup --test   [muted]# Re-test connections[/muted]")
    console.print("  nthlayer --help         [muted]# See all commands[/muted]")
    console.print()


def _prompt(message: str, default: str | None = None) -> str:
    """Prompt user for input with optional default."""
    return text_input(message, default=default or "")


def _prompt_secret(message: str) -> str:
    """Prompt user for secret input (hidden)."""
    return password_input(message)


def _confirm(message: str, default: bool = True) -> bool:
    """Prompt user for yes/no confirmation."""
    return confirm(message, default=default)


def config_exists() -> bool:
    """Check if NthLayer configuration exists."""
    config_path = get_config_path()
    return config_path is not None and config_path.exists()


def register_setup_parser(subparsers: argparse._SubParsersAction) -> None:
    """Register setup subcommand parser."""
    parser = subparsers.add_parser(
        "setup",
        help="Interactive first-time setup wizard",
    )

    parser.add_argument(
        "--quick",
        action="store_true",
        default=True,
        help="Use simplified setup (default)",
    )

    parser.add_argument(
        "--advanced",
        action="store_true",
        help="Use advanced setup with all options",
    )

    parser.add_argument(
        "--test",
        action="store_true",
        help="Test connections only",
    )

    parser.add_argument(
        "--skip-service",
        action="store_true",
        help="Skip first service creation prompt",
    )


def handle_setup_command(args: argparse.Namespace) -> int:
    """Handle setup subcommand."""
    return setup_command(
        quick=not getattr(args, "advanced", False),
        test_only=getattr(args, "test", False),
        skip_service=getattr(args, "skip_service", False),
    )
