"""The follow-up path takes the object the turn names before the history.

The referent reader takes a kind noun after an action verb ("open the
application", "install that package") as a word that refers back, and it read
"open the application gedit" the same way: after any earlier turn the
follow-up path looked only back in the history, found no application there,
and asked which one, though the turn named it. A kind noun with a name after
it now names the object; the history is read only when the kind noun stands
alone.

The ladder the follow-up path re-enters is recorded and not run, so nothing is
opened, installed or started.
"""

from __future__ import annotations

from unittest import mock

import pytest

from intergen import router as router_module
from intergen.router import ConversationRouter, RouteResult


@pytest.mark.parametrize("text, named", [
    ("open the application gedit", "gedit"),
    ("please open the app gnome-calculator for me", "gnome-calculator"),
    ("install the package tmux", "tmux"),
    ("restart the service cups", "cups"),
    ("run the command uptime -p", "uptime -p"),
    ("open the application", ""),
    ("install that package please", ""),
    ("run that command again", ""),
    ("restart the service now", ""),
    ("open the app for me", ""),
    ("install the package it needs", ""),
])
def test_the_name_after_the_kind_noun_is_the_object(text, named):
    assert router_module._object_the_turn_names(text) == named


@pytest.fixture()
def router():
    """A router serving one conversation with one earlier exchange in it."""
    r = ConversationRouter.__new__(ConversationRouter)
    r._max_history = 20
    r._record = lambda *a, **k: None
    r._memory = None
    r.detach_conversation()
    with r.bind_conversation(r.new_conversation()):
        r._append_history("What can you do?", "I can help with this machine.")
        yield r


def _claimed(router, text):
    """The turn, and the follow-up entry's claim for it: the walk hands both to the entry's act."""
    turn = router_module._LadderTurn(text, decide_only=False, review_callback=None)
    turn.t0 = 0.0
    return turn, router._claim_follow_up_action(turn)


@pytest.mark.parametrize("text, resolved", [
    ("open the application gedit", "open gedit"),
    ("install the package tmux", "install tmux"),
    ("restart the service cups", "restart cups"),
])
def test_the_follow_up_path_acts_on_the_named_object(router, text, resolved):
    acted: list = []
    answer = RouteResult(text="acted", source="keyword", handled=True)

    def act(self, resolved_text, user_input, t0, *, origin, decide_only=False):
        acted.append((resolved_text, origin))
        return answer
    with mock.patch.object(ConversationRouter, "_act_on_resolved", act), \
            mock.patch.object(ConversationRouter, "_resolve_follow_up_referent",
                              side_effect=AssertionError("the history was read")):
        turn, claim = _claimed(router, text)
        assert router._act(turn, claim) is answer
    assert acted == [(resolved, "follow_up:named_in_turn")]


def test_a_kind_noun_alone_still_reads_the_history(router):
    with mock.patch.object(ConversationRouter, "_resolve_follow_up_referent",
                           return_value=("", "")) as looked_back, \
            mock.patch.object(ConversationRouter, "_act_on_resolved",
                              side_effect=AssertionError("nothing to act on")):
        turn, claim = _claimed(router, "open the application")
        asked = router._act(turn, claim)
    looked_back.assert_called_once()
    assert asked is not None and "Which application" in asked.text
