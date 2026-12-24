# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The act a person just asked for is still theirs to change, to take up again and to stop.

The defect class: an act whose review card nobody answered, or that the person declined there, was forgotten with its
turn. "Actually use ~/Documents/second.txt instead." went to the model, which wrote a sentence and nothing else;
"Yes." was told that nothing is staged; "Stop" got the model's small talk. An offer made in words lapsed at the same
change.

THE RULE THESE CASES HOLD: the act stands for the very next reply and no longer. A yes shows its card again and runs
nothing without it; a stop or a no ends it and says what did not happen; a change puts the one new thing (the path,
the name, the folder, the package) in the act and shows that act's card, or makes an offer again; an act the person
declined is taken up by no yes. Every other reply goes the way it went, and finds nothing staged.

THE TEST THAT FINDS THIS CLASS: several turns of one conversation through route() on both floors, with each answer a
card can get, against the call that reaches the registry and the words the person reads.
"""

from __future__ import annotations

import os
import unittest
from unittest import mock

import pytest

from intergen import router as router_module
from intergen.interfaces.types import ToolResult
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model, the_model_drafts, this_machine

# "HOME" stands for the home of the running test in what is typed and in what is expected (_at_home).
FIRST, SECOND = "HOME/Documents/first.txt", "HOME/Documents/second.txt"
# The registry's words for a card nobody answered, and for one the person declined.
CARD_NOT_ANSWERED, CARD_DECLINED = ("review_ended", "review_failed", "review_timed_out"), "denied"
THE_ASK = f"Save 'hello' to {FIRST}."
MODEL = "The model wrote this sentence, and nothing on the machine was asked for by it at all, whatever it says."
real_act = router_module.ConversationRouter._act_on_resolved


def _at_home(value):
    """``value``, a text, a list, a tuple or a dict, with HOME as this test's home."""
    if isinstance(value, str):
        return value.replace("HOME", os.path.expanduser("~"))
    if isinstance(value, dict):
        return {key: _at_home(item) for key, item in value.items()}
    return type(value)(_at_home(item) for item in value) if isinstance(value, (list, tuple)) else value


class _Talk:
    """One conversation: each say() gives the reply, and calls holds what reached the registry on that turn."""

    def __init__(self, locked):
        self.router = router_without_a_model(locked=locked)
        self.locked, self.calls, self.card = locked, [], "allow_once"
        self.router._tools.execute = self._execute

    def _execute(self, call, **_kw):
        self.calls.append((call.name, dict(call.arguments)))
        ran = self.card == "allow_once"
        return ToolResult(call_id=call.call_id, name=call.name,
                          content=f"Created {call.arguments.get('path')} (1 lines)" if ran else "not run",
                          success=ran, executed=ran, outcome="" if ran else self.card,
                          denied_by_user=self.card == CARD_DECLINED, effective_provenance="user_direct")

    def say(self, text, card="allow_once"):
        self.card = card
        del self.calls[:]
        the_model_drafts(self.router, MODEL, locked=self.locked)
        with this_machine(self.router, route=True), \
                mock.patch("intergen.safety.shutil.which", side_effect=lambda name, *_a, **_k: f"/usr/bin/{name}"), \
                mock.patch.object(router_module.ConversationRouter, "_act_on_resolved", real_act):
            return self.router.route(_at_home(text))


@pytest.fixture(params=[True, False], ids=["locked", "native"])
def talk(request):
    return _Talk(request.param)


def _write(path, text="hello"):
    return _at_home(("write_file", {"path": path, "content": text}))


@pytest.mark.parametrize("card, change, path", [
    *((card, f"Actually use {SECOND} instead.", SECOND) for card in (*CARD_NOT_ANSWERED, CARD_DECLINED)),
    (CARD_DECLINED, f"no, use {SECOND}", SECOND),
    (CARD_DECLINED, f"wait, make it {SECOND}", SECOND),
    ("review_timed_out", "call it second.txt instead", SECOND),
    ("review_failed", "actually put it on my desktop", "HOME/Desktop/first.txt"),
    ("review_ended", "save it as second.txt in Downloads instead", "HOME/Downloads/second.txt"),
    ("review_failed", "change the folder to ~/work/", "HOME/work/first.txt"),
])
def test_a_change_goes_to_the_card_of_the_act_with_it(talk, card, change, path):
    talk.say(THE_ASK, card)
    assert talk.calls == [_write(FIRST)]
    talk.say(change)
    assert talk.calls == [_write(path)]


def test_a_changed_act_nobody_answered_is_taken_up_by_a_yes(talk):
    talk.say(THE_ASK, "review_failed")
    talk.say(f"Actually use {SECOND} instead.", "review_timed_out")
    said = talk.say("Yes.")
    assert talk.calls == [_write(SECOND)]
    assert _at_home(SECOND) in said.text and _at_home(FIRST) not in said.text


@pytest.mark.parametrize("card", CARD_NOT_ANSWERED)
def test_a_yes_shows_the_unanswered_card_again_and_a_stop_ends_it(talk, card):
    talk.say(THE_ASK, card)
    talk.say("yes", card)
    assert talk.calls == [_write(FIRST)]
    for stop in ("Stop", "never mind", "ok, cancel that please.", "forget it"):
        talk.say(THE_ASK, card)
        said = talk.say(stop)
        assert (said.text, talk.calls) == (_at_home(f"Stopped: nothing was written to {FIRST}."), []), stop
        # Once stopped it is over: no later yes takes it up.
        talk.say("yes")
        assert talk.calls == [], stop


def test_the_same_ask_after_a_stop_is_asked_in_full_and_gets_its_card(talk):
    talk.say(THE_ASK, "review_failed")
    talk.say("stop")
    talk.say(THE_ASK)
    assert talk.calls == [_write(FIRST)]


def test_a_stop_names_the_command_that_did_not_run(talk):
    talk.say("install wine", "review_timed_out")
    assert talk.calls == [("manage_packages", {"action": "install", "package": "wine"})]
    said = talk.say("stop")
    assert said.text == "Stopped: `pkm install wine` did not run." and talk.calls == []


def test_another_package_in_its_place(talk):
    talk.say("install wine", "review_timed_out")
    talk.say("actually make it firefox instead")
    assert talk.calls == [("manage_packages", {"action": "install", "package": "firefox"})]


def test_a_declined_act_is_taken_up_by_no_yes(talk):
    talk.say(THE_ASK, CARD_DECLINED)
    talk.say("yes")
    assert talk.calls == []


def test_an_offer_is_made_again_with_the_change_and_runs_on_its_yes_alone(talk):
    talk.say("create a file called plan.md in Downloads")
    said = talk.say("put it on my desktop instead")
    path = _at_home("HOME/Desktop/plan.md")
    assert talk.calls == [] and f"I can create file {path} for you." in said.text
    said = talk.say("yes, but call it notes.md")
    path = _at_home("HOME/Desktop/notes.md")
    assert talk.calls == [] and f"I can create file {path} for you." in said.text
    assert "still standing" not in said.text
    talk.say("yes")
    assert talk.calls == [("write_file", {"path": path, "content": "", "create_only": True})]


def test_an_offered_folder_is_changed_the_same_way(talk):
    talk.say("make a folder called work")
    said = talk.say("actually on my desktop")
    path = _at_home("HOME/Desktop/work")
    assert f"I can create directory {path} for you." in said.text
    talk.say("yes")
    assert talk.calls == [("run_command", {"command": f"mkdir -p {path}"})]


@pytest.mark.parametrize("reply", [
    "what time is it", "thanks", "make it a list instead", "actually, how much memory is free?",
    f"actually use {SECOND} instead?", f"no, use {FIRST}", "actually forget what I said about lunch",
])
def test_any_other_reply_goes_its_own_way(talk, reply):
    talk.say(THE_ASK, "review_timed_out")
    said = talk.say(reply)
    assert talk.calls == [] and not said.text.startswith("Stopped"), said.text
    assert talk.router._conv.pending_action_offer is None
    # And a turn later the act is no longer there to be taken up.
    talk.say("yes")
    assert talk.calls == []


def test_the_registrys_own_words_keep_the_act():
    """The two fields the act is kept by, as the real registry writes them for a card nobody answered."""
    router = router_without_a_model(locked=True)
    with this_machine(router, route=True):
        for card in CARD_NOT_ANSWERED:
            router.route(_at_home(THE_ASK), review_callback=lambda _call, _decision, card=card: card)
            assert [act[:2] + act[4:] for act in router._conv.acts_not_run] == [
                (_at_home(FIRST), "write_file", card)]
            said = router.route("Stop")
            assert said.text == _at_home(f"Stopped: nothing was written to {FIRST}.")
        router.route(_at_home(THE_ASK), review_callback=lambda _call, _decision: "deny")
        assert [act[4] for act in router._conv.acts_not_run] == [CARD_DECLINED]
    assert not os.path.exists(_at_home(FIRST))


class AnActOfAnotherOriginIsNotKept(unittest.TestCase):

    def test_only_the_persons_own_act_is(self):
        from intergen.conversation_state import ConversationState
        from intergen.interfaces.provenance import Provenance
        from intergen.interfaces.types import ToolCall
        for origin, kept in (("user_direct", 1), ("llm_autonomous", 0), ("user_implied", 0), ("", 0)):
            state = ConversationState()
            call = ToolCall(name="write_file", arguments={"path": FIRST, "content": "x"},
                            source_of_request=Provenance.USER_DIRECT)
            state.record_execution(ToolResult(
                call_id="1", name="write_file", content="not run", success=False, executed=False,
                outcome="review_timed_out", effective_provenance=origin), call)
            self.assertEqual(len(state.acts_not_run), kept, origin)


if __name__ == "__main__":
    unittest.main()
