"""Unit tests for DNS rebinding protection and socket destination verification."""

import socket
from unittest.mock import AsyncMock, patch

import pytest

from app.core.exceptions import SSRFSecurityError
from app.core.security import SSRFSafeAsyncTransport, SSRFSafeNetworkBackend


@pytest.mark.asyncio
async def test_network_backend_blocks_private_ip_resolution():
    """Verify that SSRFSafeNetworkBackend aborts if DNS resolves to a private/reserved address."""
    backend = SSRFSafeNetworkBackend()

    with patch("socket.getaddrinfo") as mock_dns:
        # Mock DNS rebinding attempt: domain resolves to internal AWS metadata IP
        mock_dns.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 80))
        ]

        with pytest.raises(SSRFSecurityError, match="DNS rebinding check failed"):
            await backend.connect_tcp("rebound-domain.com", 80)


@pytest.mark.asyncio
async def test_network_backend_blocks_direct_private_ip():
    """Verify that SSRFSafeNetworkBackend rejects direct private IP literals."""
    backend = SSRFSafeNetworkBackend()

    with pytest.raises(SSRFSecurityError, match="prohibited IP"):
        await backend.connect_tcp("10.0.0.1", 80)

    with pytest.raises(SSRFSecurityError, match="prohibited IP"):
        await backend.connect_tcp("127.0.0.1", 8000)


@pytest.mark.asyncio
async def test_network_backend_pins_validated_public_ip():
    """Verify that SSRFSafeNetworkBackend connects strictly to the validated IP address."""
    backend = SSRFSafeNetworkBackend()

    with (
        patch("socket.getaddrinfo") as mock_dns,
        patch(
            "httpcore._backends.anyio.AnyIOBackend.connect_tcp", new_callable=AsyncMock
        ) as mock_super_connect,
    ):
        mock_dns.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        mock_super_connect.return_value = AsyncMock()

        await backend.connect_tcp("example.com", 443)

        # Verify that the underlying TCP connect was invoked with the pinned IP address!
        mock_super_connect.assert_called_once()
        args, _ = mock_super_connect.call_args
        assert args[0] == "93.184.216.34"
        assert args[1] == 443


def test_ssrf_safe_transport_pool_configuration():
    """Verify that SSRFSafeAsyncTransport embeds hardened backend in connection pool."""
    transport = SSRFSafeAsyncTransport(verify=True)
    assert transport._pool is not None
    assert isinstance(transport._pool._network_backend, SSRFSafeNetworkBackend)
