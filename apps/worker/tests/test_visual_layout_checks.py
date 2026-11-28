"""Browser geometry and retry behaviour for HTML visual checks."""

import unittest

from playwright.async_api import async_playwright

from app.nodes.validate_visual_layout import restore_visual_fallback, validate_visual_layout
from app.visual_layout_checks import VISUAL_LAYOUT_JS, repeated_layouts


class TestVisualPolicy(unittest.TestCase):
    def test_retries_then_warns_or_recovers(self):
        state = {"slides_html": [{"filename": "s.html"}], "rendered_slides": [{"filename": "s.jpeg"}], "visual_diagnostics": ["colisão"]}
        first = validate_visual_layout(state)
        self.assertEqual(first["visual_route"], "retry")
        self.assertEqual(validate_visual_layout({**state, **first})["visual_warning"], True)
        self.assertFalse(validate_visual_layout({**state, **first, "visual_diagnostics": []})["visual_warning"])
        self.assertTrue(restore_visual_fallback({**state, **first})["visual_warning"])
        self.assertEqual(restore_visual_fallback({})["visual_route"], "fail")
        self.assertTrue(validate_visual_layout({**state, **first, "rendered_slides": []})["visual_warning"])

    def test_repetition_needs_three_similar_slides(self):
        cells = ["1,1,1", "2,2,2", "3,3,3"]
        self.assertTrue(repeated_layouts([{"cells": cells}] * 3))
        self.assertFalse(repeated_layouts([{"cells": cells}] * 2))
        self.assertFalse(repeated_layouts([{"cells": cells}, {"cells": ["4,4,4", "5,5,5", "6,6,6"]}, {"cells": cells}]))


class TestVisualBrowser(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(args=["--no-sandbox"])
        self.page = await self.browser.new_page(viewport={"width": 1080, "height": 1350})

    async def asyncTearDown(self):
        await self.browser.close()
        await self.playwright.stop()

    async def measure(self, content):
        await self.page.set_content('<style>body{margin:0} .t{position:absolute;font:40px sans-serif}</style>' + content)
        return await self.page.evaluate(VISUAL_LAYOUT_JS)

    async def test_text_collision_and_separate_text(self):
        result = await self.measure('<div class="t" style="left:50px;top:50px">Primeiro</div><div class="t" style="left:60px;top:50px">Segundo</div>')
        self.assertTrue(result["collision"])
        result = await self.measure('<div class="t" style="left:50px;top:50px">Primeiro</div><div class="t" style="left:50px;top:150px">Segundo</div>')
        self.assertFalse(result["collision"])

    async def test_solid_overlay_obscures_text(self):
        result = await self.measure('<div class="t" style="left:50px;top:50px">Encoberto</div><div style="position:absolute;left:50px;top:50px;width:250px;height:50px;background:#ff0"></div>')
        self.assertTrue(result["collision"])

    async def test_tightly_spaced_title_lines_do_not_collide(self):
        result = await self.measure(
            '<div style="font:bold 104px/0.95 Georgia,serif">'
            '<span>Reserve uma</span><br><span>pausa</span></div>'
        )
        self.assertFalse(result["collision"])
        state = {
            "slides_html": [{"filename": "slide_01.html"}],
            "rendered_slides": [{"filename": "slide_01.jpeg"}],
            "visual_diagnostics": ["colisão"] if result["collision"] else [],
        }
        decision = validate_visual_layout(state)
        self.assertEqual(decision["visual_route"], "continue")
        self.assertFalse(decision["visual_warning"])

    async def test_extremely_overlapping_title_lines_still_collide(self):
        result = await self.measure(
            '<div style="font:bold 104px/0.2 Georgia,serif">'
            '<span>Reserve uma</span><br><span>pausa</span></div>'
        )
        self.assertTrue(result["collision"])

    async def test_clipping_and_intentional_background(self):
        result = await self.measure('<div style="position:absolute;left:50px;top:50px;width:30px;height:60px;overflow:hidden"><span style="font:40px sans-serif;white-space:nowrap">Cortado</span></div>')
        self.assertTrue(result["clipped"])
        result = await self.measure('<div class="t" style="left:50px;top:50px;background:yellow"><span>Texto</span> <strong>legível</strong></div>')
        self.assertFalse(result["clipped"])
        self.assertFalse(result["collision"])


class TestVisualGraph(unittest.IsolatedAsyncioTestCase):
    async def test_failed_correction_restores_rendered_output(self):
        from unittest.mock import AsyncMock, patch
        import importlib
        graph_module = importlib.import_module("app.graph")
        calls = []
        captured = {}
        def generate(state):
            calls.append(1)
            return {"slide_package": {"slides": []}}
        def validate_package(state):
            if len(calls) == 1:
                return {"slides_html": [{"filename": "slide_01.html", "html": "primeira"}]}
            return {"slides_html": [], "retry_count": 3}
        def render(state):
            return {"rendered_slides": [{"filename": "slide_01.jpeg", "jpeg_bytes": b"imagem"}], "visual_diagnostics": ["texto sobreposto"]}
        def upload(state):
            captured.update(state)
            return {}
        noop = lambda state: {}
        with patch.multiple(graph_module, prepare_input=noop, security_validate=noop, profile_overview=noop,
                            intent_detect=noop, attachment_analyze=noop, build_generation_plan=noop,
                            generate_or_edit_slides=generate, validate_slide_package=validate_package,
                            validate_design=noop, validate_attachment_usage=noop, render_and_contrast=render,
                            upload_assets=upload, finalize=noop,
                            route_after_security=lambda state: "ok", route_after_intent=lambda state: "new",
                            route_after_slide_package=lambda state: "continue" if state.get("slides_html") else "fail",
                            route_after_validate_design=lambda state: "continue",
                            route_after_attachment_usage=lambda state: "continue"), \
             patch.object(graph_module, "report_job_progress", new=AsyncMock()):
            await graph_module.build_graph().ainvoke({"job_id": "test", "errors": []})
        self.assertEqual(len(calls), 2)
        self.assertTrue(captured["visual_warning"])
        self.assertEqual(captured["slides_html"][0]["html"], "primeira")
        self.assertEqual(captured["rendered_slides"][0]["jpeg_bytes"], b"imagem")
