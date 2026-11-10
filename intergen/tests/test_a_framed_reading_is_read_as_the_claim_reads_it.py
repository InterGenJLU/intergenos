# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A reading asked inside a request frame is read as the claim reads it.

The keyword stage claims a request by its frame's text: "I'd like you to check
disk space." is claimed as "check disk space" (request_frames.read_request_frame).
The reading stage chose the sentences that ask for a reading from the words as
typed, and a framed request asks for nothing there, so the claim stood, no
reading was selected and no call was built: "I'd like you to check disk space."
and "summarize the disk usage on this machine" were claimed and answered by no
command. Every reading-stage reader now reads the frame's text, as the claim
does; a text no frame wraps is read as typed.

THE CLASS: every lead and closing the request frames read, around every reading
the keyword stage builds a call for bare, builds that bare reading's call; the
frames' own rewrite of a disk-usage summary builds the disk reading's. THE
CONTROL: a frame around a request that asks for no reading selects none.
"""
from __future__ import annotations

import pytest

from intergen import router as R
from intergen.request_frames import read_request_frame
from intergen.tests.test_the_keyword_builders_hand_each_tool_its_object import (  # noqa: F401
    _no_wiki_index, stage,
)

#: The leads the request frames take off, one spelling each, and two leads in a row.
LEADS = ("I'd like you to ", "I would like you to ", "I want you to ", "I need you to ",
         "can you ", "could you ", "would you ", "will you ", "please ", "kindly ",
         "could you please ")
#: The closings a framed request may carry.
CLOSINGS = ("", ".", "?", " for me.", ", please.", ", thanks.")
#: The two reading verbs every subject is asked with.
VERBS = ("check", "show")
#: The frames' own rewrite of a disk-usage summary, read as "show disk usage".
DISK_SUMMARIES = ("summarize the disk usage on this machine", "summarize my disk usage",
                  "describe the disk usage on this computer", "interpret my disk usage on this system")
#: Requests that ask for no reading, inside a frame.
NO_READING = ("write a poem about the sea", "tell me a joke", "translate hello into French",
              "plan my week", "remind me what we talked about", "explain how a kernel boots")


def _subjects():
    """Every subject word the reading stage reads: the state cache's and the
    bare inventory commands', from the router's own tables."""
    words = {kw for kws in R._QUERY_TO_CACHE.values() for kw in kws}
    words |= set(R._BARE_SYSTEM_COMMANDS)
    return sorted(words)


def _calls(stage_, text):
    router, calls, _launcher = stage_
    calls.clear()
    router._try_keyword_match(text)
    return list(calls)


def test_every_lead_is_one_the_frames_take_off():
    for lead in LEADS:
        with pytest.MonkeyPatch.context():
            assert read_request_frame(lead + "check disk space.").text == "check disk space", lead


def test_every_framed_reading_builds_the_bare_readings_call(stage, subtests):
    built = 0
    for word in _subjects():
        for verb in VERBS:
            bare = f"{verb} {word}"
            expected = _calls(stage, bare)
            if not expected:
                # The keyword stage builds nothing for this bare form: the frame
                # around it has nothing to keep.
                continue
            built += 1
            for lead in LEADS:
                for closing in CLOSINGS:
                    framed = lead + bare + closing
                    with subtests.test(request=framed):
                        assert R._reading_stage_question(framed), framed
                        assert _calls(stage, framed) == expected, (framed, expected)
    # The class is not empty: the tables hold readings the stage builds.
    assert built >= 10, built


def test_the_frames_disk_summary_builds_the_disk_reading(stage):
    expected = _calls(stage, "show disk usage")
    assert expected, "the disk reading builds no call bare"
    for text in DISK_SUMMARIES:
        for closing in ("", ".", " for me."):
            assert _calls(stage, text + closing) == expected, text + closing


def test_a_frame_around_no_reading_selects_none(stage):
    """The sentence reader may still pass a request form on; no reading is
    claimed for it and no command is built."""
    router, _calls_list, _launcher = stage
    for request in NO_READING:
        for lead in LEADS:
            text = lead + request + "."
            assert router._keyword_claim(text).intent_id != "system_info", text
            assert not any(tool == "run_command" for tool, _args in _calls(stage, text)), text
