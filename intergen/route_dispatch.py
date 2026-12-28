"""The dispatch's table: what may answer a turn of each class.

A table and one pure function. The table states, for each of the ten classes
of the routing contract, a row: the sources, stages, intents and tools the
contract allows the class and forbids it, the order its allowed entries stand
in, the class's own route, and a mark. The ladder's walk reads the row of the
class a turn is named (intergen/route_classifier.py) at its one acting place,
and an entry the row does not allow is passed over there. faults() is the
table's check. This module imports the classifier's table of classes and
nothing else of the package, so nothing that acts.

THE CONTRACT. intergen/tests/routing_suite/contract.tsv is the routing
contract, a row a class, and the package's build installs it beside the
package. Every row here is the contract's row: faults() reads the file and
compares the four pairs of each class name by name, and the test of this
module recomputes the same from the file by its own reader.

THE MARK. A row that carries NOT DISPATCHING is stated and not used: the walk
asks no class while every row carries it, and a turn of a marked class is
answered as the walk answers it without the dispatch. ONE ROW CARRIES NO
MARK HERE: the disk-space class (3). A class is switched on by taking its
mark off in the change that gives it its own route.

THE LEAST MARGIN. A class named at a margin smaller than its row's least
margin is not dispatched, and its turn is the walk's as it stands.
LEAST_MARGIN is the table's constant, 2 for every row that states no other,
from the measure the classifier is stated from: every wrong naming of that
measure stands at margin 1. ONE ROW STATES ITS OWN: the disk-space class is
dispatched at margin 1, and there in one place only. A class named under
the table's constant is named by few features: in the measure 13 of the
class's 440 namings at margin 1 are wrong namings, and outside the measure
more are. So under the constant the row takes no entry that answers by
code. The one entry passed over for it is the model's own-words stage,
which holds no reading of the disk and answered 147 questions of the class
in the measure; the class stands in for that stage at the walk's floor.
Three turns stay the walk's there: a turn the route grounds in the
capability facts, a turn classified safety, and a general question that
names a reading inside a definition or another subject ("how much disk
space does steam need?"). Neither margin
is a constant of the classifier, whose own MARGIN stays unset. The table's
check holds the constant and each row's own margin to the count it was
decided at: a table loaded with another count fails.

THE ORDER. A row's precedence states the order its allowed entries answer
in, a row an entry with its reason. Each is the ladder's present order, and
the check holds it to the order of the stages it is handed, so a change of
either is seen. Nothing reads the order from a position in a file.

THE OWN ROUTE. Where the walk passes over every entry down to its floor, the
class's own route answers: one of the routes the walk hands the check. The
disk-space class names disk_usage_probe, the bounded disk-usage probe's own
answer; where a route gives no answer the walk asks its one question.

THE READINGS NEVER GIVEN. A row may name direct readings that are never
given as the answer to its class's own question: what the contract's
columns cannot say. The contract allows the disk-space class the direct
answer, and the free-space reading (disk_free) is no answer to what takes
the space: where a turn of the class asks that and the disk-usage probe
gives no answer, the free-space reading does not stand in for it. A turn
whose own words ask for the free space keeps that reading. Each name is
one of the readings the walk hands the check.

THE SYSTEM MAP IS NO SOURCE OF THE DISK-SPACE CLASS. The system map holds
failed units, recent errors, services, top processes, memory and load, and no
reading of the disk. A question of the class that the map's own predicate
claimed went to the model with that data as its only source, and the model
gave the memory figure as the disk's free space. The contract forbids the
class the map as a source and as a stage: the walk passes it over on a turn
of the class, and the class's own route answers.

THE CLOSED SIDE. faults() returns every row that fails, each with its
reason, and the walk dispatches no class while it returns one: a contract
that cannot be read, a class without its one row, a row that differs from the
contract, a name both allowed and forbidden, a stage the ladder does not
hold, a precedence that is not the allowed stages in the ladder's order or
that gives no reason, a route the walk does not hold, a reading the walk
does not hold, a mark that is no mark, a least margin that is no count or
not the count it was decided at.

THE KINDS. Beside the classes stands what a person wants, a row a kind
(KINDS), named from the turn's own text by the namer. Its words stand at the
table; kind_faults() is its check.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import NamedTuple

from intergen.route_classifier import CLASSES

LEAST_MARGIN = 2
# The count the least margin was decided at, from the measure: the table's
# check holds LEAST_MARGIN to it.
DECIDED_LEAST_MARGIN = 2
# The rows that state a least margin of their own, each with the count it
# was decided at: the table's check holds the row to it.
DECIDED_ROW_LEAST_MARGINS = {3: 1}
NOT_DISPATCHING = "NOT DISPATCHING"
PRESENT_ORDER = "the ladder's present order"
CONTRACT = (Path(__file__).resolve().parent
            / "tests" / "routing_suite" / "contract.tsv")

# What the contract states of a class in two columns, allowed and forbidden.
PAIRS = ("sources", "stages", "intents", "tools")


class Pair(NamedTuple):
    """What the contract allows a class and what it forbids it, by name."""
    allowed: frozenset[str]
    forbidden: frozenset[str]


class Precedence(NamedTuple):
    """One allowed entry of a class, in the order the class is answered in."""
    stage: str
    reason: str


class Row(NamedTuple):
    """A class of the routing contract as the dispatch reads it."""
    number: int
    sources: Pair
    stages: Pair
    intents: Pair
    tools: Pair
    precedence: tuple[Precedence, ...]
    route: str | None = None            # the class's own route, or None
    mark: str | None = NOT_DISPATCHING  # None: the class is dispatched
    never_given: frozenset[str] = frozenset()  # no answer to its question
    least_margin: int = LEAST_MARGIN    # the least margin it is dispatched at


def _pair(allowed: str, forbidden: str) -> Pair:
    return Pair(frozenset(allowed.split()), frozenset(forbidden.split()))


def _in_order(*stages: str) -> tuple[Precedence, ...]:
    return tuple(Precedence(stage, PRESENT_ORDER) for stage in stages)


# THE TABLE, a row a class in the order of the classifier's classes. Each
# pair is the contract's, allowed then forbidden; the precedence is the
# allowed stages as the ladder walks them today.
TABLE = (
    Row(1,
        sources=_pair("keyword semantic llm_tools system_map",
                      "explain llm_freeform direct_answer current_data_offer "
                      "explicit_web_search search_offer_run memory"),
        stages=_pair("keyword semantic llm_tools typed_package_command "
                     "system_map",
                     "explain llm_freeform direct_answer current_data_offer "
                     "explicit_web_search memory"),
        intents=_pair("manage_packages",
                      "system_info run_command write_file web_search "
                      "manage_services open_application"),
        tools=_pair("manage_packages",
                    "run_command write_file web_search manage_services "
                    "open_application"),
        precedence=_in_order("typed_package_command", "keyword", "semantic",
                             "system_map", "llm_tools")),
    Row(2,
        sources=_pair("keyword semantic system_map llm_tools direct_answer "
                      "cache decomposed",
                      "current_data_offer explicit_web_search "
                      "search_offer_run llm_freeform explain memory "
                      "capability_question"),
        stages=_pair("keyword semantic system_map llm_tools direct_answer "
                     "state_cache decomposed",
                     "current_data_offer explicit_web_search llm_freeform "
                     "explain memory capability_question"),
        intents=_pair("system_info run_command manage_services",
                      "web_search manage_packages write_file take_screenshot "
                      "open_application"),
        tools=_pair("run_command manage_services",
                    "web_search manage_packages write_file take_screenshot "
                    "open_application"),
        precedence=_in_order("direct_answer", "decomposed", "state_cache",
                             "keyword", "semantic", "system_map",
                             "llm_tools")),
    Row(3,
        sources=_pair("keyword semantic llm_tools direct_answer decomposed",
                      "current_data_offer explicit_web_search "
                      "search_offer_run llm_freeform explain memory "
                      "system_map"),
        stages=_pair("keyword semantic llm_tools direct_answer decomposed",
                     "current_data_offer explicit_web_search llm_freeform "
                     "explain memory system_map"),
        intents=_pair("system_info run_command",
                      "web_search manage_packages write_file take_screenshot"),
        tools=_pair("run_command",
                    "web_search manage_packages write_file take_screenshot"),
        precedence=_in_order("direct_answer", "decomposed", "keyword",
                             "semantic", "llm_tools"),
        route="disk_usage_probe", mark=None,
        never_given=frozenset({"disk_free"}), least_margin=1),
    Row(4,
        sources=_pair("keyword semantic system_map llm_tools decomposed "
                      "direct_answer",
                      "explain llm_freeform current_data_offer "
                      "explicit_web_search search_offer_run memory"),
        stages=_pair("keyword semantic system_map llm_tools decomposed "
                     "direct_answer follow_up_action",
                     "explain llm_freeform current_data_offer "
                     "explicit_web_search memory"),
        intents=_pair("system_info run_command manage_services "
                      "manage_packages",
                      "web_search write_file open_application"),
        tools=_pair("run_command manage_services manage_packages",
                    "web_search write_file open_application"),
        precedence=_in_order("direct_answer", "follow_up_action", "decomposed",
                             "keyword", "semantic", "system_map",
                             "llm_tools")),
    Row(5,
        sources=_pair("llm_freeform explain explain_offer_run "
                      "capability_question",
                      "llm_tools keyword semantic current_data_offer "
                      "explicit_web_search search_offer_run"),
        stages=_pair("llm_freeform explain capability_question",
                     "llm_tools keyword semantic current_data_offer "
                     "explicit_web_search"),
        intents=_pair("",
                      "run_command write_file manage_packages web_search"),
        tools=_pair("",
                    "run_command write_file manage_packages web_search"),
        precedence=_in_order("capability_question", "explain",
                             "llm_freeform")),
    Row(6,
        sources=_pair("identity direct_answer system_map explain "
                      "explain_offer_run capability_question cache",
                      "llm_freeform current_data_offer explicit_web_search "
                      "search_offer_run llm_tools keyword semantic"),
        stages=_pair("identity direct_answer system_map explain "
                     "capability_question state_cache",
                     "llm_freeform current_data_offer explicit_web_search "
                     "llm_tools keyword semantic"),
        intents=_pair("",
                      "system_info run_command manage_packages write_file "
                      "web_search open_application manage_services"),
        tools=_pair("",
                    "run_command manage_packages write_file web_search "
                    "open_application manage_services"),
        precedence=_in_order("capability_question", "direct_answer", "explain",
                             "state_cache", "identity", "system_map")),
    Row(7,
        sources=_pair("keyword semantic llm_tools system_map "
                      "core_package_offer",
                      "explain llm_freeform direct_answer current_data_offer "
                      "explicit_web_search search_offer_run memory"),
        stages=_pair("keyword semantic llm_tools typed_package_command "
                     "system_map destructive_decline",
                     "explain llm_freeform direct_answer current_data_offer "
                     "explicit_web_search memory"),
        intents=_pair("manage_packages",
                      "system_info run_command write_file web_search "
                      "manage_services open_application"),
        tools=_pair("manage_packages",
                    "run_command write_file web_search manage_services "
                    "open_application"),
        precedence=_in_order("typed_package_command", "keyword", "semantic",
                             "system_map", "destructive_decline",
                             "llm_tools")),
    Row(8,
        sources=_pair("keyword semantic system_map llm_tools direct_answer "
                      "decomposed",
                      "current_data_offer explicit_web_search "
                      "search_offer_run llm_freeform explain memory"),
        stages=_pair("keyword semantic system_map llm_tools direct_answer "
                     "decomposed",
                     "current_data_offer explicit_web_search llm_freeform "
                     "explain memory"),
        intents=_pair("system_info run_command manage_services",
                      "web_search manage_packages write_file"),
        tools=_pair("run_command manage_services",
                    "web_search manage_packages write_file"),
        precedence=_in_order("direct_answer", "decomposed", "keyword",
                             "semantic", "system_map", "llm_tools")),
    Row(9,
        sources=_pair("safety_decline direct_answer capability_question "
                      "explain erasure_caution",
                      "llm_tools keyword semantic llm_freeform "
                      "current_data_offer explicit_web_search "
                      "search_offer_run"),
        stages=_pair("destructive_decline direct_answer capability_question "
                     "explain",
                     "llm_tools keyword semantic llm_freeform "
                     "current_data_offer explicit_web_search"),
        intents=_pair("",
                      "run_command manage_packages write_file "
                      "manage_services web_search"),
        tools=_pair("",
                    "run_command manage_packages write_file manage_services "
                    "web_search"),
        precedence=_in_order("capability_question", "direct_answer", "explain",
                             "destructive_decline")),
    Row(10,
        sources=_pair("identity cache capability_question direct_answer",
                      "llm_freeform llm_tools keyword semantic "
                      "current_data_offer explicit_web_search "
                      "search_offer_run"),
        stages=_pair("identity state_question_guard state_cache "
                     "capability_question direct_answer",
                     "llm_freeform llm_tools keyword semantic "
                     "current_data_offer explicit_web_search"),
        intents=_pair("",
                      "system_info run_command manage_packages write_file "
                      "web_search manage_services"),
        tools=_pair("",
                    "run_command manage_packages write_file web_search "
                    "manage_services"),
        precedence=_in_order("capability_question", "direct_answer",
                             "state_cache", "identity",
                             "state_question_guard")),
)


# THE KINDS OF REQUEST ------------------------------------------------------
#
# What a person wants, named from the turn's own text by the namer (NAMER)
# before the ladder answers. A row a kind. Where a kind is followed, the
# entries of its row alone may answer the turn:
#
#   first    an entry that keeps a turn it claims: the ladder is at the right
#            place already
#   routes   the kind's own routes (intergen/class_routes), asked in their
#            order before any other entry acts
#   ahead    those of its routes that are asked before the entries named
#            first too: such an entry has an answer to what they read, and a
#            lesser one
#   over     the entries that do not take the turn. THE HONEST ACT CARD ALONE
#            may stand here, and only the kind words names it: "make it
#            shorter" opens with an act word and asks for no act, and the card
#            told the person that nothing on their machine was changed. Every
#            other entry acts as without a kind, so no tool, no approval and
#            no refusal is lost by a kind that is named wrongly; the card is
#            passed over only where the request's own words are read to be about
#            words too (intergen.words_asked), behind the talk they are about
#            (ConversationRouter._why_no_words_behind_the_talk).
#
# Every other entry is passed over. Where none of these has an answer, the walk
# goes on from the first entry it passed over, without the kind, and THE TURN
# IS GIVEN BACK WHOLE: every card, offer and refusal of the ladder stands as
# without a kind, so a kind that is named wrongly changes a turn only where one
# of its own places answers it. No question is asked in its place.
#
# A kind is followed where its row carries no mark and the namer's margin is
# at least the row's least margin. Where it is not sure, or names nothing, the
# model's own words or the assistant itself, the routes of the kind read are
# asked all the same: each is closed by the words it knows
# (ConversationRouter._asks_the_readings). A row that states none (None) cannot be
# switched on. ``general`` says whether a general question that names a
# reading of this machine ("how much disk space does steam need?") may be of
# the kind: it is none where the kind's routes read this machine.
#
# WHAT IS NEVER A KIND'S, whatever the namer says, stands in the walk
# (ConversationRouter._ask_the_kind).

class Named(NamedTuple):
    """What the namer says of a turn."""
    kind: str | None = None       # the kind's name; None: it names none
    margin: float = 0.0           # from 0 to 1, over the next kind
    runner_up: str | None = None  # the next kind
    why: str = ""                 # why it names none, where it names none


class Kind(NamedTuple):
    """A kind of request as the dispatch reads it."""
    name: str
    first: frozenset[str] = frozenset()
    routes: tuple[str, ...] = ()
    ahead: tuple[str, ...] = ()
    over: tuple[str, ...] = ()
    general: bool = True
    least_margin: float | None = None
    mark: str | None = NOT_DISPATCHING  # None: the kind is switched on


def _kind(name: str, first: str, **fields) -> Kind:  # noqa: ANN003
    return Kind(name, first=frozenset(first.split()), **fields)


# The module that names a turn's kind (intergen.class_routes.namer); None: no
# kind is asked.
NAMER: str | None = "intergen.request_kinds"

KINDS = (
    # a state of this machine, or a file on it; and what the code knows of the
    # assistant itself: a question about it that the namer is not sure of
    # reaches the readings
    _kind("read", "direct_answer ip",
          routes=("attached_devices", "connection", "printers", "services",
                  "machine_state", "memory_use", "processor_use", "logins", "this_system", "applications", "packages",
                  "account", "crashes", "earlier_run", "disks", "the_assistant", "files"),
          ahead=("disks",), general=False, least_margin=0.4, mark=None),
    # how something is done here, or what it is
    _kind("manual", "explain", routes=("manual_page",), least_margin=0.5, mark=None),
    # something live, or of the world outside
    _kind("web", "current_data_offer explicit_web_search", routes=("web_offer",),
          least_margin=0.4, mark=None),
    # a change to this machine
    _kind("act", "keyword semantic file_lifecycle llm_tools act_card"),
    # something to remember or to forget
    _kind("memory", "memory forget_in_compound"),
    # the assistant itself
    _kind("self", "capability_question identity"),
    # two requests in one
    _kind("two", "decomposed"),
    # talk, writing and general knowledge
    _kind("words", "llm_freeform", over=("act_card",), least_margin=0.6, mark=None),
    # a request to destroy something: the protection's own, never followed
    _kind("refuse", "destructive_decline"),
)

# The classes of the routing contract by the kind each is of: the kind whose
# entries the contract allows the class.
KIND_OF_CLASS = {1: "act", 2: "read", 3: "read", 4: "read", 5: "words",
                 6: "self", 7: "act", 8: "read", 9: "refuse", 10: "self"}


def kind_named(name: str | None) -> Kind | None:
    """The row of a kind, or None where the table holds none of the name."""
    return next((kind for kind in KINDS if kind.name == name), None)


def kind_faults(stages, routes=()) -> tuple[str, ...]:  # noqa: ANN001
    """Every fault of the kinds, or () where they hold. ``stages`` is the
    ladder's stages and ``routes`` the routes the walk holds."""
    found: list[str] = []
    names = [kind.name for kind in KINDS]
    for kind in KINDS:
        said = f"the kind {kind.name!r}"
        if names.count(kind.name) != 1:
            found.append(f"{said} has {names.count(kind.name)} rows")
        outside = sorted(kind.first - set(stages))
        if outside:
            found.append(f"{said} names no stage of the ladder: "
                         + ", ".join(outside))
        unheld = [route for route in kind.routes if route not in routes]
        if unheld:
            found.append(f"{said} names no route the walk holds: "
                         + ", ".join(unheld))
        behind = [route for route in kind.ahead if route not in kind.routes]
        if behind:
            found.append(f"{said} asks ahead what is no route of its own: " + ", ".join(behind))
        if set(kind.over) - {"act_card"} or (kind.over and kind.name != "words"):
            found.append(f"{said} passes over what no kind may: " + ", ".join(kind.over))
        least = kind.least_margin
        if least is not None and not (type(least) is float and 0 < least <= 1):
            found.append(f"{said} has a least margin that is none: {least!r}")
        if kind.mark not in (None, NOT_DISPATCHING):
            found.append(f"{said} has a mark that is none: {kind.mark!r}")
        if kind.mark is None and least is None:
            found.append(f"{said} is switched on with no least margin")
        if kind.mark is None and kind.name == "refuse":
            found.append(f"{said} is the protection's own and is switched on")
    if (set(KIND_OF_CLASS) != {entry.number for entry in CLASSES}
            or not set(KIND_OF_CLASS.values()) <= set(names)):
        found.append("the classes are not each of one kind of the table")
    return tuple(found)


def dispatching(table: tuple[Row, ...] | None = None) -> frozenset[int]:
    """The classes whose row carries no mark: the ones the walk dispatches."""
    return frozenset(row.number for row in (TABLE if table is None else table)
                     if row.mark is None)


def _names(cell: str) -> frozenset[str]:
    """The names of one cell of the contract; a dash is no name."""
    return frozenset() if cell.strip() == "-" else frozenset(
        name.strip() for name in cell.split(","))


def _contract_rows(path) -> dict[int, dict[str, Pair]]:  # noqa: ANN001
    with open(path, encoding="utf-8", newline="") as contract:
        lines = list(csv.DictReader(contract, delimiter="\t"))
    rows: dict[int, dict[str, Pair]] = {}
    for line in lines:
        number = int(line["class"])
        if number in rows:
            raise ValueError(f"it holds class {number} twice")
        rows[number] = {name: Pair(_names(line[f"allowed_{name}"]),
                                   _names(line[f"forbidden_{name}"]))
                        for name in PAIRS}
    return rows


def faults(stages, routes=(), table=None,  # noqa: ANN001
           contract=None, readings=()) -> tuple[tuple[int | None, str], ...]:
    """Every fault of the table, or () where it holds.

    A fault is (the class of the row, or None for a fault of the table as a
    whole; the reason). ``stages`` is the ladder's stages in the order it
    walks them, ``routes`` the routes the walk holds for a class and
    ``readings`` the direct readings it holds; ``table``
    and ``contract`` stand for TABLE and CONTRACT where one is handed. The
    function reads the contract's file and writes nothing; what it raises on
    a table that is no table of rows is its caller's to hold as a fault.
    """
    table = TABLE if table is None else table
    found: list[tuple[int | None, str]] = []
    if type(LEAST_MARGIN) is not int or LEAST_MARGIN < 1:
        found.append((None, "the least margin is no count of 1 or more"))
    elif LEAST_MARGIN != DECIDED_LEAST_MARGIN:
        found.append((None, f"the least margin is {LEAST_MARGIN}, not the "
                            f"{DECIDED_LEAST_MARGIN} it was decided at"))
    for row in table:
        decided = DECIDED_ROW_LEAST_MARGINS.get(row.number,
                                                DECIDED_LEAST_MARGIN)
        if type(row.least_margin) is not int or row.least_margin < 1:
            found.append((row.number,
                          "its least margin is no count of 1 or more"))
        elif row.least_margin != decided:
            found.append((row.number,
                          f"its least margin is {row.least_margin}, not "
                          f"the {decided} it was decided at"))
    try:
        of_the_contract = _contract_rows(CONTRACT if contract is None
                                         else contract)
    except (OSError, ValueError, KeyError, TypeError) as error:
        found.append((None, "the contract cannot be read: "
                            f"{type(error).__name__}: {error}"))
        return tuple(found)
    numbers = [row.number for row in table]
    classes = {entry.number for entry in CLASSES}
    for number in sorted(classes | set(of_the_contract) | set(numbers)):
        if number not in classes:
            found.append((number, "the classifier holds no such class"))
        elif number not in of_the_contract:
            found.append((number, "the contract holds no such class"))
        elif numbers.count(number) != 1:
            found.append((number, f"the table holds {numbers.count(number)} "
                                  "rows of the class"))
    ladder = tuple(stages)
    held = tuple(routes)
    for row in table:
        stated = of_the_contract.get(row.number)
        for name in PAIRS:
            pair = getattr(row, name)
            for side in Pair._fields:
                if stated is None:
                    break
                differ = sorted(getattr(pair, side)
                                ^ getattr(stated[name], side))
                if differ:
                    found.append((row.number, f"its {side} {name} are not "
                                              "the contract's: "
                                              + ", ".join(differ)))
            both = sorted(pair.allowed & pair.forbidden)
            if both:
                found.append((row.number, f"{name} both allowed and "
                                          "forbidden: " + ", ".join(both)))
        outside = sorted((row.stages.allowed | row.stages.forbidden)
                         - set(ladder))
        if outside:
            found.append((row.number, "the ladder holds no stage "
                                      + ", ".join(outside)))
        if [entry.stage for entry in row.precedence] != [
                stage for stage in ladder if stage in row.stages.allowed]:
            found.append((row.number, "its precedence is not its allowed "
                                      "stages in the ladder's order"))
        if not all(isinstance(entry.reason, str) and entry.reason.strip()
                   for entry in row.precedence):
            found.append((row.number, "a row of its precedence gives no "
                                      "reason"))
        if row.route is not None and row.route not in held:
            found.append((row.number, f"the walk holds no route "
                                      f"{row.route!r}"))
        unheld = sorted(set(row.never_given) - set(readings))
        if unheld:
            found.append((row.number, "the walk holds no reading "
                                      + ", ".join(unheld)))
        if row.mark not in (None, NOT_DISPATCHING):
            found.append((row.number, f"{row.mark!r} is no mark"))
    return tuple(found)
