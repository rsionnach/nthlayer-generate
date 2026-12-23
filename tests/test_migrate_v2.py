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
