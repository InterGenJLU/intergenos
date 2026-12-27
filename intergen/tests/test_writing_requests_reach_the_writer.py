# SPDX-License-Identifier: GPL-3.0-or-later
"""The object of an ordinary writing task can be its topic or a supplied passage."""

import pytest

from intergen import route_dispatch as rd
from intergen.tests.test_requested_changes import machine


@pytest.mark.parametrize("kind", [rd.Named(), rd.Named("words", .95), rd.Named("words", .1)])
@pytest.mark.parametrize("text", [
    "Write an ad to sell my old monitor",
    "Write a thank you note for the package that arrived",
    "Could you write a thank you note about the old oak tree",
    "Can you write a note about the parade",
    "Write a note to my roommate that I took the trash out and cleaned the kitchen",
    "Write a short message about my computer",
    "Give me five words that rhyme with time",
    "Give me three names for a dog",
    "Make a packing list for a weekend at the beach",
    "Make me a schedule for studying three subjects",
    "Put this list in alphabetical order: violet, blue, red",
    "Fix the grammar: \"Nobody had read the paper before it.\"",
    "Make this shorter: \"Nobody had read the paper before it.\"",
    "Make this email friendlier? 'Send me the report now.'",
    "Make this email friendlier",
    "Turn this into a question: \"Everyone heard the bell.\"",
])
def test_text_reaches_the_writer(machine, monkeypatch, kind, text):
    machine._fresh("")
    monkeypatch.setattr(machine.router, "_named", lambda _: kind)
    reply = machine.router.route(text)
    machine._stop_where_an_ask_was_not_stated()
    assert reply.source in ("llm_freeform", "llm_tools"), reply.text
    assert machine.model_calls["n"] and not machine.calls and not reply.tool_calls
