"""SSRF-resistant URL validation and network security controls."""

import ipaddress
import logging
import socket
from typing import Any
from urllib.parse import urlparse

import httpcore
import httpx
from httpcore._backends.anyio import AnyIOBackend

from app.core.exceptions import SSRFSecurityError

logger = logging.getLogger("bildx.security")

# Explicit list of forbidden private/reserved IP networks
FORBIDDEN_NETWORKS = [
    # IPv4 loopback & unspecified
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("0.0.0.0/8"),
    # RFC 1918 Private
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    # Link-Local & Cloud Metadata (AWS, GCP, Azure: 169.254.169.254)
    ipaddress.ip_network("169.254.0.0/16"),
    # Carrier-Grade NAT (RFC 6598)
    ipaddress.ip_network("100.64.0.0/10"),
    # Multicast & Reserved
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("240.0.0.0/4"),
    ipaddress.ip_network("255.255.255.255/32"),
    # IPv6 loopback, unspecified, private, link-local, multicast
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("::/128"),
    ipaddress.ip_network("fc00::/7"),  # Unique Local Addresses (ULA)
    ipaddress.ip_network("fe80::/10"),  # Link-Local
    ipaddress.ip_network("ff00::/8"),  # Multicast
    ipaddress.ip_network("64:ff9b::/96"),  # IPv4/IPv6 translation
]

FORBIDDEN_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata.google",
    "instance-data",
}


def is_ip_forbidden(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Check if an IP address belongs to loopback, private, link-local, or reserved ranges."""
    # Check IPv4-mapped IPv6 address (e.g. ::ffff:127.0.0.1)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped

    if (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_unspecified
        or ip.is_reserved
    ):
        return True

    for net in FORBIDDEN_NETWORKS:
        if ip in net:
            return True

    return False


def resolve_hostname(
    hostname: str, port: int
) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """Resolve a hostname to a list of IP addresses using socket.getaddrinfo."""
    try:
        addr_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        logger.warning(f"DNS resolution failed for hostname '{hostname}': {e}")
        raise SSRFSecurityError(f"DNS resolution failed for hostname '{hostname}'.") from e

    resolved_ips: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    for _family, _, _, _, sockaddr in addr_info:
        ip_str = sockaddr[0]
        try:
            ip = ipaddress.ip_address(ip_str)
            resolved_ips.append(ip)
        except ValueError:
            continue

    if not resolved_ips:
        raise SSRFSecurityError(f"Hostname '{hostname}' did not resolve to any valid IP addresses.")

    return resolved_ips


def validate_safe_url(url: str) -> tuple[str, list[ipaddress.IPv4Address | ipaddress.IPv6Address]]:
    """Validate that an external URL is safe for server-side downloading (Anti-SSRF).

    Checks:
    1. Scheme must be HTTP or HTTPS.
    2. No credentials (user:pass@host).
    3. Non-empty, valid hostname (no spaces, no forbidden names).
    4. Valid port (1-65535).
    5. Resolves DNS and checks that NO resolved IP falls into private/reserved ranges.

    Returns:
        tuple[str, list[IPv4Address | IPv6Address]]: Normalized URL and validated IPs.
    """
    if not url or not isinstance(url, str):
        raise SSRFSecurityError("URL must be a non-empty string.")

    cleaned_url = url.strip()

    try:
        parsed = urlparse(cleaned_url)
    except Exception as e:
        raise SSRFSecurityError(f"Malformed URL: {e}") from e

    # Protocol validation
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise SSRFSecurityError(
            f"Unsupported URL scheme '{scheme}'. Only HTTP and HTTPS are permitted."
        )

    # Credential validation
    if parsed.username or parsed.password:
        raise SSRFSecurityError(
            "URLs containing embedded authentication credentials are not permitted."
        )

    # Hostname validation
    hostname = parsed.hostname
    if not hostname:
        raise SSRFSecurityError("URL does not contain a valid hostname.")

    hostname_lower = hostname.lower()

    if (
        hostname_lower in FORBIDDEN_HOSTNAMES
        or hostname_lower.endswith(".local")
        or hostname_lower.endswith(".internal")
    ):
        raise SSRFSecurityError(f"Access to local or internal host '{hostname}' is forbidden.")

    # Port validation
    try:
        port = parsed.port
    except ValueError as e:
        raise SSRFSecurityError(f"Invalid port number in URL: {e}") from e

    if port is None:
        port = 443 if scheme == "https" else 80
    elif port < 1 or port > 65535:
        raise SSRFSecurityError(f"Invalid port number '{port}'. Must be between 1 and 65535.")

    # Direct IP or Hostname resolution
    # Check if the hostname is directly an IP literal
    try:
        direct_ip = ipaddress.ip_address(hostname_lower)
        if is_ip_forbidden(direct_ip):
            raise SSRFSecurityError(
                f"Direct IP access to private or reserved address '{direct_ip}' is forbidden."
            )
        resolved_ips = [direct_ip]
    except ValueError:
        # It is a domain name, resolve DNS
        resolved_ips = resolve_hostname(hostname_lower, port)
        for ip in resolved_ips:
            if is_ip_forbidden(ip):
                raise SSRFSecurityError(
                    f"Hostname '{hostname}' resolved to prohibited private/reserved address '{ip}'."
                ) from None

    return cleaned_url, resolved_ips


class SSRFSafeNetworkBackend(AnyIOBackend):
    """Network backend verifying and pinning target IP address at socket connect time."""

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> Any:
        try:
            ip_obj = ipaddress.ip_address(host)
            if is_ip_forbidden(ip_obj):
                raise SSRFSecurityError(f"Direct connection to prohibited IP '{host}' is blocked.")
            validated_ip = host
        except ValueError:
            resolved_ips = resolve_hostname(host, port)
            for ip in resolved_ips:
                if is_ip_forbidden(ip):
                    raise SSRFSecurityError(
                        f"DNS rebinding check failed: '{host}' resolved to prohibited IP '{ip}'."
                    ) from None
            validated_ip = str(resolved_ips[0])

        return await super().connect_tcp(
            validated_ip,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )


class SSRFSafeAsyncTransport(httpx.AsyncHTTPTransport):
    """
    HTTPX asynchronous transport with embedded SSRF connection pinning
    and DNS rebinding prevention while preserving standard TLS SNI validation.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=self._pool._ssl_context,
            max_connections=self._pool._max_connections,
            max_keepalive_connections=self._pool._max_keepalive_connections,
            keepalive_expiry=self._pool._keepalive_expiry,
            http1=self._pool._http1,
            http2=self._pool._http2,
            retries=self._pool._retries,
            network_backend=SSRFSafeNetworkBackend(),
        )
