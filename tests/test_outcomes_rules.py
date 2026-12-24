"""generate's outcomes recording rules (opensrm-90xp).

The outcomes judgment SLO is recorded from nthlayer-common's judgment ratio
contract, as reversal_rate is: incorrect outcomes over correct or incorrect
ones (OPENSRM-TELEMETRY-ADDENDUM-v2 §4.5), so a decision awaiting its
outcome, or resolved ``indeterminate``, is in neither count. Rob's rulings,
2026-12-18: the ratio record holds the incorrect rate, and its ``target``
label is the ceiling on it, one minus the declared ``desired_outcome_rate``
(the unit rule of opensrm-s7y3). An outcomes SLO that declares its own
indicator query is measured by that query, so the contract ratio is not
recorded for it.

Fixture provenance: ``V2_MANIFEST`` is the required part of opensrm's
``spec/v2/examples/services/ai-gate.yaml`` (as in
test_judgment_ratio_target_label.py) with one inline ``judgment_slo`` item,
the body of ``spec/v2/examples/judgment-slos/04-outcomes.yaml`` copied
verbatim (``outcome_signal`` retrospective-analysis over 1h,
``desired_outcome_rate: 0.9``) except its ``service``, which CORE §5.1 makes
optional on a listed item and requires to be the manifest's own; it declares no ``measurement.window``, so
nthlayer-common's v2 parser gives it its 30d default. ``OWN_QUERY_V1`` is the
front door's ``demo/specs/r5-gate.yaml`` outcomes SLO, its identity and SLO
copied verbatim (the shape that declares its own indicator query; srm/v1 is
the only format whose judgment SLOs carry one); without its query it is the
v1 case of the target label. ``FRAUD_DETECT`` is this repo's
``tests/fixtures/demo_specs/fraud-detect.yaml``. The input series are §4.5's
``nthlayer_outcomes_total`` with N3's ``service`` (the manifest's
metadata.name) and §4.3's ``outcome_value`` values ``correct``,
``incorrect`` and ``indeterminate``, the label the front door's collector
config writes, which writes ``unknown`` when an event has no value.
"""

from __future__ import annotations

import warnings
from pathlib import Path
from typing import Any

import pytest
import yaml
from nthlayer_common.manifest import (
    ReliabilityManifest,
    SourceFormat,
    guarded_ratio,
    judgment_ratio_terms,
    load_manifest,
)

from nthlayer_generate.generators.slo_not_evaluable_alerts import (
    build_slo_not_evaluable_alerts,
)
from nthlayer_generate.recording_rules import build_recording_rules_from_manifest
from nthlayer_generate.recording_rules.manifest_builder import slo_value_series
from nthlayer_generate.validation.promtool import run_rule_tests

V2_MANIFEST = """\
apiVersion: opensrm.nthlayer.io/v2
kind: ServiceManifest
metadata:
  name: refund-approver
  namespace: default
  labels:
    domain: commerce
    tier: critical
spec:
  owner:
    group: "group:default/trust-and-safety"
  service:
    name: refund-approver
    type: ai-gate
  judgment_slo:
    - judgment_type: outcomes
      outcome_signal:
        source: retrospective-analysis
        window: 1h
      target:
        desired_outcome_rate: 0.9
"""

OWN_QUERY_V1 = """\
apiVersion: srm/v1
kind: ServiceReliabilityManifest
metadata:
  name: r5-gate
  team: nthlayer
  tier: standard
spec:
  type: ai-gate
  slos:
    outcomes:
      target: 95
      window: 30d
      indicator:
        query: >-
          1 - (
            (sum(nthlayer_outcomes_total{service="r5-gate",outcome_value="incorrect"}) or vector(0))
            / clamp_min(sum(nthlayer_decisions_total{service="r5-gate",decision_type="gate",decision_value="pass"}), 1)
          )
"""

# This repo's srm/v1 fixture of a reversal_rate SLO with its own indicator
# query (the demo's fraud-detect), loaded unmodified.
FRAUD_DETECT = Path(__file__).resolve().parent / "fixtures" / "demo_specs" / "fraud-detect.yaml"

SERVICE = "refund-approver"
WINDOW = "30d"
RATIO = "ai_gate:outcomes:ratio"
INCORRECT = f"ai_gate:outcomes_incorrect:{WINDOW}"
RESOLVED = f"ai_gate:outcomes_resolved:{WINDOW}"


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "manifest.yaml"
    path.write_text(text)
    return path


def _v2(tmp_path: Path, text: str = V2_MANIFEST) -> ReliabilityManifest:
    manifest = load_manifest(_write(tmp_path, text))
    assert manifest.source_format == SourceFormat.OPENSRM_V2
    (slo,) = manifest.get_judgment_slos()
    assert (slo.judgment_type, slo.window) == ("outcomes", WINDOW)
    return manifest


def _own_query(tmp_path: Path) -> ReliabilityManifest:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        manifest = load_manifest(_write(tmp_path, OWN_QUERY_V1), suppress_deprecation_warning=True)
    (slo,) = manifest.get_judgment_slos()
    assert slo.judgment_type == "outcomes" and slo.indicator_query
    return manifest


def _rules(manifest: ReliabilityManifest) -> dict[str, Any]:
    return {
        rule.record: rule
        for group in build_recording_rules_from_manifest(manifest)
        for rule in group.rules
    }


def test_the_terms_are_the_contract(tmp_path):
    rules = _rules(_v2(tmp_path))
    incorrect, resolved = judgment_ratio_terms("outcomes", SERVICE, WINDOW)
    assert rules[INCORRECT].expr == incorrect
    assert rules[RESOLVED].expr == resolved
    selector = f'{{service="{SERVICE}"}}'
    assert rules[RATIO].expr == guarded_ratio(INCORRECT + selector, RESOLVED + selector)


def test_the_target_label_is_the_ceiling_on_the_incorrect_rate(tmp_path):
    # desired_outcome_rate 0.9 allows an incorrect rate of 0.1 (Rob, 2026-12-18).
    labels = _rules(_v2(tmp_path))[RATIO].labels
    assert labels == {"service": SERVICE, "target": "0.1", "slo": "outcomes"}


@pytest.mark.parametrize(
    ("declared", "label"),
    [
        ("0.95", "0.05"),
        ("0.999", "0.001"),
        ("1", "0.0"),
        ("0", "1.0"),
        ("0.123456789012", "0.876543210988"),
    ],
)
def test_the_ceiling_is_exact_to_twelve_places(tmp_path, declared, label):
    # 0 and 1 are the Ratio range's ends; 0.95 and 0.999 round-trip through
    # the 0-100 floor inexactly as floats.
    doc = yaml.safe_load(V2_MANIFEST)
    doc["spec"]["judgment_slo"][0]["target"]["desired_outcome_rate"] = yaml.safe_load(declared)
    assert _rules(_v2(tmp_path, yaml.safe_dump(doc)))[RATIO].labels["target"] == label


def test_the_ratio_is_watched_for_silence(tmp_path):
    manifest = _v2(tmp_path)
    (slo,) = manifest.get_judgment_slos()
    assert slo_value_series(manifest) == [(slo.name, f'{RATIO}{{service="{SERVICE}"}}')]
    alerts = build_slo_not_evaluable_alerts(manifest)
    assert [a.labels["slo"] for a in alerts if RATIO in a.expr] == [slo.name]


def test_an_slo_with_its_own_query_gets_no_contract_rules(tmp_path):
    manifest = _own_query(tmp_path)
    records = set(_rules(manifest))
    assert not {RATIO, INCORRECT, RESOLVED} & records
    assert not [name for name, _ in slo_value_series(manifest) if name == "outcomes"]


def test_another_judgment_type_with_its_own_query_keeps_its_contract_rules():
    # The skip is for outcomes only (Rob, 2026-12-18): reversal_rate is
    # recorded and watched whatever its indicator query.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        manifest = load_manifest(FRAUD_DETECT, suppress_deprecation_warning=True)
    (slo,) = [s for s in manifest.get_judgment_slos() if s.judgment_type == "reversal_rate"]
    assert slo.indicator_query
    assert "ai_gate:reversal_rate:ratio" in _rules(manifest)
    assert (slo.name, 'ai_gate:reversal_rate:ratio{service="fraud-detect"}') in slo_value_series(
        manifest
    )


def test_srm_v1_writes_its_target_as_declared(tmp_path):
    # v1 is deprecated (Rob, 2026-12-15): its label is not normalised. The
    # r5-gate shape without its indicator query.
    doc = yaml.safe_load(OWN_QUERY_V1)
    del doc["spec"]["slos"]["outcomes"]["indicator"]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        manifest = load_manifest(
            _write(tmp_path, yaml.safe_dump(doc)), suppress_deprecation_warning=True
        )
    assert manifest.source_format == SourceFormat.SRM_V1
    assert _rules(manifest)[RATIO].labels["target"] == "95.0"


def test_a_window_the_contract_refuses_gets_no_rules(tmp_path):
    doc = yaml.safe_load(V2_MANIFEST)
    doc["spec"]["judgment_slo"][0]["measurement"] = {"window": "1h30m"}
    manifest = load_manifest(_write(tmp_path, yaml.safe_dump(doc)))
    assert not {RATIO, INCORRECT, RESOLVED} & set(_rules(manifest))


# --- what the rules evaluate to (promtool) ----------------------------------

EVAL_TIME = "59m"


def _outcomes(value: str, per_minute: int) -> dict[str, str]:
    return {
        "series": f'nthlayer_outcomes_total{{service="{SERVICE}",outcome_value="{value}"}}',
        "values": f"0+{per_minute}x60",
    }


def _evaluate(manifest, series, samples):
    groups = [group.to_dict() for group in build_recording_rules_from_manifest(manifest)]
    test = {"expr": f"sum({RATIO})", "eval_time": EVAL_TIME, "exp_samples": samples}
    result = run_rule_tests(
        groups, [{"interval": "1m", "input_series": series, "promql_expr_test": [test]}]
    )
    assert result.passed, f"{result.status.value}: {result.reason}\n{result.output}"


def test_indeterminate_is_in_neither_count(tmp_path):
    # 15 correct and 5 incorrect a minute, and 30 indeterminate that must not
    # dilute the rate: 5 / 20.
    _evaluate(
        _v2(tmp_path),
        [_outcomes("correct", 15), _outcomes("incorrect", 5), _outcomes("indeterminate", 30)],
        [{"labels": "{}", "value": 0.25}],
    )


def test_only_correct_outcomes_is_a_zero_rate(tmp_path):
    _evaluate(_v2(tmp_path), [_outcomes("correct", 10)], [{"labels": "{}", "value": 0}])


def test_no_resolved_outcome_leaves_the_ratio_absent(tmp_path):
    # Only indeterminate outcomes: nothing to divide by, so no sample, not 0.
    _evaluate(_v2(tmp_path), [_outcomes("indeterminate", 10)], [])


def test_only_incorrect_outcomes_is_a_rate_of_one(tmp_path):
    _evaluate(_v2(tmp_path), [_outcomes("incorrect", 4)], [{"labels": "{}", "value": 1}])


def test_an_outcome_value_outside_the_addendum_is_in_neither_count(tmp_path):
    # The collector writes `unknown` for an event without nthlayer.outcome.value.
    _evaluate(
        _v2(tmp_path),
        [_outcomes("correct", 9), _outcomes("incorrect", 1), _outcomes("unknown", 40)],
        [{"labels": "{}", "value": 0.1}],
    )
