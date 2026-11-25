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
    slide_numbers: list[int] = Field(default_factory=list, max_length=20)
    fallback_queries: list[str] = Field(default_factory=list, max_length=2)
    image_required: bool = True

    @model_validator(mode="after")
    def validate_action(self) -> Self:
        if self.action == "replace" and (not self.query or not self.query.strip() or (self.slide_number is None and not self.slide_numbers)):
            raise ValueError("search and slide are required")
        if self.action in ("none", "unsupported") and (self.query is not None or self.slide_number is not None or self.slide_numbers):
            raise ValueError("no image action must not include search or slide")
        if self.action != "replace" and self.fallback_queries:
            raise ValueError("fallback queries require an image action")
        if any(n < 1 or n > 20 for n in self.slide_numbers) or len(set(self.slide_numbers)) != len(self.slide_numbers):
            raise ValueError("invalid slide numbers")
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
                     max_tokens=1000)
    system = ("Retorne JSON conforme o schema. Para replace informe query em inglês com palavras visuais genéricas, "
              "sem nomes próprios ou dados pessoais, e slide_numbers com todos os números de slides solicitados. "
              "Defina slide_number como null e fallback_queries com até duas buscas genéricas. "
              "Em pedidos vagos de várias imagens selecione alguns slides distribuídos. Em criação de carrossel "
              "sem quantidade especificada selecione alguns slides distribuídos, incluindo a capa; em post único selecione 1. "
              "Quando o usuário indicar slides específicos respeite exatamente esses números. "
              "Em edição escolha none quando a imagem deve ser preservada ou nenhuma troca for solicitada. "
              "Para none use query=null, slide_number=null, slide_numbers=[] e fallback_queries=[]. "
              "Use image_required=true se imagens foram explicitamente solicitadas; caso contrário false.")
    schema = StockPlan.model_json_schema()
    if mode == "create":
        schema["properties"]["action"]["enum"] = ["replace", "unsupported"]
    payload = {"request": request, "mode": mode, "slideCount": slide_count, "schema": schema}
    for _ in range(3):
        response = await llm.ainvoke([SystemMessage(content=system), HumanMessage(content=json.dumps(payload, ensure_ascii=False))])
        try:
            plan = StockPlan.model_validate_json(langchain_message_text(response))
            if mode == "create" and plan.action == "none":
                raise ValueError("creation requires a cover image search")
            if any(n > slide_count for n in ([plan.slide_number] if plan.slide_number else []) + plan.slide_numbers):
                raise ValueError("slide outside post")
            if plan.action == "unsupported":
                raise StockPlanningError("Não foi possível planejar as imagens solicitadas.")
            if mode == "create" and plan.action == "replace" and slide_count > 1 and len(plan.slide_numbers or ([plan.slide_number] if plan.slide_number else [])) == 1 and not re.search(r"\b(?:apenas|somente|s[oó]|uma|um|1)\b.{0,30}\b(?:foto|imagem|slide|capa)\b", request, re.IGNORECASE):
                raise ValueError("select multiple slides for carousel")
            if plan.action == "replace" and (mode == "edit" or re.search(r"\b(?:imagem|imagens|foto|fotos|fotografia|fotografias|fotográfico|fotográfica|fundo)\b", request, re.IGNORECASE)):
                plan = plan.model_copy(update={"image_required": True})
            return plan
        except (ValidationError, ValueError):
            payload["feedback"] = ("A resposta não respeitou o schema ou o número de slides. "
                                   "Para none ou unsupported, use query=null, slide_number=null e fallback_queries=[]. "
                                   "Para replace, informe query não vazia e slide_number entre 1 e slideCount. "
                                   "Informe slide_numbers sem repetição e dentro do número de slides. Em carrossel genérico selecione vários. Corrija o JSON.")
    raise ValueError("Não foi possível identificar a imagem solicitada. Reformule o pedido.")
