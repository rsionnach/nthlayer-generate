"""Tests for Mimir Ruler API provider (BaseHTTPClient-based)."""
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from nthlayer_common.clients.base import BaseHTTPClient, PermanentHTTPError, RetryableHTTPError

from nthlayer_generate.providers.mimir import (
    MimirRulerError,
    MimirRulerProvider,
    RulerPushResult,
)

_REAL_ASYNC_CLIENT = httpx.AsyncClient


async def _sent_request(**provider_kwargs: Any) -> httpx.Request:
    """The request a provider built with these arguments sends for list_rules().

    BaseHTTPClient opens an httpx.AsyncClient per request; it is given a
    MockTransport, so what reaches the transport is what would reach Mimir
    (opensrm-arzu: no private-attribute reads).
    """
    sent: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json={})

    def client(**kwargs: Any) -> httpx.AsyncClient:
        return _REAL_ASYNC_CLIENT(transport=httpx.MockTransport(answer), **kwargs)

    with patch("nthlayer_common.clients.base.httpx.AsyncClient", client):
        await MimirRulerProvider(**provider_kwargs).list_rules()
    (request,) = sent
    return request


class TestMimirRulerProvider:
    @pytest.mark.asyncio
    async def test_init_basic(self) -> None:
        request = await _sent_request(ruler_url="https://mimir:8080")
        assert str(request.url) == "https://mimir:8080/prometheus/config/v1/rules"
        assert "X-Scope-OrgID" not in request.headers
        assert "Authorization" not in request.headers

    @pytest.mark.asyncio
    async def test_init_with_tenant(self) -> None:
        request = await _sent_request(
            ruler_url="https://mimir:8080",
            tenant_id="my-tenant",
            api_key="secret-key",
        )
        assert request.headers["X-Scope-OrgID"] == "my-tenant"
        assert request.headers["Authorization"] == "Bearer secret-key"

    @pytest.mark.asyncio
    async def test_init_strips_trailing_slash(self) -> None:
        request = await _sent_request(ruler_url="https://mimir:8080/")
        assert str(request.url) == "https://mimir:8080/prometheus/config/v1/rules"

    def test_is_base_http_client(self) -> None:
        provider = MimirRulerProvider(ruler_url="https://mimir:8080")
        assert isinstance(provider, BaseHTTPClient)

    def test_headers_basic(self) -> None:
        provider = MimirRulerProvider(ruler_url="https://mimir:8080")
        headers = provider._headers()
        assert "User-Agent" in headers
        assert "X-Scope-OrgID" not in headers
        assert "Authorization" not in headers

    def test_headers_with_tenant(self) -> None:
        provider = MimirRulerProvider(
            ruler_url="https://mimir:8080", tenant_id="my-tenant"
        )
        headers = provider._headers()
        assert headers["X-Scope-OrgID"] == "my-tenant"

    def test_headers_with_api_key(self) -> None:
        provider = MimirRulerProvider(
            ruler_url="https://mimir:8080", api_key="secret-key"
        )
        headers = provider._headers()
        assert headers["Authorization"] == "Bearer secret-key"


class TestPushRules:
    @pytest.mark.asyncio
    async def test_push_rules_success(self) -> None:
        provider = MimirRulerProvider(ruler_url="https://mimir:8080")
        with patch.object(provider, "_request", new_callable=AsyncMock) as mock_req:
            mock_req.return_value = {}
            rules_yaml = "groups:\n  - name: test-service\n    rules: []\n"
            result = await provider.push_rules("test-service", rules_yaml)

        assert result.success
        assert result.namespace == "test-service"
        assert result.groups_pushed == 1

    @pytest.mark.asyncio
    async def test_push_rules_connection_error(self) -> None:
        provider = MimirRulerProvider(ruler_url="https://mimir:8080")
        with patch.object(provider, "_request", new_callable=AsyncMock) as mock_req:
            mock_req.side_effect = RetryableHTTPError("Connection refused")
            with pytest.raises(MimirRulerError, match="failed"):
                await provider.push_rules(
                    "test-service", "groups:\n  - name: test-service\n    rules: []\n"
                )


class TestRulerPushResult:
    def test_success_result(self) -> None:
        result = RulerPushResult(
            success=True,
            namespace="payment-api",
            status_code=202,
            message="Rules pushed successfully",
            groups_pushed=3,
        )
        assert result.success
        assert result.namespace == "payment-api"
        assert result.groups_pushed == 3

    def test_failure_result(self) -> None:
        result = RulerPushResult(
            success=False,
            namespace="payment-api",
            status_code=500,
            message="Internal server error",
        )
        assert not result.success
        assert result.groups_pushed == 0


class TestDeleteRules:
    @pytest.mark.asyncio
    async def test_delete_namespace(self) -> None:
        provider = MimirRulerProvider(ruler_url="https://mimir:8080")
        with patch.object(provider, "_request", new_callable=AsyncMock) as mock_req:
            mock_req.return_value = {}
            result = await provider.delete_rules("test-service")

        assert result is True

    @pytest.mark.asyncio
    async def test_delete_specific_group(self) -> None:
        provider = MimirRulerProvider(ruler_url="https://mimir:8080")
        with patch.object(provider, "_request", new_callable=AsyncMock) as mock_req:
            mock_req.return_value = {}
            result = await provider.delete_rules("test-service", "alerts-group")

        assert result is True
        mock_req.assert_called_once()
        call_args = mock_req.call_args
        assert "test-service/alerts-group" in call_args[0][1]


class TestListRules:
    @pytest.mark.asyncio
    async def test_list_rules_success(self) -> None:
        provider = MimirRulerProvider(ruler_url="https://mimir:8080")
        with patch.object(provider, "_request", new_callable=AsyncMock) as mock_req:
            mock_req.return_value = {
                "payment-api": [{"name": "alerts", "rules": []}],
                "checkout-api": [{"name": "alerts", "rules": []}],
            }
            result = await provider.list_rules()

        assert "payment-api" in result
        assert "checkout-api" in result

    @pytest.mark.asyncio
    async def test_list_rules_error(self) -> None:
        provider = MimirRulerProvider(ruler_url="https://mimir:8080")
        with patch.object(provider, "_request", new_callable=AsyncMock) as mock_req:
            mock_req.side_effect = PermanentHTTPError("Internal error")
            with pytest.raises(MimirRulerError):
                await provider.list_rules()


class TestHealthCheck:
    @pytest.mark.asyncio
    async def test_health_check_healthy(self) -> None:
        provider = MimirRulerProvider(ruler_url="https://mimir:8080")
        with patch.object(provider, "list_rules", new_callable=AsyncMock):
            result = await provider.health_check()
        assert result is True

    @pytest.mark.asyncio
    async def test_health_check_unhealthy(self) -> None:
        provider = MimirRulerProvider(ruler_url="https://mimir:8080")
        with patch.object(
            provider, "list_rules", new_callable=AsyncMock,
            side_effect=MimirRulerError("down"),
        ):
            result = await provider.health_check()
        assert result is False


class TestBackwardCompat:
    def test_import_from_providers(self) -> None:
        from nthlayer_generate.providers.mimir import MimirRulerProvider as P
        assert P is MimirRulerProvider

    def test_import_from_common_providers(self) -> None:
        from nthlayer_common.providers.mimir import MimirRulerProvider as P
        assert P is MimirRulerProvider

    def test_import_from_common_clients(self) -> None:
        from nthlayer_common.clients.mimir import MimirRulerProvider as P
        assert P is MimirRulerProvider
