import json
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

from app.stock_planning import StockPlanningError, plan_stock_action


@pytest.mark.asyncio
async def test_text_only_edit_does_not_search_or_call_llm(monkeypatch):
    monkeypatch.setattr("app.stock_planning.get_settings", lambda: pytest.fail("unexpected LLM call"))
    plan = await plan_stock_action(request="Altere apenas o título", mode="edit", slide_count=1)
    assert plan.action == "none"


@pytest.mark.asyncio
async def test_planning_retries_out_of_range_slide(monkeypatch):
    responses = iter([{"action": "replace", "query": "floresta", "slide_number": 3},
                      {"action": "replace", "query": "floresta", "slide_number": 1}])

    class FakeLLM:
        def __init__(self, **kwargs): pass
        async def ainvoke(self, messages): return AIMessage(content=json.dumps(next(responses)))

    monkeypatch.setattr("app.stock_planning.ChatOpenAI", FakeLLM)
    monkeypatch.setattr("app.stock_planning.get_settings", lambda: SimpleNamespace(openai_api_key="test", openai_chat_model="test"))
    plan = await plan_stock_action(request="troque a imagem", mode="edit", slide_count=1)
    assert plan.query == "floresta"
    assert plan.slide_number == 1


@pytest.mark.asyncio
async def test_multiple_image_request_is_rejected_without_partial_output(monkeypatch):
    class FakeLLM:
        def __init__(self, **kwargs): pass
        async def ainvoke(self, messages):
            return AIMessage(content=json.dumps({"action": "unsupported", "query": None, "slide_number": None}))
    monkeypatch.setattr("app.stock_planning.ChatOpenAI", FakeLLM)
    monkeypatch.setattr("app.stock_planning.get_settings", lambda: SimpleNamespace(openai_api_key="test", openai_chat_model="test"))
    with pytest.raises(StockPlanningError, match="planejar as imagens"):
        await plan_stock_action(request="Coloque fotos em todos os slides", mode="create", slide_count=3)


@pytest.mark.asyncio
async def test_explicit_photo_is_required_even_if_model_calls_it_optional(monkeypatch):
    class FakeLLM:
        def __init__(self, **kwargs): pass
        async def ainvoke(self, messages):
            return AIMessage(content=json.dumps({"action": "replace", "query": "coffee", "fallback_queries": ["coffee cup"], "image_required": False, "slide_number": 1}))
    monkeypatch.setattr("app.stock_planning.ChatOpenAI", FakeLLM)
    monkeypatch.setattr("app.stock_planning.get_settings", lambda: SimpleNamespace(openai_api_key="test", openai_chat_model="test"))
    plan = await plan_stock_action(request="Crie um post com foto de café", mode="create", slide_count=1)
    assert plan.image_required is True
    assert plan.fallback_queries == ["coffee cup"]


@pytest.mark.asyncio
async def test_preserving_photo_retries_none_with_slide_and_keeps_no_image_action(monkeypatch):
    messages_seen = []
    responses = iter([
        {"action": "none", "query": None, "slide_number": 1, "fallback_queries": [], "image_required": False},
        {"action": "none", "query": None, "slide_number": None, "fallback_queries": [], "image_required": False},
    ])

    class FakeLLM:
        def __init__(self, **kwargs): pass
        async def ainvoke(self, messages):
            messages_seen.append(messages)
            return AIMessage(content=json.dumps(next(responses)))

    monkeypatch.setattr("app.stock_planning.ChatOpenAI", FakeLLM)
    monkeypatch.setattr("app.stock_planning.get_settings", lambda: SimpleNamespace(openai_api_key="test", openai_chat_model="test"))
    plan = await plan_stock_action(request="Altere o título e preserve a fotografia atual", mode="edit", slide_count=1)
    assert plan.action == "none" and plan.query is None and plan.slide_number is None
    assert len(messages_seen) == 2
    feedback = json.loads(messages_seen[1][1].content)["feedback"]
    assert "slide_number=null" in feedback


@pytest.mark.asyncio
async def test_creation_retries_skipped_search_for_generic_request(monkeypatch):
    captured = []
    responses = iter([
        {"action": "none", "query": None, "slide_number": None, "image_required": False},
        {"action": "replace", "query": "holiday lights", "slide_number": None, "slide_numbers": [1, 3, 5], "image_required": False},
    ])
    class FakeLLM:
        def __init__(self, **kwargs): pass
        async def ainvoke(self, messages):
            captured.append(json.loads(messages[1].content))
            return AIMessage(content=json.dumps(next(responses)))
    monkeypatch.setattr("app.stock_planning.ChatOpenAI", FakeLLM)
    monkeypatch.setattr("app.stock_planning.get_settings", lambda: SimpleNamespace(openai_api_key="test", openai_chat_model="test"))
    plan = await plan_stock_action(request="Post motivacional sobre a chegada proxima das festas de fim de ano", mode="create", slide_count=7)
    assert plan.action == "replace" and plan.slide_numbers == [1, 3, 5]
    assert not plan.image_required
    assert "none" not in captured[0]["schema"]["properties"]["action"]["enum"]
    assert "selecione vários" in captured[1]["feedback"]


@pytest.mark.asyncio
@pytest.mark.parametrize("prompt", ["Crie sem imagens", "Post sem foto", "Não use fotografias", "Quero apenas texto", "Somente tipografia", "Não quero nenhuma imagem", "Não use fundo fotográfico"])
async def test_explicit_no_image_creation_never_calls_provider_or_llm(monkeypatch, prompt):
    monkeypatch.setattr("app.stock_planning.get_settings", lambda: pytest.fail("unexpected LLM call"))
    plan = await plan_stock_action(request=prompt, mode="create", slide_count=7)
    assert plan.action == "none" and plan.slide_number is None and plan.query is None
