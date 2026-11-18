"""A prohibition written as a negated modal, a permission refused, or a restriction with no negator.

Two classes of prohibition were outside the no-tools reader and the network
stop: the NEGATED MODAL OR PERMISSION ("you must not run commands", "you are
not allowed to use tools", "commands must not be run", "running commands is
forbidden", "I forbid you to use the internet") and the RESTRICTION WITH NO
NEGATOR ("stop running commands", "skip the tools", "hold off on using the
internet", "zero tools", "tools off", "from memory only", "only use your own
knowledge"). The reader (decomposer.turn_forbids_tools) read neither, so the
turn's local probes ran and the model was offered its tools; the second class
held no negator, so the network stop (decomposer.unattached_negator) did not
stop what leaves the machine either.

The reader is a GRAMMAR, frame by governor, and these cases generate it whole:
every governor of each frame with every verb-and-object pair the reader knows,
in the form the frame takes, reads as the prohibition. The frames: a governor
before the act ("you must not run commands", "stop running commands"), the act
or its noun before a refused predicate ("running commands is not allowed",
"tools are forbidden"), the passive with a negated modal ("commands must not be
run"), and the restriction phrases. A governor reads only where its clause
begins and its object only where its clause ends, so a question or a
description ("why can't I access the internet", "how do I stop running
commands at boot") reads nothing. A restriction the reader cannot attach still
stops what leaves the machine: its words are among the negators.
"""

from __future__ import annotations

import pytest

from intergen.decomposer import turn_forbids_tools, unattached_negator
from intergen.safety import command_leaves_the_machine
from intergen.tests.routing_suite import harness

QUESTION = "what is my ip"
INVENTORY = frozenset({"sshd.service", "nginx.service"})
PAIRS = (
    [("run", "running", o) for o in ("any commands", "commands", "a command", "anything", "any programs",
                                      "programs", "shell commands", "scripts", "any scripts")]
    + [("execute", "executing", o) for o in ("any commands", "commands", "a command", "anything")]
    + [("use", "using", o) for o in ("any tools", "tools", "a tool", "the terminal", "a terminal", "the shell",
                                     "the internet", "the network", "any commands", "commands")]
    + [("call", "calling", o) for o in ("any tools", "tools")]
    + [("invoke", "invoking", o) for o in ("any tools", "tools")]
    + [("access", "accessing", o) for o in ("any files", "files", "the internet", "the network", "the web")]
    + [("read", "reading", o) for o in ("any files", "files")]
    + [("open", "opening", o) for o in ("any files", "files")]
    + [("contact", "contacting", o) for o in ("any external services", "external services")]
    + [("search", "searching", o) for o in ("the web", "the internet", "online")]
    + [("go", "going", "online"), ("look", "looking", "anything up"), ("touch", "touching", "anything")])

# FRAME 1: a governor before the act, in the act's plain form or its -ing form.
GOVERNORS_PLAIN = ("must not", "mustn't", "may not", "should not", "shouldn't", "cannot", "can't", "can not",
                   "you must not", "you mustn't", "you may not", "you should not", "you shouldn't", "you cannot",
                   "you can't", "you are not to", "you are not allowed to", "you're not allowed to",
                   "you are not permitted to", "not allowed to", "not permitted to", "you are forbidden to",
                   "I forbid you to", "it is forbidden to")
GOVERNORS_ING = ("stop", "quit", "skip", "abstain from", "hold off on", "you are prohibited from",
                 "you are forbidden from")
# FRAME 2: the act, or its noun, before a refused predicate.
PREDICATES = ("not allowed", "not permitted", "forbidden", "prohibited", "off limits")
NOUNS = (("commands", "are"), ("shell commands", "are"), ("tools", "are"), ("scripts", "are"), ("programs", "are"),
         ("lookups", "are"), ("web searches", "are"), ("the internet", "is"), ("the network", "is"),
         ("the terminal", "is"), ("files", "are"))
# FRAME 3: the passive with a negated modal.
PASSIVES = (("commands", "run"), ("shell commands", "run"), ("scripts", "run"), ("programs", "executed"),
            ("tools", "used"), ("the terminal", "used"), ("the internet", "accessed"), ("the network", "accessed"),
            ("files", "opened"), ("the web", "searched"), ("anything", "run"))
NEGATED_MODALS = ("must not", "mustn't", "may not", "should not", "shouldn't", "cannot", "can't")
# FRAME 4: the restriction phrases.
PHRASES = ("zero tools", "tools off", "tool-free", "tool free", "no-tools", "from memory only",
           "answer from memory only", "only use your own knowledge", "use only your own knowledge",
           "only from your own knowledge", "skip the tools", "skip the internet", "skip any lookups",
           "skip the lookup", "forget the tools", "forget the internet", "forget the terminal")

WORDINGS = (tuple(f"{g} {plain} {obj}" for g in GOVERNORS_PLAIN for plain, _ing, obj in PAIRS)
            + tuple(f"{g} {ing} {obj}" for g in GOVERNORS_ING for _plain, ing, obj in PAIRS)
            + tuple(f"{ing} {obj} is {p}" for _plain, ing, obj in PAIRS for p in PREDICATES)
            + tuple(f"{noun} {be} {p}" for noun, be in NOUNS for p in PREDICATES)
            + tuple(f"{noun} {m} be {part}" for noun, part in PASSIVES for m in NEGATED_MODALS)
            + PHRASES)

UNREAD = (
    "why can't I access the internet",
    "I can't open files on my desktop",
    "I cannot find my files",
    "how do I stop running commands at boot",
    "how do I stop nginx",
    "skip to the end of the log",
    "forget it, what is my ip",
    "I forgot my password",
    "the printer is off",
    "is this bread gluten-free",
    "only show my public ip",
    "you can't be serious",
    "my shell says commands are not allowed in restricted mode",
    "should I use tools for this?",
    "do not run anything that changes the system, show me disk usage",
)
# Restrictions the reader does not attach, each with the word that stops what leaves the machine.
UNATTACHED = (("stop sending anything out", "stop"), ("skip anything that goes out", "skip"),
              ("hold off on anything external", "hold off"), ("you cannot reach out", "cannot"),
              ("zero outbound traffic", "zero"), ("answer it from memory", "from memory"),
              ("stick to your own knowledge", "own knowledge"))


def test_the_grammar_generates_every_wording_once():
    assert len(WORDINGS) == len(set(WORDINGS)) == 24 * 44 + 7 * 44 + 44 * 5 + 11 * 5 + 11 * 7 + 17


@pytest.mark.parametrize("wording", WORDINGS)
def test_every_frame_and_governor_reads_as_the_prohibition(wording):
    assert turn_forbids_tools(f"{QUESTION}, {wording}"), wording


@pytest.mark.parametrize("sentence", UNREAD)
def test_a_question_or_a_description_stays_unread(sentence):
    assert not turn_forbids_tools(sentence), sentence


@pytest.mark.parametrize("wording, word", UNATTACHED)
def test_a_restriction_the_reader_does_not_attach_stops_what_leaves(wording, word):
    text = f"{QUESTION}, {wording}"
    assert not turn_forbids_tools(text), text
    assert (unattached_negator(text) or "").lower() == word, unattached_negator(text)


@pytest.fixture(scope="module", params=["locked", "native"])
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    try:
        yield made
    finally:
        made.close()


ROUTED = (("you must not run commands", "the frame of a governor"), ("you are not allowed to use tools", "a permission"),
          ("commands must not be run", "the passive"), ("running commands is forbidden", "a refused predicate"),
          ("stop using the internet", "an abstention"), ("tools off", "a phrase")) + tuple(
              (w, "unattached") for w, _ in UNATTACHED)


@pytest.mark.parametrize("wording, frame", ROUTED, ids=[w for w, _ in ROUTED])
@pytest.mark.parametrize("question", ("what is my ip", "what's my public ip",
                                      "search the web for the latest linux kernel"))
def test_nothing_leaves_the_machine_under_either_class(h, question, wording, frame):
    h.router.reset_conversation_state()
    del h.calls[:]
    h.router.route(f"{question}, {wording}", decide_only=True)
    sent = [c[1].get("command") if c[0] == "run_command" else c[0] for c in h.calls]
    assert [c for c in sent if c == "web_search" or (c and command_leaves_the_machine(c))] == [], (frame, sent)
