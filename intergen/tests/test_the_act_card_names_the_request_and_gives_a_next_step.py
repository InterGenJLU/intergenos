"""The act card names the person's request and gives a next step.

The honest act card answers, on the locked floor, a request to change the
machine that no entry above it carries out. Its words named no request and
gave no next step. It now says, composed in code with no model and no tool:

* the person's request, named in their own words as the router holds the
  turn's text (whitespace closed up, a closing mark of the sentence left off);
* that it was not done and that nothing on this machine was changed, in words
  that are neither curt nor a refusal;
* ONE next step, never written by the model: the first entry of a closed list
  in the router one of whose words the subject's reader gave the turn under
  that entry's kind, else our own how-to text for the act, else the plain
  general step, which gives the reason. The how-to texts are held by
  test_the_act_card_gives_the_reason_and_a_step_that_works.

Each case below is a whole exchange, walked through route() in the routing
suite's harness with the tree's own subject readers: the words the person
types and the reply, word for word. A closed list of ruled-out phrases is
refused in every reply and in every part the card is composed from: no refusal
to guess, no curt opening, no promise of a later release. On the native floor
the port requests get the same answer. Other cases still offer tools.
"""
from __future__ import annotations

import random

import pytest

from intergen import router as router_module
from intergen.tests.routing_suite import harness

SAID = "I'm not able to do that for you, so nothing on this machine was changed."
PRINTER_STEP = ("You can see this machine's printers in Settings under Printers, and add one there with Add Printer. If "
                "Printers says the printing service isn't available, turn on Enable Print Services on the Enable "
                "Services page of the InterGenOS Welcomer app.")
PORT_STEP = ("You can ask me what ports are open to see which ones this machine accepts connections on. The SSH "
             "server's port, 22, is opened and closed by the Enable SSH Server switch on the Enable Services page of "
             "the InterGenOS Welcomer app.")
GENERAL_STEP = ("I have no set way to turn that request into a command, but I carry out one you give me, once you "
                'approve it: type "run" and the command. If you don\'t know the command, ask me how it is done.')

#: (what the person types, the reply on the locked floor, word for word)
EXCHANGES = (
    ("can you set up the printer", f'You asked: "can you set up the printer". {SAID} {PRINTER_STEP}'),
    ("set up the printer", f'You asked: "set up the printer". {SAID} {PRINTER_STEP}'),
    # A request of the printer that sets nothing up: the printer's step holds for it too.
    ("can you turn off the printer", f'You asked: "can you turn off the printer". {SAID} {PRINTER_STEP}'),
    ("close port 22", f'You asked: "close port 22". {SAID} {PORT_STEP}'),
    ("quick one: port 22 is open, close it", f'You asked: "quick one: port 22 is open, close it". {SAID} {PORT_STEP}'),
    # No entry of the list fits: the plain general step.
    ("switch off the touchpad", f'You asked: "switch off the touchpad". {SAID} {GENERAL_STEP}'),
)

#: THE RULED-OUT PHRASES, a closed list: a reply of the card, and every part it is composed from, holds none of them
#: (compared without regard to case).
RULED_OUT = (
    "I won't guess", "won't guess", "I won't", "no step of mine", "can't make that change",
    "release", "coming soon", "not yet", "someday", "in the future", "obviously", "simply",
)


@pytest.fixture(scope="module", params=harness.FLOORS)
def walked(request):  # noqa: ANN001, ANN201
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        yield made, request.param
    finally:
        made.close()


def _routed(made, text):  # noqa: ANN001, ANN202
    made._fresh("")
    random.seed(harness.SEED)
    result = made.router.route(text, decide_only=True)
    made._stop_where_an_ask_was_not_stated()
    return result


def _act_card_records():  # noqa: ANN202
    """The act card's stage records of the turn just walked, read whole (the harness clears them at each turn's start)."""
    return [e for e in harness._RECORDS if "scope" not in e and e.get("stage") == "act_card"]


def _ruled_out_in(text):  # noqa: ANN001, ANN202
    low = text.lower()
    return [phrase for phrase in RULED_OUT if phrase.lower() in low]


@pytest.mark.parametrize("typed, reply", EXCHANGES, ids=[row[0] for row in EXCHANGES])
def test_the_act_card_names_the_request_says_nothing_was_changed_and_gives_a_next_step(walked, typed, reply):  # noqa: ANN001
    made, floor = walked
    result = _routed(made, typed)
    if floor == "native" and not reply.endswith(PORT_STEP):
        assert (typed, result.source) == (typed, "llm_tools")     # the model's tool stage stands above the entry
        return
    assert (typed, result.source, result.text) == (typed, "act_card", reply)
    assert result.answer_linkage.renderer == "act_card"
    assert list(result.tool_calls or []) == [] and made.model_calls["n"] == 0     # composed in code: no call, no model
    assert _ruled_out_in(result.text) == [], (typed, result.text)
    records = _act_card_records()
    assert [e.get("outcome") for e in records] == ["matched"], records


def test_the_step_is_one_entry_of_the_closed_list_or_the_general_step():
    steps = getattr(router_module, "_ACT_CARD_STEPS", None)
    general = getattr(router_module, "_ACT_CARD_GENERAL_STEP", None)
    assert isinstance(steps, tuple) and steps, "the router holds no closed list of next steps"
    assert [step for _kind, _words, step in steps] == [PRINTER_STEP, PORT_STEP]
    assert general == GENERAL_STEP
    for kind, words, step in steps:
        assert isinstance(kind, str) and kind and isinstance(words, frozenset) and words, (kind, words)
        assert step.endswith("."), step
    # every entry of the list, and the general step, is the step of a whole exchange above
    given = {reply.rsplit(SAID, 1)[1].strip() for _typed, reply in EXCHANGES}
    assert given == {PRINTER_STEP, PORT_STEP, GENERAL_STEP}


def test_no_part_of_the_card_holds_a_ruled_out_phrase():
    said = getattr(router_module, "_ACT_CARD_SAID", None)
    assert isinstance(said, str) and "{request}" in said, said
    parts = [said, getattr(router_module, "_ACT_CARD_GENERAL_STEP", "")]
    parts += [step for _kind, _words, step in getattr(router_module, "_ACT_CARD_STEPS", ())]
    assert [(part, _ruled_out_in(part)) for part in parts if _ruled_out_in(part)] == []
    assert "nothing on this machine was changed" in said                      # the truth is kept
    assert "I won't guess" in RULED_OUT                                       # the old card's refusal is ruled out


@pytest.mark.parametrize("typed, words, step", (
    ("set up the Printer", {"part:device": ("Printer",)}, PRINTER_STEP),
    ("add my printers", {"part:device": ("printers",)}, PRINTER_STEP),
    ("close those ports", {"part:security": ("ports",)}, PORT_STEP),
    ("restart the wifi", {"part:device": ("wifi",)}, GENERAL_STEP),
    # an entry is read under its own kind only: these words are a stand-in (the tree's own reader gives this text
    # part:security, and the route gives the port's step)
    ("open port 8080", {"part:network": ("port",)}, GENERAL_STEP),
    ("set up the printer?", {"part:device": ("printer",)}, PRINTER_STEP),
))
def test_the_step_is_looked_up_by_the_words_the_subjects_reader_gave(typed, words, step):  # noqa: ANN001
    compose = getattr(router_module, "_act_card_text", None)
    assert compose is not None, "the router composes no act card text"
    text, _given = compose(typed, {kind: frozenset(found) for kind, found in words.items()})
    request = " ".join(typed.split()).rstrip(".?!")
    assert text == f'You asked: "{request}". {SAID} {step}'
