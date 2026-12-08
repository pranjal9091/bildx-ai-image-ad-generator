"""Secure, SSRF-resistant asynchronous image downloader."""

import logging
import os
import shutil
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin

import httpx
from PIL import Image, UnidentifiedImageError

from app.core.config import Settings
from app.core.exceptions import (
    ImageDownloadError,
    InvalidImageError,
)
from app.core.security import SSRFSafeAsyncTransport, validate_safe_url

logger = logging.getLogger("bildx.downloader")

# Mapping of canonical PIL formats to standard file extensions
FORMAT_TO_EXTENSION = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
}


@dataclass
class DownloadedImage:
    """Metadata describing a safely downloaded and validated image asset."""

    file_path: Path
    format: str
    width: int
    height: int
    size_bytes: int


class ImageDownloader:
    """Downloads remote product images with strict SSRF and resource bounds."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        # Configure Pillow decompression bomb limit
        Image.MAX_IMAGE_PIXELS = settings.max_image_pixels

    async def download_image(self, url: str) -> DownloadedImage:
        """Download, validate, and durably store an image from a public URL.

        Enforces:
        - Strict SSRF hostname and IP validation
        - Manual redirect validation for each hop
        - Maximum download byte limits (Content-Length and streamed)
        - Allowed image MIME types (JPEG, PNG, WebP)
        - Decompression bomb prevention
        - Deep format and byte verification via Pillow
        - Cleanup of temporary files on failure
        """
        current_url = url
        redirect_count = 0
        temp_file_path: Path | None = None

        timeout = httpx.Timeout(
            connect=self.settings.image_download_connect_timeout,
            read=self.settings.image_download_read_timeout,
            write=5.0,
            pool=5.0,
        )

        transport = SSRFSafeAsyncTransport(verify=True)
        try:
            async with httpx.AsyncClient(
                transport=transport, timeout=timeout, follow_redirects=False
            ) as client:
                while True:
                    # Validate URL and resolve DNS against SSRF rules before connection
                    normalized_url, _ = validate_safe_url(current_url)

                    try:
                        # Open true streaming request to inspect headers and stream
                        # payload without buffering in memory
                        async with client.stream(
                            "GET",
                            normalized_url,
                            headers={"User-Agent": "BILDX-ImageAdBot/1.0 (+https://bildx.ai)"},
                        ) as response:
                            # Check for redirects
                            if response.status_code in (301, 302, 303, 307, 308):
                                redirect_count += 1
                                if redirect_count > self.settings.max_redirects:
                                    limit = self.settings.max_redirects
                                    raise ImageDownloadError(
                                        f"Too many redirects (exceeded limit of {limit}).",
                                        status_code=400,
                                        error_code="TOO_MANY_REDIRECTS",
                                    )

                                location = response.headers.get("location")
                                if not location:
                                    raise ImageDownloadError(
                                        "Redirect response missing 'Location' header.",
                                        status_code=400,
                                        error_code="INVALID_REDIRECT",
                                    )

                                # Resolve relative redirect targets
                                current_url = urljoin(current_url, location)
                                logger.info(
                                    f"Following redirect hop {redirect_count} to: {current_url}"
                                )
                                continue

                            # If not a redirect, ensure response status is 200 OK
                            if response.status_code != 200:
                                raise ImageDownloadError(
                                    f"Remote server returned HTTP {response.status_code}.",
                                    status_code=502,
                                    error_code="UPSTREAM_HTTP_ERROR",
                                )

                            # Inspect Content-Type header
                            raw_ct = response.headers.get("content-type", "")
                            content_type = raw_ct.split(";")[0].strip().lower()
                            if (
                                content_type
                                and content_type not in self.settings.allowed_image_mime_types
                            ):
                                allowed_types = ", ".join(self.settings.allowed_image_mime_types)
                                msg = (
                                    f"Unsupported Content-Type '{content_type}'. "
                                    f"Allowed types: {allowed_types}."
                                )
                                raise InvalidImageError(msg)

                            # Inspect Content-Length if provided
                            content_length_header = response.headers.get("content-length")
                            if content_length_header and content_length_header.isdigit():
                                content_length = int(content_length_header)
                                max_bytes = self.settings.max_image_download_bytes
                                if content_length > max_bytes:
                                    raise InvalidImageError(
                                        f"Image size ({content_length} bytes) exceeds maximum "
                                        f"permitted size of {max_bytes} bytes."
                                    )

                            # Stream payload into a secure temporary file with chunk-level
                            # byte enforcement
                            with tempfile.NamedTemporaryFile(
                                delete=False, suffix=".tmp"
                            ) as tmp_file:
                                temp_file_path = Path(tmp_file.name)
                                total_bytes = 0

                                try:
                                    async for chunk in response.aiter_bytes(chunk_size=65536):
                                        total_bytes += len(chunk)
                                        if total_bytes > self.settings.max_image_download_bytes:
                                            max_b = self.settings.max_image_download_bytes
                                            raise InvalidImageError(
                                                f"Downloaded image exceeded size limit of "
                                                f"{max_b} bytes."
                                            )
                                        tmp_file.write(chunk)
                                except Exception:
                                    tmp_file.close()
                                    if temp_file_path and temp_file_path.exists():
                                        try:
                                            os.unlink(temp_file_path)
                                        except OSError:
                                            pass
                                        temp_file_path = None
                                    raise

                            # Verify downloaded file is non-empty
                            if total_bytes == 0:
                                raise InvalidImageError(
                                    "Downloaded image response is empty (0 bytes)."
                                )

                            # We successfully downloaded the payload, break the redirect loop
                            break

                    except httpx.TimeoutException as e:
                        raise ImageDownloadError(
                            f"Connection timed out while fetching image from '{current_url}'.",
                            status_code=504,
                            error_code="IMAGE_DOWNLOAD_TIMEOUT",
                        ) from e
                    except httpx.RequestError as e:
                        raise ImageDownloadError(
                            f"Network error while connecting to '{current_url}': {e}",
                            status_code=502,
                            error_code="IMAGE_NETWORK_ERROR",
                        ) from e

            # Now validate actual image file contents using Pillow
            assert temp_file_path is not None

            try:
                with Image.open(temp_file_path) as img:
                    # img.verify() checks image integrity without decoding every raster pixel
                    img.verify()
                    img_format = img.format
                    img_width, img_height = img.size
            except Image.DecompressionBombError as e:
                raise InvalidImageError(
                    f"Image dimensions exceed safe processing thresholds "
                    f"(decompression bomb protection): {e}"
                ) from e
            except (UnidentifiedImageError, OSError, SyntaxError) as e:
                raise InvalidImageError(
                    f"File content is corrupted, empty, or not a valid image: {e}"
                ) from e

            # Also check total pixels directly against settings limit
            total_pixels = img_width * img_height
            if total_pixels > self.settings.max_image_pixels:
                raise InvalidImageError(
                    f"Image dimensions ({img_width}x{img_height}) exceed maximum allowed pixels "
                    f"of {self.settings.max_image_pixels} (decompression bomb protection)."
                )

            # Normalize and check format
            if not img_format or img_format.upper() not in FORMAT_TO_EXTENSION:
                allowed_formats = list(FORMAT_TO_EXTENSION.keys())
                raise InvalidImageError(
                    f"Unsupported image format '{img_format}'. "
                    f"Supported formats: {', '.join(allowed_formats)}."
                )

            if img_width <= 0 or img_height <= 0:
                raise InvalidImageError(f"Invalid image dimensions: {img_width}x{img_height}.")

            # Move validated file to durable storage with a secure UUID filename
            ext = FORMAT_TO_EXTENSION[img_format.upper()]
            safe_filename = f"{uuid.uuid4().hex}{ext}"
            self.settings.storage_dir.mkdir(parents=True, exist_ok=True)
            final_dest = self.settings.storage_dir / safe_filename

            shutil.move(str(temp_file_path), str(final_dest))
            temp_file_path = None  # Moved successfully, no need to unlink in finally

            return DownloadedImage(
                file_path=final_dest,
                format=img_format.upper(),
                width=img_width,
                height=img_height,
                size_bytes=total_bytes,
            )

        finally:
            # Clean up temporary file if still present due to failure
            if temp_file_path and temp_file_path.exists():
                try:
                    os.unlink(temp_file_path)
                except OSError as e:
                    logger.warning(f"Failed to remove temporary file '{temp_file_path}': {e}")
