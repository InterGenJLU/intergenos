# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""What "it" means behind an answer of ours is what that answer named by code.

"What did I install last", answered with exim, and then "remove it" gave a card
for a package called "last"; behind "the last update was on ..." it was one
called "was". "Is firefox installed", "what version is it", "update it" lost
firefox at the third turn, and the second told the system's own release. The
names an answer gives are kept with it (Message.names), and the follow-up path
reads "it" from them.

Whole conversations go through route() on both floors, on one fixed machine:
pkm's record, its index and its history, the services and the applications are
stated here, and no tool runs. The model's draft is a sentence no code says, so
an answer of the model's is told from one of ours.
"""

from __future__ import annotations

from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

import pytest

from intergen import class_routes, conversation_state, router
from intergen import route_dispatch as rd
from intergen.interfaces.types import Message, MessageRole, ToolResult
from intergen.tests import whole_exchange_on_this_machine as machine

THE_MODELS = "The model said this sentence and nothing else."


def _row(name, version, description, **fields):  # noqa: ANN001, ANN003, ANN202
    return {"name": name, "version": version, "release": 2, "tier": "extra", "description": description, **fields}


HERE = (_row("firefox", "140.9", "Web browser", application=True, install_date="2026-10-27T10:27:23+00:00"),
        _row("gimp", "3.0.8", "Image editor", application=True), _row("exim", "4.98", "Mail transfer agent"),
        _row("mupdf", "1.26", "Lightweight PDF viewer"), _row("cups", "2.4", "Print server"))
OFFERED = (*HERE, _row("vlc", "3.0.21", "Media player"), _row("evince", "48", "PDF document viewer"),
           _row("steam", "1.0", "The vendor's game client"))
SERVICES = {"sshd": "active", "cups": "active", "bluetooth": "failed"}
UNITS = {f"{name}.service": {"name": f"{name}.service", "active_state": state, "load_state": "loaded",
                             "sub_state": "running" if state == "active" else "failed"} for name, state in SERVICES.items()}


def _done(name, version, old, operation, days):  # noqa: ANN001, ANN202
    when = datetime.now(timezone.utc) - timedelta(days=days)
    return {"package_name": name, "new_version": version, "old_version": old, "operation": operation, "success": 1,
            "timestamp": when.replace(tzinfo=None).isoformat()}


class _Record:
    """pkm's record of this machine: exim was installed last, firefox updated last."""

    done = (_done("firefox", "140.9", "140.8", "upgrade", 5), _done("exim", "4.98", None, "install", 6),
            _done("gimp", "3.0.8", None, "install", 40))

    def all_installed(self):  # noqa: ANN201
        return list(HERE)

    def all_offered(self):  # noqa: ANN201
        return list(OFFERED)

    def installed(self, name):  # noqa: ANN001, ANN201
        return next((row for row in HERE if row["name"] == name), None)

    def index_entry(self, name):  # noqa: ANN001, ANN201
        return next((row for row in OFFERED if row["name"] == name), None)

    def history(self, name):  # noqa: ANN001, ANN201
        return [row for row in self.done if not name or row["package_name"] == name]

    def compared_files(self, _name):  # noqa: ANN001, ANN201
        return 39, 0, 0

    def rollback_copies(self, _name):  # noqa: ANN001, ANN201
        return []


class Talk:
    """One conversation at a time through route(), on one floor."""

    def __init__(self, locked):  # noqa: ANN001
        self.locked, self.calls = locked, []
        self.router = machine.router_without_a_model(locked=locked)
        self.router._pkm_record = _Record()
        self.router._tools.execute = self._execute

    def _execute(self, call, **_kw):  # noqa: ANN001, ANN003, ANN202
        self.calls.append((call.name, dict(call.arguments)))
        return ToolResult(call_id=call.call_id, name=call.name, content="done")

    def say(self, *turns):  # noqa: ANN002, ANN201
        """The answer to the last turn of a new conversation, and what it dispatched."""
        self.router.reset_conversation_state()
        for turn in turns:
            self.calls.clear()
            machine.the_model_drafts(self.router, THE_MODELS, locked=self.locked)
            result = self.router.route(turn)
            # The delivering service writes every exchange back.
            self.router._append_history(turn, result.text)
        return result, list(self.calls)


@pytest.fixture(scope="module")
def here():
    """This machine, and the kinds of a request switched on, each turn named a reading's."""
    index = frozenset(row["name"] for row in OFFERED)
    unit = lambda name, user_mode=False: (  # noqa: E731
        ("known", name.removesuffix(".service") + ".service", "") if not user_mode and name.removesuffix(".service") in SERVICES
        else ("unknown", "", "no such unit"))
    acts = router.ConversationRouter._act_on_resolved
    router._dispatch_loaded.cache_clear()
    with ExitStack() as stack:
        for patch in (
                mock.patch.object(rd, "NAMER", "a stand-in"),
                mock.patch.object(class_routes, "namer", lambda _module: lambda _typed, _embedder: rd.Named("read", 0.9, "words")),
                mock.patch.object(class_routes, "namer_fault", lambda _module: None),
                mock.patch.object(rd, "KINDS", tuple(kind._replace(mark=None) if kind.name == "read" else kind for kind in rd.KINDS))):
            stack.enter_context(patch)
        talks = {locked: Talk(locked) for locked in (True, False)}
        for talk in talks.values():
            stack.enter_context(machine.this_machine(talk.router, route=True))
        for patch in (
                mock.patch.object(router.ConversationRouter, "_act_on_resolved", acts),
                mock.patch.object(router.ConversationRouter, "_package_in_index", lambda _self, name: name in index),
                mock.patch.object(router.ConversationRouter, "_read_service_unit", staticmethod(unit)),
                mock.patch("intergen.safety._indexed_packages", return_value=index),
                mock.patch("intergen.router._indexed_packages", return_value=index),
                mock.patch("intergen.class_routes.services.of_this_machine", lambda: UNITS),
                mock.patch("intergen.class_routes.services.unit", SimpleNamespace(read=lambda *_: {"readings": [], "errors": []})),
                mock.patch("intergen.class_routes.services.memory", SimpleNamespace(
                    read=lambda _root: {"readings": [{"kind": "program", "name": "firefox", "memory_bytes": 2 ** 30}]})),
                mock.patch("intergen.class_routes.applications._entries", lambda: [
                    ("Firefox", {"WebBrowser"}), ("Google Chrome", {"WebBrowser"}), ("GIMP", {"RasterGraphics"})])):
            stack.enter_context(patch)
        yield talks
    router._dispatch_loaded.cache_clear()


@pytest.fixture(params=[True, False], ids=["the 2B's floor", "the larger models'"])
def talk(request, here):  # noqa: ANN001, ANN201
    return here[request.param]


# ------------------------------------------------------------------ one thing named

#: What a person says first, and the one thing its answer names.
NAMED = {"what did I install last": "exim", "what was the last thing I installed?": "exim", "what did I update last": "firefox",
         "is firefox installed": "firefox", "is firefox up to date?": "firefox", "is vlc installed?": "vlc",
         "install gimp": "gimp", "open firefox": "firefox", "what is gimp?": "gimp", "how do I install steam?": "steam"}
#: What is asked of it next, and what the answer says of the name.
ASKED = {"what version is it": "{name} {release}", "what version is it?": "{name} {release}", "which version do I have": "{name} {release}",
         "is it up to date": "{name} {release}", "is there a newer version?": "{name} {release}", "is it installed": "{name} {release}",
         "what is it": "It is described as", "and what does it do?": "It is described as", "tell me about it": "It is described as"}


@pytest.mark.parametrize("asked", ASKED)
@pytest.mark.parametrize("first", NAMED)
def test_a_question_that_leaves_the_name_out_is_of_what_was_named(talk, first, asked):  # noqa: ANN001
    name = NAMED[first]
    row = _Record().index_entry(name)
    result, calls = talk.say(first, asked)
    assert ASKED[asked].format(name=name, release=f"{row['version']}-2") in result.text and name in result.text, result.text
    assert not calls and not result.used_llm


ACTS = {"remove it": ("manage_packages", {"action": "remove"}), "uninstall that please": ("manage_packages", {"action": "remove"}),
        "update it": ("manage_packages", {"action": "update"}), "can you update it for me?": ("manage_packages", {"action": "update"}),
        "open it": ("open_application", {})}


@pytest.mark.parametrize("act", ACTS)
@pytest.mark.parametrize("first", [first for first, name in NAMED.items() if name in ("exim", "firefox", "gimp")])
def test_an_act_on_it_is_an_act_on_what_was_named(talk, first, act):  # noqa: ANN001
    tool, arguments = ACTS[act]
    if act == "open it" and NAMED[first] == "exim":
        pytest.skip("no application is called exim")
    _result, calls = talk.say(first, act)
    assert calls == [(tool, {**arguments, "name" if tool == "open_application" else "package": NAMED[first]})]


def test_the_name_is_held_over_several_turns(talk):  # noqa: ANN001
    assert talk.say("is firefox installed", "what version is it", "update it")[1] == [
        ("manage_packages", {"action": "update", "package": "firefox"})]
    assert "firefox 140.9-2" in talk.say("is firefox installed", "ok thanks", "what version is it")[0].text
    assert "firefox 140.9-2" in talk.say("is firefox installed", "why would I want it?", "is it up to date")[0].text
    assert talk.say("install gimp", "open it", "uninstall it")[1] == [("manage_packages", {"action": "remove", "package": "gimp"})]
    # The newest name is the one that is meant.
    assert talk.say("is firefox installed", "is gimp installed", "remove it")[1] == [
        ("manage_packages", {"action": "remove", "package": "gimp"})]


def test_the_way_to_an_act_is_told_of_what_was_named(talk):  # noqa: ANN001
    assert "upgrade firefox" in talk.say("is firefox installed", "how do I update it?")[0].text
    assert "remove exim" in talk.say("what did I install last", "how can I remove it")[0].text
    assert "firefox was upgraded from 140.8 to 140.9" in talk.say("what did I update last", "roll it back")[0].text


@pytest.mark.parametrize("request_, told", [
    ("is firefox installed and what version is it", "**2.** firefox 140.9-2"),
    ("is firefox installed, and is it up to date?", "**2.** firefox 140.9-2 is installed, and it is the release")])
def test_the_second_part_of_a_request_asks_of_what_the_first_named(talk, request_, told):  # noqa: ANN001
    assert told in talk.say(request_)[0].text


# ------------------------------------------------------------------ services and applications

def test_a_service_that_was_told_of_is_what_it_means(talk):  # noqa: ANN001
    assert talk.say("is sshd running", "restart it")[1] == [("manage_services", {"action": "restart", "service": "sshd.service"})]
    assert talk.say("are any services failing", "restart it")[1] == [
        ("manage_services", {"action": "restart", "service": "bluetooth.service"})]
    assert talk.say("restart cups", "is it running?")[0].text == "cups is running."
    assert talk.say("is cups installed", "is it running")[0].text == "cups is running."
    assert talk.say("is firefox installed", "is it running")[0].text.startswith("firefox is running, as a program")
    assert "named exim is running" in talk.say("what did I install last", "is it running")[0].text


def test_of_several_names_one_question_asks_which(talk):  # noqa: ANN001
    asked, calls = talk.say("what browser do I have", "open it")
    assert asked.text == "More than one was named: Firefox and Google Chrome. Which one would you like me to open?" and not calls
    for reply, name in (("firefox", "firefox"), ("google chrome", "chrome"), ("the second one", "chrome"), ("the first", "firefox")):
        assert talk.say("what browser do I have", "open it", reply)[1] == [("open_application", {"name": name})], reply
    asked, calls = talk.say("find a pdf viewer", "install it")
    assert "evince and mupdf. Which one would you like me to install?" in asked.text and not calls
    assert talk.say("find a pdf viewer", "install it", "evince")[1] == [("manage_packages", {"action": "install", "package": "evince"})]


# ------------------------------------------------------------------ nothing named, or another thing meant

@pytest.mark.parametrize("first", ["how much memory do I have", "hello there", "what did you say the last update was on"])
def test_a_word_behind_a_verb_is_no_package(talk, first):  # noqa: ANN001
    """Nothing is named: the one question is asked, in the act the person asked for."""
    for act, asks in (("remove it", "nothing has been removed. Which package would you like me to remove?"),
                      ("update it", "nothing has been updated. Which package would you like me to update?"),
                      ("install it", "Which package would you like me to install?")):
        result, calls = talk.say(first, act)
        assert asks in result.text and not calls, result.text


def test_a_removal_is_only_of_what_was_named_last_of_all(talk):  # noqa: ANN001
    result, calls = talk.say("is firefox installed", "how much memory do I have", "remove it")
    assert "Which package would you like me to remove?" in result.text and not calls
    assert talk.say("is firefox installed", "how much memory do I have", "update it")[1] == [
        ("manage_packages", {"action": "update", "package": "firefox"})]


def test_a_question_about_something_else_is_not_of_the_package(talk):  # noqa: ANN001
    for asked in ("what time is it", "what day is it", "is it raining", "is it safe to turn it off", "how is it going", "is it working",
                  "what version of InterGenOS is this", "are there any updates"):
        assert "firefox" not in talk.say("is firefox installed", asked)[0].text, asked
    # Behind another subject the version is this system's own again.
    assert "InterGenOS" in talk.say("is firefox installed", "how much memory do I have", "what version do I have")[0].text
    assert "InterGenOS" in talk.say("what version do I have")[0].text


def test_beside_a_picture_it_is_the_picture(talk):  # noqa: ANN001
    talk.say("is firefox installed")
    talk.router._conv.with_a_picture = True
    try:
        assert talk.router._asked_of_it("what is this") is None
    finally:
        talk.router._conv.with_a_picture = False
    assert talk.router._asked_of_it("what is this") == ("packages", "firefox")


# ------------------------------------------------------------------ where the names stand

def test_the_names_stand_with_the_answer_and_a_new_conversation_holds_none(talk):  # noqa: ANN001
    talk.say("what did I install last")
    asked, answered = talk.router._conv.history[-2:]
    assert (asked.role, asked.names) == (MessageRole.USER, ()) and answered.names == (("package", "exim"),)
    # What the message says is unchanged by them: two that say the same are equal.
    assert answered == Message(role=MessageRole.ASSISTANT, content=answered.content)
    talk.router.reset_conversation_state()
    assert not talk.router._conv.history and talk.router._asked_of_it("what version is it") is None


@pytest.mark.parametrize("tool, arguments, names", [
    ("manage_packages", {"action": "install", "package": "gimp, vlc"}, (("package", "gimp"), ("package", "vlc"))),
    ("manage_services", {"action": "restart", "service": "sshd.service"}, (("service", "sshd"),)),
    ("open_application", {"name": "Text Editor"}, (("application", "Text Editor"),)),
    ("manage_services", {"action": "restart", "service": "sshd; reboot"}, ()),
    ("manage_packages", {"action": "search", "query": "a pdf viewer"}, ()), ("run_command", {"command": "uptime"}, ())])
def test_a_call_names_what_it_acts_on_and_only_a_name(tool, arguments, names):  # noqa: ANN001
    assert conversation_state._names_of_call(SimpleNamespace(name=tool, arguments=arguments)) == names


def test_a_record_that_cannot_be_read_leaves_the_question_to_the_next_entry(talk):  # noqa: ANN001
    talk.say("is firefox installed")
    unread = mock.Mock(side_effect=router._package_questions.RecordUnreadable("it could not be read"))
    machine.the_model_drafts(talk.router, THE_MODELS, locked=talk.locked)
    with mock.patch.object(talk.router._pkm_record, "installed", unread, create=True):
        assert talk.router.route("what version is it").text == THE_MODELS


@pytest.mark.parametrize("between", ["what time is it", "is it going to rain today", "it is cold in here",
                                     "is it safe to delete my browser cache"])
def test_a_removal_is_not_taken_from_behind_talk_of_something_else(talk, between):  # noqa: ANN001
    assert talk.say("is gimp installed", between, "remove it")[1] == []
