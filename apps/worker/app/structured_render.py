"""Render validated structured slides and reject missing assets or clipped content."""

from __future__ import annotations

import base64
import logging
from html import escape
from typing import Mapping
from time import monotonic
from urllib.parse import urlsplit

import httpx
from playwright.async_api import Route, async_playwright

from app.unsplash import ImageCandidate, ImageSearchError, download_image, unsplash_image_url
from app.nodes.contrast_fix import _CONTRAST_FIX_JS
from app.post_document import ImageElement, PostDocumentV1, TextElement
from app.post_renderer import render_post
from app.post_document_v2 import PostDocumentV2
from app.post_document_v3 import ImageBackgroundV3, PostDocumentV3, used_asset_ids as used_v3_assets
from app.post_renderer_v3 import render_post_v3
from app.post_renderer_v2 import render_post_v2
from app.slide_asset_wait import wait_for_slide_images
from app.slide_design_checks import collect_design_violations
from app.state import RenderedSlide, SlideItem

_ALLOWED_HOSTS = frozenset({"fonts.googleapis.com", "fonts.gstatic.com"})
_FONT_NAMES = {"plus_jakarta_sans": "Plus Jakarta Sans", "inter": "Inter"}
logger = logging.getLogger(__name__)


async def _allow_font_route(route: Route) -> None:
    url = route.request.url
    parsed = urlsplit(url)
    if url.startswith("data:") or (parsed.scheme == "https" and parsed.hostname in _ALLOWED_HOSTS):
        await route.continue_()
    else:
        await route.abort()


def _image_data_url(data: bytes) -> str:
    if data.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        raise ValueError("unsupported image content")
    if len(data) > 5 * 1024 * 1024:
        raise ValueError("image exceeds size limit")
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


async def render_structured_post(
    document: PostDocumentV1 | PostDocumentV2 | PostDocumentV3, authorized_assets: Mapping[str, bytes | str],
) -> tuple[list[SlideItem], list[RenderedSlide]]:
    is_v3 = isinstance(document, PostDocumentV3)
    is_v2 = isinstance(document, PostDocumentV2) and not is_v3
    started = monotonic()
    try:
        slides = (render_post_v3(document, set(authorized_assets)) if is_v3 else
                  render_post_v2(document, set(authorized_assets)) if is_v2 else
                  render_post(document, set(authorized_assets)))
    except ValueError as exc:
        if is_v2:
            reason = "contrast" if str(exc) == "text contrast is insufficient" else "validation"
            logger.info("[metrics] event=structured_validation schema=2 outcome=failed reason=%s duration_ms=%d", reason, int((monotonic() - started) * 1000))
        raise
    if is_v2:
        logger.info("[metrics] event=structured_validation schema=2 outcome=success duration_ms=%d", int((monotonic() - started) * 1000))
    used_asset_ids = (used_v3_assets(document) if is_v3 else
                      {item.asset_id for slide in document.slides for item in slide.elements if isinstance(item, ImageElement)})
    image_urls: dict[str, str] = {}
    remote_urls: set[str] = set()
    for key in used_asset_ids:
        source = authorized_assets[key]
        if isinstance(source, str):
            if not is_v3 or unsplash_image_url(source) is None:
                raise ValueError("untrusted remote image URL")
            image_urls[key] = escape(source, quote=True)
            remote_urls.add(source)
        else:
            image_urls[key] = _image_data_url(source) + f"#asset-{key}"

    async def allow_assets(route: Route) -> None:
        if route.request.url in remote_urls and route.request.resource_type == "image":
            try:
                async with httpx.AsyncClient() as client:
                    data = await download_image(ImageCandidate("", "", route.request.url, "", None, None, "unsplash", ""), client=client)
                mime = _image_data_url(data).split(";", 1)[0].removeprefix("data:")
                await route.fulfill(status=200, content_type=mime, body=data)
            except ImageSearchError:
                await route.abort()
        else:
            await _allow_font_route(route)
    fixed_slides: list[SlideItem] = []
    images: list[RenderedSlide] = []
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(args=["--disable-background-networking", "--disable-extensions", "--no-default-browser-check"])
        try:
            for index, slide in enumerate(slides):
                html = slide["html"]
                violations = collect_design_violations(html)
                if violations:
                    if is_v2:
                        logger.info("[metrics] event=structured_render schema=2 outcome=failed reason=validation duration_ms=%d", int((monotonic() - started) * 1000))
                    raise ValueError("structured slide failed static design validation")
                inline_html = html
                references: dict[str, str] = {}
                for item in document.slides[index].elements:
                    if isinstance(item, ImageElement):
                        reference = f"attachment://{item.asset_id}"
                        data_url = image_urls[item.asset_id]
                        inline_html = inline_html.replace(f'src="{reference}"', f'src="{data_url}"')
                        if not isinstance(authorized_assets[item.asset_id], str):
                            references[data_url] = reference
                background = document.slides[index].background
                if is_v3 and isinstance(background, ImageBackgroundV3):
                    reference = f"attachment://{background.asset_id}"
                    data_url = image_urls[background.asset_id]
                    inline_html = inline_html.replace(f'src="{reference}"', f'src="{data_url}"')
                    if not isinstance(authorized_assets[background.asset_id], str):
                        references[data_url] = reference
                page = await browser.new_page(viewport={"width": 1080, "height": 1350})
                try:
                    await page.route("**/*", allow_assets)
                    await page.set_content(inline_html, wait_until="load", timeout=60_000)
                    fonts = sorted({_FONT_NAMES[item.style.font] for item in document.slides[index].elements if isinstance(item, TextElement)})
                    fonts_ok = await page.evaluate("""async fonts => {
                        await document.fonts.ready;
                        for (const family of fonts) {
                            const faces = await document.fonts.load(`16px '${family}'`);
                            if (!faces.length || faces.some(face => face.status !== 'loaded')) return false;
                        }
                        return true;
                    }""", fonts)
                    if not fonts_ok:
                        if is_v2:
                            logger.info("[metrics] event=structured_render schema=2 outcome=failed reason=font duration_ms=%d", int((monotonic() - started) * 1000))
                        raise ValueError("required font unavailable")
                    await wait_for_slide_images(page)
                    focal_positioned = False
                    if is_v3 and isinstance(background, ImageBackgroundV3) and background.focal_box is not None:
                        await page.evaluate("""box => {
                            const image = document.querySelector('.photo-background');
                            const main = document.querySelector('main');
                            const width = 1080, height = 1350, margin = 96;
                            const scale = Math.max(width / image.naturalWidth, height / image.naturalHeight);
                            const drawnWidth = image.naturalWidth * scale, drawnHeight = image.naturalHeight * scale;
                            const offset = (canvas, drawn, midpoint) => drawn > canvas
                                ? Math.max(canvas - drawn, Math.min(0, canvas / 2 - midpoint * drawn)) : 0;
                            const x = offset(width, drawnWidth, (box.left + box.right) / 200);
                            const y = offset(height, drawnHeight, (box.top + box.bottom) / 200);
                            const pctX = drawnWidth > width ? x / (width - drawnWidth) * 100 : 50;
                            const pctY = drawnHeight > height ? y / (height - drawnHeight) * 100 : 50;
                            image.style.objectPosition = `${pctX}% ${pctY}%`;
                            const focus = {left: x + drawnWidth * box.left / 100, right: x + drawnWidth * box.right / 100,
                                           top: y + drawnHeight * box.top / 100, bottom: y + drawnHeight * box.bottom / 100};
                            let best = null;
                            for (const cardWidth of [888, 560]) {
                                main.style.width = `${cardWidth}px`;
                                main.style.transform = 'none';
                                const card = main.getBoundingClientRect();
                                if (main.scrollHeight > main.clientHeight + 1 || main.scrollWidth > main.clientWidth + 1) continue;
                                for (const left of (cardWidth === 888 ? [margin] : [margin, width - margin - cardWidth])) {
                                    for (const top of [margin, height - margin - card.height]) {
                                        const area = Math.max(0, Math.min(left + cardWidth, focus.right) - Math.max(left, focus.left)) *
                                            Math.max(0, Math.min(top + card.height, focus.bottom) - Math.max(top, focus.top));
                                        if (best === null || area < best.area) best = {area, left, top, width: cardWidth};
                                    }
                                }
                            }
                            if (best !== null) {
                                main.style.width = `${best.width}px`;
                                main.style.transform = `translate(${best.left - margin}px, ${best.top - margin}px)`;
                            }
                        }""", background.focal_box.model_dump(mode="json"))
                        focal_positioned = True
                    clipped = await page.evaluate("""safeArea => {
                        const main = document.querySelector('main');
                        const bounds = main.getBoundingClientRect();
                        const style = getComputedStyle(main);
                        const left = bounds.left + (safeArea ? parseFloat(style.paddingLeft) : 0);
                        const right = bounds.right - (safeArea ? parseFloat(style.paddingRight) : 0);
                        const top = bounds.top + (safeArea ? parseFloat(style.paddingTop) : 0);
                        const bottom = bounds.bottom - (safeArea ? parseFloat(style.paddingBottom) : 0);
                        return [...main.querySelectorAll('.element')].some(el => {
                            const box = el.getBoundingClientRect();
                            const style = getComputedStyle(el);
                            const clipsX = style.overflowX !== 'visible';
                            const clipsY = style.overflowY !== 'visible';
                            return box.left < left - 1 || box.top < top - 1 ||
                                box.right > right + 1 || box.bottom > bottom + 1 ||
                                (el.scrollWidth > el.clientWidth + 1 &&
                                    (clipsX || box.left + el.scrollWidth > right + 1)) ||
                                (el.scrollHeight > el.clientHeight + 1 &&
                                    (clipsY || box.top + el.scrollHeight > bottom + 1));
                        });
                    }""", is_v2 or is_v3)
                    if clipped:
                        if is_v2:
                            logger.info("[metrics] event=structured_render schema=2 outcome=failed reason=overflow duration_ms=%d", int((monotonic() - started) * 1000))
                        raise ValueError("slide content exceeds canvas")
                    result = await page.evaluate(_CONTRAST_FIX_JS) if not (is_v2 or is_v3) else None
                    fixed_html = await page.content() if focal_positioned or (result and result.get("hadViolations")) else inline_html
                    for data_url, reference in references.items():
                        fixed_html = fixed_html.replace(data_url, reference)
                    jpeg = await page.screenshot(type="jpeg", quality=92, full_page=False)
                    fixed_slides.append({"filename": slide["filename"], "html": fixed_html})
                    images.append({"filename": slide["filename"].rsplit(".", 1)[0] + ".jpeg", "jpeg_bytes": jpeg})
                finally:
                    await page.close()
        finally:
            await browser.close()
    if is_v2:
        logger.info("[metrics] event=structured_render schema=2 outcome=success slides=%d duration_ms=%d", len(images), int((monotonic() - started) * 1000))
    return fixed_slides, images
