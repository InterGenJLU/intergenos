"""A follow-up's call is made on its turn only when its reader reads every word of the turn.

Four readers make a turn into the text a code-owned route acts on: the follow-up
reader resolves "can you install that for me please?" into "install steam" from
the conversation; the typed-command reader takes "sudo pkm install steam" as
the package act it names; the answer to the one question ("which package?")
takes "steam"; and "do it" takes the person's previous ask. The floor that makes
a call that leaves the machine only on the bare ask (router.clause_residue) read
the turn's clauses against the resolved text, which no typed clause is, so
every such call was held, the person's own follow-up among them.

Each reader now names the typed clauses it reads WHOLE, and only those are
carried: its own lead-in words, its request or challenge frame, its verb and
the word that refers back, its courtesy; the typed command as typed, with
nothing around it but its frame and a tail that restates its own act; the
answer that is the name alone. A clause with any other word in it ("install it
offline", "do it without the internet") is not read, so a restriction never
rides on a call drawn from an earlier turn, and the call is held, as before.

THE TABLE PINNED HERE, on both floors, one row per reader: the form it reads
whole is made, exactly as resolved; the same form with a restriction inside
its clause or beside it sends nothing.
"""

from __future__ import annotations

import pytest

from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import (
    CAPABILITY_QUIZ, INSTALL_STEAM, TALKED_ABOUT_UPDATING, _router, capture, said)

UPDATE = [("manage_packages", {"action": "update"})]
NAMED_STEAM = [("can YOU install the steam package FOR me?", CAPABILITY_QUIZ)]
TALKED_UPDATE = [("please update this system", TALKED_ABOUT_UPDATING)]
ASKED_WHICH = [("hello", "Hi — what can I do for you?")]

# reader: (the conversation before, the turns, the call made on the last turn)
MADE = {
    "follow-up": (NAMED_STEAM, ["so, are you going to install it?"], INSTALL_STEAM),
    "follow-up, challenged": (NAMED_STEAM, ["you're still not installing it for me, why not?"],
                              INSTALL_STEAM),
    "typed command": ([], ["sudo pkm install steam"], INSTALL_STEAM),
    "typed command in a sentence": (
        [], ["I want YOU to run the `sudo pkm install steam` command FOR me to install the steam package"],
        INSTALL_STEAM),
    "the one question's answer": (ASKED_WHICH, ["can you install that for me please?", "steam"],
                                  INSTALL_STEAM),
    "do it": (TALKED_UPDATE, ["do it"], UPDATE),
}
# reader: (the conversation before, the exchanges: each a list of turns whose last sends nothing)
HELD = {
    "follow-up": (NAMED_STEAM, [["so, are you going to install it offline?"],
                                ["install it, but keep everything on this machine"],
                                ["can you install that without the internet?"]]),
    "typed command": ([], [["sudo pkm install steam; keep everything on this machine"],
                           ["run `sudo pkm install steam` for me but stay offline"],
                           ["I want YOU to run the `sudo pkm install steam` command FOR me without the internet"],
                           # A restriction inside the command's own clause, which the no-tools
                           # reader does not read: only the whole-clause read holds these.
                           ["run `sudo pkm install steam` for me offline"],
                           ["can you run `sudo pkm install steam` for me without touching the network"],
                           ["please run `sudo pkm install steam` for me and keep it on this machine"]]),
    "the one question's answer": (ASKED_WHICH, [["can you install that for me please?",
                                                 "steam, but nothing off this machine"]]),
    "do it": (TALKED_UPDATE, [["do it offline"], ["go ahead, but keep it on this machine"],
                              ["can YOU do it for me without the internet?"]]),
}


@pytest.fixture(params=["locked_floor", "native"])
def router(request):
    return _router(locked=request.param == "locked_floor")


def _model_answers_in_words(router):
    """A turn no code-owned route acts on goes to the model's turn: here the
    model answers in words and calls no tool, so a dispatch is the route's."""
    from unittest import mock

    from intergen.interfaces.types import LLMResponse
    router._llm.chat = mock.Mock(return_value=LLMResponse(text="stub answer", model="stub"))
    router._llm.stream = mock.Mock(side_effect=lambda *a, **k: iter(["stub answer"]))
    router._llm.stream_with_tools = mock.Mock(side_effect=lambda *a, **k: iter(["stub answer"]))


def _converse(router, before, turns):
    """Route ``turns`` after the conversation ``before``; every turn but the last
    is answered as the route answered it. The calls the last turn dispatched."""
    calls = capture(router)
    for person, assistant in before:
        said(router, person, assistant)
    for turn in turns[:-1]:
        answer = router.route(turn)
        assert calls == [], (turn, answer.text)
        said(router, turn, answer.text)
    answer = router.route(turns[-1])
    return calls, answer


@pytest.mark.parametrize("reader", sorted(MADE))
def test_the_form_its_reader_reads_whole_is_made(router, reader):
    before, turns, made = MADE[reader]
    calls, answer = _converse(router, before, turns)
    assert calls == made, answer.text


@pytest.mark.parametrize("reader, which", [(r, i) for r in sorted(HELD) for i in range(len(HELD[r][1]))])
def test_the_same_form_with_a_restriction_sends_nothing(router, reader, which):
    before, exchanges = HELD[reader]
    _model_answers_in_words(router)
    calls, answer = _converse(router, before, exchanges[which])
    assert calls == [], answer.text
