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
each count as one that leaves.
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
    "manage_packages": MachineReach.ALWAYS,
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
