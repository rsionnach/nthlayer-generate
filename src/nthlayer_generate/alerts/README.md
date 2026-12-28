# NthLayer Alerts Module

Automatic alert generation from [awesome-prometheus-alerts](https://github.com/samber/awesome-prometheus-alerts) templates.

## Overview

This module provides alerting rules for common technologies, automatically applied based on service dependencies.

## Quick Start

```python
from nthlayer_generate.alerts import AlertTemplateLoader

# Load alerts for PostgreSQL
loader = AlertTemplateLoader()
alerts = loader.load_technology("postgres")

print(f"Found {len(alerts)} PostgreSQL alerts")
for alert in alerts[:3]:
    print(f"  - {alert.name} ({alert.severity})")

# Customize for a service
for alert in alerts:
    customized = alert.customize_for_service(
        service_name="search-api",
        team="platform",
        tier="critical",
        notification_channel="pagerduty",
        runbook_url="https://runbooks.example.com"
    )
    print(customized.to_prometheus())
```

## Architecture

```
┌──────────────────────────────────────────┐
│        AlertTemplateLoader               │
│  • Loads from templates/ directory       │
│  • Caches results                        │
│  • Fuzzy matching (pg → postgres)        │
└──────────────┬───────────────────────────┘
               │
               ▼
┌──────────────────────────────────────────┐
│          AlertRule Model                 │
│  • Represents single alert               │
│  • from_dict() - Parse from YAML         │
│  • to_prometheus() - Export              │
│  • customize_for_service() - Add context │
└──────────────────────────────────────────┘
```

## Templates

Each file under `templates/<category>/` holds the alerts for the technology it is
named after, and is a copy of one awesome-prometheus-alerts file.
`scripts/sync_awesome_alerts.py` lists which one, applies the few corrections we
make, and refreshes them all:

```bash
python scripts/sync_awesome_alerts.py --dry-run   # what would change
python scripts/sync_awesome_alerts.py
```

Never edit a template by hand: a test compares each with its source. The script's
docstring says how to change one, and what else a refresh needs.

`alert_stats.json` records the upstream commit. A monthly workflow runs the script
and opens a pull request. To ship another technology, add it to the script's
`SOURCES` and run it.

## Alert Format

Templates follow the awesome-prometheus-alerts format:

```yaml
groups:
  - name: postgres
    rules:
      - alert: PostgresqlDown
        expr: pg_up == 0
        for: 0m
        labels:
          severity: critical
        annotations:
          summary: Postgresql down (instance {{ $labels.instance }})
          description: Postgresql instance is down
```

## Technology Aliases

The loader supports common aliases:

- `pg`, `postgresql` → `postgres`
- `mongo` → `mongodb`
- `k8s` → `kubernetes`
- `mariadb` → `mysql`

## Resources

- [awesome-prometheus-alerts GitHub](https://github.com/samber/awesome-prometheus-alerts)
- [Prometheus Alerting Docs](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/)
