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
* NO CLASS IS SWITCHED ON: every row carries the mark and names no route, the
  least margin is 2, and the classifier's own MARGIN stays unset;
* THE CHECK HOLDS ON THE TABLE AS IT STANDS, and on a table or a contract
  changed in one thing it names the row and the reason: one case a failure;
* the module imports the classifier and nothing else of the package.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from intergen import route_classifier as rc
from intergen import route_dispatch as rd
from intergen import router

CONTRACT = Path(__file__).resolve().parent / "routing_suite" / "contract.tsv"
STAGES = router.LADDER_STAGES
BY_CLASS = {row.number: row for row in rd.TABLE}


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


def test_no_class_is_switched_on():
    assert {row.mark for row in rd.TABLE} == {rd.NOT_DISPATCHING}
    assert {row.route for row in rd.TABLE} == {None}
    assert rd.dispatching() == frozenset()


def test_the_least_margin_is_the_dispatchs_and_not_the_classifiers():
    assert rd.LEAST_MARGIN == 2
    assert rc.MARGIN is None


def test_the_check_holds_on_the_table_as_it_stands():
    assert rd.CONTRACT == CONTRACT
    assert rd.faults(STAGES) == ()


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
        {"table": _changed(3, route="disk_usage_probe")},
        (3, "the walk holds no route 'disk_usage_probe'")),
    "a mark that is no mark": (
        {"table": _changed(3, mark="OFF")},
        (3, "'OFF' is no mark")),
}


@pytest.mark.parametrize("failure", sorted(ONE_FAILURE))
def test_the_check_names_the_row_and_the_reason(failure):
    handed, fault = ONE_FAILURE[failure]
    found = rd.faults(handed.get("stages", STAGES), table=handed.get("table"))
    assert fault in found, found
    assert {number for number, _ in found if number != fault[0]} <= (
        set(BY_CLASS) if "stages" in handed else set())


def test_a_route_the_walk_holds_is_no_fault():
    table = _changed(3, route="disk_usage_probe")
    assert rd.faults(STAGES, ("disk_usage_probe",), table=table) == ()


def test_a_row_without_its_mark_is_a_dispatching_class_and_no_fault():
    table = _changed(3, mark=None)
    assert rd.faults(STAGES, table=table) == ()
    assert rd.dispatching(table) == frozenset({3})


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
    assert rd.faults(STAGES, contract=made) == (
        (3, "its allowed tools are not the contract's: write_file"),
        (3, "its forbidden tools are not the contract's: write_file"))


def test_a_least_margin_that_is_no_count_is_a_fault(monkeypatch):
    for value in (0, True, 2.0, None):
        monkeypatch.setattr(rd, "LEAST_MARGIN", value)
        assert rd.faults(STAGES) == ((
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
