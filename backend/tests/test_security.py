"""Comprehensive tests for SSRF URL validation and security controls."""

import socket
from unittest.mock import patch

import pytest

from app.core.exceptions import SSRFSecurityError
from app.core.security import validate_safe_url


def test_valid_public_https_url():
    """Verify that a legitimate public HTTPS URL passes validation."""
    with patch("socket.getaddrinfo") as mock_dns:
        # Mock public IP: 93.184.216.34 (example.com)
        mock_dns.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        url, ips = validate_safe_url("https://example.com/product.jpg")
        assert url == "https://example.com/product.jpg"
        assert len(ips) == 1
        assert str(ips[0]) == "93.184.216.34"


def test_invalid_and_empty_urls():
    """Verify that empty and non-string inputs are rejected."""
    with pytest.raises(SSRFSecurityError, match="non-empty string"):
        validate_safe_url("")

    with pytest.raises(SSRFSecurityError, match="non-empty string"):
        validate_safe_url(None)  # type: ignore


@pytest.mark.parametrize(
    "scheme_url",
    [
        "ftp://example.com/image.png",
        "file:///etc/passwd",
        "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAUA",
        "gopher://127.0.0.1:70/",
        "javascript:alert(1)",
        "ws://example.com/feed",
    ],
)
def test_unsupported_schemes(scheme_url: str):
    """Verify that only HTTP and HTTPS schemes are allowed."""
    with pytest.raises(SSRFSecurityError, match="Unsupported URL scheme"):
        validate_safe_url(scheme_url)


@pytest.mark.parametrize(
    "localhost_url",
    [
        "http://localhost/image.png",
        "http://localhost:8000/ad.png",
        "https://localhost.localdomain/photo.jpg",
        "http://service.local/asset.png",
        "http://db.internal/secret.jpg",
    ],
)
def test_localhost_and_internal_hostnames(localhost_url: str):
    """Verify rejection of local domain names and mDNS / internal suffixes."""
    with pytest.raises(SSRFSecurityError, match="forbidden"):
        validate_safe_url(localhost_url)


@pytest.mark.parametrize(
    "loopback_url",
    [
        "http://127.0.0.1/test.jpg",
        "http://127.0.0.2:8080/test.jpg",
        "http://127.1.2.3/photo.png",
        "http://0.0.0.0:8000/test.png",
        "http://[::1]/avatar.jpg",
    ],
)
def test_loopback_ip_rejection(loopback_url: str):
    """Verify rejection of IPv4 and IPv6 loopback addresses."""
    with pytest.raises(SSRFSecurityError, match="private or reserved"):
        validate_safe_url(loopback_url)


@pytest.mark.parametrize(
    "private_ip_url",
    [
        "http://10.0.0.1/image.png",
        "http://10.254.1.50:9000/image.png",
        "http://172.16.0.5/test.jpg",
        "http://172.31.255.254/test.jpg",
        "http://192.168.1.1/router.png",
        "http://192.168.100.50/pic.png",
        "http://[fc00::1]/private.jpg",
        "http://[fe80::1]/linklocal.jpg",
    ],
)
def test_private_ip_rejection(private_ip_url: str):
    """Verify rejection of RFC 1918 private IPv4 and Unique Local/Link Local IPv6."""
    with pytest.raises(SSRFSecurityError, match="private or reserved"):
        validate_safe_url(private_ip_url)


@pytest.mark.parametrize(
    "metadata_url",
    [
        "http://169.254.169.254/latest/meta-data/",
        "http://169.254.169.254:80/computeMetadata/v1/",
        "http://metadata.google.internal/computeMetadata/v1/",
    ],
)
def test_cloud_metadata_rejection(metadata_url: str):
    """Verify strict blocking of cloud metadata endpoints (AWS, GCP, Azure)."""
    with pytest.raises(SSRFSecurityError):
        validate_safe_url(metadata_url)


def test_carrier_grade_nat_rejection():
    """Verify that Carrier-Grade NAT (RFC 6598: 100.64.0.0/10) is rejected."""
    with pytest.raises(SSRFSecurityError, match="private or reserved"):
        validate_safe_url("http://100.64.0.1/image.jpg")


def test_ipv4_mapped_ipv6_rejection():
    """Verify that IPv4-mapped IPv6 representations of loopback/private IPs are blocked."""
    with pytest.raises(SSRFSecurityError, match="private or reserved"):
        validate_safe_url("http://[::ffff:127.0.0.1]/test.png")

    with pytest.raises(SSRFSecurityError, match="private or reserved"):
        validate_safe_url("http://[::ffff:10.0.0.1]/test.png")


def test_embedded_credentials_rejection():
    """Verify rejection of URLs with embedded username or password."""
    with pytest.raises(SSRFSecurityError, match="authentication credentials"):
        validate_safe_url("http://admin:secret@example.com/image.png")

    with pytest.raises(SSRFSecurityError, match="authentication credentials"):
        validate_safe_url("https://user@example.com/image.png")


@pytest.mark.parametrize("invalid_port", ["0", "65536", "70000", "-1"])
def test_invalid_ports(invalid_port: str):
    """Verify rejection of out-of-range port numbers."""
    with pytest.raises(SSRFSecurityError, match="Invalid port"):
        validate_safe_url(f"http://example.com:{invalid_port}/image.png")


def test_dns_resolving_to_private_ip():
    """Verify that a public domain name resolving to a private IP is blocked."""
    with patch("socket.getaddrinfo") as mock_dns:
        mock_dns.return_value = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.5", 443))]
        with pytest.raises(SSRFSecurityError, match="prohibited private/reserved address"):
            validate_safe_url("https://malicious-internal-rebind.com/img.jpg")


def test_dns_resolution_failure():
    """Verify graceful handling when DNS resolution fails."""
    with patch("socket.getaddrinfo", side_effect=socket.gaierror("Name or service not known")):
        with pytest.raises(SSRFSecurityError, match="DNS resolution failed"):
            validate_safe_url("https://non-existent-domain-xyz-1234.com/img.jpg")
