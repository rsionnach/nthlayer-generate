"""
Alert pipeline orchestration.

Resolves effective alert rules, calculates error budgets, and evaluates
rules via AlertEvaluator. Entry points: ``evaluate_service`` / ``evaluate_portfolio``.

Note: ExplanationEngine and AlertNotifier were removed in Phase 1.
Explanation generation and notification dispatch are now owned by nthlayer-respond.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import structlog
from nthlayer_common.manifest import ReliabilityManifest, SLODefinition

from nthlayer_generate.core.slo_kind import slo_kind
from nthlayer_generate.slos.alerts import (
    AlertEvaluator,
    AlertEvent,
    AlertRule,
    AlertSeverity,
    AlertType,
)
from nthlayer_generate.slos.models import SLO, ErrorBudget, TimeWindow
from nthlayer_generate.specs.alerting import (
    AlertingConfig,
    SpecAlertRule,
    manifest_alerting,
    resolve_effective_rules,
)

logger = structlog.get_logger()


@dataclass
class PipelineResult:
    """Result of a single service alert evaluation."""

    service: str
    budgets_evaluated: int = 0
    rules_evaluated: int = 0
    alerts_triggered: int = 0
    notifications_sent: int = 0
    explanations: list[Any] = field(default_factory=list)
    events: list[AlertEvent] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    budgets: list[ErrorBudget] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "service": self.service,
            "budgets_evaluated": self.budgets_evaluated,
            "rules_evaluated": self.rules_evaluated,
            "alerts_triggered": self.alerts_triggered,
            "notifications_sent": self.notifications_sent,
            "explanations": [e.to_dict() for e in self.explanations],
            "events": [e.to_dict() for e in self.events],
            "errors": self.errors,
            "budgets": [b.to_dict() for b in self.budgets],
        }

    @property
    def worst_severity(self) -> str:
        """Return the worst severity among triggered events."""
        if not self.events:
            return "healthy"
        severities = [e.severity for e in self.events]
        if AlertSeverity.CRITICAL in severities:
            return "critical"
        if AlertSeverity.WARNING in severities:
            return "warning"
        return "info"


def budgeted_slos(manifest: ReliabilityManifest) -> list[SLODefinition]:
    """The manifest's SLOs that have an error budget: see budget_alert_rules."""
    return [s for s in manifest.get_standard_slos() if slo_kind(s) is not None]


def budget_alert_rules(
    manifest: ReliabilityManifest, alerting: AlertingConfig | None = None
) -> list[SpecAlertRule]:
    """The effective alert rules of a manifest's error-budget SLOs.

    An SLO with no rule family (custom, freshness, lag) has no error budget
    to evaluate rules against, so it gets no default rules and an explicit
    rule that names it is not evaluated (opensrm-onc6). Nor does a judgment
    SLO: common types it availability, but its SLI is a decision rate with a
    maximum, which the recording rules and measure leave out of the budget
    path too (opensrm-krwu, as opensrm-wdhy did for simulate). ``alerts
    show`` lists these rules, the ones ``evaluate`` and ``test`` run
    (opensrm-pjs8).
    """
    if alerting is None:
        alerting = manifest_alerting(manifest) or AlertingConfig()
    budgeted = budgeted_slos(manifest)
    unbudgeted = {s.name for s in manifest.slos} - {s.name for s in budgeted}
    return [
        r
        for r in resolve_effective_rules(alerting, manifest.tier, [s.name for s in budgeted])
        if r.slo not in unbudgeted
    ]


class AlertPipeline:
    """
    Orchestrate end-to-end alert evaluation for a service.

    1. Load manifest -> resolve effective alert rules
    2. Calculate error budgets (from measurements or simulation)
    3. Evaluate rules via AlertEvaluator
    """

    def __init__(
        self,
        prometheus_url: str | None = None,
        dry_run: bool = False,
        notify: bool = True,
    ) -> None:
        self.prometheus_url = prometheus_url
        self.dry_run = dry_run
        self.notify = False  # Notifications removed — respond owns notification dispatch
        self._evaluator = AlertEvaluator()

    def evaluate_service(
        self,
        manifest: ReliabilityManifest,
        sli_measurements: dict[str, list[dict[str, Any]]] | None = None,
        simulate_burn_pct: float | None = None,
    ) -> PipelineResult:
        """
        Run the full pipeline for a single service manifest.

        Args:
            manifest: Parsed reliability manifest.
            sli_measurements: Optional dict mapping SLO name to measurement list.
            simulate_burn_pct: If set, simulate this % of budget burned (0-100).

        Returns:
            PipelineResult with all evaluation data.
        """
        result = PipelineResult(service=manifest.name)

        # 1. Resolve effective rules
        alerting = manifest_alerting(manifest) or AlertingConfig()
        budgeted = budgeted_slos(manifest)
        effective_rules = budget_alert_rules(manifest, alerting)
        result.rules_evaluated = len(effective_rules)

        if not manifest.slos:
            result.errors.append("No SLOs defined in manifest")
            return result

        # Resolve channels (used for alert rule construction)
        channels = alerting.channels.resolve_env_vars()

        if sli_measurements is None and simulate_burn_pct is None:
            # No SLI data and no simulation: a budget built from nothing reads
            # as untouched, so every rule would report healthy having checked
            # nothing (opensrm-zpc2, decision fail-closed).
            result.errors.append(
                "not evaluated: no SLI measurements were given "
                "(generate does not read live budgets)"
            )
            return result

        # 2. For each SLO: build budget, evaluate rules
        for slo_def in budgeted:
            slo = _build_slo_from_manifest(manifest, slo_def)
            budget = _calculate_budget(
                slo,
                sli_measurements=(sli_measurements or {}).get(slo_def.name),
                simulate_burn_pct=simulate_burn_pct,
            )
            result.budgets.append(budget)
            result.budgets_evaluated += 1

            # Get rules for this SLO
            slo_rules = [r for r in effective_rules if r.slo == slo_def.name]
            alert_rules = [
                _convert_spec_rule_to_alert_rule(r, manifest.name, slo_def.name, channels)
                for r in slo_rules
            ]

            # Evaluate
            events = self._evaluator.evaluate_rules(budget, alert_rules)
            result.events.extend(events)
            result.alerts_triggered += len(events)

        return result

    def evaluate_portfolio(
        self,
        manifests: list[ReliabilityManifest],
        simulate_burn_pct: float | None = None,
    ) -> list[PipelineResult]:
        """Evaluate multiple services and return aggregated results."""
        results: list[PipelineResult] = []
        for manifest in manifests:
            try:
                r = self.evaluate_service(manifest, simulate_burn_pct=simulate_burn_pct)
                results.append(r)
            except Exception as exc:
                pr = PipelineResult(service=manifest.name)
                pr.errors.append(str(exc))
                results.append(pr)
        return results


# -------------------------------------------------------------------------
# Internal helpers
# -------------------------------------------------------------------------


def _build_slo_from_manifest(
    manifest: ReliabilityManifest,
    slo_def: Any,
) -> SLO:
    """Convert a manifest SLODefinition to the OpenSLO-shaped SLO model.

    Canonical boundary conversion (opensrm-5fff.1): manifest.SLODefinition.target
    is in 0-100 percentage convention; OpenSLO ``slo_models.SLO.target`` is
    0.0-1.0 ratio. Always divide by 100 at this boundary.
    """
    return SLO(
        id=f"{manifest.name}-{slo_def.name}",
        service=manifest.name,
        name=slo_def.name,
        description=slo_def.description or slo_def.name,
        target=slo_def.target / 100.0,
        time_window=TimeWindow(duration=slo_def.window),
        query=slo_def.indicator_query or "",
    )


def _calculate_budget(
    slo: SLO,
    sli_measurements: list[dict[str, Any]] | None = None,
    simulate_burn_pct: float | None = None,
) -> ErrorBudget:
    """Calculate error budget from measurements or simulation."""
    from nthlayer_generate.slos.calculator import ErrorBudgetCalculator

    calc = ErrorBudgetCalculator(slo)

    if simulate_burn_pct is not None:
        # Simulated budget
        total = slo.error_budget_minutes()
        burned = total * (simulate_burn_pct / 100)
        now = datetime.now(timezone.utc)
        budget = ErrorBudget(
            slo_id=slo.id,
            service=slo.service,
            period_start=now - slo.time_window.to_timedelta(),
            period_end=now,
            total_budget_minutes=total,
            burned_minutes=burned,
            remaining_minutes=max(0.0, total - burned),
        )
        budget.status = budget.calculate_status()
        # Simulate proportional burn rate
        if simulate_burn_pct > 0:
            budget.burn_rate = simulate_burn_pct / 50  # >50% → >1x
        return budget

    return calc.calculate_budget(sli_measurements=sli_measurements)


def _convert_spec_rule_to_alert_rule(
    spec_rule: SpecAlertRule,
    service: str,
    slo_name: str,
    channels: Any,
) -> AlertRule:
    """Convert a SpecAlertRule from the config into a runtime AlertRule."""
    alert_type_map = {
        "budget_threshold": AlertType.BUDGET_THRESHOLD,
        "burn_rate": AlertType.BURN_RATE,
        "budget_exhaustion": AlertType.BUDGET_EXHAUSTION,
    }
    severity_map = {
        "info": AlertSeverity.INFO,
        "warning": AlertSeverity.WARNING,
        "critical": AlertSeverity.CRITICAL,
    }
    return AlertRule(
        id=f"{service}-{slo_name}-{spec_rule.name}",
        service=service,
        slo_id=slo_name,
        alert_type=alert_type_map.get(spec_rule.type, AlertType.BUDGET_THRESHOLD),
        severity=severity_map.get(spec_rule.severity, AlertSeverity.WARNING),
        threshold=spec_rule.threshold,
        slack_webhook=getattr(channels, "slack_webhook", None),
        pagerduty_key=getattr(channels, "pagerduty_key", None),
        enabled=spec_rule.enabled,
    )
