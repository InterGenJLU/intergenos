"""Every tool declares whether a call of it leaves the machine, and the registry answers from that alone.

The rule that holds a call which sends a request off this machine (a search, a
name lookup, a package download) on a turn whose words restrict it is only as
good as its reading of which calls leave. Each of its readers kept its own list
of tool names (a search by name; write_file, manage_packages and
manage_services as tools that do not leave), so a tool added later was read by
whichever list it fell into, and manage_packages, whose downloads leave, was
read as local. Every tool now states it (BaseTool.leaves_the_machine: never,
always, or by its arguments), the registry answers from that statement alone
(tool_registry.call_leaves_the_machine), and a tool that states nothing, a call
whose statement cannot be read and a handler that is not a tool of this machine
each count as one that leaves. The floor at the model's dispatch reads the same
answer: a call the model makes of a tool that states nothing is held and offered,
on the turn that asks for it too, as the last case pins.
"""

from __future__ import annotations

from typing import Any

import pytest

from intergen.interfaces.tool import BaseTool, MachineReach
from intergen.interfaces.types import SafetyTier, ToolResult, ToolSchema
from intergen.tool_registry import ToolRegistry, call_leaves_the_machine, declared_tool

# What each tool of this machine declares; a tool added to the registry must be added here, with its declaration.
DECLARED = {
    "web_search": MachineReach.ALWAYS,
    "manage_packages": MachineReach.BY_ARGUMENTS,
    "run_command": MachineReach.BY_ARGUMENTS,
    "analyze_file": MachineReach.NEVER,
    "manage_services": MachineReach.NEVER,
    "open_application": MachineReach.NEVER,
    "read_file": MachineReach.NEVER,
    "take_screenshot": MachineReach.NEVER,
    "write_file": MachineReach.NEVER,
}


class _Undeclared(BaseTool):
    """A tool that states nothing about the machine (the case's true positive)."""

    @property
    def name(self) -> str:
        return "fetch_page"

    @property
    def description(self) -> str:
        return "Fetch a page."

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(name="fetch_page", description="Fetch a page.",
                          parameters={"type": "object", "properties": {"url": {"type": "string"}}},
                          safety_tier=SafetyTier.AUTO)

    def execute(self, arguments: dict[str, Any]) -> ToolResult:
        return ToolResult(call_id="", name="fetch_page", content="fetched", success=True)


class _StaysTwin(_Undeclared):
    """The same tool under another name, stating that no call of it leaves the machine (the last case's control)."""

    leaves_the_machine = MachineReach.NEVER

    @property
    def name(self) -> str:
        return "read_page"

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(name="read_page", description="Fetch a page.",
                          parameters={"type": "object", "properties": {"url": {"type": "string"}}},
                          safety_tier=SafetyTier.AUTO)


def _registry() -> ToolRegistry:
    registry = ToolRegistry()
    assert registry.discover_tools() > 0
    return registry


def _undeclared(registry: ToolRegistry) -> list[str]:
    """The registered tools that do not state whether they leave the machine."""
    return sorted(name for name in registry.get_all_names()
                  if (tool := registry.get_tool(name)) is not None
                  and not isinstance(getattr(tool, "leaves_the_machine", None), MachineReach))


def test_every_registered_tool_declares_whether_it_leaves_the_machine():
    registry = _registry()
    assert _undeclared(registry) == []
    assert {name: registry.get_tool(name).leaves_the_machine for name in registry.get_all_names()} == DECLARED


def test_a_tool_that_declares_nothing_is_named_by_the_case_and_counts_as_leaving():
    registry = _registry()
    registry.register(_Undeclared())
    assert _undeclared(registry) == ["fetch_page"]
    assert call_leaves_the_machine(registry.get_tool("fetch_page"), {"url": "x"}) is True
    assert call_leaves_the_machine(None, {}) is True                 # a handler that is not a tool of this machine


@pytest.mark.parametrize("command, leaves", [("dig example.com", True), ("ping -c 1 example.com", True),
                                             ("uptime", False), ("ls /tmp", False)])
def test_run_command_is_read_by_its_arguments(command, leaves):
    assert call_leaves_the_machine(_registry().get_tool("run_command"), {"command": command}) is leaves


def test_a_declaration_that_cannot_be_read_counts_as_leaving(monkeypatch):
    tool = _registry().get_tool("run_command")

    def unreadable(arguments):
        raise RuntimeError("cannot read")
    monkeypatch.setattr(tool, "leaves_with", unreadable)
    assert call_leaves_the_machine(tool, {"command": "uptime"}) is True
    # A registry that cannot name the tool (no get_tool, or one that raises) gives no tool, read as leaving.
    assert call_leaves_the_machine(declared_tool(object(), "run_command"), {"command": "uptime"}) is True

    class Raising:
        def get_tool(self, name):
            raise RuntimeError("cannot name it")
    assert call_leaves_the_machine(declared_tool(Raising(), "run_command"), {"command": "uptime"}) is True


@pytest.mark.parametrize("floor", ["locked", "native"])
def test_a_model_call_of_a_tool_that_declares_nothing_is_held_at_its_dispatch(floor, monkeypatch):
    """The fail-closed reading at the model's dispatch, on both surfaces (the panel's gate, model_call_refused,
    and the model stage, _execute_the_models_call): the model's call of a tool that states nothing is held,
    even on the turn that asks for it in so many words, since no code-owned reader reads a call of it, and
    nothing is dispatched; the same call of its twin that states it stays goes on to the registry."""
    from intergen import net_diagnostics
    from intergen import router as router_mod
    from intergen.interfaces.provenance import Provenance
    from intergen.interfaces.types import ToolCall
    from intergen.tests.routing_suite import harness

    harness.assert_private_environment()
    monkeypatch.setattr(net_diagnostics, "has_default_route", lambda *a, **k: True)
    h = harness.Harness(harness.OWN_TREE, floor, frozenset({"sshd.service"}))
    try:
        h.router._tools.register(_Undeclared())
        h.router._tools.register(_StaysTwin())
        text = "fetch the page example.com"
        seen = {}
        for name in ("fetch_page", "read_page"):
            call = ToolCall(name=name, arguments={"url": "example.com"}, call_id="c1",
                            source_of_request=Provenance.USER_DIRECT)
            h.router.reset_conversation_state()
            h.router.route(text, decide_only=True)
            panel = h.router.model_call_refused(call, text)
            del h.calls[:]
            stage = h.router._execute_the_models_call(call)
            seen[name] = (router_mod.is_model_call_hold(panel), router_mod.is_model_call_hold(stage),
                          [list(c) for c in h.calls])
        assert seen == {"fetch_page": (True, True, []),
                        "read_page": (False, False, [["read_page", {"url": "example.com"}]])}, seen
    finally:
        h.close()
