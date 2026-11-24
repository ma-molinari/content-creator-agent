import httpx
import pytest
import logging
from unittest.mock import AsyncMock
from types import SimpleNamespace
from langchain_core.messages import AIMessage

from app.unsplash import ImageSearchError
from tests.test_unsplash import configured_unsplash, photo
from app.stock_selection import PhotoChoice, _plain_credit, select_stock_image


def choice(index=0):
    return PhotoChoice.model_validate({"index": index, "focalBox": {"left": 20, "top": 10, "right": 80, "bottom": 60}})


def response(request):
    if request.url.path.endswith("/download"):
        return httpx.Response(200, json={"url": "https://images.unsplash.com/photo-123?ixid=test"})
    if request.url.host == "api.unsplash.com":
        item = photo("a")
        item["description"] = "Praia"
        item["user"]["name"] = "Ana"
        return httpx.Response(200, json={"results": [item]})
    return httpx.Response(200, content=b"\xff\xd8\xffimage")


@pytest.mark.asyncio
async def test_selection_keeps_original_credit_and_image_bytes(monkeypatch):
    monkeypatch.setattr("app.stock_selection._choose_photo", AsyncMock(return_value=choice()))
    async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as client:
        selected = await select_stock_image("praia", client=client)
    assert selected.image_url == "https://images.unsplash.com/photo-123?ixid=test"
    assert selected.credit.creator_url == "https://unsplash.com/@ana?utm_source=postmind&utm_medium=referral"
    assert selected.asset_id.startswith("stock_")
    assert selected.content.startswith(b"\xff\xd8\xff")
    assert selected.credit.creator == "Ana"
    assert selected.credit.source_url == "https://unsplash.com/photos/a?utm_source=postmind&utm_medium=referral"


@pytest.mark.asyncio
async def test_selection_never_reuses_excluded_source():
    async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as client:
        with pytest.raises(ImageSearchError):
            await select_stock_image("praia", client=client, exclude_sources=frozenset({"https://unsplash.com/photos/a?utm_source=postmind&utm_medium=referral"}))


def test_credits_strip_markup_and_hidden_metadata():
    assert _plain_credit('<div>Fotografia <b>de café</b><span style="display: none">metadado</span><script>ruim()</script></div>') == 'Fotografia de café'


@pytest.mark.asyncio
async def test_vision_chooses_photo_instead_of_first_painting(monkeypatch):
    from app.unsplash import ImageCandidate
    from app.stock_selection import _choose_photo
    captured = []
    class FakeLLM:
        def __init__(self, **kwargs): pass
        async def ainvoke(self, messages):
            captured.extend(messages)
            return AIMessage(content='{"index":1,"focalBox":{"left":20,"top":10,"right":80,"bottom":60}}')
    monkeypatch.setattr("app.stock_selection.ChatOpenAI", FakeLLM)
    monkeypatch.setattr("app.stock_selection.get_settings", lambda: SimpleNamespace(openai_api_key="test", reference_vision_model="test"))
    candidate = ImageCandidate("a", "café", "https://upload.wikimedia.org/wikipedia/a.jpg", "https://example.org/a", None, None, "cc0", "https://creativecommons.org/publicdomain/zero/1.0/")
    selected = await _choose_photo("coffee", [(candidate, b"\xff\xd8\xfffirst"), (candidate, b"\xff\xd8\xffsecond")])
    assert selected.index == 1
    assert selected.focal_box.top == 10
    assert len([block for block in captured[1].content if block["type"] == "image_url"]) == 2


@pytest.mark.asyncio
async def test_vision_rejects_when_no_photograph_matches(monkeypatch):
    from app.unsplash import ImageCandidate
    from app.stock_selection import _choose_photo
    class FakeLLM:
        def __init__(self, **kwargs): pass
        async def ainvoke(self, messages): return AIMessage(content='{"index":null,"focalBox":null}')
    monkeypatch.setattr("app.stock_selection.ChatOpenAI", FakeLLM)
    monkeypatch.setattr("app.stock_selection.get_settings", lambda: SimpleNamespace(openai_api_key="test", reference_vision_model="test"))
    candidate = ImageCandidate("a", "pintura", "https://upload.wikimedia.org/wikipedia/a.jpg", "https://example.org/a", None, None, "cc0", "https://creativecommons.org/publicdomain/zero/1.0/")
    assert await _choose_photo("coffee", [(candidate, b"\xff\xd8\xffimage")]) is None


@pytest.mark.asyncio
async def test_selection_tries_next_batch_when_first_is_not_relevant(monkeypatch):
    def many(request):
        if request.url.path.endswith("/download"):
            return httpx.Response(200, json={})
        if request.url.host != "api.unsplash.com":
            return httpx.Response(200, content=b"\xff\xd8\xffimage")
        photos = [photo(str(i)) for i in range(6)]
        return httpx.Response(200, json={"results": photos})
    choose = AsyncMock(side_effect=[None, choice()])
    monkeypatch.setattr("app.stock_selection._choose_photo", choose)
    async with httpx.AsyncClient(transport=httpx.MockTransport(many)) as client:
        selected = await select_stock_image("café", client=client)
    assert selected.credit.source_url == "https://unsplash.com/photos/5?utm_source=postmind&utm_medium=referral"
    assert choose.await_count == 2


@pytest.mark.asyncio
async def test_selection_metrics_report_outcomes_without_private_data(monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="app.stock_selection")
    choose = AsyncMock(return_value=choice())
    monkeypatch.setattr("app.stock_selection._choose_photo", choose)
    async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as client:
        await select_stock_image("consulta-privada-sentinela", client=client)
        choose.return_value = None
        with pytest.raises(ImageSearchError):
            await select_stock_image("consulta-privada-sentinela", client=client)
        choose.side_effect = ImageSearchError("erro-privado-sentinela")
        with pytest.raises(ImageSearchError):
            await select_stock_image("consulta-privada-sentinela", client=client)
    messages = [record.getMessage() for record in caplog.records if record.name == "app.stock_selection"]
    assert len(messages) == 3
    assert "event=stock_selection outcome=success reason=ok" in messages[0]
    assert "event=stock_selection outcome=failed reason=no_candidate" in messages[1]
    assert "event=stock_selection outcome=failed reason=vision" in messages[2]
    assert all("sentinela" not in message and "http" not in message and "Praia" not in message for message in messages)


@pytest.mark.asyncio
async def test_selection_metrics_distinguish_search_and_download_failure(caplog):
    caplog.set_level(logging.INFO, logger="app.stock_selection")
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(503))) as client:
        with pytest.raises(ImageSearchError):
            await select_stock_image("sentinela", client=client)

    def download_fails(request):
        return response(request) if request.url.host == "api.unsplash.com" else httpx.Response(503)

    async with httpx.AsyncClient(transport=httpx.MockTransport(download_fails)) as client:
        with pytest.raises(ImageSearchError):
            await select_stock_image("sentinela", client=client)
    messages = [record.getMessage() for record in caplog.records if record.name == "app.stock_selection"]
    assert len(messages) == 2
    assert "outcome=failed reason=search" in messages[0]
    assert "outcome=failed reason=download" in messages[1]
    assert all("sentinela" not in message and "http" not in message for message in messages)


@pytest.mark.asyncio
async def test_only_selected_photo_is_tracked(monkeypatch):
    calls = []
    def respond(request):
        calls.append(request.url.path)
        return response(request)
    choose = AsyncMock(return_value=None)
    monkeypatch.setattr("app.stock_selection._choose_photo", choose)
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(ImageSearchError):
            await select_stock_image("praia", client=client)
        assert not any(path.endswith("/download") for path in calls)
        choose.return_value = choice()
        await select_stock_image("praia", client=client)
    assert calls.count("/photos/a/download") == 1
