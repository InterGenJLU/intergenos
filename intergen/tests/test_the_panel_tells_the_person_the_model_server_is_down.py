# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The panel tells the person the model server is down, as the console does.

With the model server answering every request with an error, the model's draft
is empty because nothing generated it. The console serves the model client's
own sentence for that state (the server isn't running; rephrasing won't help),
while the browser panel's empty-draft branch asked the person to rephrase. The
panel now serves the client's server-down sentence when the client recorded the
server unreachable, and its own rephrase sentence only for an empty draft the
model did generate.
"""

from __future__ import annotations

import pytest

from intergen.tests.test_the_panel_screens_choose_their_texts_as_the_route_does import (
    DOWN, GENERAL_ASK, SERVER_DOWN, _panel, _route, state)  # noqa: F401 — the fixture is used by name
from intergen.tests.test_glass_model_request import _sse

# Each case serves the model server itself: a scripted capture on a free
# loopback port.
pytestmark = pytest.mark.reaches_a_server_it_starts_itself

REPHRASE = "Sorry — I didn't quite catch that. Could you rephrase it for me?"


def test_the_panel_serves_the_server_down_sentence_as_the_console_does(state):
    route_text, _requests, _rows = _route(GENERAL_ASK, state, [DOWN] * 4)
    assert route_text == SERVER_DOWN
    end, _requests, _rows = _panel(GENERAL_ASK, state, [DOWN] * 4)
    assert end["full_response"] == SERVER_DOWN, end


def test_an_empty_draft_the_model_generated_still_asks_to_rephrase(state):
    end, _requests, _rows = _panel(GENERAL_ASK, state,
                                   [(200, "text/event-stream", _sse(""))] * 12)
    assert end["full_response"] == REPHRASE, end
