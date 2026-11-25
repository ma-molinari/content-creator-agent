"""Convert a user request into a bounded image search query."""

import json
import re
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import Field, ValidationError, model_validator
from typing_extensions import Self

from app.config import get_settings
from app.llm_messages import langchain_message_text
from app.post_document import _StrictModel


_NO_STOCK_IMAGE = re.compile(
    r"\b(?:sem\s+(?:nenhuma\s+)?(?:image(?:m|ns)|fotos?|fotografias?)|"
    r"n[aã]o\s+(?:use|usar|inclua|incluir|adicione|adicionar|coloque|utilize|utilizar|quero)\s+"
    r"(?:(?:nenhuma|qualquer)\s+)?(?:image(?:m|ns)|fotos?|fotografias?|fundo\s+fotogr[áa]fico)|"
    r"(?:apenas|somente|s[oó])\s+(?:texto|tipografia))\b", re.IGNORECASE,
)


class StockPlanningError(Exception):
    """The requested image operation cannot be applied safely."""


class StockPlan(_StrictModel):
    action: Literal["none", "replace", "unsupported"]
    query: str | None = Field(max_length=120)
    slide_number: int | None = Field(ge=1, le=20)
    fallback_queries: list[str] = Field(default_factory=list, max_length=2)
    image_required: bool = True

    @model_validator(mode="after")
    def validate_action(self) -> Self:
        if self.action == "replace" and (not self.query or not self.query.strip() or self.slide_number is None):
            raise ValueError("search and slide are required")
        if self.action in ("none", "unsupported") and (self.query is not None or self.slide_number is not None):
            raise ValueError("no image action must not include search or slide")
        if self.action != "replace" and self.fallback_queries:
            raise ValueError("fallback queries require an image action")
        if any(not query.strip() or len(query) > 120 for query in self.fallback_queries):
            raise ValueError("invalid fallback query")
        return self


async def plan_stock_action(*, request: str, mode: Literal["create", "edit"], slide_count: int) -> StockPlan:
    if mode == "edit" and not re.search(r"\b(?:imagem|imagens|foto|fotos|fotografia|fotografias|fundo)\b", request, re.IGNORECASE):
        return StockPlan(action="none", query=None, slide_number=None)
    if mode == "create" and _NO_STOCK_IMAGE.search(request):
        return StockPlan(action="none", query=None, slide_number=None, image_required=False)
    settings = get_settings()
    llm = ChatOpenAI(api_key=settings.openai_api_key, model=settings.openai_chat_model, temperature=0,
                     max_tokens=500)
    system = ("Retorne somente JSON conforme o schema. Na criação, escolha replace e o primeiro slide, "
              "exceto quando o usuário pedir sem imagens. Na edição, escolha replace somente se o usuário "
              "pedir adicionar ou trocar uma imagem de fundo; caso contrário escolha none. "
              "Para none ou unsupported, query e slide_number devem ser null e fallback_queries deve ser []. "
              "Preservar a fotografia atual significa none, mesmo se o pedido mencionar foto ou fundo. "
              "Somente para replace, use slide 1 quando não especificado. Se o pedido exigir imagens em mais de um slide, escolha unsupported; "
              "nunca ignore parte do pedido. A busca deve conter apenas palavras genéricas para encontrar uma "
              "fotografia; nunca inclua nomes próprios, dados pessoais ou trechos privados do pedido. "
              "Para replace forneça fallback_queries com até duas buscas diferentes, mais curtas e genéricas, "
              "em inglês, relacionadas visualmente ao tema, sem dados pessoais. "
              "Na criação defina image_required como true se o usuário pediu imagem, foto, fotografia ou fundo "
              "fotográfico; false quando a foto é apenas uma escolha automática não solicitada. "
              "Na edição a imagem solicitada sempre é obrigatória. "
              "A quantidade de slides do carrossel não é a quantidade de imagens solicitadas. Por exemplo, "
              "'três slides com uma foto apenas na capa' exige uma imagem e deve resultar em replace, "
              "slide_number 1; 'uma foto diferente em cada um dos três slides' deve resultar em unsupported.")
    schema = StockPlan.model_json_schema()
    if mode == "create":
        schema["properties"]["action"]["enum"] = ["replace", "unsupported"]
        system += (" Neste pedido de criação, a busca de foto para a capa é automática e obrigatória, "
                   "mesmo que o usuário não mencione imagens. Não escolha none. image_required indica "
                   "se é permitido fallback após uma busca sem resultado; false não significa pular a busca.")
    payload = {"request": request, "mode": mode, "slideCount": slide_count, "schema": schema}
    for _ in range(3):
        response = await llm.ainvoke([SystemMessage(content=system), HumanMessage(content=json.dumps(payload, ensure_ascii=False))])
        try:
            plan = StockPlan.model_validate_json(langchain_message_text(response))
            if mode == "create" and plan.action == "none":
                raise ValueError("creation requires a cover image search")
            if plan.slide_number is not None and plan.slide_number > slide_count:
                raise ValueError("slide outside post")
            if plan.action == "unsupported":
                raise StockPlanningError("Por enquanto, solicite uma imagem por vez.")
            if plan.action == "replace" and (mode == "edit" or re.search(r"\b(?:imagem|imagens|foto|fotos|fotografia|fotografias|fotográfico|fotográfica|fundo)\b", request, re.IGNORECASE)):
                plan = plan.model_copy(update={"image_required": True})
            return plan
        except (ValidationError, ValueError):
            payload["feedback"] = ("A resposta não respeitou o schema ou o número de slides. "
                                   "Para none ou unsupported, use query=null, slide_number=null e fallback_queries=[]. "
                                   "Para replace, informe query não vazia e slide_number entre 1 e slideCount. "
                                   "Na criação, none é proibido: tente buscar uma fotografia para a capa. Corrija o JSON.")
    raise ValueError("Não foi possível identificar a imagem solicitada. Reformule o pedido.")
