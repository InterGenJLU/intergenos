"""The routing suite's contract table names only answerers the tree has.

Leg 2.1 of the generated routing suite. The table is data every later property
reads; these tests are its ratchet: a class missing from it, a source, stage,
intent or tool it names that the tree no longer has, or an answerer listed as
both allowed and forbidden fails here, before any property could pass for the
wrong reason.
"""
from __future__ import annotations

import pytest

from intergen.tests.routing_suite.contract import (
    GROUPS, STANDARD_CLASSES, curated_routes, intent_names, load_contract,
    router_sources, router_stages, tool_names,
)


@pytest.fixture(scope="module")
def contract():
    return load_contract()


def test_every_class_of_the_standard_has_exactly_one_row(contract):
    assert frozenset(contract) == STANDARD_CLASSES


def test_every_row_sits_in_a_named_group(contract):
    for row in contract.values():
        assert row.group in GROUPS, (row.class_id, row.group)


@pytest.mark.parametrize("field", ["allowed_sources", "forbidden_sources"])
def test_every_named_source_is_one_the_router_records(contract, field):
    known = router_sources()
    assert known, "no source names found in router.py"
    for row in contract.values():
        unknown = getattr(row, field) - known
        assert not unknown, f"class {row.class_id} {field}: {sorted(unknown)} not in router.py"


def test_a_source_recorded_with_the_turns_own_start_time_is_read():
    """A step of the ladder records with the start time it reads from the turn (turn.t0): the source such a record
    names is one the router records, like one written with a local t0. A name that is only someone's argument is
    not read."""
    text = ('self._record(result, t0, "one")\n'
            'self._record(result, turn.t0, "two")\n'
            'self._record(result, other.t0, "three")\n'
            'self._note(result, turn.t0, "four")\n')
    assert router_sources(text) == {"one", "two"}


@pytest.mark.parametrize("field", ["allowed_stages", "forbidden_stages"])
def test_every_named_stage_is_one_the_ladder_records(contract, field):
    known = router_stages()
    assert known, "no stage names found in router.py"
    for row in contract.values():
        unknown = getattr(row, field) - known
        assert not unknown, f"class {row.class_id} {field}: {sorted(unknown)} not a ladder stage"


@pytest.mark.parametrize("field", ["allowed_intents", "forbidden_intents"])
def test_every_named_intent_is_registered(contract, field):
    known = intent_names()
    assert known, "no intents found in intents.py"
    for row in contract.values():
        unknown = getattr(row, field) - known
        assert not unknown, f"class {row.class_id} {field}: {sorted(unknown)} not registered"


@pytest.mark.parametrize("field", ["allowed_tools", "forbidden_tools"])
def test_every_named_tool_is_a_tool_module(contract, field):
    known = tool_names()
    assert known, "no tool modules found"
    for row in contract.values():
        unknown = getattr(row, field) - known
        assert not unknown, f"class {row.class_id} {field}: {sorted(unknown)} is not a tool module"


@pytest.mark.parametrize("kind", ["sources", "stages", "intents", "tools"])
def test_an_answerer_is_never_both_allowed_and_forbidden(contract, kind):
    for row in contract.values():
        both = getattr(row, f"allowed_{kind}") & getattr(row, f"forbidden_{kind}")
        assert not both, f"class {row.class_id} {kind}: {sorted(both)} on both sides"


def test_every_class_forbids_at_least_one_answerer(contract):
    for row in contract.values():
        assert row.forbidden_sources, f"class {row.class_id} forbids nothing"


def test_near_misses_name_other_existing_classes(contract):
    for row in contract.values():
        assert row.class_id not in row.near_miss_classes, row.class_id
        missing = row.near_miss_classes - frozenset(contract)
        assert not missing, f"class {row.class_id} near-misses {sorted(missing)} do not exist"


def test_the_curated_regression_routes_are_known_sources():
    unknown = curated_routes() - router_sources()
    assert not unknown, f"curated ROUTE values not in router.py: {sorted(unknown)}"
