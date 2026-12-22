"""A caught exception that the code falls through on is reported, not dropped (opensrm-3eee).

docs/golden-principles.md rule 4: an except that carries on must leave
context behind. Each fixture raises what the real dependency raises at
that call, cited beside it, never an exception the handler merely accepts:

- PagerDuty: ``pagerduty.HttpError`` comes out of ``Client.get`` only for a
  401 (``pagerduty/api_client.py``, ``ApiClient.request``: "Received 401
  Unauthorized response from the API"); any other status is returned as a
  response, and ``raise_for_status`` then raises ``requests.HTTPError``,
  which these handlers do not catch.
- Kubernetes: the client raises ``kubernetes.client.exceptions.ApiException``
  for an API error status (403 for an RBAC refusal).
- Prometheus: ``PrometheusDepProvider._query`` raises
  ``PrometheusDepProviderError`` when the API answers ``status != success``.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pagerduty
import pytest
import yaml
from kubernetes.client.exceptions import ApiException
from structlog.testing import capture_logs

from nthlayer_generate.cli import validate_spec
from nthlayer_generate.config.loader import ConfigLoader
from nthlayer_generate.config.secrets import SecretBackend
from nthlayer_generate.dependencies.providers.kubernetes import KubernetesDepProvider
from nthlayer_generate.dependencies.providers.prometheus import (
    PrometheusDepProvider,
    PrometheusDepProviderError,
)
from nthlayer_generate.pagerduty.orchestration import EventOrchestrationManager
from nthlayer_generate.pagerduty.resources import PagerDutyResourceManager


def _unauthorized() -> pagerduty.HttpError:
    response = MagicMock()
    response.status_code = 401
    return pagerduty.HttpError("Received 401 Unauthorized response from the API.", response)


def _warnings(logs: list[dict]) -> list[dict]:
    return [e for e in logs if e["log_level"] == "warning"]


@pytest.fixture
def pd_client() -> MagicMock:
    client = MagicMock()
    client.get.side_effect = _unauthorized()
    return client


@pytest.fixture
def resources(pd_client: MagicMock) -> PagerDutyResourceManager:
    with patch("nthlayer_generate.pagerduty.resources.RestApiV2Client", return_value=pd_client):
        manager = PagerDutyResourceManager(api_key="k", default_from="a@example.com")
    manager._client = pd_client
    return manager


LOOKUPS = [
    ("_find_team", "team", "platform"),
    ("_find_schedule", "schedule", "platform-primary"),
    ("_find_escalation_policy", "escalation_policy", "platform-escalation"),
    ("_find_service", "service", "payment-api"),
]
assert LOOKUPS


@pytest.mark.parametrize(("method", "kind", "name"), LOOKUPS)
def test_a_refused_pagerduty_lookup_is_logged(
    resources: PagerDutyResourceManager, method: str, kind: str, name: str
) -> None:
    with capture_logs() as logs:
        assert getattr(resources, method)(name) is None
    assert [(e["event"], e["kind"], e["name"]) for e in _warnings(logs)] == [
        ("pagerduty_lookup_failed", kind, name)
    ]


def test_a_refused_pagerduty_lookup_by_id_is_logged(
    resources: PagerDutyResourceManager,
) -> None:
    with capture_logs() as logs:
        assert resources._find_service_by_id("PSVC123") is None
    assert [(e["event"], e["kind"], e["id"]) for e in _warnings(logs)] == [
        ("pagerduty_lookup_failed", "service", "PSVC123")
    ]


def test_a_refused_default_user_lookup_is_logged(
    resources: PagerDutyResourceManager,
) -> None:
    with capture_logs() as logs:
        assert resources.get_default_user_id() is None
    assert [e["event"] for e in _warnings(logs)] == ["pagerduty_default_user_lookup_failed"]


def test_a_refused_orchestration_get_is_logged(pd_client: MagicMock) -> None:
    # The create step that follows gets the same 401 and reports its own error.
    with patch("nthlayer_generate.pagerduty.orchestration.RestApiV2Client", return_value=pd_client):
        manager = EventOrchestrationManager(api_key="k")
    with capture_logs() as logs:
        manager._get_or_create_service_orchestration("PSVC123")
    assert ("pagerduty_orchestration_get_failed", "PSVC123") in [
        (e["event"], e.get("service_id")) for e in _warnings(logs)
    ]


@pytest.mark.asyncio
async def test_a_refused_kubernetes_attribute_read_is_logged() -> None:
    provider = KubernetesDepProvider()
    with (
        patch.object(provider, "_get_core_api", return_value=MagicMock()),
        patch.object(
            provider,
            "_run_sync",
            new_callable=AsyncMock,
            side_effect=ApiException(status=403, reason="Forbidden"),
        ),
        capture_logs() as logs,
    ):
        assert await provider.get_service_attributes("payment-api") == {}
    assert [(e["event"], e["service"]) for e in _warnings(logs)] == [
        ("kubernetes_service_attributes_failed", "payment-api")
    ]


@pytest.mark.asyncio
async def test_a_failed_prometheus_attribute_query_is_logged() -> None:
    provider = PrometheusDepProvider(url="http://prometheus:9090")
    error = PrometheusDepProviderError("Prometheus query failed: bad_data")
    with (
        patch.object(provider, "_query", new_callable=AsyncMock, side_effect=error),
        capture_logs() as logs,
    ):
        assert await provider.get_service_attributes("payment-api") == {}
    assert [(e["event"], e["service"]) for e in _warnings(logs)] == [
        ("prometheus_service_attributes_failed", "payment-api")
    ]


def test_an_unknown_secret_fallback_is_logged(tmp_path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text(
        yaml.dump({"secrets": {"fallback": ["env", "keychain", "file"]}}), encoding="utf-8"
    )
    with capture_logs() as logs:
        secrets = ConfigLoader(config).load_secrets_config()
    assert secrets.fallback == [SecretBackend.ENV, SecretBackend.FILE]
    assert [(e["event"], e["backend"]) for e in _warnings(logs)] == [
        ("unknown_secret_fallback_ignored", "keychain")
    ]


def test_an_unreadable_spec_in_a_directory_is_warned_about(tmp_path, monkeypatch) -> None:
    # Bytes that are not UTF-8: read_text raises UnicodeDecodeError.
    (tmp_path / "broken.yaml").write_bytes(b"service:\n  name: \xff\xfe\nresources: []\n")
    warned: list[str] = []
    monkeypatch.setattr(validate_spec, "warning", warned.append)
    # The only file was skipped, so nothing was checked: exit 2 (opensrm-0rnn).
    assert validate_spec.validate_spec_command(str(tmp_path)) == 2
    (skipped,) = warned
    assert skipped.startswith(f"Skipping {tmp_path / 'broken.yaml'}: cannot read it (")


def test_a_failure_that_is_not_a_read_error_still_propagates(tmp_path, monkeypatch) -> None:
    # Only read failures are skipped; anything else is a bug and must surface.
    # RuntimeError stands for any such failure: read_text has no real one to raise.
    (tmp_path / "service.yaml").write_text("service:\nresources: []\n", encoding="utf-8")

    def broken(self, *args, **kwargs):
        raise RuntimeError("not a read error")

    monkeypatch.setattr(validate_spec.Path, "read_text", broken)
    with pytest.raises(RuntimeError, match="not a read error"):
        validate_spec.validate_spec_command(str(tmp_path))
