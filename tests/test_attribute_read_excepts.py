"""Service-attribute reads catch what the dependency raises, and nothing else (opensrm-9yjt).

Each fixture is an error the installed dependency raises at that call:

- Prometheus: the real ``_query`` runs against an ``httpx.MockTransport``.
  A 5xx makes ``raise_for_status`` raise ``httpx.HTTPStatusError``; a refused
  connection is ``httpx.ConnectError``; a body that is not JSON makes
  ``Response.json`` raise ``json.JSONDecodeError``; ``status: error``, and a
  200 whose JSON is not an API object (``[]``, ``null``, a non-object
  ``data``), are ``PrometheusDepProviderError`` (``prometheus.py``,
  ``_query``). A URL httpx cannot parse raises ``httpx.InvalidURL``, which is
  not an ``httpx.HTTPError``.
- Kubernetes, loading the config: the real ``_ensure_initialized`` raises
  ``KubernetesDepProviderError`` for a kubeconfig that does not exist, and for
  each fault the client does not wrap in ``ConfigException``, each produced by
  a real file: not YAML (``yaml.parser.ParserError``), YAML of the wrong shape
  (``TypeError``), a ``context`` that is not a mapping (``AttributeError``),
  certificate data that is not base64 (``binascii.Error``, a ``ValueError``),
  a directory (``IsADirectoryError``).
- Kubernetes, the API call: an unreachable API server is urllib3's
  ``MaxRetryError`` (wrapping ``NewConnectionError``), what the client's
  ``urllib3.PoolManager.request`` raises; a per-request credential refresh
  fails with ``ConfigException`` (an exec plugin) or ``FileNotFoundError``
  (an in-cluster token file that is gone). A 403 ``ApiException`` is pinned in
  ``test_swallowed_exceptions_reported.py``.

A ``TypeError`` stands for a programming error: it must propagate.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
import urllib3.exceptions
from kubernetes.config import ConfigException
from structlog.testing import capture_logs

from nthlayer_generate.dependencies.providers import prometheus as prometheus_module
from nthlayer_generate.dependencies.providers.kubernetes import KubernetesDepProvider
from nthlayer_generate.dependencies.providers.prometheus import PrometheusDepProvider

_REAL_ASYNC_CLIENT = httpx.AsyncClient


def _client_answering(
    handler: Callable[[httpx.Request], httpx.Response],
) -> Callable[..., httpx.AsyncClient]:
    def make(**kwargs: object) -> httpx.AsyncClient:
        return _REAL_ASYNC_CLIENT(transport=httpx.MockTransport(handler), **kwargs)  # type: ignore[arg-type]

    return make


def _refused(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("Connection refused", request=request)


PROMETHEUS_FAILURES = {
    "json-list": lambda request: httpx.Response(200, json=[]),
    "json-null": lambda request: httpx.Response(200, content=b"null"),
    "data-not-an-object": lambda request: httpx.Response(
        200, json={"status": "success", "data": []}
    ),
    "server-error": lambda request: httpx.Response(503, text="unavailable"),
    "connection-refused": _refused,
    "not-json": lambda request: httpx.Response(200, text="<html>proxy login</html>"),
    "status-error": lambda request: httpx.Response(
        200, json={"status": "error", "errorType": "bad_data", "error": "parse error"}
    ),
}
assert len(PROMETHEUS_FAILURES) == 7


def _attribute_warnings(logs: list[dict]) -> list[tuple[str, str]]:
    return [(e["event"], e["service"]) for e in logs if e["log_level"] == "warning"]


# Iterated through a comprehension, not list(), so the parametrize source is
# PROMETHEUS_FAILURES itself, the expression the len guard above checks.
@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [name for name in PROMETHEUS_FAILURES])
async def test_a_failed_prometheus_query_is_logged_and_empty(failure: str) -> None:
    provider = PrometheusDepProvider(url="http://prometheus:9090")
    with (
        patch.object(
            prometheus_module.httpx,
            "AsyncClient",
            _client_answering(PROMETHEUS_FAILURES[failure]),
        ),
        capture_logs() as logs,
    ):
        assert await provider.get_service_attributes("payment-api") == {}
    assert _attribute_warnings(logs) == [("prometheus_service_attributes_failed", "payment-api")]


@pytest.mark.asyncio
async def test_a_prometheus_url_httpx_cannot_parse_is_logged() -> None:
    # httpx raises InvalidURL ("Invalid port: ':1'"), which is not an HTTPError.
    provider = PrometheusDepProvider(url="http://[::1")
    with capture_logs() as logs:
        assert await provider.get_service_attributes("payment-api") == {}
    assert _attribute_warnings(logs) == [("prometheus_service_attributes_failed", "payment-api")]


@pytest.mark.asyncio
async def test_a_successful_prometheus_query_still_reads_the_labels() -> None:
    body = {
        "status": "success",
        "data": {
            "resultType": "vector",
            "result": [
                {
                    "metric": {
                        "__name__": "build_info",
                        "service": "payment-api",
                        "team": "payments",
                    },
                    "value": [0, "1"],
                }
            ],
        },
    }
    provider = PrometheusDepProvider(url="http://prometheus:9090")
    with patch.object(
        prometheus_module.httpx,
        "AsyncClient",
        _client_answering(lambda request: httpx.Response(200, content=json.dumps(body))),
    ):
        assert await provider.get_service_attributes("payment-api") == {"team": "payments"}


@pytest.mark.asyncio
async def test_a_programming_error_in_a_prometheus_read_propagates() -> None:
    provider = PrometheusDepProvider(url="http://prometheus:9090")
    with (
        patch.object(provider, "_query", new_callable=AsyncMock, side_effect=TypeError("bug")),
        pytest.raises(TypeError, match="bug"),
    ):
        await provider.get_service_attributes("payment-api")


@pytest.mark.asyncio
async def test_a_kubernetes_client_that_cannot_load_its_config_is_logged() -> None:
    provider = KubernetesDepProvider(kubeconfig="/nonexistent/kubeconfig")
    with capture_logs() as logs:
        assert await provider.get_service_attributes("payment-api") == {}
    assert _attribute_warnings(logs) == [("kubernetes_service_attributes_failed", "payment-api")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        "clusters: [ - bad: {",  # not YAML: yaml.parser.ParserError
        "just a string",  # TypeError: 'str' object does not support item assignment
        "- a\n- list\n",  # TypeError: list indices must be integers or slices
        "clusters: 5\n",  # TypeError: 'int' object is not iterable
        # AttributeError: 'int' object has no attribute 'safe_get'
        "apiVersion: v1\ncontexts: [{name: k, context: 5}]\ncurrent-context: k\n",
        # binascii.Error (a ValueError): Invalid base64-encoded string
        "apiVersion: v1\n"
        "clusters: [{name: c, cluster: {server: 'https://k8s.example',"
        " certificate-authority-data: '!!!notbase64'}}]\n"
        "contexts: [{name: k, context: {cluster: c, user: u}}]\n"
        "current-context: k\n"
        "users: [{name: u, user: {}}]\n",
        None,  # the path is a directory: IsADirectoryError
    ],
)
async def test_a_kubeconfig_that_cannot_be_loaded_is_logged(tmp_path, body: str | None) -> None:
    # What load_kube_config raises for each; the client wraps none of them in
    # ConfigException.
    kubeconfig = tmp_path
    if body is not None:
        kubeconfig = tmp_path / "kubeconfig"
        kubeconfig.write_text(body, encoding="utf-8")
    provider = KubernetesDepProvider(kubeconfig=str(kubeconfig))
    with capture_logs() as logs:
        assert await provider.get_service_attributes("payment-api") == {}
    assert _attribute_warnings(logs) == [("kubernetes_service_attributes_failed", "payment-api")]


@pytest.mark.asyncio
async def test_an_unreachable_kubernetes_api_server_is_logged() -> None:
    unreachable = urllib3.exceptions.MaxRetryError(
        None,  # type: ignore[arg-type]
        "/api/v1/services",
        urllib3.exceptions.NewConnectionError(None, "Connection refused"),  # type: ignore[arg-type]
    )
    provider = KubernetesDepProvider()
    with (
        patch.object(provider, "_get_core_api", return_value=MagicMock()),
        patch.object(provider, "_run_sync", new_callable=AsyncMock, side_effect=unreachable),
        capture_logs() as logs,
    ):
        assert await provider.get_service_attributes("payment-api") == {}
    assert _attribute_warnings(logs) == [("kubernetes_service_attributes_failed", "payment-api")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        # kube_config.py: an exec-plugin credential refresh that fails.
        ConfigException("exec: process returned 1"),
        # incluster_config.py _read_token_file: the token file is gone.
        FileNotFoundError(2, "No such file or directory"),
    ],
)
async def test_a_failed_kubernetes_credential_refresh_is_logged(error: Exception) -> None:
    # The client refreshes credentials inside the API call, after
    # _get_core_api has already succeeded.
    provider = KubernetesDepProvider()
    with (
        patch.object(provider, "_get_core_api", return_value=MagicMock()),
        patch.object(provider, "_run_sync", new_callable=AsyncMock, side_effect=error),
        capture_logs() as logs,
    ):
        assert await provider.get_service_attributes("payment-api") == {}
    assert _attribute_warnings(logs) == [("kubernetes_service_attributes_failed", "payment-api")]


@pytest.mark.asyncio
async def test_a_programming_error_in_a_kubernetes_read_propagates() -> None:
    provider = KubernetesDepProvider()
    with (
        patch.object(provider, "_get_core_api", return_value=MagicMock()),
        patch.object(provider, "_run_sync", new_callable=AsyncMock, side_effect=TypeError("bug")),
        pytest.raises(TypeError, match="bug"),
    ):
        await provider.get_service_attributes("payment-api")
