# nthlayer apply

Generate all reliability configs from a service specification.

## Usage

```bash
nthlayer apply <service.yaml> [options]
```

## Options

| Option | Description |
|--------|-------------|
| `--output-dir DIR` | Output directory (default: `generated/<service>`) |
| `--dry-run` | Show what would be generated without writing |
| `--only TYPE ...` | Generate only these types: `slos`, `recording-rules`, `backstage`, `alerts`, `dashboard`, `pagerduty` |
| `--skip TYPE ...` | Generate everything except these types (same names) |
| `--prometheus-url URL`, `-p` | Prometheus to discover the service's metrics from, for the dashboard |
| `--push-grafana` | Push the dashboard to Grafana (needs `NTHLAYER_GRAFANA_URL` and `NTHLAYER_GRAFANA_API_KEY`) |
| `--push-ruler` | Push this run's `recording-rules.yaml` and `alerts.yaml` to a Mimir or Cortex ruler (needs `MIMIR_RULER_URL`; Cortex also `MIMIR_RULES_API_PATH=/api/v1/rules`) |
| `--lint` | Check `alerts.yaml` with [pint](https://github.com/cloudflare/pint) |
| `--output json` | Print the result as JSON on stdout |
| `--ref-root DIR` | The directory a v2 `$ref` may reach into (default: the manifest's own directory); see [the `$ref` load root](../reference/cli.md#the-ref-load-root) |

## Exit status

`apply` exits 0 only when everything you asked for happened. It exits 1 when:

- a generator fails (for example, a file cannot be written or an alert template cannot be loaded);
- `--only` names a type this manifest does not generate;
- `--prometheus-url` is given and Prometheus cannot be queried;
- `--push-grafana` or `--push-ruler` pushes nothing: not configured, nothing to push, or the push was refused;
- `--lint` lints nothing (no `alerts.yaml`, or pint is not installed), or pint finds errors.

A misspelt `--only` or `--skip` type is refused before anything runs (exit 2).
Since 6.0.0; before it, each of these cases printed a warning and exited 0.

## Examples

### Basic Generation

```bash
nthlayer apply payment-api.yaml
```

Output:
```
Generated: generated/payment-api/
├── dashboard.json       # Grafana dashboard
├── alerts.yaml          # Prometheus alert rules
├── slos.yaml            # OpenSLO definitions
└── recording-rules.yaml # Prometheus recording rules
```

### Push to Grafana

```bash
nthlayer apply payment-api.yaml --push-grafana
```

Requires `NTHLAYER_GRAFANA_URL` and `NTHLAYER_GRAFANA_API_KEY` to be configured.

### Custom Output Directory

```bash
nthlayer apply payment-api.yaml --output-dir ./configs/payment-api
```

## What Gets Generated

### Dashboard (dashboard.json)

A Grafana dashboard with:

- **SLO Metrics Row**: Availability, latency, error budget
- **Service Health Row**: Request rate, active connections, saturation
- **Dependencies Row**: Panels for each configured dependency (PostgreSQL, Redis, etc.)

### Alerts (alerts.yaml)

Prometheus alert rules including:

- High error rate alerts
- Latency threshold alerts
- Error budget burn rate alerts
- Dependency-specific alerts (e.g., PostgreSQL replication lag)

### SLOs (slos.yaml)

OpenSLO-compatible definitions:

```yaml
apiVersion: openslo/v1
kind: SLO
metadata:
  name: payment-api-availability
spec:
  service: payment-api
  indicator:
    metadata:
      name: availability
    spec:
      ratioMetric:
        good:
          metricSource:
            type: prometheus
            spec:
              query: sum(rate(http_requests_total{service="payment-api",status!~"5.."}[5m]))
        total:
          metricSource:
            type: prometheus
            spec:
              query: sum(rate(http_requests_total{service="payment-api"}[5m]))
  objectives:
    - target: 0.9995
      window: 30d
```

### Recording Rules (recording-rules.yaml)

Pre-aggregated metrics for dashboard performance:

```yaml
groups:
  - name: payment-api-recording
    rules:
      - record: service:http_requests:rate5m
        expr: sum(rate(http_requests_total{service="payment-api"}[5m]))
      - record: service:http_errors:rate5m
        expr: sum(rate(http_requests_total{service="payment-api",status=~"5.."}[5m]))
```

## See Also

- [Service YAML Schema](../reference/service-yaml.md) - Full spec reference
- [CLI Reference](../reference/cli.md) - All commands
