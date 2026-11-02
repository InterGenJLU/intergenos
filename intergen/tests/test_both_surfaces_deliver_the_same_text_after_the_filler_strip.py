# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Both surfaces deliver the same text for one completion after the filler
strip.

The desktop bus serves a model's text answer through LLMRouter._strip_filler
inside the client (chat), while the browser joined its draft from the
streamed tokens and never met that function, so for one completion the two
delivered different texts: a closing "Let me know if you need anything
else!" stayed on the page and left the desktop answer. The browser's draft
now meets the same function once its gate has read it, and the kept answer
says why it differs from what streamed.
"""
from __future__ import annotations

import asyncio
from unittest import mock

import pytest

from intergen.session_manager import SessionManager
from intergen.tests import test_both_surfaces_send_the_model_the_same_request as both
from intergen.tests.test_both_surfaces_send_the_model_the_same_request import (  # noqa: F401
    state)  # the fixture is used by name
from intergen.tests.test_glass_model_request import _Capture, _sse
from intergen.web_server import ConnectionContext, WebServer

# Every case starts its own loopback model endpoint (_Capture) and reaches
# only that one.
pytestmark = pytest.mark.reaches_a_server_it_starts_itself

CASE = both.CASES[1]  # "how do I list the printers", a freeform answer

# (the completion the model streams, the text both surfaces deliver)
COMPLETIONS = (
    ("To list the printers, run `lpstat -p`. Let me know if you need "
     "anything else!", "To list the printers, run `lpstat -p`."),
    ("I'm here to help. To list the printers, run `lpstat -p`; if you need "
     "the default one, run `lpstat -d`. Let me know if you need anything "
     "else!", "I'm here to help. To list the printers, run `lpstat -p`; if "
     "you need the default one, run `lpstat -d`."),
    ("To list the printers, run `lpstat -p`.",
     "To list the printers, run `lpstat -p`."),
)


def _browser(completion, root):
    """The browser's stream_end frame for one completion: the shipped message
    handler over the bus's router setup (both.panel's), the frame kept."""
    capture = _Capture([(200, "text/event-stream", _sse(completion))])
    try:
        router, registry, _cache, _assemblies = both._router(
            CASE, root / "frame", capture)
        router.detach_conversation()
        server = WebServer(router=router, llm=router._llm, tools=registry,
                           governance=None)
        server._sessions = SessionManager(sessions_dir=root / "transcripts")
        tab = ConnectionContext(client_id="same_text", source_interface="web",
                                ws=both._Socket(),
                                conversation=router.new_conversation())
        asyncio.run(server._handle_client_message(
            tab, {"type": "message", "content": CASE.question}))
    finally:
        capture.close()
    return [m for m in tab.ws.sent if m.get("type") == "stream_end"][-1]


@pytest.mark.parametrize("completion, kept", COMPLETIONS)
def test_both_surfaces_deliver_the_same_text(completion, kept, state):
    with mock.patch.object(both, "ANSWER", completion):
        bus = both.console(CASE, state)
    browser = both.panel(CASE, state, answer=completion)
    assert (bus.source, browser.source) == ("llm_freeform", "llm_freeform")
    assert bus.answer == kept
    assert browser.answer.encode("utf-8") == bus.answer.encode("utf-8")


@pytest.mark.parametrize("completion, kept", COMPLETIONS)
def test_the_kept_answer_says_why_a_closing_line_left_it(completion, kept,
                                                          state):
    frame = _browser(completion, state)
    assert frame["full_response"] == kept
    if kept == completion:
        assert frame["replaced_streamed_text"] is False
    else:
        assert frame["replaced_streamed_text"] is True
        assert "closing courtesy line" in frame["replacement_reason"]
