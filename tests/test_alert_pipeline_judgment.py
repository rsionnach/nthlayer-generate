"""The alert pipeline leaves judgment SLOs out of its budgets (opensrm-krwu).

nthlayer-common types every judgment SLO ``availability`` (its indicator is a
rate, opensrm-5r2q), so selecting by kind alone picked them up: the pipeline
built an error budget and evaluated alert rules for a reversal-rate maximum
as if it were an uptime floor. The recording rules (get_standard_slos) and
measure leave judgment SLOs out of the budget path; the pipeline now does too
(Rob, 2026-12-19, as opensrm-wdhy did for simulate).

Fixture provenance: the OpenSRM spec's v2 service-manifest-full.yaml, which
declares two classical SLOs (availability, latency) and two judgment SLOs
(reversal_rate, high_confidence_failure) under the spec's judgment section.
"""

from __future__ import annotations

import dataclasses

from golden._corpus import V2_EXAMPLES
from nthlayer_common.manifest import load_manifest

from nthlayer_generate.slos.pipeline import AlertPipeline

FULL = V2_EXAMPLES / "service-manifest-full.yaml"


def test_the_fixture_exists() -> None:
    assert FULL.is_file(), FULL


def test_judgment_slos_get_no_budget_and_no_rules() -> None:
    manifest = load_manifest(FULL, suppress_deprecation_warning=True)
    judgment = {s.name for s in manifest.slos if s.is_judgment_slo()}
    classical = {s.name for s in manifest.slos if not s.is_judgment_slo()}
    # Non-vacuous: the manifest holds both, and the judgment SLOs are typed
    # availability, the kind the pipeline budgets.
    assert judgment == {"payment-service-reversal_rate", "payment-service-hcf"}
    assert classical == {"payment-availability", "payment-latency-p99"}
    assert {s.slo_type for s in manifest.slos if s.is_judgment_slo()} == {"availability"}

    result = AlertPipeline(dry_run=True).evaluate_service(manifest, simulate_burn_pct=90)

    budgeted = {b.slo_id.removeprefix(f"{manifest.name}-") for b in result.budgets}
    assert budgeted == classical
    assert result.budgets_evaluated == 2
    assert not any(e.slo_id.removeprefix(f"{manifest.name}-") in judgment for e in result.events)


def test_a_manifest_of_judgment_slos_only_gets_no_budget_and_no_error() -> None:
    # As a manifest of custom SLOs only (opensrm-onc6): nothing to budget is
    # not an error; "No SLOs defined" means the manifest declares none.
    full = load_manifest(FULL, suppress_deprecation_warning=True)
    manifest = dataclasses.replace(full, slos=[s for s in full.slos if s.is_judgment_slo()])
    assert len(manifest.slos) == 2

    result = AlertPipeline(dry_run=True).evaluate_service(manifest, simulate_burn_pct=90)

    assert (result.budgets, result.events, result.errors) == ([], [], [])
    assert result.rules_evaluated == 0
