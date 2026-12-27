# SPDX-License-Identifier: GPL-3.0-or-later
"""A question about a link needs no request to another machine."""

from unittest.mock import patch

import pytest

from intergen.class_routes import connection
from intergen.tests.routing_suite import harness
from intergen.tests.test_requested_changes import machine


@pytest.fixture(autouse=True)
def no_package_called_connection(monkeypatch):
    monkeypatch.setitem(harness.PACKAGE_RECORD_ANSWERS, ("installed", "connection"), None)
    monkeypatch.setitem(harness.PACKAGE_RECORD_ANSWERS, ("index_entry", "connection"), None)
    monkeypatch.setitem(harness.PACKAGE_INDEX_ANSWERS, "connection", False)


@pytest.mark.parametrize("question", [
    "Am I connected?", "Do I have a connection?", "Is the internet working?",
    "What network am I on?", "Which network am I connected to?", "Is the web working?",
    "What is my wifi called?", "And what's my Wi-Fi called?", "whats my wifi name", "Which wifi am I connected to?",
    "What wifi am I on right now?", "What's the name of my wifi network?", "What is the name of the network I'm on?",
    "What is my SSID?", "What's my network called?",
])
@pytest.mark.parametrize("up", [False, True])
def test_local_link(machine, question, up):
    machine._fresh("")
    data = {"readings": [{"kind": "wired", "name": "test0", "up": up}], "errors": []}
    with patch.object(connection.links, "read", return_value=data), \
            patch.object(connection.network, "read", return_value={"readings": [], "errors": []}):
        result = machine.router.route(question)
    assert ("test0" if up else "no connection") in result.text
    if up:
        assert "no route" in result.text
        if any(word in question.lower() for word in ("network", "wifi", "wi-fi", "ssid")):
            assert "not the network name" in result.text and "top right" in result.text and "nmcli" in result.text
    assert not machine.model_calls["n"] and not machine.calls and not result.tool_calls


def test_unreadable_links_do_not_trigger_a_search(machine):
    machine._fresh("")
    with patch.object(connection.links, "read", return_value={"errors": ["not readable"]}):
        result = machine.router.route("Is the internet working?")
    assert "couldn't read" in result.text
    assert not machine.calls and not machine.model_calls["n"]


@pytest.mark.parametrize("text,word", [("What is the internet?", "networks"),
                                       ("Which browser do I use for the web?", "Default Apps")])
def test_web_is_the_subject(machine, text, word):
    machine._fresh("")
    reply = machine.router.route(text)
    assert word in reply.text and not machine.calls and not machine.model_calls["n"]


def test_unknown_route_is_not_an_absent_route():
    with patch.object(connection.network, "read", return_value={"readings": [], "errors": ["denied"]}):
        reply = connection._online([{"kind": "wifi", "name": "radio0", "up": True}])
    assert "couldn't verify" in reply and "no route" not in reply


@pytest.mark.parametrize("text", [
    "Is the web server working?", "Search the web for my browser",
    "Is my phone connected?", "Is the network secure?", "Am I still connected?",
    "Is the internet working and which programs are running?",
    "What is my wifi password?", "Which wifi networks are there?", "What is a wifi network called in German?",
    "What's my network speed?", "Is my wifi called home?", "What is the best name for my wifi?", "What is wifi?",
])
def test_other_questions_are_not_link_checks(text):
    assert connection.question(text, behind_talk=True) is None
