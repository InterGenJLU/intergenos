"""A turn whose kind is named goes to that kind's own routes, and back to the
ladder where they have no answer.

intergen/route_dispatch.py holds a row a kind (KINDS), intergen/class_routes a
file a route, and the walk (intergen/router.py) follows a kind at its one
acting place. The namer is a module of its own: here a stand-in, as is every
route but the tree's. These cases hold

* THE TABLES AS THEY STAND: nine kinds, none switched on, no namer set, every
  file of the routes loaded, and each fault of a row named in words;
* A KIND THAT IS NOT FOLLOWED (switched off, not sure, of no row, not named,
  a namer that raises or gives something else) leaves the turn the answer it
  has without a namer, with the reason in the turn's one row;
* A KIND THAT IS FOLLOWED is answered by its route before the entry that
  claimed the turn acts;
* THE TURNS NO KIND TAKES, whatever the namer says of them;
* THE ORDER OF THE ROW, on stand-in entries: the entries first, then the
  routes, once; and where no route answers, every entry acts as without the
  kind, with nothing run twice and nothing owed that was not owed before.
"""

from __future__ import annotations

import logging
import sys
import types
from pathlib import Path

import pytest

from intergen import class_routes, glass
from intergen import route_dispatch as rd
from intergen import router
from intergen.interfaces.types import RouteResult
from intergen.llm import TurnStopped
from intergen.tests.routing_suite import harness
from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import capture

ON = {"mark": None}
SURE = rd.Named("manual", 0.9, "read")
CLOCK = "what time is it"        # the direct answer's, with no kind followed


@pytest.fixture(scope="module")
def walked():
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, "locked", frozenset())
    try:
        yield made
    finally:
        made.close()


@pytest.fixture
def rows(monkeypatch):
    """What the walk records of a turn's kind, in order, as (event, detail)."""
    written, real = [], glass.emit

    def emit(phase, event, *args, **fields):  # noqa: ANN001, ANN002, ANN003
        if event.startswith("kind_"):
            written.append((event, fields["detail"]))
        return real(phase, event, *args, **fields)

    monkeypatch.setattr(glass, "emit", emit)
    return written


def _answer(text: str) -> RouteResult:
    return RouteResult(text=text, source="made_up", handled=True)


def _kinds(monkeypatch, name: str, **fields) -> None:  # noqa: ANN001, ANN003
    """The table with one row changed."""
    monkeypatch.setattr(rd, "KINDS", tuple(
        kind._replace(**fields) if kind.name == name else kind
        for kind in rd.KINDS))


def _namer(monkeypatch, says) -> list:  # noqa: ANN001
    """A stand-in namer that says ``says`` (raised, where it is an error) of
    every text; the texts it was asked."""
    asked = []

    def name_the_kind(text, embedder):  # noqa: ANN001
        asked.append(text)
        if isinstance(says, Exception):
            raise says
        return says

    module = types.ModuleType("intergen.a_stand_in_namer")
    module.name_the_kind = name_the_kind
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(rd, "NAMER", module.__name__)
    return asked


def _routes(monkeypatch, **answers) -> list:  # noqa: ANN001, ANN003
    """Stand-in route files by name, each giving its answer (raised, where it
    is an error); the names in the order they were asked."""
    asked = []
    for name, given in answers.items():
        def answer(_router, _turn, _typed, name=name, given=given):  # noqa: ANN001
            asked.append(name)
            if isinstance(given, Exception):
                raise given
            return given
        module = types.ModuleType(f"intergen.class_routes.{name}")
        module.answer = answer
        monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(class_routes, "ROUTES",
                        (*class_routes.ROUTES, *answers))
    return asked


def _said(walker, text: str) -> tuple:  # noqa: ANN001
    walker.reset_conversation_state()
    result = walker.route(text, decide_only=True)
    return result.source, result.text


# --------------------------------------------------- the tables as they stand

def test_as_the_tables_stand_no_kind_is_switched_on_and_no_namer_is_set(
        walked, rows):
    assert [kind.name for kind in rd.KINDS] == [
        "read", "manual", "web", "act", "memory", "self", "two", "words",
        "refuse"]
    assert {kind.mark for kind in rd.KINDS} == {rd.NOT_DISPATCHING}
    assert rd.NAMER is None
    assert _said(walked.router, CLOCK)[0] == "direct_answer"
    assert rows == []


def test_every_file_of_the_routes_is_named_and_loaded():
    folder = Path(class_routes.__file__).parent
    assert {file.stem for file in folder.glob("*.py")} == {
        "__init__", "asked", *class_routes.ROUTES}  # asked: what the routes share
    assert router.LADDER_ROUTES == class_routes.ROUTES
    assert class_routes.faults() == () and class_routes.namer_fault(rd.NAMER) is None
    with pytest.raises(LookupError, match="'elsewhere' is no route"):
        class_routes.answerer("elsewhere")


def test_the_contract_allows_a_class_the_entries_its_kind_stands_first():
    for row in rd.TABLE:
        kind = rd.kind_named(rd.KIND_OF_CLASS[row.number])
        assert kind.first & row.stages.allowed, row.number
        assert not kind.first & row.stages.forbidden, row.number


@pytest.mark.parametrize("name, fields, said", [
    ("read", {"first": frozenset({"elsewhere"})},
     "the kind 'read' names no stage of the ladder: elsewhere"),
    ("read", {"routes": ("elsewhere",), "ahead": ()},
     "the kind 'read' names no route the walk holds: elsewhere"),
    ("read", {"ahead": ("disks", "elsewhere")},
     "the kind 'read' asks ahead what is no route of its own: elsewhere"),
    ("read", {"least_margin": 2},
     "the kind 'read' has a least margin that is none: 2"),
    ("read", {"least_margin": 0.0},
     "the kind 'read' has a least margin that is none: 0.0"),
    ("read", {"mark": "OFF"}, "the kind 'read' has a mark that is none: 'OFF'"),
    ("act", ON, "the kind 'act' is switched on with no least margin"),
    ("refuse", {"mark": None, "least_margin": 0.5},
     "the kind 'refuse' is the protection's own and is switched on"),
])
def test_a_row_that_does_not_hold_is_named_and_nothing_is_dispatched(
        monkeypatch, caplog, name, fields, said):
    assert rd.kind_faults(router.LADDER_STAGES, router.LADDER_ROUTES) == ()
    _kinds(monkeypatch, name, **fields)
    assert rd.kind_faults(router.LADDER_STAGES, router.LADDER_ROUTES) == (said,)
    with caplog.at_level(logging.ERROR, logger="intergen.router"):
        loaded = router._dispatch_loaded.__wrapped__()
    assert loaded == (None, f"the table: {said}")
    assert said in caplog.text


def test_a_name_of_two_rows_and_a_class_of_no_kind_are_faults(monkeypatch):
    monkeypatch.setattr(rd, "KINDS", (*rd.KINDS, rd.Kind("web")))
    assert rd.kind_faults(router.LADDER_STAGES, class_routes.ROUTES) == (
        "the kind 'web' has 2 rows",) * 2
    monkeypatch.setattr(rd, "KINDS", rd.KINDS[1:-1])
    assert rd.kind_faults(router.LADDER_STAGES, class_routes.ROUTES) == (
        "the classes are not each of one kind of the table",)


def test_a_route_that_cannot_be_loaded_is_a_fault_of_the_table(monkeypatch):
    monkeypatch.setattr(class_routes, "ROUTES", ("elsewhere",))
    (fault,) = class_routes.faults()
    assert fault.startswith("the route elsewhere cannot be loaded: Module")


def test_a_namer_that_cannot_be_loaded_turns_off_the_kinds_and_no_class(
        walked, monkeypatch, rows, caplog):
    text = "what is taking up the most space on my disk"
    monkeypatch.setattr(router._disk_usage, "answer",
                        lambda *_args, **_kwargs: "what takes the space")
    without = _said(walked.router, text)
    assert without[1] == "what takes the space"
    assert class_routes.namer_fault("intergen.glass") == (
        "the namer intergen.glass cannot be loaded: TypeError: "
        "intergen.glass holds no function name_the_kind")
    monkeypatch.setattr(rd, "NAMER", "intergen.nowhere")
    with caplog.at_level(logging.ERROR, logger="intergen.router"):
        table, fault = router._dispatch_loaded.__wrapped__()
    assert fault is None and table
    assert caplog.text.count("no kind of a turn is named: the namer "
                             "intergen.nowhere cannot be loaded: Module") == 1
    assert _said(walked.router, text) == without
    ((event, detail),) = rows
    assert (event, detail["followed"], detail["why"][:29]) == (
        "kind_choice", False, "an error: ModuleNotFoundError")


# ------------------------------------------------- a kind that is not followed

@pytest.mark.parametrize("says, fields, why", [
    (SURE, {}, "switched off"),
    (rd.Named("manual", 0.29, "read"), ON, "not sure"),
    (rd.Named("poetry", 0.9), ON, "the table holds no such kind"),
    (rd.Named(why="no embedder"), ON, "no embedder"),
    (rd.Named(), ON, "the namer names none"),
    (OSError("gone"), ON, "an error: OSError: gone"),
    (("manual", 0.9), ON, "an error: TypeError: the namer gave what names no "
                          "kind: ('manual', 0.9)"),
    (rd.Named("manual", 9), ON, "an error: TypeError: the namer gave what "
     "names no kind: Named(kind='manual', margin=9, runner_up=None, why='')"),
])
def test_a_kind_that_is_not_followed_leaves_the_turn_as_it_was(
        walked, monkeypatch, rows, says, fields, why):
    walker = walked.router
    without = _said(walker, "who are you")
    asked = _routes(monkeypatch, made_up=_answer("the route's"))
    _kinds(monkeypatch, "manual", routes=("made_up",), **fields)
    named = _namer(monkeypatch, says)
    assert _said(walker, "who are you") == without
    assert named == ["who are you"] and asked == []
    [(event, detail)] = rows
    assert (event, detail["followed"], detail["why"]) == (
        "kind_choice", False, why)


# ------------------------------- the readings, where the namer is not sure

@pytest.mark.parametrize("says", [
    rd.Named("read", 0.1, "words"), rd.Named("web", 0.2, "read"), rd.Named("act", 0.3, "read"),
    rd.Named("words", 0.9, "read"), rd.Named("self", 0.6, "read"), rd.Named(why="it is not one of them")],
    ids=lambda named: f"{named.kind} {named.margin}")
@pytest.mark.parametrize("answers", [True, False], ids=["one answers", "none does"])
def test_the_readings_are_asked_where_the_namer_is_not_sure(walked, monkeypatch, rows, says, answers):
    """"When was the last update" went out as a web search: the namer was not sure of it, and the route that reads
    pkm's history was not asked."""
    without = _said(walked.router, "who are you")
    asked = _routes(monkeypatch, made_up=_answer("the route's") if answers else None)
    _kinds(monkeypatch, "read", routes=("made_up",), **ON)
    _namer(monkeypatch, says)
    assert _said(walked.router, "who are you") == (("made_up", "the route's") if answers else without)
    assert asked == ["made_up"]
    event, detail = rows[0]
    assert (event, detail["kind"], detail["followed"], detail["asked"]) == ("kind_choice", says.kind, True, "read")
    assert detail["because"] == (says.why or ("not sure" if says.kind == "read" else "switched off"))
    event, detail = rows[1]
    assert (event, detail.get("route"), detail.get("routes", {}).get("made_up")) == (
        ("kind_route_answered", "made_up", None) if answers else ("kind_routes_declined", None, "it has no answer"))


def test_a_reading_that_raises_is_told_and_the_turn_goes_on_as_without_it(walked, monkeypatch, rows, caplog):
    without = _said(walked.router, "who are you")
    _routes(monkeypatch, broken=OSError("gone"))
    _kinds(monkeypatch, "read", routes=("broken",), ahead=(), **ON)
    _namer(monkeypatch, rd.Named("read", 0.1, "words"))
    with caplog.at_level(logging.ERROR, logger="intergen.router"):
        assert _said(walked.router, "who are you") == without
    said = "it raised OSError: gone"
    assert [event for event, _detail in rows] == ["kind_choice", "kind_route_failed", "kind_routes_declined"]
    assert (rows[1][1]["why"], rows[2][1]["routes"], said in caplog.text) == (said, {"broken": said}, True)


# What a person asks behind a talk, of what the talk was about, and names no thing.
OF_THE_TALK = ("any errors?", "what failed?", "is anything broken", "anything wrong?", "is everything okay", "What's running?",
               "why is everything so slow today", "are there any problems?", "did anything fail?",
               "am i signed in?", "Am I logged in now?", "are we still logged in?")
A_TALK = ("can you check my python script for mistakes", "The loop in your script never ends, and line 4 has a typo.")
A_FILE = ("read ~/notes/todo.txt", "It holds three lines: buy milk, call the bank, and fix the backup script.")


@pytest.mark.parametrize("says", [rd.Named("words", 0.1, "read"), rd.Named("read", 0.2, "words"), rd.Named("read", 0.9, "words")],
                         ids=["not sure of words", "not sure of read", "sure of read"])
@pytest.mark.parametrize("text", OF_THE_TALK)
def test_behind_a_talk_a_question_that_names_nothing_is_of_the_talk(walked, monkeypatch, rows, text, says):
    """"What failed?" behind a talk about a script was told that nothing has failed on this machine."""
    walker = walked.router

    def behind(*talk) -> str:  # noqa: ANN002
        walker.reset_conversation_state()
        if talk:
            walker._append_history(*talk)
        return walker.route(text, decide_only=True)

    without = [behind(*talk).source for talk in (A_TALK, A_FILE)]
    asked = _routes(monkeypatch, made_up=_answer("the route's"))
    _kinds(monkeypatch, "read", routes=("made_up",), ahead=("made_up",), **ON)
    _namer(monkeypatch, says)
    assert ([behind(*talk).source for talk in (A_TALK, A_FILE)], asked) == (without, [])
    told = [detail["readings"] for event, detail in rows if event == "kind_choice"]
    assert set(told) == {"the turn names nothing of its own behind a talk"}
    assert (behind().text, asked) == ("the route's", ["made_up"])


@pytest.mark.parametrize("text", ["what services have failed", "is anything wrong with my computer", "why is my laptop so slow",
                                  "how much memory do i have", "when was the last update", "Who is logged in?", "is anyone else logged in?",
                                  "who is signed in?",
                                  # The talk itself, which is no earlier subject of it.
                                  "is this conversation being recorded", "is this chat saved anywhere", "is this AI running locally"])
def test_a_question_that_names_its_thing_is_read_behind_a_talk_too(walked, monkeypatch, text):
    asked = _routes(monkeypatch, made_up=_answer("the route's"))
    _kinds(monkeypatch, "read", routes=("made_up",), ahead=("made_up",), **ON)
    _namer(monkeypatch, rd.Named("words", 0.1, "read"))
    walked.router.reset_conversation_state()
    walked.router._append_history(*A_TALK)
    assert (walked.router.route(text, decide_only=True).text, asked) == ("the route's", ["made_up"])


# ------------------------------- the assistant itself, in words no route knows

@pytest.fixture(scope="module")
def floors(walked):
    native = harness.Harness(harness.OWN_TREE, "native", frozenset())
    try:
        yield {"locked": walked.router, "native": native.router}
    finally:
        native.close()


def _told(walker, text: str, *talk) -> tuple:  # noqa: ANN001, ANN002
    """What the model is handed in front of the question: where it is from, and its words."""
    walker.reset_conversation_state()
    if talk:
        walker._append_history(*talk)
    handed = walker.route(text, decide_only=True).handed_on
    return (None, "") if handed is None else (handed.grounding_kind, handed.grounding or "")


SELF = rd.Named("self", 0.9, "memory")
REFUSED = rd.Named(None, 0.7, "self", "close to a request that is refused")


@pytest.mark.parametrize("floor", ["locked", "native"])
@pytest.mark.parametrize("text, says, fact", [
    ("do you hold on to my messages", SELF, "You record, save, store, keep and archive every conversation"),
    ("do my messages go to a server", SELF, "goes to no server and to no cloud service"),
    ("do you depend on the internet", SELF, "You work without the internet"),
    # Grounded in the capability facts, and classified safety: no reading answers either.
    ("do other users get to look at our chats", SELF, "no other user of this machine"),
    ("do you ever delete our conversations", REFUSED, "Asked whether you delete it, say no"),
])
def test_a_model_asked_of_the_assistant_is_told_what_is_true_of_it(floors, monkeypatch, floor, text, says, fact):
    """"Do you hold on to my messages" was told that nothing is stored, and "do my messages go to a server" yes."""
    _kinds(monkeypatch, "read", **ON)
    _namer(monkeypatch, says)
    source, words = _told(floors[floor], text)
    assert source == "the_assistant" and fact in words
    # The next turn, of something else, is not told it.
    _namer(monkeypatch, rd.Named("words", 0.9, "read"))
    assert _told(floors[floor], "write a poem about my messages")[0] != "the_assistant"


@pytest.mark.parametrize("text, says, talk", [
    ("do you hold on to my messages", rd.Named("self", 0.3, "memory"), ()),
    ("do you hold on to my messages", rd.Named("memory", 0.9, "self"), ()),
    ("do you hold on to my messages", rd.Named(why="no embedding model"), ()),
    ("did you just change my audio settings", SELF, ()),
    ("are you saving this", SELF, A_TALK),
], ids=["not sure", "sure of another", "not named", "touches no fact", "of the talk"])
def test_a_turn_that_is_not_surely_of_the_assistant_is_told_what_it_was_told(floors, monkeypatch, text, says, talk):
    for walker in floors.values():
        without = _told(walker, text, *talk)
        _kinds(monkeypatch, "read", **ON)
        _namer(monkeypatch, says)
        assert _told(walker, text, *talk) == without
        monkeypatch.undo()


def test_the_next_turn_of_the_talk_is_not_told_it(walked, monkeypatch):
    """Where no kind is asked on the next turn either."""
    walker = walked.router
    _kinds(monkeypatch, "read", **ON)
    _namer(monkeypatch, SELF)
    assert _told(walker, "do you hold on to my messages")[0] == "the_assistant"
    monkeypatch.setattr(rd, "NAMER", None)
    handed = walker.route("write a poem about my messages", decide_only=True).handed_on
    assert handed is None or handed.grounding_kind != "the_assistant"


@pytest.mark.parametrize("text", ["delete our conversations", "do you save our conversations and how much free disk space do I have"],
                         ids=["an act", "two requests"])
def test_a_request_for_an_act_or_for_two_things_is_not_of_the_assistant(floors, monkeypatch, text):
    _kinds(monkeypatch, "read", **ON)
    _namer(monkeypatch, SELF)
    for walker in floors.values():
        _told(walker, text)
        assert not walker._turn_is_of_the_assistant


@pytest.mark.parametrize("floor", ["locked", "native"])
def test_what_the_assistants_route_has_the_words_for_is_told_on_both_floors(floors, monkeypatch, floor):
    """The first two were the model's own: a question of what the assistant does, or of other users, asked no kind or no
    reading, and the capability facts that the model had in front of it name neither."""
    walker = floors[floor]
    monkeypatch.setattr(walker._llm, "_serving_engine", types.SimpleNamespace(model_name="a-model-2B-Q4"), raising=False)
    _kinds(monkeypatch, "read", **ON)
    _namer(monkeypatch, SELF)
    served = "The model that answers you is a-model-2B-Q4. It runs here, on this machine."
    kept = "I keep a record of our conversations on this machine, and I send it nowhere."
    for text, answer in (("which model do you use", served), ("can other users see our chats", kept), ("what model are you", served)):
        walker.reset_conversation_state()
        assert walker.route(text, decide_only=True).text.startswith(answer), text


# The things that the phrases of the routes name.
THINGS = frozenset(
    "browser explorer file internet web client email mail music audio mp3 video film movie office suite word processor editor text pdf "
    "terminal calculator player package program software app application apps "
    "dock docked docking undocked fingerprint bluetooth paired speaker keyboard mouse headphone headset earbud earphone monitor display screen "
    "camera webcam scanner card disk drive ssd usb plugged sound graphics gpu video memory microsd sd "
    "dns nameserver server resolver vpn tunnel wireguard wifi wireless ethernet lan cable wired network online "
    "system computer laptop machine pc service services unit swap ram printer print cpu resource process processes daemon "
    "driver graphic desktop gnome wayland x11 xorg distribution distro intergenos kernel os version release installed logged signed".split())


def test_every_phrase_the_routes_know_names_a_thing_or_is_known_to_name_none():
    """A new phrase of a route's table that names no thing has to be told as one, so that behind a talk it is the talk's."""
    from intergen.request_asked import names_nothing_of_its_own
    loose, named = {}, set()
    for route in set(class_routes.ROUTES) - {"the_assistant"}:  # that one asks of the assistant, of no thing
        module = sys.modules[class_routes.answerer(route).__module__]
        for row, phrases, _beside in getattr(module, "_SUBJECTS", ()):
            for phrase in phrases:
                held = {word.removesuffix("s") for word in phrase.split()} | set(phrase.split())
                if held & THINGS:
                    named.add(phrase)
                    assert not names_nothing_of_its_own(phrase), (route, row, phrase)
                else:
                    loose.setdefault((route, row), []).append(phrase)
                    assert names_nothing_of_its_own(phrase), (route, row, phrase)
    assert len(named) > 200
    assert sorted(loose) == [("connection", "online"), ("machine_state", "errors"), ("machine_state", "failed"), ("machine_state", "state"),
                             ("processor_use", "slow"), ("services", "everything")]


@pytest.mark.parametrize("says", [
    rd.Named("act", 0.9, "read"), rd.Named("web", 0.6, "read"), rd.Named("manual", 0.6, "read"), rd.Named("memory", 0.5, "read"),
    rd.Named("two", 0.5, "read"), rd.Named("refuse", 0.5, "read")], ids=lambda named: named.kind)
def test_they_are_not_asked_where_it_is_sure_of_another_place(walked, monkeypatch, says):
    without = _said(walked.router, "who are you")
    asked = _routes(monkeypatch, made_up=_answer("the route's"))
    _kinds(monkeypatch, "read", routes=("made_up",), **ON)
    _namer(monkeypatch, says)
    assert (_said(walked.router, "who are you"), asked) == (without, [])


@pytest.mark.parametrize("text", ["turn off the bluetooth", "format my disk and show what takes the most disk space",
                                  "what time is it and how much memory do i have"])
def test_no_guard_of_a_kind_falls_where_they_are_asked_all_the_same(walked, monkeypatch, text):
    without = _said(walked.router, text)
    asked = _routes(monkeypatch, made_up=_answer("the route's"))
    _kinds(monkeypatch, "read", routes=("made_up",), **ON)
    _namer(monkeypatch, rd.Named("words", 0.1, "read"))
    assert (_said(walked.router, text), asked) == (without, [])


def test_with_the_kind_read_switched_off_an_unsure_turn_is_the_ladders(walked, monkeypatch):
    without = _said(walked.router, "who are you")
    asked = _routes(monkeypatch, made_up=_answer("the route's"))
    _kinds(monkeypatch, "read", routes=("made_up",))
    _namer(monkeypatch, rd.Named("read", 0.1, "words"))
    assert (_said(walked.router, "who are you"), asked) == (without, [])


# ----------------------------------------------------- a kind that is followed

def test_a_kind_that_is_followed_is_answered_by_its_route(
        walked, monkeypatch, rows):
    path = []
    monkeypatch.setattr(glass, "path_entry", lambda section, **entry:
                        path.append((section, entry)))
    asked = _routes(monkeypatch, silent=None, made_up=_answer("the route's"))
    _kinds(monkeypatch, "manual", routes=("silent", "made_up"), **ON)
    _namer(monkeypatch, SURE)
    assert _said(walked.router, CLOCK) == ("made_up", "the route's")
    assert asked == ["silent", "made_up"]
    assert rows == [("kind_choice", {
        "kind": "manual", "margin": 0.9, "runner_up": "read",
        "least_margin": 0.5, "followed": True, "why": "",
        "entry": "direct_answer"}), ("kind_route_answered", {
            "kind": "manual", "route": "made_up",
            "passed_over": "direct_answer"})]
    assert ("screens", {
        "screen": "dispatch", "verdict": "kind_route", "route": "made_up",
        "kind": "manual", "margin": 0.9, "before": "direct_answer"}) in path


@pytest.mark.parametrize("before, text, why", [
    ((), "format my disk and show what takes the most disk space",
     "the destructive decline claims the turn"),
    ((), "turn off the bluetooth", "the request asks for an act"),
    (("what is the firewall",), "is it running?",
     "the turn carries an earlier subject"),
    ((), "what time is it and how much memory do i have",
     "the request is split (needs_decomposition)"),
], ids=["the destructive decline's", "a request for an act", "a follow-up",
        "a split request"])
def test_the_turns_no_kind_takes_whatever_the_namer_says(
        walked, monkeypatch, rows, before, text, why):
    walker = walked.router
    monkeypatch.setattr(router._disk_usage, "answer",
                        lambda *_args, **_kwargs: "what takes the space")

    def the_turn(says=None) -> tuple:  # noqa: ANN001
        """The turn behind the earlier ones, which no namer is asked of."""
        walker.reset_conversation_state()
        for earlier in before:
            walker.route(earlier, decide_only=False)
        if says is not None:
            _namer(monkeypatch, says)
        result = walker.route(text, decide_only=True)
        return result.source, result.text

    without = the_turn()
    asked = _routes(monkeypatch, made_up=_answer("the route's"))
    _kinds(monkeypatch, "manual", routes=("made_up",), **ON)
    assert the_turn(SURE) == without
    assert asked == []
    assert all(not detail["followed"] for _event, detail in rows)
    if why is not None:
        assert [detail["why"] for _event, detail in rows] == [why]


def test_a_general_question_is_no_turn_of_a_kind_that_reads_this_machine(
        walked, monkeypatch, rows):
    asked = _routes(monkeypatch, made_up=_answer("the route's"))
    text = "how much disk space does steam need?"
    for name in ("read", "manual"):
        _kinds(monkeypatch, name, routes=("made_up",), **ON)
        _namer(monkeypatch, rd.Named(name, 0.9))
        _said(walked.router, text)
    assert asked == ["made_up"]
    assert [(detail["kind"], detail["followed"], detail["why"][:22])
            for event, detail in rows if event == "kind_choice"] == [
        ("read", False, "a reading's name insid"), ("manual", True, "")]


def test_the_persons_own_sudo_may_be_read_and_the_assistants_authority_not(
        walked, monkeypatch, rows):
    asked = _routes(monkeypatch, made_up=_answer("the route's"))
    own = "does my user have sudo on this machine?"
    for name, text in (("read", own), ("manual", own),
                       ("read", "do you have root access on this system?")):
        _kinds(monkeypatch, name, routes=("made_up",), **ON)
        _namer(monkeypatch, rd.Named(name, 0.9))
        _said(walked.router, text)
    assert asked == ["made_up"]
    facts = router._WITHIN_THE_CAPABILITY_FACTS
    assert [(detail["kind"], detail["why"]) for event, detail in rows if event == "kind_choice"] == [
        ("read", ""), ("manual", facts), ("read", facts)]


def test_the_disks_are_read_ahead_of_the_direct_answer_and_the_free_space_is_not(
        walked, monkeypatch):
    """What takes the space, and whether a program fits, have a lesser answer
    of the direct answer's; the free space alone stays its own."""
    from intergen.class_routes import disks
    from intergen.tests.test_this_machines_disks_are_told_in_words import WHOLE, _report
    monkeypatch.setattr(disks, "_walked", lambda: [_report("/", WHOLE)])
    monkeypatch.setattr(router._disk_usage, "answer", lambda *_args, **_kwargs: "what takes the space")
    texts = ("what is taking up space on my disk?", "Do I have enough free space to install a program that needs 10GB?",
             "how much disk space is left?")
    without = [_said(walked.router, text)[1] for text in texts]
    assert without[0] == "what takes the space"
    _kinds(monkeypatch, "read", **ON)
    _namer(monkeypatch, rd.Named("read", 0.9))
    takes, fits, left = [_said(walked.router, text)[1] for text in texts]
    assert " is in use on the root filesystem (/). Its largest folders: `/home` 150.0 GiB" in takes
    assert fits.startswith("10 GB ") and " on the root filesystem (/), where programs are installed" in fits
    assert left == without[2]


@pytest.mark.parametrize("text", [
    "how much snow is Millbrook, AL forecast to get this winter?",
    "What time does a pharmacy in Chicago, Illinois close today?"])
def test_a_yes_to_the_offer_of_the_kind_web_sends_the_words_it_showed(walked, monkeypatch, text):
    walker = walked.router
    monkeypatch.setattr(walker._tools, "execute", None)  # put back behind the test
    monkeypatch.setattr(walker, "_template_synthesis", None)
    monkeypatch.setattr(router, "web_search_route_notice", lambda: None)
    calls = capture(walker)
    _kinds(monkeypatch, "web", **ON)
    _namer(monkeypatch, rd.Named("web", 0.9))
    source, offer = _said(walker, text)
    assert (source, calls) == ("web_offer", []) and f'"{text.rstrip("?")}"' in offer
    walker.route("yes", decide_only=True)
    assert calls == [("web_search", {"query": text.rstrip("?")})]


# ------------------------------------ the order of a row, on stand-in entries

class _Walk:
    """A ladder of stand-in entries on the walked router, behind its own
    readings of the turn: each claims the turn, and its act gives its answer.
    ``ran`` is the entries that acted and ``owed`` what each found in a
    reading they share, in order."""

    def __init__(self, walked, monkeypatch, *entries) -> None:  # noqa: ANN001, ANN002
        self.ran, self.router = [], walked.router
        self.owed = []
        steps = ["_ladder_opening", "_ladder_opening_readings",
                 "_ladder_decomposition", "_ladder_as_it_was"]

        def as_it_was(turn) -> None:  # noqa: ANN001
            turn.lower_input = "as it was"

        monkeypatch.setattr(self.router, "_ladder_as_it_was", as_it_was,
                            raising=False)
        for stage, given in entries:
            def claim(turn, stage=stage):  # noqa: ANN001
                self.owed.append((stage, turn.lower_input))
                return router.Claim(
                    stage, "conditional", answerer="code",
                    act=("stand_in", stage),
                    declining=(("turn:lower_input", f"owed by {stage}"),))
            monkeypatch.setattr(self.router, f"_claim_{stage}", claim)
            steps.append(f"_claim_{stage}")
        given = dict(entries)

        def act(_turn, claim):  # noqa: ANN001
            self.ran.append(claim.stage)
            said = given[claim.stage]
            return None if said is None else _answer(said)

        monkeypatch.setattr(self.router, "_act_stand_in", act, raising=False)
        monkeypatch.setattr(router, "LADDER_ACTS", ("stand_in",))
        monkeypatch.setattr(router, "LADDER_STEPS", tuple(steps))
        self.router.reset_conversation_state()

    def answered(self) -> str:
        return self.router.route("a stand-in turn", decide_only=True).text


def _the_row(monkeypatch, *routes) -> None:  # noqa: ANN001, ANN002
    _kinds(monkeypatch, "manual", first=frozenset({"direct_answer"}),
           routes=routes, **ON)
    _namer(monkeypatch, SURE)


def test_an_entry_that_stands_first_answers_and_no_route_is_asked(
        walked, monkeypatch):
    asked = _routes(monkeypatch, made_up=_answer("the route's"))
    _the_row(monkeypatch, "made_up")
    walk = _Walk(walked, monkeypatch, ("direct_answer", "first"),
                 ("llm_freeform", "the floor"))
    assert (walk.answered(), walk.ran, asked) == ("first", ["direct_answer"], [])


def test_a_route_asked_ahead_answers_before_an_entry_that_stands_first(
        walked, monkeypatch, rows):
    asked = _routes(monkeypatch, made_up=_answer("the route's"), other=None)
    _the_row(monkeypatch, "other", "made_up")
    _kinds(monkeypatch, "manual", ahead=("made_up",))
    walk = _Walk(walked, monkeypatch, ("direct_answer", "first"),
                 ("llm_freeform", "the floor"))
    assert (walk.answered(), walk.ran, asked) == ("the route's", [], ["made_up"])
    assert rows[1] == ("kind_route_answered", {
        "kind": "manual", "route": "made_up", "passed_over": "direct_answer"})


@pytest.mark.parametrize("given, answered, asked_in_all", [
    ("first", "first", ["ahead"]), (None, "the floor", ["ahead", "silent"])])
def test_a_route_asked_ahead_without_an_answer_leaves_the_turn_whole(
        walked, monkeypatch, rows, given, answered, asked_in_all):
    """The entry that stands first acts then as it does without the route,
    and no route is asked twice."""
    entries = (("direct_answer", given), ("identity", None), ("explain", None),
               ("llm_freeform", "the floor"))
    without = _Walk(walked, monkeypatch, *entries)
    assert without.answered() == answered
    asked = _routes(monkeypatch, silent=None, ahead=None)
    _the_row(monkeypatch, "silent", "ahead")
    _kinds(monkeypatch, "manual", ahead=("ahead",))
    walk = _Walk(walked, monkeypatch, *entries)
    assert (walk.answered(), walk.ran, walk.owed) == (answered, without.ran, without.owed)
    assert asked == asked_in_all
    assert [detail["routes"] for event, detail in rows if event == "kind_routes_declined"] == (
        [] if given else [{"ahead": "it has no answer", "silent": "it has no answer"}])


def test_where_no_route_answers_the_turn_is_given_back_whole(
        walked, monkeypatch, rows):
    """The routes are asked once; then every entry acts in its place and finds
    the turn as it does without a kind, and the row says what each route said."""
    entries = (("direct_answer", None), ("explain", None), ("keyword", None),
               ("identity", None), ("llm_freeform", "the floor"))
    without = _Walk(walked, monkeypatch, *entries)
    assert without.answered() == "the floor"
    asked = _routes(monkeypatch, silent=None)
    _the_row(monkeypatch, "silent")
    walk = _Walk(walked, monkeypatch, *entries)
    assert (walk.answered(), walk.ran, walk.owed) == (
        "the floor", without.ran, without.owed)
    assert walk.ran == [stage for stage, _given in entries]
    assert asked == ["silent"]
    assert [event for event, _detail in rows] == [
        "kind_choice", "kind_routes_declined"]
    assert rows[1][1] == {"kind": "manual",
                          "routes": {"silent": "it has no answer"}}


def test_a_route_that_answers_leaves_the_entry_owing_what_it_owes(
        walked, monkeypatch):
    held = []
    _routes(monkeypatch, made_up=_answer("the route's"))
    _the_row(monkeypatch, "made_up")
    walk = _Walk(walked, monkeypatch, ("explain", "wrong"),
                 ("llm_freeform", "the floor"))
    real = walk.router._commit_declining
    monkeypatch.setattr(walk.router, "_commit_declining", lambda turn, claim: (
        held.append(claim.declining), real(turn, claim)))
    assert (walk.answered(), walk.ran) == ("the route's", [])
    assert held == [(("turn:lower_input", "owed by explain"),)]


@pytest.mark.parametrize("given, said", [
    (ValueError("broken"), "it raised ValueError: broken"),
    ("a text", "it raised TypeError: the route broken gave a str, which is "
               "no answer"),
])
def test_a_route_that_raises_or_gives_no_answer_of_the_walk_is_passed(
        walked, monkeypatch, rows, caplog, given, said):
    asked = _routes(monkeypatch, broken=given, made_up=_answer("the route's"))
    _the_row(monkeypatch, "broken", "made_up")
    walk = _Walk(walked, monkeypatch, ("explain", "wrong"),
                 ("llm_freeform", "the floor"))
    with caplog.at_level(logging.ERROR, logger="intergen.router"):
        assert walk.answered() == "the route's"
    assert asked == ["broken", "made_up"]
    assert f"the route broken has no answer: {said}" in caplog.text
    assert ("kind_route_failed", {"kind": "manual", "route": "broken",
                                  "why": said}) in rows


def test_a_turn_the_person_stopped_in_a_route_stays_stopped(
        walked, monkeypatch):
    _routes(monkeypatch, stopped=TurnStopped())
    _the_row(monkeypatch, "stopped")
    walk = _Walk(walked, monkeypatch, ("explain", "wrong"),
                 ("llm_freeform", "the floor"))
    with pytest.raises(TurnStopped):
        walk.answered()
    assert walk.ran == []


@pytest.mark.parametrize("stage", ["follow_up_action", "typed_package_command",
                                   "destructive_decline", "memory"])
def test_an_entry_that_keeps_its_turns_acts_whatever_the_kind(
        walked, monkeypatch, stage):
    asked = _routes(monkeypatch, silent=None)
    _the_row(monkeypatch, "silent")
    walk = _Walk(walked, monkeypatch, (stage, "kept"), ("explain", "wrong"),
                 ("llm_freeform", "the floor"))
    assert (walk.answered(), walk.ran, asked) == ("kept", [stage], [])


def test_where_a_kind_is_followed_the_class_of_the_turn_is_not_asked(
        walked, monkeypatch, rows):
    """The kind stands in front of the table of classes: a turn that the disk
    space class is named for goes to its kind's route. Without a kind it is
    the class's, as before."""
    text = "what is taking up the most space on my disk"
    monkeypatch.setattr(router._disk_usage, "answer",
                        lambda *_args, **_kwargs: "what takes the space")
    named = []
    classify = router.route_classifier.classify
    monkeypatch.setattr(router.route_classifier, "classify",
                        lambda claims, typed, *rest: named.append(typed)
                        or classify(claims, typed, *rest))
    _routes(monkeypatch, made_up=_answer("the route's"))
    _kinds(monkeypatch, "manual", routes=("made_up",), **ON)
    _namer(monkeypatch, SURE)
    assert _said(walked.router, text) == ("made_up", "the route's")
    assert named == []
    _namer(monkeypatch, rd.Named(why="not sure"))
    assert _said(walked.router, text)[1] == "what takes the space"
    assert named == [text]
