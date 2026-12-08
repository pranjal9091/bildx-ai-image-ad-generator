"""Tests for health endpoint and non-leaking global error handlers."""

from unittest.mock import patch

import httpx
import pytest
from fastapi import status


@pytest.mark.asyncio
async def test_healthz_endpoint_healthy(app_client: httpx.AsyncClient):
    """Verify that /healthz returns 200 OK and expected diagnostic metadata."""
    response = await app_client.get("/healthz")
    assert response.status_code == status.HTTP_200_OK

    data = response.json()
    assert data["status"] == "ok"
    assert data["environment"] == "testing"
    assert data["database"] == "connected"
    assert data["version"] == "0.1.0"
    assert "timestamp" in data


@pytest.mark.asyncio
async def test_healthz_endpoint_database_unhealthy(app_client: httpx.AsyncClient):
    """Verify that /healthz returns 503 when the database is unreachable."""
    with patch("app.api.v1.endpoints.health.check_db_health", return_value=False):
        response = await app_client.get("/healthz")
        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE

        data = response.json()
        assert data["status"] == "degraded"
        assert data["database"] == "unhealthy"


@pytest.mark.asyncio
async def test_error_handler_does_not_leak_tracebacks(app_client: httpx.AsyncClient):
    """Verify that unexpected server exceptions return a sanitized 500 without stack traces."""
    with patch(
        "app.api.v1.endpoints.health.check_db_health",
        side_effect=RuntimeError("Secret DB password or internal path error"),
    ):
        response = await app_client.get("/healthz")
        assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR

        data = response.json()
        assert data["error_code"] == "INTERNAL_SERVER_ERROR"
        assert "internal server error" in data["detail"].lower()
        # Must not leak the exception string or python stack trace to the client
        assert "Secret DB password" not in str(data)
        assert "Traceback" not in str(data)
        assert "RuntimeError" not in str(data)


@pytest.mark.asyncio
async def test_cors_headers_trusted_origin(app_client: httpx.AsyncClient):
    """Verify that requests from configured trusted origins receive CORS headers."""
    response = await app_client.get(
        "/healthz",
        headers={"Origin": "http://localhost:5173"},
    )
    assert response.status_code == status.HTTP_200_OK
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert response.headers.get("access-control-allow-credentials") == "true"


@pytest.mark.asyncio
async def test_cors_headers_untrusted_origin(app_client: httpx.AsyncClient):
    """Verify that requests from untrusted origins do not receive allow-origin headers."""
    response = await app_client.get(
        "/healthz",
        headers={"Origin": "http://evil-attacker.com"},
    )
    assert response.status_code == status.HTTP_200_OK
    assert "access-control-allow-origin" not in response.headers
