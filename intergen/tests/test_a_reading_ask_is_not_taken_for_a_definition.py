# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A time or date asked for a place, a reading asked of this machine and a bare
"what's X?" are reading asks, not definitions: the general-question predicate
leaves them to the code. An event's date, an article's definition and another
subject's requirement remain the model's."""
import pytest
from intergen.router import _general_reading_question
from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere

NOUNS = ("battery", "cpu", "disk", "gpu", "ip address", "ip", "kernel", "memory", "os", "processes",
         "ram", "storage", "uptime", "hostname")
READS = ("what's the time for paris?", "what's the date for tokyo?", "the time for london?",
         "what's the time for that server?", "what's the date for the other machine?",
         "what's the time for me?", "what is ip address on this machine?",
         "what's ip address on this machine?", "what is ip address on my computer?",
         "what is ip address in this computer?", "what is gpu on this machine?",
         "what's gpu on this machine?", "how many cores does it have?", "how much ram does it have?",
         *(f"what is {noun}?" for noun in NOUNS), *(f"what's {noun}?" for noun in NOUNS))
GENERAL = ("what is a kernel?", "what is an ip address?", "what is the date of the election?",
           "what's the date for thanksgiving?", "what's the date for easter?",
           "how much ram does windows need?", "how much ram does a raspberry pi have?",
           "how does memory work?", "what does uptime mean?", "what is ip address in networking?")


@pytest.mark.parametrize('question', READS)
def test_a_reading_ask_is_left_to_the_code(question):
    assert _general_reading_question(question) is False


@pytest.mark.parametrize('question', GENERAL)
def test_a_general_question_stays_general(question):
    assert _general_reading_question(question) is True


def test_a_zones_time_is_read_from_its_zone():
    case = _Elsewhere()
    case._asked_once("what's the time for paris?")
    assert any("TZ=Europe/Paris" in d[1].get("command", "") for d in case.dispatched), case.dispatched
    assert not case.asked
