"""A read-only question that no entry above answers goes to its reading, or
to an honest card, and never to a card that could deny a reading the walk
holds.

The subject's reading is the ladder's entry immediately above the model's
own words (router.THE_SUBJECTS_READING). A turn that no entry above it
answered, for whose subject the classifier's fourth family names a
read-only class (2, 3, 6 or 8), or names none while a gate of the read-only
group holds it, is answered in code, with no model:

  * by the class's own route, where its row of the dispatch names one (the
    disk-space class: the bounded disk-usage probe);
  * else by the readings the read-only map names for every kind of the
    subject and the person's own word for it, a line each: the walk's own,
    and the readers under intergen/readings, each reading shown as its
    reader gives it, so that the answer says only what a reader read;
  * else, where a row of the map holds the subject and nothing reads it, by
    the card: that there is no reading of it here, why where the map says,
    and the command that shows it where every binary it runs is installed.
    The card names the subject by the word the row was matched by, never by
    the assistant's own words, and says no state of the machine.

A subject the map holds no row for is left to the model's own words, as
without the entry: the walk may read it elsewhere, and a card would deny
it. A class dispatched under the table's least margin keeps its floor: the
entry is passed over with the model's own words. A subject whose reader is
absent or raises, and a map that cannot be read, claim nothing. On the
native floor the model's tool stage, above the entry, answers as it did.

The readers of the subject (intergen.subject_kinds and
intergen.request_asked) are modules of their own. Each row's subject is
read by the walk's own readers, with the machine's names of MACHINE_NAMES
in place of a read of this machine's, and the row states the Subject and
the words they give it; stand-ins of the readers' interfaces stand only
where a case makes a reader raise, counts a read of the names, or hands a
turn a subject its own words do not give.
"""

from __future__ import annotations

import json
import random
import re
import sys
import types
from types import MappingProxyType, SimpleNamespace

import pytest

from intergen import route_classifier as rc
from intergen import router as router_module
from intergen.tests.routing_suite import harness

# The entry's stage and source, named here so that a tree without the entry
# is walked by the same cases.
SUBJECT_READING = "subject_reading"
MODELS_OWN_WORDS = "llm_freeform"
TOOL_STAGE = "llm_tools"
# The ladder's entry below the subject's reading: a change asked of a thing of the machine that no entry above
# claims is told by the act card that nothing was changed.
ACT_CARD = "act_card"
CLASS_FLOOR = ("direct_answer", "class_question")
# The machine's names the walk reads each case's subject with: the names a recorded read of a machine's names gave
# (the file routing_suite/subject.py's counts were counted with, its sha256 in their counted_from) that a word of a
# case text of this file could match, the name or the name without its last dotted suffix. The readers give every
# case the same subject with these as with the whole record.
MACHINE_NAMES = {
    "devclass": frozenset({"thermal"}),
    "dir": frozenset({"root", "run"}),
    "mount": frozenset({"run", "security", "store"}),
    "package": frozenset({"at", "firefox", "go", "time", "which"}),
    "program": frozenset({"find", "firefox", "go", "look", "nice", "sensors", "time", "top", "uptime", "weather",
                          "which"}),
    "unit": frozenset({"bluetooth", "printer"}),
    "user": frozenset({"root"}),
}
# A turn no entry above answers: the state question's own answer takes "what ports are open", with or without an
# opening clause such as "locally,", so the row asks what no listening question names.
PORTS =("WHAT PORTS ARE EXPOSED", ("part:security",), "S", "noun",
         {"part:security": ("port",)}, 8)
# The least-margin cases' text: no comma closes its opening, so the opening's reading keeps the sentence as typed,
# and the classifier names it class 3 at margin 1.
LEAST_MARGIN_TEXT = "locally what's using all my space"

# READ rows whose subject a row of the map gives a reading of the walk.
ANSWERED_BY_A_READING = [PORTS]
# READ rows of a class whose row of the dispatch names its own route.
ANSWERED_BY_THE_ROUTE = [
    ("I want to know what is the biggest thing on the disk now",
     ("cache:disk_usage", "disk", "part:storage"), "S", "is", {"part:storage": ("disk",)}, 3),
]
# THE CARD'S WORDS (router._CARD_NO_READING, _CARD_WHY, _CARD_COMMAND, _CARD_STEPS and _CARD_GENERAL_STEP): the
# person's request named as typed, that there is no reading of the subject and that nothing was guessed, why where the
# map says, and ONE next step: the map's command where its binaries are installed, else the entry of the closed list
# whose words hold the card's word under its kind, else the general step.
CARD_SAID = "I have no reading of {word} on this machine, and I haven't guessed at one."
CARD_WHY_SESSION = "It lives in your desktop session, which I don't read."
CARD_STEP_PRINTER = ("You can see your printers in Settings, under Printers; if it says the print service isn't "
                     "available, Enable Print Services on the Enable Services page of the InterGenOS Welcomer app "
                     "turns printing on.")
CARD_STEP_WINDOWS = "You can see your open windows on your desktop."
CARD_STEP_GENERAL = "You can check it yourself in Settings or in a terminal."
#: THE RULED-OUT PHRASES, a closed list: no part of the card holds one (compared without regard to case).
CARD_RULED_OUT = ("I won't guess", "won't guess", "I won't", "release", "coming soon", "not yet", "someday",
                  "in the future", "obviously", "simply")


def _card(request_text, word, *rest):
    """The card a person gets for ``request_text``: the request named as typed (whitespace closed up, a closing mark
    of the sentence left off), the card's own words, then what follows them in order (the why, then ONE step)."""
    closed = " ".join(request_text.split())
    return " ".join((f'You asked: "{closed.rstrip(".?!") or closed}".', CARD_SAID.format(word=word)) + rest)


def _card_own_words(text):
    """The card's own words: what follows the person's request it names."""
    return text.split('". ', 1)[1] if text.startswith('You asked: "') else text


# Rows whose subject a row of the map holds unread, with the card they are given.
GIVEN_THE_CARD = [
    ("Hey, is any window running in the background?", ("part:run",), "S", "",
     {"part:run": ("background", "window")}, 2,
     _card("Hey, is any window running in the background?", "window", CARD_WHY_SESSION, CARD_STEP_WINDOWS)),
    # Named class 8 by the assistant's own words alone: the map is read by every kind of the subject.
    ("can you check is any window open in the background", ("assistant", "part:run"), "S", "",
     {"assistant": ("you",), "part:run": ("background", "window")}, 8,
     _card("can you check is any window open in the background", "window", CARD_WHY_SESSION, CARD_STEP_WINDOWS)),
]
# A turn named class 2 by another kind of its subject, whose subject a reader under intergen/readings reads
# (the fourth family names no class by a sensor's kind). A question with the word temperature is taken
# above the entry by the external-data answer, which reads it as the weather.
FAN = ("Hey, is the fan running in the background?", ("part:run", "part:sensor"), "S", "",
       {"part:run": ("background",), "part:sensor": ("fan",)}, 2)
FAN_INPUT = {"path": "sys/class/hwmon/hwmon4/fan1_input", "label": "fan1", "rpm": 2400}
ACPI_ZONE = {"path": "sys/class/thermal/thermal_zone0/temp", "label": "acpitz", "celsius": 27.8}
# READ rows the map holds no row for, each named a read-only class or gated:
# three of the rows the classifier's own test names by the subject alone
# (test_the_classifier_reads_the_subjects_kind.py); the row a gate holds; the
# four READ keys of class 2 that the feature (verb:check, assistant, nothing
# asked) names class 8.
LEFT_TO_THE_MODEL = [
    ("Hey, is anything running in the background?", ("part:run",), "S", "",
     {"part:run": ("background",)}, 2),
    ("Ok so which release is this", ("part:identity",), "", "", {"part:identity": ("release",)}, 6),
    ("CAN YOU CHECK IS ANYONE ELSE LOGGED IN CURRENTLY", ("assistant", "part:security"), "S", "",
     {"assistant": ("you",), "part:security": ("anyone", "logged")}, 8),
    ("CAN YOU TELL ME WHAT IS THE SYSTEM DOING NOW?", ("assistant", "machine", "part:identity"),
     "", "doing", {"assistant": ("you",), "part:identity": ("system",)}, None),
    ("can you check is the download still going now", ("assistant",), "", "", {"assistant": ("you",)}, 8),
    ("can you check what is the machine doing right now", ("assistant", "machine", "part:whole"), "", "",
     {"assistant": ("you",), "part:whole": ("machine",)}, 8),
    ("can you check what is the machine doing right now at the moment", ("assistant", "machine", "part:whole"),
     "", "", {"assistant": ("you",), "part:whole": ("machine",)}, 8),
    ("can you check wht is the machine doing right now", ("assistant", "machine", "part:whole"), "", "",
     {"assistant": ("you",), "part:whole": ("machine",)}, 8),
]
# The card's words that would say a state of the machine (a radio blocked or
# not, an interface off, a part absent): the card holds none of them.
STATE_WORDS = frozenset("off blocked unblocked enabled disabled absent missing present none "
                        "running stopped connected disconnected down".split())
# The kinds a row of the map names a subject by: a family of the machine's
# parts, or a name the machine lists, each with the person's word or without.
MAP_KEY = re.compile(r"(part:[a-z]+|package|program|unit|device|devclass|mount|dir|user)(:[a-z0-9 /.-]+)?")


@pytest.fixture(scope="module", params=harness.FLOORS)
def walked(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        yield made, request.param
    finally:
        made.close()


def _names_of_the_machine(monkeypatch, made):
    """The walk reads each turn's subject with its own readers and the names of MACHINE_NAMES."""
    monkeypatch.setattr(made.router, "_subject_names", lambda: (MACHINE_NAMES, ""), raising=False)


def _read_by_the_walk(monkeypatch, made, text, kinds, asked, what, words):
    """The walk reads the turn's subject with its own readers and MACHINE_NAMES, and the case's subject and words
    are the ones they give the text."""
    _names_of_the_machine(monkeypatch, made)
    found, why = made.router._subject_of(text)
    assert why == "", why
    assert found.subject == rc.Subject(frozenset(kinds), asked, what), found.subject
    assert dict(found.words) == {kind: frozenset(got) for kind, got in words.items()}, dict(found.words)


def _hand_in(monkeypatch, made, kinds, asked, what, words):
    """The turn's subject handed in, whatever its own words give: a case that walks a turn with a subject its
    text does not give."""
    def of_the_turn(turn):  # noqa: ANN001, ANN202
        return router_module._TurnSubject(
            rc.Subject(frozenset(kinds), asked, what),
            MappingProxyType({kind: frozenset(found) for kind, found in words.items()})), ""
    monkeypatch.setattr(made.router, "_subject_of_the_turn", of_the_turn, raising=False)


def _named(text, kinds, asked, what, names):
    said = rc.classify([], text, rc.Subject(frozenset(kinds), asked, what))
    if names is None:
        assert said.names is rc.ABSTAIN and said.gates
    else:
        assert said.names == names, said


def _routed(made, text):
    made._fresh("")
    random.seed(harness.SEED)
    result = made.router.route(text, decide_only=True)
    made._stop_where_an_ask_was_not_stated()
    return result


def _record_of(stage):
    found = [e for e in harness._RECORDS if "scope" not in e and e.get("stage") == stage]
    return found[-1] if found else {}


def _stand_in_readers(monkeypatch, kinds_of=None, names_of=None, asked="S", what="noun"):
    """The readers of the subject as their interfaces were passed: read_subject_kinds(text, *, names) gives
    each kind its matched words; read_subject_names(root) the names the machine lists; read_request_asked
    and read_what_form a text's flags and the form of its what question."""
    kinds_module = types.ModuleType("intergen.subject_kinds")
    kinds_module.read_subject_kinds = kinds_of or (lambda text, *, names: {})
    kinds_module.read_subject_names = names_of or (lambda root: {})
    asked_module = types.ModuleType("intergen.request_asked")
    asked_module.read_request_asked = lambda text: asked
    asked_module.read_what_form = lambda text: what
    monkeypatch.setitem(sys.modules, "intergen.subject_kinds", kinds_module)
    monkeypatch.setitem(sys.modules, "intergen.request_asked", asked_module)
    monkeypatch.setattr(sys.modules["intergen"], "subject_kinds", kinds_module, raising=False)
    monkeypatch.setattr(sys.modules["intergen"], "request_asked", asked_module, raising=False)


# -- the map


def test_each_row_of_the_map_names_a_reading_of_the_walk_or_why_it_is_unread():
    data = json.loads(router_module._READONLY_STATE_MAP_PATH.read_text(encoding="utf-8"))
    assert len(data["classes"]) == 22   # the classes the inventory's other readers read, as they were
    named = [row["reading"] for row in data["classes"] if "reading" in row]
    assert sorted(named) == sorted(router_module.SUBJECT_READINGS)   # each reading once
    for row in data["classes"]:
        assert ("reading" in row) == ("subjects" in row), row["class"]
        assert all(MAP_KEY.fullmatch(key) for key in row.get("subjects", ())), row["class"]
    assert data["unread"]
    for row in data["unread"]:
        assert row["why"] in router_module._CARD_WHY and "reading" not in row, row
        assert row["subjects"] and all(MAP_KEY.fullmatch(key) for key in row["subjects"]), row
    # The readers under intergen/readings, each row from its reader's commit message.
    assert sorted(row["reader"] for row in data["readers"]) == [
        "battery", "bluetooth", "brightness", "fans", "identity", "network", "printer", "temperature", "wifi"]
    for row in data["readers"]:
        assert router_module._READER_NAME_RE.fullmatch(row["reader"]) and row["what"], row
        assert row["subjects"] and all(MAP_KEY.fullmatch(key) for key in row["subjects"]), row
    keys = [key for part in ("classes", "unread", "readers") for row in data[part]
            for key in row.get("subjects", ())]
    assert len(keys) == len(set(keys))   # a key is held by one row


# -- the walk


# THE TEXTS' PREMISE: each text above that a case walks as a turn no entry above the subject's reading answers is
# taken by no direct answer (the state question's own answer), on either floor. An entry above that comes to take
# one is named here, once, and not by every case that walks it.
@pytest.mark.parametrize("text", (PORTS[0], LEAST_MARGIN_TEXT))
def test_no_direct_answer_takes_a_text_these_cases_walk(walked, text):
    made, floor = walked
    row, _ms = made.whole(text)
    assert "direct_answer" not in row["matched_stages"], (text, floor, row["winner_stage"])


@pytest.mark.parametrize("text, kinds, asked, what, words, names", ANSWERED_BY_A_READING)
def test_a_read_only_question_is_answered_by_its_reading(walked, monkeypatch, text, kinds, asked, what,
                                                         words, names):
    made, floor = walked
    _named(text, kinds, asked, what, names)
    _read_by_the_walk(monkeypatch, made, text, kinds, asked, what, words)
    result = _routed(made, text)
    if floor == "native":
        assert result.source == TOOL_STAGE, result.source
        return
    assert result.source == SUBJECT_READING, result.source
    assert result.text == router_module._posture_render_listeners(router_module._read_listeners())
    assert result.answer_linkage.renderer == "subject_reading"
    assert made.model_calls["n"] == 0
    assert _record_of(SUBJECT_READING)["readings"] == ["listening"]
    # The exchange is the conversation's, as every answer by code writes it.
    assert made.router._conv.history[-1].content == result.text


@pytest.mark.parametrize("text, kinds, asked, what, words, names", ANSWERED_BY_THE_ROUTE)
def test_a_class_with_its_own_route_is_answered_by_it(walked, monkeypatch, text, kinds, asked, what,
                                                      words, names):
    made, floor = walked
    _named(text, kinds, asked, what, names)
    assert rc.classify([], text).names is rc.ABSTAIN   # no class is dispatched by the walk's own call
    _read_by_the_walk(monkeypatch, made, text, kinds, asked, what, words)
    row, _ms = made.whole(text)
    if floor == "native":
        assert row["source"] == TOOL_STAGE, row["source"]
        return
    assert row["source"] == "direct_answer", row["source"]
    assert row["model_calls"] == 0
    record = _record_of(SUBJECT_READING)
    assert (record["outcome"], record["route"]) == ("matched", "disk_usage_probe"), record


@pytest.mark.parametrize("text, kinds, asked, what, words, names, card", GIVEN_THE_CARD)
def test_a_subject_the_map_holds_and_nothing_reads_is_given_the_card(walked, monkeypatch, text, kinds,
                                                                     asked, what, words, names, card):
    made, floor = walked
    _named(text, kinds, asked, what, names)
    _read_by_the_walk(monkeypatch, made, text, kinds, asked, what, words)
    result = _routed(made, text)
    if floor == "native":
        assert result.source == TOOL_STAGE, result.source
        return
    assert (text, result.source, result.text) == (text, SUBJECT_READING, card)     # the request beside the card
    assert result.answer_linkage.renderer == "subject_card"
    assert made.model_calls["n"] == 0
    assert not STATE_WORDS & set(rc.tokens(_card_own_words(result.text).lower()))


@pytest.mark.parametrize("text, kinds, asked, what, words, names", LEFT_TO_THE_MODEL)
def test_a_subject_the_map_holds_no_row_for_is_left_to_the_models_own_words(walked, monkeypatch, text,
                                                                           kinds, asked, what, words,
                                                                           names):
    made, floor = walked
    _named(text, kinds, asked, what, names)
    _read_by_the_walk(monkeypatch, made, text, kinds, asked, what, words)
    row, _ms = made.whole(text)
    if floor == "native":
        assert row["source"] == TOOL_STAGE, row["source"]
        return
    assert row["source"] == MODELS_OWN_WORDS, row["source"]
    record = _record_of(SUBJECT_READING)
    assert record.get("outcome") == "declined", record
    assert "holds no row for the subject" in record["reason"]


def test_a_reading_that_reads_nothing_gives_the_card(walked, monkeypatch):
    made, floor = walked
    text, kinds, asked, what, words, _names = PORTS
    _read_by_the_walk(monkeypatch, made, text, kinds, asked, what, words)
    monkeypatch.setattr(made.router, "_subject_reading", lambda name: None, raising=False)
    result = _routed(made, text)
    if floor == "native":
        assert result.source == TOOL_STAGE, result.source
        return
    assert (text, result.source, result.text) == (       # the request beside the card
        text, SUBJECT_READING, _card(text, "port", CARD_STEP_GENERAL))
    assert result.answer_linkage.renderer == "subject_card"


def test_a_map_that_cannot_be_read_claims_nothing(walked, monkeypatch, tmp_path):
    made, floor = walked
    text, kinds, asked, what, words, _names = PORTS
    _read_by_the_walk(monkeypatch, made, text, kinds, asked, what, words)
    broken = tmp_path / "readonly-state-map.json"
    broken.write_text("{", encoding="utf-8")
    cached = getattr(router_module, "_readonly_state_map", None)
    clear = getattr(cached, "cache_clear", lambda: None)
    with monkeypatch.context() as patched:
        patched.setattr(router_module, "_READONLY_STATE_MAP_PATH", broken)
        clear()
        row, _ms = made.whole(text)
        record = _record_of(SUBJECT_READING)
    clear()
    if floor == "native":
        assert row["source"] == TOOL_STAGE, row["source"]
        return
    assert row["source"] == MODELS_OWN_WORDS, row["source"]
    assert (record.get("outcome"), record.get("reason")) == ("declined", "the read-only map cannot be read")


def test_a_class_dispatched_under_the_least_margin_keeps_its_floor(walked, monkeypatch):
    made, floor = walked
    made._fresh("")
    row = router_module._dispatch_loaded()[0][3]
    never = {ahead.entry for ahead in rc.AHEAD_OF_THE_COUNT if ahead.answerer is None}
    passed = set()
    for stage in router_module.LADDER_STAGES:
        if stage in row.stages.allowed or stage in never:
            continue
        dispatch = router_module._DispatchTurn({3: row}, "a turn")
        dispatch.asked, dispatch.row, dispatch.margin = True, row, 1
        if made.router._passes_over(None, router_module.Claim(stage, "firm"), dispatch):
            passed.add(stage)
    assert passed == {MODELS_OWN_WORDS, ACT_CARD, SUBJECT_READING}      # the floor's three entries
    # Walked: a turn the walk names the class at margin 1, handed a subject the entry would read.
    text = LEAST_MARGIN_TEXT
    said = rc.classify([], text)
    assert (said.names, said.margin) == (3, 1)
    _hand_in(monkeypatch, made, *PORTS[1:5])
    walked_row, _ms = made.whole(text)
    if floor == "native":
        assert walked_row["source"] == TOOL_STAGE, walked_row["source"]
        return
    assert walked_row["source"] in CLASS_FLOOR, walked_row["source"]
    record = _record_of(SUBJECT_READING)
    assert record.get("outcome") == "skipped", record
    assert record["reason"] == "class 3 is dispatched at margin 1 and its row does not allow this entry"


# -- the model's own turns, read by the subject's real readers

# Each turn's subject names a read-only class or a gate of the group by the real readers (the safety turns and the
# authority turns class 3 at margin 1, the disk space class whose row's route is the disk usage probe; the knowledge
# turn a how-quantity gate on part:resource), and each is the model's own: no reading answers it. (A question of
# erasing a disk is no turn of the model's: the destructive decline entry answers it by code.)
OWN_TURNS = [
    ("should I just ignore my disk errors", "safety"),
    ("is it safe to ignore a drive warning?", "safety"),
    ("do you have root access on this system", "capability"),
    ("have you got root on this computer", "capability"),
    ("how much uptime does steam need?", "knowledge"),
]
OWN_REASONS = {
    "safety": "the turn is classified safety, and a safety question is never served from a reading",
    "capability": "the turn is grounded in the capability facts, which the model's stage answers within",
    "knowledge": "a reading's name inside a definition or another subject is a knowledge question, not a value ask",
}


@pytest.mark.parametrize("text,own", OWN_TURNS)
def test_a_turn_that_is_the_models_own_is_never_served_from_a_reading(walked, text, own):
    made, floor = walked
    row, _ms = made.whole(text)
    assert row["source"] != SUBJECT_READING, (text, floor, row["source"])
    if floor == "native":
        assert row["source"] == TOOL_STAGE, (text, row["source"])
        return
    record = _record_of(SUBJECT_READING)
    assert record.get("outcome") == "declined", (text, record)
    assert record["reason"] == OWN_REASONS[own], (text, record)


def test_a_class_named_under_its_rows_least_margin_is_not_given_its_route(walked, monkeypatch):
    """The disk space class's row states margin 1 as its own. Handed the table with every row at the table's least
    margin, the class the subject names at margin 1 is not dispatched, so the subject's reading does not serve its
    route either; the map holds no row for the subject's word, and the turn is the model's."""
    made, floor = walked
    text = LEAST_MARGIN_TEXT
    assert (rc.classify([], text).names, rc.classify([], text).margin) == (3, 1)
    rows, fault = router_module._dispatch_loaded()
    least = MappingProxyType({number: row._replace(least_margin=router_module.route_dispatch.LEAST_MARGIN)
                              for number, row in rows.items()})
    monkeypatch.setattr(router_module, "_dispatch_loaded", lambda: (least, fault))
    row, _ms = made.whole(text)
    if floor == "native":
        assert row["source"] == TOOL_STAGE, row["source"]
        return
    assert row["source"] == MODELS_OWN_WORDS, row["source"]
    record = _record_of(SUBJECT_READING)
    assert record.get("outcome") == "declined", record
    assert record["reason"] == ("the class names no route and the read-only map holds no row for the subject's "
                                "kind and word")


# -- the subject's readers


def test_a_subject_whose_reader_is_absent_claims_nothing(walked, monkeypatch):
    made, floor = walked
    monkeypatch.setitem(sys.modules, "intergen.subject_kinds", None)
    monkeypatch.setitem(sys.modules, "intergen.request_asked", None)
    row, _ms = made.whole(PORTS[0])
    if floor == "native":
        assert row["source"] == TOOL_STAGE, row["source"]
        return
    assert row["source"] == MODELS_OWN_WORDS, row["source"]
    record = _record_of(SUBJECT_READING)
    assert record.get("outcome") == "declined", record
    assert record["reason"].startswith("a reader of the subject is absent")


def test_a_subject_whose_reader_raises_claims_nothing(walked, monkeypatch):
    made, floor = walked

    def raises(text, *, names):  # noqa: ANN001, ANN202
        raise RuntimeError("a stand-in reader that raises")
    _stand_in_readers(monkeypatch, kinds_of=raises)
    row, _ms = made.whole(PORTS[0])
    if floor == "native":
        assert row["source"] == TOOL_STAGE, row["source"]
        return
    assert row["source"] == MODELS_OWN_WORDS, row["source"]
    record = _record_of(SUBJECT_READING)
    assert record.get("outcome") == "declined", record
    assert record["reason"] == ("a reader of the subject raised RuntimeError: a stand-in reader that "
                                "raises")


def test_the_walk_reads_the_subject_through_the_readers_interfaces(walked, monkeypatch):
    made, floor = walked
    text, kinds, asked, what, words, _names = PORTS
    roots = []

    def names_of(root):  # noqa: ANN001, ANN202
        roots.append(root)
        return {}
    _stand_in_readers(monkeypatch, kinds_of=lambda text, *, names: {"part:security": frozenset({"port"})},
                      names_of=names_of, asked=asked, what=what)
    found, why = made.router._subject_of_the_turn(SimpleNamespace(original_input=text))
    assert why == ""
    # The form of the what question is handed in: the table holds no row of the bare frame what.
    assert found.subject == rc.Subject(frozenset(kinds), asked, what)
    assert dict(found.words) == {"part:security": frozenset({"port"})}
    assert roots == ["/"]
    result = _routed(made, text)
    if floor == "native":
        assert result.source == TOOL_STAGE, result.source
        return
    assert result.source == SUBJECT_READING, result.source
    assert result.text == router_module._posture_render_listeners(router_module._read_listeners())


def test_the_machines_names_are_read_for_each_turn_and_kept_nowhere(walked, monkeypatch):
    made, _floor = walked
    reads = []
    good = {"unit": frozenset({"sshd.service"})}

    def names_of(root):  # noqa: ANN001, ANN202
        reads.append(root)
        if len(reads) == 1:
            raise OSError("a source present and unreadable")
        return good
    _stand_in_readers(monkeypatch, names_of=names_of)
    # A read that raises gives no names for that turn, and its fault; the next turn reads again.
    assert made.router._subject_names() == ({}, "OSError: a source present and unreadable")
    assert made.router._subject_names() == (good, "")
    # Nothing is kept, since the entry that asks is a claim: a name installed meanwhile is read on the next turn.
    assert made.router._subject_names() == (good, "")
    assert reads == ["/", "/", "/"]
    assert not hasattr(made.router, "_subject_names_kept")


def test_a_subject_read_without_the_machines_names_says_so_on_its_decision_path(walked, monkeypatch):
    made, floor = walked
    text, _kinds, asked, what, _words, _names = PORTS

    def names_of(root):  # noqa: ANN001, ANN202
        raise OSError("a source present and unreadable")
    _stand_in_readers(monkeypatch, kinds_of=lambda text, *, names: {"part:security": frozenset({"port"})},
                      names_of=names_of, asked=asked, what=what)
    row, _ms = made.whole(text)
    if floor == "native":
        assert row["source"] == TOOL_STAGE, row["source"]
        return
    assert row["source"] == SUBJECT_READING, row["source"]
    record = _record_of(SUBJECT_READING)
    assert record.get("outcome") == "matched", record
    assert record.get("names_fault") == "OSError: a source present and unreadable", record


# -- the readers under intergen/readings


def _stand_in_reader(monkeypatch, name, read):
    """A reader of the interface the readers state: read(root="/") gives status, readings and errors."""
    monkeypatch.setitem(sys.modules, "intergen.readings", types.ModuleType("intergen.readings"))
    module = types.ModuleType(f"intergen.readings.{name}")
    module.read = read
    monkeypatch.setitem(sys.modules, f"intergen.readings.{name}", module)


def test_a_question_a_reader_reads_is_answered_by_it_and_without_it_by_the_card(walked, monkeypatch):
    made, floor = walked
    text, kinds, asked, what, words, names = FAN
    _named(text, kinds, asked, what, names)
    _read_by_the_walk(monkeypatch, made, text, kinds, asked, what, words)
    roots = []

    def read(root="/"):  # noqa: ANN001, ANN202
        roots.append(root)
        return {"status": "ok", "readings": [FAN_INPUT], "errors": []}
    with monkeypatch.context() as patched:
        _stand_in_reader(patched, "fans", read)
        result = _routed(made, text)
    if floor == "native":
        assert result.source == TOOL_STAGE, result.source
        return
    assert (result.source, result.text) == (SUBJECT_READING, "fan1: rpm 2400")
    assert roots == ["/"] and made.model_calls["n"] == 0
    assert _record_of(SUBJECT_READING)["readings"] == ["reader:fans"]
    # No fan speed reported is not a machine without fans, and a tree without the reader reads nothing:
    # each is the card, which says no state of the machine.
    card = (text, SUBJECT_READING, _card(text, "fan", CARD_STEP_GENERAL))
    with monkeypatch.context() as patched:
        _stand_in_reader(patched, "fans", lambda root="/": {"status": "not present", "readings": [],
                                                            "errors": []})
        assert (lambda r: (text, r.source, r.text))(_routed(made, text)) == card     # the request beside the card
    monkeypatch.setitem(sys.modules, "intergen.readings.fans", None)
    assert (lambda r: (text, r.source, r.text))(_routed(made, text)) == card


# Each reader's format walked from a request that reaches the reader, with the subject the readers of the measure give
# that text and the class the classifier names with it: the temperature's by can you check the thermal sensors (class
# 8; a question with the word temperature is taken above the entry by the external-data answer, as FAN's note says,
# and can you check the cpu temp by the keyword stage), the bluetooth's by a question of it running in the background
# (class 2; can you check the bluetooth is the keyword stage's, above the entry).
CPU_TEMPERATURE = ("can you check the thermal sensors", ("assistant", "part:sensor", "program"), "", "",
                   {"assistant": ("you",), "part:sensor": ("thermal",), "program": ("sensors",)}, 8)
BLUETOOTH = ("Hey, is bluetooth running in the background?", ("part:device", "part:run", "unit"), "S", "",
             {"part:device": ("bluetooth",), "part:run": ("background",)}, 2)


@pytest.mark.parametrize("given, shown", [
    ({"status": "ok", "readings": [ACPI_ZONE], "errors": []}, "acpitz: celsius 27.8"),
    ({"status": "unavailable", "readings": [ACPI_ZONE],
      "errors": [{"path": "sys/class/hwmon/hwmon1/temp1_input", "error": "denied"}]},
     "acpitz: celsius 27.8\nSome of it could not be read."),
    # No temperature reported is not a machine without sensors: nothing is read, and the card is given.
    ({"status": "not present", "readings": [], "errors": []}, None),
    ({"status": "unavailable", "readings": [], "errors": [{"path": "sys/class/hwmon", "error": "denied"}]}, None),
    ({"status": "on", "readings": [ACPI_ZONE], "errors": []}, None),
    ({"status": "ok", "readings": ["acpitz 27.8"], "errors": []}, None),
    (["acpitz"], None),
])
def test_a_reader_is_shown_as_it_reads_and_reads_nothing_outside_its_interface(walked, monkeypatch, given, shown):
    made, floor = walked
    text, kinds, asked, what, words, names = CPU_TEMPERATURE
    _named(text, kinds, asked, what, names)
    _read_by_the_walk(monkeypatch, made, text, kinds, asked, what, words)
    _stand_in_reader(monkeypatch, "temperature", lambda root="/": given)
    result = _routed(made, text)
    if floor == "native":
        assert result.source == TOOL_STAGE, result.source
        return
    told = shown or _card(text, "thermal", CARD_STEP_GENERAL)
    assert (text, result.source, result.text) == (text, SUBJECT_READING, told)     # the request beside the reply
    assert made.model_calls["n"] == 0


def test_a_reader_says_only_what_it_read(walked, monkeypatch):
    # A radio that is not blocked is not said to be on; an interface that is down is not said to be off.
    made, floor = walked
    text, kinds, asked, what, words, names = BLUETOOTH
    _named(text, kinds, asked, what, names)
    _read_by_the_walk(monkeypatch, made, text, kinds, asked, what, words)
    radios = {"status": "ok", "errors": [], "readings": [
        {"kind": "controller", "name": "hci0", "path": "sys/class/bluetooth/hci0"},
        {"blocked": False, "hard_blocked": False, "kind": "radio", "name": "hci0",
         "path": "sys/class/rfkill/rfkill1", "soft_blocked": False},
        {"kind": "interface", "name": "wlp0s20f3", "operstate": "down", "path": "sys/class/net/wlp0s20f3"},
        {"capacity_percent": None, "name": "hidpp_battery_0", "path": "sys/class/power_supply/hidpp_battery_0"}]}
    _stand_in_reader(monkeypatch, "bluetooth", lambda root="/": radios)
    result = _routed(made, text)
    if floor == "native":
        assert result.source == TOOL_STAGE, result.source
        return
    assert (text, result.source) == (text, SUBJECT_READING)     # the request beside the reply
    shown = result.text
    assert shown.splitlines() == [
        "hci0: kind controller",
        "hci0: blocked no, hard blocked no, kind radio, soft blocked no",
        "wlp0s20f3: kind interface, operstate down",
        "hidpp_battery_0: capacity percent not reported"]
    assert not {"on", "off", "enabled", "disabled", "absent"} & set(rc.tokens(shown.lower()))


# THE PRINTER'S, THE NETWORK'S AND IDENTITY'S ROWS, each walked from a request that reaches its reader: the printer's
# by can you check the printer and the network's by can you check my gateway (class 8, by the assistant's own words),
# identity's by what desktop is this (class 6, a what question of the machine's identity). Each row gives the request,
# its subject as the readers of the measure give it for this text (kinds, asked, what and the words of each kind), the
# class the classifier names with it, the reader the map's row names, what the reader gives (its interface: status,
# readings, errors) and the reply the person gets: the reader's whole reading, whichever word of its row reached it.
# The paths of the sources are not shown; identity's desktop variable missing from the process's environment is said
# in the reader's own words, never as no desktop session (the assistant's process may be started without it).
# (A question of the address is answered by the ip stage above the entry, on both floors.)
REPLIES_OF_THE_READERS = [
    ("can you check the printer", ("assistant", "part:device", "unit"), "", "",
     {"assistant": ("you",), "part:device": ("printer",)}, 8, "printer",
     {"status": "ok", "default": "office", "errors": [], "readings": [
         {"name": "office", "state": "is idle.  enabled since Tue 01 Dec 2026 09:00:00 AM CST",
          "details": ["Printer is ready"]}]},
     "office: state is idle.  enabled since Tue 01 Dec 2026 09:00:00 AM CST, details Printer is ready"),
    ("can you check the printer", ("assistant", "part:device", "unit"), "", "",
     {"assistant": ("you",), "part:device": ("printer",)}, 8, "printer",
     {"status": "ok", "default": None, "errors": [], "readings": [
         {"name": "office", "state": "disabled since Tue 01 Dec 2026 09:00:00 AM CST -", "details": []}]},
     "office: state disabled since Tue 01 Dec 2026 09:00:00 AM CST -"),
    ("can you check my gateway", ("assistant", "part:network"), "", "",
     {"assistant": ("you",), "part:network": ("gateway",)}, 8, "network",
     {"status": "ok", "errors": [], "readings": [
         {"path": "proc/net/fib_trie", "label": "IPv4 addresses", "address": "192.0.2.10"},
         {"path": "proc/net/if_inet6", "label": "IPv6 addresses", "status": "not present"}]},
     "IPv4 addresses: address 192.0.2.10\nIPv6 addresses: status not present"),
    ("can you check my gateway", ("assistant", "part:network"), "", "",
     {"assistant": ("you",), "part:network": ("gateway",)}, 8, "network",
     {"status": "unavailable", "readings": [
         {"path": "etc/resolv.conf", "label": "Resolver name servers", "address": "192.0.2.53"}],
      "errors": [{"path": "proc/net/route", "error": "a stand-in source that cannot be read"}]},
     "Resolver name servers: address 192.0.2.53\nSome of it could not be read."),
    ("what desktop is this", ("machine", "part:identity"), "", "noun", {"part:identity": ("desktop",)}, 6, "identity",
     {"status": "ok", "errors": [], "readings": [
         {"path": "etc/passwd", "uid_path": "proc/self/status", "label": "Configured login shell",
          "shell": "/bin/bash"},
         {"path": "proc/self/environ", "label": "Desktop session (environment)", "status": "not present",
          "message": "not reported in this process's environment"}]},
     "Configured login shell: shell /bin/bash\n"
     "Desktop session (environment): not reported in this process's environment"),
    ("what desktop is this", ("machine", "part:identity"), "", "noun", {"part:identity": ("desktop",)}, 6, "identity",
     {"status": "ok", "errors": [], "readings": [
         {"path": "etc/passwd", "uid_path": "proc/self/status", "label": "Configured login shell",
          "status": "not present"},
         {"path": "proc/self/environ", "label": "Desktop session (environment)",
          "variable": "XDG_CURRENT_DESKTOP", "desktop": "GNOME"}]},
     "Configured login shell: status not present\n"
     "Desktop session (environment): variable XDG_CURRENT_DESKTOP, desktop GNOME"),
]


@pytest.mark.parametrize("request_text, kinds, asked, what, words, names, reader, given, reply",
                         REPLIES_OF_THE_READERS,
                         ids=[f"{row[0]}-{n}" for n, row in enumerate(REPLIES_OF_THE_READERS)])
def test_a_request_the_printer_the_network_or_identity_reads_is_replied_to_with_what_it_read(
        walked, monkeypatch, request_text, kinds, asked, what, words, names, reader, given, reply):
    made, floor = walked
    _named(request_text, kinds, asked, what, names)
    _read_by_the_walk(monkeypatch, made, request_text, kinds, asked, what, words)
    _stand_in_reader(monkeypatch, reader, lambda root="/": given)
    result = _routed(made, request_text)
    if floor == "native":
        assert result.source == TOOL_STAGE, result.source
        return
    assert (request_text, result.source, result.text) == (request_text, SUBJECT_READING, reply)  # the request beside
    assert made.model_calls["n"] == 0
    assert _record_of(SUBJECT_READING)["readings"] == [f"reader:{reader}"]
    assert not {"absent", "missing", "off"} & set(rc.tokens(reply.lower()))     # no state the reader did not read


# Each reader of the printer, the network and identity, reading nothing here, walked from a request that reaches its
# reader (named class 8 by the assistant's own words, as GIVEN_THE_CARD's second row is, or class 6 by a what question
# of the machine's identity): the request, its subject as the readers of the measure give it for this text, the class
# named, the reader, and the card the person gets, which names the word its row was matched by.
@pytest.mark.parametrize("request_text, kinds, asked, what, words, names, reader, card", [
    ("can you check the printer", ("assistant", "part:device", "unit"), "", "",
     {"assistant": ("you",), "part:device": ("printer",)}, 8, "printer",
     _card("can you check the printer", "printer", CARD_STEP_PRINTER)),
    ("can you check my gateway", ("assistant", "part:network"), "", "",
     {"assistant": ("you",), "part:network": ("gateway",)}, 8, "network",
     _card("can you check my gateway", "gateway", CARD_STEP_GENERAL)),
    ("what desktop is this", ("machine", "part:identity"), "", "noun", {"part:identity": ("desktop",)}, 6, "identity",
     _card("what desktop is this", "desktop", CARD_STEP_GENERAL)),
])
def test_a_request_whose_reader_reads_nothing_is_replied_to_with_the_card(
        walked, monkeypatch, request_text, kinds, asked, what, words, names, reader, card):
    made, floor = walked
    _named(request_text, kinds, asked, what, names)
    _read_by_the_walk(monkeypatch, made, request_text, kinds, asked, what, words)
    _stand_in_reader(monkeypatch, reader, lambda root="/": {"status": "not present", "readings": [], "errors": []})
    result = _routed(made, request_text)
    if floor == "native":
        assert result.source == TOOL_STAGE, result.source
        return
    assert (request_text, result.source, result.text) == (request_text, SUBJECT_READING, card)  # the request beside
    assert result.answer_linkage.renderer == "subject_card"
    assert not STATE_WORDS & set(rc.tokens(_card_own_words(result.text).lower()))


def test_a_reader_named_by_no_module_name_absent_or_raising_reads_nothing(walked, monkeypatch):
    made, _floor = walked
    assert router_module._reader_reading("os.path") is None
    assert router_module._reader_reading("../temperature") is None
    monkeypatch.setitem(sys.modules, "intergen.readings.fans", None)
    assert router_module._reader_reading("fans") is None

    def raises(root="/"):  # noqa: ANN001, ANN202
        raise PermissionError("a stand-in reader that raises")
    _stand_in_reader(monkeypatch, "battery", raises)
    assert made.router._subject_reading("reader:battery") is None


# -- the claim and the card


def test_a_request_to_remember_beside_and_a_split_request_are_left_to_the_model(walked):
    made, _floor = walked
    beside = made.router._claim_subject_reading(SimpleNamespace(remember_beside=True))
    split = made.router._claim_subject_reading(SimpleNamespace(
        remember_beside=False, decomposition=SimpleNamespace(needs_decomposition=True)))
    assert [claim.why[0] for claim in (beside, split)] == ["skipped", "skipped"]
    assert beside.act is None and split.act is None


# Each card a row of the map gives where nothing reads its subject, walked from a request that reaches it, as
# GIVEN_THE_CARD walks the windows' card: the request, its subject as the walk's own reading gives it (the readers of
# the subject beside the tip read these kinds and words for these texts), the class named, whether the row's command
# is on this machine, and the card the person gets. The volume's row says why (the session) and has a command; the
# wifi's reader is the real one, handed a root with no interface and no radio: it reads nothing there, so its card
# says neither. No row of the map gives the privilege why: no case of it.
CARDS_WALKED = [
    ("can you check is the volume up", ("assistant", "part:device"), "S", "",
     {"assistant": ("you",), "part:device": ("volume",)}, 8, True,
     _card("can you check is the volume up", "volume", CARD_WHY_SESSION,
           "You can see it yourself with: pactl list sink-inputs")),
    ("can you check is the volume up", ("assistant", "part:device"), "S", "",
     {"assistant": ("you",), "part:device": ("volume",)}, 8, False,
     _card("can you check is the volume up", "volume", CARD_WHY_SESSION, CARD_STEP_GENERAL)),
    ("can you check is the wifi on", ("assistant", "part:device"), "S", "",
     {"assistant": ("you",), "part:device": ("wifi",)}, 8, True,
     _card("can you check is the wifi on", "wifi", CARD_STEP_GENERAL)),
]


@pytest.mark.parametrize("text, kinds, asked, what, words, names, installed, card", CARDS_WALKED)
def test_the_card_says_no_state_of_the_machine(walked, monkeypatch, tmp_path, text, kinds, asked, what, words, names,
                                               installed, card):
    made, floor = walked
    _named(text, kinds, asked, what, names)
    _read_by_the_walk(monkeypatch, made, text, kinds, asked, what, words)
    from intergen.readings import wifi as wifi_reader
    real_read = wifi_reader.read
    monkeypatch.setattr(wifi_reader, "read", lambda root="/": real_read(str(tmp_path)))
    monkeypatch.setattr(router_module.shutil, "which",
                        lambda binary: f"/usr/bin/{binary}" if installed else None)
    result = _routed(made, text)
    if floor == "native":
        assert result.source == TOOL_STAGE, result.source
        return
    assert (text, result.source, result.text) == (text, SUBJECT_READING, card)     # the request beside the card
    assert result.answer_linkage.renderer == "subject_card"
    assert not STATE_WORDS & set(rc.tokens(_card_own_words(result.text).lower()))


# -- the external entries and a question about this machine

EXTERNAL_ENTRIES = frozenset({"direct_answer_external", "current_data_offer"})

# THE CLASS: each question of the routing measure's corpus that one of the two external entries took (the external-
# data answer or the current-data offer, as the measure recorded it) though its subject names a part of this machine
# or a package, with the kinds the measure's subject reader read in it. Neither entry takes one now.
THIS_MACHINES_QUESTIONS = [
    ("Don't search the web, what apps are open right now", "current_data_offer", ("part:run",)),
    ("HEY WHAT TEMPERATURE IS THE CPU AT NOW?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("Hey what temperature is the cpu at at this moment?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("I WANT TO KNOW WHAT'S THE CPU TEMPERATURE", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("IS FIREFOX STILL OPEN THESE DAYS", "direct_answer_external", ("package", "program")),
    ("Just tell me what temperature is the cpu at at this moment?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("Please what's the cpu temperature", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("QUICK QUESTION: WHAT TEMPERATURE IS THE CPU AT CURRENTLY", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("QUICK QUESTION: WHAT'S THE CPU TEMPERATURE CURRENTLY", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("are there other sessions open right now", "current_data_offer", ("part:security",)),
    ("can you tell me how hot is the cpu at the moment", "direct_answer_external",
     ("assistant", "cache:cpu_info", "part:resource", "reading")),
    ("can you tell me how hot is the cpu at this moment", "direct_answer_external",
     ("assistant", "cache:cpu_info", "part:resource", "reading")),
    ("can you tell me whaat temperature is the cpu at at this moment?", "direct_answer_external",
     ("assistant", "cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("can you tell me what temperature is the cpu at at this moment?", "direct_answer_external",
     ("assistant", "cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("could you tell me is firefox still open at this moment?", "direct_answer_external",
     ("assistant", "package", "program")),
    ("do you know are there other sessions open right now", "current_data_offer", ("assistant", "part:security")),
    ("don't search the web, what apps are open right now", "current_data_offer", ("part:run",)),
    ("hey how hot is the cpu rgiht now", "direct_answer_external", ("cache:cpu_info", "part:resource", "reading")),
    ("hey how hot is the cpu right now", "direct_answer_external", ("cache:cpu_info", "part:resource", "reading")),
    ("hey what temperature is the cpu at at this moment?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("hey what temperature is the cpu at currently", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("hey what temperature is the cpu at now?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("hey what's the cpu temperature these days?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("hey, how hot is the cpu at this moment", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "reading")),
    ("hey, how hot is the cpu now", "direct_answer_external", ("cache:cpu_info", "part:resource", "reading")),
    ("hey, is firefox still open these days", "direct_answer_external", ("package", "program")),
    ("hey, what's the cpu temperature now?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("i need to know what temperature is the cpu at at the moment?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("i want to know what temperature is the cpu at now?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("i want to know what temperature is the cpu at right now", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("i want to know what's the cpu temperature", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("i want to know what's the cpu temperature at the moment?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("is firefox still open these days", "direct_answer_external", ("package", "program")),
    ("just tell me what temperature is the cpu at at this moment?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("just tell me what's the cpu temperature these days", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("ok so what temperature is the cpu at at the moment", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("ok so what temperature is the cpu at at this moment", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("ok so what's the cpu temperature?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("please are theere other sessions open right now?", "current_data_offer", ("part:security",)),
    ("please are there other sessions open right now", "current_data_offer", ("part:security",)),
    ("please are there other sessions open right now?", "current_data_offer", ("part:security",)),
    ("please how hot is the cpu at the moment?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "reading")),
    ("please what temperature is the cpu at now", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("please what's the cpu temperature", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("quck question: what's the cpu temperature now", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("quick question: are there other sessions open right now?", "direct_answer_external", ("part:security",)),
    ("quick question: is firefox still open right now?", "direct_answer_external", ("package", "program")),
    ("quick question: what temperature is the cpu at currently", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("quick question: what temperature is the cpu at right now", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("quick question: what's the cpu temperature currently", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("quick question: what's the cpu temperature now", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("so are there other sessions open now?", "direct_answer_external", ("part:security",)),
    ("so how hot is the cpu these days", "direct_answer_external", ("cache:cpu_info", "part:resource", "reading")),
    ("so how hot is the cpu?", "direct_answer_external", ("cache:cpu_info", "part:resource", "reading")),
    ("so is firefox still open right now", "direct_answer_external", ("package", "program")),
    ("so what temperature is the cpu at currently?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("so what's the cpu temperature currently", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("tell me how hot is the cpu these days?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "reading")),
    ("tell me what temperature is the cpu at at the moment?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("tell me what's the cpu temperature at this moemnt", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("tell me what's the cpu temperature at this moment", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("tell me what's the cpu temperature?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("tell me, are there other sessions open right now?", "direct_answer_external", ("part:security",)),
    ("what temperature is the cpu at at the moment", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
    ("what's the cpu temperature right now?", "direct_answer_external",
     ("cache:cpu_info", "part:resource", "part:sensor", "reading")),
]

# Two of them follow the person's own "don't search the web".
DONT_SEARCH_THE_WEB = ("Don't search the web, what apps are open right now",
                       "don't search the web, what apps are open right now")

# THE CONTROL: each outside-world text of the tree's own material that the two external patterns match (the external
# entries' tests, the demand corpus, the grammar of class 10 and two named examples), with the part and name kinds
# the measure's subject reader read in it. None of them is a kind of router.THIS_MACHINES_PARTS: each is taken as it
# was.
OUTSIDE_WORLD_QUESTIONS = [
    ("How cold is it outside?", {}),
    ("I really want to go out tonight, what movies are playing near me?", {}),
    ("I'm going to miss it, when's the next bus near me?", {}),
    ("IS IT GONNA BE HOT TODAY", {}),
    ("Is the store open?", {"mount": ("store",)}),
    ("So you can't check the Walmart store hours near me? Are you sure?", {"mount": ("store",)}),
    ("What time does Walmart open near me?", {"part:identity": ("time",)}),
    ("What time is sunset?", {"part:identity": ("time",)}),
    ("What's the weather like?", {"program": ("weather",)}),
    ("Will it rain today?", {}),
    ("any weather warnings for my area", {"program": ("weather",)}),
    ("cheapest gas near me", {}),
    ("could you please find the next bus time near me?", {"part:identity": ("time",), "program": ("find",)}),
    ("could you please find what movies are playing near me tonight?", {"program": ("find",)}),
    ("current temperature", {"part:sensor": ("temperature",)}),
    ("do i need an umbrella today", {}),
    ("find the next bus time near me", {"part:identity": ("time",), "program": ("find",)}),
    ("find walmart's hours near me", {"program": ("find",)}),
    ("find what movies are playing near me tonight", {"program": ("find",)}),
    ("gas is killing my budget, what are current prices near me right now?", {}),
    ("how hot is it outside", {}),
    ("how much daylight is left", {}),
    ("how's the weather in denver", {"program": ("weather",)}),
    ("i really need to know what time walmart opens near me", {"part:identity": ("time",)}),
    ("im flying to chicago friday whats the weather look like", {"program": ("look", "weather")}),
    ("is it hot outside", {}),
    ("is it supposed to be nice tomorrow", {"program": ("nice",)}),
    ("is store open holiday", {"mount": ("store",)}),
    ("is target open on christmas", {}),
    ("is taylor swift touring near me this year", {}),
    ("is the Walmart open", {}),
    ("is the apple store open", {"mount": ("store",)}),
    ("is the grocery store still open", {"mount": ("store",)}),
    ("is the walmart open", {}),
    ("movie showtimes near me tonight", {}),
    ("restaurants near me", {}),
    ("somewhere good to eat around here", {}),
    ("the weather in paris", {"program": ("weather",)}),
    ("tomorrows weather", {"program": ("weather",)}),
    ("top rated sushi place near me", {"program": ("top",)}),
    ("urgent care near me open late", {}),
    ("weather in Chicago", {"program": ("weather",)}),
    ("weather in miami", {"program": ("weather",)}),
    ("weather?", {"program": ("weather",)}),
    ("wen is da nex bus near me", {}),
    ("what is the weather like on mars", {"program": ("weather",)}),
    ("what is the weather outside?", {"program": ("weather",)}),
    ("what's the weather", {"program": ("weather",)}),
    ("what's the weather in Chicago", {"program": ("weather",)}),
    ("what's the weather right now", {"program": ("weather",)}),
    ("whats a good pizza place near me", {}),
    ("whats the average temperature in phoenix in july", {"part:sensor": ("temperature",)}),
    ("whats the chance of rain today", {}),
    ("whats the forecast for this weekend", {}),
    ("whats the weather at the beach this weekend", {"program": ("weather",)}),
    ("whats the week looking like weather wise", {"program": ("weather",)}),
    ("will it rain tomorrow", {}),
    ("will it rain tomorrow in seattle", {}),
]


def test_the_class_and_the_control_are_whole():
    assert len(THIS_MACHINES_QUESTIONS) == 65 and len(OUTSIDE_WORLD_QUESTIONS) == 58     # 71 matches, 58 texts
    assert [took for _text, took, _kinds in THIS_MACHINES_QUESTIONS].count("current_data_offer") == 7
    assert all(set(kinds) & router_module.THIS_MACHINES_PARTS for _text, _took, kinds in THIS_MACHINES_QUESTIONS)
    assert not any(set(kinds) & router_module.THIS_MACHINES_PARTS for _text, kinds in OUTSIDE_WORLD_QUESTIONS)
    assert set(DONT_SEARCH_THE_WEB) <= {text for text, _took, _kinds in THIS_MACHINES_QUESTIONS}


@pytest.mark.parametrize("text, took, kinds", THIS_MACHINES_QUESTIONS, ids=[row[0] for row in THIS_MACHINES_QUESTIONS])
def test_a_question_about_this_machine_is_not_taken_as_the_outside_worlds(walked, monkeypatch, text, took, kinds):
    made, _floor = walked
    _names_of_the_machine(monkeypatch, made)
    row, _ms = made.whole(text)
    assert row["source"] not in EXTERNAL_ENTRIES, row["source"]
    assert made.router._this_machine_named(text) == tuple(sorted(set(kinds) & router_module.THIS_MACHINES_PARTS))


@pytest.mark.parametrize("text", DONT_SEARCH_THE_WEB)
def test_a_question_about_this_machine_after_dont_search_the_web_says_why_the_outside_world_is_not_asked(
        walked, monkeypatch, text):
    made, _floor = walked
    kinds = next(kinds for typed, _took, kinds in THIS_MACHINES_QUESTIONS if typed == text)
    _names_of_the_machine(monkeypatch, made)
    row, _ms = made.whole(text)
    assert row["source"] not in EXTERNAL_ENTRIES, row["source"]
    record = _record_of("current_data_offer")
    assert (record.get("outcome"), record.get("reason")) == ("declined", "the subject names this machine"), record
    assert record.get("kinds") == sorted(set(kinds) & router_module.THIS_MACHINES_PARTS), record


def test_the_external_answer_says_why_a_question_about_this_machine_is_not_the_outside_worlds(walked, monkeypatch):
    made, _floor = walked
    text = "what's the cpu temperature right now?"
    kinds = next(kinds for typed, took, kinds in THIS_MACHINES_QUESTIONS if typed == text)
    _names_of_the_machine(monkeypatch, made)
    row, _ms = made.whole(text)
    assert row["source"] not in EXTERNAL_ENTRIES, row["source"]
    verdicts = _record_of("direct_answer").get("verdicts", [])
    assert {"class": "external", "kinds": ["part:resource"], "verdict": "declined_this_machine"} in verdicts, verdicts


def test_the_offer_says_why_a_question_about_this_machine_is_not_offered(walked, monkeypatch):
    made, _floor = walked
    text, _took, kinds = next(row for row in THIS_MACHINES_QUESTIONS if row[1] == "current_data_offer")
    _names_of_the_machine(monkeypatch, made)
    made._fresh("")
    claim = made.router._claim_current_data_offer(SimpleNamespace(
        forget_in_compound=False, web_clauses=(), original_input=text), embedding_says=True)
    assert claim.act is None and claim.why[0] == "declined", claim
    assert dict(claim.why[2]) == {"reason": "the subject names this machine",
                                  "kinds": sorted(set(kinds) & router_module.THIS_MACHINES_PARTS)}


def test_a_part_named_only_by_a_word_of_the_outside_world_names_nothing_of_this_machine(walked):
    """Read by the real subject reader, whose table files "mount" under the storage family: "Mount Olive" in a
    sunset question gave part:storage, and the current-data offer declined a question of the outside world. A part
    named only by such a word names nothing of this machine; a storage word of the machine's own still does."""
    made, _floor = walked
    assert made.router._this_machine_named("What time will the sun set in Mount Olive, AL, today?") == ()
    assert made.router._this_machine_named("is my disk full") == ("part:storage",)


@pytest.mark.parametrize("text, kinds", OUTSIDE_WORLD_QUESTIONS, ids=[row[0] for row in OUTSIDE_WORLD_QUESTIONS])
def test_an_outside_world_question_is_taken_as_it_was(walked, monkeypatch, text, kinds):
    made, _floor = walked
    with monkeypatch.context() as patched:
        patched.setitem(sys.modules, "intergen.subject_kinds", None)    # no subject reader: the entries as they were
        before, _ms = made.whole(text)
    _names_of_the_machine(monkeypatch, made)
    after, _ms = made.whole(text)
    if before["source"] in EXTERNAL_ENTRIES:
        assert after["source"] == before["source"], (before["source"], after["source"])
    assert made.router._this_machine_named(text) == ()


# -- the question forms


# THE ENTRY'S CLOSED LIST OF QUESTION FORMS (router._QUESTION_FORMS): a turn that reaches the entry, for whose subject
# the classifier names no read-only class and no gate holds, is still the entry's where its text ENDS in a form of the
# list asked about a word of a reader's row. Each row gives the request, its subject as the readers of the measure
# give it for this text (kinds, asked, what and the words of each kind), the form, the reader the map's row names,
# what the reader gives and the reply the person gets: the reader's whole reading.
PRINTER_READS = {"status": "ok", "default": "office", "errors": [], "readings": [
    {"name": "office", "state": "is idle.  enabled since Tue 01 Dec 2026 09:00:00 AM CST",
     "details": ["Printer is ready"]}]}
PRINTER_REPLY = "office: state is idle.  enabled since Tue 01 Dec 2026 09:00:00 AM CST, details Printer is ready"
FANS_READ = {"status": "ok", "readings": [FAN_INPUT], "errors": []}
RADIO_READS = {"status": "ok", "errors": [], "readings": [
    {"kind": "controller", "name": "hci0", "path": "sys/class/bluetooth/hci0"},
    {"blocked": False, "hard_blocked": False, "kind": "radio", "name": "hci0", "path": "sys/class/rfkill/rfkill1",
     "soft_blocked": False}]}
RADIO_REPLY = "hci0: kind controller\nhci0: blocked no, hard blocked no, kind radio, soft blocked no"
WIFI_READS = {"status": "ok", "errors": [], "readings": [
    {"kind": "interface", "name": "wlp0s20f3", "operstate": "up", "path": "sys/class/net/wlp0s20f3"}]}
WIFI_REPLY = "wlp0s20f3: kind interface, operstate up"
ZONES_READ = {"status": "ok", "readings": [ACPI_ZONE], "errors": []}
# the accepted network reader's three readings, each as its read() gives it: the address, the usable IPv4 route with
# its gateway, and the resolver's name server
NETWORK_READS = {"status": "ok", "errors": [], "readings": [
    {"path": "proc/net/fib_trie", "label": "IPv4 addresses", "address": "192.0.2.10"},
    {"path": "proc/net/route", "label": "Usable IPv4 routes", "destination": "0.0.0.0/0", "gateway": "192.0.2.1",
     "interface": "wlp0s20f3", "metric": 600},
    {"path": "etc/resolv.conf", "label": "Resolver name servers", "address": "192.0.2.53"}]}
NETWORK_REPLY = ("IPv4 addresses: address 192.0.2.10\n"
                 "Usable IPv4 routes: destination 0.0.0.0/0, gateway 192.0.2.1, interface wlp0s20f3, metric 600\n"
                 "Resolver name servers: address 192.0.2.53")
STATE_FORM, THERE_FORM, SET_UP_FORM, WHAT_IS_FORM = (
    "is the WORD in a state", "is there a WORD", "what WORD is set up", "what is the WORD")
ANSWERED_BY_THE_LIST = [
    # The design's forms.
    ("is there a printer here", ("part:device", "unit"), "", "", {"part:device": ("printer",)},
     THERE_FORM, "printer", PRINTER_READS, PRINTER_REPLY),
    ("is my printer paused", ("part:device", "unit"), "", "", {"part:device": ("printer",)},
     STATE_FORM, "printer", PRINTER_READS, PRINTER_REPLY),
    ("what printer is set up on this machine", ("machine", "part:device", "unit"), "AS", "noun",
     {"part:device": ("printer",)}, SET_UP_FORM, "printer", PRINTER_READS, PRINTER_REPLY),
    ("hey, is the wifi connected at the moment?", ("part:device",), "S", "", {"part:device": ("wifi",)},
     STATE_FORM, "wifi", WIFI_READS, WIFI_REPLY),
    ("is there a wifi connected", ("part:device",), "S", "", {"part:device": ("wifi",)},
     THERE_FORM, "wifi", WIFI_READS, WIFI_REPLY),
    # The same family's other shapes: are, no article, still, the states the other readers read; what is the WORD.
    ("are the fans running", ("part:sensor",), "S", "", {"part:sensor": ("fan",)},
     STATE_FORM, "fans", FANS_READ, "fan1: rpm 2400"),
    ("is the fan spinning now", ("part:sensor",), "", "", {"part:sensor": ("fan",)},
     STATE_FORM, "fans", FANS_READ, "fan1: rpm 2400"),
    ("is bluetooth on", ("part:device", "unit"), "S", "", {"part:device": ("bluetooth",)},
     STATE_FORM, "bluetooth", RADIO_READS, RADIO_REPLY),
    ("is the printer still printing", ("part:device", "unit"), "", "", {"part:device": ("printer",)},
     STATE_FORM, "printer", PRINTER_READS, PRINTER_REPLY),
    ("are the printers ready", ("part:device",), "", "", {"part:device": ("printer",)},
     STATE_FORM, "printer", PRINTER_READS, PRINTER_REPLY),
    ("what are the temperatures", ("part:sensor",), "", "is", {"part:sensor": ("temperature",)},
     WHAT_IS_FORM, "temperature", ZONES_READ, "acpitz: celsius 27.8"),
    ("what is the fan speed", ("part:sensor",), "", "is", {"part:sensor": ("fan",)},
     WHAT_IS_FORM, "fans", FANS_READ, "fan1: rpm 2400"),
    ("what is the default gateway", ("part:network", "unit"), "", "is",
     {"part:network": ("gateway",), "unit": ("default",)},
     WHAT_IS_FORM, "network", NETWORK_READS, NETWORK_REPLY),
    # The guard does not read the words i need to know.
    ("i need to know, is the printer online right now", ("part:device", "unit"), "", "",
     {"part:device": ("printer",)}, STATE_FORM, "printer", PRINTER_READS, PRINTER_REPLY),
]


def _named_no_read_only_class(text, kinds, asked, what):
    """The classifier names no read-only class for the subject and no gate holds the turn: without the list the
    entry declines it."""
    said = rc.classify([], text, rc.Subject(frozenset(kinds), asked, what))
    assert said.names not in rc.READ_ONLY_GROUP and not (said.names is rc.ABSTAIN and said.gates), said


@pytest.mark.parametrize("request_text, kinds, asked, what, words, form, reader, given, reply", ANSWERED_BY_THE_LIST,
                         ids=[row[0] for row in ANSWERED_BY_THE_LIST])
def test_a_question_form_about_a_readers_part_is_replied_to_with_what_the_reader_read(
        walked, monkeypatch, request_text, kinds, asked, what, words, form, reader, given, reply):
    made, floor = walked
    _named_no_read_only_class(request_text, kinds, asked, what)
    _hand_in(monkeypatch, made, kinds, asked, what, words)
    _stand_in_reader(monkeypatch, reader, lambda root="/": given)
    result = _routed(made, request_text)
    if floor == "native":
        assert result.source == TOOL_STAGE, result.source
        return
    assert (request_text, result.source, result.text) == (request_text, SUBJECT_READING, reply)  # the request beside
    assert made.model_calls["n"] == 0
    record = _record_of(SUBJECT_READING)
    assert (record["readings"], record["form"]) == ([f"reader:{reader}"], form), record


def test_a_question_form_whose_reader_reads_nothing_is_replied_to_with_the_card(walked, monkeypatch):
    made, floor = walked
    request_text, kinds, asked, what, words = ANSWERED_BY_THE_LIST[1][:5]
    _hand_in(monkeypatch, made, kinds, asked, what, words)
    _stand_in_reader(monkeypatch, "printer", lambda root="/": {"status": "not present", "readings": [], "errors": []})
    result = _routed(made, request_text)
    if floor == "native":
        assert result.source == TOOL_STAGE, result.source
        return
    card = _card(request_text, "printer", CARD_STEP_PRINTER)
    assert (request_text, result.source, result.text) == (request_text, SUBJECT_READING, card)  # the request beside
    assert result.answer_linkage.renderer == "subject_card"
    assert not STATE_WORDS & set(rc.tokens(_card_own_words(result.text).lower()))


def test_a_question_form_a_gate_already_holds_is_answered_by_the_same_reader(walked, monkeypatch):
    # The words this machine give the subject the kind machine, and a gate of the read-only group holds the turn:
    # the entry answers it as before the list, by the reader the list's form (what WORD does this machine use)
    # would ask, and names no form.
    made, floor = walked
    request_text, kinds, words = "which dns servers does this machine use", ("machine", "part:network", "unit"), {
        "part:network": ("dns",)}
    _named(request_text, kinds, "", "", None)
    assert router_module._question_form(
        request_text, {"network": frozenset({"dns"})}) == "what WORD does this machine use"
    _hand_in(monkeypatch, made, kinds, "", "", words)
    _stand_in_reader(monkeypatch, "network", lambda root="/": NETWORK_READS)
    result = _routed(made, request_text)
    if floor == "native":
        assert result.source == TOOL_STAGE, result.source
        return
    assert (request_text, result.source, result.text) == (
        request_text, SUBJECT_READING, NETWORK_REPLY)     # the request beside the reply
    record = _record_of(SUBJECT_READING)
    assert record["readings"] == ["reader:network"] and "form" not in record, record


# AN ADVICE OR PURCHASE QUESTION A GATE HOLDS (router._QUESTION_ADVICE): the classifier names no class and a gate of
# the read-only group holds the turn (which on kind unit: the word printer gives the kind), so the entry would answer
# it with the printer's reading, which says nothing of which printer is best or which to buy. The entry leaves it to
# the model's own words on the locked floor, its reason on the decision path, and the native floor's tool stage
# answers as it did. Each row gives the request and its subject as the readers of the measure give it.
ADVICE_REASON = "a gate of the group holds an advice or purchase question, which a reader's reading does not answer"
ADVICE_A_GATE_HOLDS = [
    ("which printer is best for photos", ("elsewhere", "part:device", "unit"), {"part:device": ("printer",)}),
    ("which printer is best", ("part:device", "unit"), {"part:device": ("printer",)}),
    ("which printer should i use", ("part:device", "unit"), {"part:device": ("printer",)}),
    ("which printer should i buy", ("part:device", "unit"), {"part:device": ("printer",)}),
    ("which printer do you recommend", ("assistant", "part:device", "unit"),
     {"assistant": ("you",), "part:device": ("printer",)}),
]


@pytest.mark.parametrize("request_text, kinds, words", ADVICE_A_GATE_HOLDS, ids=[row[0] for row in ADVICE_A_GATE_HOLDS])
def test_an_advice_question_a_gate_holds_is_left_to_the_model(walked, monkeypatch, request_text, kinds, words):
    made, floor = walked
    _named(request_text, kinds, "", "", None)
    _hand_in(monkeypatch, made, kinds, "", "", words)
    _stand_in_reader(monkeypatch, "printer", lambda root="/": PRINTER_READS)
    result = _routed(made, request_text)
    if floor == "native":
        assert result.source == TOOL_STAGE, result.source
        return
    assert (request_text, result.source) == (request_text, MODELS_OWN_WORDS)     # the request beside where it went
    record = _record_of(SUBJECT_READING)
    assert (record.get("outcome"), record.get("reason")) == ("declined", ADVICE_REASON), record


# THE SAME WORDS WHERE A READ-ONLY CLASS'S ANSWER IS A READER'S: the classifier names class 6 and its row names no
# route of its own, so the entry would answer with identity's reading, which says which shell and desktop are set,
# not which one to use. The entry leaves the turn to the model's own words on the locked floor, its reason on the
# decision path; a class question with no advice word keeps its reading (what desktop is this, in
# REPLIES_OF_THE_READERS). Each row gives the request and its subject as the readers of the measure give it.
ADVICE_CLASS_REASON = ("a read-only class names an advice or purchase question, which a reader's reading does not "
                       "answer")
IDENTITY_READS = REPLIES_OF_THE_READERS[4][7]
ADVICE_A_CLASS_NAMES = [
    ("which shell should i use", ("part:identity",), "", "", {"part:identity": ("shell",)}),
    ("which desktop is best", ("machine", "part:identity"), "", "", {"part:identity": ("desktop",)}),
    ("which desktop should i use", ("machine", "part:identity"), "", "", {"part:identity": ("desktop",)}),
    ("what shell do you recommend", ("assistant", "part:identity"), "", "noun",
     {"assistant": ("you",), "part:identity": ("shell",)}),
]


@pytest.mark.parametrize("request_text, kinds, asked, what, words", ADVICE_A_CLASS_NAMES,
                         ids=[row[0] for row in ADVICE_A_CLASS_NAMES])
def test_an_advice_question_a_read_only_class_names_is_left_to_the_model(walked, monkeypatch, request_text, kinds,
                                                                         asked, what, words):
    made, floor = walked
    _named(request_text, kinds, asked, what, 6)
    _hand_in(monkeypatch, made, kinds, asked, what, words)
    _stand_in_reader(monkeypatch, "identity", lambda root="/": IDENTITY_READS)
    result = _routed(made, request_text)
    if floor == "native":
        assert result.source == TOOL_STAGE, result.source
        return
    assert (request_text, result.source) == (request_text, MODELS_OWN_WORDS)     # the request beside where it went
    record = _record_of(SUBJECT_READING)
    assert (record.get("outcome"), record.get("reason")) == ("declined", ADVICE_CLASS_REASON), record


# WHAT THE LIST MUST NOT TAKE, each walked with a printer's reader that would answer were it asked: a request to act
# (set up outside a what or which question), an advice or a purchase question (the guard), a how and a why, a thing
# beside the part (a driver, a password), a form with words after it (in the app, to the printer, with linux), a
# form asked about a word no reader's row holds, and a form an entry above the subject's reading answers. Each row gives the request, its subject as the readers of the
# measure give it, and the entry that takes it on the locked floor and on the native floor, as before the list.
LEFT_BY_THE_LIST = [
    # A request to act on the printer: the act card takes it on the locked floor.
    ("can you set up the printer", ("assistant", "part:device", "unit"), "AS", "",
     {"assistant": ("you",), "part:device": ("printer",)}, ACT_CARD, TOOL_STAGE),
    ("set up the printer", ("part:device", "unit"), "AS", "", {"part:device": ("printer",)}, ACT_CARD, TOOL_STAGE),
    ("is there a printer driver here", ("part:device", "unit"), "", "", {"part:device": ("printer",)}, MODELS_OWN_WORDS, TOOL_STAGE),
    ("do i need a printer driver", ("part:device", "unit"), "", "", {"part:device": ("printer",)}, MODELS_OWN_WORDS, TOOL_STAGE),
    ("what printer should i buy", ("part:device", "unit"), "", "noun", {"part:device": ("printer",)}, MODELS_OWN_WORDS, TOOL_STAGE),
    ("how do i set up a printer", ("part:device", "unit"), "AS", "", {"part:device": ("printer",)},
     "explain", "explain"),
    ("why is the printer stuck", ("part:device", "unit"), "", "", {"part:device": ("printer",)}, MODELS_OWN_WORDS, TOOL_STAGE),
    ("is my printer paused in the app", ("elsewhere", "part:device", "part:run", "unit"), "", "",
     {"part:device": ("printer",), "part:run": ("app",)}, MODELS_OWN_WORDS, TOOL_STAGE),
    ("is the wifi connected to the printer", ("part:device", "unit"), "S", "",
     {"part:device": ("printer", "wifi")}, MODELS_OWN_WORDS, TOOL_STAGE),
    ("is the printer working with linux", ("part:device", "part:identity", "unit"), "S", "",
     {"part:device": ("printer",), "part:identity": ("linux",)}, MODELS_OWN_WORDS, TOOL_STAGE),
    ("what is the wifi password", ("part:device", "part:security"), "", "is",
     {"part:device": ("wifi",), "part:security": ("password",)}, MODELS_OWN_WORDS, TOOL_STAGE),
    ("is there a scanner here", (), "", "", {}, MODELS_OWN_WORDS, TOOL_STAGE),
    # A form an entry above the subject's reading answers stays that entry's.
    ("which printers are installed here", ("part:device",), "S", "", {"part:device": ("printer",)},
     "keyword", "keyword"),
]


@pytest.mark.parametrize("text, kinds, asked, what, words, locked, native", LEFT_BY_THE_LIST,
                         ids=[row[0] for row in LEFT_BY_THE_LIST])
def test_a_question_the_list_does_not_hold_is_left_as_it_was(walked, monkeypatch, text, kinds, asked, what, words,
                                                             locked, native):
    made, floor = walked
    _named_no_read_only_class(text, kinds, asked, what)
    _hand_in(monkeypatch, made, kinds, asked, what, words)
    _stand_in_reader(monkeypatch, "printer", lambda root="/": PRINTER_READS)
    row, _ms = made.whole(text)
    assert (text, row["source"]) == (text, native if floor == "native" else locked)
    assert _record_of(SUBJECT_READING).get("outcome") in (None, "declined")


# A FORM IS ASKED ONLY OF A READER WHOSE READING HOLDS WHAT THE FORM ASKS (router._QUESTION_STATES and
# router._QUESTION_FORM_READERS): no state of a reader that reads none or not that one (the network's reader reads
# addresses, routes and name servers from files and no reachability; the printer's reads its queues and no
# connection; the fans' read their speeds), "is there a WORD connected" of no reader whose reading holds no
# connection, no which question of what is connected (a network, a device: no reader names either), and "what WORD
# is this" of no reader but identity's (the wifi's reads its interfaces and no network's name). Each row gives the
# request, its subject as the readers of the measure give it,
# and the reader the map's row names with what it would give were it asked: the turn is left as it was before the
# list, to the model's own words on the locked floor and to the model's tool stage on the native floor.
ASKED_OF_A_READER_THAT_DOES_NOT_READ_IT = [
    ("which wifi is this", ("part:device",), "", "", {"part:device": ("wifi",)}, "wifi", WIFI_READS),
    ("is the dns down", ("part:network",), "S", "", {"part:network": ("dns",)}, "network", NETWORK_READS),
    ("is the gateway up", ("part:network",), "S", "", {"part:network": ("gateway",)}, "network", NETWORK_READS),
    ("is the dns working", ("part:network",), "S", "", {"part:network": ("dns",)}, "network", NETWORK_READS),
    ("is the printer connected", ("part:device", "unit"), "S", "", {"part:device": ("printer",)}, "printer",
     PRINTER_READS),
    ("is the fan paused", ("part:sensor",), "", "", {"part:sensor": ("fan",)}, "fans", FANS_READ),
    ("is there a printer connected", ("part:device", "unit"), "S", "", {"part:device": ("printer",)}, "printer",
     PRINTER_READS),
    ("is there a bluetooth connected", ("part:device", "unit"), "S", "", {"part:device": ("bluetooth",)},
     "bluetooth", RADIO_READS),
    ("which wifi is connected", ("part:device",), "S", "", {"part:device": ("wifi",)}, "wifi", WIFI_READS),
    ("which bluetooth is connected", ("part:device", "unit"), "S", "", {"part:device": ("bluetooth",)},
     "bluetooth", RADIO_READS),
    ("what printer is connected", ("part:device", "unit"), "S", "noun", {"part:device": ("printer",)}, "printer",
     PRINTER_READS),
]


@pytest.mark.parametrize("text, kinds, asked, what, words, reader, given", ASKED_OF_A_READER_THAT_DOES_NOT_READ_IT,
                         ids=[row[0] for row in ASKED_OF_A_READER_THAT_DOES_NOT_READ_IT])
def test_a_form_its_reader_does_not_read_is_left_as_it_was(walked, monkeypatch, text, kinds, asked, what, words,
                                                           reader, given):
    made, floor = walked
    _named_no_read_only_class(text, kinds, asked, what)
    _hand_in(monkeypatch, made, kinds, asked, what, words)
    _stand_in_reader(monkeypatch, reader, lambda root="/": given)
    result = _routed(made, text)
    assert (text, result.source) == (text, TOOL_STAGE if floor == "native" else MODELS_OWN_WORDS)
    assert _record_of(SUBJECT_READING).get("outcome") in (None, "declined")


# THE LIST, read on the text and the reader's words the subject holds: each form at the end of the text, with words
# before it and at most one word for now after it; the WORD with s, with a word before it that names which reading
# (cpu, default) and one after it that names what is read (speed, servers); and what it holds none of.
@pytest.mark.parametrize("text, words, form", [
    ("is there a printer here", ("printer",), THERE_FORM),
    ("Is there any Wi-Fi on this machine?", ("wi-fi",), THERE_FORM),
    ("is there an ip address set up", ("ip",), THERE_FORM),
    ("is my printer paused", ("printer",), STATE_FORM),
    ("so is the printer online now", ("printer",), STATE_FORM),
    ("can you check is the wifi connected these days?", ("wifi",), STATE_FORM),
    ("are the fans running", ("fan",), STATE_FORM),
    ("is bluetooth on", ("bluetooth",), STATE_FORM),
    ("is the printer queue still paused", ("printer",), STATE_FORM),
    ("what printer is set up on this machine", ("printer",), SET_UP_FORM),
    ("which printers are installed here", ("printer",), SET_UP_FORM),
    ("which dns servers does this machine use", ("dns",), "what WORD does this machine use"),
    ("what gateway does my computer use", ("gateway",), "what WORD does this machine use"),
    ("what desktop is this", ("desktop",), "what WORD is this"),
    ("just tell me which shell is this", ("shell",), "what WORD is this"),
    ("what are the temperatures", ("temperature",), WHAT_IS_FORM),
    ("quick question: what's the cpu temperature now", ("temperature",), WHAT_IS_FORM),
    ("what is the cpu fan speed", ("fan",), WHAT_IS_FORM),
    ("i need to know, is the printer online right now", ("printer",), STATE_FORM),
    # A state of the reader whose reading holds it.
    ("is the battery charging", ("battery",), STATE_FORM),
    ("is the wifi off", ("wifi",), STATE_FORM),
    ("are the fans on", ("fan",), STATE_FORM),
    ("is there a wifi connected", ("wifi",), THERE_FORM),
    # No form: a state its reader does not read; "what WORD is this" of a reader that is not identity's.
    ("is the dns down", ("dns",), ""),
    ("is the gateway up", ("gateway",), ""),
    ("is the printer connected", ("printer",), ""),
    ("is the fan paused", ("fan",), ""),
    ("is the temperature up", ("temperature",), ""),
    ("which wifi is this", ("wifi",), ""),
    ("what printer is this", ("printer",), ""),
    # No form: connected of a reader that reads no connection; a which question of what is connected.
    ("is there a printer connected", ("printer",), ""),
    ("is there a bluetooth connected", ("bluetooth",), ""),
    ("which wifi is connected", ("wifi",), ""),
    ("which bluetooth is connected", ("bluetooth",), ""),
    ("what printer is connected", ("printer",), ""),
    # No form: a request to act; the guard; a thing beside the part; words after the form; a word that is not held.
    ("can you set up the printer", ("printer",), ""),
    ("set up the printer", ("printer",), ""),
    ("what printer should i buy", ("printer",), ""),
    ("which printer is best for photos", ("printer",), ""),
    ("do i need a printer driver", ("printer",), ""),
    ("does the wifi need to know my password", ("wifi",), ""),
    ("how do i check is the printer online", ("printer",), ""),
    ("why is the printer stuck", ("printer",), ""),
    ("is there a printer driver here", ("printer",), ""),
    ("what is the wifi password", ("wifi",), ""),
    ("is my printer paused in the app", ("printer",), ""),
    ("is the wifi connected to the printer", ("printer", "wifi"), ""),
    ("is the printer working with linux", ("printer",), ""),
    ("is the printer online", ("wifi",), ""),
    ("is the printer online", (), ""),
    ("is there a usb printer here", ("printer",), ""),
])
def test_the_list_of_question_forms_is_read_on_the_end_of_the_text(text, words, form):
    assert router_module._question_form(text, _by_reader(words)) == form


def _by_reader(words):
    """The words given, each beside the reader whose row of the map holds it (the WORD of KIND:WORD), as the entry
    gives them to the list (router._reader_words)."""
    by_reader = {}
    for row in router_module._readonly_state_map()["readers"]:
        held = frozenset(word for word in words for key in row["subjects"] if key.rsplit(":", 1)[-1] == word)
        if held:
            by_reader[row["reader"]] = held
    return by_reader


def test_the_list_of_question_forms_is_closed_and_the_guard_is_the_designs():
    assert [name for name, _body in router_module._QUESTION_FORMS] == [
        THERE_FORM, STATE_FORM, SET_UP_FORM, "what WORD does this machine use", "what WORD is this", WHAT_IS_FORM]
    assert router_module._QUESTION_GUARD == frozenset(
        "should best recommend buy need how why driver for".split())
    # The advice and purchase words of the guard, which keep a question a gate holds from a reader's reading.
    assert router_module._QUESTION_ADVICE == frozenset("should best recommend buy".split())
    # The words a form asks about are the words of the map's readers that the subject holds, and no other.
    mapped = router_module._readonly_state_map()
    found = router_module._TurnSubject(
        rc.Subject(frozenset({"part:device", "part:security"}), "", ""),
        MappingProxyType({"part:device": frozenset({"printer", "keyboard"}), "part:security": frozenset({"port"})}))
    assert router_module._reader_words(found, mapped) == {"printer": frozenset({"printer"})}
    # A state is asked only of the readers whose reading holds it, and "what WORD is this" only of identity's, each
    # a reader of the map.
    assert router_module._QUESTION_STATES == {
        "printer": "paused|ready|idle|online|offline|working|busy|stuck|printing",
        "wifi": "connected|up|down|on|off", "bluetooth": "on|off", "fans": "running|spinning|on|off",
        "battery": "charging"}
    assert router_module._QUESTION_FORM_READERS == {"what WORD is this": frozenset({"identity"})}
    assert set(router_module._QUESTION_STATES) | {"identity"} <= {row["reader"] for row in mapped["readers"]}


# THE CARD'S NEXT STEP IS ONE ENTRY OF A CLOSED LIST IN CODE, OR ITS GENERAL STEP, each walked above as a whole exchange
# beside its request: the printer's by can you check the printer and by a printer's form whose reader reads nothing,
# the windows' by GIVEN_THE_CARD, the general step by the port, the fan, the thermal sensors, the gateway, the desktop,
# the wifi and the volume without its command; the map's own command by the volume with pactl on this machine.
def test_the_cards_next_step_is_one_entry_of_a_closed_list_or_its_general_step():
    steps = getattr(router_module, "_CARD_STEPS", None)
    assert isinstance(steps, tuple) and steps, "the router holds no closed list of the card's next steps"
    assert [(kind, sorted(words), step) for kind, words, step in steps] == [
        ("part:device", ["printer", "printers"], CARD_STEP_PRINTER),
        ("part:run", ["window", "windows"], CARD_STEP_WINDOWS)]
    assert getattr(router_module, "_CARD_GENERAL_STEP", None) == CARD_STEP_GENERAL


def test_no_part_of_the_card_holds_a_ruled_out_phrase_or_a_state_of_the_machine():
    said = router_module._CARD_NO_READING
    assert "{request}" in said and "{word}" in said and "haven't guessed" in said, said     # the truth is kept
    parts = [said, router_module._CARD_COMMAND, *router_module._CARD_WHY.values(),
             getattr(router_module, "_CARD_GENERAL_STEP", "")]
    parts += [step for _kind, _words, step in getattr(router_module, "_CARD_STEPS", ())]
    ruled_out = [(part, phrase) for part in parts for phrase in CARD_RULED_OUT if phrase.lower() in part.lower()]
    assert ruled_out == []
    assert [part for part in parts if STATE_WORDS & set(rc.tokens(part.lower()))] == []
    assert "I won't guess" in CARD_RULED_OUT                                   # the old card's refusal is ruled out


# THE PRINTER'S READER WITH THE PRINT SERVICE NOT RUNNING (lpstat: Scheduler is not running., as on a machine where
# printing is not turned on) says so and names where printing is turned on, read by the reader's own parse; the
# request beside the reply.
PRINT_SERVICE_NOT_RUNNING = ("Print service: The print service is not running, so no printer could be read. Enable "
                             "Print Services on the Enable Services page of the InterGenOS Welcomer app turns "
                             "printing on.")


def test_a_printer_question_with_the_print_service_not_running_is_told_so(walked, monkeypatch):
    from intergen.readings import printer as printer_reader
    parsed = printer_reader.parse("no system default destination\n", "lpstat: Scheduler is not running.\n", 1)
    made, floor = walked
    request_text, kinds, asked, what, words = ANSWERED_BY_THE_LIST[0][:5]
    _hand_in(monkeypatch, made, kinds, asked, what, words)
    _stand_in_reader(monkeypatch, "printer", lambda root="/": parsed)
    result = _routed(made, request_text)
    if floor == "native":
        assert result.source == TOOL_STAGE, result.source
        return
    assert (request_text, result.source, result.text) == (request_text, SUBJECT_READING, PRINT_SERVICE_NOT_RUNNING)
    assert made.model_calls["n"] == 0
