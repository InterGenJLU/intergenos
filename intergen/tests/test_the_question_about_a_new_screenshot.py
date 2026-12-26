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
    "Snap a screenshot and tell me the error code in the popup.",
    "Take a screenshot and tell me what the notification in the upper right says.",
    "Take a screenshot, then read the heading at the top.",
    "Capture my desktop and read the warning on it.",
    "Take a screenshot of this window and tell me what the button says.",
    "Take a screen shot and tell me what it says in Spanish.",
    "Take a screenshot and tell me whether the dialog says the update finished.",
    "Capture the screen, then summarize the text in the terminal.",
    "Grab a screenshot and read the filename shown in the title bar.",
    "Get a screenshot and tell me if it shows a password prompt.",
    "Snap a screen shot and tell me what is in the dialog.",
    "Capture this window and read its caption.",
    "Take a picture of my desktop and tell me which app is in front.",
    "Grab a screenshot, then summarize what's visible in the window.",
    "Screenshot my desktop and tell me how many tabs are open.",
    "Take a screenshot and tell me what color the icon is.",
    "Capture the window and describe the warning at the bottom.",
    "Take a screenshot and read the number in the upper left.",
    "Take an image of this screen and tell me if the checkbox is ticked.",
    "Get a screenshot and tell me whether it worked.",
    "Capture my screen and tell me which option is highlighted.",
    "Snap a screenshot of my desktop and read out the selected line.",
    "Take a screenshot and transcribe everything in the box.",
    "Take a screenshot and tell me what the pop-up says in French.",
    "Grab a screenshot and tell me the label on the right.",
    "Screenshot this window and describe what you see.",
    "Take a screen capture and tell me where the cursor is.",
    "Capture my desktop, then tell me what went wrong.",
    "Take a screenshot and tell me the text at the bottom of the page.",
    "Snap a photo of the screen and tell me what the blue message means.",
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
    from intergen.tests.test_every_model_request_sends_one_system_message_first import one_system_message_first
    messages = attempts[0]["messages"]
    assert one_system_message_first(messages)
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


@pytest.mark.parametrize("request_text", [
    "Take a screenshot and tell me the time.",
    "Take a screenshot and tell me what time it is.",
    "Take a screenshot and tell me the capital of France.",
    "Take a screenshot and open the settings window.",
    "Take a screenshot and read the PDF.",
    "Take a screenshot and read /tmp/example.txt.",
    "Take a screenshot and read the file named report.txt.",
    "Take a screenshot on the other computer and read the warning.",
    "Take a screenshot and read the title on the other server.",
    "How do I capture my desktop and read the warning?",
    "Read the screenshot called message.png.",
])
def test_another_request_is_not_a_question_about_a_new_capture(request_text):
    from intergen.intents import asks_to_read_capture
    assert not asks_to_read_capture(request_text)
