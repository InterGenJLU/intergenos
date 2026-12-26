# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A pending update check and its result each stand on their own."""
from unittest.mock import Mock

import pytest

from intergen.decomposer import DecomposedQuery
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import AnswerLinkage, RouteResult, ToolCall, ToolResult
from intergen.safety import stopped_state_reply, stopped_subjects
from intergen.tests.whole_exchange_on_this_machine import (
    UPDATES, router_without_a_model, this_machine)


CHECKS = (
    "check for updates", "check for available updates", "check for package updates",
    "show pending updates", "are there any updates", "are there updates waiting",
    "do I have pending updates", "which packages are out of date",
    "what needs upgrading", "what updates are available",
)


def _first(part, kind):
    if kind == "record":
        rows = stopped_subjects(part)[0]
        row = next(row for row in rows if row[4] == "posture:pending-updates")
        return RouteResult(text=stopped_state_reply([(row, ("", UPDATES))], request=part),
                           handled=True, source="llm_freeform", used_llm=True,
                           answer_linkage=AnswerLinkage(kind="code", renderer="state_claim_screen"))
    if kind == "held":
        return RouteResult(text="Check for updates now?", source="keyword", handled=True,
                           answer_linkage=AnswerLinkage(kind="code", renderer="held_call_offer"))
    read = kind == "file"
    cmd = "cat /var/lib/pkm/available-updates.json" if read else "pkm check-updates"
    call = ToolCall(name="run_command", arguments={"command": cmd},
                    call_id="check", source_of_request=Provenance.USER_IMPLIED)
    result = ToolResult(call_id="check", name=call.name, success=read, executed=read,
                        content='{"updates":[]}' if read else "No approval available.")
    return RouteResult(text="No updates were found." if read else "Nothing ran.",
                       source="llm_tools", handled=True, used_llm=True,
                       tool_calls=[call], tool_results=[result],
                       answer_linkage=AnswerLinkage(kind="dispatch" if read else "code",
                                                    tool=call.name, call_id="check",
                                                    renderer="llm_synth" if read else "gate_refusal"))


@pytest.mark.parametrize("first", CHECKS)
@pytest.mark.parametrize("kind", ["record", "file", "held", "refused"])
def test_the_summary_keeps_the_first_outcome(first, kind):
    router = router_without_a_model(locked=kind == "record")
    original = _first(first, kind)
    for second in ("write a brief summary", "write a summary of Hamlet", "show the raw output"):
        independent = second != "write a brief summary"
        other = RouteResult(text="Second answer", source="llm_freeform", handled=True)
        router._route_single = Mock(side_effect=[original, other])
        split = DecomposedQuery(True, 2, True, [first, second])
        with this_machine(router, route=True):
            reply = router._handle_compound(first + " and " + second, split)
        assert [c.args[0] for c in router._route_single.call_args_list] == (
            [first, second] if independent else [first])
        assert reply.tool_calls == original.tool_calls
        assert reply.tool_results == original.tool_results
        if independent:
            assert reply.text.endswith(other.text)
        else:
            assert reply.text == original.text
            assert reply.answer_linkage == original.answer_linkage
