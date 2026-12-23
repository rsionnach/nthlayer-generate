"""nthlayer migrate writes opensrm.nthlayer.io/v2 (opensrm-h2zs, opensrm-m8tg).

Fixtures are legacy documents in the shape common's legacy parser reads
(nthlayer_common/manifest/parser/loader.py: service.team/tier/type,
slack_channel/email/runbook_url, metadata.labels/annotations; SLO resources
with objective, threshold_ms, indicator.query, indicators[].success_ratio;
a Dependencies resource), and the output is checked by loading it with
common's v2 loader, never by its text.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
import yaml
from nthlayer_common.manifest import SourceFormat, load_manifest

from nthlayer_generate.cli.migrate import is_ref_name, legacy_to_v2, migrate_command

LEGACY = """\
service:
  name: pay-api
  team: payments
  tier: critical
  type: api
  description: Takes payments
  slack_channel: "#payments"
  email: payments@example.com
  runbook_url: https://runbooks.example.com/pay-api
  metadata:
    labels:
      domain: commerce
    annotations:
      example.com/owner-page: https://example.com/payments

resources:
  - kind: SLO
    name: availability
    spec:
      objective: 99.95
      window: 30d
      description: Requests that do not fail
      indicators:
        - success_ratio:
            good_query: sum(rate(http_requests_total{code!~"5.."}[5m]))
            total_query: sum(rate(http_requests_total[5m]))
  - kind: SLO
    name: latency-p95
    spec:
      objective: 99.0
      window: 30d
      indicator:
        type: latency
        percentile: 95
        threshold_ms: 500
  - kind: Dependencies
    name: upstream
    spec:
      databases:
        - name: pay-db
          type: postgresql
          criticality: high
"""


def _migrate(tmp_path: Path, text: str = LEGACY) -> Path:
    source = tmp_path / "pay-api.yaml"
    source.write_text(text, encoding="utf-8")
    out = tmp_path / "out"
    assert migrate_command(str(source), output_dir=str(out)) == 0
    return out / "pay-api.reliability.yaml"


def test_migrate_writes_a_manifest_that_loads_as_v2(tmp_path: Path) -> None:
    manifest = load_manifest(_migrate(tmp_path))
    assert manifest.source_format == SourceFormat.OPENSRM_V2
    assert (manifest.name, manifest.team, manifest.tier, manifest.type) == (
        "pay-api",
        "payments",
        "critical",
        "api",
    )


def test_a_latency_slo_keeps_its_objective_and_its_bound(tmp_path: Path) -> None:
    """opensrm-m8tg: through srm/v1 the 500ms bound became a 5.0 target."""
    slos = {s.name: s for s in load_manifest(_migrate(tmp_path)).slos}
    latency = slos["latency-p95"]
    assert (latency.slo_type, latency.target, latency.threshold_ms) == ("latency", 99.0, 500)


def test_a_success_ratio_is_carried_as_its_good_and_total_queries(tmp_path: Path) -> None:
    availability = {s.name: s for s in load_manifest(_migrate(tmp_path)).slos}["availability"]
    assert availability.slo_type == "availability"
    assert availability.target == 99.95
    assert availability.good_query == 'sum(rate(http_requests_total{code!~"5.."}[5m]))'
    assert availability.total_query == "sum(rate(http_requests_total[5m]))"
    assert availability.description == "Requests that do not fail"


def test_metadata_and_contacts_are_carried(tmp_path: Path) -> None:
    manifest = load_manifest(_migrate(tmp_path))
    assert manifest.description == "Takes payments"
    assert manifest.labels == {"domain": "commerce", "tier": "critical"}
    assert manifest.annotations == {
        "example.com/owner-page": "https://example.com/payments",
        "opensrm.nthlayer.io/runbook": "https://runbooks.example.com/pay-api",
        "slack.com/channel": "#payments",
    }


def test_what_v2_cannot_carry_is_reported() -> None:
    """The email (no v2 owner field) and the dependency's type (v2 has none)."""
    manifest = _load_legacy(LEGACY)
    lost = legacy_to_v2(manifest).lost
    assert any(m.startswith("ownership.email=") for m in lost)
    assert any(m.startswith("dependency pay-db: type=") for m in lost)


def _load_legacy(text: str, tmp_path: Path | None = None):
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "svc.yaml"
        path.write_text(text, encoding="utf-8")
        return load_manifest(path, suppress_deprecation_warning=True)


def test_a_single_query_slo_v2_cannot_type_is_left_out_and_reported() -> None:
    """v2 infers an SLO's type from its query or its name; a precomputed ratio
    named success-rate gives it neither, so it has no v2 form."""
    text = LEGACY.replace(
        "  - kind: Dependencies",
        "  - kind: SLO\n    name: success-rate\n    spec:\n      objective: 99.5\n"
        "      indicator:\n        query: sum(rate(ok[5m])) / sum(rate(all[5m]))\n"
        "  - kind: Dependencies",
    )
    migration = legacy_to_v2(_load_legacy(text))
    names = [item["metadata"]["name"] for item in migration.document["spec"]["slo"]]
    assert names == ["availability", "latency-p95"]
    (dropped,) = [m for m in migration.lost if m.startswith("success-rate: ")]
    assert dropped.startswith("success-rate: the whole SLO (")


def test_a_single_query_slo_v2_can_type_is_a_raw_ratio() -> None:
    text = LEGACY.replace(
        "  - kind: Dependencies",
        "  - kind: SLO\n    name: error-rate\n    spec:\n      objective: 99.9\n"
        "      indicator:\n        query: sum(rate(err[5m])) / sum(rate(all[5m]))\n"
        "  - kind: Dependencies",
    )
    migration = legacy_to_v2(_load_legacy(text))
    (item,) = [
        i for i in migration.document["spec"]["slo"] if i["metadata"]["name"] == "error-rate"
    ]
    assert item["spec"]["indicator"]["spec"]["ratioMetric"] == {
        "raw": {
            "metricSource": {
                "type": "Prometheus",
                "spec": {"query": "sum(rate(err[5m])) / sum(rate(all[5m]))"},
            }
        },
        "rawType": "failure",
    }
    assert any(m.startswith("error-rate: its error budget") for m in migration.lost)


@pytest.mark.parametrize("team", ["Platform Core", "café", "~ops"])
def test_a_team_that_cannot_be_an_owner_ref_is_refused(tmp_path: Path, team: str) -> None:
    """spec/v2 schema.json EntityRef: the name is [A-Za-z0-9][A-Za-z0-9._-]*."""
    text = LEGACY.replace("team: payments", f"team: {yaml.safe_dump(team).splitlines()[0]}")
    source = tmp_path / "pay-api.yaml"
    source.write_text(text, encoding="utf-8")
    assert load_manifest(source, suppress_deprecation_warning=True).team == team
    assert migrate_command(str(source), output_dir=str(tmp_path / "out")) == 1
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    ("value", "ok"),
    [
        ("payments", True),
        ("0b_", True),
        ("a.b-c_d", True),
        ("", False),
        ("-x", False),
        ("a b", False),
        ("a:b", False),
        ("café", False),
    ],
)
def test_is_ref_name(value: str, ok: bool) -> None:
    assert is_ref_name(value) is ok


def test_a_judgment_threshold_on_a_non_ai_gate_is_refused(tmp_path: Path) -> None:
    text = LEGACY.replace(
        "  - kind: Dependencies",
        "  - kind: SLO\n    name: calibration\n    spec:\n      objective: 0.05\n"
        "      window: 7d\n  - kind: Dependencies",
    )
    manifest = _load_legacy(text)
    assert manifest.judgment_thresholds
    with pytest.raises(ValueError, match="judgment thresholds"):
        legacy_to_v2(manifest)


def test_an_already_v2_manifest_is_left_alone(tmp_path: Path) -> None:
    written = _migrate(tmp_path)
    before = written.read_text(encoding="utf-8")
    assert migrate_command(str(written), output_dir=str(tmp_path / "again")) == 0
    assert not (tmp_path / "again").exists()
    assert written.read_text(encoding="utf-8") == before


# common's legacy loader passes service.metadata.labels/annotations through
# unchecked (loader.py: labels=metadata.get("labels", {})), so these shapes load.
_LABELS = "    labels:\n      domain: commerce\n"


def test_labels_that_are_no_mapping_are_reported_not_a_crash(tmp_path: Path) -> None:
    text = LEGACY.replace(_LABELS, "    labels: [a, b]\n")
    manifest = _load_legacy(text)
    assert manifest.labels == ["a", "b"]
    migration = legacy_to_v2(manifest)
    assert migration.document["metadata"]["labels"] == {"tier": "critical"}
    assert any(m.startswith("metadata.labels=['a', 'b']") for m in migration.lost)
    source = tmp_path / "pay-api.yaml"
    source.write_text(text, encoding="utf-8")
    assert migrate_command(str(source), output_dir=str(tmp_path / "out")) == 0


def test_a_null_label_value_is_reported_not_written_as_none() -> None:
    migration = legacy_to_v2(_load_legacy(LEGACY.replace(_LABELS, _LABELS + "      gone: null\n")))
    assert "gone" not in migration.document["metadata"]["labels"]
    assert "metadata.labels.gone=None (a v2 metadata.labels value is a string)" in migration.lost


def test_nested_label_values_are_reported_and_a_boolean_is_spelled_as_yaml() -> None:
    extra = "      nested: {a: 1}\n      lst: [1, 2]\n      public: true\n"
    migration = legacy_to_v2(_load_legacy(LEGACY.replace(_LABELS, _LABELS + extra)))
    labels = migration.document["metadata"]["labels"]
    assert (labels.get("nested"), labels.get("lst"), labels["public"]) == (None, None, "true")
    assert (
        "metadata.labels.nested={'a': 1} (a v2 metadata.labels value is a string)" in migration.lost
    )
    assert "metadata.labels.lst=[1, 2] (a v2 metadata.labels value is a string)" in migration.lost


def test_an_authored_tier_label_the_tier_replaces_is_reported() -> None:
    migration = legacy_to_v2(_load_legacy(LEGACY.replace(_LABELS, _LABELS + "      tier: gold\n")))
    assert migration.document["metadata"]["labels"]["tier"] == "critical"
    assert (
        "metadata.labels.tier='gold' (replaced by 'critical' from the manifest)" in migration.lost
    )


def test_an_authored_contact_annotation_the_contact_replaces_is_reported() -> None:
    text = LEGACY.replace(
        "      example.com/owner-page:",
        "      opensrm.nthlayer.io/runbook: https://mine.example.com\n      example.com/owner-page:",
    )
    migration = legacy_to_v2(_load_legacy(text))
    annotations = migration.document["metadata"]["annotations"]
    assert annotations["opensrm.nthlayer.io/runbook"] == "https://runbooks.example.com/pay-api"
    assert (
        "metadata.annotations.opensrm.nthlayer.io/runbook='https://mine.example.com' "
        "(replaced by 'https://runbooks.example.com/pay-api' from the manifest)"
    ) in migration.lost


def _with_slo(text: str, slo: str) -> str:
    """LEGACY with one more SLO resource, before the Dependencies resource."""
    return text.replace("  - kind: Dependencies", slo + "  - kind: Dependencies")


_CALIBRATION = (
    "  - kind: SLO\n    name: calibration\n    spec:\n      objective: 0.05\n      window: 7d\n"
)


def test_an_ai_gate_keeps_its_judgment_thresholds(tmp_path: Path) -> None:
    """calibration is a judgment threshold (common SRM_V1_JUDGMENT_THRESHOLD_TYPES);
    v2 permits it on an ai-gate (spec/v2 schema.json judgment_threshold)."""
    text = _with_slo(LEGACY.replace("type: api", "type: ai-gate"), _CALIBRATION)
    manifest = load_manifest(_migrate(tmp_path, text))
    assert [t.type for t in manifest.judgment_thresholds] == ["calibration"]


def test_a_latency_slo_reports_no_objective_loss() -> None:
    """The srm/v1 port reports a latency objective lost; v2 carries it."""
    lost = legacy_to_v2(_load_legacy(LEGACY)).lost
    assert not [m for m in lost if m.startswith("latency-p95: ")]


def test_a_bound_that_is_no_whole_number_of_ms_is_reported_not_written() -> None:
    migration = legacy_to_v2(
        _load_legacy(LEGACY.replace("threshold_ms: 500", "threshold_ms: 250.5"))
    )
    (item,) = [
        i for i in migration.document["spec"]["slo"] if i["metadata"]["name"] == "latency-p95"
    ]
    assert "annotations" not in item["metadata"]
    assert "latency-p95: threshold_ms=250.5 (a v2 bound is a whole number of ms)" in migration.lost


def test_a_declared_percentile_is_reported() -> None:
    """The legacy loader reads an SLO's percentile from its spec (loader.py
    percentile=spec.get("percentile")), not from its indicator."""
    text = LEGACY.replace(
        "      objective: 99.0\n", "      objective: 99.0\n      percentile: 95\n"
    )
    manifest = _load_legacy(text)
    assert {s.name: s.percentile for s in manifest.slos}["latency-p95"] == 95
    lost = legacy_to_v2(manifest).lost
    assert "latency-p95: percentile=95 (a v2 latency bound names no percentile)" in lost


_CRITICAL_NOTE = (
    "v1 dependencies ['pay-db'] are marked critical: true, which has no v2 equivalent "
    "and is dropped. Declare each one's 'fallback' (what happens when it fails) in the "
    "v2 manifest."
)


def test_the_converters_warnings_become_notes() -> None:
    """criticality: high is critical: true in srm/v1, which common's converter warns of."""
    assert legacy_to_v2(_load_legacy(LEGACY)).notes == [_CRITICAL_NOTE]


def test_an_slo_whose_type_v2_reads_differently_is_noted() -> None:
    """A declared indicator type (loader: explicit indicator.type) that v2,
    reading a single query as a raw ratio, re-infers from the name."""
    slo = (
        "  - kind: SLO\n    name: errors\n    spec:\n      objective: 99.5\n"
        "      indicator:\n        type: availability\n        query: sum(rate(ok[5m]))\n"
    )
    notes = legacy_to_v2(_load_legacy(_with_slo(LEGACY, slo))).notes
    assert notes == [
        _CRITICAL_NOTE,
        "errors: loads as a 'error_rate' SLO in v2, not 'availability'",
    ]


def test_migrate_warns_each_lost_item_and_note(tmp_path: Path) -> None:
    source = tmp_path / "pay-api.yaml"
    source.write_text(LEGACY, encoding="utf-8")
    migration = legacy_to_v2(_load_legacy(LEGACY))
    with patch("nthlayer_generate.cli.migrate.warning") as warned:
        assert migrate_command(str(source), dry_run=True) == 0
    said = [c.args[0] for c in warned.call_args_list]
    assert [s for s in said if s.startswith("Check: ")] == [f"Check: {n}" for n in migration.notes]
    for item in migration.lost:
        assert f"Not carried into v2: {item}" in said


def test_a_document_that_does_not_load_as_v2_is_refused(tmp_path: Path) -> None:
    """An empty dependency name loads as legacy (loader: Dependencies databases[].name)
    but is no v2 dependency service, so the final load refuses it."""
    text = LEGACY.replace("- name: pay-db", "- name: ''")
    with pytest.raises(ValueError, match="the v2 document does not load"):
        legacy_to_v2(_load_legacy(text))
    source = tmp_path / "pay-api.yaml"
    source.write_text(text, encoding="utf-8")
    assert migrate_command(str(source), output_dir=str(tmp_path / "out")) == 1
    assert not (tmp_path / "out").exists()


def test_a_pagerduty_resource_is_reported() -> None:
    """The legacy loader builds ownership.pagerduty only for a kind: PagerDuty
    resource (loader.py _extract_ownership); v2 has no field for it."""
    text = LEGACY.replace(
        "  - kind: Dependencies",
        "  - kind: PagerDuty\n    name: primary\n    spec:\n      urgency: high\n"
        "  - kind: Dependencies",
    )
    manifest = _load_legacy(text)
    assert manifest.ownership is not None and manifest.ownership.pagerduty is not None
    lost = legacy_to_v2(manifest).lost
    assert "the PagerDuty resource (v2 has no on-call integration field)" in lost
    assert "the PagerDuty resource (v2 has no on-call integration field)" not in (
        legacy_to_v2(_load_legacy(LEGACY)).lost
    )


def test_a_v2_judgment_threshold_name_on_a_plain_slo_is_reported_in_v2_terms() -> None:
    """stability is a v2 judgment threshold type (common V2_JUDGMENT_THRESHOLD_TYPES)
    that the legacy loader keeps as a classical SLO (loader.py: only calibration and
    feedback_latency are lifted)."""
    slo = "  - kind: SLO\n    name: stability\n    spec:\n      objective: 99.0\n"
    migration = legacy_to_v2(_load_legacy(_with_slo(LEGACY, slo)))
    assert "stability" not in [i["metadata"]["name"] for i in migration.document["spec"]["slo"]]
    assert (
        "stability: SLO target=99.0 window='30d' ('stability' is a v2 judgment threshold, "
        "and this SLO declares none of its bounds); declare it under spec.judgment_threshold"
    ) in migration.lost


_SHIPPED = sorted((Path(__file__).resolve().parents[1] / "examples" / "services").glob("*.yaml"))
assert _SHIPPED, "no shipped legacy examples under examples/services"


@pytest.mark.parametrize("path", _SHIPPED, ids=[p.stem for p in _SHIPPED])
def test_no_message_about_a_shipped_example_names_srm_v1(path: Path) -> None:
    """migrate writes v2, so what it reports is said in v2 terms (opensrm-zwvy)."""
    migration = legacy_to_v2(load_manifest(path, suppress_deprecation_warning=True))
    assert [m for m in migration.lost + migration.notes if "srm/v1" in m] == []
