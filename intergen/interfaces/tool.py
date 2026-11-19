# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Base tool interface — every InterGen tool implements this."""

from __future__ import annotations
from abc import ABC, abstractmethod
from enum import Enum
from typing import Any

from intergen.interfaces.types import SafetyTier, ToolSchema, ToolResult


class MachineReach(Enum):
    """Whether a call of a tool sends a request off this machine, as the tool
    declares it (BaseTool.leaves_the_machine): NEVER, ALWAYS, or BY_ARGUMENTS
    when only the call's arguments can tell (BaseTool.leaves_with)."""

    NEVER = "never"
    ALWAYS = "always"
    BY_ARGUMENTS = "by_arguments"


class BaseTool(ABC):
    """Abstract base class for all InterGen tools.

    Each tool lives in intergen/tools/<name>.py and implements this interface.
    The ToolRegistry discovers and loads tools at startup.
    """

    #: The parameters whose value this tool hands to a process as a command line.
    #: Declared by the tool because only the tool knows; empty by default, so a
    #: tool says nothing about its arguments unless it has something to say.
    #:
    #: The dispatcher's credential screen reads it. A path can sit inside a
    #: command string and still be opened — by a process this package does not
    #: instrument at the point of opening — so for a declared command line the
    #: screen looks at the command's words as well as the value whole. For every
    #: other string it asks only whether the value IS such a path, because a
    #: string a tool will never hand to a process opens nothing and refusing it
    #: protects nothing.
    command_line_parameters: tuple[str, ...] = ()

    #: WHETHER A CALL OF THIS TOOL SENDS A REQUEST OFF THIS MACHINE (a search,
    #: a name lookup, a download), declared by every tool because only the tool
    #: knows: MachineReach.NEVER, ALWAYS, or BY_ARGUMENTS when the call's
    #: arguments decide (leaves_with). There is no default: a tool that states
    #: nothing is named by the registry-wide case
    #: (test_every_tool_declares_whether_it_leaves_the_machine.py), and every
    #: reader counts its calls as leaving (tool_registry.call_leaves_the_machine).
    leaves_the_machine: "MachineReach | None" = None

    def leaves_with(self, arguments: dict[str, Any]) -> bool:
        """For a tool declared BY_ARGUMENTS: whether a call with these
        arguments sends a request off this machine. A tool so declared that
        does not answer is read as one whose every call leaves."""
        return True

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique tool identifier (e.g., 'run_command')."""

    @property
    @abstractmethod
    def description(self) -> str:
        """Human-readable description for LLM system prompt."""

    @property
    @abstractmethod
    def schema(self) -> ToolSchema:
        """OpenAI-compatible function calling schema."""

    @abstractmethod
    def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Execute the tool with parsed arguments.

        Args:
            arguments: Dict of parameter values matching self.schema.parameters

        Returns:
            ToolResult with content string and success flag.
        """

    def classify_safety(self, arguments: dict[str, Any]) -> SafetyTier:
        """Classify the safety tier for this specific invocation.

        Override this for tools with tiered safety (e.g., run_command).
        Default: returns self.schema.safety_tier.
        """
        return self.schema.safety_tier

    def run_bound_s(self, arguments: dict[str, Any]) -> float | None:
        """The longest one call with these arguments may run under this
        tool's own limits, in seconds, or None when the tool sets none.

        A surface that bounds a turn by its own working time does not charge
        the turn for a call within this limit (intergen.turn_work): the call
        is the person's request being carried out, not the server stalling.
        A call with no limit of its own is charged as the server's time, as
        before. Declared by the tool, from the same values it enforces,
        because only the tool knows them.
        """
        return None

    def blocked_refusal(self, arguments: dict[str, Any],
                        provenance: str = "") -> str | None:
        """This tool's own code-owned sentence for a call classify_safety
        refuses outright (BLOCKED), read under the provenance the gate gives
        the call; None leaves the classifier's line (get_blocked_response)."""
        return None

    def validate_arguments(self, arguments: dict[str, Any]) -> str | None:
        """Validate arguments before execution.

        Two checks, both structural:

          1. every required parameter is present;
          2. every parameter that declares an ``enum`` in the schema carries
             one of the declared values.

        Check 2 was added 2026-08-12 after a measured defect. A schema declared
        an ``enum`` and nothing enforced it, so a value outside the list — a
        model asking manage_services for action ``list``, which that tool does
        not define — passed validation, reached risk classification, matched
        neither the read-only nor the state-changing action list, and fell
        through to the unrecognised-action default of CONFIRM. On a tool that
        escalates via pkexec that default becomes the privileged tier, so a
        pure read raised an administrator-approval modal for a command
        (``systemctl list``) that systemd would have refused anyway.

        Refusing here is fail-CLOSED: validation runs before the dispatcher
        gate and nothing executes. It is also the honest answer — a value the
        tool does not define is an input error to report, not a risk to ask a
        person to accept. The message names what was rejected and what the tool
        accepts, so the caller can correct it in one hop.

        Returns:
            None if valid, error message string if invalid.
        """
        properties = self.schema.parameters.get("properties", {})
        required = self.schema.parameters.get("required", [])
        for param in required:
            if param not in arguments:
                return f"Missing required parameter: {param}"
        if not isinstance(properties, dict):
            return None
        for param, spec in properties.items():
            if param not in arguments or not isinstance(spec, dict):
                continue
            allowed = spec.get("enum")
            # Only a non-empty list of choices constrains anything; a schema
            # without an enum is unconstrained by design and stays that way.
            if not isinstance(allowed, list) or not allowed:
                continue
            value = arguments[param]
            if value not in allowed:
                return (
                    f"Unsupported {param}: {value!r}. "
                    f"This tool accepts: {', '.join(str(a) for a in allowed)}."
                )
        return None
