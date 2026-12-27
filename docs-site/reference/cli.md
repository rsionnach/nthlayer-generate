# CLI Reference

Complete command-line interface reference.

## Global Options

```bash
nthlayer [--help] [--version] <command>
```

| Option | Description |
|--------|-------------|
| `--help` | Show help message |
| `--version` | Show version number |

### Output streams

With JSON output, stdout carries only the JSON, so `nthlayer plan --format json`
and `nthlayer apply --output json` can be piped straight into `jq` or a CI
step. Logs go to stderr in every mode:

- WARNING and above by default; a command's `-v`/`--verbose` adds INFO.
- Colour only when stderr is a terminal, and never when `NO_COLOR` is set.
- Tracebacks are plain, without local variables.

`apply` also prints its own progress (with `-v`) and warnings such as
"Grafana not configured". In text mode these are part of its human-readable
report on stdout; with `--output json` they go to stderr. So does everything
`migrate-manifest --dry-run` prints besides the manifest, which makes
`--dry-run > out.yaml` safe.

Since generate 4.0.2, log warnings are no longer printed to stdout, and since
4.0.3 neither is anything `apply --output json` prints besides the report.
Capture stderr too (`2>&1`) if a script looked for them on stdout.

### The ref load root

A v2 manifest's `$ref` is a relative path, and the file it names must lie inside
the load root: by default, the manifest's own directory. To let a `$ref` reach a
sibling (`../judgment-slos/audit.yaml`), name a directory that holds both:

```bash
nthlayer generate-alerts services/refunds.yaml --ref-root .
```

Every command that loads a manifest takes `--ref-root DIR`, whether or not its
entry below lists it. `DIR` must be an
existing directory, and a manifest you name must lie inside it, or the command
fails.

Four commands also load manifests they find in a directory: `slo list`,
`alerts evaluate --path`, `simulate --manifests-dir` and
`validate --registry-dir`. There, `--ref-root` applies to the manifests inside
it. One outside it loads as it does without the option, its `$ref`s kept to its
own directory. `slo list` and `alerts evaluate --path` warn on stderr when
`DIR` holds none of the manifests they found.

## Commands

### apply

Generate reliability configs from service spec.

```bash
nthlayer apply <service.yaml> [options]
```

| Option | Description |
|--------|-------------|
| `--push-grafana` | Push dashboard to Grafana |
| `--push-ruler` | Push recording rules and alerts to the Mimir/Cortex Ruler API |
| `--output-dir DIR` | Custom output directory |
| `--dry-run` | Preview without writing |
| `--only TYPE ...` | Generate only these types (`slos`, `recording-rules`, `backstage`, `alerts`, `dashboard`, `pagerduty`) |
| `--skip TYPE ...` | Generate everything except these types |
| `--prometheus-url URL`, `-p` | Discover the service's metrics from Prometheus for the dashboard |
| `--lint` | Validate generated alerts with pint (pint must be installed) |
| `--output {text,json}` | Result format on stdout |
| `--ref-root DIR` | The directory a v2 `$ref` may reach into (default: the manifest's directory) |
| `-v`, `--verbose` | Show detailed progress |

`apply` exits 1 when anything requested did not happen: a failed generator, an
`--only` type the manifest does not generate, an unreachable Prometheus, a push
that pushed nothing, or a lint that linted nothing (see
[apply](../commands/apply.md#exit-status)).

### setup

Interactive first-time setup.

```bash
nthlayer setup [options]
```

| Option | Description |
|--------|-------------|
| `--quick` | Simplified setup (default) |
| `--advanced` | Full configuration wizard |
| `--test` | Test connections only |
| `--skip-service` | Skip first service creation |

### slo

SLO management commands.

```bash
nthlayer slo <subcommand> <service.yaml>
```

| Subcommand | Description |
|------------|-------------|
| `show` | Display SLO definitions |
| `list` | Brief SLO listing |
| `collect` | Query live metrics |

Options for `collect`:

| Option | Description |
|--------|-------------|
| `--prometheus-url URL` | Prometheus server |
| `--window DURATION` | Query window |

### config

Configuration management.

```bash
nthlayer config <subcommand>
```

| Subcommand | Description |
|------------|-------------|
| `show` | Show current config |
| `init` | Interactive wizard |
| `set KEY VALUE` | Set config value |

Options for `show`:

| Option | Description |
|--------|-------------|
| `--reveal-secrets` | Show secret values |

### plan

Preview what would be generated.

```bash
nthlayer plan <service.yaml> [--format {table,json,sarif,junit,markdown}] [--ref-root DIR] [-v]
```

### validate

Validate service spec.

```bash
nthlayer validate <service.yaml> [--ref-root DIR]
```

### generate-dashboard

Generate dashboard only.

```bash
nthlayer generate-dashboard <service.yaml> [options]
```

| Option | Description |
|--------|-------------|
| `--push` | Push to Grafana |

### generate-alerts

Generate alerts only.

```bash
nthlayer generate-alerts <service.yaml>
```

### generate-slo

Generate SLO definitions only.

```bash
nthlayer generate-slo <service.yaml>
```

### generate-recording-rules

Generate recording rules only.

```bash
nthlayer generate-recording-rules <service.yaml>
```

### validate-slo

Validate that SLO metrics exist in Prometheus.

```bash
nthlayer validate-slo <service.yaml> [options]
```

| Option | Description |
|--------|-------------|
| `--env ENVIRONMENT` | Environment name |
| `--format FORMAT` | Output: table, json |
| `--prometheus-url URL` | Prometheus server URL |
| `--demo` | Show demo output |

Exit codes:
- `0` = All SLO metrics exist
- `1` = Some metrics missing
- `2` = Critical metrics missing

### ownership

Resolve service ownership from multiple sources.

```bash
nthlayer ownership <service.yaml> [options]
```

| Option | Description |
|--------|-------------|
| `--env ENVIRONMENT` | Environment name |
| `--format FORMAT` | Output: table, json |
| `--backstage-url URL` | Backstage catalog URL |
| `--demo` | Show demo output |

### identity

Service identity resolution and management.

```bash
nthlayer identity <subcommand> [options]
```

| Subcommand | Description |
|------------|-------------|
| `resolve NAME` | Resolve service to canonical name |
| `list` | List known service identities |
| `normalize NAME` | Show normalization steps |
| `add-mapping ALIAS CANONICAL` | Add identity mapping |

### Runtime commands (nthlayer-workers)

Commands that read live system state ship in the `nthlayer-workers` package,
not in this CLI. There is no `nthlayer check-deploy`, `nthlayer verify`,
`nthlayer portfolio`, `nthlayer scorecard`, `nthlayer drift`, `nthlayer deps`
or `nthlayer blast-radius`; use:

| Command | Reference |
|---------|-----------|
| `python -m nthlayer_workers.observe check-deploy --service SERVICE` | [Deployment Gates](../commands/check-deploy.md) |
| `nthlayer-workers gate --service SERVICE` | [Deployment Gates](../commands/check-deploy.md#nthlayer-workers-gate) |
| `python -m nthlayer_workers.observe verify --specs-dir DIR --prometheus-url URL` | [verify](../commands/verify.md) |
| `python -m nthlayer_workers.observe portfolio` | [portfolio](../commands/portfolio.md) |
| `python -m nthlayer_workers.observe scorecard` | [scorecard](../commands/scorecard.md) |
| `python -m nthlayer_workers.observe drift --service SERVICE --prometheus-url URL` | [drift](../commands/drift.md) |
| `python -m nthlayer_workers.observe dependencies --service SERVICE` | [dependencies](../commands/deps.md) |
| `python -m nthlayer_workers.observe blast-radius --service SERVICE` | [blast-radius](../commands/blast-radius.md) |

### lint

Lint generated Prometheus rules.

```bash
nthlayer lint <alerts.yaml>
```

Uses [pint](https://cloudflare.github.io/pint/) for validation.

### init

Create new service spec from template.

```bash
nthlayer init [SERVICE_NAME] [options]
```

| Option | Description |
|--------|-------------|
| `SERVICE_NAME` | Positional. Service name, lowercase-with-hyphens. Prompted for if omitted. |
| `--team TEAM` | Team name. Prompted for if omitted. |
| `--template TEMPLATE` | Template name |
| `--no-interactive` | Skip every prompt and take the defaults (tier `standard`, type `api`) |

See [nthlayer init](../commands/init.md) for the full page.

### list-templates

Show available templates.

```bash
nthlayer list-templates
```

### list-services

List available services from demo data.

```bash
nthlayer list-services
```

### list-teams

List available teams from demo data.

```bash
nthlayer list-teams
```

### list-environments

List available environment configurations.

```bash
nthlayer list-environments [options]
```

| Option | Description |
|--------|-------------|
| `--service FILE` | Service YAML file to scope search |
| `--directory DIR` | Directory to search for environments |

### diff-envs

Compare configurations between two environments.

```bash
nthlayer diff-envs <service.yaml> <env1> <env2> [options]
```

| Option | Description |
|--------|-------------|
| `--show-all` | Show all fields, not just differences |

### validate-env

Validate an environment configuration.

```bash
nthlayer validate-env <environment> [options]
```

| Option | Description |
|--------|-------------|
| `--service FILE` | Service file to test against |
| `--directory DIR` | Directory containing environments |
| `--strict` | Treat warnings as errors |

### validate-spec

Validate service.yaml against OPA/Rego policies.

```bash
nthlayer validate-spec <service.yaml> [options]
```

| Option | Description |
|--------|-------------|
| `--policy-dir DIR` | Directory containing .rego policies |
| `--strict` | Treat warnings as errors |

Exit codes:
- `0` = All policies pass
- `1` = Policy violations found

### validate-metadata

Validate Prometheus rule metadata (labels, annotations, URLs).

```bash
nthlayer validate-metadata <alerts.yaml> [options]
```

| Option | Description |
|--------|-------------|
| `--check-urls` | Verify runbook URLs are reachable |
| `--strict` | Treat warnings as errors |

### generate-loki-alerts

Generate Loki LogQL alert rules from service spec.

```bash
nthlayer generate-loki-alerts <service.yaml> [options]
```

| Option | Description |
|--------|-------------|
| `--output-dir DIR` | Output directory |
| `--dry-run` | Preview without writing |

### secrets

Secret management commands.

```bash
nthlayer secrets <subcommand>
```

| Subcommand | Description |
|------------|-------------|
| `list` | List available secrets |
| `verify` | Verify required secrets |
| `set PATH` | Set a secret |
| `get PATH` | Get a secret |
| `migrate SOURCE TARGET` | Migrate secrets |

## Environment Variables

| Variable | Description |
|----------|-------------|
| `PROMETHEUS_URL` | Prometheus server URL |
| `PROMETHEUS_USERNAME` | Prometheus basic auth username |
| `PROMETHEUS_PASSWORD` | Prometheus basic auth password |
| `NTHLAYER_PROMETHEUS_URL` | Prometheus server URL (legacy) |
| `NTHLAYER_GRAFANA_URL` | Grafana server URL |
| `NTHLAYER_GRAFANA_API_KEY` | Grafana API key |
| `NTHLAYER_GRAFANA_ORG_ID` | Grafana organization ID |
| `MIMIR_RULER_URL` | Mimir/Cortex Ruler API URL |
| `MIMIR_TENANT_ID` | Mimir tenant ID (multi-tenant) |
| `MIMIR_API_KEY` | Mimir API key (if auth required) |
| `NTHLAYER_PROFILE` | Config profile to use |

## Exit Codes

| Code | Meaning |
|------|---------|
| `0` | Success |
| `1` | General error |
| `2` | Invalid arguments |
| `3` | Configuration error |
| `4` | Connection error |
