"""Route browser diagnostics through a bounded correction attempt."""

from __future__ import annotations

from app.state import AgentState


def validate_visual_layout(state: AgentState) -> dict[str, object]:
    diagnostics = state.get("visual_diagnostics") or []
    # Rendering failures are handled by the existing delivery checks.
    if len(state.get("rendered_slides") or []) != len(state.get("slides_html") or []):
        if state.get("visual_fallback"):
            return restore_visual_fallback(state)
        return {"visual_route": "continue"}
    if not diagnostics:
        return {"visual_route": "continue", "visual_warning": False}
    if not state.get("visual_retry_count"):
        return {
            "visual_retry_count": 1,
            "visual_route": "retry",
            "visual_fallback": {
                "slides_html": state.get("slides_html"),
                "rendered_slides": state.get("rendered_slides"),
                "assistant_text": state.get("assistant_text"),
            },
            "validation_report": {"category": "visual_layout", "actionable_messages": diagnostics},
        }
    return {"visual_route": "continue", "visual_warning": True}


def restore_visual_fallback(state: AgentState) -> dict[str, object]:
    fallback = state.get("visual_fallback") or {}
    if not fallback:
        return {"visual_route": "fail"}
    return {**fallback, "visual_warning": True, "visual_route": "continue"}


def route_visual_layout(state: AgentState) -> str:
    return state.get("visual_route") or "continue"
