# nthlayer generate-recording-rules

Generate Prometheus recording rules from a service specification.

## Synopsis

```bash
nthlayer generate-recording-rules <service-file> [options]
```

## Description

The `generate-recording-rules` command creates Prometheus recording rules that pre-compute expensive queries. This dramatically improves dashboard performance and enables efficient SLO calculations.

Recording rules pre-aggregate metrics so dashboards load in milliseconds instead of seconds, especially for high-cardinality data.

## Options

| Option | Description |
|--------|-------------|
| `--output, -o PATH` | Output file path (default: `generated/recording-rules/{service}.yaml`) |
| `--env, --environment ENV` | Environment name (dev, staging, prod) |
| `--auto-env` | Auto-detect environment from CI/CD context |
| `--dry-run` | Print YAML without writing file |
| `--ref-root DIR` | The directory a v2 `$ref` may reach into (default: the manifest's own directory); see [the `$ref` load root](../reference/cli.md#the-ref-load-root) |
| `--verbose, -v` | Log info events on stderr, such as `error budget skipped` with its `reason` for an SLO that gets no budget |

## Examples

### Basic Generation

```bash
nthlayer generate-recording-rules services/payment-api.yaml
```

Generates recording rules:

```yaml
# generated/recording-rules/payment-api.yaml
groups:
  - name: payment-api-recording-rules
    interval: 30s
    rules:
      # Request rate (pre-aggregated)
      - record: service:http_requests:rate5m
        expr: sum(rate(http_requests_total{service="payment-api"}[5m]))
        labels:
          service: payment-api

      # Error rate
      - record: service:http_errors:rate5m
        expr: sum(rate(http_requests_total{service="payment-api",status=~"5.."}[5m]))
        labels:
          service: payment-api

      # Error ratio (for SLO)
      - record: service:http_errors:ratio_rate5m
        expr: |
          service:http_errors:rate5m{service="payment-api"}
          /
          service:http_requests:rate5m{service="payment-api"}
        labels:
          service: payment-api

      # Latency percentiles
      - record: service:http_request_duration_seconds:p50
        expr: histogram_quantile(0.50, sum(rate(http_request_duration_seconds_bucket{service="payment-api"}[5m])) by (le))
        labels:
          service: payment-api

      - record: service:http_request_duration_seconds:p95
        expr: histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket{service="payment-api"}[5m])) by (le))
        labels:
          service: payment-api

      - record: service:http_request_duration_seconds:p99
        expr: histogram_quantile(0.99, sum(rate(http_request_duration_seconds_bucket{service="payment-api"}[5m])) by (le))
        labels:
          service: payment-api

      # Error budget remaining, one per availability, latency and error_rate SLO
      - record: slo:error_budget_remaining:ratio
        expr: 1 - ((1 - slo:availability:ratio{service="payment-api",slo="availability"}) / (1 - 0.9995))
        labels:
          service: payment-api
          slo: availability
          objective: '99.95'
```

### Preview Mode

```bash
nthlayer generate-recording-rules services/api.yaml --dry-run
```

### Environment-Specific

```bash
nthlayer generate-recording-rules services/api.yaml --env prod
```

## Generated Metrics

| Metric | Description | Use Case |
|--------|-------------|----------|
| `service:http_requests:rate5m` | Request rate | Traffic monitoring |
| `service:http_errors:rate5m` | Error rate | Error tracking |
| `service:http_errors:ratio_rate5m` | Error ratio | SLO calculation |
| `service:http_request_duration_seconds:p50` | p50 latency | Performance baseline |
| `service:http_request_duration_seconds:p95` | p95 latency | Performance monitoring |
| `service:http_request_duration_seconds:p99` | p99 latency | SLO calculation |
| `slo:availability:ratio` | Good fraction over the SLO window | Availability SLO without its own queries |
| `slo:latency:ratio` | Fraction under the latency bound | Latency SLO without its own queries |
| `slo:error_rate:ratio` | Failed fraction | Error-rate SLO without its own queries |
| `slo:sli_good:rate`, `slo:sli_total:rate` | The SLO's own good/total queries, as written | SLOs that declare their own queries |
| `slo:sli:ratio` | Own good/total summed over the SLO window | SLOs that declare their own queries |
| `slo:error_budget_remaining:ratio` | Budget remaining, labelled `service`, `slo`, `objective` | One per availability, latency and error_rate SLO; see the README's upgrade note for when a budget is skipped |

## Zero traffic

A ratio with nothing to divide by has no sample. Each ratio's denominator is
filtered with `> 0`, so a service that serves nothing, or whose metrics are
missing, records no `slo:*:ratio` and no error budget, never `NaN` and never
a made-up `0` or `1`:

```yaml
- record: slo:availability:ratio
  expr: >-
    slo:requests_success:30d{service="payment-api",slo="availability"}
    / (slo:requests_total:30d{service="payment-api",slo="availability"} > 0)
```

When there is traffic, a count with no series is zero (a service that has
never failed has no 5xx series, and its error ratio is `0`).
`slo:throughput:compliance` is `1` or `0`, and has no sample when there is
no rate. `generate-alerts` writes an `SLONotEvaluable` alert per SLO so that
a ratio staying absent is visible; see
[generate-alerts](generate-alerts.md#slo-not-evaluable).

## Performance Impact

Recording rules provide **10x dashboard performance improvement** by:

1. **Pre-aggregation**: Expensive `rate()` and `histogram_quantile()` computed once
2. **Reduced cardinality**: Results stored with minimal labels
3. **Instant queries**: Dashboards query pre-computed metrics

**Before recording rules:**
```
Dashboard load time: 3-5 seconds
Query complexity: High (full aggregation on each load)
```

**After recording rules:**
```
Dashboard load time: 200-500ms
Query complexity: Low (simple metric lookup)
```

## Output Structure

```
generated/
└── recording-rules/
    ├── payment-api.yaml
    ├── user-service.yaml
    └── order-service.yaml
```

## Loading into Prometheus

### File-based

```yaml
# prometheus.yml
rule_files:
  - /etc/prometheus/rules/*.yaml
```

Copy generated files to your Prometheus rules directory:

```bash
cp generated/recording-rules/*.yaml /etc/prometheus/rules/
# Reload Prometheus
curl -X POST http://prometheus:9090/-/reload
```

### Mimir/Cortex Ruler API

```bash
export MIMIR_RULER_URL=http://mimir:8080
nthlayer apply services/api.yaml --push-ruler
```

## CI/CD Integration

```yaml
jobs:
  generate:
    steps:
      - name: Generate Recording Rules
        run: |
          nthlayer generate-recording-rules services/api.yaml

      - name: Deploy to Prometheus
        run: |
          kubectl create configmap prometheus-rules \
            --from-file=generated/recording-rules/ \
            --dry-run=client -o yaml | kubectl apply -f -

          # Trigger Prometheus reload
          kubectl rollout restart deployment/prometheus
```

## See Also

- [nthlayer apply](apply.md) - Generate all resources at once
- [nthlayer generate-dashboard](generate-dashboard.md) - Dashboard generation
- [Prometheus Integration](../integrations/prometheus.md) - Prometheus setup
- [Mimir Integration](../integrations/mimir.md) - Mimir ruler API
