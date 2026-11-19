"""What a stand-in registry's tools declare about leaving the machine.

The floors read whether a call leaves the machine from its tool's own declaration
(tool_registry.call_leaves_the_machine), and a tool that declares nothing is read as
leaving (fail closed). A stand-in registry or tool stands for production tools, so it
declares what they declare: production(name) is the production tool of that name, as
the registry discovers it (its declaration and its own readers); a stand-in for a
read of this machine that has no production tool declares that it never leaves
(STAYS). Neither runs anything: the stand-in's own execute is the one that answers.
"""

from __future__ import annotations

import functools

from intergen.interfaces.tool import MachineReach


@functools.lru_cache(maxsize=1)
def _discovered():
    from intergen.tool_registry import ToolRegistry
    registry = ToolRegistry()
    registry.discover_tools()
    return registry


def production(name: str):
    """The production tool ``name`` (None when the registry has no such tool)."""
    return _discovered().get_tool(name)


class _Stays:
    """A stand-in for a read of this machine: it declares that no call leaves it."""

    leaves_the_machine = MachineReach.NEVER

    def leaves_with(self, _arguments) -> bool:
        return False


STAYS = _Stays()
