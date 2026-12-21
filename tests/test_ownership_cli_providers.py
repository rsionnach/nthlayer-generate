"""`nthlayer ownership` reaches Backstage, PagerDuty and Kubernetes [opensrm-y7u9].

Until nthlayer-common 6.1.1 (opensrm-tyid) the three live providers imported
modules that no longer existed and failed silently, so --backstage-url and
--pagerduty-token did nothing. Common now takes the Backstage and Kubernetes
dependency providers as dep_provider, and this CLI passes generate's own.

Each test runs the real command with only the network replaced:

- Backstage: the catalog API answers GET
  /api/catalog/entities/by-name/{kind}/{namespace}/{name} with an entity whose
  spec.owner is an entity reference (Backstage Software Catalog API).
- PagerDuty: python-pagerduty's client is replaced by a fake that returns
  REST API v2 bodies for GET /services and GET /escalation_policies/{id}.
- Kubernetes: KubernetesDepProvider.get_service_attributes is replaced with
  the flat dict it returns (dependencies/providers/kubernetes.py).

The manifest is a copy of opensrm's spec/v2/examples/minimal.yaml, the
smallest manifest the v2 schema accepts.
"""

from __future__ import annotations

import importlib
import json
import logging
from typing import Any

import httpx
import nthlayer_common.providers.pagerduty as pd_module
import pagerduty.api_client
import pytest
import respx

import nthlayer_generate.dependencies.providers.kubernetes as k8s_module
from nthlayer_generate.cli import ownership as cli
from nthlayer_generate.dependencies.providers.backstage import BackstageDepProvider
from nthlayer_generate.dependencies.providers.kubernetes import KubernetesDepProvider
from nthlayer_generate.identity.ownership import OwnershipSource

MINIMAL_V2 = """\
apiVersion: opensrm.nthlayer.io/v2
kind: ServiceManifest
metadata:
  name: checkout-api
spec:
  owner:
    group: "group:default/sre-checkout"
  service:
    name: checkout-api
    type: api
"""

BACKSTAGE = "https://backstage.example"
ENTITY_PATH = "/api/catalog/entities/by-name/component/default/checkout-api"


@pytest.fixture
def manifest(tmp_path, monkeypatch):
    for var in (
        "NTHLAYER_BACKSTAGE_URL",
        "NTHLAYER_BACKSTAGE_TOKEN",
        "PAGERDUTY_API_KEY",
        "NTHLAYER_K8S_NAMESPACE",
    ):
        monkeypatch.delenv(var, raising=False)
    path = tmp_path / "checkout-api.yaml"
    path.write_text(MINIMAL_V2)
    (tmp_path / "repo").mkdir()  # an empty CODEOWNERS root
    return path


def _run(manifest, capsys, **options: Any) -> tuple[int, dict[str, Any]]:
    code = cli.ownership_command(
        service_file=str(manifest),
        output_format="json",
        codeowners_root=str(manifest.parent / "repo"),
        **options,
    )
    return code, json.loads(capsys.readouterr().out)


def _signals(data: dict[str, Any], source: OwnershipSource) -> list[dict[str, Any]]:
    return [s for s in data["signals"] if s["source"] == source.value]


# --- Backstage -----------------------------------------------------------------


@respx.mock
def test_backstage_url_resolves_the_catalog_owner(manifest, capsys, monkeypatch):
    entity = {
        "apiVersion": "backstage.io/v1alpha1",
        "kind": "Component",
        "metadata": {"name": "checkout-api", "namespace": "default", "uid": "0b1c"},
        "spec": {
            "type": "service",
            "lifecycle": "production",
            "owner": "group:default/payments",
            "system": "commerce",
        },
    }
    route = respx.get(f"{BACKSTAGE}{ENTITY_PATH}").mock(
        return_value=httpx.Response(200, json=entity)
    )
    closed: list[bool] = []
    real_close = BackstageDepProvider._close

    async def _recording_close(self):
        closed.append(True)
        await real_close(self)

    monkeypatch.setattr(BackstageDepProvider, "_close", _recording_close)

    code, data = _run(manifest, capsys, backstage_url=BACKSTAGE)

    assert code == 0
    assert route.called
    [signal] = _signals(data, OwnershipSource.BACKSTAGE)
    assert (signal["owner"], signal["owner_type"]) == ("payments", "group")
    assert signal["metadata"]["system"] == "commerce"
    assert closed == [True]


@respx.mock
@pytest.mark.parametrize(
    "answer",
    [httpx.ConnectError("connection refused"), httpx.Response(500)],
    ids=["unreachable", "server-error"],
)
def test_backstage_failure_still_closes_the_client_and_resolves(
    manifest, capsys, monkeypatch, answer
):
    route = respx.get(f"{BACKSTAGE}{ENTITY_PATH}")
    if isinstance(answer, Exception):
        route.mock(side_effect=answer)
    else:
        route.mock(return_value=answer)
    closed: list[bool] = []
    real_close = BackstageDepProvider._close

    async def _recording_close(self):
        closed.append(True)
        await real_close(self)

    monkeypatch.setattr(BackstageDepProvider, "_close", _recording_close)

    code, data = _run(manifest, capsys, backstage_url=BACKSTAGE)

    assert route.called
    assert closed == [True]
    assert _signals(data, OwnershipSource.BACKSTAGE) == []
    assert (code, data["source"]) == (0, "declared")  # the declared owner still resolves


@respx.mock
def test_backstage_token_is_sent_as_a_bearer_token(manifest, capsys, monkeypatch):
    monkeypatch.setenv("NTHLAYER_BACKSTAGE_TOKEN", "s3cret")
    route = respx.get(f"{BACKSTAGE}{ENTITY_PATH}").mock(return_value=httpx.Response(404))

    code, data = _run(manifest, capsys, backstage_url=BACKSTAGE)

    assert route.calls.last.request.headers["Authorization"] == "Bearer s3cret"
    assert _signals(data, OwnershipSource.BACKSTAGE) == []
    assert code == 0  # the declared owner still resolves


# --- PagerDuty -----------------------------------------------------------------


# python-pagerduty builds its responses on httpx (6.x, generate's lock) or
# httpx2 (7.x, which nthlayer-common also admits); use whichever it imports.
_http = importlib.import_module(pagerduty.api_client.Response.__module__.split(".")[0])


class _FakePagerDutyClient:
    """python-pagerduty's RestApiV2Client, GET only."""

    routes = {
        "/services": {
            "services": [
                {
                    "id": "PSVC123",
                    "name": "checkout-api",
                    "escalation_policy": {
                        "id": "PPOL456",
                        "type": "escalation_policy_reference",
                        "summary": "Payments Escalation",
                    },
                }
            ]
        },
        "/escalation_policies/PPOL456": {
            "escalation_policy": {
                "id": "PPOL456",
                "name": "Payments Escalation",
                "teams": [{"id": "PTEAM78", "type": "team_reference", "summary": "payments"}],
            }
        },
    }

    def __init__(self, token: str, default_from: str | None = None) -> None:
        self.token = token

    def get(self, path: str, **kwargs: Any) -> Any:
        request = _http.Request("GET", f"https://api.pagerduty.com{path}")
        return _http.Response(200, json=self.routes[path], request=request)

    def close(self) -> None:
        pass


def test_pagerduty_token_resolves_the_escalation_policy_team(manifest, capsys, monkeypatch):
    tokens: list[str] = []

    def _client(token, **kwargs):
        tokens.append(token)
        return _FakePagerDutyClient(token, **kwargs)

    monkeypatch.setattr(pd_module, "RestApiV2Client", _client)

    code, data = _run(manifest, capsys, pagerduty_token="pd-token")

    assert code == 0
    assert tokens == ["pd-token"]
    [signal] = _signals(data, OwnershipSource.PAGERDUTY)
    assert signal["owner"] == "payments"
    assert signal["metadata"]["escalation_policy_id"] == "PPOL456"


# --- Kubernetes ----------------------------------------------------------------


def test_kubernetes_is_not_queried_without_a_namespace(manifest, capsys, monkeypatch, caplog):
    built: list[dict[str, Any]] = []

    def _recording(**kwargs):
        built.append(kwargs)
        return KubernetesDepProvider(**kwargs)

    # The CLI imports the class when it adds the provider, so this sees it.
    monkeypatch.setattr(k8s_module, "KubernetesDepProvider", _recording)

    with caplog.at_level(logging.WARNING):
        code, data = _run(manifest, capsys)

    assert code == 0
    assert built == []
    assert _signals(data, OwnershipSource.KUBERNETES) == []
    assert [r for r in caplog.records if r.name.startswith("nthlayer_common.identity")] == []


@pytest.mark.parametrize("via", ["flag", "env"])
def test_kubernetes_namespace_resolves_the_service_owner(manifest, capsys, monkeypatch, via):
    asked: list[tuple[str | None, str]] = []

    async def _attributes(self, service):
        asked.append((self.namespace, service))
        # The flat dict get_service_attributes returns.
        return {"owner": "payments", "team": "core", "namespace": "shop"}

    monkeypatch.setattr(KubernetesDepProvider, "get_service_attributes", _attributes)
    options: dict[str, Any] = {}
    if via == "flag":
        options["k8s_namespace"] = "shop"
    else:
        monkeypatch.setenv("NTHLAYER_K8S_NAMESPACE", "shop")

    code, data = _run(manifest, capsys, **options)

    assert code == 0
    assert asked == [("shop", "checkout-api")]
    [signal] = _signals(data, OwnershipSource.KUBERNETES)
    assert signal["owner"] == "payments"
    assert signal["metadata"]["attribute"] == "owner=payments"


@pytest.mark.asyncio
async def test_the_details_column_shows_the_kubernetes_attribute():
    from nthlayer_common.identity.ownership_providers import KubernetesOwnershipProvider

    class _Deps:
        async def get_service_attributes(self, service):
            return {"team": "core", "namespace": "shop"}

    signal = await KubernetesOwnershipProvider(dep_provider=_Deps()).get_owner("checkout-api")

    assert signal is not None
    assert cli._signal_details(signal) == "label: team=core"
