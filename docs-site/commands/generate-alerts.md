# nthlayer generate-alerts

Generate Prometheus alert rules from a service specification.

## Synopsis

```bash
nthlayer generate-alerts <service-file> [options]
```

## Description

The `generate-alerts` command creates Prometheus alerting rules based on your service's technology stack and tier. It leverages 400+ battle-tested alert templates from the [awesome-prometheus-alerts](https://github.com/samber/awesome-prometheus-alerts) community repository.

## Options

| Option | Description |
|--------|-------------|
| `--output, -o PATH` | Output file path (default: `generated/alerts/{service}.yaml`) |
| `--env, --environment ENV` | Environment name (dev, staging, prod) |
| `--auto-env` | Auto-detect environment from CI/CD context |
| `--dry-run` | Preview alerts without writing file |
| `--runbook-url URL` | Base URL for runbook links |
| `--notification-channel CHANNEL` | Notification channel (slack, etc.) |
| `--ref-root DIR` | The directory a v2 `$ref` may reach into (default: the manifest's own directory); see [the `$ref` load root](../reference/cli.md#the-ref-load-root) |

## Examples

### Basic Generation

```bash
nthlayer generate-alerts services/payment-api.yaml
```

Generates alerts based on the service's technology stack:

```yaml
# generated/alerts/payment-api.yaml
groups:
  - name: payment-api-alerts
    rules:
      - alert: PaymentAPIHighErrorRate
        expr: |
          sum(rate(http_requests_total{service="payment-api",status=~"5.."}[5m]))
          /
          sum(rate(http_requests_total{service="payment-api"}[5m])) > 0.01
        for: 5m
        labels:
          severity: critical
          service: payment-api
          tier: "1"
        annotations:
          summary: "High error rate on payment-api"
          description: "Error rate is {{ $value | humanizePercentage }} (threshold: 1%)"
          runbook_url: "https://runbooks.example.com/payment-api/high-error-rate"

      - alert: PaymentAPIHighLatency
        expr: |
          histogram_quantile(0.99, sum(rate(http_request_duration_seconds_bucket{service="payment-api"}[5m])) by (le)) > 0.5
        for: 5m
        labels:
          severity: warning
          service: payment-api
        annotations:
          summary: "High p99 latency on payment-api"
          description: "p99 latency is {{ $value | humanizeDuration }}"
```

### With Runbook URLs

```bash
nthlayer generate-alerts services/api.yaml \
  --runbook-url https://wiki.example.com/runbooks
```

### Preview Mode

```bash
nthlayer generate-alerts services/api.yaml --dry-run
```

## Technology-Specific Alerts

Based on the `technologies` section in your service.yaml, appropriate alerts are generated:

| Technology | Alert Examples |
|------------|---------------|
| PostgreSQL | Connection pool exhaustion, replication lag, slow queries |
| Redis | Memory usage, connection count, evictions |
| Kafka | Consumer lag, partition offline, under-replicated |
| Kubernetes | Pod restarts, OOMKilled, resource limits |
| HTTP/API | Error rate, latency percentiles, availability |

### Example Service with Technologies

```yaml
service:
  name: payment-api
  tier: tier-1
  team: payments-team

technologies:
  - name: postgresql
    role: primary-database
  - name: redis
    role: cache
  - name: kafka
    role: event-bus
```

This generates alerts for the service itself plus technology-specific alerts for PostgreSQL, Redis, and Kafka.

## Tier-Based Severity

Alert severity is adjusted based on service tier:

| Tier | Error Rate Critical | Latency Warning |
|------|---------------------|-----------------|
| Tier 1 (Critical) | > 0.1% | > 200ms |
| Tier 2 (Standard) | > 1% | > 500ms |
| Tier 3 (Low) | > 5% | > 1s |

## Alert durations (`for`)

<!-- tests/test_manifest_switch_blind_spots.py reads the defaults table and the raise-to-minimum sentence below: keep their shape. -->

How long an alert's condition must hold before it fires depends on whether the manifest has an alerting block:

- **No alerting block** (or an empty one): each alert keeps the `for` of the technology template it comes from.
- **An alerting block:** `for_duration` sets the `for` of every template alert by severity. `page` applies to `critical` alerts and `ticket` to every other severity. Either key left out takes its default:

| Key | Applies to | Default |
|-----|------------|---------|
| `for_duration.page` | `critical` alerts | `2m` |
| `for_duration.ticket` | every other severity | `15m` |

A key set to an empty value or `null` overrides nothing: those alerts keep their template's `for`.

Either way, a `for` of `0m` or `0s` (from a template or from `for_duration`), or a template's empty `for`, is raised to `1m`, so a single bad scrape cannot page. The exceptions are about 20 template alerts whose condition lasts a minute or less, such as `PostgresqlRestarted` and `CorednsPanicCount`: they keep a `0m` or `0s`, because raised to `1m` they would miss a restart or a single event. They need scrape and evaluation intervals of 30 seconds or less (`CassandraHintsCount` 10, `CassandraStorageExceptions(criteo)` 20), and an Alertmanager route with a `group_wait` well under a minute and `instance` in `group_by`. Put that route in your own Alertmanager configuration: only a legacy flat manifest with a PagerDuty `integration_key` gets an `alertmanager.yaml`, with the route in it, from `nthlayer apply`.

`SLONotEvaluable` (below) is not a template alert and is never changed by `for_duration`.

## SLO not evaluable

Every SLO that `generate-recording-rules` records a value for gets one
`SLONotEvaluable` alert, labelled with its `slo`:

```yaml
- alert: SLONotEvaluable
  expr: >-
    absent(slo:availability:ratio{service="payment-api",slo="availability"})
    or (slo:availability:ratio{service="payment-api",slo="availability"}
    != slo:availability:ratio{service="payment-api",slo="availability"})
  for: 1h
  labels:
    severity: info
    slo: availability
```

A generated ratio has no value when there is nothing to divide by: a
service that receives no requests has no availability, so it cannot breach
its objective, and a burn-rate alert on it stays quiet. That is most likely
during a total outage. `SLONotEvaluable` fires when the SLO's series has
been absent (or NaN) for an hour, so the silence is visible.

The alert covers availability, latency, error-rate and throughput SLOs, and
the `reversal_rate` and `high_confidence_failure` judgment SLOs of an AI
gate. An SLO with its own good/total queries is watched on `slo:sli:ratio`.
It is written for every tier, is always `info` with `for: 1h`, and is not
affected by `alerting.for_duration`. It reads only the recorded series, so
load the recording rules alongside the alerts.

A service that is expected to go quiet for more than the SLO window (30
days by default) will fire it; route or silence `SLONotEvaluable` for that
service.

## CI/CD Integration

```yaml
jobs:
  generate:
    steps:
      - name: Generate Alerts
        run: |
          nthlayer generate-alerts services/api.yaml \
            --runbook-url ${{ vars.RUNBOOK_BASE_URL }} \
            --env prod
```

## Output Structure

```
generated/
└── alerts/
    ├── payment-api.yaml
    ├── user-service.yaml
    └── order-service.yaml
```

## See Also

- [nthlayer apply](apply.md) - Generate all resources at once
- [Technology Templates](../integrations/technologies.md) - Available templates
- [nthlayer generate-loki-alerts](generate-loki-alerts.md) - Log-based alerts
