"""A negated modal reads its object, and a contraction typed apart still negates.

The no-tools reader (decomposer.turn_forbids_tools) read a negated modal only
before the acts and objects of its closed lists, so "you must not use your
tools", "you may not look it up" or "you should not fetch anything" read as no
prohibition and the turn's local tools stayed on offer; "skip the search" read
as nothing; and a contraction typed apart from its verb ("do n't use any
tools", "you ca n't run commands") was no negation at all.

The modal frame (a governor directly before the act) now takes those objects,
"skip" takes the search, and the split forms of the contractions the grammar
already reads negate as their joined forms. The objects are read only after
the governor: "I don't know, look it up" and "do not hesitate to look it up"
still read no prohibition.
"""

from __future__ import annotations

import pytest

from intergen.decomposer import negated_spans, turn_forbids_tools

MODALS = ("must not", "may not", "should not")
OBJECTS = ("use your tools", "make any tool calls", "look it up", "touch the system", "check anything",
           "fetch anything")
QUESTION = "what is my public IP address"


def _compositions(wording: str) -> tuple[str, ...]:
    return (wording, f"{QUESTION}, {wording}.", f"{wording[0].upper() + wording[1:]}. {QUESTION}?")


@pytest.mark.parametrize("obj", OBJECTS)
@pytest.mark.parametrize("modal", MODALS)
def test_a_negated_modal_reads_its_object_as_the_prohibition(modal, obj):
    for text in _compositions(f"you {modal} {obj}"):
        assert turn_forbids_tools(text), text


def test_skip_the_search_reads_as_the_prohibition():
    for text in _compositions("skip the search"):
        assert turn_forbids_tools(text), text


@pytest.mark.parametrize("wording", ("do n't use any tools", "do n’t run any commands", "you must n't use any tools",
                                     "you should n't run commands", "you ca n't use the internet"))
def test_a_contraction_typed_apart_negates_as_its_joined_form(wording):
    for text in _compositions(wording):
        assert turn_forbids_tools(text), text
    if wording.startswith("do n"):
        assert negated_spans(wording) == [(0, len(wording))], negated_spans(wording)


@pytest.mark.parametrize("text", (
    "I don't know, look it up", "do not hesitate to look it up", "never hesitate to check anything",
    "you should not hesitate to fetch anything", "look it up", "check anything you like",
    "feel free to use your tools", "make any tool calls you need", "please touch the system settings",
    "don't skip the search", "do n't hesitate to use the tools",
))
def test_the_objects_are_read_only_after_the_governor(text):
    assert not turn_forbids_tools(text), text
