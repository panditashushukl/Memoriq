"""Safe image search and SSRF-hardened image downloader.

Strictly searches existing public images (Wikimedia Commons API) and never generates
images via Gemini or any image-generation model.
"""

from __future__ import annotations

import asyncio
import html
import ipaddress
import logging
import re
import socket
from typing import Any, Protocol
from urllib.parse import urljoin, urlparse

import httpx

from app.core.config import Settings
from app.core.errors import AppError
from app.schemas.image import ImageSearchResult
from app.services.image_storage import ALLOWED_IMAGE_CONTENT_TYPES, detect_image_type

logger = logging.getLogger(__name__)

_WIKIMEDIA_API_URL = "https://commons.wikimedia.org/w/api.php"
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_FILE_PREFIX_RE = re.compile(r"^File:", re.IGNORECASE)
_EXT_SUFFIX_RE = re.compile(r"\.[A-Za-z0-9]{2,5}$")
_MAX_REDIRECTS = 3
_MIN_IMAGE_DIM = 120


def _strip_html(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = html.unescape(_HTML_TAG_RE.sub("", raw)).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:200] if cleaned else None


def _clean_wikimedia_title(raw_title: str) -> str:
    title = _FILE_PREFIX_RE.sub("", raw_title or "").strip()
    title = _EXT_SUFFIX_RE.sub("", title)
    return title.replace("_", " ").strip() or "Image"


def _is_public_ip(ip_str: str) -> bool:
    addr = ipaddress.ip_address(ip_str)
    return not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


async def validate_public_https_url(raw_url: str) -> str:
    """Validate that URL is HTTPS and resolves strictly to public, routable IP addresses."""
    url = raw_url.strip()
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise AppError(
            "Only valid HTTPS image URLs are allowed.",
            status_code=400,
            code="INVALID_IMAGE_URL",
        )
    if parsed.username or parsed.password:
        raise AppError(
            "Image URLs with embedded credentials are not allowed.",
            status_code=400,
            code="INVALID_IMAGE_URL",
        )

    hostname = parsed.hostname.strip().lower()
    if hostname in ("localhost", "localhost.localdomain") or hostname.endswith(".local"):
        raise AppError(
            "This image URL cannot be fetched.",
            status_code=400,
            code="BLOCKED_IMAGE_HOST",
        )

    # Reject literal private/loopback IPs directly
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        if not _is_public_ip(hostname):
            raise AppError(
                "This image URL cannot be fetched.",
                status_code=400,
                code="BLOCKED_IMAGE_HOST",
            )
        return url

    port = parsed.port or 443
    try:
        infos = await asyncio.to_thread(
            socket.getaddrinfo,
            hostname,
            port,
            type=socket.SOCK_STREAM,
        )
    except socket.gaierror as exc:
        raise AppError(
            "We couldn't reach that image host.",
            status_code=400,
            code="UNREACHABLE_IMAGE_HOST",
        ) from exc

    if not infos:
        raise AppError(
            "We couldn't reach that image host.",
            status_code=400,
            code="UNREACHABLE_IMAGE_HOST",
        )

    for info in infos:
        ip_str = str(info[4][0])
        if not _is_public_ip(ip_str):
            raise AppError(
                "This image URL cannot be fetched.",
                status_code=400,
                code="BLOCKED_IMAGE_HOST",
            )
    return url


class ImageSearchProvider(Protocol):
    async def search_images(self, query: str, *, limit: int = 6) -> list[ImageSearchResult]: ...

    async def fetch_image_bytes(
        self,
        image_url: str,
        *,
        max_bytes: int,
    ) -> tuple[bytes, str, str]: ...


class WikimediaImageSearchProvider:
    """Zero-key educational image search backed by Wikimedia Commons API."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 10.0,
        user_agent: str = "Memoriq/1.1 (spaced-repetition study app)",
    ) -> None:
        self.timeout_seconds = max(2.0, float(timeout_seconds))
        self.user_agent = user_agent.strip() or "Memoriq/1.1"

    def _headers(self) -> dict[str, str]:
        return {"User-Agent": self.user_agent, "Accept": "application/json"}

    async def search_images(self, query: str, *, limit: int = 6) -> list[ImageSearchResult]:
        clean_query = query.strip()
        if not clean_query:
            return []
        bounded_limit = max(1, min(12, int(limit)))
        params = {
            "action": "query",
            "generator": "search",
            "gsrnamespace": "6",
            "gsrsearch": f"{clean_query} filetype:bitmap",
            "gsrlimit": str(min(20, bounded_limit * 2)),
            "prop": "imageinfo",
            "iiprop": "url|mime|size|extmetadata",
            "iiurlwidth": "960",
            "format": "json",
            "origin": "*",
        }

        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                headers=self._headers(),
                follow_redirects=True,
            ) as client:
                resp = await client.get(_WIKIMEDIA_API_URL, params=params)
                resp.raise_for_status()
                payload = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Wikimedia image search failed", extra={"error": str(exc)[:200]})
            return []

        pages: dict[str, Any] = payload.get("query", {}).get("pages", {}) or {}
        ordered_pages = sorted(pages.values(), key=lambda p: int(p.get("index", 9999)))

        results: list[ImageSearchResult] = []
        for page in ordered_pages:
            infos = page.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            mime = str(info.get("mime") or "").lower()
            if mime not in ALLOWED_IMAGE_CONTENT_TYPES:
                continue

            width = int(info.get("thumbwidth") or info.get("width") or 0)
            height = int(info.get("thumbheight") or info.get("height") or 0)
            if width < _MIN_IMAGE_DIM or height < _MIN_IMAGE_DIM:
                continue

            thumb_url = str(info.get("thumburl") or info.get("url") or "").strip()
            full_url = str(info.get("url") or thumb_url).strip()
            # Prefer sized thumbnail (~960px) to keep downloads fast and storage light
            chosen_url = thumb_url if thumb_url.startswith("https://") else full_url
            if not chosen_url.startswith("https://"):
                continue

            meta = info.get("extmetadata") or {}
            artist = _strip_html((meta.get("Artist") or {}).get("value"))
            license_name = _strip_html((meta.get("LicenseShortName") or {}).get("value"))
            attribution_parts = [p for p in (artist, license_name) if p]
            attribution = " - ".join(attribution_parts)[:240] if attribution_parts else None

            desc_url = str(info.get("descriptionurl") or "").strip() or None
            if desc_url and not desc_url.startswith("https://"):
                desc_url = None

            results.append(
                ImageSearchResult(
                    title=_clean_wikimedia_title(str(page.get("title") or "")),
                    image_url=chosen_url,
                    thumbnail_url=thumb_url if thumb_url.startswith("https://") else chosen_url,
                    content_type=mime,
                    width=width or None,
                    height=height or None,
                    source_page_url=desc_url,
                    attribution=attribution,
                )
            )
            if len(results) >= bounded_limit:
                break

        return results

    async def fetch_image_bytes(
        self,
        image_url: str,
        *,
        max_bytes: int,
    ) -> tuple[bytes, str, str]:
        current_url = await validate_public_https_url(image_url)
        async with httpx.AsyncClient(
            timeout=self.timeout_seconds,
            headers={"User-Agent": self.user_agent, "Accept": "image/*"},
            follow_redirects=False,
        ) as client:
            for _hop in range(_MAX_REDIRECTS + 1):
                async with client.stream("GET", current_url) as resp:
                    if resp.status_code in (301, 302, 303, 307, 308):
                        location = resp.headers.get("location")
                        if not location:
                            raise AppError(
                                "The image redirect was invalid.",
                                status_code=400,
                                code="INVALID_IMAGE_URL",
                            )
                        next_url = urljoin(current_url, location)
                        current_url = await validate_public_https_url(next_url)
                        continue

                    if resp.status_code >= 400:
                        raise AppError(
                            "Could not download the selected image.",
                            status_code=400,
                            code="IMAGE_DOWNLOAD_FAILED",
                        )

                    content_length = resp.headers.get("content-length")
                    if content_length and content_length.isdigit() and int(content_length) > max_bytes:
                        raise AppError(
                            f"That image exceeds the {max_bytes // (1024 * 1024)} MB size limit.",
                            status_code=413,
                            code="IMAGE_TOO_LARGE",
                        )

                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in resp.aiter_bytes(chunk_size=65536):
                        total += len(chunk)
                        if total > max_bytes:
                            raise AppError(
                                f"That image exceeds the {max_bytes // (1024 * 1024)} MB size limit.",
                                status_code=413,
                                code="IMAGE_TOO_LARGE",
                            )
                        chunks.append(chunk)

                    raw = b"".join(chunks)
                    detected = detect_image_type(raw)
                    if detected is None:
                        raise AppError(
                            "The selected URL did not return a supported image (PNG, JPG, WebP, or GIF).",
                            status_code=400,
                            code="UNSUPPORTED_IMAGE_TYPE",
                        )
                    content_type, ext = detected
                    return raw, content_type, ext

        raise AppError(
            "Too many redirects while downloading this image.",
            status_code=400,
            code="IMAGE_DOWNLOAD_FAILED",
        )


def build_image_search_provider(settings: Settings) -> ImageSearchProvider:
    return WikimediaImageSearchProvider(
        timeout_seconds=settings.image_search_timeout_seconds,
        user_agent=settings.image_search_user_agent,
    )
