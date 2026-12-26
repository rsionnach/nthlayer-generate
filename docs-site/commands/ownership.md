# nthlayer ownership

Resolve service ownership from multiple sources with confidence-based attribution.

This command queries Backstage, CODEOWNERS, and Kubernetes labels to determine who owns a service.

## Usage

```bash
nthlayer ownership <service.yaml> [options]
```

## Options

| Option | Description |
|--------|-------------|
| `--env ENVIRONMENT` | Environment name (dev, staging, prod) |
| `--format {table,json}` | Output format (default: table) |
| `--backstage-url URL` | Backstage catalog URL |
| `--pagerduty-token TOKEN` | PagerDuty API token |
| `--k8s-namespace NAMESPACE` | Kubernetes namespace to search. Kubernetes is queried only when a namespace is named, here or in `NTHLAYER_K8S_NAMESPACE`, and needs the `kubernetes` extra (`pip install nthlayer-generate[kubernetes]`) |
| `--codeowners-root PATH` | Root directory for CODEOWNERS file |
| `--ref-root DIR` | The directory a v2 `$ref` may reach into (default: the manifest's own directory); see [the `$ref` load root](../reference/cli.md#the-ref-load-root) |
| `--demo` | Show demo output with sample data |

## Environment Variables

| Variable | Description |
|----------|-------------|
| `NTHLAYER_BACKSTAGE_URL` | Default Backstage catalog URL |
| `NTHLAYER_BACKSTAGE_TOKEN` | Backstage API token |
| `PAGERDUTY_API_KEY` | Default PagerDuty API token |
| `NTHLAYER_K8S_NAMESPACE` | Default Kubernetes namespace |
| `KUBECONFIG` | Kubernetes configuration file |

## Examples

### Basic Ownership Resolution

```bash
nthlayer ownership checkout-service.yaml
```

Output:
```
╭──────────────────────────────────────────────────────────────────────────────╮
│ Ownership: checkout-service                                                   │
╰──────────────────────────────────────────────────────────────────────────────╯

Primary Owner:
  Team:        payments-team
  Confidence:  0.95 (high)
  Source:      backstage

Ownership Sources:
┌─────────────────┬─────────────────┬────────────┬─────────────────────────────┐
│ Source          │ Owner           │ Confidence │ Details                     │
├─────────────────┼─────────────────┼────────────┼─────────────────────────────┤
│ Backstage       │ payments-team   │ 0.95       │ spec.owner in catalog       │
│ CODEOWNERS      │ @acme/payments  │ 0.85       │ /services/checkout/**       │
│ Kubernetes      │ team=payments   │ 0.80       │ Label on deployment         │
│ service.yaml    │ payments-team   │ 1.00       │ service.team field          │
└─────────────────┴─────────────────┴────────────┴─────────────────────────────┘

On-Call Contact:
  Name:     Jane Smith
  Email:    jane.smith@company.com
  Slack:    @jsmith
  Schedule: payments-team-primary

Escalation Path:
  1. payments-team-primary (0-15 min)
  2. payments-team-secondary (15-30 min)
  3. payments-team-manager (30+ min)
```

### JSON Output

```bash
nthlayer ownership service.yaml --format json
```

```json
{
  "service": "checkout-service",
  "primary_owner": {
    "team": "payments-team",
    "confidence": 0.95,
    "source": "backstage"
  },
  "sources": [
    {
      "source": "backstage",
      "owner": "payments-team",
      "confidence": 0.95
    }
  ],
  "on_call": {
    "name": "Jane Smith",
    "email": "jane.smith@company.com"
  }
}
```

### Demo Mode

```bash
nthlayer ownership service.yaml --demo
```

## Ownership Sources

### Backstage Catalog (0.95 confidence)

Reads `spec.owner` from Backstage catalog entities:

```yaml
# catalog-info.yaml
apiVersion: backstage.io/v1alpha1
kind: Component
metadata:
  name: checkout-service
spec:
  owner: payments-team
```

### CODEOWNERS (0.85 confidence)

Parses GitHub/GitLab CODEOWNERS file:

```
# CODEOWNERS
/services/checkout/** @acme/payments
```

### Kubernetes Labels (0.80 confidence)

Reads labels from Kubernetes resources:

```yaml
metadata:
  labels:
    team: payments
    owner: payments-team
```

### service.yaml (1.00 confidence)

Explicit declaration in the service file:

```yaml
service:
  name: checkout-service
  team: payments-team
```

## Confidence Resolution

When multiple sources provide ownership information:

1. **Unanimous** - All sources agree: highest confidence
2. **Majority** - Most sources agree: weighted average
3. **Conflict** - Sources disagree: lowest confidence, requires resolution

## Use Cases

### Incident Response

```bash
# Find who to page during an incident
nthlayer ownership failing-service.yaml --format json | jq '.on_call'
```

### Ownership Audit

```bash
# Find services with unclear ownership
nthlayer ownership service.yaml --format json | jq 'select(.primary_owner.confidence < 0.8)'
```

## See Also

- [dependencies](./deps.md) - View service dependencies (nthlayer-workers)
- [blast-radius](./blast-radius.md) - Calculate deployment impact (nthlayer-workers)
- [nthlayer identity](./identity.md) - Service identity resolution
