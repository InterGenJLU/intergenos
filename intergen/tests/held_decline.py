# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The held decline as the suites read it: a request for another place that no
reading here answers (router._elsewhere_declined) names the request as typed,
says that nothing was done at the place said back, and gives the next step by
its shape. Its own words are held by
test_a_held_decline_names_the_request_and_its_next_step.py; the suites that
reach it read its shape here."""
from __future__ import annotations

import re

#: The sentence every held decline holds.
HELD = "I only act on and read this machine, so nothing was done"
_HELD_RE = re.compile(
    r"You asked: “(?P<asked>.+)”\. I only act on and read this machine, so nothing was "
    r"done (?P<place>.+?)\. (?:To do it there, run it on (?:that machine itself|a machine "
    r"there)|To read it there, ask (?:that machine itself|that service itself|that site "
    r"itself|a machine there))\.")


def held_place(text: str, typed: str) -> "str | None":
    """The place the held decline says back, where `text` is, whole, the held
    decline for `typed` (as typed, on one line, without its closing mark);
    else None."""
    m = _HELD_RE.fullmatch(text or "")
    asked = " ".join((typed or "").split()).rstrip(" ?!.")
    return m["place"] if m is not None and m["asked"] == asked else None
