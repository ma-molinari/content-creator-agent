"""Check contrast against actual rendered photo pixels."""

import base64
import unittest

from playwright.async_api import async_playwright

from app.nodes.render_and_contrast import _InlineReplacement, _render_one


class TestPhotoContrast(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(args=["--no-sandbox"])

    async def asyncTearDown(self):
        await self.browser.close()
        await self.playwright.stop()

    async def render(self, background, color):
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="1350">{background}</svg>'
        url = 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode()).decode()
        html = f'''<html><head><style>body{{margin:0;width:1080px;height:1350px;background:white}}
        img{{position:absolute;inset:0;width:100%;height:100%}}
        p{{position:absolute;top:100px;left:50px;font:40px sans-serif;color:{color}}}</style></head>
        <body><img src="{url}"><p>Texto de teste</p></body></html>'''
        fixed, rendered, error = await _render_one(self.browser, {"filename": "slide.html", "html": html}, [])
        self.assertIsNone(error)
        self.assertIsNotNone(rendered)
        return fixed['html']

    async def test_dark_text_on_dark_photo_gets_light_text(self):
        fixed = await self.render('<rect width="1080" height="1350" fill="black"/>', '#111111')
        self.assertIn('data-photo-contrast-fix', fixed)
        self.assertIn('color: rgb(255, 255, 255)', fixed)
        self.assertNotIn('background: rgb(255, 255, 255)', fixed)
        self.assertNotIn('__pipeline_sampling', fixed)

    async def test_dark_text_on_light_photo_stays_unchanged(self):
        fixed = await self.render('<rect width="1080" height="1350" fill="white"/>', '#111111')
        self.assertNotIn('data-photo-contrast-fix', fixed)

    async def test_light_text_on_light_photo_gets_dark_text(self):
        fixed = await self.render('<rect width="1080" height="1350" fill="white"/>', '#eeeeee')
        self.assertIn('data-cf="2"', fixed)

    async def test_mixed_photo_gets_backdrop(self):
        fixed = await self.render('<rect width="1080" height="1350" fill="white"/><rect width="200" height="1350" fill="black"/>', '#111111')
        self.assertIn('data-photo-contrast-fix', fixed)

    async def test_photo_reference_is_restored_after_fix(self):
        svg = '<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="1350"><rect width="1080" height="1350" fill="black"/></svg>'
        url = 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode()).decode()
        html = '<html><head><style>body{margin:0;background:white}img{position:absolute;width:1080px;height:1350px}p{position:absolute;color:#111;font:40px sans-serif}</style></head><body><img src="attachment://photo"><p>Texto</p></body></html>'
        fixed, rendered, error = await _render_one(self.browser, {"filename":"slide.html", "html":html}, [_InlineReplacement('', url, ('attachment://photo',))])
        self.assertIsNone(error)
        self.assertIsNotNone(rendered)
        self.assertIn('data-photo-contrast-fix', fixed['html'])
        self.assertIn('attachment://photo', fixed['html'])
        self.assertNotIn('data:image/', fixed['html'])
