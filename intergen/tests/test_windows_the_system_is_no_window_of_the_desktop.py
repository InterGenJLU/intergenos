# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Windows, the system, is no window of the desktop.

Asked 2026-12-24 on the smallest model's floor, "what is the difference between windows and linux" and "which os is
better, windows or linux" were answered by code: "I have no reading of window on this machine ... You can see your open
windows on your desktop." The subject's reader (intergen.subject_kinds) took the system's name for the plural of the word
in its table. The name is told from the word by how it stands, in capitals or not; a question about the open windows
keeps its card.
"""
from __future__ import annotations

import pytest

from intergen.subject_kinds import read_subject_kinds
from intergen.tests.routing_suite import harness
from intergen.tests.test_a_re_entry_never_asks_the_model import _conversation, _model_handed

CARD = "You can see your open windows on your desktop."
#: The two questions as they were asked, then questions of our own that got the same card.
GOT_THE_CARD = (
    "what is the difference between windows and linux", "which os is better, windows or linux",
    "what's the difference between linux and windows?", "What is the difference between Windows and Linux?",
    "which is faster, windows or linux", "is this a windows machine", "what is windows 11",
)
THE_SYSTEM = GOT_THE_CARD + (
    # beside another system, or compared with one
    "is linux better than windows", "windows or linux, which is better", "windows vs linux", "are windows and linux the same",
    "what are the windows and linux names for a folder", "is windows safer than a mac", "how is this different from windows",
    # a person who comes from it
    "i'm switching from windows, what is different here", "what do i use in place of windows",
    # a version of it, a thing of its own, a thing it runs or runs on
    "which windows version do i have", "what version of windows is this", "is window 11 any good", "what is the windows key",
    "what is the equivalent of windows explorer", "which windows apps work here", "can i play my windows games on this",
    "how do i open my windows partition", "why can't i see my windows laptop on the network", "list windows shortcuts",
    # said to be a thing or to do one: a name takes the singular
    "is this windows", "is windows running on this computer", "is this computer running windows", "is windows open source",
    "why isn't windows open source", "can i install windows on this desktop",
    "what windows is this", "why is windows so slow", "does windows run on this laptop", "what is windows",
)
THE_DESKTOPS = (
    "which windows are open", "what windows are open now", "what windows do i have open", "how many windows are open",
    "list my open windows", "list windows", "list windows open on this screen", "show me the open windows", "show all windows",
    "Which Windows Are Open", "Hey, is any window running in the background?", "which window is active", "is a window open",
    "are there any windows open on my desktop", "are windows open", "what are my windows", "how many windows are running",
    "which windows and tabs are open", "which windows does firefox have open", "what terminal windows are there",
    "are the firefox windows still open",
    "minimize all open windows", "close these windows", "how do i switch between windows", "the number of windows on this screen",
    # a system named beside them
    "which windows are open on this linux machine", "which windows are open? i came from windows",
)


@pytest.fixture(scope="module", params=("locked", "native"))
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset({"sshd.service", "nginx.service"}))
    try:
        yield made
    finally:
        made.close()


@pytest.mark.parametrize("asked", THE_SYSTEM)
def test_the_system_is_no_part_of_this_machine(asked):
    assert "window" not in read_subject_kinds(asked, names={}).get("part:run", ())


@pytest.mark.parametrize("asked", THE_DESKTOPS)
def test_the_windows_of_a_desktop_are_one(asked):
    assert "window" in read_subject_kinds(asked, names={}).get("part:run", ())


def test_a_place_of_this_machine_that_bears_the_name_is_still_found():
    kinds = read_subject_kinds("what is on my windows drive", names={"mount": frozenset({"windows"})})
    assert kinds["mount"] == {"windows"} and "part:run" not in kinds


@pytest.mark.parametrize("asked", GOT_THE_CARD)
def test_a_question_about_the_system_goes_to_the_model(h, monkeypatch, asked):
    _conversation(h)
    handed = _model_handed(h, monkeypatch)
    result = h.router.route(asked, decide_only=False)
    assert "window on this machine" not in result.text and CARD not in result.text
    assert result.source in ("llm_freeform", "llm_tools") and len(handed) == 1 and asked in handed[0]


@pytest.mark.parametrize("asked", ("which windows are open", "which window is active", "what windows are open now",
                                   "Which Windows Are Open", "which windows are open on this linux machine"))
def test_a_question_about_the_open_windows_keeps_its_card(h, monkeypatch, asked):
    _conversation(h)
    handed = _model_handed(h, monkeypatch)
    result = h.router.route(asked, decide_only=False)
    if h.floor == "locked":
        assert result.source == "subject_reading" and CARD in result.text and not handed
    else:
        assert len(handed) == 1
