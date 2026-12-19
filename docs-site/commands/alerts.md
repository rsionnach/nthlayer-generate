# nthlayer alerts

Evaluate, simulate, and test alert rules for a service.

## Synopsis

```bash
nthlayer alerts evaluate <service-file> [options]
nthlayer alerts show <service-file> [options]
nthlayer alerts test <service-file> [options]
```

> **Budget explanations** have moved to [nthlayer-observe](https://github.com/rsionnach/nthlayer-observe):
> `nthlayer-observe explain --store assessments.db --service payment-api`

## Description

The `alerts` command family provides an intelligent alerts pipeline that combines explicit alert rules from your manifest with auto-generated rules based on service tier and SLOs. It supports live evaluation against Prometheus, burn simulation, and context-aware explanations.

### Subcommands

| Subcommand | Description |
|------------|-------------|
| `evaluate` | Full pipeline evaluation against live or simulated budget data |
| `show` | Display effective alert rules (explicit + auto-generated) |
| `test` | Simulate budget burn and show what alerts would fire |

## Exit Codes

| Code | Severity | Meaning |
|------|----------|---------|
| 0 | Healthy | No alerts triggered |
| 1 | Warning | Warning-level alerts triggered |
| 2 | Critical | Critical alerts triggered |

## Subcommand Reference

### alerts evaluate

Run the full alert pipeline against a service or directory of manifests.

Only classical SLOs with a rule family (availability, latency, error rate,
and the other request kinds) get an error budget. Judgment SLOs and custom,
freshness or lag SLOs get none, and an explicit rule that names one of them
is not evaluated, so the SLO count can be lower than the manifest's.

**Options:**

| Option | Description |
|--------|-------------|
| `--prometheus-url URL`, `-p URL` | Prometheus URL (or set `NTHLAYER_PROMETHEUS_URL`) |
| `--dry-run` | Evaluate without sending notifications |
| `--no-notify` | Suppress notification delivery |
| `--format FORMAT` | Output format: `table` (default), `json` |
| `--path DIR` | Evaluate all manifests in a directory |

**Example:**

```bash
nthlayer alerts evaluate services/payment-api.yaml \
  --prometheus-url http://prometheus:9090
```

Output:
```
Alert Evaluation Results

┏━━━━━━━━━━━━━┳━━━━━━┳━━━━━━━┳━━━━━━━━┳━━━━━━━━━━━━━━━┳━━━━━━━━━━┓
┃ Service     ┃ SLOs ┃ Rules ┃ Alerts ┃ Notifications ┃ Status   ┃
┡━━━━━━━━━━━━━╇━━━━━━╇━━━━━━━╇━━━━━━━━╇━━━━━━━━━━━━━━━╇━━━━━━━━━━┩
│ payment-api │    2 │     6 │      1 │             0 │ WARNING  │
└─────────────┴──────┴───────┴────────┴───────────────┴──────────┘
```

**Evaluate a directory:**

```bash
nthlayer alerts evaluate --path services/ \
  --prometheus-url http://prometheus:9090
```

YAML files that are not manifests are skipped. Files whose kind cannot be told (unreadable, or YAML that does not decode or parse but names an OpenSRM format) are listed in one `Warning: could not tell: N files` line on stderr, so `--format json` output stays parseable.

### alerts show

Display the effective alert rules for a service — both explicitly defined rules and auto-generated rules based on service tier.

**Options:**

| Option | Description |
|--------|-------------|
| `--format FORMAT` | Output format: `table` (default), `json`, `yaml` |

**Example:**

```bash
nthlayer alerts show services/api.yaml
```

Output, for the OpenSRM v2 `services/api.yaml` example (a critical-tier service with two SLOs and no alerting rules of its own):
```
╭───────────────────────────────────────╮
│  Effective Alert Rules: checkout-api  │
╰───────────────────────────────────────╯

Tier: critical | Rules: 8

┏━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━┓
┃ Name              ┃ Type              ┃ SLO                   ┃ Threshold ┃ Severity ┃ Enabled ┃
┡━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━┩
│ budget-warning    │ budget_threshold  │ checkout-availability │       0.5 │ warning  │ yes     │
│ budget-warning    │ budget_threshold  │ checkout-latency-p99  │       0.5 │ warning  │ yes     │
│ budget-critical   │ budget_threshold  │ checkout-availability │      0.75 │ critical │ yes     │
│ budget-critical   │ budget_threshold  │ checkout-latency-p99  │      0.75 │ critical │ yes     │
│ burn-rate-warning │ burn_rate         │ checkout-availability │       2.0 │ warning  │ yes     │
│ burn-rate-warning │ burn_rate         │ checkout-latency-p99  │       2.0 │ warning  │ yes     │
│ budget-exhaustion │ budget_exhaustion │ checkout-availability │      12.0 │ critical │ yes     │
│ budget-exhaustion │ budget_exhaustion │ checkout-latency-p99  │      12.0 │ critical │ yes     │
└───────────────────┴───────────────────┴───────────────────────┴───────────┴──────────┴─────────┘
```

#### Tier default rules

<!-- tests/test_manifest_switch_blind_spots.py reads this table: keep its heading and columns. -->

Unless the manifest's alerting block sets `auto_rules: false`, every SLO gets its tier's default rules. A rule the manifest declares for the same name and SLO replaces the default; a manifest with no alerting block gets the defaults alone.

| Tier | Rule | Type | Threshold | Severity |
|------|------|------|-----------|----------|
| critical | `budget-warning` | `budget_threshold` | 0.50 | warning |
| critical | `budget-critical` | `budget_threshold` | 0.75 | critical |
| critical | `burn-rate-warning` | `burn_rate` | 2.0 | warning |
| critical | `budget-exhaustion` | `budget_exhaustion` | 12.0 | critical |
| high | `budget-warning` | `budget_threshold` | 0.65 | warning |
| high | `budget-critical` | `budget_threshold` | 0.85 | critical |
| high | `burn-rate-warning` | `burn_rate` | 3.0 | warning |
| high | `budget-exhaustion` | `budget_exhaustion` | 6.0 | critical |
| standard | `budget-warning` | `budget_threshold` | 0.80 | warning |
| standard | `budget-critical` | `budget_threshold` | 0.95 | critical |
| standard | `burn-rate-warning` | `burn_rate` | 5.0 | warning |
| low | `budget-critical` | `budget_threshold` | 0.95 | critical |

A `budget_threshold` fires when that fraction of the error budget is spent, a `burn_rate` when the budget burns that many times faster than the window allows, and a `budget_exhaustion` when the budget is forecast to run out within that many hours.

### alerts test

Simulate budget burn at a specified level and show which alerts would fire.

**Options:**

| Option | Description |
|--------|-------------|
| `--prometheus-url URL`, `-p URL` | Prometheus URL (or set `NTHLAYER_PROMETHEUS_URL`) |
| `--simulate-burn PCT` | Percentage of budget consumed to simulate (default: 80) |
| `--no-notify` | Suppress sending notifications to configured channels |

**Example:**

```bash
nthlayer alerts test services/payment-api.yaml --simulate-burn 95
```

Output:
```
Alert Simulation: payment-api
Simulated burn: 95.0%

┏━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ Rule             ┃ SLO          ┃ Severity ┃ Message                              ┃
┡━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ budget_burn_fast │ availability │ CRITICAL │ Budget burn rate exceeds threshold    │
│ budget_burn_slow │ availability │ WARNING  │ Slow budget erosion detected          │
└──────────────────┴──────────────┴──────────┴──────────────────────────────────────┘

Explanations:
  Budget is 95% consumed — immediate investigation required
```

## CI/CD Integration

### GitHub Actions

```yaml
jobs:
  alert-check:
    steps:
      - name: Evaluate Alerts
        run: |
          nthlayer alerts evaluate services/payment-api.yaml \
            --prometheus-url ${{ secrets.PROMETHEUS_URL }} \
            --dry-run \
            --format json > alerts.json

          # Fail on critical
          if [ $? -eq 2 ]; then
            echo "::error::Critical alerts detected"
            exit 1
          fi
```

### Directory-Wide Evaluation

```yaml
- name: Check All Services
  run: |
    nthlayer alerts evaluate \
      --path services/ \
      --prometheus-url ${{ secrets.PROMETHEUS_URL }} \
      --dry-run
```

## Environment Variables

| Variable | Description |
|----------|-------------|
| `NTHLAYER_PROMETHEUS_URL` | Default Prometheus URL |

## See Also

- [Deployment Gates](check-deploy.md) — Error budget gates (nthlayer-workers)
- [Reliability Scorecard](scorecard.md) — Quantitative reliability scoring (nthlayer-workers)
- [Drift Detection](drift.md) — Trend analysis (nthlayer-workers)
- [Protection Overview](../protect/index.md) — Full protection stack
