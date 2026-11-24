"""Search Unsplash and track selected photos without persisting originals."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import re
from time import monotonic
from urllib.parse import urlsplit, parse_qsl, urlencode, urlunsplit

import httpx

from app.config import get_settings


_SEARCH_URL = "https://api.unsplash.com/search/photos"
_MAX_IMAGE_BYTES = 5 * 1024 * 1024
_USER_AGENT = "PostMind/1.0 (https://github.com/ma-molinari/content-creator-agent)"
logger = logging.getLogger(__name__)


class ImageSearchError(Exception):
    """An image search could not be completed."""


@dataclass(frozen=True)
class ImageCandidate:
    id: str
    title: str
    image_url: str
    source_url: str
    creator: str | None
    creator_url: str | None
    license: str
    license_url: str
    category: str | None = None
    download_location: str = ""


def _https_url(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            return None
        if parsed.port not in (None, 443):
            return None
    except ValueError:
        return None
    return value


def unsplash_image_url(value: object) -> str | None:
    url = _https_url(value)
    if url is None:
        return None
    parsed = urlsplit(url)
    if (parsed.netloc != "images.unsplash.com" or parsed.fragment
            or not re.fullmatch(r"/photo-[A-Za-z0-9-]+", parsed.path)
            or not dict(parse_qsl(parsed.query)).get("ixid")):
        return None
    return url


def _attribution_url(value: object, prefix: str) -> str | None:
    url = _https_url(value)
    if url is None:
        return None
    parsed = urlsplit(url)
    if parsed.netloc != "unsplash.com" or not parsed.path.startswith(prefix) or len(parsed.path) <= len(prefix):
        return None
    params = dict(parse_qsl(parsed.query))
    params.update(utm_source="postmind", utm_medium="referral")
    return urlunsplit(parsed._replace(query=urlencode(params), fragment=""))


def _download_location(value: object, photo_id: str) -> str | None:
    url = _https_url(value)
    if url is None or not re.fullmatch(r"[A-Za-z0-9_-]+", photo_id):
        return None
    parsed = urlsplit(url)
    if parsed.netloc != "api.unsplash.com" or parsed.path != f"/photos/{photo_id}/download" or parsed.fragment:
        return None
    return url


def _api_headers() -> dict[str, str]:
    key = get_settings().unsplash_access_key.get_secret_value().strip()
    if not key:
        raise ImageSearchError("A busca de imagens não está configurada. Configure UNSPLASH_ACCESS_KEY no worker.")
    return {"Authorization": f"Client-ID {key}", "Accept-Version": "v1", "User-Agent": _USER_AGENT}


async def track_download(candidate: ImageCandidate, *, client: httpx.AsyncClient) -> None:
    """Record only the photo selected for inclusion, never rejected candidates."""
    location = _download_location(candidate.download_location, candidate.id)
    if location is None:
        raise ImageSearchError("Não foi possível registrar o uso da fotografia.")
    try:
        response = await client.get(location, headers=_api_headers(), timeout=10.0, follow_redirects=False)
        response.raise_for_status()
    except httpx.HTTPError:
        raise ImageSearchError("Não foi possível registrar o uso da fotografia.") from None


async def search_images(query: str, *, client: httpx.AsyncClient, limit: int = 10) -> list[ImageCandidate]:
    """Search photos with server-side authentication and bounded results."""
    query = query.strip()
    if not query or len(query) > 300 or not 1 <= limit <= 20:
        raise ValueError("invalid image search parameters")
    started = monotonic()
    try:
        response = await client.get(_SEARCH_URL, params={"query": query, "per_page": limit, "content_filter": "high"},
                                    headers=_api_headers(), timeout=10.0, follow_redirects=False)
        response.raise_for_status()
        data = response.json()
        results = data.get("results") if isinstance(data, dict) else None
        if not isinstance(results, list):
            raise ValueError("invalid search response")
        candidates = []
        for item in results[:limit]:
            if not isinstance(item, dict):
                continue
            urls, links, user = item.get("urls"), item.get("links"), item.get("user")
            if not all(isinstance(value, dict) for value in (urls, links, user)):
                continue
            identifier = item.get("id")
            if not isinstance(identifier, str) or not identifier:
                continue
            image_url = unsplash_image_url(urls.get("regular"))
            source_url = _attribution_url(links.get("html"), "/photos/")
            user_links = user.get("links")
            creator_url = _attribution_url(user_links.get("html"), "/@") if isinstance(user_links, dict) else None
            download_location = _download_location(links.get("download_location"), identifier)
            creator = user.get("name")
            if not all((image_url, source_url, creator_url, download_location)) or not isinstance(creator, str) or not creator.strip():
                continue
            title = item.get("description") or item.get("alt_description") or ""
            candidates.append(ImageCandidate(
                id=identifier, title=title if isinstance(title, str) else "",
                image_url=image_url, source_url=source_url, creator=creator,
                creator_url=creator_url, license="unsplash", license_url="https://unsplash.com/license",
                category="photograph", download_location=download_location,
            ))
        logger.info("[metrics] event=stock_search outcome=success reason=ok duration_ms=%d", int((monotonic() - started) * 1000))
        return candidates
    except (httpx.HTTPError, ValueError) as exc:
        if isinstance(exc, httpx.TimeoutException):
            reason = "timeout"
        elif isinstance(exc, httpx.HTTPStatusError):
            reason = "rate_limit" if exc.response.status_code == 429 else "upstream"
        elif isinstance(exc, httpx.HTTPError):
            reason = "network"
        else:
            reason = "invalid_response"
        logger.info("[metrics] event=stock_search outcome=failed reason=%s duration_ms=%d", reason, int((monotonic() - started) * 1000))
        raise ImageSearchError("Não foi possível buscar imagens no momento.") from None


async def download_image(candidate: ImageCandidate, *, client: httpx.AsyncClient) -> bytes:
    """Load candidate bytes transiently for vision; do not store these originals."""
    try:
        if unsplash_image_url(candidate.image_url) is None:
            raise ValueError("untrusted image URL")
        data = bytearray()
        async with client.stream("GET", candidate.image_url, headers={"User-Agent": _USER_AGENT}, timeout=15.0, follow_redirects=False) as response:
            response.raise_for_status()
            async for chunk in response.aiter_bytes():
                data.extend(chunk)
                if len(data) > _MAX_IMAGE_BYTES:
                    raise ValueError("image too large")
        raw = bytes(data)
        if not (raw.startswith(b"\xff\xd8\xff") or raw.startswith(b"\x89PNG\r\n\x1a\n")
                or (len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP")):
            raise ValueError("invalid image format")
        return raw
    except (httpx.HTTPError, ValueError) as exc:
        raise ImageSearchError("Não foi possível carregar a imagem selecionada.") from None
