# nthlayer migrate

Convert legacy NthLayer service.yaml files to the OpenSRM format.

## Synopsis

```bash
nthlayer migrate <service-file> [options]
```

## Description

The `migrate` command converts a legacy flat-YAML service specification to an `opensrm.nthlayer.io/v2` manifest. srm/v1 is deprecated, so `migrate` no longer writes it. The migration:

- Adds `apiVersion: opensrm.nthlayer.io/v2` and `kind: ServiceManifest`
- Makes the team the owner, `spec.owner.group: group:default/<team>`
- Writes each SLO as an OpenSLO document under `spec.slo`, with its query
- Normalizes service type aliases (e.g. `background-job` → `worker`)
- Checks that the result loads as v2 before writing it

What v2 has no field for is listed in a `Not carried into v2: ...` warning, never dropped without a word, and the converter's advice in a `Check: ...` warning. A manifest with no v2 form is refused (exit 1) with the reason: no team, a team that cannot be an entity ref name, or judgment SLOs or thresholds on a service that is not an `ai-gate`.

If the input file is already in OpenSRM format (srm/v1 or v2), the command reports this and exits cleanly. To convert an `srm/v1` or `opensrm/v1` manifest to v2, use [nthlayer migrate-manifest](migrate-manifest.md).

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | Migration successful (or file already OpenSRM) |
| 1 | Error (file not found, parse failure, output exists without `--force`, or the manifest has no v2 form) |

## Options

| Option | Description |
|--------|-------------|
| `--output DIR`, `-o DIR` | Output directory (default: same directory as input) |
| `--dry-run` | Print migrated YAML to stdout without writing a file |
| `--force` | Overwrite existing output file if it already exists |
| `--ref-root DIR` | The directory a `$ref` may reach into, for a file that is already v2 (a legacy file has none); see [the `$ref` load root](../reference/cli.md#the-ref-load-root) |

## Examples

### Basic Migration

```bash
nthlayer migrate services/payment-api.yaml
```

Output:
```
Migration Complete: payment-api

  ✓ Converted from legacy NthLayer format to OpenSRM v2

  Changes:
    • Added apiVersion: opensrm.nthlayer.io/v2
    • Added kind: ServiceManifest
    • The team is now the owner group, SLOs are OpenSLO documents

  Output: services/payment-api.reliability.yaml

  Next steps:
    1. Review the migrated file: services/payment-api.reliability.yaml
    2. Validate: nthlayer validate services/payment-api.reliability.yaml
    3. Test: nthlayer plan services/payment-api.reliability.yaml

  ⚠ The legacy file (payment-api.yaml) can be removed after validation
```

### Dry-Run Preview

```bash
nthlayer migrate services/payment-api.yaml --dry-run
```

Prints the full migrated YAML to stdout without writing any files.

### Custom Output Directory

```bash
nthlayer migrate services/payment-api.yaml --output opensrm/
```

Writes the migrated file to `opensrm/payment-api.reliability.yaml`.

### Batch Migration

```bash
for f in services/*.yaml; do
  nthlayer migrate "$f" --output opensrm/ --force
done
```

## What Changes

The output file uses the naming convention `<service-name>.reliability.yaml`:

| Legacy field | v2 location |
|-------------|-------------|
| `name` | `metadata.name`, `spec.service.name` |
| `team` | `spec.owner.group` (`group:default/<team>`) |
| `tier` | `metadata.labels.tier` |
| `type` | `spec.service.type` |
| `description` | `spec.service.description` |
| `metadata.labels`, `metadata.annotations` | `metadata.labels`, `metadata.annotations` |
| `runbook_url`, `slack_channel` | annotations `opensrm.nthlayer.io/runbook`, `slack.com/channel` |
| `resources[kind=SLO]` | `spec.slo` (OpenSLO), judgment SLOs `spec.judgment_slo` |
| calibration, feedback_latency | `spec.judgment_threshold` |
| `resources[kind=Dependencies]` | `spec.dependencies` (`component:default/<name>`) |

Not carried: `email` (v2's owner takes entity refs), a dependency's `type` and
`criticality` (declare a `fallback` instead), and PagerDuty resources.

### SLO queries

v2 has no field for an SLO's type: it reads it from the query, or from the
SLO's name. So the query matters:

- A `success_ratio` (good and total queries) is written as an OpenSLO
  `ratioMetric` of the good query over the total.
- A single `indicator.query` is written as a precomputed ratio
  (`ratioMetric.raw`, a failure ratio for an error-rate SLO). v2 gives such an
  SLO no error budget yet, which the warning says; split the query into good
  and total queries to keep one.
- An SLO whose type v2 can read from neither (a single query on an SLO named
  `success-rate`, say) has no v2 form. It is left out, and the warning names it
  and the reason.

### Latency SLOs

A legacy latency SLO has two numbers: the objective (`objective: 99.0`) and the
bound (`threshold_ms: 500`), "99% of requests under 500 ms". v2 writes both:
the objective as the OpenSLO target (`0.99`) and the bound as the
`opensrm.nthlayer.io/latency-threshold: 500ms` annotation. Through srm/v1 the
bound used to become the target, and `migrate-manifest` then read 500 as 500%
(opensrm-m8tg).

A bound that is not a whole number of milliseconds, and a `percentile` declared
on the SLO's `spec`, have no v2 form and are listed in a warning. common's
legacy loader does not read a `percentile` under `indicator:`, so that one is
not seen at all.

## See Also

- [OpenSRM Format](../concepts/opensrm.md) — Format guide and schema overview
- [Service YAML Schema](../reference/service-yaml.md) — Full field reference
