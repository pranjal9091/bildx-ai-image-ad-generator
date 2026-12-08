"""Pytest fixtures for BILDX AI Backend test suite."""

import io
import socket
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any, Literal

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport
from PIL import Image

from app.api.deps import get_cached_settings
from app.core.config import Settings
from app.db.database import init_db
from app.db.repository import SQLiteJobRepository
from app.main import create_app


@pytest.fixture(autouse=True)
def hermetic_dns_resolver(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stub DNS resolution so example.com resolves hermetically without network access."""
    orig_getaddrinfo = socket.getaddrinfo

    def _stub_getaddrinfo(
        host: Any,
        port: Any,
        family: int = 0,
        type: int = 0,
        proto: int = 0,
        flags: int = 0,
    ) -> list[Any]:
        host_str = host.decode("utf-8") if isinstance(host, bytes) else str(host or "")
        normalized = host_str.strip().lower().rstrip(".")
        if normalized == "example.com" or normalized.endswith(".example.com"):
            resolved_port = int(port) if port else 443
            return [
                (
                    socket.AF_INET,
                    socket.SOCK_STREAM,
                    socket.IPPROTO_TCP,
                    "",
                    ("93.184.216.34", resolved_port),
                )
            ]
        if normalized in ("127.0.0.1", "localhost", "::1", ""):
            return orig_getaddrinfo(host, port, family, type, proto, flags)
        raise socket.gaierror(
            socket.EAI_NONAME,
            f"External DNS disabled in hermetic test suite for host '{host_str}'.",
        )

    monkeypatch.setattr(socket, "getaddrinfo", _stub_getaddrinfo)


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    """Provide isolated test settings with temporary SQLite and storage directories."""
    db_file = tmp_path / "test_bildx.db"
    storage_folder = tmp_path / "test_storage"
    return Settings(
        app_env="testing",
        debug=False,
        log_level="DEBUG",
        db_path=db_file,
        storage_dir=storage_folder,
        max_image_download_bytes=1024 * 1024,  # 1 MB for faster testing
        max_image_pixels=25_000_000,  # 25 MP limit, individual tests override for bomb testing
        image_download_connect_timeout=2.0,
        image_download_read_timeout=3.0,
        max_redirects=3,
        queue_capacity=10,
        max_concurrent_provider_calls=2,
        provider_type="fake",
    )


@pytest.fixture
async def initialized_db(test_settings: Settings) -> AsyncGenerator[Path, None]:
    """Initialize test database schema and ensure clean teardown."""
    test_settings.ensure_directories()
    await init_db(test_settings.db_path)
    yield test_settings.db_path


@pytest.fixture
def job_repo(test_settings: Settings, initialized_db: Path) -> SQLiteJobRepository:
    """Provide an initialized SQLite repository instance."""
    return SQLiteJobRepository(db_path=test_settings.db_path)


@pytest.fixture
def create_image_bytes():
    """Helper to generate valid in-memory image bytes (JPEG, PNG, WEBP)."""

    def _generator(
        img_format: Literal["JPEG", "PNG", "WEBP"] = "PNG",
        size: tuple[int, int] = (100, 100),
        color: str = "blue",
    ) -> bytes:
        img = Image.new("RGB", size, color=color)
        buf = io.BytesIO()
        img.save(buf, format=img_format)
        return buf.getvalue()

    return _generator


@pytest.fixture
async def app_client(
    test_settings: Settings, initialized_db: Path
) -> AsyncGenerator[httpx.AsyncClient, None]:
    """Provide an async HTTP test client with ASGI transport."""
    app: FastAPI = create_app(settings=test_settings)
    app.dependency_overrides[get_cached_settings] = lambda: test_settings
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client
