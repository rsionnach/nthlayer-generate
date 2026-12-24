"""generate's reversal_rate rules are nthlayer-common's judgment ratio contract (opensrm-wo62.3).

workers' measure queries ``judgment_ratio_query``; generate records
``judgment_ratio_terms`` and divides the recorded series with
``guarded_ratio``. These pin that the rules ARE those expressions, so the two
repos cannot drift; what the expressions evaluate to is
test_recording_rules_evaluated.py's (promtool).

Fixture provenance: examples/opensrm/ai-gate.reliability.yaml (srm/v1,
service fraud-detector, reversal_rate over 7d), loaded unmodified, and the
same file with its reversal_rate window replaced by values the srm/v1 parser
takes unchecked (nthlayer-common's test_judgment_ratios.py loads them too)
but the contract refuses. Three windows break schema.json's Duration
(``^[0-9]+(ms|s|m|h|d|w)$``); ``0d`` matches it and is refused by the
contract's own rule that a window is longer than zero (a range vector needs a
positive range). A v2 refusal is not covered: no v2 reversal_rate example
loads here (the spec's examples use ``$ref``).
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
import structlog
import yaml
from nthlayer_common.manifest import (
    guarded_ratio,
    judgment_ratio_query,
    judgment_ratio_terms,
    load_manifest,
)

from nthlayer_generate.generators.slo_not_evaluable_alerts import (
    build_slo_not_evaluable_alerts,
)
from nthlayer_generate.recording_rules import build_recording_rules_from_manifest

AI_GATE = Path(__file__).resolve().parents[1] / "examples" / "opensrm" / "ai-gate.reliability.yaml"
SERVICE = "fraud-detector"
RATIO_RECORD = "ai_gate:reversal_rate:ratio"


def _rules(manifest) -> dict[str, str]:
    return {
        rule.record: rule.expr
        for group in build_recording_rules_from_manifest(manifest)
        for rule in group.rules
    }


def _ai_gate_with_window(tmp_path: Path, window: object, name: object = SERVICE) -> Path:
    doc = yaml.safe_load(AI_GATE.read_text())
    assert doc["spec"]["slos"]["reversal_rate"]["window"] == "7d"
    assert doc["metadata"]["name"] == SERVICE
    doc["spec"]["slos"]["reversal_rate"]["window"] = window
    doc["metadata"]["name"] = name
    path = tmp_path / "ai-gate.reliability.yaml"
    path.write_text(yaml.safe_dump(doc))
    return path


def test_the_shipped_example_has_a_reversal_rate_over_7d():
    manifest = load_manifest(AI_GATE, suppress_deprecation_warning=True)
    (slo,) = [s for s in manifest.slos if s.judgment_type == "reversal_rate"]
    assert (manifest.name, slo.window) == (SERVICE, "7d")


def test_the_reversal_rules_are_the_contract_terms():
    rules = _rules(load_manifest(AI_GATE, suppress_deprecation_warning=True))
    reversed_expr, decisions_expr = judgment_ratio_terms("reversal_rate", SERVICE, "7d")
    assert rules["ai_gate:decisions_reversed:7d"] == reversed_expr
    assert rules["ai_gate:decisions_total:7d"] == decisions_expr


def test_the_ratio_rule_divides_the_recorded_terms_with_guarded_ratio():
    rules = _rules(load_manifest(AI_GATE, suppress_deprecation_warning=True))
    assert rules[RATIO_RECORD] == guarded_ratio(
        f'ai_gate:decisions_reversed:7d{{service="{SERVICE}"}}',
        f'ai_gate:decisions_total:7d{{service="{SERVICE}"}}',
    )


def test_inlining_the_recorded_terms_gives_the_query_workers_runs():
    # The recorded chain and workers' one query are the same expression.
    rules = _rules(load_manifest(AI_GATE, suppress_deprecation_warning=True))
    inlined = rules[RATIO_RECORD]
    for record in ("ai_gate:decisions_reversed:7d", "ai_gate:decisions_total:7d"):
        inlined = inlined.replace(f'{record}{{service="{SERVICE}"}}', rules[record])
    assert inlined == judgment_ratio_query("reversal_rate", SERVICE, "7d")


@pytest.mark.parametrize("window", ["1h30m", "0d", "P7D", 30])
def test_a_window_the_contract_refuses_gets_no_rules_and_a_warning(tmp_path, window):
    manifest = load_manifest(
        _ai_gate_with_window(tmp_path, window), suppress_deprecation_warning=True
    )
    with structlog.testing.capture_logs() as logs:
        rules = _rules(manifest)
    assert RATIO_RECORD not in rules
    assert not [
        r
        for r in rules
        if r.startswith(("ai_gate:decisions_total:", "ai_gate:decisions_reversed:"))
    ]
    (warning,) = [e for e in logs if e["event"] == "judgment SLO has no rules"]
    assert warning["log_level"] == "warning"
    assert (warning["service"], warning["window"]) == (SERVICE, window)
    # srm/v1 names a judgment SLO by its type; the warning names both.
    assert (warning["slo"], warning["judgment_type"]) == ("reversal_rate", "reversal_rate")
    # The other judgment SLO is unaffected.
    assert "ai_gate:high_confidence_failure:ratio" in rules


def test_a_refused_window_still_gets_its_not_evaluable_alert(tmp_path):
    # The alert watches the ratio record no rule writes, so it fires.
    manifest = load_manifest(
        _ai_gate_with_window(tmp_path, "1h30m"), suppress_deprecation_warning=True
    )
    alerts = build_slo_not_evaluable_alerts(manifest)
    assert [a for a in alerts if a.labels["slo"] == "reversal_rate" and RATIO_RECORD in a.expr]


def test_a_name_the_contract_refuses_gets_no_reversal_rules(tmp_path):
    # srm/v1 loads metadata.name 123 as an int, unchecked.
    manifest = load_manifest(
        _ai_gate_with_window(tmp_path, "7d", 123), suppress_deprecation_warning=True
    )
    assert manifest.name == 123
    with structlog.testing.capture_logs() as logs:
        rules = _rules(manifest)
    assert RATIO_RECORD not in rules
    assert [e for e in logs if e["event"] == "judgment SLO has no rules"]


def test_the_ratio_selects_the_series_its_escaped_terms_record(tmp_path):
    # A quote is printable, so the contract builds it, escaped; the ratio
    # must select the same label value, escaped the same way.
    name = 'fraud"detector'
    manifest = load_manifest(
        _ai_gate_with_window(tmp_path, "7d", name), suppress_deprecation_warning=True
    )
    rules = _rules(manifest)
    assert rules[RATIO_RECORD] == guarded_ratio(
        'ai_gate:decisions_reversed:7d{service="fraud\\"detector"}',
        'ai_gate:decisions_total:7d{service="fraud\\"detector"}',
    )
    assert (
        rules["ai_gate:decisions_total:7d"] == judgment_ratio_terms("reversal_rate", name, "7d")[1]
    )


def test_the_warning_names_the_slo_not_only_its_type(tmp_path):
    # v2 names a judgment SLO freely; the warning must say which one.
    manifest = load_manifest(
        _ai_gate_with_window(tmp_path, "1h30m"), suppress_deprecation_warning=True
    )
    manifest.slos = [
        dataclasses.replace(s, name="refund-reversals") if s.judgment_type == "reversal_rate" else s
        for s in manifest.slos
    ]
    with structlog.testing.capture_logs() as logs:
        _rules(manifest)
    (warning,) = [e for e in logs if e["event"] == "judgment SLO has no rules"]
    assert (warning["slo"], warning["judgment_type"]) == ("refund-reversals", "reversal_rate")
