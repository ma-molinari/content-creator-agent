"""Plan and apply an Unsplash image to a versioned structured document."""

from typing import AbstractSet, Literal

import httpx

from app.post_document_v3 import PostDocumentV3
from app.unsplash import ImageSearchError
from app.stock_edits import set_stock_background
from app.stock_planning import StockPlan, plan_stock_action
from app.stock_selection import NoSuitableImageError, select_stock_image


async def apply_stock_image(document: PostDocumentV3, *, request: str, mode: Literal["create", "edit"],
                            authorized_assets: AbstractSet[str], client: httpx.AsyncClient,
                            plan: StockPlan | None = None) -> tuple[PostDocumentV3, dict[str, str], bool]:
    plan = plan or await plan_stock_action(request=request, mode=mode, slide_count=len(document.slides))
    if plan.action == "none":
        return document, {}, []
    numbers = plan.slide_numbers or [plan.slide_number]
    excluded = {credit.source_url for credit in document.credits.values()}
    selected: dict[str, str] = {}
    failed: list[int] = []
    result = document
    queries = list(dict.fromkeys(query.strip() for query in [plan.query, *plan.fallback_queries] if query.strip()))
    for number in numbers:
        image = None
        for query in queries:
            try:
                image = await select_stock_image(query, client=client, exclude_sources=frozenset(excluded), relevance_query=plan.query)
                break
            except NoSuitableImageError:
                continue
            except ImageSearchError:
                break
        if image is None:
            failed.append(number)
            continue
        excluded.add(image.credit.source_url)
        selected[image.asset_id] = image.image_url
        result = set_stock_background(result, slide_id=result.slides[number - 1].id, asset_id=image.asset_id,
                                      credit=image.credit, authorized_assets=authorized_assets | set(selected),
                                      focal_box=image.focal_box)
    return result, selected, failed
