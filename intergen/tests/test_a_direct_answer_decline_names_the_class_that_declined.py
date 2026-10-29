# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A direct-answer class that matched and ran nothing says so on the row.

A direct-answer class that matches a question can decline it without running
anything: a memory question scoped to one program, a bare "And memory?" with
no question before it, a probe whose command this machine does not have, an
ordinal question about a turn the conversation does not hold, a battery whose
reading failed, a security question none of whose readings could be taken.
The first four classes wrote their verdict to the glass and the last two
wrote none; the stage's declined row read no verdict, and read "no direct-
answer class matched" whenever no probe ran, so the record denied the match.

THE TEST THAT FINDS THIS CLASS: each of those questions on the bus and the
panel, read on the direct_answer row of the turn's path against the class's
own glass verdict. The control: a question no class matches, whose row still
reads "no direct-answer class matched".
"""
from __future__ import annotations

import json

import pytest

import intergen.tests.test_both_surfaces_send_the_model_the_same_request as bs
from intergen.interfaces.types import ToolResult
from intergen.tests.test_a_failed_probe_is_recorded_and_answered import (
    _last_path)
from intergen.tools.run_command import RunCommandTool

pytestmark = pytest.mark.reaches_a_server_it_starts_itself
state = bs.state

NO_CLASS = "no direct-answer class matched"


@pytest.fixture
def shipped_registry(monkeypatch):
    """The shipped ToolRegistry, with run_command's own body stubbed, so a
    stage after the direct answer that dispatches runs nothing on the machine."""
    def execute(self, arguments):
        return ToolResult(call_id="", name="run_command", success=True,
                          content="ok")
    monkeypatch.setattr(RunCommandTool, "execute", execute)
    real = bs._router

    def with_the_shipped_registry(case, root, capture, *lane):
        router, registry, cache, assemblies = real(case, root, capture, *lane)
        del registry.execute  # the harness's refusing mock; the class's runs
        return router, registry, cache, assemblies

    monkeypatch.setattr(bs, "_router", with_the_shipped_registry)


def _class_verdicts(root):
    rows = [json.loads(line) for line in
            (root / "state" / "intergen" / "glass.jsonl").read_text().splitlines()]
    return [r["detail"] for r in rows
            if r.get("phase") == "decision" and r.get("event") == "direct_answer"]


def _row(surface, question, state):
    case = bs.Case("direct_answer_decline", question, "", "", locked=True)
    (bs.console if surface == "console" else bs.panel)(case, state)
    path = _last_path(state)
    return next((r for r in path.get("ladder", [])
                 if r.get("stage") == "direct_answer"), {})


CASES = [
    pytest.param("how much memory is used by firefox",
                 "declined_scoped_below_the_machine", None, id="scoped_below"),
    pytest.param("And memory?", "declined_no_resource_antecedent", None,
                 id="no_antecedent"),
    pytest.param("how long has this machine been up", "probe_unavailable",
                 "no_command", id="probe_unavailable"),
    pytest.param("what was my first question", "declined_no_such_turn", None,
                 id="no_such_turn"),
    pytest.param("what's my battery level", "probe_unavailable",
                 "no_battery_reading", id="battery_unread"),
    pytest.param("how secure is my machine?", "probe_unavailable",
                 "no_posture_reading", id="posture_list_unread"),
]


@pytest.mark.parametrize("question, verdict, condition", CASES)
@pytest.mark.parametrize("surface", ["console", "panel"])
def test_a_class_that_matched_and_ran_nothing_says_so(
        surface, question, verdict, condition, shipped_registry, state,
        monkeypatch):
    import intergen.router as router_module
    read = []  # the readings a class without a verdict of its own took

    def unread(*_args):
        read.append(condition)
        return None
    if condition in ("no_command", "no_posture_reading"):
        monkeypatch.setattr(router_module, "_readonly_command_available",
                            lambda command: False)
    if condition == "no_battery_reading":
        # The sysfs read failed: _read_battery_state's None.
        monkeypatch.setattr(router_module.ConversationRouter,
                            "_read_battery_state", unread)
    if condition == "no_posture_reading":
        # No reading can be taken and no probe runs: the dispatched readings
        # find no command, and the read ones read nothing.
        for name in ("_posture_secure_boot", "_posture_apparmor",
                     "_posture_pending_updates", "_posture_render_listeners"):
            monkeypatch.setattr(router_module, name, unread)
    row = _row(surface, question, state)
    verdicts = _class_verdicts(state)
    problems = []
    if condition in ("no_battery_reading", "no_posture_reading") and not read:
        problems.append("the case did not reach the class: no reading was taken")
    if [v.get("verdict") for v in verdicts] != [verdict]:
        problems.append(f"the class recorded {verdicts!r}, not the verdict "
                        f"{verdict!r}")
    if row.get("outcome") != "declined":
        problems.append(f"the direct_answer row is {row.get('outcome')}")
    reason = row.get("reason") or ""
    if reason == NO_CLASS or verdict not in reason:
        problems.append(f"the row's reason does not word the class's verdict "
                        f"{verdict!r}: {reason!r}")
    if row.get("verdicts") != verdicts:
        problems.append(f"the row carries {row.get('verdicts')!r}; the class "
                        f"wrote {verdicts!r}")
    if row.get("tool_calls"):
        problems.append(f"the row names calls nothing ran: {row['tool_calls']}")
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("surface", ["console", "panel"])
def test_the_control_a_question_no_class_matches(surface, shipped_registry,
                                                 state):
    row = _row(surface, "tell me a joke", state)
    assert _class_verdicts(state) == []
    assert row.get("outcome") == "declined", row
    assert row.get("reason") == NO_CLASS, row
    assert not row.get("verdicts"), row
