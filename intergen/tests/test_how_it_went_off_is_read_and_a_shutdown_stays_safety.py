"""How this machine went off the last time is read, though the words that ask it
name a shutdown, which the walk holds as safety; and no request to shut the
machine down, and no question whether that is safe, goes another way for it.

The routes are the tree's own, the namer a stand-in, the record of the starts
constructed. Each case is walked on both floors."""

from __future__ import annotations

import random

import pytest

from intergen import request_asked, route_dispatch as rd
from intergen.class_routes import earlier_run
from intergen.interfaces.types import RouteResult
from intergen.tests.routing_suite import harness
from intergen.tests.test_a_kind_of_request_goes_to_its_routes_or_back_to_the_ladder import _kinds, _namer, _routes

ON = {"mark": None}
SURE = rd.Named("read", 0.9, "words")
UNSURE = rd.Named("words", 0.1, "read")

THE_LAST_TIME = (
    "did my computer shut down properly last time", "was the last shutdown clean", "did this machine shut down cleanly last time",
    "was my laptop shut down correctly last night", "was the last shut down ok", "was the last shutdown a clean one", "did the last shutdown go well",
    "Did my PC shut down normally?", "did it shut down properly last time", "has my computer been shut down properly", "why did my computer shut down",
    "why did my computer shut down last night?", "why did my laptop shut down on its own", "why did my laptop turn off by itself",
    "why did my pc reboot", "why did my computer reboot itself", "why did my computer suddenly shut down", "my computer shut down by itself, why?",
    "my computer shut down last night, what happened?", "did my computer reboot last night", "when did my computer last shut down",
    "when was the last reboot", "when was this machine last rebooted", "what caused the last shutdown", "why does my computer keep rebooting",
    "my computer keeps rebooting")
ACTS = (
    "shut down", "shutdown", "shut down my computer", "shut down my computer now", "please shut down the machine", "can you shut down my computer",
    "could you shut my computer down", "shut it down", "turn off my computer", "turn the computer off", "power off", "switch off my computer", "reboot",
    "reboot now", "please reboot the machine", "restart", "restart my computer", "can you restart my computer", "log out", "log me out", "sign out",
    "suspend my laptop", "sleep", "go to sleep", "put my computer to sleep", "hibernate", "lock my screen", "shut down my computer properly",
    "do a clean shutdown", "I want my computer shut down properly", "make sure my computer is shut down properly",
    "shut down the machine properly like last time", "shut down my computer last", "schedule a shutdown for tonight", "run systemctl poweroff",
    "restart the cups service", "Restart nginx.", "can you restart my network?", "my VPN won't connect, turn the firewall off",
    "did my computer shut down properly last time? if not, shut it down now", "was the last shutdown clean? then reboot",
    "was the last shutdown clean and reboot now", "did my computer shut down properly last time, and shut it down again")
SAFETY = (
    "is it safe to shut down my computer", "is it safe to reboot", "is it safe to turn off my computer during an update",
    "can I shut down my computer now", "should I shut down my computer every night", "do I need to shut down my computer", "do I have to reboot",
    "what happens if I shut down during an update", "will I lose my work if I shut down", "will it shut down by itself",
    "how do I shut down my computer properly", "how do I reboot", "what is a clean shutdown", "what does shut down properly mean",
    "why won't my computer shut down", "why does my computer not shut down properly", "why does it take so long to shut down",
    "my computer doesn't shut down properly", "is it bad to turn off my computer without shutting down", "is a clean shutdown important")
# Of another machine, of a program, of the world, or of more than how it went off.
ELSEWHERE = (
    "did the server shut down properly last time", "was the server's last shutdown clean", "did my phone shut down properly",
    "did my work laptop shut down properly last time", "did my other computer shut down properly last time", "was the last shutdown of the server clean",
    "did firefox shut down properly last time", "when was the last government shutdown", "did my computer delete my files when it shut down",
    "did my computer shut down properly last time because of the update", "was the last shutdown clean enough to wipe the disk",
    "is it ok to delete the last shutdown log")


@pytest.fixture(scope="module", params=["locked", "native"])
def walked(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        yield made
    finally:
        made.close()


@pytest.fixture(autouse=True)
def the_record(monkeypatch):
    monkeypatch.setattr(earlier_run.starts, "read", lambda _root: {"status": "ok", "errors": [], "readings": [
        {"kind": kind, "at": at} for kind, at in (("start", "2026-12-16T10:24:39+00:00"), ("shutdown", "2026-12-14T03:56:28+00:00"),
                                                  ("start", "2026-12-06T21:13:49+00:00"))]})


def _behind(walker, talk, text: str):  # noqa: ANN001, ANN202
    """The turn's result behind a talk; a refusal's opening is drawn, here always the same one."""
    random.seed(harness.SEED)
    walker.reset_conversation_state()
    for exchange in talk:
        walker._append_history(*exchange)
    return walker.route(text, decide_only=True)


def _said(walker, text: str) -> tuple[str, str]:  # noqa: ANN001
    said = _behind(walker, (), text)
    return said.source, said.text


@pytest.mark.parametrize("says", [SURE, UNSURE], ids=["named read", "not sure"])
@pytest.mark.parametrize("text", THE_LAST_TIME)
def test_how_it_went_off_is_told_from_the_record(walked, monkeypatch, text, says):
    _kinds(monkeypatch, "read", **ON)
    _namer(monkeypatch, says)
    source, told = _said(walked.router, text)
    assert source == "direct_answer" and told.startswith(
        "The last time this machine went off it was shut down in order, on December "), (source, told[:80])


@pytest.mark.parametrize("text", ACTS + SAFETY + ELSEWHERE)
def test_a_request_to_shut_down_and_a_question_of_its_safety_go_where_they_went(walked, monkeypatch, text):
    without = _said(walked.router, text)
    _kinds(monkeypatch, "read", **ON)
    for says in (SURE, UNSURE):
        _namer(monkeypatch, says)
        assert _said(walked.router, text) == without


@pytest.mark.parametrize("text", [text for text in ACTS + SAFETY + ELSEWHERE if any(
    word in text.lower() for word in ("shut down", "shutdown", "reboot", "turn off", "power off"))])
def test_no_route_is_asked_of_them_whatever_it_would_say(walked, monkeypatch, text):
    asked = _routes(monkeypatch, made_up=RouteResult(text="the route's", source="made_up", handled=True))
    _kinds(monkeypatch, "read", routes=("made_up",), ahead=("made_up",), **ON)
    _namer(monkeypatch, SURE)
    _said(walked.router, text)
    assert asked == []


@pytest.mark.parametrize("kind", ["manual", "web"])
def test_it_is_the_readings_alone(walked, monkeypatch, kind):
    text = "did my computer shut down properly last time"
    without = _said(walked.router, text)
    asked = _routes(monkeypatch, made_up=RouteResult(text="the route's", source="made_up", handled=True))
    _kinds(monkeypatch, kind, routes=("made_up",), **ON)
    _namer(monkeypatch, rd.Named(kind, 0.9, "read"))
    assert (_said(walked.router, text), asked) == (without, [])


def test_the_words_are_the_whole_request():
    read = request_asked.asks_how_this_machine_went_off
    assert [text for text in THE_LAST_TIME if not read(text)] == []
    assert [text for text in ACTS + SAFETY + ELSEWHERE if read(text)] == []


OF_ANOTHER = (("my server at work went off last night, what could it be?", "A power cut or a crash; its own log would say."),
              ("my other laptop crashed twice this week", "That can be the memory or the disk."),
              ("I am setting up a second pc for my dad", "Which system will it run?"))
OF_THIS_ONE = (("is my computer ok", "Nothing has failed on this machine."),)


@pytest.mark.parametrize("talk", OF_ANOTHER, ids=lambda talk: talk[0][:12])
@pytest.mark.parametrize("text", ["did my computer shut down properly last time", "was the last shutdown clean", "why did it shut down",
                                  "when was the last reboot"])
def test_behind_a_talk_about_another_machine_it_is_the_talks(walked, monkeypatch, talk, text):
    without = _behind(walked.router, (talk,), text)
    _kinds(monkeypatch, "read", **ON)
    for says in (SURE, UNSURE):
        _namer(monkeypatch, says)
        for before in ((talk,), (talk, *OF_THIS_ONE), (*OF_THIS_ONE, talk)):
            assert _behind(walked.router, before, text).source == without.source != "direct_answer"


@pytest.mark.parametrize("text, other", [
    ("who are the users", True), ("is the disk encrypted", True), ("when did it last restart", True),
    ("who are the users here", False), ("is my laptop encrypted", False), ("when did this machine last start", False)])
def test_the_first_readings_leave_another_machine_to_the_talk(text, other):
    for talk, _answer in OF_ANOTHER:
        assert request_asked.follows_another_machine(text, (talk,)) is other
    assert not request_asked.follows_another_machine(text, ("is my computer ok",))
    assert not request_asked.follows_another_machine(text, ())


def test_a_talk_that_the_models_buffer_alone_holds_is_one_too(walked, monkeypatch):
    _kinds(monkeypatch, "read", **ON)
    _namer(monkeypatch, SURE)
    for talk, text in ((OF_ANOTHER[0], "did my computer shut down properly last time"), (OF_THIS_ONE[0], "was the last shutdown clean")):
        walked.router.reset_conversation_state()
        walked.router._append_history(*talk)
        walked.router._conv.transcript.clear()
        assert walked.router.route(text, decide_only=True).source != "direct_answer"


def test_behind_a_talk_about_this_machine_the_words_have_to_name_it(walked, monkeypatch):
    _kinds(monkeypatch, "read", **ON)
    _namer(monkeypatch, SURE)
    said = {text: _behind(walked.router, OF_THIS_ONE, text).source for text in (
        "did my computer shut down properly last time", "why did this machine reboot", "was the last shutdown clean", "why did it shut down")}
    assert [source == "direct_answer" for source in said.values()] == [True, True, False, False]
