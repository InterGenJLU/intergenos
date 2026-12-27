# SPDX-License-Identifier: GPL-3.0-or-later
"""What a person asked to have remembered answers the question that asks for it, and no other.

"My printer is an HP LaserJet", once kept, answered whatever held "my" and "printer": "is my
printer on?", "why does my printer print blank pages?". "Can my dog eat grapes?" got "Dog is
called Rex." No list of requests held such a question (2026-12-27). And the network's name,
where the person had told it, was answered with this machine's cable."""
from __future__ import annotations

import itertools

import pytest

from intergen.class_routes import connection
from intergen.memory import MemoryManager, asks_for_what_was_told
from intergen.tests.test_requested_changes import machine  # noqa: F401

TOLD = {"printer": "an HP LaserJet", "wifi network": "GuestNet-2.4", "backup drive": "/dev/sdb1", "laptop": "a ThinkPad",
        "browser": "Firefox", "dog": "Rex", "favorite color": "teal", "default editor": "vim", "timezone": "Pacific",
        "doctor": "Dr. Gray", "keyboard layout": "Colemak"}
ASKS_FOR_IT = ("what's my {}?", "what is my {}", "whats my {} again?", "which {} do I have?", "what {} do I use?", "tell me my {}",
               "remind me what my {} is", "do you know my {}?", "do you remember my {}?", "what did I say my {} was?",
               "hey, what is my {} called?", "what {} am I using right now?", "can you tell me what my {} is", "so which is my {}?")
ASKS_SOMETHING_ELSE = ("is my {} on?", "why is my {} so slow?", "how do I fix my {}?", "is my {} working?", "is my {} full?", "how old is my {}?",
                       "what's wrong with my {}?", "can my {} be replaced?", "how much does a {} like my {} cost?", "is my {} right?",
                       "what is using my {}?", "why does my {} keep stopping?", "should I change my {}?", "what can I do with my {}?",
                       "when was my {} last updated?", "does my {} need an update?", "how do I turn off my {}?", "who can repair my {}?",
                       "what does my {} need?", "is there a better {} than my {}?")


@pytest.mark.parametrize("key", TOLD)
def test_the_question_that_asks_for_it(key):
    for form in ASKS_FOR_IT:
        assert asks_for_what_was_told(form.format(key), [(key, TOLD[key])]), form.format(key)


@pytest.mark.parametrize("key", TOLD)
def test_a_question_about_the_same_thing(key):
    for form in ASKS_SOMETHING_ELSE:
        question = form.replace("{}", key)
        assert not asks_for_what_was_told(question, [(key, TOLD[key])]), question


@pytest.mark.parametrize("question,key,value,asks", [
    ("is my dog called Rex?", "dog", "called Rex", True), ("is my dog called Max?", "dog", "called Rex", False),
    ("is my printer an HP?", "printer", "an HP LaserJet", True), ("what is my dog's name?", "dog", "called Rex", True),
    ("where is my backup drive?", "backup drive", "/dev/sdb1", True), ("where is my printer?", "printer", "an HP LaserJet", False),
    ("where are my keys?", "keys", "in the blue box", True), ("when is my appointment?", "appointment", "Tuesday at 3", True),
    ("when is my printer?", "printer", "an HP LaserJet", False), ("what's my name and my printer?", "name", "Alex", False),
])
def test_by_what_was_told(question, key, value, asks):
    assert asks_for_what_was_told(question, [(key, value)]) is asks


def test_two_told_things_in_one_question():
    assert asks_for_what_was_told("what's my name and my printer?", [("name", "Alex"), ("printer", "an HP LaserJet")])


@pytest.fixture
def remembering(machine, tmp_path, monkeypatch):  # noqa: F811
    machine._fresh("")
    monkeypatch.setattr(machine.router, "_memory", MemoryManager(db_path=tmp_path / "memory.db"))
    for key, value in TOLD.items():
        machine.router.route(f"remember that my {key} is {value}")
    return machine


def test_through_the_whole_route(remembering, monkeypatch):
    # "Why does my printer keep stopping?" looks at this machine's services.
    from intergen.class_routes import services
    monkeypatch.setattr(services.unit, "listed", lambda _root: {"errors": ["not read here"], "readings": []})
    # A question about an update reads the package record, which this machine does not have.
    other = tuple(form for form in ASKS_SOMETHING_ELSE if "updat" not in form)
    for key in ("printer", "wifi network", "backup drive", "dog", "favorite color"):
        value = TOLD[key]
        for form in ASKS_FOR_IT[:5] + other:
            remembering._fresh("")
            question = form.replace("{}", key)
            text = remembering.router.route(question).text
            assert (value in text) is (form in ASKS_FOR_IT), (question, text)


# ── The network's name as the person told it ───────────────────────────────

NAME_ASKED = tuple(
    " ".join(parts) for parts in itertools.chain(
        itertools.product(("what's", "what is", "whats"), ("my", "the", "our"),
                          ("wifi", "wi-fi", "wifi network", "wireless network", "network"),
                          ("called?", "called", "name?", "ssid?")),
        itertools.product(("which", "what"), ("wifi", "network", "wifi network"),
                          ("am i on?", "am i connected to?", "is this laptop on right now?"))))


@pytest.mark.parametrize("key", ["wifi network", "your wifi network", "Wi-Fi", "home network", "network name", "wifi name", "SSID"])
def test_the_told_name_is_the_answer(key):
    for question in NAME_ASKED:
        assert connection.told_name(question, [("printer", "HP"), (key, "GuestNet-2.4")]) == (
            f"{key[:1].upper()}{key[1:]} is GuestNet-2.4."), question


@pytest.mark.parametrize("key", ["wifi password", "network printer", "wifi card", "network drive", "router", "name"])
def test_another_fact_is_no_name(key):
    assert connection.told_name("what's my wifi called?", [(key, "secret-1")]) is None


@pytest.mark.parametrize("question", ["what's my wifi password?", "is my wifi on?", "how do I name my wifi?", "what network card do I have?"])
def test_another_question_gets_no_name(question):
    assert connection.told_name(question, [("wifi network", "GuestNet-2.4")]) is None


def test_the_name_is_recalled_through_the_whole_route(remembering):
    machine = remembering  # noqa: F811
    for question in ("what's my wifi network called?", "What is my wifi called?", "which network am I on?"):
        assert machine.router.route(question).text == "Wifi network is GuestNet-2.4.", question
    assert not machine.model_calls["n"] and not machine.calls
    assert "GuestNet" not in machine.router.route("is my wifi on?").text
