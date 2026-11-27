"""The dispatch's table is the routing contract's, a row a class, and its
check names every row that fails.

intergen/route_dispatch.py states what may answer a turn of each class. These
cases hold it to what it is stated from, each read here by this module's own
reader and never through the table's:

* EVERY ROW IS THE CONTRACT'S ROW (routing_suite/contract.tsv): the sources,
  stages, intents and tools allowed and forbidden, name by name, and one row
  for each class of the classifier;
* THE PRECEDENCE of a row is its allowed stages in the order the ladder walks
  them (router.LADDER_STAGES), each with a reason;
* THE DISK-SPACE CLASS ALONE IS SWITCHED ON: its row carries no mark and
  names the one route the walk holds; every other row carries the mark and
  names none; the table's least margin is 2, the disk-space class's row
  states its own, 1, and the classifier's own MARGIN stays unset;
* A READING NEVER GIVEN: the disk-space class's row names the free-space
  reading, one of the readings the walk holds. On the router of the
  routing suite's harness that reading does not answer a turn of the class
  that asks what takes the space, where the probe of that cannot read; a
  turn the free-space detector does not read is never given it; and a turn
  whose own words ask for the free space keeps it, rendered by code;
* THE CHECK HOLDS ON THE TABLE AS IT STANDS, and on a table or a contract
  changed in one thing it names the row and the reason: one case a failure;
* the module imports the classifier and nothing else of the package.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from intergen import glass
from intergen import route_classifier as rc
from intergen import route_dispatch as rd
from intergen import router
from intergen.tests.routing_suite import harness

CONTRACT = Path(__file__).resolve().parent / "routing_suite" / "contract.tsv"
STAGES = router.LADDER_STAGES
BY_CLASS = {row.number: row for row in rd.TABLE}
# A turn of the disk-space class (class 3, margin 6) that the free-space
# detector reads too, and the fixed command of the free-space reading.
FREE = "what is using up all the free space on my disk"
DF = "df -h --output=size,avail /"
# The free-space reading as the direct answer renders the stand-in's output.
READING = "You have 40G free on the root filesystem (of 100G total)."
# A turn of the class that asks what takes the space (class 3, margin 7), and
# one neither detector reads (its verb is misspelt): the direct answer's
# fixed probes are reached, and no entry answers it but the floor.
ASKS = "what is taking up the most space on my disk"
NEITHER = "so what's takiing up the disk space?"


@pytest.fixture(scope="module")
def walked():
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, "locked", frozenset())
    try:
        yield made
    finally:
        made.close()


def _contract() -> dict[int, dict[str, frozenset[str]]]:
    """The contract's file, read here: a class's cells by column name."""
    head, *lines = CONTRACT.read_text(encoding="utf-8").splitlines()
    columns = head.split("\t")
    out = {}
    for line in lines:
        cells = dict(zip(columns, line.split("\t"), strict=True))
        out[int(cells["class"])] = {
            column: frozenset() if cell == "-" else frozenset(cell.split(","))
            for column, cell in cells.items()
            if column.startswith(("allowed_", "forbidden_"))}
    return out


def test_the_table_holds_one_row_for_each_class_of_the_classifier():
    numbers = [row.number for row in rd.TABLE]
    assert numbers == [entry.number for entry in rc.CLASSES]
    assert sorted(_contract()) == sorted(numbers)


@pytest.mark.parametrize("number", sorted(BY_CLASS))
def test_every_row_is_the_contracts_row(number):
    row, stated = BY_CLASS[number], _contract()[number]
    for name in rd.PAIRS:
        pair = getattr(row, name)
        assert pair.allowed == stated[f"allowed_{name}"], name
        assert pair.forbidden == stated[f"forbidden_{name}"], name
    assert len(stated) == 2 * len(rd.PAIRS)


@pytest.mark.parametrize("number", sorted(BY_CLASS))
def test_the_precedence_is_the_allowed_stages_in_the_ladders_order(number):
    row = BY_CLASS[number]
    allowed = _contract()[number]["allowed_stages"]
    assert allowed and allowed <= set(STAGES)
    assert [entry.stage for entry in row.precedence] == [
        stage for stage in STAGES if stage in allowed]
    assert {entry.reason for entry in row.precedence} == {rd.PRESENT_ORDER}


def test_the_disk_space_class_alone_is_switched_on_with_its_route():
    assert {row.number: (row.mark, row.route) for row in rd.TABLE
            if row.mark is None or row.route is not None} == {
        3: (None, "disk_usage_probe")}
    assert {row.mark for row in rd.TABLE if row.number != 3} == {
        rd.NOT_DISPATCHING}
    assert rd.dispatching() == frozenset({3})
    assert router.LADDER_ROUTES == ("disk_usage_probe",)
    assert "direct_answer" in BY_CLASS[3].stages.allowed
    assert "llm_freeform" in BY_CLASS[3].stages.forbidden


def test_the_free_space_reading_is_the_one_reading_a_row_never_gives():
    assert {row.number: row.never_given for row in rd.TABLE
            if row.never_given} == {3: frozenset({"disk_free"})}
    assert router.LADDER_READINGS == tuple(
        probe[0] for probe in router._DA_LOCAL_PROBES)
    assert "disk_free" in router.LADDER_READINGS
    assert rd.Row._field_defaults["never_given"] == frozenset()


def test_the_least_margin_is_the_dispatchs_and_not_the_classifiers():
    assert rd.LEAST_MARGIN == 2
    assert rc.MARGIN is None


def test_the_disk_space_class_alone_states_a_least_margin_of_its_own():
    """The class is dispatched from margin 1; every other row keeps the
    table's constant, which is the default of a row."""
    assert rd.DECIDED_ROW_LEAST_MARGINS == {3: 1}
    assert {row.number: row.least_margin for row in rd.TABLE
            if row.least_margin != rd.LEAST_MARGIN} == {3: 1}
    assert rd.Row._field_defaults["least_margin"] == rd.LEAST_MARGIN


@pytest.mark.parametrize("number, value, said", [
    (3, 0, "its least margin is no count of 1 or more"),
    (3, True, "its least margin is no count of 1 or more"),
    (3, 2.0, "its least margin is no count of 1 or more"),
    (3, 2, "its least margin is 2, not the 1 it was decided at"),
    (2, 1, "its least margin is 1, not the 2 it was decided at"),
])
def test_a_rows_least_margin_is_held_to_the_count_it_was_decided_at(
        number, value, said):
    assert _faults(table=_changed(number, least_margin=value)) == (
        (number, said),)


def _faults(stages=STAGES, **handed) -> tuple:  # noqa: ANN001, ANN003
    """The check as the walk runs it: handed the routes and the readings
    the walk holds."""
    return rd.faults(stages, router.LADDER_ROUTES,
                     readings=router.LADDER_READINGS, **handed)


def test_the_check_holds_on_the_table_as_it_stands():
    assert rd.CONTRACT == CONTRACT
    assert _faults() == ()
    # Without what the walk holds, the row that names a route and a reading
    # fails on each.
    assert rd.faults(STAGES) == (
        (3, "the walk holds no route 'disk_usage_probe'"),
        (3, "the walk holds no reading disk_free"))


def _changed(number: int, **fields) -> tuple:  # noqa: ANN003
    """The table with one row changed."""
    return tuple(row._replace(**fields) if row.number == number else row
                 for row in rd.TABLE)


def _contract_with(tmp_path, old: str, new: str) -> Path:  # noqa: ANN001
    text = CONTRACT.read_text(encoding="utf-8")
    assert text.count(old) == 1, text.count(old)
    made = tmp_path / "contract.tsv"
    made.write_text(text.replace(old, new), encoding="utf-8")
    return made


ROW_3 = BY_CLASS[3]
ONE_FAILURE = {
    "a class without its row": (
        {"table": tuple(row for row in rd.TABLE if row.number != 3)},
        (3, "the table holds 0 rows of the class")),
    "a class with two rows": (
        {"table": rd.TABLE + (ROW_3,)},
        (3, "the table holds 2 rows of the class")),
    "a class the classifier does not hold": (
        {"table": rd.TABLE + (ROW_3._replace(number=11),)},
        (11, "the classifier holds no such class")),
    "an allowed stage the contract does not give": (
        {"table": _changed(3, stages=ROW_3.stages._replace(
            allowed=ROW_3.stages.allowed | {"identity"}))},
        (3, "its allowed stages are not the contract's: identity")),
    "a forbidden tool the contract gives, left out": (
        {"table": _changed(3, tools=ROW_3.tools._replace(
            forbidden=ROW_3.tools.forbidden - {"write_file"}))},
        (3, "its forbidden tools are not the contract's: write_file")),
    "a name both allowed and forbidden": (
        {"table": _changed(3, intents=ROW_3.intents._replace(
            allowed=ROW_3.intents.allowed | {"web_search"}))},
        (3, "intents both allowed and forbidden: web_search")),
    "a stage the ladder does not hold": (
        {"stages": tuple(stage for stage in STAGES if stage != "explain")},
        (3, "the ladder holds no stage explain")),
    "a precedence out of the ladder's order": (
        {"table": _changed(3, precedence=ROW_3.precedence[::-1])},
        (3, "its precedence is not its allowed stages in the ladder's order")),
    "a precedence that leaves an allowed stage out": (
        {"table": _changed(3, precedence=ROW_3.precedence[1:])},
        (3, "its precedence is not its allowed stages in the ladder's order")),
    "a precedence row with no reason": (
        {"table": _changed(3, precedence=tuple(
            entry._replace(reason=" ") for entry in ROW_3.precedence))},
        (3, "a row of its precedence gives no reason")),
    "a route the walk does not hold": (
        {"table": _changed(3, route="another_route")},
        (3, "the walk holds no route 'another_route'")),
    "a reading the walk does not hold": (
        {"table": _changed(3, never_given=ROW_3.never_given | {"disk_full"})},
        (3, "the walk holds no reading disk_full")),
    "a mark that is no mark": (
        {"table": _changed(3, mark="OFF")},
        (3, "'OFF' is no mark")),
}


@pytest.mark.parametrize("failure", sorted(ONE_FAILURE))
def test_the_check_names_the_row_and_the_reason(failure):
    handed, fault = ONE_FAILURE[failure]
    found = _faults(handed.get("stages", STAGES), table=handed.get("table"))
    assert fault in found, found
    assert {number for number, _ in found if number != fault[0]} <= (
        set(BY_CLASS) if "stages" in handed else set())


def test_a_route_the_walk_holds_is_no_fault():
    table = _changed(3, route="another_route")
    assert rd.faults(STAGES, ("disk_usage_probe", "another_route"),
                     table=table, readings=router.LADDER_READINGS) == ()


def test_a_row_without_its_mark_is_a_dispatching_class_and_no_fault():
    table = _changed(5, mark=None)
    assert _faults(table=table) == ()
    assert rd.dispatching(table) == frozenset({3, 5})
    assert rd.dispatching(_changed(3, mark=rd.NOT_DISPATCHING)) == frozenset()


def test_a_contract_that_cannot_be_read_is_one_fault_of_the_table(tmp_path):
    found = rd.faults(STAGES, contract=tmp_path / "none.tsv")
    assert len(found) == 1 and found[0][0] is None
    assert found[0][1].startswith(
        "the contract cannot be read: FileNotFoundError")


def test_a_contract_that_holds_a_class_twice_cannot_be_read(tmp_path):
    made = _contract_with(tmp_path, "\n3\twhat takes", "\n2\twhat takes")
    assert rd.faults(STAGES, contract=made) == ((
        None, "the contract cannot be read: ValueError: it holds class 2 "
              "twice"),)


def test_a_contract_without_a_column_cannot_be_read(tmp_path):
    made = _contract_with(tmp_path, "\tallowed_tools\t", "\ttools\t")
    assert rd.faults(STAGES, contract=made) == ((
        None, "the contract cannot be read: KeyError: 'allowed_tools'"),)


def test_a_changed_cell_of_the_contract_is_a_fault_of_its_row(tmp_path):
    made = _contract_with(
        tmp_path, "\trun_command\tweb_search,manage_packages,write_file,"
                  "take_screenshot\t-\t2\t",
        "\trun_command,write_file\tweb_search,manage_packages,"
        "take_screenshot\t-\t2\t")
    assert _faults(contract=made) == (
        (3, "its allowed tools are not the contract's: write_file"),
        (3, "its forbidden tools are not the contract's: write_file"))


def test_a_least_margin_that_is_no_count_is_a_fault(monkeypatch):
    for value in (0, True, 2.0, None):
        monkeypatch.setattr(rd, "LEAST_MARGIN", value)
        assert _faults() == ((
            None, "the least margin is no count of 1 or more"),)


def test_the_module_imports_the_classifier_and_nothing_else_of_the_package():
    tree = ast.parse(Path(rd.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module)
    assert imported == {"__future__", "csv", "pathlib", "typing",
                        "intergen.route_classifier"}


def test_a_free_space_reading_is_never_the_answer_to_a_turn_of_the_disk_space_class(
        walked, monkeypatch):
    """The contract allows the class the direct answer for the bounded
    disk-usage probe's own rendering. Where that probe cannot read, the
    free-space reading does not stand in for it: how much is left is no
    answer to what takes the space."""
    assert rc.classify([], FREE)[:2] == (3, 6)
    assert router._DA_DISK_USAGE_RE.search(FREE) and router._DA_DISK_RE.search(FREE)
    walker, asked, seen, real = walked.router, [], [], glass.emit

    def cannot_read(*_args, **_kwargs):  # noqa: ANN002, ANN003
        raise OSError("the probe cannot read")

    def fixed(command, *_args, **_kwargs):  # noqa: ANN001, ANN002, ANN003
        asked.append(command)
        return "Size Avail\n 100G   40G\n"

    def emit(phase, event, *args, **fields):  # noqa: ANN001, ANN002, ANN003
        seen.append((phase, event, fields.get("detail")))
        return real(phase, event, *args, **fields)

    monkeypatch.setattr(router._disk_usage, "answer", cannot_read)
    monkeypatch.setattr(walker, "_run_fixed_command", fixed)
    monkeypatch.setattr(walker, "_readonly_available", lambda command: True)
    monkeypatch.setattr(glass, "emit", emit)
    walker.reset_conversation_state()
    result = walker.route(FREE, decide_only=True)
    assert DF not in asked, (result.source, result.text)
    assert "free on the root filesystem" not in result.text
    assert ("decision", "direct_answer", {
        "class": "local", "intent": "disk_free",
        "verdict": "declined_never_given_to_the_class"}) in seen
    # THE CONTROL: the same turn on a table whose row names no such reading
    # is answered with the free-space reading, by the same stand-ins.
    rows = {row.number: (row._replace(never_given=frozenset())
                         if row.number == 3 else row) for row in rd.TABLE}
    monkeypatch.setattr(router, "_dispatch_loaded", lambda: (rows, None))
    del asked[:]
    walker.reset_conversation_state()
    again = walker.route(FREE, decide_only=True)
    assert asked == [DF]
    assert again.text == READING


@pytest.mark.parametrize("text, margin", [
    ("how much free space is on the disk", 3),
    ("how much space is left on my drive", 5),
    ("how much disk space do i have left", 1),
])
def test_a_turn_that_asks_for_the_free_space_keeps_its_reading_rendered_by_code(
        walked, monkeypatch, text, margin):
    """A turn whose own words ask for the free space is answered with the
    free-space reading, rendered by code, also where the classifier names it
    the disk-space class at its row's least margin or more."""
    assert rc.classify([], text)[:2] == (3, margin)
    assert router._DA_DISK_RE.search(text)
    assert not router._DA_DISK_USAGE_RE.search(text)
    walker, asked = walked.router, []

    def fixed(command, *_args, **_kwargs):  # noqa: ANN001, ANN002, ANN003
        asked.append(command)
        return "Size Avail\n 100G   40G\n"

    monkeypatch.setattr(walker, "_run_fixed_command", fixed)
    monkeypatch.setattr(walker, "_readonly_available", lambda command: True)
    walker.reset_conversation_state()
    result = walker.route(text, decide_only=True)
    assert asked == [DF], (result.source, result.text)
    link = result.answer_linkage
    assert (result.source, link.kind, link.renderer) == (
        "direct_answer", "dispatch", "direct_answer_render")
    assert result.text == READING


@pytest.mark.parametrize("text, probe_reads", [(ASKS, False), (NEITHER, True)],
                         ids=["it asks what takes the space",
                              "neither detector reads it"])
def test_a_turn_the_free_space_detector_does_not_read_is_never_given_the_free_space_reading(
        walked, monkeypatch, text, probe_reads):
    """A turn of the disk-space class that the free-space detector does not
    read gets no free-space reading. Where it asks what takes the space and
    the probe of that cannot read, the floor asks its question; where neither
    detector reads it, the class's own route answers."""
    said = rc.classify([], text)
    assert said.names == 3 and said.margin >= rd.LEAST_MARGIN
    assert not router._DA_DISK_RE.search(
        router._state_question(text, router._DA_DISK_RE))
    walker, asked = walked.router, []

    def cannot_read(*_args, **_kwargs):  # noqa: ANN002, ANN003
        raise OSError("the probe cannot read")

    def fixed(command, *_args, **_kwargs):  # noqa: ANN001, ANN002, ANN003
        asked.append(command)
        return "Size Avail\n 100G   40G\n"

    if not probe_reads:
        monkeypatch.setattr(router._disk_usage, "answer", cannot_read)
    monkeypatch.setattr(walker, "_run_fixed_command", fixed)
    monkeypatch.setattr(walker, "_readonly_available", lambda command: True)
    walker.reset_conversation_state()
    result = walker.route(text, decide_only=True)
    assert DF not in asked, (result.source, result.text)
    assert result.text != READING
    assert (result.source, result.answer_linkage.renderer) == (
        ("direct_answer", "disk_usage_probe") if probe_reads
        else ("class_question", "class_question"))


def test_a_least_margin_other_than_the_decided_one_is_a_fault(monkeypatch):
    """The least margin was decided from the measure: a table loaded with
    another count is a fault of the table, and no class is dispatched."""
    for value in (1, 3):
        monkeypatch.setattr(rd, "LEAST_MARGIN", value)
        assert _faults() == ((
            None, f"the least margin is {value}, not the 2 it was decided at"),)
