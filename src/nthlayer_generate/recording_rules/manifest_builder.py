"""Builder for generating Prometheus recording rules from ReliabilityManifest.

This module provides recording rule generation for:
- Standard SLOs (availability, latency, error_rate, throughput), with an
  error budget for each request-ratio SLO (opensrm-zo0o)
- AI Gate judgment SLOs (reversal_rate, high_confidence_failure, outcomes)
- AI Gate judgment thresholds (calibration, feedback_latency), from nthlayer-common's
  JudgmentThreshold (opensrm-wo62.1, spec §5.3)

Zero traffic (opensrm-r0bx, Rob 2026-11-25): every ratio written here is
ABSENT when its denominator is zero or missing, because the expression says
so: the denominator is filtered with ``> 0`` (``_ratio``). A ratio is never
NaN, and never a made-up 0 or 1. With a positive denominator, a numerator
that has no series counts as zero (``_or_zero``). reversal_rate and
outcomes (opensrm-90xp) take the same two shapes from nthlayer-common's
judgment ratio contract (``judgment_ratio_terms``, ``guarded_ratio``,
opensrm-wo62.3), so their rules are the expressions workers' measure
queries use; ``_ratio`` without ``on`` is ``guarded_ratio``. The alerts generator
writes one NotEvaluable alert per SLO whose value a rule here records
(``slo_value_series``: the ratios, and throughput compliance), so the
silence is visible.

The generated metrics are compatible with Backstage plugins:
- SloCard expects: slo:error_budget_remaining:ratio{service="..."}
- JudgmentCard expects: ai_gate:reversal_rate:ratio{service="..."}
"""

from __future__ import annotations

from decimal import Decimal

import structlog
from nthlayer_common.manifest import (
    DECISION_CONFIDENCE_SERIES,
    DECISIONS_SERIES,
    ERROR_BUDGET_REMAINING,
    FEEDBACK_LATENCY_WINDOW,
    THRESHOLD_SERIES,
    JudgmentThreshold,
    ReliabilityManifest,
    SLODefinition,
    SourceFormat,
    duration_seconds,
    guarded_ratio,
    judgment_ratio_terms,
)
from nthlayer_common.manifest.target_validation import (
    JUDGMENT_TARGET_FIELDS,
    judgment_target_ratio,
)
from nthlayer_common.manifest.thresholds import DURATION, THRESHOLD_BOUNDS

from nthlayer_generate.core.placeholders import substitute_manifest_placeholders
from nthlayer_generate.core.slo_kind import slo_kind
from nthlayer_generate.recording_rules.models import RecordingRule, RecordingRuleGroup

logger = structlog.get_logger()

# The recording rule a threshold bound's alerts compare against, per type and
# bound (wo62.2). Only types with a data source in common's THRESHOLD_SERIES
# appear; the alert builder reads the same table, so the two cannot drift.
THRESHOLD_BOUND_RECORDS: dict[str, dict[str, str]] = {
    "calibration": {
        "maximum_expected_calibration_error": "ai_gate:calibration:ece",
        "maximum_brier_score": "ai_gate:calibration:brier",
    },
    "feedback_latency": {
        "maximum_p50": f"ai_gate:feedback_latency:p50_within_bound_{FEEDBACK_LATENCY_WINDOW}",
        "maximum_p90": f"ai_gate:feedback_latency:p90_within_bound_{FEEDBACK_LATENCY_WINDOW}",
    },
}

# The series that carries each SLO's value, per kind. The builder records
# under these names and ``slo_value_series`` hands them to the NotEvaluable
# alerts, so the alerts cannot watch a series no rule writes (opensrm-r0bx).
CANNED_RATIO_RECORDS: dict[str, str] = {
    "availability": "slo:availability:ratio",
    "latency": "slo:latency:ratio",
    "error_rate": "slo:error_rate:ratio",
}
OWN_QUERY_RATIO_RECORD = "slo:sli:ratio"
THROUGHPUT_COMPLIANCE_RECORD = "slo:throughput:compliance"
JUDGMENT_RATIO_RECORDS: dict[str, str] = {
    "reversal_rate": "ai_gate:reversal_rate:ratio",
    "high_confidence_failure": "ai_gate:high_confidence_failure:ratio",
    "outcomes": "ai_gate:outcomes:ratio",
}

# The raw series the judgment rules read, as OPENSRM-TELEMETRY-ADDENDUM-v2
# §4.5 names them (N1: a series OpenSRM defines uses the ``nthlayer_``
# prefix). They were ai_gate_* until opensrm-wo62.3.1, with no fallback, so
# a deployment exporting only the old names reads no data. Per the
# opensrm-wo62.3.1 rulings and §4.5's table, reversals are their own counter,
# not ``reversed="true"`` on decisions, so the reversal ratio is no longer
# bounded by 1 (a reversal of a decision made before the window still
# counts), as in workers' query. Every name comes from nthlayer-common's
# manifest exports, the ones workers' queries read: the reversal_rate
# expressions from its judgment ratio contract (judgment_ratio_terms and
# guarded_ratio, opensrm-wo62.3), DECISIONS_SERIES and
# DECISION_CONFIDENCE_SERIES for the health rules (opensrm-l3rp), and the
# calibration and feedback-latency names from THRESHOLD_SERIES.
# Recording-rule OUTPUT names (``ai_gate:...``, ``service:ai_gate_...``) are
# unchanged (opensrm-fyxh).
CALIBRATION_ECE_SERIES = THRESHOLD_SERIES["calibration"][
    "maximum_expected_calibration_error"
].metric
CALIBRATION_BRIER_SERIES = THRESHOLD_SERIES["calibration"]["maximum_brier_score"].metric
FEEDBACK_LATENCY_SERIES = THRESHOLD_SERIES["feedback_latency"]["maximum_p50"].metric
# high_confidence_failure still reads the pre-A1 counter with its
# confidence_bucket and outcome labels: §4.5 redefines it over outcomes
# (nthlayer_outcomes_total), which is opensrm-9v3o's, as in workers.
PRE_A1_HIGH_CONFIDENCE_FAILURE_SERIES = "ai_gate_decisions_total"

# OPENSRM-CORE-v2 §5.5.5: the quantile each feedback_latency bound caps.
FEEDBACK_LATENCY_QUANTILES: dict[str, float] = {"maximum_p50": 0.5, "maximum_p90": 0.9}


class ManifestRecordingRuleBuilder:
    """Builds Prometheus recording rules from ReliabilityManifest.

    Supports both standard SLOs and AI gate judgment SLOs.
    """

    def __init__(self, manifest: ReliabilityManifest):
        """Initialize builder with manifest.

        Args:
            manifest: ReliabilityManifest instance
        """
        self.manifest = manifest

    def build(self) -> list[RecordingRuleGroup]:
        """Build recording rule groups.

        Returns:
            List of RecordingRuleGroup objects
        """
        groups = []

        # Standard SLO metrics
        standard_slos = self.manifest.get_standard_slos()
        if standard_slos:
            slo_group = RecordingRuleGroup(
                name=f"{self.manifest.name}_slo_metrics",
                interval="30s",
            )
            for slo in standard_slos:
                rules = self._build_standard_slo_rules(slo)
                for rule in rules:
                    slo_group.add_rule(rule)
            if slo_group.rules:
                groups.append(slo_group)

        # AI gate judgment metrics: judgment SLOs, then judgment thresholds
        if self.manifest.is_ai_gate():
            judgment_group = RecordingRuleGroup(
                name=f"{self.manifest.name}_judgment_metrics",
                interval="30s",
            )
            for slo in self.manifest.get_judgment_slos():
                for rule in self._build_judgment_slo_rules(slo):
                    judgment_group.add_rule(rule)
            for threshold in self.manifest.get_judgment_thresholds():
                for rule in self._build_judgment_threshold_rules(threshold):
                    _add_unique(judgment_group, rule)
            if judgment_group.rules:
                groups.append(judgment_group)

            # 30-day within-bound fractions: 30-day range queries, so a
            # slower interval than the 30s judgment group (wo62.2).
            window_group = RecordingRuleGroup(
                name=f"{self.manifest.name}_judgment_thresholds_{FEEDBACK_LATENCY_WINDOW}",
                interval="5m",
            )
            for threshold in self.manifest.get_judgment_thresholds():
                for rule in self._build_judgment_threshold_window_rules(threshold):
                    _add_unique(window_group, rule)
            if window_group.rules:
                groups.append(window_group)

        # Service health metrics
        health_group = self._build_health_rules()
        if health_group.rules:
            groups.append(health_group)

        return groups

    def _build_standard_slo_rules(self, slo: SLODefinition) -> list[RecordingRule]:
        """Build recording rules for a standard SLO, dispatched on its kind.

        Availability, latency and error_rate get one error budget. With its
        own queries, an SLO's budget reads them (ruling Z3) and none of its
        kind's canned rules are written (opensrm-lkfh, opensrm-x9cl).
        Without them, the kind's canned rules are written, with a budget over
        its canned good ratio. Throughput, freshness, lag and custom get no
        budget (ruling D5).
        """
        rules: list[RecordingRule] = []
        service = self.manifest.name
        slo_name = slo.name

        kind = slo_kind(slo)

        # Ruling Z3 (opensrm-zo0o): an SLO with its own good/total queries
        # gets its budget from them, whatever its request-ratio kind. Its
        # kind's canned rules are NOT written (opensrm-lkfh for latency, Rob
        # 2026-12-18; opensrm-x9cl for availability and error_rate, Rob
        # 2026-12-20): they count http_requests_total{service}, not the
        # author's metric, and nothing reads them -- the budget and the
        # not-evaluable alert read OWN_QUERY_RATIO_RECORD. Latency keeps
        # only its percentile records (no bound; workers' correlate reads
        # p99).
        own_queries = has_own_queries(slo)

        if kind == "throughput":
            # Ruling D5: not a request ratio, so no budget (opensrm-vcxm).
            return self._build_throughput_rules(service, slo_name, slo)
        if kind not in CANNED_RATIO_RECORDS:
            # freshness, lag, custom: no rules and no budget (D5).
            return rules

        if own_queries:
            if kind == "latency":
                rules.extend(_latency_percentile_rules(service, slo_name))
            rules.extend(self._build_own_query_rules(service, slo_name, slo))
        elif kind == "availability":
            rules.extend(self._build_availability_rules(service, slo_name, slo))
        elif kind == "latency":
            rules.extend(self._build_latency_rules(service, slo_name, slo))
        else:
            rules.extend(self._build_error_rate_rules(service, slo_name, slo))

        return rules

    def _build_own_query_rules(
        self, service: str, slo_name: str, slo: SLODefinition
    ) -> list[RecordingRule]:
        """Record an SLO's own good/total queries and its budget (ruling Z3).

        The author's queries are recorded as-is inside sum(), placeholders
        substituted and nothing else rewritten. With only a bad query
        (OpenSLO's {bad, total} form), good is total minus bad. The ratio
        sums both over the SLO's window, and the budget is built from it
        with the same formula as every other path.
        """
        objective = slo.target
        window = slo.window
        # has_own_queries guarantees total and one of good/bad.
        # sum(): one series per (service, slo) whatever labels the author's
        # query leaves, so the ratio's `/` always matches exactly one pair.
        total = self._summed(slo.total_query)
        if slo.good_query:
            # `or (0 * total)`: a good query that matches nothing (a typo, or
            # no success yet) is zero good, an exhausted budget, rather than
            # no series at all, which readers take as no data.
            good = f"({self._summed(slo.good_query)} or (0 * {total}))"
        else:
            # `or vector(0)`: a bad query with no series yet (no errors since
            # the exporter started) sums to nothing, and total - nothing is
            # nothing; every clean sample would then count as zero good.
            good = f"{total} - ({self._summed(slo.bad_query)} or vector(0))"
        series_labels = {"service": service, "slo": slo_name}

        return [
            RecordingRule(record="slo:sli_good:rate", expr=good, labels=dict(series_labels)),
            RecordingRule(record="slo:sli_total:rate", expr=total, labels=dict(series_labels)),
            RecordingRule(
                record=OWN_QUERY_RATIO_RECORD,
                # The guard is on the WINDOWED total: one quiet interval inside
                # a busy window must not blank the ratio.
                expr=_ratio(
                    f"sum_over_time({_slo_selector('slo:sli_good:rate', service, slo_name)}"
                    f"[{window}])",
                    f"sum_over_time({_slo_selector('slo:sli_total:rate', service, slo_name)}"
                    f"[{window}])",
                ),
                labels={**series_labels, "objective": str(objective)},
            ),
            *_error_budget_rules(
                service, slo, _slo_selector(OWN_QUERY_RATIO_RECORD, service, slo_name)
            ),
        ]

    def _substitute(self, query: str) -> str:
        return substitute_manifest_placeholders(query, self.manifest)

    def _summed(self, query: str | None) -> str:
        """``sum(<author query>)``, the closing paren on its own line: a
        trailing ``# comment`` in the author's query would otherwise swallow
        it, and Prometheus would refuse the whole rule file."""
        return f"sum({self._substitute(query or '')}\n)"

    def _build_availability_rules(
        self, service: str, slo_name: str, slo: SLODefinition
    ) -> list[RecordingRule]:
        """Build recording rules for availability SLO."""
        objective = slo.target
        window = slo.window

        rules = []

        # Total requests over window
        rules.append(
            RecordingRule(
                record=f"slo:requests_total:{window}",
                expr=f'sum(increase(http_requests_total{{service="{service}"}}[{window}]))',
                labels={
                    "service": service,
                    "slo": slo_name,
                },
            )
        )

        # Successful requests (non-5xx)
        rules.append(
            RecordingRule(
                record=f"slo:requests_success:{window}",
                expr=_or_zero(
                    f'sum(increase(http_requests_total{{service="{service}",status!~"5.."}}[{window}]))',
                    f'sum(increase(http_requests_total{{service="{service}"}}[{window}]))',
                ),
                labels={
                    "service": service,
                    "slo": slo_name,
                },
            )
        )

        # Availability percentage
        rules.append(
            RecordingRule(
                record=CANNED_RATIO_RECORDS["availability"],
                expr=_ratio(
                    _slo_selector(f"slo:requests_success:{window}", service, slo_name),
                    _slo_selector(f"slo:requests_total:{window}", service, slo_name),
                ),
                labels={
                    "service": service,
                    "slo": slo_name,
                    "objective": str(objective),
                },
            )
        )

        rules.extend(
            _error_budget_rules(
                service,
                slo,
                _slo_selector(CANNED_RATIO_RECORDS["availability"], service, slo_name),
            )
        )

        return rules

    def _build_latency_rules(
        self, service: str, slo_name: str, slo: SLODefinition
    ) -> list[RecordingRule]:
        """Build the canned latency rules, budget included: the caller takes
        this path only for an SLO without its own queries (opensrm-lkfh)."""
        objective = slo.target  # Target percentage under threshold
        # The legacy bound is declared apart from the objective (common's
        # threshold_ms, opensrm-wo62.4.7); srm/v1 puts it in target with unit.
        if slo.threshold_ms is not None:
            threshold_ms = slo.threshold_ms
        else:
            threshold_ms = slo.target if slo.unit == "ms" else 500
        threshold_sec = threshold_ms / 1000
        window = slo.window

        rules = []

        # Total requests
        rules.append(
            RecordingRule(
                record=f"slo:latency_requests_total:{window}",
                expr=f'sum(increase(http_request_duration_seconds_count{{service="{service}"}}[{window}]))',
                labels={
                    "service": service,
                    "slo": slo_name,
                },
            )
        )

        # Requests under threshold
        rules.append(
            RecordingRule(
                record=f"slo:latency_requests_fast:{window}",
                expr=_or_zero(
                    f'sum(increase(http_request_duration_seconds_bucket{{service="{service}",'
                    f'le="{prometheus_le(threshold_sec)}"}}[{window}]))',
                    f'sum(increase(http_request_duration_seconds_count{{service="{service}"}}[{window}]))',
                ),
                labels={
                    "service": service,
                    "slo": slo_name,
                    # %g: 500.0 renders "500ms", as the legacy builder wrote it.
                    "threshold": f"{threshold_ms:g}ms",
                },
            )
        )

        # Latency SLO compliance. on(service, slo): the fast count carries a
        # `threshold` label the total does not, and a bare `/` pairs only
        # equal label sets, so without it the ratio is absent for ever
        # (opensrm-r0bx ruling 7).
        rules.append(
            RecordingRule(
                record=CANNED_RATIO_RECORDS["latency"],
                expr=_ratio(
                    _slo_selector(f"slo:latency_requests_fast:{window}", service, slo_name),
                    _slo_selector(f"slo:latency_requests_total:{window}", service, slo_name),
                    on="service, slo",
                ),
                labels={
                    "service": service,
                    "slo": slo_name,
                    "objective": str(objective),
                },
            )
        )

        # Good is the fraction of requests under the threshold.
        rules.extend(
            _error_budget_rules(
                service,
                slo,
                _slo_selector(CANNED_RATIO_RECORDS["latency"], service, slo_name),
            )
        )

        rules.extend(_latency_percentile_rules(service, slo_name))
        return rules

    def _build_error_rate_rules(
        self, service: str, slo_name: str, slo: SLODefinition
    ) -> list[RecordingRule]:
        """Build recording rules for error rate SLO."""
        objective = slo.target
        window = slo.window

        rules = []

        # Total requests
        rules.append(
            RecordingRule(
                record=f"slo:error_requests_total:{window}",
                expr=f'sum(increase(http_requests_total{{service="{service}"}}[{window}]))',
                labels={
                    "service": service,
                    "slo": slo_name,
                },
            )
        )

        # Error requests (5xx)
        rules.append(
            RecordingRule(
                record=f"slo:error_requests_failed:{window}",
                expr=_or_zero(
                    f'sum(increase(http_requests_total{{service="{service}",status=~"5.."}}[{window}]))',
                    f'sum(increase(http_requests_total{{service="{service}"}}[{window}]))',
                ),
                labels={
                    "service": service,
                    "slo": slo_name,
                },
            )
        )

        # Error rate
        rules.append(
            RecordingRule(
                record=CANNED_RATIO_RECORDS["error_rate"],
                expr=_ratio(
                    _slo_selector(f"slo:error_requests_failed:{window}", service, slo_name),
                    _slo_selector(f"slo:error_requests_total:{window}", service, slo_name),
                ),
                labels={
                    "service": service,
                    "slo": slo_name,
                    "objective": str(objective),
                },
            )
        )

        # slo:error_rate:ratio is the BAD fraction; good is its complement.
        rules.extend(
            _error_budget_rules(
                service,
                slo,
                f"(1 - {_slo_selector(CANNED_RATIO_RECORDS['error_rate'], service, slo_name)})",
            )
        )

        return rules

    def _build_throughput_rules(
        self, service: str, slo_name: str, slo: SLODefinition
    ) -> list[RecordingRule]:
        """Build recording rules for throughput SLO."""
        minimum_rps = slo.target

        rules = []

        # Current throughput (requests per second)
        rules.append(
            RecordingRule(
                record="slo:throughput:rate5m",
                expr=f'sum(rate(http_requests_total{{service="{service}"}}[5m]))',
                labels={
                    "service": service,
                    "slo": slo_name,
                    "minimum": str(minimum_rps),
                },
            )
        )

        # Throughput SLO compliance: 1 at or above the minimum, 0 below it,
        # and no sample when there is no rate to compare. `bool` makes the
        # comparison return 1 or 0 instead of filtering; there is no
        # `or vector(0)`, which made a missing rate read as a breach
        # (opensrm-r0bx ruling 4).
        rules.append(
            RecordingRule(
                record=THROUGHPUT_COMPLIANCE_RECORD,
                expr=(
                    f"{_slo_selector('slo:throughput:rate5m', service, slo_name)} "
                    f">= bool {minimum_rps}"
                ),
                labels={
                    "service": service,
                    "slo": slo_name,
                    "minimum": str(minimum_rps),
                },
            )
        )

        return rules

    def _build_judgment_slo_rules(self, slo: SLODefinition) -> list[RecordingRule]:
        """Build recording rules for AI gate judgment SLOs.

        Dispatches on ``slo.judgment_type``: v2 judgment SLO names are
        free-form (spec D12). Types without rules here emit nothing.

        These metrics are expected by Backstage JudgmentCard:
        - ai_gate:reversal_rate:ratio{service="..."}
        - ai_gate:high_confidence_failure:ratio{service="..."}
        - ai_gate:outcomes:ratio{service="..."} (the incorrect rate)
        """
        service = self.manifest.name
        window = slo.window
        # calibration and feedback_latency are JudgmentThresholds in common's
        # model, never judgment SLOs: _build_judgment_threshold_rules owns them.
        if slo.judgment_type == "reversal_rate":
            return self._build_reversal_rate_rules(
                service, self._judgment_label_target(slo), window, slo.name
            )
        if slo.judgment_type == "high_confidence_failure":
            return self._build_high_confidence_failure_rules(
                service, self._judgment_label_target(slo), window
            )
        if slo.judgment_type == "outcomes" and records_judgment_ratio(slo):
            return self._build_outcomes_rules(
                service, self._outcomes_label_target(slo), window, slo.name
            )
        return []

    def _outcomes_label_target(self, slo: SLODefinition) -> float:
        """The outcomes record's ``target`` label (Rob, 2026-12-18).

        The record holds the INCORRECT rate, so in an OpenSRM v2 manifest
        the label is the ceiling on it, one minus the declared
        ``desired_outcome_rate``, in the record's unit, as reversal_rate's
        is (opensrm-s7y3): ``desired_outcome_rate: 0.95`` gives ``"0.05"``.
        Rounded to 12 places, as ``_judgment_label_target``. srm/v1 targets
        are written as declared.
        """
        if self.manifest.source_format != SourceFormat.OPENSRM_V2:
            return slo.target
        floor = judgment_target_ratio(JUDGMENT_TARGET_FIELDS["outcomes"], slo.target)
        return round(1 - floor, 12)

    def _judgment_label_target(self, slo: SLODefinition) -> float:
        """The ``target`` label for a judgment ratio record (opensrm-s7y3).

        In an OpenSRM v2 manifest it is the declared ceiling, a fraction in the
        same unit as the ratio the record holds: ``maximum_reversal_rate: 0.05``
        gives ``"0.05"``. The v2 parser stores that ceiling as its complement,
        the 0-100 SLI floor (95.0), and ``judgment_target_ratio`` inverts it;
        the float round trip is off by ~1e-16, so it is rounded to 12 places,
        which returns any ratio declared with 12 or fewer exactly.

        srm/v1 and legacy targets are written as declared. srm/v1 is being
        deprecated, so its mixed units (a 0.05 ceiling or a 98.5 floor) are
        not normalised here (Rob, 2026-12-15).
        """
        if self.manifest.source_format != SourceFormat.OPENSRM_V2:
            return slo.target
        field = JUDGMENT_TARGET_FIELDS[slo.judgment_type or ""]
        return round(judgment_target_ratio(field, slo.target), 12)

    def _build_judgment_threshold_rules(self, threshold: JudgmentThreshold) -> list[RecordingRule]:
        """Build recording rules for one judgment threshold (spec §5.3, wo62.2 §4).

        - calibration: the ECE rules when ``maximum_expected_calibration_error``
          is declared, then ``:brier`` when ``maximum_brier_score`` is; each
          rule's ``target`` is ``str(bound)``.
        - feedback_latency: ``:p50/:p95/:p99`` always; ``:bucket`` when
          ``maximum_p50`` is declared, with ``le`` and ``target`` both
          ``str(duration_seconds(maximum_p50))``. The 30-day within-bound fractions are
          built separately, by ``_build_judgment_threshold_window_rules``.

        segments, stability and audit_backlog have no data source in
        common's THRESHOLD_SERIES and emit nothing (wo62.2 ruling D2).
        """
        service = self.manifest.name
        bounds = threshold.bounds

        if threshold.type == "calibration":
            rules: list[RecordingRule] = []
            ece = bounds.get("maximum_expected_calibration_error")
            if ece is not None:
                rules.extend(self._build_calibration_rules(service, float(ece)))
            brier = bounds.get("maximum_brier_score")
            if brier is not None:
                rules.append(self._build_brier_rule(service, float(brier)))
            return rules
        if threshold.type == "feedback_latency":
            return self._build_feedback_latency_rules(
                service, _bound_seconds(bounds, "maximum_p50")
            )
        return []

    def _build_judgment_threshold_window_rules(
        self, threshold: JudgmentThreshold
    ) -> list[RecordingRule]:
        """Build the 30-day within-bound fraction rule per declared p50/p90 bound.

        These use the window §5.5.5 defines, and they are what the threshold
        alerts compare against. Every other type emits nothing here.
        """
        if threshold.type != "feedback_latency":
            return []
        service = self.manifest.name
        rules = []
        for bound, quantile in FEEDBACK_LATENCY_QUANTILES.items():
            seconds = _bound_seconds(threshold.bounds, bound)
            if seconds is not None:
                rules.append(
                    self._build_feedback_latency_window_rule(service, bound, quantile, seconds)
                )
        return rules

    def _build_reversal_rate_rules(
        self, service: str, target: float, window: str, slo_name: str
    ) -> list[RecordingRule]:
        """Build rules for reversal rate (human override tracking).

        Measures how often AI decisions are reversed by humans.
        Lower is better - indicates AI decisions are trusted.

        The expressions are nthlayer-common's judgment ratio contract
        (opensrm-wo62.3), the one workers' measure queries: the two terms
        are recorded, then divided with ``guarded_ratio``.

        ``judgment_ratio_terms`` raises ValueError for a window or service it
        refuses, and the manifest parsers accept such values unchecked. That
        SLO then gets no rules and a warning naming it. Its NotEvaluable
        alert watches the ratio record, so it fires, unless another
        reversal_rate SLO in the manifest writes that record: one record per
        judgment type is how the rules were already named.
        """
        try:
            reversed_expr, decisions_expr = judgment_ratio_terms("reversal_rate", service, window)
        except ValueError as exc:
            logger.warning(
                "judgment SLO has no rules",
                component="recording_rules",
                service=service,
                slo=slo_name,
                judgment_type="reversal_rate",
                window=window,
                reason=str(exc),
            )
            return []
        rules = []

        # Total AI decisions
        rules.append(
            RecordingRule(
                record=f"ai_gate:decisions_total:{window}",
                expr=decisions_expr,
                labels={"service": service},
            )
        )

        # Reversed decisions (human overrides): their own counter (§4.5),
        # zero where only decisions have a series
        rules.append(
            RecordingRule(
                record=f"ai_gate:decisions_reversed:{window}",
                expr=reversed_expr,
                labels={"service": service},
            )
        )

        # Reversal rate ratio
        rules.append(
            RecordingRule(
                record=JUDGMENT_RATIO_RECORDS["reversal_rate"],
                expr=guarded_ratio(
                    f'ai_gate:decisions_reversed:{window}{{service="{_label_value(service)}"}}',
                    f'ai_gate:decisions_total:{window}{{service="{_label_value(service)}"}}',
                ),
                labels={
                    "service": service,
                    "target": str(target),
                    "slo": "reversal_rate",
                },
            )
        )

        return rules

    def _build_outcomes_rules(
        self, service: str, target: float, window: str, slo_name: str
    ) -> list[RecordingRule]:
        """Build rules for the outcomes judgment SLO (opensrm-90xp).

        nthlayer-common's judgment ratio contract, as for reversal_rate:
        incorrect outcomes over correct or incorrect ones (A1 §4.5), so a
        decision awaiting its outcome, or resolved indeterminate, is in
        neither count. The terms are recorded, then divided with
        ``guarded_ratio``; no resolved outcome in the window gives no sample.
        The series counts outcome events, not decisions (N5), until the
        decision/outcome join exists (opensrm-r860).

        A window or service the contract refuses gets no rules and a warning,
        as in ``_build_reversal_rate_rules``.
        """
        try:
            incorrect_expr, resolved_expr = judgment_ratio_terms("outcomes", service, window)
        except ValueError as exc:
            logger.warning(
                "judgment SLO has no rules",
                component="recording_rules",
                service=service,
                slo=slo_name,
                judgment_type="outcomes",
                window=window,
                reason=str(exc),
            )
            return []
        incorrect_record = f"ai_gate:outcomes_incorrect:{window}"
        resolved_record = f"ai_gate:outcomes_resolved:{window}"
        selector = f'{{service="{_label_value(service)}"}}'
        return [
            # Outcomes resolved correct or incorrect in the window
            RecordingRule(
                record=resolved_record,
                expr=resolved_expr,
                labels={"service": service},
            ),
            # Incorrect outcomes, zero where only the resolved count has a series
            RecordingRule(
                record=incorrect_record,
                expr=incorrect_expr,
                labels={"service": service},
            ),
            RecordingRule(
                record=JUDGMENT_RATIO_RECORDS["outcomes"],
                expr=guarded_ratio(incorrect_record + selector, resolved_record + selector),
                labels={
                    "service": service,
                    "target": str(target),
                    "slo": "outcomes",
                },
            ),
        ]

    def _build_high_confidence_failure_rules(
        self, service: str, target: float, window: str
    ) -> list[RecordingRule]:
        """Build rules for high confidence failure rate.

        Measures failures in decisions where the model was highly confident.
        Critical indicator of model reliability.
        """
        rules = []

        # High confidence decisions
        rules.append(
            RecordingRule(
                record=f"ai_gate:high_confidence_decisions:{window}",
                expr=(
                    f'sum(increase({PRE_A1_HIGH_CONFIDENCE_FAILURE_SERIES}{{service="{service}",'
                    f'confidence_bucket="high"}}[{window}]))'
                ),
                labels={"service": service},
            )
        )

        # High confidence failures
        rules.append(
            RecordingRule(
                record=f"ai_gate:high_confidence_failures:{window}",
                expr=_or_zero(
                    f'sum(increase({PRE_A1_HIGH_CONFIDENCE_FAILURE_SERIES}{{service="{service}",'
                    f'confidence_bucket="high",outcome="incorrect"}}[{window}]))',
                    f'sum(increase({PRE_A1_HIGH_CONFIDENCE_FAILURE_SERIES}{{service="{service}",'
                    f'confidence_bucket="high"}}[{window}]))',
                ),
                labels={"service": service},
            )
        )

        # High confidence failure ratio
        rules.append(
            RecordingRule(
                record=JUDGMENT_RATIO_RECORDS["high_confidence_failure"],
                expr=_ratio(
                    f'ai_gate:high_confidence_failures:{window}{{service="{service}"}}',
                    f'ai_gate:high_confidence_decisions:{window}{{service="{service}"}}',
                ),
                labels={
                    "service": service,
                    "target": str(target),
                    "slo": "high_confidence_failure",
                },
            )
        )

        return rules

    def _build_calibration_rules(self, service: str, target: float) -> list[RecordingRule]:
        """Build rules for calibration (Expected Calibration Error).

        Measures how well confidence scores match actual accuracy.
        E.g., predictions at 80% confidence should be correct ~80% of the time.
        """
        rules = []

        # ECE (Expected Calibration Error) - typically computed externally
        # This creates a recording rule that aggregates pre-computed ECE
        rules.append(
            RecordingRule(
                record=THRESHOLD_BOUND_RECORDS["calibration"]["maximum_expected_calibration_error"],
                expr=(f'avg({CALIBRATION_ECE_SERIES}{{service="{service}"}})'),
                labels={
                    "service": service,
                    "target": str(target),
                    "slo": "calibration",
                },
            )
        )

        # Calibration by confidence bucket (for detailed analysis)
        for bucket in ["low", "medium", "high"]:
            rules.append(
                RecordingRule(
                    record=f"ai_gate:calibration_bucket:{bucket}",
                    expr=(
                        f'avg({CALIBRATION_ECE_SERIES}{{service="{service}",'
                        f'confidence_bucket="{bucket}"}})'
                    ),
                    labels={
                        "service": service,
                        "confidence_bucket": bucket,
                    },
                )
            )

        return rules

    def _build_brier_rule(self, service: str, target: float) -> RecordingRule:
        """Build the Brier score rule; the source gauge is computed externally."""
        return RecordingRule(
            record=THRESHOLD_BOUND_RECORDS["calibration"]["maximum_brier_score"],
            expr=f'avg({CALIBRATION_BRIER_SERIES}{{service="{service}"}})',
            labels={
                "service": service,
                "target": str(target),
                "slo": "calibration",
            },
        )

    def _build_feedback_latency_rules(
        self, service: str, target_seconds: float | None
    ) -> list[RecordingRule]:
        """Build rules for feedback latency (time to ground truth).

        Measures how long until we know if a decision was correct.
        Important for model improvement and trust building. The ``:bucket``
        rule is emitted only when ``target_seconds`` is given.
        """
        rules = []

        # Feedback latency histogram (for percentiles)
        for quantile in [0.50, 0.95, 0.99]:
            rules.append(
                RecordingRule(
                    record=f"ai_gate:feedback_latency:p{int(quantile * 100)}",
                    expr=(
                        f"histogram_quantile({quantile}, "
                        f'rate({FEEDBACK_LATENCY_SERIES}_bucket{{service="{service}"}}[5m]))'
                    ),
                    labels={
                        "service": service,
                        "slo": "feedback_latency",
                    },
                )
            )

        if target_seconds is None:
            return rules

        # Feedback latency bucket recording (for Backstage JudgmentCard)
        # Records what percentage of feedback arrives within target time
        rules.append(
            RecordingRule(
                record="ai_gate:feedback_latency:bucket",
                expr=_ratio(
                    f'sum(rate({FEEDBACK_LATENCY_SERIES}_bucket{{service="{service}",'
                    f'le="{prometheus_le(target_seconds)}"}}[5m]))',
                    f'sum(rate({FEEDBACK_LATENCY_SERIES}_count{{service="{service}"}}[5m]))',
                ),
                labels={
                    "service": service,
                    "target": str(target_seconds),
                    "slo": "feedback_latency",
                },
            )
        )

        return rules

    def _build_health_rules(self) -> RecordingRuleGroup:
        """Build recording rules for general service health metrics."""
        service = self.manifest.name
        group = RecordingRuleGroup(name=f"{service}_health_metrics", interval="30s")

        # For AI gates, add AI-specific health metrics
        if self.manifest.is_ai_gate():
            # Decision rate
            group.add_rule(
                RecordingRule(
                    record="service:ai_gate_decisions:rate5m",
                    expr=f'sum(rate({DECISIONS_SERIES}{{service="{service}"}}[5m]))',
                    labels={"service": service},
                )
            )

            # Average confidence
            group.add_rule(
                RecordingRule(
                    record="service:ai_gate_confidence:avg",
                    expr=f'avg({DECISION_CONFIDENCE_SERIES}{{service="{service}"}})',
                    labels={"service": service},
                )
            )

        # Standard HTTP metrics (applicable to all service types)
        group.add_rule(
            RecordingRule(
                record="service:http_requests:rate5m",
                expr=f'sum(rate(http_requests_total{{service="{service}"}}[5m]))',
                labels={"service": service},
            )
        )

        group.add_rule(
            RecordingRule(
                record="service:http_errors:rate5m",
                expr=_ratio(
                    _or_zero(
                        f'sum(rate(http_requests_total{{service="{service}",status=~"5.."}}[5m]))',
                        f'sum(rate(http_requests_total{{service="{service}"}}[5m]))',
                    ),
                    f'sum(rate(http_requests_total{{service="{service}"}}[5m]))',
                ),
                labels={"service": service},
            )
        )

        group.add_rule(
            RecordingRule(
                record="service:http_request_duration_seconds:p95",
                expr=(
                    f"histogram_quantile(0.95, "
                    f'rate(http_request_duration_seconds_bucket{{service="{service}"}}[5m]))'
                ),
                labels={"service": service},
            )
        )

        group.add_rule(
            RecordingRule(
                record="service:http_request_duration_seconds:p99",
                expr=(
                    f"histogram_quantile(0.99, "
                    f'rate(http_request_duration_seconds_bucket{{service="{service}"}}[5m]))'
                ),
                labels={"service": service},
            )
        )

        return group

    def _build_feedback_latency_window_rule(
        self, service: str, bound: str, quantile: float, target_seconds: float
    ) -> RecordingRule:
        """Build the fraction of ground truth that arrived within the bound, over 30 days.

        The quantile is at most the bound exactly when this fraction is at
        least ``quantile``, so the alert compares the fraction and needs no
        interpolation. ``histogram_quantile`` is deliberately not used: it
        reports a quantile in the +Inf bucket as the highest finite ``le``,
        so a breach above the top bucket would read as within bounds (the
        reason common's contract and workers' sampler avoid it too).

        Needs a bucket at exactly ``le`` = the bound, as the ``:bucket`` rule
        does. Without one the series is absent, and with no arrivals in the
        window it is absent too (the denominator is guarded, opensrm-r0bx).
        Either way the NotEvaluable alert fires (E3).
        """
        selector = f'service="{service}"'
        window = f"[{FEEDBACK_LATENCY_WINDOW}]"
        return RecordingRule(
            record=THRESHOLD_BOUND_RECORDS["feedback_latency"][bound],
            expr=_ratio(
                f'sum(increase({FEEDBACK_LATENCY_SERIES}_bucket{{{selector},le="{prometheus_le(target_seconds)}"}}'
                f"{window}))",
                f"sum(increase({FEEDBACK_LATENCY_SERIES}_count{{{selector}}}{window}))",
            ),
            labels={
                "service": service,
                "target": str(target_seconds),
                "quantile": str(quantile),
                "slo": "feedback_latency",
            },
        )


def build_recording_rules_from_manifest(
    manifest: ReliabilityManifest,
) -> list[RecordingRuleGroup]:
    """Convenience function to build recording rules from manifest.

    Args:
        manifest: ReliabilityManifest instance

    Returns:
        List of RecordingRuleGroup objects

    Example:
        >>> from nthlayer_common.manifest import load_manifest
        >>> manifest = load_manifest("payment-api.yaml")
        >>> groups = build_recording_rules_from_manifest(manifest)
        >>> yaml_output = create_rule_groups(groups)
    """
    builder = ManifestRecordingRuleBuilder(manifest)
    return builder.build()


def slo_value_series(manifest: ReliabilityManifest) -> list[tuple[str, str]]:
    """``(slo name, series selector)`` for every SLO whose value a rule here records.

    The series is the one a reader evaluates the SLO on: the SLO's own
    ``slo:sli:ratio`` when it declares its queries (ruling Z3), else its
    kind's canned ratio; throughput's compliance; a judgment SLO's ratio.
    Freshness, lag and custom SLOs, and judgment types with no rule, have
    no series and are left out. In manifest order, standard SLOs first.
    """
    return list(slo_value_series_by_slo(manifest).items())


def slo_value_series_by_slo(manifest: ReliabilityManifest) -> dict[str, str]:
    """Each SLO's value series, as ``slo_value_series`` lists it, by SLO name.

    A judgment ratio record is per service, not per SLO; that is one series
    per judgment SLO because no manifest declares a judgment type twice (the
    v2 loader refuses a repeat, and srm/v1 keys judgment SLOs by type).
    """
    service = manifest.name
    series: dict[str, str] = {}
    for slo in manifest.get_standard_slos():
        kind = slo_kind(slo)
        if kind in CANNED_RATIO_RECORDS:
            record = OWN_QUERY_RATIO_RECORD if has_own_queries(slo) else CANNED_RATIO_RECORDS[kind]
        elif kind == "throughput":
            record = THROUGHPUT_COMPLIANCE_RECORD
        else:
            continue
        series[slo.name] = _slo_selector(record, service, slo.name)
    if manifest.is_ai_gate():
        for slo in manifest.get_judgment_slos():
            judgment_record = JUDGMENT_RATIO_RECORDS.get(slo.judgment_type or "")
            if judgment_record is None or not records_judgment_ratio(slo):
                continue
            series[slo.name] = f'{judgment_record}{{service="{service}"}}'
    return series


def prometheus_le(value: float) -> str:
    """``value`` as exporters write an ``le`` label, so a selector on it matches.

    Go's shortest ``%g`` (exponent form below 1e-4 and from 1e6), plus ".0"
    on a plain integer, which is what the Go and Python clients and
    Prometheus 3's ``le`` normalisation produce: 3600 is "3600.0", but two
    weeks is "1.2096e+06", not "1209600.0".
    """
    if value == 0:
        return "0.0"
    shortest = Decimal(repr(float(value)))
    exponent = shortest.adjusted()
    if -4 <= exponent < 6:
        # repr() of a float in this range always has a ".", so "3600.0" stays.
        return format(shortest, "f")
    digits = "".join(map(str, shortest.as_tuple().digits)).rstrip("0") or "0"
    mantissa = digits[0] + (f".{digits[1:]}" if len(digits) > 1 else "")
    return f"{mantissa}e{'+' if exponent >= 0 else '-'}{abs(exponent):02d}"


def records_judgment_ratio(slo: SLODefinition) -> bool:
    """False for an outcomes SLO that declares its own indicator query.

    Its declared query is how it is measured, so the contract ratio is not
    recorded for it (Rob, 2026-12-18, opensrm-90xp; workers' side is
    opensrm-hkb6): the front door's r5-gate counts known escapes over gate
    passes and has no correct outcomes, which the contract ratio would read
    as 100% incorrect. Other judgment types are unchanged.
    """
    return not (slo.judgment_type == "outcomes" and slo.indicator_query)


def canned_queries(manifest: ReliabilityManifest, slo: SLODefinition) -> list[str]:
    """The expressions of the rules generate writes for a standard SLO that read raw series.

    What validate-slo checks for an SLO with no query of its own: the canned
    series the recording rules count for its kind (opensrm-ay7d). A rule that
    reads another record (a name with ``:``) is left out, since the record
    exists only once the rules are deployed. Empty for a judgment SLO and for
    a kind with no rules (freshness, lag, custom).
    """
    if slo.is_judgment_slo():
        return []
    rules = ManifestRecordingRuleBuilder(manifest)._build_standard_slo_rules(slo)
    return [rule.expr for rule in rules if not _reads_a_record(rule.expr)]


def _reads_a_record(expr: str) -> bool:
    """True when ``expr`` selects a recording rule (``level:metric:op``) rather than a raw series."""
    return any(":" in token for token in _selector_names(expr))


def _selector_names(expr: str) -> list[str]:
    """The series names ``expr`` selects: each name directly before a ``{`` or ``[``."""
    names: list[str] = []
    word = ""
    for char in expr:
        if char.isalnum() or char in "_:":
            word += char
            continue
        if char in "{[" and word and not word[0].isdigit():
            names.append(word)
        if not char.isspace():
            word = ""
    return names


def has_own_queries(slo: SLODefinition) -> bool:
    """True when the SLO declares its own total query and a good or bad one.

    nthlayer-common fills these from OpenSLO's ratioMetric or the legacy
    indicators[].success_ratio, and refuses good and bad together.
    """
    return bool(slo.total_query) and bool(slo.good_query or slo.bad_query)


def _ratio(numerator: str, denominator: str, *, on: str | None = None) -> str:
    """``numerator / (denominator > 0)``: absent when there is nothing to divide by.

    ``> 0`` drops a zero denominator, so no traffic gives no sample instead
    of 0/0 = NaN; a missing denominator gives no sample either. One
    behaviour for both, stated in the expression (opensrm-r0bx). ``on``
    names the labels to pair on when the two sides carry different ones.
    """
    if not on:
        return guarded_ratio(numerator, denominator)
    return f"{numerator} / on({on}) ({denominator} > 0)"


def _label_value(value: str) -> str:
    """``value`` escaped as a PromQL string (backslash, then double quote),
    as nthlayer-common's ``window_increase`` escapes the terms' selectors, so
    the ratio selects the series those terms were recorded under."""
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _or_zero(numerator: str, denominator: str) -> str:
    """``numerator``, or zero where only ``denominator`` has a series.

    A count of failures (or of successes) has no series until the first one
    happens; without this the ratio would be absent under healthy traffic.
    The two sides must leave the same labels (here both are bare ``sum()``).
    Whether there is traffic at all is ``_ratio``'s question, not this one's.
    """
    return f"({numerator} or (0 * {denominator}))"


def _slo_selector(record: str, service: str, slo_name: str) -> str:
    """``record{service="...",slo="..."}``, as every SLO rule here selects."""
    return f'{record}{{service="{service}",slo="{slo_name}"}}'


def _latency_percentile_rules(service: str, slo_name: str) -> list[RecordingRule]:
    """p50/p95/p99 of the service's request duration, for dashboards and for
    workers' correlate (which reads p99). They hold no SLO bound."""
    return [
        RecordingRule(
            record=f"slo:http_request_duration_seconds:p{int(quantile * 100)}",
            expr=(
                f"histogram_quantile({quantile}, "
                f'rate(http_request_duration_seconds_bucket{{service="{service}"}}[5m]))'
            ),
            labels={
                "service": service,
                "slo": slo_name,
            },
        )
        for quantile in [0.50, 0.95, 0.99]
    ]


def budget_skip_reason(slo: SLODefinition) -> str | None:
    """Why ``slo`` must get no error budget, or None when it may have one.

    Applies to every manifest format. (a) An objective outside [50, 100)
    is not a usable success percentage; it catches srm/v1 error_rate
    targets, which are maxima. (b) A canned latency SLO with no declared
    threshold_ms counts requests under a guessed bound: srm/v1 keeps the
    bound in its target, a v2 SLO without the
    opensrm.nthlayer.io/latency-threshold annotation (CORE §4.2.1,
    opensrm-8jpp) declares none, and a legacy SLO need not declare one.
    An SLO with its own queries is exempt from (b): its bound is in the
    good query.
    Writing no budget is better than writing a wrong one: a reader treats
    a missing series as no data.

    TODO(opensrm-t13c): drop (a)'s error_rate case and (b)'s srm/v1 case
    once common converts srm/v1 targets.
    """
    # opensrm-t13c: a request-ratio objective is a success percentage. Under
    # 50 it is not one -- srm/v1 error_rate targets are MAXIMUM error rates
    # (0.1 means at most 0.1% errors) -- and 100 or more leaves no budget
    # to divide by.
    if not 50 <= slo.target < 100:
        return "objective_not_a_success_percentage"
    # A canned latency ratio counts requests under a bound; without one the
    # manifest declared (threshold_ms), the builder falls back to the target
    # (srm/v1 writes the bound there, opensrm-t13c) or to 500ms (a v2 SLO
    # without the latency-threshold annotation, opensrm-8jpp, or a legacy
    # SLO that declares no threshold_ms). A budget on a guessed bound is
    # confidently wrong. An SLO with its own queries carries its bound in
    # the good query.
    if slo_kind(slo) == "latency" and slo.threshold_ms is None and not has_own_queries(slo):
        return "latency_bound_not_declared"
    return None


def _error_budget_rules(
    service: str, slo: SLODefinition, ratio_selector: str
) -> list[RecordingRule]:
    """The error budget remaining for one SLO, from its GOOD ratio, or none.

    Every path writes its budget here, so the formula, the labels and the
    guard against unusable targets (``budget_skip_reason``) live once.
    The name is nthlayer-common's contract, which measure, correlate and
    drift read back (opensrm-h0at); the label keys must stay the
    contract's labels, pinned by
    test_error_budget_rule_follows_the_shared_contract. ``ratio_selector``
    must evaluate to the fraction of good events, 0-1.
    """
    reason = budget_skip_reason(slo)
    if reason is not None:
        # info, not debug: the CLI shows info with -v, so an operator can find
        # out why an SLO has no budget (opensrm-5ojq). Not warning: a skip is
        # by design, and would print on every run.
        logger.info(
            "error budget skipped",
            component="recording_rules",
            service=service,
            slo=slo.name,
            reason=reason,
            target=slo.target,
        )
        return []
    objective = slo.target
    return [
        RecordingRule(
            record=ERROR_BUDGET_REMAINING.metric,
            expr=f"1 - ((1 - {ratio_selector}) / (1 - {objective / 100}))",
            labels={
                "service": service,
                "slo": slo.name,
                "objective": str(objective),
            },
        )
    ]


def _add_unique(group: RecordingRuleGroup, rule: RecordingRule) -> None:
    """Add ``rule`` unless an identical one is already there.

    §5.5 lets a manifest repeat a threshold type; two identical rules in one
    group would write the same series twice.
    """
    if rule not in group.rules:
        group.add_rule(rule)


def bound_comparison_value(bounds: dict[str, float | str], name: str) -> float:
    """A declared bound as the rules compare it: a Ratio as declared, a Duration in seconds (E2).

    Its ``str()`` is the ``target`` label of the bound's recording rule.
    """
    kind = next((kinds[name] for kinds in THRESHOLD_BOUNDS.values() if name in kinds), None)
    if kind is None:
        raise KeyError(f"unknown threshold bound {name!r}")
    if kind == DURATION:
        seconds = _bound_seconds(bounds, name)
        if seconds is None:
            raise KeyError(name)
        return seconds
    return float(bounds[name])


def _bound_seconds(bounds: dict[str, float | str], name: str) -> float | None:
    """A declared Duration bound in seconds (E2), or None when undeclared."""
    value = bounds.get(name)
    if value is None:
        return None
    # A Duration string such as "1h" (validated by common); a float here
    # must fail loudly, not stringify to "3600.0".
    if not isinstance(value, str):
        raise TypeError(f"{name} is not a Duration: {value!r}")
    return duration_seconds(value)
