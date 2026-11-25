"""What the assistant keeps is the memory slot's to answer, whatever class a
turn's text names.

A person's instruction about what the assistant keeps (a forget, a recall
question, a stated preference with a remember) is answered by the memory
slot, never by a class's route. The slot's two entries, forget_in_compound
and memory, stand ahead of the count (route_classifier.AHEAD_OF_THE_COUNT):
the walk's one check never passes them over and asks no class on their turn.

The texts here are of the disk-space class at a margin the table dispatches,
on both floors, with a memory store on the router that holds nothing: each
is answered by the slot's own entry, and the class's route answers none.
"""

from __future__ import annotations

import ast
import inspect
import textwrap

import pytest

from intergen import route_classifier as rc
from intergen import route_dispatch as rd
from intergen import router
from intergen.memory import MemoryManager
from intergen.tests.routing_suite import harness

SLOT = ("forget_in_compound", "memory")

# The text, the margin the classifier names the disk-space class at, and the
# entry of the slot that claims the turn.
KEPT = (
    ("forget what i said and show me what takes up the space on my drive",
     7, "forget_in_compound"),
    ("forget my car and tell me what is taking up the space on my disk",
     6, "forget_in_compound"),
    ("forget what i told you about my drive and show me the biggest folders on my disk",
     3, "forget_in_compound"),
    ("forget everything about my car, and what is eating my disk space",
     4, "forget_in_compound"),
    ("forget what i told you about my disk space", 4, "memory"),
    ("what do you remember about my disk space", 4, "memory"),
    ("i prefer to see disk space in gigabytes, remember that", 2, "memory"),
)
NAMES = ("a forget and the drive", "a forget and the disk",
         "a forget and the biggest folders", "a forget of everything and the disk",
         "a forget of a disk memory", "a recall of the disk",
         "a preference with a remember")


@pytest.fixture(scope="module", params=harness.FLOORS)
def walked(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        yield made
    finally:
        made.close()


@pytest.fixture
def kept(walked, monkeypatch, tmp_path):
    """The router with a memory store of the case's own that holds nothing,
    no offer of the slot standing, and the stage of every claim whose act
    the walk runs, in order."""
    walker = walked.router
    walker.reset_conversation_state()
    monkeypatch.setattr(walker, "_memory",
                        MemoryManager(db_path=tmp_path / "facts.db"))
    monkeypatch.setattr(walker._conv, "pending_memory_offer", None)
    monkeypatch.setattr(walker._conv, "memory_session_id", None)
    acted, real = [], walker._act

    def act(turn, claim):  # noqa: ANN001
        acted.append(claim.stage or claim.act[0])
        return real(turn, claim)

    monkeypatch.setattr(walker, "_act", act)
    return walker, acted


def test_the_disk_space_class_is_dispatched_and_its_row_allows_neither_entry_of_the_slot():
    row = rd.TABLE[2]
    assert row.number == 3 and row.mark is None
    assert not set(SLOT) & row.stages.allowed
    assert all(margin >= rd.LEAST_MARGIN for _text, margin, _entry in KEPT)


@pytest.mark.parametrize("text, margin, entry", KEPT, ids=NAMES)
def test_a_turn_about_what_the_assistant_keeps_is_answered_by_the_memory_slot(
        kept, text, margin, entry):
    walker, acted = kept
    named = rc.classify([], text)
    assert (named.names, named.margin) == (3, margin)
    result = walker.route(text, decide_only=True)
    assert entry in acted, acted
    assert "class_floor" not in acted, acted
    assert (result.source, result.handled) == ("memory", True)


def test_every_act_of_the_memory_slot_belongs_to_an_entry_ahead_of_the_count():
    """Read from the source: an act that uses the memory store is an act of
    the slot, and every claim that names one is a claim of an entry that
    stands ahead of the count for any claim of it and names no class."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(router.ConversationRouter)))
    slot_acts = {fn.name[len("_act_"):] for fn in ast.walk(tree)
                 if isinstance(fn, ast.FunctionDef) and fn.name.startswith("_act_")
                 and "self._memory" in ast.unparse(fn)}
    assert slot_acts == {"forget_declined", "memory_operation"}
    assert slot_acts <= set(router.LADDER_ACTS)
    owners = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "Claim"):
            continue
        act = {keyword.arg: keyword.value for keyword in node.keywords}.get("act")
        if (isinstance(act, ast.Tuple) and isinstance(act.elts[0], ast.Constant)
                and act.elts[0].value in slot_acts):
            owners.add(node.args[0].value)
    assert owners == set(SLOT)
    ahead = {row.entry for row in rc.AHEAD_OF_THE_COUNT
             if row.answerer is None and row.names is rc.ABSTAIN}
    assert owners <= ahead, sorted(owners - ahead)
