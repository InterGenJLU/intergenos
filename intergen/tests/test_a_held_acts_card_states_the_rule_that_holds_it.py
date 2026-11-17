# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A held act's card states the rule that holds it.

THE DEFECT. The behavior matrix runs a change in the person's own account on
their direct ask ("Behavior matrix: user_scope_state_changing + user_direct =
execute."), and the registry holds some of those acts anyway: a command that
can start a program or change the person's own files, a write to a file in
their home and a change to their own services, each run in the person's own
process after a card; and every privileged act, which waits for approval and
the administrator password. The card's "Gate reason:" was the matrix's cell, so
a card that holds the act said the gate would execute it. The result told when
no card can be shown said the same.

THE RULE PINNED HERE. When the matrix would run the act and another rule holds
it, the card states that rule, never the matrix's cell; when the matrix holds
the act, its own reason stands. Fired through the registry's own execute, every
tool's execute and the privileged dispatch recorders, the review a recorder.
"""

from __future__ import annotations

import subprocess

import pytest

from intergen import tool_registry
from intergen.interfaces.provenance import ConversationTrustState, IngressTracker, Provenance
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.scanner.policy import ScannerPolicy
from intergen.tool_registry import ToolRegistry

HELD_COMMAND = ("Held: a command that can start a program or change your own files, "
                "repositories or processes runs only after you see it, and runs as you.")
HELD_WRITE = "Held: a change to a file in your own home is made only after you see it, and is made as you."
HELD_SERVICES = "Held: a change to your own services is made only after you see it, and is made as you."
HELD_ADMIN = ("Held: this action runs as administrator, so it waits for your approval, "
              "and then the system asks for your password.")
UNIT = "notes-sync.service"


def _manager(args, *a, **kw):
    """The person's own service manager, answering only for UNIT."""
    argv = [str(x) for x in args]
    if argv and argv[0].endswith("systemctl") and "show" in argv:
        return subprocess.CompletedProcess(argv, 0, "loaded\n" if argv[-1] in (UNIT, UNIT[:-8]) else
                                           "not-found\n", "")
    if argv and argv[0].endswith("systemctl") and "list-unit-files" in argv:
        return subprocess.CompletedProcess(argv, 0, f"{UNIT} enabled enabled\n", "")
    raise OSError("a command this case's manager does not answer, refused")


@pytest.fixture
def registry(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    reg = ToolRegistry(scanner_policy=ScannerPolicy())
    reg.discover_tools()
    reg.ran = []
    for name, tool in reg._tools.items():
        def record(arguments, _name=name):
            reg.ran.append(_name)
            return ToolResult(call_id="c", name=_name, content="(recorded)", success=True)
        tool.execute = record

    def dispatch(_self, call, tool_name, arguments, token):
        reg.ran.append(f"{tool_name} as root")
        return ToolResult(call_id=call.call_id, name=tool_name, content="(root)", success=True)

    monkeypatch.setattr(ToolRegistry, "_dispatch_via_pkexec", dispatch)
    monkeypatch.setattr(tool_registry, "mint_token", lambda *a, **k: "stand-in-token")
    monkeypatch.setattr(subprocess, "run", _manager)
    return reg


def card_reason(reg, name, arguments, provenance=Provenance.USER_DIRECT):
    """The reason the card is handed, and the result, for one call."""
    cards = []

    def review(call, decision):
        cards.append(decision)
        return "deny"

    call = ToolCall(name=name, arguments=arguments, call_id="c", source_of_request=provenance)
    result = reg.execute(call, ingress_tracker=IngressTracker(), trust_state=ConversationTrustState(),
                         review_callback=review)
    assert len(cards) == 1, (result.outcome, result.content)
    return cards[0].reason


@pytest.mark.parametrize("name, arguments, sentence", [
    ("run_command", {"command": "/usr/bin/touch notes"}, HELD_COMMAND),
    ("write_file", {"path": "~/a-note.txt", "content": "x"}, HELD_WRITE),
    ("manage_services", {"action": "restart", "service": UNIT, "user_mode": True}, HELD_SERVICES),
    ("manage_packages", {"action": "install", "package": "hello"}, HELD_ADMIN),
], ids=["a held command", "a write in the persons home", "a change to their own services",
        "a privileged act"])
def test_the_card_states_the_hold_never_the_matrixs_execute(registry, name, arguments, sentence):
    reason = card_reason(registry, name, arguments)
    assert reason == sentence
    assert "= execute" not in reason
    assert registry.ran == []


def test_the_result_told_without_a_card_states_the_hold(registry):
    call = ToolCall(name="run_command", arguments={"command": "/usr/bin/touch notes"}, call_id="c",
                    source_of_request=Provenance.USER_DIRECT)
    result = registry.execute(call, ingress_tracker=IngressTracker(), trust_state=ConversationTrustState(),
                              review_callback=None)
    assert result.content.endswith(f"Reason: {HELD_COMMAND}")
    assert "= execute" not in result.content
    assert registry.ran == []


def test_a_hold_the_matrix_makes_keeps_its_own_reason(registry):
    reason = card_reason(registry, "write_file", {"path": "~/a-note.txt", "content": "x"},
                         provenance=Provenance.INGRESS_DERIVED)
    assert reason.startswith("Behavior matrix: user_scope_state_changing + ingress_derived requires user review")
    assert registry.ran == []
