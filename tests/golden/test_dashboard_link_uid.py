"""Every link to a service's dashboard names the UID the dashboard has (opensrm-u9z8).

The Backstage entity's grafanaDashboard link used ``/d/{name}`` while the
builder gives the dashboard ``{name}-overview``, so the link opened nothing.
These tests build the real dashboard and the real links from the spec's
committed v2 migration example and compare them, rather than comparing either
with a hand-typed UID.
"""

from __future__ import annotations

import warnings
from typing import Any
from urllib.parse import urlsplit

import pytest
from nthlayer_common.manifest import ReliabilityManifest, load_manifest

from nthlayer_generate.alerts.models import AlertRule
from nthlayer_generate.dashboards.manifest_builder import build_dashboard_from_manifest
from nthlayer_generate.generators.backstage import _build_backstage_entity_from_manifest

from ._corpus import V2_EXAMPLES

API_FULL_V2 = V2_EXAMPLES / "migration" / "api-full-v2.yaml"
GRAFANA = "https://grafana.example.com"


@pytest.fixture(scope="module")
def manifest() -> ReliabilityManifest:
    assert API_FULL_V2.is_file(), "the spec's migration example moved: this must not skip"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return load_manifest(API_FULL_V2)


@pytest.fixture(scope="module")
def built_uid(manifest: ReliabilityManifest) -> Any:
    uid = build_dashboard_from_manifest(manifest)["dashboard"]["uid"]
    assert uid, "the built dashboard has no UID to link to"
    return uid


def _linked_uid(url: str) -> str:
    """The UID a Grafana ``/d/<uid>`` URL opens."""
    path = urlsplit(url).path
    assert path.startswith("/d/") and path.count("/") == 2, url
    return path.removeprefix("/d/")


@pytest.mark.parametrize("grafana_url", [GRAFANA, GRAFANA + "/"])
def test_the_backstage_link_opens_the_built_dashboard(
    manifest: ReliabilityManifest, built_uid: str, grafana_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NTHLAYER_GRAFANA_URL", grafana_url)
    link = _build_backstage_entity_from_manifest(manifest)["links"]["grafanaDashboard"]
    assert urlsplit(link).netloc == "grafana.example.com"
    assert _linked_uid(link) == built_uid


def test_the_alert_annotation_opens_the_built_dashboard(
    manifest: ReliabilityManifest, built_uid: str
) -> None:
    alert = AlertRule(name="Probe", expr="up == 0", severity="warning")
    link = alert.customize_for_service(
        service_name=manifest.name, team="t", tier="standard", grafana_url=GRAFANA
    ).annotations["dashboard"]
    assert _linked_uid(link) == built_uid


def test_no_grafana_url_means_no_backstage_link(
    manifest: ReliabilityManifest, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("NTHLAYER_GRAFANA_URL", raising=False)
    assert _build_backstage_entity_from_manifest(manifest)["links"]["grafanaDashboard"] is None
