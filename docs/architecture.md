# Architecture

## Core Modules

- `orchestrator.py` — Facade for backward compatibility (delegates to orchestration/)
- `orchestration/` — Phased resource generation orchestration
  - `registry.py` — ResourceHandler protocol and ResourceRegistry
  - `handlers.py` — Concrete handlers (SLO, Alert, Dashboard, PagerDuty, etc.)
  - `engine.py` — ExecutionEngine for running generation loops
  - `plan_builder.py` — Preview generation plans before execution
  - `results.py` — ResultCollector for aggregating generation outcomes
- `dashboards/` — Intent-based dashboard generation with metric resolution
  - `resolver.py` — MetricResolver: translates intents to Prometheus metrics with fallback chains
  - `templates/` — Technology-specific intent templates (postgresql, redis, kafka, etc.)
  - `builder_sdk.py` — Grafana dashboard construction using grafana-foundation-sdk
- `discovery/` — Metric discovery from Prometheus
  - `client.py` — MetricDiscoveryClient: queries Prometheus for available metrics
  - `classifier.py` — Classifies metrics by technology and type
- `dependencies/` — Dependency discovery and graphing
  - `discovery.py` — DependencyDiscovery orchestrator
  - `providers/` — kubernetes, prometheus, consul, etcd, backstage providers
- `deployments/` — Deployment detection via webhooks
  - `base.py` — BaseDeploymentProvider ABC and DeploymentEvent model
  - `registry.py` — Provider registry for webhook routing
  - `providers/` — argocd, github, gitlab webhook parsers
  - `errors.py` — DeploymentProviderError exception
- `providers/` — External service integrations (grafana, prometheus, pagerduty, mimir)
- `identity/` — Service identity resolution across naming conventions
- `specs/` — Service specification models, templates and validation
  - `helpers.py` — Dependency technology mapping: `dependency_technology()`,
    `extract_dependency_technologies()`
  - `loading.py` — `load_manifest`: common's loader, with errors that name
    `--ref-root`. Import it from here, not from common
  - Manifest model and loading live in `nthlayer_common.manifest` (since 3.0.0);
    generate has no `manifest.py`, `loader.py` or `opensrm_parser.py`
  - Every format, legacy `service:` files included, loads through `load_manifest`.
    The legacy `parser.py` and its environment/template/substitution modules
    were removed in 4.0.0 (opensrm-wo62.4.6); `models.py` keeps
    `ServiceContext`/`Resource` as an internal adapter for dashboards and the
    metrics recommender (opensrm-wo62.4.20)
- `slos/` — SLO definition and validation (recording rules live in `recording_rules/`)
  - `models.py` — SLO, ErrorBudget, SLOStatus, Incident dataclasses; default target: 0.999
  - `parser.py` — OpenSLO YAML parsing
  - `collector.py` — SLOCollector: Prometheus queries for live budget data
  - `calculator.py` — ErrorBudgetCalculator
  - `gates.py` — Deployment gate enforcement (error budget thresholds)
  - `deployment.py` — DeploymentRecorder for storing deployment events
  - `correlator.py` — DeploymentCorrelator: weighted scoring for deployment-incident correlation
  - `ceiling.py` — SLO ceiling validation against upstream SLAs
- `recording_rules/` — Prometheus recording rules from the manifest
  - `manifest_builder.py` — `build_recording_rules_from_manifest`: per-kind
    SLO ratios, and `slo:error_budget_remaining:ratio` for every availability,
    latency and error_rate SLO through one writer (`_error_budget_rules`), with
    `budget_skip_reason` (from `core/slo_queries.py`) refusing unusable
    objectives and guessed latency bounds. An SLO's own good/total queries are recorded as
    `slo:sli_good:rate` / `slo:sli_total:rate` and summed into `slo:sli:ratio`
    (opensrm-zo0o); an SLO with its own queries skips its kind's canned rules
    (latency: opensrm-lkfh, keeping only the percentile records; availability
    and error_rate: opensrm-x9cl)
- `core/dashboard_uid.py` — `dashboard_uid` and `dashboard_url`: the one rule
  for a service's dashboard UID, read by the dashboard builder, the alert
  `dashboard` annotation and the Backstage `grafanaDashboard` link
  (opensrm-u9z8)
- `core/placeholders.py` — `${service}`-style placeholder substitution shared
  by the Sloth generator and the recording-rule builder
- `core/slo_queries.py` — the SLO query pieces the recording rules and the
  Sloth generator share: `has_own_queries`, `budget_skip_reason`,
  `prometheus_le`, `summed`, `or_zero` and the canned request selectors, so
  both read the same series (opensrm-g6je)
- `core/slo_kind.py` — `slo_kind`: the rule family an SLO dispatches to, shared
  by the recording rules, the Sloth generator, the dashboard builder, the
  alert pipeline, `slo show/list/collect` and the plan. None (custom,
  freshness, lag) means no budget, no alerts, no Sloth entry and no SLO
  panel (opensrm-onc6)
- `alerts/` — Alert rule generation from dependencies and SLOs
- `validation/` — Metadata and resource validation
- `generators/` — Resource generation from manifests
  - `alerts.py` — Alert rules for a manifest: dependency templates (awesome-prometheus-alerts),
    plus the manifest's own judgment-threshold and SLO not-evaluable alerts
  - `judgment_threshold_alerts.py` — Breach and NotEvaluable alerts per declared
    judgment-threshold bound that has a recording rule (opensrm-wo62.2)
  - `sloth.py` — Sloth SLO specification YAML generation. `sloth_skip_reason`
    leaves out every SLO the recording rules give no budget, with a
    `sloth_slo_skipped` warning; an SLO with neither its own queries nor an
    indicator query gets its kind's canned series (`_canned_events`); a
    converted SLO with a query that has no range to template is skipped as
    `no_window_range`, naming the query
  - `docs.py` — Service README, ADR scaffold, and API documentation generation
  - `backstage.py` — Backstage entity JSON generation for service catalog
- `domain/` — Core domain models
  - `models.py` — Pydantic models: RunStatus, TeamSource, Team, Service, Run, Finding
- `db/` — Database persistence layer
  - `models.py` — SQLAlchemy ORM models (Run, Finding, SLO, ErrorBudget, Deployment, Incident, Policy audit)
  - `repositories.py` — RunRepository: async CRUD for jobs/findings with idempotency
  - `session.py` — SQLAlchemy async engine/session factory
- `drift/` — Reliability drift detection and trend analysis
  - `analyzer.py` — DriftAnalyzer for SLO trend analysis with configurable windows
- `topology/` — Dependency graph topology export for visualization
  - `models.py` — TopologyNode, TopologyEdge, TopologyGraph, SLOContract dataclasses
  - `enrichment.py` — build_topology(): DependencyGraph → TopologyGraph with SLO contract enrichment
  - `serializers.py` — serialize_json(), serialize_mermaid(), serialize_dot()
- `policies/` — Policy DSL and deployment gate enforcement
  - `evaluator.py` — Policy evaluation engine
  - `audit.py` — Audit domain models (PolicyEvaluation, PolicyViolation, PolicyOverride)
  - `recorder.py` — PolicyAuditRecorder for audit events
  - `repository.py` — PolicyAuditRepository for audit queries
- `integrations/` — Third-party service setup clients
  - `pagerduty.py` — PagerDutyClient: service/escalation policy/team creation
- `cloudwatch.py` — AWS CloudWatch MetricsCollector (optional `[aws]` extra)
- `verification/` — Prometheus metric contract verification
  - `verifier.py` — MetricVerifier: checks declared metrics exist in Prometheus
- `api/` — FastAPI API (webhooks, policies, health, teams)
  - `main.py` — App factory; registers routers; optional Mangum/Lambda handler
  - `routes/webhooks.py` — Deployment webhook receiver
  - `routes/policies.py` — Policy audit and override API
  - `routes/health.py` — Liveness/readiness endpoints with DB/Redis checks
- `cli/formatters/` — Multi-format CLI output system
  - `models.py` — ReliabilityReport, CheckResult, OutputFormat, CheckStatus
  - `sarif.py` — SARIF 2.1.0 formatter (GitHub Code Scanning)
  - `json_fmt.py`, `junit.py`, `markdown.py` — Additional formatters
- `scripts/lint/` — Custom linters for golden principles

## Data Flow

1. Service file → ServiceOrchestrator → `load_manifest` (nthlayer-common, env overlay applied) → `detect_resource_types(manifest)` → OrchestratorContext (carries the manifest)
2. ExecutionEngine iterates over registered ResourceHandlers (SLO, Alert, Dashboard, etc.)
3. Each handler's generate() method creates resources, returns count
4. Dashboard generation: IntentTemplate.get_panel_specs() → MetricResolver.resolve() → Panel objects
5. Metric resolution: Custom overrides → Discovery → Fallback chain → Guidance
6. Resource creation: Async providers apply changes (Grafana, PagerDuty, etc.)
7. Deployment webhooks: Provider parses webhook → DeploymentEvent → DeploymentRecorder → Database
8. Drift analysis: DriftAnalyzer queries Prometheus for trend analysis → severity assessment
9. Policy evaluation: PolicyEvaluator checks conditions → PolicyAuditRecorder logs → API returns override option
10. Topology export: DependencyGraph → build_topology() → TopologyGraph → serialize_json/mermaid/dot()

## Architectural Invariants

These are hard rules — violations are bugs, not style issues.

1. Dashboard generation must use `IntentBasedTemplate` subclasses and `grafana-foundation-sdk` — no raw JSON dashboard construction
2. Metric resolution must go through the resolver (`dashboards/resolver.py`) — do not hardcode metric names in templates
3. All PromQL must use `service="$service"` label selector (not `cluster` or other labels)
4. `histogram_quantile` must include `sum by (le)` — bare `rate()` inside `histogram_quantile` is always a bug
5. Rate queries must aggregate: `sum(rate(metric{service="$service"}[5m]))`
6. Status label conventions must match service type: API (`status!~"5.."`), Worker (`status!="failed"`), Stream (`status!="error"`)
7. Error handling must use `NthLayerError` subclasses — bare `Exception` or `RuntimeError` raises are not allowed
8. CLI commands must be thin — business logic lives in modules/classes, not in click command functions
9. CLI output must go through `ux.py` helpers — no raw `print()` or `click.echo()` in command handlers. The console reads only the CLI's own style tags as markup (`_STYLE_WORDS` in `ux.py`, where a new one is added) and prints every other bracket; close a tag by name, since `[/]` is printed. A value that may hold a style name or a backslash goes through `ux.literal()`
10. External service integrations must use official SDKs (`grafana-foundation-sdk`, `pagerduty`, `boto3`) — no bespoke HTTP clients
11. Exit codes must follow convention: 0=success, 1=warning/error, 2=critical/blocked

## Service types: resolved vs authored

`nthlayer_common` owns the service-type rule — the six OpenSRM v2 values
plus the `^x-[a-z][a-z0-9-]*$` extension branch. generate does not keep its
own copy; import `resolve_service_type` / `is_valid_service_type` /
`valid_service_types_phrase` from `nthlayer_common.manifest.models` (opensrm-z3ab).

`ServiceContext` and `ReliabilityManifest` each carry **two** spellings, and
picking the wrong one is a silent bug:

| Field | Value | Use it for |
|---|---|---|
| `.type` | resolved — aliases applied (`web` → `x-web`) | internal branching, comparisons, emitted labels, serialising a manifest back to a file |
| `.authored_type` | exactly what the author wrote | `${type}` substitution into generated PromQL |

The split exists because `${type}` lands in **label matchers run against the
operator's existing Prometheus**. Rewriting `web` to `x-web` there yields a
matcher selecting zero series: the SLO reads no-data and its burn-rate
alerts never fire, while every generated artifact stays perfectly valid.
Emitted labels and migrated files take the resolved spelling; anything that
queries pre-existing data takes the authored one.

## Known Intentional Patterns

Do not flag these during review or audit:

- Demo app intentionally missing metrics (`redis_db_keys` from notification-worker, `elasticsearch_jvm_memory_*` from search-api) to demonstrate guidance panels
- Legacy template patterns that are tracked as known tech debt in Beads
- Empty catch blocks in migration code are intentional (best-effort migration)
- Lenient validation in `nthlayer validate-metadata` is by design (warns, doesn't fail)

## Release Process

Driven by `release-please` — there are no manual release steps.

- Merging conventional commits to `main` opens or updates a standing
  `chore(main): release X.Y.Z` PR; merging THAT PR tags the release and
  triggers `.github/workflows/release.yml` → PyPI (trusted publisher, no
  token).
- **`CHANGELOG.md` and the version are GENERATED. Do not hand-edit either** —
  release-please overwrites them. The version of record is
  `.release-please-manifest.json`.
- `fix:` → patch, `feat:` → minor, `feat!:` or a `BREAKING CHANGE:` footer
  → major. Merge such PRs with a MERGE COMMIT, not a squash: release-please
  reads individual commits, and a squash collapses the footer into the PR
  description where it will not be seen.
