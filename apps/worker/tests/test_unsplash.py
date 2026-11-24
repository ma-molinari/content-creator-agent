import httpx
import pytest
import logging
from io import StringIO
from unittest.mock import AsyncMock

from app.unsplash import ImageCandidate, ImageSearchError, download_image, search_images


@pytest.mark.asyncio
async def test_search_filters_results_and_preserves_provenance():
    def respond(request):
        assert request.url.params["query"] == "plantas"
        assert request.url.params["content_filter"] == "high"
        assert request.headers["Authorization"] == "Client-ID test-unsplash"
        assert request.headers["Accept-Version"] == "v1"
        valid = photo()
        return httpx.Response(200, json={"results": [valid,
            {**valid, "urls": {"regular": "http://localhost/image"}},
            {**valid, "user": None}, {**valid, "links": {}}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        result = await search_images(" plantas ", client=client)
    assert len(result) == 1
    assert result[0].creator == "Autora"
    assert result[0].source_url == "https://unsplash.com/photos/abc?utm_source=postmind&utm_medium=referral"
    assert result[0].license == "unsplash"


@pytest.mark.asyncio
async def test_search_fails_safely_on_rate_limit():
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(429))) as client:
        with pytest.raises(ImageSearchError):
            await search_images("plantas", client=client)


@pytest.mark.asyncio
async def test_invalid_search_does_not_request_api():
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: pytest.fail("unexpected request"))) as client:
        with pytest.raises(ValueError):
            await search_images("", client=client)


@pytest.mark.asyncio
async def test_download_restricts_host_and_checks_image_bytes():
    def candidate(url):
        return ImageCandidate("a", "", url, "https://commons.wikimedia.org/a", None, None,
                              "cc0", "https://creativecommons.org/publicdomain/zero/1.0/")

    def respond(request):
        assert "authorization" not in request.headers
        assert request.headers["user-agent"].startswith("PostMind/1.0 (")
        return httpx.Response(200, content=b"\xff\xd8\xffimage")

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        assert await download_image(candidate("https://images.unsplash.com/photo-123?ixid=test"), client=client) == b"\xff\xd8\xffimage"
        with pytest.raises(ImageSearchError):
            await download_image(candidate("https://evil.example/wikipedia/a.jpg"), client=client)


@pytest.mark.asyncio
async def test_download_rejects_redirect_and_oversized_image():
    candidate = ImageCandidate("a", "", "https://images.unsplash.com/photo-123?ixid=test",
                               "https://commons.wikimedia.org/a", None, None, "cc0",
                               "https://creativecommons.org/publicdomain/zero/1.0/")
    for response in [httpx.Response(302, headers={"Location": "https://evil.example"}),
                     httpx.Response(200, content=b"x" * (5 * 1024 * 1024 + 1))]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response)) as client:
            with pytest.raises(ImageSearchError):
                await download_image(candidate, client=client)


@pytest.mark.asyncio
@pytest.mark.parametrize(("response", "reason"), [
    (httpx.Response(429), "rate_limit"),
    (httpx.Response(503), "upstream"),
    (httpx.Response(200, json={"results": "invalid"}), "invalid_response"),
])
async def test_search_metrics_are_categorized_without_query(caplog, response, reason):
    caplog.set_level(logging.INFO, logger="app.unsplash")
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response)) as client:
        with pytest.raises(ImageSearchError):
            await search_images("consulta-privada-sentinela", client=client)
    messages = [record.getMessage() for record in caplog.records if record.name == "app.unsplash"]
    assert len(messages) == 1
    assert f"event=stock_search outcome=failed reason={reason}" in messages[0]
    assert "sentinela" not in messages[0]
    assert "http" not in messages[0]


@pytest.mark.asyncio
async def test_search_metrics_categorize_timeout(caplog):
    caplog.set_level(logging.INFO, logger="app.unsplash")
    client = AsyncMock()
    client.get.side_effect = httpx.ReadTimeout("consulta-privada-sentinela")
    with pytest.raises(ImageSearchError):
        await search_images("consulta-privada-sentinela", client=client)
    messages = [record.getMessage() for record in caplog.records if record.name == "app.unsplash"]
    assert len(messages) == 1
    assert "event=stock_search outcome=failed reason=timeout" in messages[0]
    assert "sentinela" not in messages[0]


@pytest.mark.asyncio
async def test_worker_lifespan_suppresses_httpx_url_logs(monkeypatch, caplog):
    from app.main import app, lifespan
    caplog.set_level(logging.INFO)
    httpx_logger = logging.getLogger("httpx")
    httpcore_logger = logging.getLogger("httpcore")
    old_levels = httpx_logger.level, httpcore_logger.level
    sink = StringIO()
    handler = logging.StreamHandler(sink)
    httpx_logger.addHandler(handler)
    monkeypatch.setattr("app.main.asyncio.sleep", AsyncMock())
    try:
        httpx_logger.setLevel(logging.INFO)
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"results": []}))) as client:
            await search_images("consulta-privada-sentinela", client=client)
        assert "consulta-privada-sentinela" in caplog.text
        assert "consulta-privada-sentinela" in sink.getvalue()
        caplog.clear()
        sink.seek(0)
        sink.truncate()
        async with lifespan(app):
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"results": []}))) as client:
                await search_images("consulta-privada-sentinela", client=client)
        assert "event=stock_search outcome=success reason=ok" in caplog.text
        assert "consulta-privada-sentinela" not in caplog.text
        assert "api.unsplash.com" not in caplog.text
        assert "consulta-privada-sentinela" not in sink.getvalue()
    finally:
        httpx_logger.removeHandler(handler)
        httpx_logger.setLevel(old_levels[0])
        httpcore_logger.setLevel(old_levels[1])


def photo(identifier="abc"):
    return {"id": identifier, "description": "Planta", "urls": {"regular": "https://images.unsplash.com/photo-123?ixid=test"},
            "links": {"html": f"https://unsplash.com/photos/{identifier}", "download_location": f"https://api.unsplash.com/photos/{identifier}/download?ixid=test"},
            "user": {"name": "Autora", "links": {"html": "https://unsplash.com/@ana"}}}


@pytest.fixture(autouse=True)
def configured_unsplash(monkeypatch):
    from pydantic import SecretStr
    from types import SimpleNamespace
    monkeypatch.setattr("app.unsplash.get_settings", lambda: SimpleNamespace(unsplash_access_key=SecretStr("test-unsplash")))


@pytest.mark.asyncio
async def test_missing_key_never_calls_api(monkeypatch):
    from pydantic import SecretStr
    from types import SimpleNamespace
    monkeypatch.setattr("app.unsplash.get_settings", lambda: SimpleNamespace(unsplash_access_key=SecretStr("")))
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: pytest.fail("unexpected request"))) as client:
        with pytest.raises(ImageSearchError, match="UNSPLASH_ACCESS_KEY"):
            await search_images("praia", client=client)


@pytest.mark.asyncio
async def test_tracking_uses_returned_endpoint_and_never_follows_redirects():
    from dataclasses import replace
    from app.unsplash import track_download
    calls = []
    def respond(request):
        calls.append(request)
        if request.url.path == "/search/photos":
            return httpx.Response(200, json={"results": [photo()]})
        assert request.url.path == "/photos/abc/download"
        assert request.url.params["ixid"] == "test"
        assert request.headers["authorization"] == "Client-ID test-unsplash"
        return httpx.Response(302, headers={"Location": "https://evil.test/"})
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        candidate = (await search_images("praia", client=client))[0]
        with pytest.raises(ImageSearchError):
            await track_download(candidate, client=client)
        with pytest.raises(ImageSearchError):
            await track_download(replace(candidate, download_location="https://evil.test/photos/abc/download"), client=client)
    assert len(calls) == 2


@pytest.mark.parametrize("url", [
    "https://images.unsplash.com.evil.test/photo-123?ixid=x",
    "https://user@images.unsplash.com/photo-123?ixid=x",
    "https://images.unsplash.com:443/photo-123?ixid=x",
    "https://images.unsplash.com/photo-123",
    "https://images.unsplash.com/photo-123?ixid=x#fragment",
    "https://images.unsplash.com/photo-123/../private?ixid=x",
])
def test_rejects_untrusted_cdn_urls(url):
    from app.unsplash import unsplash_image_url
    assert unsplash_image_url(url) is None
