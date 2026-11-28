"""Token budgeting and truncated response recovery for the HTML generator."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.config import Settings
from app.nodes.generate_or_edit_slides import generate_or_edit_slides
from app.nodes.validate_slide_package import route_after_slide_package, validate_slide_package


class TestGenerateSlideBudget(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            openai_api_key="test", openai_chat_model="test",
            generate_slides_max_tokens=None, generate_slides_tokens_base=4800,
            generate_slides_tokens_per_slide=1200, generate_slides_max_tokens_cap=16000,
        )
        self.state = {"job_id": "test", "requested_slide_count": 1, "generation_plan": {"mode": "create"}, "errors": []}

    async def test_truncation_retries_with_increasing_budget_and_recovers(self):
        limits = []
        html = '<html><body>' + 'conteúdo ' * 20 + '</body></html>'
        responses = [
            SimpleNamespace(content='{"slides": [', response_metadata={"finish_reason": "length"}),
            SimpleNamespace(content=json.dumps({"slides": [{"filename": "slide_01.html", "html": html}]}), response_metadata={"finish_reason": "length"}),
            SimpleNamespace(content=json.dumps({"slides": [{"filename": "slide_01.html", "html": html}]}), response_metadata={"finish_reason": "stop"}),
        ]
        class FakeLLM:
            def __init__(self, **kwargs): limits.append(kwargs['max_tokens'])
            async def ainvoke(self, messages): return responses.pop(0)
        state = dict(self.state)
        with patch('app.nodes.generate_or_edit_slides.get_settings', return_value=self.settings), patch('app.nodes.generate_or_edit_slides.ChatOpenAI', FakeLLM):
            for _ in range(2):
                state.update(await generate_or_edit_slides(state))
                self.assertIn('limite de tokens', state['errors'][-1])
                state.update(validate_slide_package(state))
                self.assertEqual(route_after_slide_package(state), 'retry')
            state.update(await generate_or_edit_slides(state))
            state.update(validate_slide_package(state))
        self.assertEqual(limits, [6000, 12000, 16000])
        self.assertEqual(route_after_slide_package(state), 'continue')
        self.assertEqual(len(state['slides_html']), 1)

    async def test_explicit_override_and_cap_are_respected(self):
        self.settings.generate_slides_max_tokens = 3500
        self.settings.generate_slides_max_tokens_cap = 5000
        self.state['retry_count'] = 1
        limits = []
        class FakeLLM:
            def __init__(self, **kwargs): limits.append(kwargs['max_tokens'])
            async def ainvoke(self, messages): return SimpleNamespace(content='{}', response_metadata={})
        with patch('app.nodes.generate_or_edit_slides.get_settings', return_value=self.settings), patch('app.nodes.generate_or_edit_slides.ChatOpenAI', FakeLLM):
            await generate_or_edit_slides(self.state)
        self.assertEqual(limits, [5000])

    def test_default_has_larger_single_slide_budget(self):
        # Ignore local .env while checking the actual shipped defaults.
        fields = Settings.model_fields
        self.assertEqual(fields['generate_slides_tokens_base'].default + fields['generate_slides_tokens_per_slide'].default, 6000)
