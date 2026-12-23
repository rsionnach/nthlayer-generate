"""The alerts generate writes from a manifest carry its runbook (opensrm-eti7).

validate-metadata --strict requires a ``runbook_url`` annotation. The manifest
declares one (v2: the ``opensrm.nthlayer.io/runbook`` annotation, read into
``ownership.runbook``), but SLONotEvaluable and the judgment-threshold alerts
did not carry it, so generate's own output failed generate's own strict check.
The input is the spec's committed v2 migration example, which declares a runbook.
"""

from __future__ import annotations

import warnings
from pathlib import Path

import pytest
import yaml
from nthlayer_common.manifest import ReliabilityManifest, load_manifest

from nthlayer_generate.generators.alerts import generate_alerts_from_manifest
from nthlayer_generate.validation.metadata import (
    HasRequiredAnnotations,
    MetadataValidator,
    ValidRunbookUrl,
)

from ._corpus import V2_EXAMPLES

API_FULL_V2 = V2_EXAMPLES / "migration" / "api-full-v2.yaml"
RUNBOOK_KEY = "opensrm.nthlayer.io/runbook"


@pytest.fixture(scope="module")
def manifest() -> ReliabilityManifest:
    assert API_FULL_V2.is_file(), "the spec's migration example moved: this must not skip"
    declared = yaml.safe_load(API_FULL_V2.read_text())["metadata"]["annotations"][RUNBOOK_KEY]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        loaded = load_manifest(API_FULL_V2)
    assert loaded.ownership is not None and loaded.ownership.runbook == declared
    return loaded


def test_slo_not_evaluable_alerts_pass_strict_on_the_runbook(
    manifest: ReliabilityManifest, tmp_path: Path
) -> None:
    out = tmp_path / "alerts.yaml"
    alerts = generate_alerts_from_manifest(manifest, output_file=out, quiet=True)
    not_evaluable = [a for a in alerts if a.name == "SLONotEvaluable"]
    assert not_evaluable, "the example records SLO values, so it has NotEvaluable alerts"
    assert {a.annotations["runbook_url"] for a in not_evaluable} == {manifest.ownership.runbook}

    result = MetadataValidator.strict().validate_file(out)
    assert result.rules_checked >= len(not_evaluable)
    runbook_issues = [
        i
        for i in result.issues
        if i.rule_name == "SLONotEvaluable"
        and i.validator in {HasRequiredAnnotations.name, ValidRunbookUrl.name}
    ]
    assert runbook_issues == []


def test_no_declared_runbook_adds_no_runbook_url(
    manifest: ReliabilityManifest, tmp_path: Path
) -> None:
    manifest.ownership.runbook = None
    try:
        alerts = generate_alerts_from_manifest(manifest, quiet=True)
    finally:
        manifest.ownership.runbook = yaml.safe_load(API_FULL_V2.read_text())["metadata"][
            "annotations"
        ][RUNBOOK_KEY]
    assert [a for a in alerts if "runbook_url" in a.annotations] == []
