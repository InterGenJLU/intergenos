# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Read just the picture this request captured, through the local image gate."""
import json
from unittest.mock import Mock, patch

import pytest

from intergen import image_ingress
from intergen.image_ingress import ImageAdmissions, ImageIngressGate
from intergen.interfaces.types import ToolResult
from intergen.scanner.policy import ScannerPolicy
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)

PICTURE = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAAB"
OLD = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAIAAAAC"
REQUEST = "Take a screenshot and tell me what the note on it says"
ANSWER = "The note says that lunch is at noon."


def exchange(question, locked, *, missing=None):
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, "No image reached this draft.", locked=locked)
    gate = ImageIngressGate(transcriber=lambda uri: "Lunch at noon", scanner=ScannerPolicy(),
                            admissions=ImageAdmissions())
    gate.admit(OLD, source="screen capture")
    if missing == "transcriber":
        gate.configure(transcriber=None, scanner=ScannerPolicy())
    model = router._llm
    model._has_vision = missing != "vision"
    if missing == "local":
        model._endpoint = "https://example.invalid/v1/chat/completions"
    attempts, calls = [], []

    def capture(call, *args, **kwargs):
        calls.append((call.name, call.arguments))
        assert call.name == "take_screenshot"
        if missing == "consent":
            return ToolResult(call.call_id, call.name, "Declined", success=False,
                              executed=False, denied_by_user=True)
        if missing == "portal":
            return ToolResult(call.call_id, call.name, "Capture failed: portal unavailable",
                              success=False)
        result = ToolResult(call.call_id, call.name, "[Image captured via the screenshot portal]",
                            image_data=None if missing == "image" else PICTURE)
        if not result.image_data or missing == "admission":
            return result
        if missing == "identity":
            result.call_id = "different-call"
        return router._tools._gate_tool_picture(result, call.name, call.arguments)

    def local(payload):
        attempts.append(payload)
        return None if missing == "answer" else ANSWER

    router._tools.execute = capture
    model._synthesis_attempt = local
    model._escalate_to_cloud = Mock(side_effect=AssertionError("unexpected cloud request"))
    proxies = {"http": "http://example.invalid"} if missing == "direct" else {}
    with this_machine(router, route=True), patch.object(image_ingress, "GATE", gate), \
            patch("urllib.request.getproxies", return_value=proxies), \
            patch("urllib.request.proxy_bypass", return_value=False):
        result = router.route(question)
    model._escalate_to_cloud.assert_not_called()
    assert PICTURE not in result.text
    assert OLD not in json.dumps(attempts)
    return result, calls, attempts


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("question", [
    REQUEST,
    "Take a screenshot of my screen and tell me what's on it.",
    "Capture my screen, then read the note",
    "Grab a screen shot and describe it",
    "Take a screenshot and tell me what the camera icon says",
    "Take a screenshot and what does it show?",
])
def test_capture_is_the_input_to_its_question(question, locked):
    result, calls, attempts = exchange(question, locked)
    assert calls == [("take_screenshot", {"source": "screenshot"})]
    assert len(attempts) == 1
    messages = attempts[0]["messages"]
    assert any(m["content"] == question for m in messages if m["role"] == "user")
    image, text = messages[-1]["content"]
    assert image == {"type": "image_url", "image_url": {"url": PICTURE}}
    assert text["text"].startswith(image_ingress.ADMISSION_MARKER)
    assert ANSWER in result.text
    assert result.answer_linkage.tool == "take_screenshot"


@pytest.mark.parametrize("missing", [
    "consent", "portal", "image", "admission", "identity", "vision", "local", "direct", "answer",
])
def test_unavailable_picture_never_gets_a_text_only_guess(missing):
    result, calls, attempts = exchange(REQUEST, True, missing=missing)
    assert calls == [("take_screenshot", {"source": "screenshot"})]
    assert len(attempts) == int(missing == "answer")
    assert result.text and ANSWER not in result.text and "draft" not in result.text
    if missing not in ("consent", "portal"):
        assert "couldn't read" in result.text


@pytest.mark.parametrize("question", [
    "How do I take a screenshot and read the note on it?",
    "Can you take screenshots?",
    "Don't take a screenshot and tell me what it says",
    "Take a screenshot on another computer and tell me what it says",
    "Can you read this PDF and tell me what the screenshot at the top says?",
])
def test_no_request_for_a_local_capture(question):
    _, calls, attempts = exchange(question, True)
    assert not calls and not attempts


def test_registry_refusal_reaches_the_person_unchanged():
    result, calls, attempts = exchange(REQUEST, True, missing="transcriber")
    assert calls == [("take_screenshot", {"source": "screenshot"})]
    assert not attempts
    assert result.answer_linkage.renderer == "gate_refusal"
    assert result.text == result.tool_results[0].refusal


def test_plain_capture_does_not_request_a_reading():
    _, calls, attempts = exchange("Take a screenshot", True)
    assert calls == [("take_screenshot", {"source": "screenshot"})]
    assert not attempts
