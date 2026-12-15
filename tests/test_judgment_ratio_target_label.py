"""The ``target`` label on generate's judgment ratio records (opensrm-s7y3).

Rob's ruling, 2026-12-15: in an OpenSRM v2 manifest the label is the declared
ceiling, a fraction in the unit of the ratio the record holds. The v2 parser
stores that ceiling complemented, as a 0-100 SLI floor (0.05 becomes 95.0), so
before this the label read ``"95.0"``. srm/v1 is being deprecated and keeps
writing its target as declared.

Fixture provenance: ``V2_MANIFEST`` embeds two ``kind: JudgmentSLO``
documents, as OPENSRM-CORE-v2 §5 allows ("Judgment SLO documents can be
embedded in a service manifest's judgment_slo block"), copied verbatim from
opensrm's ``spec/v2/examples/judgment-slos/01-reversal-rate.yaml``
(``maximum_reversal_rate: 0.05`` over 7d) and ``02-high-confidence-failure.yaml``
(``maximum_failure_rate: 0.02`` over 30d). The manifest around them is the
required part of ``spec/v2/examples/services/ai-gate.yaml``, renamed to the
first document's service. That example's own inline entries are bare
``JudgmentSLOSpec`` bodies, which the schema allows and nthlayer-common does not
parse yet (opensrm-a742), so they are not used. The declared values in
``DECLARED`` are Ratios in the range OPENSRM-CORE-v2 types these fields with
(``[0, 1]``, both ends included), with up to 12 decimal places. The srm/v1
case is this repo's ``examples/opensrm/ai-gate.reliability.yaml``, loaded unmodified.
"""

from __future__ import annotations

import warnings
from pathlib import Path

import pytest
import yaml
from nthlayer_common.manifest import SourceFormat, load_manifest

from nthlayer_generate.recording_rules import build_recording_rules_from_manifest

V2_MANIFEST = """\
apiVersion: opensrm.nthlayer.io/v2
kind: ServiceManifest
metadata:
  name: triage-agent
  namespace: default
  labels:
    domain: commerce
    tier: critical
spec:
  owner:
    group: "group:default/trust-and-safety"
  service:
    name: triage-agent
    type: ai-gate
  judgment_slo:
    - apiVersion: opensrm.nthlayer.io/v2
      kind: JudgmentSLO
      metadata:
        name: triage-agent-reversal-rate
        namespace: default
      spec:
        service: triage-agent
        judgment_type: reversal_rate
        measurement:
          window: 7d
          source: lineage
        target:
          maximum_reversal_rate: 0.05
        breach_actions:
          - notify: "group:default/sre-payments"
          - create_case:
              priority: P2
    - apiVersion: opensrm.nthlayer.io/v2
      kind: JudgmentSLO
      metadata:
        name: investigation-agent-hcf
        namespace: default
      spec:
        service: investigation-agent
        judgment_type: high_confidence_failure
        measurement:
          confidence_threshold: 0.9
          window: 30d
        target:
          maximum_failure_rate: 0.02
"""

V1_AI_GATE = (
    Path(__file__).resolve().parents[1] / "examples" / "opensrm" / "ai-gate.reliability.yaml"
)

REVERSAL = "ai_gate:reversal_rate:ratio"
FAILURE = "ai_gate:high_confidence_failure:ratio"

# 0.05 and 0.02 are the spec example's; 0.1, 0.07 and 0.003 round-trip through
# the complement inexactly as floats (0.09999999999999998, 0.06999999999999995,
# 0.0030000000000000027); 0 and 1 are the Ratio range's ends; the last has 12
# decimal places, the most the label promises to return exactly.
DECLARED = ["0.05", "0.02", "0.1", "0.07", "0.003", "0", "1", "0.123456789012"]


def _labels(manifest) -> dict[str, dict[str, str]]:
    return {
        rule.record: rule.labels
        for group in build_recording_rules_from_manifest(manifest)
        for rule in group.rules
    }


def _load_v2(tmp_path: Path, text: str = V2_MANIFEST):
    path = tmp_path / "ai-gate.yaml"
    path.write_text(text)
    manifest = load_manifest(path)
    assert manifest.source_format == SourceFormat.OPENSRM_V2
    return manifest


def test_the_v2_example_labels_its_records_with_the_declared_ceilings(tmp_path):
    labels = _labels(_load_v2(tmp_path))
    assert labels[REVERSAL]["target"] == "0.05"
    assert labels[FAILURE]["target"] == "0.02"


def test_the_v2_parser_still_stores_the_complement(tmp_path):
    """The label is a conversion, not a reread: the model holds the floor."""
    manifest = _load_v2(tmp_path)
    targets = {slo.judgment_type: slo.target for slo in manifest.get_judgment_slos()}
    assert targets == {"reversal_rate": pytest.approx(95.0), "high_confidence_failure": 98.0}


@pytest.mark.parametrize("declared", DECLARED)
@pytest.mark.parametrize(
    ("field", "record"),
    [("maximum_reversal_rate", REVERSAL), ("maximum_failure_rate", FAILURE)],
)
def test_a_v2_label_is_the_declared_ratio_exactly(tmp_path, declared, field, record):
    doc = yaml.safe_load(V2_MANIFEST)
    for slo in doc["spec"]["judgment_slo"]:
        if field in slo["spec"]["target"]:
            slo["spec"]["target"][field] = yaml.safe_load(declared)
    label = _labels(_load_v2(tmp_path, yaml.safe_dump(doc)))[record]["target"]
    assert float(label) == float(declared)
    assert label == str(float(declared))


def test_srm_v1_keeps_its_target_as_declared():
    """v1 is deprecated (Rob, 2026-12-15): its label is not normalised."""
    # Its 0.05 and 0.01 trip TargetConventionWarning, which is not under test.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        manifest = load_manifest(V1_AI_GATE, suppress_deprecation_warning=True)
    assert manifest.source_format == SourceFormat.SRM_V1
    raw = yaml.safe_load(V1_AI_GATE.read_text())["spec"]["slos"]
    labels = _labels(manifest)
    assert labels[REVERSAL]["target"] == str(float(raw["reversal_rate"]["target"]))
    assert labels[FAILURE]["target"] == str(float(raw["high_confidence_failure"]["target"]))
