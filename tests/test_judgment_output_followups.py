"""Judgment output follow-ups that no golden can see (opensrm-bof2).

The goldens pin the alerts, docs and console text these changes produce.
Two changes leave every golden as it is: threshold alerts now go through
``validate_and_fix``, which alters none of today's threshold alerts, and an
unknown bound is now a ``KeyError`` naming it, which no parsed manifest can
reach. These tests are the only ones that see them.

The manifest is the spec's ``spec/v2/examples/judgment-thresholds/single-bounds.yaml``
(opensrm), inlined: no manifest in this repo declares a threshold.
"""

from __future__ import annotations

import warnings
from pathlib import Path

import pytest
from nthlayer_common.manifest import load_manifest

from nthlayer_generate.alerts import AlertRule
from nthlayer_generate.generators.alerts import generate_alerts_from_manifest
from nthlayer_generate.generators.judgment_threshold_alerts import (
    build_judgment_threshold_alerts,
)
from nthlayer_generate.recording_rules.manifest_builder import bound_comparison_value

SINGLE_BOUNDS = """\
apiVersion: opensrm.nthlayer.io/v2
kind: ServiceManifest
metadata:
  name: triage-agent
  labels:
    tier: critical
spec:
  owner:
    group: group:default/risk
  service:
    name: triage-agent
    type: ai-gate
  judgment_threshold:
    - type: feedback_latency
      bounds:
        maximum_p90: 24h
    - type: calibration
      measurement:
        bins: 10
        window: 30d
      bounds:
        maximum_expected_calibration_error: 0.03
"""


@pytest.fixture
def manifest(tmp_path: Path):
    path = tmp_path / "triage-agent.reliability.yaml"
    path.write_text(SINGLE_BOUNDS, encoding="utf-8")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return load_manifest(path)


def test_threshold_alerts_go_through_validate_and_fix(manifest, monkeypatch) -> None:
    validated: list[str] = []
    original = AlertRule.validate_and_fix

    def spy(self: AlertRule):
        validated.append(self.name)
        return original(self)

    monkeypatch.setattr(AlertRule, "validate_and_fix", spy)
    expected = [a.name for a in build_judgment_threshold_alerts(manifest)]
    # Two bounds, a Breach and a NotEvaluable each.
    assert len(expected) == 4

    generate_alerts_from_manifest(manifest, quiet=True)

    assert [n for n in validated if n in set(expected)] == expected


def test_an_unknown_bound_is_a_keyerror_naming_it() -> None:
    # Not the bare ValueError a failed one-element unpack used to raise.
    with pytest.raises(KeyError, match="unknown threshold bound 'maximum_p99'"):
        bound_comparison_value({"maximum_p99": "1h"}, "maximum_p99")
