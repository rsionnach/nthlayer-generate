<div align="center">
  <a href="https://github.com/rsionnach/nthlayer">
    <img src="presentations/public/nthlayer_dark_banner.png" alt="NthLayer" width="400">
  </a>
  <br><br>
</div>

# NthLayer

**Reliability as code. Pure compiler.**

Define reliability requirements in a manifest. Generate dashboards, alerts, SLOs, and documentation — deterministically, every time.

[![Status: Alpha](https://img.shields.io/badge/Status-Alpha-orange?style=for-the-badge)](https://github.com/rsionnach/nthlayer)
[![PyPI](https://img.shields.io/pypi/v/nthlayer?style=for-the-badge&logo=pypi&logoColor=white)](https://pypi.org/project/nthlayer/)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue?style=for-the-badge)](LICENSE)
[![Alert Rules](https://img.shields.io/badge/Alert_Rules-574-red?style=for-the-badge&logo=prometheus&logoColor=white)](https://github.com/samber/awesome-prometheus-alerts)

## TL;DR

```bash
pip install nthlayer
nthlayer init
nthlayer apply service.yaml
```

---

## ⚠️ The Problem

Reliability decisions happen too late. Teams set SLOs in isolation, deploy without checking error budgets, and discover missing metrics during incidents. Dashboards are inconsistent. Alerts are copy-pasted. Nobody validates whether a 99.99% target is even achievable given dependencies.

## 💡 The Solution

NthLayer is a **pure compiler** for reliability infrastructure. Write a manifest, get artifacts:

```
service.yaml → validate → apply
                  │          │
                  │          └── Grafana dashboards, Prometheus alerts,
                  │              recording rules, SLOs, PagerDuty config,
                  │              Backstage entities, service docs
                  │
                  └── SLO feasible? Dependencies support it? Metrics exist?
                      Policies pass? Ceiling valid?
```

NthLayer generates. The [nthlayer-workers](https://github.com/rsionnach/nthlayer-workers) runtime (Tier 2) enforces, observes, and responds at runtime, with state held in [nthlayer-core](https://github.com/rsionnach/nthlayer-core) (Tier 1) and operator interaction via [nthlayer-bench](https://github.com/rsionnach/nthlayer-bench) (Tier 3).

---

## ⚡ Core Features

### Artifact Generation

Generate dashboards, alerts, and SLOs from a single spec.

```bash
$ nthlayer apply service.yaml

Generated:
  → dashboard.json (Grafana)
  → alerts.yaml (Prometheus)
  → recording-rules.yaml (Prometheus)
  → slos.yaml (OpenSLO)
  → backstage.json (Backstage entity)
```

### Dependency-Aware SLO Validation

Your SLO ceiling is your weakest dependency chain. NthLayer calculates it.

```bash
$ nthlayer validate-slo payment-api

Target: 99.99% availability
Dependencies:
  → postgresql (99.95%)
  → redis (99.99%)
  → user-service (99.9%)

Serial availability: 99.84%
✗ INFEASIBLE: Target exceeds dependency ceiling by 0.15%

Recommendation: Reduce target to 99.8% or improve user-service SLO
```

### Metric Recommendations

Enforce OpenTelemetry conventions. Know what's missing before production.

```bash
$ nthlayer recommend-metrics payment-api

Required (SLO-critical):
  ✓ http.server.request.duration    FOUND
  ✗ http.server.active_requests     MISSING

Run with --show-code for instrumentation examples.
```

### Monte Carlo SLO Simulation

Model failure scenarios before they happen.

```bash
$ nthlayer simulate service.yaml --runs 10000

Monte Carlo Simulation (10,000 runs)
  SLO: availability ≥ 99.9%
  Result: 94.2% of scenarios meet target
  P50 availability: 99.95%
  P99 availability: 99.82%
  Risk: 5.8% chance of SLO breach in 30d window
```

### Topology Export

Export dependency graphs for correlation engines.

```bash
$ nthlayer topology export service.yaml --format json
$ nthlayer topology export service.yaml --format mermaid
$ nthlayer topology export service.yaml --format dot
```

### Policy Validation

Enforce organizational standards at build time.

```bash
$ nthlayer validate service.yaml --policies policies.yaml

✓ required_fields: ownership.runbook present
✗ tier_constraint: critical services require deployment gates
✓ dependency_rule: all critical deps have SLOs
```

---

## ⚠️ Upgrading: a good/total SLO panel now reads 0-100

The dashboard panel of an SLO that gives a good and a total query used to plot a
fraction, 0.99, beside its target of 99%. It now plots 99, with a percent sign, as
the other SLO panels do (opensrm-v5t1). **If you copied its query into a Grafana
alert or set a threshold on the panel, multiply your limit by 100.** The recording
rules, and the alerts generate writes, are unchanged.

Every panel also shows its unit now, and gauges run from 0 to 100.

## ⚠️ Upgrading: alerts on a restart or a single event now fire

About 20 template alerts have a condition that lasts a minute or less, such as
`PostgresqlRestarted`, `MysqlRestarted` and `RedisReplicationBroken`. generate
used to raise their `for: 0m` to `1m`, so they missed a restart, a single event or
a short burst. They now keep `0m` (opensrm-ktdq): **expect alerts you have not
seen before**, several of them `critical`. Every other `for: 0m` is still raised to
`1m`, so that one bad scrape cannot page.

Two settings can still hide these alerts, because they last a minute at most:

- **Scrape and evaluation intervals**: most of them look back one minute, which
  needs two scrapes. Use 30 seconds or less; Prometheus's default is one minute.
  `CassandraHintsCount` and `CassandraStorageExceptions(criteo)` count several
  changes in that minute, so they need 10 and 20 seconds.
- **Alertmanager's grouping**: an alert that is over before its group is next
  sent is never sent. In your Alertmanager configuration, give these alerts a
  route with a `group_wait` of `10s` and `instance` in `group_by`, so that you hear
  of each instance that restarts. They are the ones that still have a `for` of `0m`
  or `0s` in the generated `alerts.yaml`. If the same alert fires again for the same
  instance before the next `group_interval`, it is not notified separately.

  Only a legacy flat manifest with a PagerDuty `integration_key` gets an
  `alertmanager.yaml` from `nthlayer apply`, and that file now has this route
  (opensrm-um1ie): run `apply` again and reload Alertmanager.

## ⚠️ Upgrading: the alert templates follow upstream again

The templates are now copies of the current
[awesome-prometheus-alerts](https://github.com/samber/awesome-prometheus-alerts)
files, with a few corrections ([ATTRIBUTION.md](ATTRIBUTION.md) lists them).
**Expect more alerts** (PostgreSQL 15 to 26, Redis 12 to 18, Kubernetes 36 to 46),
and new thresholds, durations or severities on some you have: Kafka consumer lag
warns above 10,000 messages, where it was critical above 50. Memcached and
ZooKeeper are new (opensrm-yaos).

**48 alert names are gone.** Update any Alertmanager route, silence or runbook
page that uses one:

| Technology | Old name | New name |
|---|---|---|
| Cassandra | `CassandraBadHacker` | `CassandraAuthenticationFailures` |
| Cassandra | `CassandraClientRequestReadFailure`, `CassandraClientRequestUnavailableRead`, `CassandraClientRequestUnavailableWrite`, `CassandraClientRequestWriteFailure`, `CassandraCommitlogPendingTasks`, `CassandraCompactionExecutorBlockedTasks`, `CassandraConnectionTimeoutsTotal`, `CassandraFlushWriterBlockedTasks`, `CassandraStorageExceptions`, `CassandraTombstoneDump` | The same, ending in `(criteo)` |
| Ceph | `CephOsdLowSpace` | `CephOsdNearFull`, `CephOsdFull` |
| Ceph | `CephState` | `CephHealthWarning`, `CephHealthError` |
| Cortex | `CortexNotificationAreBeingDropped` | `CortexNotificationsAreBeingDropped` |
| Cortex | `CortexNotificationError` | `CortexNotificationErrors` |
| etcd | `EtcdHighNumberOfFailedGrpcRequests`, `EtcdHighNumberOfFailedHttpRequests` | The same, ending in `Warning` and `Critical` |
| HAProxy | `HaproxyBackendConnectionErrors`, `HaproxyFrontendSecurityBlockedRequests`, `HaproxyHighHttp4xxErrorRateBackend`, `HaproxyHighHttp4xxErrorRateServer`, `HaproxyHighHttp5xxErrorRateBackend`, `HaproxyHighHttp5xxErrorRateServer`, `HaproxyHttpSlowingDown`, `HaproxyPendingRequests`, `HaproxyRetryHigh`, `HaproxyServerConnectionErrors`, `HaproxyServerHealthcheckFailure`, `HaproxyServerResponseErrors` | The same, ending in `(v1)` |
| Istio | `IstioPilotHighTotalRequestRate` | `IstioPilotHighPushErrorRate` |
| Kafka | `KafkaConsumersGroup` | `KafkaConsumerGroupLag` |
| MongoDB | `MongodbCursorsTimeouts`, `MongodbNumberCursorsOpen`, `MongodbReplicationLag`, `MongodbTooManyConnections` | The same, ending in `(percona)` |
| ClickHouse | `ClickhouseHighNetworkTraffic` | None |
| CouchDB | `CouchdbProcessRestarted` | None |
| Host | `HostUnusualDiskReadRate` | None |
| NATS | `NatsFrequentAuthenticationTimeouts`, `NatsHighConnectionCount`, `NatsHighSubscriptionsCount`, `NatsJetstreamConsumersExceeded`, `NatsMaxPayloadSizeExceeded`, `NatsMaxPingOperationsExceeded`, `NatsWriteDeadlineExceeded` | None |
| PostgreSQL | `PostgresqlHighRateDeadlock`, `PostgresqlHighRateStatementTimeout` | None |
| Vault | `VaultTooManyPendingTokens` | None |

A runbook link now percent-encodes the alert name, which matters for names with
brackets: `HaproxyRetryHigh(v1)` links to `.../HaproxyRetryHigh%28v1%29`.

## ⚠️ Upgrading: a v2 judgment ratio's `target` label is the declared ceiling

`ai_gate:reversal_rate:ratio` and `ai_gate:high_confidence_failure:ratio`
carry a `target` label. For an OpenSRM v2 manifest it was the SLI floor as a
percent, the complement of what the manifest declares:
`maximum_reversal_rate: 0.05` gave `target="95.0"`. It is now the declared
ceiling, in the same unit as the ratio the record holds: `target="0.05"`
(opensrm-s7y3).

`ai_gate:outcomes:ratio` (new, opensrm-90xp) holds the INCORRECT outcome rate:
incorrect over correct-or-incorrect `nthlayer_outcomes_total`, so pending and
`indeterminate` outcomes are in neither count. Its `target` is likewise the
ceiling on that rate, one minus the declared floor:
`desired_outcome_rate: 0.9` gives `target="0.1"`. An outcomes SLO that declares
its own indicator query (srm/v1) is measured by that query and gets no
`ai_gate:outcomes:ratio`. Every other outcomes SLO also gains a NotEvaluable
alert on the record, which fires while the window holds no `correct` or
`incorrect` outcome (`nthlayer_outcomes_total` not yet emitted, or only
`indeterminate` ones).

**A query or alert that selects on the old value no longer matches**: change
`target="95.0"` to `target="0.05"`, or stop selecting on `target`. Nothing in
NthLayer reads this label. srm/v1 manifests are unchanged: their label is still
the target as written.

## ⚠️ Upgrading to 5.0.0: judgment rules read the `nthlayer_*` series

The AI-gate recording rules now read the Prometheus series OpenSRM's
Telemetry Addendum (A1 §4.5) names, the same ones nthlayer-workers reads.
There is no fallback: **export the new names**, or these rules read no data
and their `SLONotEvaluable` alerts fire (opensrm-wo62.3.1).

| Quantity | Rules read before | Rules read now |
|---|---|---|
| Decisions | `ai_gate_decisions_total` | `nthlayer_decisions_total` |
| Reversals | `ai_gate_decisions_total{reversed="true"}` | `nthlayer_reversals_total`, a counter of its own |
| Decision confidence | `ai_gate_confidence_score` | `nthlayer_decision_confidence` |
| Expected calibration error | `ai_gate_calibration_error` | `nthlayer_calibration_ece` |
| Brier score | `ai_gate_calibration_brier` | `nthlayer_calibration_brier` |
| Feedback latency | `ai_gate_feedback_latency_seconds` | `nthlayer_feedback_latency_seconds` |

Labels are unchanged, and every series carries `service`. Because reversals
are now counted separately from decisions, `ai_gate:reversal_rate:ratio` can
exceed 1 in a window where reversals of earlier decisions outnumber new
decisions (nthlayer-workers computes it the same way). Two things do NOT
change:

- **Recording-rule output names** (`ai_gate:...`, `service:ai_gate_...`) stay
  as they are, so dashboards and alerts that read them keep working.
- **`high_confidence_failure`** still reads `ai_gate_decisions_total` with its
  `confidence_bucket` and `outcome` labels. A1 redefines it over outcomes, which
  is a later change; keep exporting that series while you use it.

The calibration and feedback-latency names come from `nthlayer-common`
5.15.0's `THRESHOLD_SERIES`.

## ⚠️ Upgrading: `validate --registry-dir` reports a registry manifest that does not load

A manifest in the registry directory that failed to load used to be left out
of the registry without a word, so the contract checks against that service
did not run. `validate` now prints one warning for each such file, naming
the file and the load error:

```
Registry file services/postgresql.yaml did not load, so its contracts were not checked: ...
```

**A `validate --strict --registry-dir` run that passed may now fail**, because
`--strict` treats every warning as an error. The file it names was already
broken; fix it, or move it out of the registry directory. Without `--strict`
the exit code does not change. A quoted availability
(`availability: "0.9995"`) in a v2 manifest is the usual cause: it has been
refused at load since nthlayer-common 5.12.4.

Also fixed: square brackets in a path or a value (`services/team[prod]/`,
`"[/bold]"`) were read as console styling by `validate`, which dropped them
from the message or stopped with a traceback.

## ⚠️ Upgrading: a ratio with no traffic is absent, and an alert says so

Every ratio `generate-recording-rules` writes used to divide two counts with
no guard. A service that was scraped and served nothing recorded `NaN`; a
service whose scrape target was gone recorded nothing. Both are silent to
alerts. Now there is one behaviour, written in the expression: the
denominator is filtered with `> 0`, so **a ratio with nothing to divide by
has no sample**.

| Series | No traffic, before | No traffic, now |
|---|---|---|
| `slo:availability:ratio`, `slo:latency:ratio`, `slo:error_rate:ratio`, `slo:sli:ratio` | `NaN` or absent | absent |
| `slo:error_budget_remaining:ratio` | `NaN` or absent | absent |
| `ai_gate:reversal_rate:ratio`, `ai_gate:high_confidence_failure:ratio` | `NaN` or absent | absent |
| `ai_gate:feedback_latency:bucket`, `ai_gate:feedback_latency:p50/p90_within_bound_30d` | `NaN` or absent | absent |
| `service:http_errors:rate5m` | `NaN` or absent | absent |

Check anything of your own that reads these: a panel that drew `NaN` now
draws a gap, and an expression such as `ratio != ratio` no longer matches.

**Values that change under traffic.**

- A count with no series is zero when there is traffic. The success, fast,
  failed, reversed and high-confidence-failure counts are recorded as
  `(count or (0 * total))`. `service:http_errors:rate5m` was absent while a
  service had never returned a 5xx; it is now `0`. A service that returns
  only 5xx now records availability `0` instead of nothing.
- `slo:throughput:compliance` is `1` at or above the minimum and `0` below
  it. It used to record the rate itself when compliant (`120`, not `1`), and
  `0` when the rate was missing. With no rate it now has no sample.

**New alert.** `generate-alerts` writes one `SLONotEvaluable` alert per SLO
with a recorded value (`info`, `for: 1h`, every tier), which fires when the
SLO's series is absent (or NaN). See `docs-site/commands/generate-alerts.md`.

- **Load the new recording rules with the new alerts, not after them.** The
  alert reads the recorded series. Against the old rules every latency SLO
  without its own queries fires within the hour, because the old
  `slo:latency:ratio` was always absent.
- **`generate-alerts` exits 0 for a manifest with SLOs and no dependencies**,
  and writes an alerts file. It used to exit 1 and write nothing. A pipeline
  step that relied on that status needs changing.
- **A service that is meant to go quiet** for longer than its SLO window
  will fire the alert. Route or silence `SLONotEvaluable` for it.

**Removed.** `ServiceTypeTemplate.slo_formulas` (in
`nthlayer_generate.metrics`) is gone. Nothing read it.

## ⚠️ Upgrading: canned latency SLOs get a ratio and a budget for the first time

`slo:latency:ratio` divided `slo:latency_requests_fast:<window>` by
`slo:latency_requests_total:<window>`. The fast count carries a `threshold`
label and the total does not, so the two never paired and the ratio was
absent whatever the traffic. No latency SLO without its own queries has
produced a ratio or an error budget until now.

The ratio now divides `on(service, slo)`. When you load the new rules,
`slo:latency:ratio` and the latency `slo:error_budget_remaining:ratio`
appear for the first time, and anything that reads them (burn-rate alerts,
`nthlayer-workers`' measure and observe) starts evaluating those SLOs. Check
each latency objective and `threshold_ms` before you deploy: an SLO that was
silently unevaluated may turn out to be in breach.

`slo:latency_requests_fast:<window>` keeps its `threshold` label, and
`slo:latency:ratio` keeps the labels it was declared with (`service`, `slo`,
`objective`).

## ⚠️ Upgrading: an error budget for every request-ratio SLO

`generate-recording-rules` (and `apply`) used to write
`slo:error_budget_remaining:ratio` for availability SLOs only. It now writes
one for every **availability, latency and error_rate** SLO, labelled
`{service, slo, objective}` as `nthlayer-common`'s series contract defines it.
Throughput, freshness, lag and custom SLOs still get no budget: they are not
good/total ratios (opensrm-vcxm tracks time-slice budgets for them).

**New series.** An SLO that declares its own good/total (or bad/total)
queries, through an OpenSLO `ratioMetric` or a legacy `indicators[]`
`success_ratio`, has them recorded as written and summed over the SLO's
window:

| Series | Labels | Value |
|---|---|---|
| `slo:sli_good:rate` | `service`, `slo` | the SLO's good query |
| `slo:sli_total:rate` | `service`, `slo` | the SLO's total query |
| `slo:sli:ratio` | `service`, `slo`, `objective` | `sum_over_time(good[window]) / sum_over_time(total[window])` |

Latency budgets come from `slo:latency:ratio`, and error_rate budgets from
`1 - slo:error_rate:ratio`. A latency SLO with its own queries gets neither
`slo:latency:ratio` nor `slo:latency_requests_fast`/`_total:30d`: its budget
reads `slo:sli:ratio`, and only the p50/p95/p99 percentile records are kept
(opensrm-lkfh). Availability and error_rate SLOs with their own queries
likewise get none of their canned series: no `slo:availability:ratio`,
`slo:requests_total`/`_success:<window>`, `slo:error_rate:ratio` or
`slo:error_requests_total`/`_failed:<window>` (opensrm-x9cl). Those counted
`http_requests_total{service}`, not the SLO's own metric; a panel or alert
you wrote against them for such an SLO should read `slo:sli:ratio` instead.

**Budget values change for SLOs with their own queries.** Their budget is now
computed from `slo:sli:ratio`, not from the canned `http_requests_total`
ratio. In the bundled examples that is the availability SLO of
`examples/services/analytics-stream.yaml`, `checkout-service.yaml`,
`identity-service.yaml` and `notification-worker.yaml`.

**There is no backfill.** `slo:sli:ratio` sums recorded series, so for the
first SLO window after you deploy the new rules it covers only the time since
deployment, and a new budget can read well away from its eventual value. Wait
one window before acting on it, or backfill with
`promtool tsdb create-blocks-from rules`.

**Some budgets are skipped on purpose.** Writing no budget is safer than
writing a wrong one, because readers treat a missing series as no data. The
ratio rules are still written. A budget is skipped when:

- the objective is not a success percentage in `[50, 100)`. This catches
  srm/v1 error_rate targets, which are maximum error rates (opensrm-t13c);
- a latency SLO has no `threshold_ms` and no queries of its own, so its bound
  would be guessed: srm/v1 keeps the bound in `target` (opensrm-t13c), a v2
  SLO declares it only in the `opensrm.nthlayer.io/latency-threshold`
  annotation (OPENSRM-CORE-v2 §4.2.1, opensrm-8jpp), and a legacy SLO need
  not declare one. A v2 latency SLO that carries the annotation gets its
  budget, at the declared bound, from nthlayer-common 5.23.0 on.

Skips are logged at info level as `error budget skipped`, with a `reason`.
Run `generate-recording-rules`, `plan` or `apply` with `-v` to see them (they
were logged at debug before opensrm-5ojq).

## ⚠️ Upgrading to 4.0.0: the legacy `parse_service_file` API is removed

Since 3.5.0 every command, legacy `service:` files included, loads manifests
through `nthlayer_common.manifest.load_manifest`. 4.0.0 deletes the legacy
loader and the builders that took its `(ServiceContext, resources)` output.
**The CLI is unchanged**: legacy, srm/v1 and v2 files plan, apply, validate
and generate exactly as in 3.5.0.

**Breaking, for code that imports generate.** Earlier release notes said
`parse_service_file()` "remains available for direct import"; it does not
from 4.0.0.

| Removed | Use instead |
|---|---|
| `specs.parse_service_file`, and the `specs` re-exports of `ServiceContext` and `Resource` | `nthlayer_common.manifest.load_manifest(path, environment=...)` |
| modules `specs.parser`, `specs.environments`, `specs.environment_merger`, `specs.variable_substitution`, `specs.template` | `load_manifest` applies environment overlays, `${var}` substitution and templates |
| `generators.generate_sloth_spec`, `generators.sloth.convert_to_sloth_slo` | `generators.generate_sloth_from_manifest` |
| `generators.alerts.generate_alerts_for_service`, `extract_dependencies` | `generators.generate_alerts_from_manifest`; `specs.helpers.extract_dependency_technologies` |
| `specs.helpers.infer_technology_from_name`, `TECH_KEYWORDS` | `specs.helpers.dependency_technology` (no name inference for databases) |
| `recording_rules.build_recording_rules` and module `recording_rules.builder` | `recording_rules.build_recording_rules_from_manifest` |
| `loki.generator.generate_loki_alerts_for_service_file`, `extract_dependencies_from_resources` | `loki.generator.generate_loki_alerts_from_manifest` |
| `dashboards.builder_sdk.build_dashboard`, `dashboards.sdk_adapter.create_service_dashboard` | `dashboards.manifest_builder.build_dashboard_from_manifest` |
| `dashboards.validator.extract_technologies`, `extract_custom_overrides` | none (they served only the removed dashboard-validate command) |
| `orchestrator.ResourceDetector` | `orchestrator.detect_resource_types(manifest)` |
| `cli.validate_dashboard_command`, `cli.list_intents_command`; modules `cli.dashboard_validate`, `cli.dependencies`, `slos.dependencies` | none: neither command was ever registered with the `nthlayer` CLI |

```python
# 3.x
from nthlayer_generate.specs import parse_service_file
context, resources = parse_service_file("service.yaml", environment="prod")

# 4.0.0
from nthlayer_common.manifest import load_manifest
manifest = load_manifest("service.yaml", environment="prod")
```

## ⚠️ Upgrading to 3.0.0: manifests load through `nthlayer-common`

generate no longer carries its own manifest model. It reads manifests through
[`nthlayer_common.manifest`](https://github.com/rsionnach/nthlayer-common), the
same model the rest of the ecosystem uses, so **OpenSRM v2 manifests are
accepted** alongside `srm/v1`.

**Breaking, for code that imports generate:**

- `nthlayer_generate.specs` no longer exports `load_manifest`,
  `ReliabilityManifest`, `SLODefinition` or `ManifestLoadError`, and the
  modules `specs.manifest`, `specs.loader` and `specs.opensrm_parser` are
  removed. Import them from `nthlayer_common.manifest`.
- Every `*_from_manifest` function takes `nthlayer_common`'s
  `ReliabilityManifest`.
- `ContractRegistry.get_contract` is replaced by `get_contracts` /
  `promised_availability`.

**Behaviour changes in manifests:**

- srm/v1 SLOs declare PromQL under `indicator.query`. A top-level `query:` is
  not read (opensrm-0i5h).
- Legacy `service.pagerduty` is no longer mapped to ownership. Declare a
  `kind: PagerDuty` resource instead (OpenSRM spec section 3).
- `calibration` and `feedback_latency` are judgment thresholds. Recording-rule
  names are unchanged; the rules are emitted only when
  `maximum_expected_calibration_error` (calibration) or `maximum_p50`
  (feedback latency) is declared.

**`migrate` / `validate`:**

- `migrate` treats srm/v1 and v2 files as already migrated; it never
  downgrades a v2 manifest.
- `migrate` prints `Not carried into srm/v1: ...` warnings for anything srm/v1
  cannot express, and still exits 0 (see bead opensrm-us97).
- `migrate` writes a legacy latency SLO's bound as the srm/v1 target
  (`target: <threshold_ms>`, `unit: ms`) and lists its objective in a
  `Not carried` warning; a latency SLO that loaded with no bound is not
  written. See the "Latency SLOs" section of `docs-site/commands/migrate.md`
  (opensrm-wo62.4.9).
- Legacy-format ai-gate manifests need `nthlayer-common>=5.5.0` for their
  judgment SLOs and thresholds; generate 3.0.0 requires it.
- `validate` does not run contract checks on legacy files.
- `ContractRegistry` exposes `get_contracts(service) -> list[ReliabilityContract]`
  and `promised_availability(service) -> float | None` (the minimum over the
  contracts that declare one):

  ```python
  contracts = registry.get_contracts("checkout")
  promised = registry.promised_availability("checkout")  # e.g. 99.9, or None
  ```

## ⚠️ Upgrading: `type: web` becomes `x-web`

If any `service.yaml` declares `type: web`, read this before upgrading.

OpenSRM v2 defines six service types — `api`, `worker`, `stream`,
`ai-gate`, `batch`, `database` — plus a reserved `x-` prefix for
implementation-specific ones. `web` was an NthLayer addition predating that
mechanism, so it is now the extension type **`x-web`**.

**Your file keeps working.** `web` is accepted as an alias and resolves
automatically; you do not have to edit anything.

**What changes is the output.** Generated artifacts now carry `x-web`:

- Backstage entity JSON, and the plugin's `ServiceContext['type']`
- the `type` label on generated Sloth rules
- manifests rewritten by `nthlayer migrate`

So **anything downstream keying on `type="web"`** — a Grafana variable, a
dashboard filter, a Backstage query, a policy rule — needs updating to
`x-web`. Nothing will error; those consumers will simply stop matching.

**One thing deliberately does not change**: `${type}` in your own PromQL
still substitutes the spelling you wrote. It is a matcher against the
metrics you already have, so rewriting it would silently select zero series.
If you author `type: web` and query `svc_type="${type}"`, you still get
`svc_type="web"`.

To move fully over, change `type: web` to `type: x-web` in your
`service.yaml` and update any downstream consumer at the same time.

## 🚀 Quick Start

```bash
# Install
pip install nthlayer

# Create a service spec
nthlayer init

# Validate and generate
nthlayer apply service.yaml
```

### Minimal `service.yaml`

```yaml
name: payment-api
tier: critical
type: api
team: payments

dependencies:
  - postgresql
  - redis
```

NthLayer also supports the [OpenSRM format](https://rsionnach.github.io/nthlayer/concepts/opensrm/) (`apiVersion: srm/v1`) for contracts, deployment gates, and more. See [full spec reference](https://rsionnach.github.io/nthlayer/reference/service-yaml/) for all options.

---

## 🔄 CI/CD Integration

```yaml
# GitHub Actions
- name: Validate reliability
  run: |
    nthlayer validate service.yaml
    nthlayer validate-slo service.yaml
    nthlayer apply service.yaml --output-dir generated/
```

For runtime enforcement (deployment gates, drift detection, error budget checks), use [`nthlayer-workers`](https://github.com/rsionnach/nthlayer-workers) — the runtime tier:

```yaml
- name: Gate deployment
  run: |
    nthlayer-workers gate --service payment-api
```

The runtime tier reads SLOs and dependency declarations from the same OpenSRM manifests this generator consumes. Verdicts and assessments flow through [`nthlayer-core`](https://github.com/rsionnach/nthlayer-core)'s HTTP API.

Works with: **GitHub Actions**, **GitLab CI**, **ArgoCD**, **Tekton**, **Jenkins**

---

## 🎯 How It's Different

| Traditional Approach | NthLayer |
|---------------------|----------|
| Set SLOs in isolation | Validate against dependency chains |
| Manual dashboard creation | Generate from spec |
| Copy-paste alerts | 574 alert rules, auto-selected |
| Discover missing metrics in incidents | Enforce before deployment |
| "Is this ready?" = opinion | "Is this ready?" = deterministic check |

---

## 📚 Documentation

**[Full Documentation](https://rsionnach.github.io/nthlayer/)** - Comprehensive guides and reference.

[![Ask DeepWiki](https://deepwiki.com/badge.svg)](https://deepwiki.com/rsionnach/nthlayer)

| Guide | Description |
|-------|-------------|
| [Quick Start](https://rsionnach.github.io/nthlayer/getting-started/quick-start/) | Get running in 5 minutes |
| [Dependency Discovery](https://github.com/rsionnach/nthlayer-generate/blob/main/docs-site/commands/deps.md) | Automatic dependency mapping |
| [CI/CD Integration](https://rsionnach.github.io/nthlayer/integrations/cicd/) | Pipeline setup |
| [CLI Reference](https://rsionnach.github.io/nthlayer/reference/cli/) | All commands |

---

## 🗺️ Roadmap

### Generate (this repo)
- [x] Artifact generation (dashboards, alerts, SLOs, recording rules, Loki alerts)
- [x] Dependency-aware SLO validation
- [x] Metric recommendations (OpenTelemetry conventions)
- [x] Monte Carlo SLO simulation
- [x] Policy validation (build-time)
- [x] Topology export (JSON, Mermaid, DOT)
- [x] OpenSRM manifest format (`srm/v1`)
- [x] Identity resolution & ownership
- [x] Backstage entity generation
- [x] Service documentation generation
- [x] CI/CD GitHub Action
- [ ] Agentic inference (`nthlayer infer`)
- [ ] MCP server integration
- [ ] Backstage plugin

### Runtime tier ([nthlayer-workers](https://github.com/rsionnach/nthlayer-workers))

What was previously the standalone `nthlayer-observe` repo plus four agentic components is now consolidated into a single Tier-2 worker process with five modules:

- [x] **observe** — SLO collection, drift detection, dependency/topology discovery, deploy gate
- [x] **measure** — judgment SLO evaluation, governance ratchet, autonomy-level reduction
- [x] **correlate** — session-window event correlation, topology drift, contract divergence
- [x] **respond** — incident response coordinator (situation-shaped triggers, capture-at-write-time escalation)
- [x] **learn** — outcome resolution, calibration signals, retrospective generation

Backed by [nthlayer-core](https://github.com/rsionnach/nthlayer-core) (Tier 1: HTTP API, verdict store, case management, manifest catalogue) and operated via [nthlayer-bench](https://github.com/rsionnach/nthlayer-bench) (Tier 3: Textual TUI for SREs).

---

## Agentic Inference (Planned)

`nthlayer infer` will use a model to analyse a codebase and propose an OpenSRM manifest for it. The model examines the code, identifies services, infers appropriate SLO targets, and generates a draft `service.reliability.yaml` that NthLayer then validates and generates artifacts from.

This follows the **Zero Framework Cognition** boundary applied across the OpenSRM ecosystem: the model provides judgment (what SLOs does this service need?), and NthLayer provides transport (validate the manifest, generate the monitoring artifacts). Clean boundary between reasoning and deterministic transformation. Architectural context: [opensrm/docs/superpowers/](https://github.com/rsionnach/opensrm/tree/main/docs/superpowers).

---

## OpenSRM Ecosystem

NthLayer is one piece of a six-repo ecosystem. The architecture has three runtime tiers; this repo (`nthlayer-generate`) sits outside the runtime tiers as a build-time compiler, feeding manifests forward.

```
                  ┌──────────────────────────┐
                  │      OpenSRM Manifest    │
                  │  (the shared contract)   │
                  └────────────┬─────────────┘
                               │
              ┌────────────────┴────────────────┐
              ▼                                 ▼
    ┌──────────────────┐               ┌─────────────────┐
    │ nthlayer-generate│               │ nthlayer-core   │
    │  (build-time)    │               │  (Tier 1)       │
    │                  │               │ HTTP API ·      │
    │ specs → Grafana, │               │ verdict store · │
    │ Prometheus, SLOs,│               │ case mgmt ·     │
    │ Backstage, docs  │               │ manifests       │
    └────────┬─────────┘               └────────▲────────┘
             │                                  │ HTTP only
             │ deployed                ┌────────┴──────────────┐
             ▼                         │                       │
    ┌──────────────────┐      ┌────────┴────────┐    ┌─────────┴────────┐
    │  Live infra      │      │ nthlayer-workers│    │ nthlayer-bench   │
    │  (Prometheus,    │ obs  │   (Tier 2)      │    │   (Tier 3)       │
    │   Grafana, etc.) │ ─────│                 │    │ Textual TUI for  │
    └──────────────────┘      │ observe·measure │    │ SREs: situation  │
                              │ correlate·respond│    │ board, case      │
                              │ ·learn          │    │ bench, approvals │
                              └─────────────────┘    └──────────────────┘

    Learning loop:
    workers.learn retrospectives → manifest updates → nthlayer-generate
    regenerates → workers refine thresholds → operators ratify in bench
```

**How nthlayer-generate fits in:**

- Reads OpenSRM manifests and emits the monitoring infrastructure (Prometheus rules, Grafana dashboards, recording rules, Backstage entities, service docs) that the runtime tier and live observability stack rely on
- Pure compiler — deterministic, stateless, no LLM, no runtime side effects
- Verdicts and assessments produced by `nthlayer-workers` modules emit OTel side-effects (`gen_ai.decision.*`, `gen_ai.override.*`) that flow into Prometheus; this generator can be configured to produce dashboards for those metrics alongside service dashboards
- Exports service topology that `workers.correlate` uses for topology-aware signal correlation
- Post-incident retrospectives produced by `workers.learn` feed back into manifest updates that regenerate via this compiler — closing the loop

Each component works alone. Someone who just needs reliability-as-code adopts `nthlayer-generate` without needing the rest of the ecosystem.

| Repo | Role |
|---|---|
| [`opensrm`](https://github.com/rsionnach/opensrm) | The OpenSRM specification — the manifest format and language for declaring reliability |
| [`nthlayer`](https://github.com/rsionnach/nthlayer) | Project front door — documentation hub, GitHub Action delegating to this repo, docs site |
| [`nthlayer-common`](https://github.com/rsionnach/nthlayer-common) | Shared library: verdict model, manifest parser, LLM wrapper, error hierarchy, CoreAPIClient |
| [`nthlayer-generate`](https://github.com/rsionnach/nthlayer-generate) | The deterministic compiler (this repo) — specs to artefacts |
| [`nthlayer-core`](https://github.com/rsionnach/nthlayer-core) | **Tier 1** — HTTP API server, verdict store, case management, manifest catalogue (`pip install nthlayer`) |
| [`nthlayer-workers`](https://github.com/rsionnach/nthlayer-workers) | **Tier 2** — five worker modules: observe, measure, correlate, respond, learn |
| [`nthlayer-bench`](https://github.com/rsionnach/nthlayer-bench) | **Tier 3** — Textual TUI for SREs |

---

## 🤝 Contributing

```bash
# Install uv (https://docs.astral.sh/uv/)
curl -LsSf https://astral.sh/uv/install.sh | sh

git clone https://github.com/rsionnach/nthlayer-generate.git
cd nthlayer-generate
make setup    # Install deps, start services
make promtool # Install the pinned promtool the rule tests need
make test     # Run tests
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for details.

---

## 📄 License

Apache 2.0. See [LICENSE](LICENSE).

---

## 🙏 Acknowledgments

Built on [grafana-foundation-sdk](https://github.com/grafana/grafana-foundation-sdk), [awesome-prometheus-alerts](https://github.com/samber/awesome-prometheus-alerts), [pint](https://github.com/cloudflare/pint), and [OpenSLO](https://github.com/openslo/openslo). Inspired by [Sloth](https://github.com/slok/sloth) and [autograf](https://github.com/FUSAKLA/autograf).
