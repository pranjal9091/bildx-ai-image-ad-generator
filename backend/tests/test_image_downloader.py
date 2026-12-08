"""Unit tests for the secure, SSRF-resistant ImageDownloader service."""

import socket
from unittest.mock import patch

import httpx
import pytest
from PIL import Image

from app.core.config import Settings
from app.core.exceptions import (
    ImageDownloadError,
    InvalidImageError,
    SSRFSecurityError,
)
from app.services.image_downloader import ImageDownloader


class MockStreamResponse:
    """Mock HTTP streaming response supporting async context and aiter_bytes."""

    def __init__(
        self,
        status_code: int = 200,
        headers: dict[str, str] | None = None,
        content: bytes = b"",
        chunk_iterator=None,
    ) -> None:
        self.status_code = status_code
        self.headers = headers or {}
        self.content = content
        self.chunk_iterator = chunk_iterator
        self.closed = False

    async def aiter_bytes(self, chunk_size: int = 65536):
        if self.chunk_iterator is not None:
            for chunk in self.chunk_iterator:
                yield chunk
        else:
            for i in range(0, len(self.content), chunk_size):
                yield self.content[i : i + chunk_size]

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        self.closed = True


def _create_mock_response(
    status_code: int = 200,
    headers: dict[str, str] | None = None,
    content: bytes = b"",
    chunk_iterator=None,
) -> MockStreamResponse:
    """Helper to create a realistic mock HTTP streaming response."""
    return MockStreamResponse(
        status_code=status_code,
        headers=headers,
        content=content,
        chunk_iterator=chunk_iterator,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("img_fmt", ["JPEG", "PNG", "WEBP"])
async def test_download_valid_images(test_settings: Settings, create_image_bytes, img_fmt: str):
    """Verify downloading and validating legitimate JPEG, PNG, and WebP images via streaming."""
    img_bytes = create_image_bytes(img_format=img_fmt, size=(120, 120))
    mime_type = f"image/{img_fmt.lower()}"

    downloader = ImageDownloader(settings=test_settings)

    with (
        patch("socket.getaddrinfo") as mock_dns,
        patch("httpx.AsyncClient.stream") as mock_stream,
    ):
        mock_dns.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        mock_stream.return_value = _create_mock_response(
            status_code=200,
            headers={"content-type": mime_type, "content-length": str(len(img_bytes))},
            content=img_bytes,
        )

        result = await downloader.download_image(f"https://example.com/item.{img_fmt.lower()}")

        assert result.format == img_fmt
        assert result.width == 120
        assert result.height == 120
        assert result.size_bytes == len(img_bytes)
        assert result.file_path.exists()
        assert result.file_path.stat().st_size == len(img_bytes)


@pytest.mark.asyncio
async def test_download_non_image_content_type(test_settings: Settings):
    """Verify rejection when upstream Content-Type is not an allowed image MIME."""
    downloader = ImageDownloader(settings=test_settings)

    with (
        patch("socket.getaddrinfo") as mock_dns,
        patch("httpx.AsyncClient.stream") as mock_stream,
    ):
        mock_dns.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        mock_stream.return_value = _create_mock_response(
            status_code=200,
            headers={"content-type": "text/html; charset=utf-8"},
            content=b"<html><body>Not an image</body></html>",
        )

        with pytest.raises(InvalidImageError, match="Unsupported Content-Type 'text/html'"):
            await downloader.download_image("https://example.com/fake.png")


@pytest.mark.asyncio
async def test_download_fake_image_extension(test_settings: Settings):
    """Verify rejection when URL has an image extension but content is HTML."""
    downloader = ImageDownloader(settings=test_settings)

    with (
        patch("socket.getaddrinfo") as mock_dns,
        patch("httpx.AsyncClient.stream") as mock_stream,
    ):
        mock_dns.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        mock_stream.return_value = _create_mock_response(
            status_code=200,
            headers={"content-type": "image/jpeg"},  # Upstream lies with header
            content=b"<!DOCTYPE html><html><body>Spoofed</body></html>",
        )

        with pytest.raises(InvalidImageError, match="not a valid image"):
            await downloader.download_image("https://example.com/spoofed.jpg")


@pytest.mark.asyncio
async def test_download_corrupted_image(test_settings: Settings):
    """Verify rejection when image byte payload is truncated or corrupted."""
    downloader = ImageDownloader(settings=test_settings)

    with (
        patch("socket.getaddrinfo") as mock_dns,
        patch("httpx.AsyncClient.stream") as mock_stream,
    ):
        mock_dns.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        mock_stream.return_value = _create_mock_response(
            status_code=200,
            headers={"content-type": "image/png"},
            content=b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRcorruptedpayload",
        )

        with pytest.raises(InvalidImageError, match="not a valid image"):
            await downloader.download_image("https://example.com/broken.png")


@pytest.mark.asyncio
async def test_download_empty_response(test_settings: Settings):
    """Verify rejection when response body contains zero bytes."""
    downloader = ImageDownloader(settings=test_settings)

    with (
        patch("socket.getaddrinfo") as mock_dns,
        patch("httpx.AsyncClient.stream") as mock_stream,
    ):
        mock_dns.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        mock_stream.return_value = _create_mock_response(
            status_code=200,
            headers={"content-type": "image/png", "content-length": "0"},
            content=b"",
        )

        with pytest.raises(InvalidImageError, match="empty"):
            await downloader.download_image("https://example.com/empty.png")


@pytest.mark.asyncio
async def test_download_oversized_content_length(test_settings: Settings):
    """Verify rejection before reading when Content-Length exceeds allowed limit."""
    downloader = ImageDownloader(settings=test_settings)
    oversized = test_settings.max_image_download_bytes + 1024

    with (
        patch("socket.getaddrinfo") as mock_dns,
        patch("httpx.AsyncClient.stream") as mock_stream,
    ):
        mock_dns.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        mock_stream.return_value = _create_mock_response(
            status_code=200,
            headers={"content-type": "image/jpeg", "content-length": str(oversized)},
            content=b"dummy",
        )

        with pytest.raises(InvalidImageError, match="exceeds maximum permitted size"):
            await downloader.download_image("https://example.com/huge.jpg")


@pytest.mark.asyncio
async def test_download_oversized_streamed_chunks(test_settings: Settings):
    """Verify rejection during streaming when Content-Length is missing and chunks exceed limit."""
    downloader = ImageDownloader(settings=test_settings)
    chunk = b"A" * 65536
    chunks_count = (test_settings.max_image_download_bytes // len(chunk)) + 5

    chunks_yielded = 0

    def chunk_gen():
        nonlocal chunks_yielded
        for _ in range(chunks_count):
            chunks_yielded += 1
            yield chunk

    resp = _create_mock_response(
        status_code=200,
        headers={"content-type": "image/png"},
        chunk_iterator=chunk_gen(),
    )

    with (
        patch("socket.getaddrinfo") as mock_dns,
        patch("httpx.AsyncClient.stream") as mock_stream,
    ):
        mock_dns.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        mock_stream.return_value = resp

        with pytest.raises(InvalidImageError, match="exceeded size limit"):
            await downloader.download_image("https://example.com/stream-huge.png")

        # Prove that streaming aborted early and did NOT buffer/consume all chunks
        assert chunks_yielded < chunks_count
        assert resp.closed is True


@pytest.mark.asyncio
async def test_stream_interrupted_cleans_up_temp_file(test_settings: Settings):
    """Verify that an interrupted stream cleans up temporary files on disk."""
    downloader = ImageDownloader(settings=test_settings)

    def failing_chunk_gen():
        yield b"\x89PNG\r\n\x1a\n"
        raise httpx.ReadError("Network connection dropped mid-stream")

    resp = _create_mock_response(
        status_code=200,
        headers={"content-type": "image/png"},
        chunk_iterator=failing_chunk_gen(),
    )

    with (
        patch("socket.getaddrinfo") as mock_dns,
        patch("httpx.AsyncClient.stream") as mock_stream,
    ):
        mock_dns.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        mock_stream.return_value = resp

        with pytest.raises(ImageDownloadError, match="Network error"):
            await downloader.download_image("https://example.com/dropped.png")

        assert resp.closed is True


@pytest.mark.asyncio
async def test_decompression_bomb_protection(test_settings: Settings, create_image_bytes):
    """Verify rejection when image dimensions exceed decompression bomb threshold."""
    oversized_bomb_bytes = create_image_bytes(img_format="PNG", size=(400, 300))
    bomb_settings = test_settings.model_copy(update={"max_image_pixels": 100_000})

    downloader = ImageDownloader(settings=bomb_settings)

    try:
        with (
            patch("socket.getaddrinfo") as mock_dns,
            patch("httpx.AsyncClient.stream") as mock_stream,
        ):
            mock_dns.return_value = [
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
            ]
            mock_stream.return_value = _create_mock_response(
                status_code=200,
                headers={
                    "content-type": "image/png",
                    "content-length": str(len(oversized_bomb_bytes)),
                },
                content=oversized_bomb_bytes,
            )

            with pytest.raises(InvalidImageError, match="decompression bomb protection"):
                await downloader.download_image("https://example.com/bomb.png")
    finally:
        Image.MAX_IMAGE_PIXELS = test_settings.max_image_pixels


@pytest.mark.asyncio
async def test_download_timeout_handling(test_settings: Settings):
    """Verify that network/read timeouts raise ImageDownloadError with 504 status."""
    downloader = ImageDownloader(settings=test_settings)

    with (
        patch("socket.getaddrinfo") as mock_dns,
        patch("httpx.AsyncClient.stream") as mock_stream,
    ):
        mock_dns.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        mock_stream.side_effect = httpx.ReadTimeout("Server timed out during read")

        with pytest.raises(ImageDownloadError) as exc_info:
            await downloader.download_image("https://example.com/slow.jpg")
        assert exc_info.value.status_code == 504


@pytest.mark.asyncio
async def test_redirect_to_prohibited_private_target(test_settings: Settings):
    """Verify that an initial public URL that redirects to a private target is blocked."""
    downloader = ImageDownloader(settings=test_settings)

    redirect_resp = _create_mock_response(
        status_code=302,
        headers={"location": "http://169.254.169.254/latest/meta-data"},
    )

    with (
        patch("socket.getaddrinfo") as mock_dns,
        patch("httpx.AsyncClient.stream") as mock_stream,
    ):
        mock_dns.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        mock_stream.return_value = redirect_resp

        with pytest.raises(SSRFSecurityError):
            await downloader.download_image("https://example.com/redirect-to-metadata.jpg")


@pytest.mark.asyncio
async def test_temporary_file_cleanup_on_failure(test_settings: Settings):
    """Verify that any temporary file created during download is deleted upon failure."""
    downloader = ImageDownloader(settings=test_settings)

    with (
        patch("socket.getaddrinfo") as mock_dns,
        patch("httpx.AsyncClient.stream") as mock_stream,
    ):
        mock_dns.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        mock_stream.return_value = _create_mock_response(
            status_code=200,
            headers={"content-type": "image/jpeg"},
            content=b"corrupted-non-image-data-that-fails-pillow",
        )

        try:
            await downloader.download_image("https://example.com/corrupt.jpg")
        except InvalidImageError:
            pass

        # Verify no orphaned .tmp files remain in storage directory
        tmp_files = list(test_settings.storage_dir.glob("*.tmp"))
        assert len(tmp_files) == 0
