"""The Sloth spec counts only series the recording rules count (opensrm-g6je).

Both generators build their canned request selectors from core.slo_queries.
These tests read the real output of both generators for spec v2 manifests.
Every series selector Sloth reads must also be read by some recording rule,
so a selector changed in one generator and not the other goes red. The
5xx split is compared apart: for availability the recording rules count the
non-5xx requests as good where Sloth counts the 5xx as bad, the same series
split from the two sides (``SERVER_ERRORS``, ``NOT_SERVER_ERRORS``).
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from golden._corpus import V2_EXAMPLES
from nthlayer_common.manifest import load_manifest

from nthlayer_generate.core.slo_queries import NOT_SERVER_ERRORS, SERVER_ERRORS
from nthlayer_generate.generators.sloth import generate_sloth_from_manifest
from nthlayer_generate.recording_rules.manifest_builder import (
    build_recording_rules_from_manifest,
)

# Spec v2 examples whose Sloth spec holds canned SLOs: availability (5xx
# over all requests) and latency (requests under the declared bound).
MANIFESTS = [
    V2_EXAMPLES / "services" / "api.yaml",
    V2_EXAMPLES / "migration" / "api-full-v2.yaml",
]


# The range functions the two generators read series through: Sloth uses
# rate() over its window template, the recording rules increase() over the
# SLO's window or rate() over 5m.
_RANGE_FUNCTIONS = ("rate(", "increase(")


def _series(expr: str) -> set[str]:
    """The series selector each range function in ``expr`` reads (its
    argument up to the range ``[``), with the 5xx split removed."""
    found = set()
    for opener in _RANGE_FUNCTIONS:
        for part in expr.split(opener)[1:]:
            selector = part.split("[", 1)[0]
            for status in (SERVER_ERRORS, NOT_SERVER_ERRORS):
                selector = selector.replace(f",{status}", "")
            found.add(selector)
    return found


def _sloth_selectors(path: Path, out: Path) -> set[str]:
    result = generate_sloth_from_manifest(load_manifest(path), out)
    assert result.success, result.error
    assert result.output_file is not None
    spec = yaml.safe_load(result.output_file.read_text(encoding="utf-8"))
    selectors: set[str] = set()
    for slo in spec["slos"]:
        events = slo["sli"]["events"]
        for query in (events["error_query"], events["total_query"]):
            selectors |= _series(query)
    return selectors


def _recorded_selectors(path: Path) -> set[str]:
    groups = build_recording_rules_from_manifest(load_manifest(path))
    selectors: set[str] = set()
    for group in groups:
        for rule in group.rules:
            selectors |= _series(rule.expr)
    return selectors


@pytest.mark.parametrize("path", MANIFESTS, ids=lambda p: p.name)
def test_every_canned_series_sloth_reads_is_one_a_recording_rule_counts(
    path: Path, tmp_path: Path
) -> None:
    assert path.is_file(), path
    sloth = _sloth_selectors(path, tmp_path)
    # Non-vacuous: the spec reads request counts and a latency bucket.
    assert any(s.startswith("http_requests_total{") for s in sloth), sloth
    assert any("_bucket{" in s and ",le=" in s for s in sloth), sloth
    assert sloth <= _recorded_selectors(path)
