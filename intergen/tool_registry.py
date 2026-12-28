# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""InterGen tool registry — discovers, registers, and executes tools.

Ported from a prior internal AI assistant project. Simplified: tools are class-based
(BaseTool subclasses) rather than module-based, and safety classification
is built into each tool.

D-008 RFC v1.0 dispatcher gate integration:
every execute() call passes through `intergen.provenance.verify_tool_call`
before the tool runs. The gate enforces RFC §3 provenance taxonomy,
§5.1 ingress-tool watermark escalation, §5.3 no-fallback policy,
§6 tool risk classification, and the §7 review modal handoff via the
`review_callback` keyword argument. RFC §9 audit log is written on every
dispatch decision.

I-027 closure: the prior path classified SafetyTier.CONFIRM but never
enforced it (the gate did not exist). With this commit, CONFIRM-equivalent
behavior is delivered by the gate's hold_for_review action on the
behavior matrix. The classify_safety surface is preserved for the BLOCKED
tier (which remains a tool-level refusal independent of provenance).
"""

from __future__ import annotations

import functools
import json
import logging
import os
import re
import secrets
import shlex
import shutil
import stat as stat_module
import subprocess
import threading
import time
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from importlib import import_module
from typing import Any, Callable, NamedTuple

# Canonical pkexec runner path — installed by packages/ai/intergen/build.sh
# from intergen/data/intergen-privileged-runner per the build-system
# coordinator's 49a585ca T0-4-E integration pkexec gate artifacts. The
# constant lives here so the runtime import contract is colocated with
# the dispatcher that invokes it.
_PKEXEC_RUNNER_PATH = "/usr/bin/intergen-privileged-runner"

# The tool that asks this account's own systemd user manager to start a
# short-lived unit. Decided 2026-08-24: the privileged runner is started this
# way rather than as a direct child of the daemon. The daemon's unit sets
# NoNewPrivileges=yes, which is inherited by every child and cannot be cleared,
# and which makes the kernel ignore pkexec's setuid bit — pkexec then refuses
# before PolicyKit is ever contacted. The user manager does not run under that
# flag, so a unit it starts begins from the manager's own context. Nothing about
# the daemon's hardening changes; only who starts the runner does.
# ABSOLUTE, deliberately (2026-08-24). This is the privileged entry path: the
# runner and the interpreter beyond it are both named absolutely, and resolving
# the first word of that chain through PATH would make the way in the only link
# whose identity depends on the environment the daemon happens to carry.
_SYSTEMD_RUN = "/usr/bin/systemd-run"

#: How the manager's state is measured, for the same reason and in the same
#: place. `is-system-running` is the manager's own answer about itself.
_SYSTEMCTL = "/usr/bin/systemctl"

#: Wall-clock ceiling on one privileged dispatch, applied to the transient unit
#: itself so a runner that never returns cannot hold the boundary open
#: indefinitely. Generous: the slowest legitimate action here is a package
#: transaction.
_DISPATCH_UNIT_MAX_SECONDS = 900

#: Ceiling on the CALL that waits for the unit, which is a different thing from
#: the ceiling on the unit. With --wait, systemd-run is a client: if the unit
#: reaches its own ceiling systemd reports that and the client returns, but a
#: bus that never answers leaves the client waiting on a unit it can no longer
#: hear from. DELIBERATELY LONGER than the unit's ceiling, so the unit's own
#: bound fires first and the ordinary slow case ends in systemd's answer rather
#: than in this backstop, which can only ever report that nothing is known.
_DISPATCH_WAIT_MAX_SECONDS = _DISPATCH_UNIT_MAX_SECONDS + 60

#: How long the manager probe may take before it is abandoned. It is a local
#: query on a failure path; a bound stops a wedged bus turning a diagnostic
#: into a second hang.
_MANAGER_PROBE_TIMEOUT_SECONDS = 5

#: The words `systemctl --user is-system-running` prints that mean no manager is
#: there to run anything. Every other word it prints — running, degraded,
#: starting, stopping, maintenance, initializing — describes a manager that
#: exists, and "degraded" in particular is a RUNNING manager, so treating it as
#: absence would reintroduce the defect this replaced.
#:
#: WHY THIS REPLACED A PATH CHECK (2026-08-24). The earlier probe answered the
#: question by asking whether $XDG_RUNTIME_DIR/systemd/private exists. An
#: independent review measured that probe reading false while the manager still
#: started a unit — the variable can point elsewhere, and that socket is a
#: systemd-internal detail rather than a supported presence interface. The old
#: answer was evidence about a path, and the sentence it fed was about a manager.
_MANAGER_ABSENT_ANSWERS = ("offline",)

from intergen.interfaces.tool import BaseTool
from intergen.interfaces.types import (
    RUN_NOT_FINISHED, RUN_OUTCOME_NOT_KNOWN, SafetyTier, ToolCall, ToolResult, ToolSchema)
from intergen.interfaces.provenance import (
    INGRESS_TOOLS_V1,
    ConversationTrustState,
    DispatchDecision,
    IngressTracker,
    Provenance,
    ToolRiskTier,
    UserDecision,
    escalate_provenance,
)
from intergen.provenance import (
    build_audit_record,
    build_refusal_audit_record,
    record_user_decision,
    verify_tool_call,
)
from intergen.audit_log import write_record
from intergen.consent_dialog_sanitize import (
    MAX_WRITTEN_TEXT_BYTES, name_in_quotes, sanitize_for_display)
from intergen.add_to_file import lines_left_out
from intergen.dispatch_token import (secret_file_named_in_command,
                                     secret_file_reason)
from intergen.trace import get_tracer
from intergen.dispatch_token import (
    DispatchTokenError,
    mint_token,
)
from intergen.scan_reason import shown_reason, untrusted_reason
from intergen.spotlighting import is_wrapped, wrap_ingress_content
from intergen import glass
from intergen import outside_words
from intergen import privileged_request
from intergen import tool_process
from intergen import turn_work
from intergen.interfaces.scanner import (
    ScanContext,
    ScanDirection,
    ScanDisposition,
)
from intergen.scanner.policy import ScannerPolicy

logger = logging.getLogger(__name__)


# Tools whose semantics are PRIVILEGED_STATE_CHANGING per RFC §6.
# Discovered by tool name; the registry uses this for the gate's
# tool_risk_tier argument. Tools NOT in this set are classified based on
# their own SafetyTier (AUTO -> READ_ONLY, BLOCKED -> rejected before gate
# entry; CONFIRM -> USER_SCOPE_STATE_CHANGING).
_PRIVILEGED_TOOLS: frozenset[str] = frozenset({
    # State-changing system tools that escalate via pkexec per D-007 Option A
    "manage_services",  # systemctl start/stop/restart on system units
    "manage_packages",  # pkm install/remove (root-level package state)
    "run_command",      # arbitrary shell command (may be privileged)
    "write_file",       # may target system paths (/etc/, /usr/, etc.)
})


#: THE DISPATCHER'S OWN ACCOUNT OF A DISPATCH THAT DID NOT SUCCEED (2026-10-22).
#: The privileged dispatcher runs in another process, and only its stdout and its
#: exit status come back across the boundary. A refusal it made, or one a tool
#: made under it, arrived as text and an exit status alone, and the result
#: rebuilt from them said the call had run (executed left True) and lost its
#: blocked flag, its outcome and its words. So on every non-zero exit it makes,
#: the dispatcher ends its output with ONE line: this prefix and a JSON object
#: naming the request it answers and the result's executed, blocked, outcome and
#: refusal. _privileged_failure_result reads it from the FINAL line only, and
#: only when it names this dispatch's request identifier, so text inside a
#: tool's content (always written before that line) cannot pose as it, and
#: neither can a final line the dispatcher did not write for this dispatch. A
#: success (exit 0) carries no such line and is read exactly as before.
PRIVILEGED_RESULT_PREFIX = "privileged_dispatch result: "
_PRIVILEGED_RESULT_FIELDS = {
    "request_id": str, "executed": bool, "blocked": bool,
    "outcome": str, "refusal": str,
}


def privileged_result_line(request_id: str, *, executed: bool, blocked: bool,
                           outcome: str, refusal: str) -> str:
    """The one line the dispatcher ends a non-zero exit's output with."""
    return PRIVILEGED_RESULT_PREFIX + json.dumps({
        "request_id": request_id, "executed": bool(executed),
        "blocked": bool(blocked), "outcome": str(outcome or ""),
        "refusal": str(refusal or ""),
    }, sort_keys=True)


def read_privileged_result_line(stdout: str,
                                request_id: str) -> tuple[dict | None, str]:
    """Split the dispatcher's result line off the end of `stdout`.

    Returns the line's fields and the output before it when the final line is
    the dispatcher's line for `request_id`; otherwise None and `stdout` whole.
    A final line that carries the prefix but names another request, or whose
    body is not the dispatcher's shape, is read as output and logged: the
    dispatcher did not write it for this dispatch.
    """
    head, _, last = stdout.rstrip("\n").rpartition("\n")
    if not last.startswith(PRIVILEGED_RESULT_PREFIX):
        return None, stdout
    try:
        fields = json.loads(last[len(PRIVILEGED_RESULT_PREFIX):])
    except ValueError:
        fields = None
    if (not isinstance(fields, dict)
            or set(fields) != set(_PRIVILEGED_RESULT_FIELDS)
            or any(type(fields[name]) is not kind
                   for name, kind in _PRIVILEGED_RESULT_FIELDS.items())
            or not request_id or fields["request_id"] != request_id):
        logger.warning(
            "the privileged dispatch's final line carries the result prefix "
            "but is not the dispatcher's line for request %s; it is read as "
            "output", request_id or "(none)",
        )
        return None, stdout
    return fields, head


#: What a person reads when the privileged action their Stop reached had not
#: begun: its request was withdrawn unread, or the runner refused it before it
#: spent the approval (privileged_dispatch, STOPPED_BEFORE_IT_BEGAN).
PRIVILEGED_NOTHING_RAN = "The action had not begun, so nothing was run."
#: The words when a stopped tool's result line carries no words of its own.
PRIVILEGED_STOPPED = "The action was stopped while it ran."


def privileged_stop_verdict(answer, request_id: str, *, withdrawn: bool):
    """The privileged action's own answer to a Stop: (state, detail) for the
    turn's reply (turn_wait.ActionReport), or None when there is none yet.

    `answer` is the runner's completed client (None when it had not answered
    within the wait); `withdrawn` that the request was removed unread after the
    Stop was written. Nothing run is said only on a withdrawal or the runner's
    own result line saying the action was not executed."""
    if withdrawn:
        return ("stopped", PRIVILEGED_NOTHING_RAN)
    if answer is None:
        return None
    fields, _ = read_privileged_result_line(answer.stdout or "", request_id)
    # The running tool stopped at a point of its own: its words say what it
    # did and what it did not do (manage_packages, from pkm's own account).
    if fields is not None and fields["outcome"] == "stopped":
        return ("stopped", fields["refusal"] or PRIVILEGED_STOPPED)
    if fields is not None and not fields["executed"]:
        return ("stopped", PRIVILEGED_NOTHING_RAN)
    return ("finished", "")


def _what_a_stop_keeps(tool_name: str, arguments: dict[str, Any]) -> str | None:
    """Why the process a privileged call runs is not cut when it is stopped, "" when
    Force stop may cut it (safety.what_a_stop_keeps), None for a call that is one short
    step and never offers it. The runner reads the same of the same call, and cuts
    nothing on this side's word."""
    if tool_name == "manage_packages":
        return "package"
    command = arguments.get("command") if tool_name == "run_command" else None
    if not isinstance(command, str):
        return None
    from intergen.safety import what_a_stop_keeps
    return what_a_stop_keeps(command)


def _on_the_users_own_manager(arguments: dict[str, Any]) -> bool:
    """manage_services' own answer to whether a call acts on the person's own
    service manager — the same one its builder adds --user on."""
    from intergen.tools.manage_services import runs_on_the_users_own_manager
    return runs_on_the_users_own_manager(
        arguments if isinstance(arguments, dict) else {})


def _held_command_needs_root(arguments: dict[str, Any]) -> bool:
    """run_command's own answer to whether a held command's act needs root,
    read from the command it names (safety.command_needs_root)."""
    from intergen.safety import command_needs_root
    command = arguments.get("command") if isinstance(arguments, dict) else None
    return not isinstance(command, str) or command_needs_root(command)


def _write_runs_as_the_person(arguments: dict[str, Any]) -> bool:
    """write_file's own answer to whether a write is the install owner's own to
    make: a target below their home that they can write
    (write_file.runs_as_the_person)."""
    from intergen.tools.write_file import runs_as_the_person
    return runs_as_the_person(arguments if isinstance(arguments, dict) else {})


def declared_tool(registry: Any, name: str) -> "BaseTool | None":
    """The tool ``registry`` holds by ``name``, or None when there is no
    registry, it holds no such tool, it cannot name one (no get_tool) or it
    fails to answer. call_leaves_the_machine reads None as a call that
    leaves, so a tool that cannot be named is never read as local."""
    get_tool = getattr(registry, "get_tool", None) if registry is not None else None
    if get_tool is None:
        return None
    try:
        return get_tool(name)
    except Exception:  # noqa: BLE001 — a tool the registry cannot name is read as one that leaves
        return None


def call_leaves_the_machine(tool: "BaseTool | None", arguments: "dict[str, Any] | None") -> bool:
    """Whether a call of ``tool`` with ``arguments`` sends a request off this
    machine, read from the tool's own declaration alone
    (BaseTool.leaves_the_machine): NEVER and ALWAYS answer for every call, and
    BY_ARGUMENTS asks the tool (BaseTool.leaves_with). It fails closed: a
    handler that is no tool of this machine (None: an external handler's
    server is another machine, and a name no tool has is not read), a tool
    that declares nothing or anything else, and a declaration that cannot be
    read each answer True. Every reader of the network's fail-closed floor
    asks this, so no reader keeps a list of tool names of its own."""
    from intergen.interfaces.tool import MachineReach
    declared = getattr(tool, "leaves_the_machine", None) if tool is not None else None
    if declared is MachineReach.NEVER:
        return False
    if declared is MachineReach.BY_ARGUMENTS:
        try:
            return bool(tool.leaves_with(arguments if isinstance(arguments, dict) else {}))
        except Exception:  # noqa: BLE001 — an unread declaration is a call that may leave
            return True
    return True


def every_call_leaves_the_machine(tool: "BaseTool | None") -> bool:
    """Whether the declaration alone says every call of ``tool`` leaves the
    machine: ALWAYS, a declaration that cannot be read, or no tool of this
    machine (an external handler). A tool whose arguments decide is not one:
    its call is read at its dispatch (call_leaves_the_machine)."""
    from intergen.interfaces.tool import MachineReach
    declared = getattr(tool, "leaves_the_machine", None) if tool is not None else None
    return declared not in (MachineReach.NEVER, MachineReach.BY_ARGUMENTS)


def _declared_command_leaves(tool: BaseTool, arguments: dict[str, Any]) -> bool:
    """True when a command line the tool declares sends a request off the
    machine. The same declaration the install-secret screen reads: a tool that
    hands a parameter to a process names it in command_line_parameters."""
    from intergen.safety import command_leaves_the_machine
    args = arguments if isinstance(arguments, dict) else {}
    return any(isinstance(args.get(name), str) and command_leaves_the_machine(args[name])
               for name in tool.command_line_parameters)


def _classify_risk_tier(
    tool: BaseTool | None,
    arguments: dict[str, Any],
    tool_name: str,
) -> ToolRiskTier:
    """Map SafetyTier + tool-name to ToolRiskTier per RFC §6.

    PRIVILEGED_STATE_CHANGING wins over SafetyTier for tools that escalate
    via pkexec; SafetyTier.CONFIRM maps to USER_SCOPE_STATE_CHANGING
    (the gate's hold-for-review path handles what classify_safety
    historically called CONFIRM); SafetyTier.AUTO maps to READ_ONLY;
    BLOCKED tier never reaches this helper (rejected before gate entry).

    A genuinely READ-ONLY action stays READ_ONLY even on a tool in
    _PRIVILEGED_TOOLS. Reading your own machine's state — `systemctl status`,
    `pkm search`, `ls` — changes nothing, escalates nothing, and must remain
    freely available: a person is always allowed to inspect their own system.
    Gating a read behind the same elevation as a `restart` makes InterGen
    refuse benign questions and is the opposite of putting the user in control.
    Trusting AUTO here is safe by construction: every tool derives AUTO from an
    explicit, audited read-only allowlist (manage_services AUTO_ACTIONS,
    manage_packages AUTO_SUBCOMMANDS, run_command's _AUTO_COMMANDS_* with
    unknown→CONFIRM and destructive/shell-spawn→BLOCKED). Only state-changing
    actions (CONFIRM) reach the privileged/escalation path below.

    AN AUTO CALL THAT LEAVES THE MACHINE IS NETWORK_EGRESS (2026-10-22). AUTO
    means nothing changes here; it does not mean nothing is sent. A command
    line a tool declares (command_line_parameters) that sends a request to a
    host its arguments name — ping, dig, a print server's -h, a remote's fetch
    (safety.command_leaves_the_machine) — is NETWORK_EGRESS, which the matrix
    executes on the person's direct ask with nothing from outside read and
    holds otherwise. An external handler is the same tier: whatever its server
    does with the arguments happens off this machine.

    A HELD COMMAND RUNS AS ROOT ONLY WHEN ITS ACT NEEDS ROOT (2026-11-03). A
    CONFIRM run_command is held so the person sees it before it runs; that is
    not a reason to run it as root. One whose act needs no root (a read held
    because it can start a program, a change to the person's own files,
    repositories or processes) is USER_SCOPE_STATE_CHANGING, a card every time
    in the person's own process; one whose act is root's own
    (safety.command_needs_root) is PRIVILEGED_STATE_CHANGING.

    A WRITE INSIDE THE PERSON'S OWN HOME RUNS AS THE PERSON (2026-11-04). A
    write_file call is held so the person sees it before it is made; that is
    not a reason to make it as root. One whose target lies below the install
    owner's home and is theirs to write (write_file.runs_as_the_person) is
    USER_SCOPE_STATE_CHANGING: a card every time, without the administrator
    prompt, and the write made in the person's own process
    (_dispatch_in_the_persons_process). Every other write keeps the privileged
    path.
    """
    if tool is None:
        # External handler or unknown — can't introspect the action. A known
        # privileged name is privileged; otherwise its arguments go to a server
        # that is not this machine.
        return (ToolRiskTier.PRIVILEGED_STATE_CHANGING
                if tool_name in _PRIVILEGED_TOOLS
                else ToolRiskTier.NETWORK_EGRESS)
    safety = tool.classify_safety(arguments)
    if safety == SafetyTier.AUTO:
        if _declared_command_leaves(tool, arguments):
            return ToolRiskTier.NETWORK_EGRESS
        return ToolRiskTier.READ_ONLY
    if tool_name == "manage_services" and _on_the_users_own_manager(arguments):
        # A change on the person's own service manager (systemctl --user) is a
        # change within their own account. It must not cross the privileged
        # boundary: run as root, --user reaches root's manager, not theirs.
        # The registry still reviews it like every held act of this tool
        # (_execute_impl, held_in_person).
        return ToolRiskTier.USER_SCOPE_STATE_CHANGING
    if (tool_name == "run_command" and safety == SafetyTier.CONFIRM
            and not _held_command_needs_root(arguments)):
        # A command held for consent is held so the person sees it first: it
        # can start a program its options or configuration name, or it changes
        # the person's own files, repositories or processes. Asking first is
        # all it needs. Run as root it would act with root's authority on the
        # person's things, so it runs in the person's own process, reviewed
        # like every held act of this tool (held_in_person); only a command
        # whose act is root's own (safety.command_needs_root) crosses the
        # privileged boundary.
        return ToolRiskTier.USER_SCOPE_STATE_CHANGING
    if (tool_name == "write_file" and safety == SafetyTier.CONFIRM
            and _write_runs_as_the_person(arguments)):
        # A change to the person's own file needs nothing of root's. Run as
        # root it would act with root's authority on the person's things, so it
        # is made in the person's own process, reviewed like every held act of
        # this tool (held_in_person).
        return ToolRiskTier.USER_SCOPE_STATE_CHANGING
    if tool_name in _PRIVILEGED_TOOLS:
        return ToolRiskTier.PRIVILEGED_STATE_CHANGING
    if safety == SafetyTier.CONFIRM:
        return ToolRiskTier.USER_SCOPE_STATE_CHANGING
    return ToolRiskTier.READ_ONLY


# ── User-language translation of the computed classification (2026-07-14) ────
#
# A review card / block message / honest handoff is a TRUST SURFACE: it must
# describe what the system actually classified, in the user's language — never
# the raw enum label "privileged_state_changing". This is the SINGLE source for
# that translation, consumed by the in-web review card, the desktop card, and
# the no-surface honest handoff, so every interface speaks one voice. The card's
# administrator-password footer is separate (tier_needs_admin gates it); this is
# only the "what kind of change is this" line.

#: The sentence a held command that runs in the person's own process carries:
#: what it can do and why it asks, true of a read held because it can start a
#: program and of a change to the person's own things alike. It says the
#: command runs without administrator rights, and claims no more: it runs
#: inside the assistant's sandbox, with less than the person has in a terminal
#: of their own (a private /tmp, a system call filter).
HELD_COMMAND_SENTENCE = (
    "This runs as you, without administrator rights: it can change your own "
    "files or settings, or start a program its options or settings name, so it "
    "asks you first.")

#: What every code offer says of where its act runs: an approval starts the
#: act on this machine, whatever other machine the request named ("install
#: steam for my son's pc" is offered as an install here, and says so). The
#: card's footer and the router's offer lines each carry it.
RUNS_ON_THIS_MACHINE = "It runs on this machine."

#: The footer of a card whose act needs no administrator (tier_needs_admin
#: false), and of one whose act does.
USER_CARD_FOOTER = ("It runs on this machine, without administrator rights — "
                    "no password needed.")
ADMIN_CARD_FOOTER = (f"{RUNS_ON_THIS_MACHINE} When you approve, InterGenOS will ask "
                     "for your administrator password before anything runs.")


def card_footer(tier: "ToolRiskTier") -> str:
    """The review card's footer for a computed tier: the administrator prompt
    up front when the act needs one, and otherwise that it runs without
    administrator rights."""
    return ADMIN_CARD_FOOTER if tier_needs_admin(tier) else USER_CARD_FOOTER


def classification_sentence(tier: "ToolRiskTier", tool_name: str = "") -> str:
    """Translate a computed ToolRiskTier into ONE user-language sentence.

    Never returns the raw label. Read-only actions do not gate, so their line is
    for completeness only; the two state-changing tiers are what a card or a
    handoff actually surfaces. A held run_command in the person's own process
    says what it can do (HELD_COMMAND_SENTENCE), since a read held because it
    can start a program makes no change by itself."""
    if tier is ToolRiskTier.PRIVILEGED_STATE_CHANGING:
        return ("This changes system software or settings and needs "
                "administrator approval.")
    if tier is ToolRiskTier.USER_SCOPE_STATE_CHANGING:
        if tool_name == "run_command":
            return HELD_COMMAND_SENTENCE
        return "This makes a change within your own account or session."
    if tier is ToolRiskTier.NETWORK_EGRESS:
        return ("This changes nothing here, but sends a request from this "
                "computer to another one on the network.")
    return "This only reads information from your system and changes nothing."


def tier_needs_admin(tier: "ToolRiskTier") -> bool:
    """True when the tier will trigger the OS administrator (polkit/pkexec)
    prompt — the card footer and the handoff use this to state the boundary."""
    return tier is ToolRiskTier.PRIVILEGED_STATE_CHANGING


def _runs_as_the_account(command: str) -> bool:
    """True for a command that acts on the account itself (pip install --user,
    systemctl --user stop ...): it is the account's own, so the handoff never
    puts sudo in front of it, whatever tier run_command gave it."""
    return "--user" in (command or "").split()


@functools.lru_cache(maxsize=1)
def _pkm_root_subcommands() -> frozenset[str]:
    """Every name pkm accepts for a subcommand its own root gate refuses to
    run without root: pkm.cli.PKM_MUTATING_COMMANDS, with the other names the
    capability surface records for each (sync, refresh and update are one
    subcommand). Empty, with a warning, when pkm's classification cannot be
    read; a pkm line then carries no sudo, and pkm's own refusal names it."""
    try:
        from pkm.cli import PKM_MUTATING_COMMANDS
    except Exception as exc:  # noqa: BLE001 — any failure to read it is the same
        logger.warning("pkm's root classification is unreadable (%s): a "
                       "handoff names no pkm command with sudo", exc)
        return frozenset()
    from intergen.safety import _tool_surface
    names = set(PKM_MUTATING_COMMANDS)
    subcommands = (_tool_surface().get("pkm") or {}).get("subcommands") or {}
    for name, spec in subcommands.items():
        group = {name, *(spec.get("aliases") or [])}
        if group & PKM_MUTATING_COMMANDS:
            names |= group
    return frozenset(names)


def _needs_root_by_its_own_classification(argv: "list[str] | tuple[str, ...]"
                                          ) -> bool:
    """True when the command's own program classifies it as needing root: a
    pkm subcommand pkm's root gate refuses without root (a --dry-run preview
    aside, which that gate lets run), or a systemctl action the service tool
    classifies as a change (manage_services.CONFIRM_ACTIONS). Every other line
    is the person's own to run, with no sudo before it: a read such as
    `systemctl --failed` or `pkm history`, and a command nothing here
    classifies as needing root. run_command's privileged tier says how a held
    call runs here, through the system's authorization prompt; it is not what
    the command needs when a person types it at a terminal."""
    if not argv:
        return False
    from intergen.safety import _in_a_program_folder
    if "/" in argv[0] and not _in_a_program_folder(argv[0]):
        # A program from a download or the home is the person's own, whatever it
        # is called: never handed over with sudo in front of it.
        return False
    program, words = os.path.basename(argv[0]), list(argv[1:])
    if program == "pkm":
        root = _pkm_root_subcommands()
        from intergen.safety import _pkm_surface
        named = _pkm_surface()[0] | root
        subcommand = next((w for w in words if w in named), None)
        return subcommand in root and "--dry-run" not in words
    if program == "systemctl":
        from intergen.tools.manage_services import (ACTION_ALIASES,
                                                    AUTO_ACTIONS,
                                                    CONFIRM_ACTIONS)
        known = AUTO_ACTIONS | CONFIRM_ACTIONS | set(ACTION_ALIASES)
        verb = next((w for w in words if w in known), None)
        return ACTION_ALIASES.get(verb, verb) in CONFIRM_ACTIONS
    return False


def command_needs_root(command: str) -> bool:
    """_needs_root_by_its_own_classification for a command line as typed;
    False for a line that does not parse."""
    try:
        return _needs_root_by_its_own_classification(shlex.split(command or ""))
    except ValueError:
        return False


def honest_handoff_message(what: str, command: str, needs_admin: bool,
                           outcome: str = "") -> str:
    """The 3-part honest handoff (the honest-handoff design), shown when a state-changing action
    cannot be carried out in this window — the user declined, or there is no way
    to collect approval on this surface.

    Decided 2026-07-14: this is an advisory, not an error — surfacing a
    constraint the assistant cannot circumvent, honestly, reinforces trust:
    (1) name the action in the user's own terms; (2) say, in plain language, why
    it can't proceed here — NEVER "blocked", "safety layer", or any gate/tool
    name; (3) hand over the exact command to run. Same single source for the web
    card's no-surface/deny handoff and the router's offer-accept deny path, so
    every interface advises with one voice.

    `what` is the plain-language action sentence (from the card translator);
    `command` is the concrete command; `needs_admin` states whether the OS
    administrator prompt is the real authorization boundary. `outcome` is the
    registry's word for why the call did not run (ToolResult.outcome): the
    reason given is that outcome's own sentence, so a person who pressed Deny
    is not told that approval could not be collected. A command that runs as
    the account itself (a --user command) is never prefixed with sudo.

    The action and the command are shown through the display sanitizer the
    consent surfaces apply (consent_dialog_sanitize.sanitize_for_display): a
    character that reorders, hides or does not print is shown as its
    〈U+XXXX〉 badge, so the line a person copies cannot carry one unseen."""
    what = (what or "").replace(PKM_PAUSE_NOTE, "").strip()
    command = (command or "").strip()
    if _runs_as_the_account(command):
        needs_admin = False
    if outcome in _NOT_RUN_WHY:
        why = _NOT_RUN_WHY[outcome]
        run_cmd = command
        if needs_admin and command:
            # sudo on every command of a sequence, as below.
            run_cmd = " && ".join(
                part if part.startswith("sudo ") else f"sudo {part}"
                for part in (p.strip() for p in command.split("&&")) if part)
    elif needs_admin:
        why = ("This needs administrator approval, which I can't collect from "
               "here.")
        # Prefix sudo only when there is a real command — an empty command must
        # never render a bare "`sudo`" — and on EVERY command of a sequence:
        # "sudo pkm sync && pkm upgrade" would run the upgrade without root.
        segments = [part.strip() for part in command.split("&&")]
        run_cmd = "" if not command else " && ".join(
            part if part.startswith("sudo ") else f"sudo {part}"
            for part in segments if part)
    else:
        why = "I'm not able to make that change from here."
        run_cmd = command
    if what:
        if not what.endswith((".", "!", "?")):
            what = what + "."
        msg = f"{sanitize_for_display(what)} {why}"
    else:
        msg = why
    if run_cmd.strip():
        msg += ("\n\nYou can do it yourself in a terminal or the desktop app:\n\n"
                f"`{sanitize_for_display(run_cmd.strip())}`")
    return msg


# ── Privileged escalation posture (the daemon's own environment, only) ──────
#
# A privileged dispatch escalates: the registry asks the user manager to run
# pkexec, pkexec asks PolicyKit, and PolicyKit raises an INTERACTIVE
# AUTHENTICATION DIALOG on the desktop of whoever is sitting at the machine.
# Measured 2026-09-16 on a development box: a test cell answered a consent gate
# with "allow", the dispatch escalated, and a polkit dialog appeared in front of
# the person using that machine, attributed to nothing they had done.
#
# A daemon can now be told to REFUSE the escalating class outright, at the
# dispatch boundary, before a request file is staged and before any process is
# started. The refusal is absolute for that daemon: nothing a turn carries can
# lift it, because the only thing read is the daemon's own environment.
PRIVILEGED_ESCALATION_ENV = "INTERGEN_PRIVILEGED_ESCALATION"
# The ONE value that permits escalation when the variable is set at all.
ESCALATION_ALLOWED = "allow"


class EscalationPosture(NamedTuple):
    """What this daemon will do with an action that needs administrator rights.

    `allows` is the decision. `setting` is the raw value read, or "" when
    nothing set it, and `source` says which of those two it was — a daemon
    running with escalation refused must never be mistakable for one that would
    escalate, so both halves are stated in the trace rather than inferred.
    """
    allows: bool
    setting: str
    source: str


def privileged_escalation_posture() -> EscalationPosture:
    """Read the posture from THE DAEMON'S OWN ENVIRONMENT, and nowhere else.

    WHAT CAN SET IT: the environment of the daemon process itself — a systemd
    unit's Environment=/EnvironmentFile=, or a shell that exports it before
    starting the daemon. The test harness sets it for every test process
    (conftest.py), so no cell written later can reach an authentication prompt.

    WHAT CANNOT SET IT: a turn, a tool argument, a gate decision, a conversation,
    a config file, a web request, an MCP handler or any other input that arrives
    after the daemon started. None of them are read here, which is the point: a
    posture that a request could influence would be a posture an untrusted input
    could lift.

    FAIL CLOSED ON ANYTHING UNRECOGNISED. Only the exact value "allow" permits
    escalation once the variable is set; an empty value, a typo, "true", "1" or
    "yes" all REFUSE. The variable does not exist on a shipped install, so the
    only way to hold an unrecognised value is to have set one deliberately, and
    reading a mistyped restriction as permission is the failure this avoids.

    The default — nothing set — allows escalation, which is what an installed
    system does and must keep doing: refusing by default would silently take
    away a person's ability to change their own machine through the assistant.
    """
    raw = os.environ.get(PRIVILEGED_ESCALATION_ENV)
    if raw is None:
        return EscalationPosture(True, "", "default")
    return EscalationPosture(raw == ESCALATION_ALLOWED, raw, "environment")


# ── THE ONE DESCRIPTION OF A HELD ACT (every consent surface renders it) ─────
#
# A consent surface asks a person to approve an act, so it must describe the
# act that runs and nothing else. Each surface used to compose its own text
# from the call's raw arguments: the web card's "what" and command line, the
# honest handoff, the desktop headline, the zenity body, the console line and
# the router's offer. Measured over every call shape a review card can be
# raised for, every row that showed a surface described something other than
# what the tool's own builder runs — an "update" card promising installed
# updates over a refresh, a --yes and a --user that ran unshown, "ssh" on a
# card for sshd, a handoff whose sudo reached only its first command, and raw
# argument dicts.
#
# describe_call derives ONE description from the argv the tool's own builder
# returns for the call (manage_packages.build_commands,
# manage_services.build_command, run_command's split and resolution), and every
# surface renders that one result. A tool with no command line gets a fixed
# sentence naming its argument as the tool resolves it; an external handler is
# described by its name and the exact payload it is sent. A call that will be
# refused is refused BEFORE any card, with the reason (refusal).

class ActDescription(NamedTuple):
    """One held act, described from the argv its tool's builder returns.

    `what` is the act in plain words; `commands` the argv lists in run order
    (empty for a tool with no command line); `root` whether the act runs through
    the privileged runner as root; `refusal` the reason the call is refused
    before any card ("" when it is not); `blocked` whether that refusal is the
    safety tier's or the shell-free executor's hard refusal, which is never
    handed to a person as a command to run; `words` that refusal in the words
    a person reads when they name nothing of the call (ToolResult.refusal),
    and `kind` its outcome, for the refusals that have them; `text` what a file
    write puts in the file, whole and as the call gives it (None for every
    other act), and `text_heading` the card's own line above it. Every surface
    that asks for a yes shows both."""
    what: str
    commands: tuple[tuple[str, ...], ...]
    root: bool
    refusal: str = ""
    blocked: bool = False
    words: str = ""
    kind: str = ""
    text: str | None = None
    text_heading: str = ""

    @property
    def command_line(self) -> str:
        """The shell-joined argv, one per command, joined with &&; "" for a
        tool with no command line."""
        return " && ".join(shlex.join(argv) for argv in self.commands)

    @property
    def shown(self) -> str:
        """What a surface shows in its command slot: the command line, or for
        a tool with no command line the sentence naming its act."""
        return self.command_line or self.what


def _pkm_act(argv: tuple[str, ...]) -> str:
    """One pkm command line, in words, read from its own argv."""
    verb = argv[1] if len(argv) > 1 else ""
    rest = argv[2:]
    names = [w for w in rest if not w.startswith("-")]
    package = names[0] if names else ""
    if verb == "list":
        return "list the installed packages"
    if verb == "search":
        return f"search the package index for {package!r}"
    if verb == "info":
        return f"show the details of the package {package!r}"
    if verb == "verify":
        return f"verify the installed files of the package {package!r}"
    if verb == "install":
        return f"install the package {package!r} and the packages it needs"
    if verb == "remove":
        return f"remove the package {package!r}"
    if verb == "sync":
        return "refresh the package index"
    if verb == "upgrade" and "--all" in rest:
        return ("upgrade every installed package that has a newer signed "
                "build, leaving held packages and the kernel (linux-kernel) as "
                "they are")
    if verb == "upgrade":
        return f"upgrade the package {package!r}"
    return f"run pkm {shlex.join(argv[1:])}"


def _install_sentence(package: str, plan: dict) -> str:
    """An install, with everything it brings (package_questions.install_plan)."""
    asked = f"Install the package {package!r}"
    names = plan.get("packages")
    if names is None:
        return (f"{asked}. Whether it needs other packages could not be read "
                f"({plan.get('unread') or 'no reason given'}); if it needs "
                f"any, nothing is installed.")
    others = [name for name in names if name != package]
    if others:
        asked += (f" and the {len(others)} packages it needs" if len(others) > 1
                  else " and the one package it needs")
        sentence = f"{asked}: {plan['sizes']}: {', '.join(names)}."
    elif names:
        sentence = f"{asked} and no other: {plan['sizes']}."
    else:
        sentence = f"{asked}. pkm's record holds it already, so no package is added."
    if plan.get("license"):
        sentence += (f" It downloads the vendor's own program as well, under "
                     f"the vendor's license: {plan['license']}.")
    return sentence


def _install_named_by(command: object) -> "tuple[list[str], bool]":
    """The packages a `pkm install` command line names, and whether it answers
    pkm's question itself (--yes); ([], False) for any other line, and for one
    that installs a file (--archive), which its card shows by its path."""
    try:
        words = shlex.split(str(command or ""))
    except ValueError:
        return [], False
    if words[:1] not in (["pkm"], ["/usr/bin/pkm"]) or words[1:2] != ["install"]:
        return [], False
    flags = {word for word in words[2:] if word.startswith("-")}
    if not flags <= {"--yes", "-y"}:
        return [], False
    return [word for word in words[2:] if not word.startswith("-")], bool(flags)


def with_home_folder(call: ToolCall) -> ToolCall:
    """The call with the person's home folder in the place of ~ in the command
    it runs (run_command.home_written_out); any other call as it is. Made before
    anything reads the call, so the classifier, the protected paths, the card,
    the record and the run read one path."""
    command = call.arguments.get("command") if isinstance(call.arguments, dict) else None
    if call.name != "run_command" or not isinstance(command, str):
        return call
    from intergen.tools.run_command import home_written_out
    written = home_written_out(command)
    return call if written == command else replace(
        call, arguments={**call.arguments, "command": written})


def with_install_plan(call: ToolCall) -> ToolCall:
    """The call with what pkm would install for it now, for an install; any
    other call as it is. Read once, before the card: the card, the approval
    and the run then all have the one list. What the call itself carried under
    that name is never kept. `pkm install NAME` asked for as a command is the
    package tool's install: the same command line runs, with its list."""
    from intergen.tools.manage_packages import INSTALL_PLAN
    if call.name == "run_command" and isinstance(call.arguments, dict):
        named, _ = _install_named_by(call.arguments.get("command"))
        if len(named) == 1:
            call = replace(call, name="manage_packages",
                           arguments={"action": "install", "package": named[0]})
    args = call.arguments
    if call.name != "manage_packages" or not isinstance(args, dict):
        return call
    asked = {key: value for key, value in args.items() if key != INSTALL_PLAN}
    package = str(asked.get("package", "") or "").strip()
    if asked.get("action") == "install" and package:
        from intergen.package_questions import PackageRecord, RecordUnreadable
        try:
            asked[INSTALL_PLAN] = PackageRecord().install_plan(package)
        except RecordUnreadable as exc:
            asked[INSTALL_PLAN] = {"unread": str(exc)}
    return call if asked == args else replace(call, arguments=asked)


def without_install_plan(call: ToolCall) -> ToolCall:
    """The call without a list of what an install brings. That list is the
    registry's own reading (with_install_plan), or the page's for the card it
    raises itself. One that a model wrote into its call, or that an offer was
    staged with, is neither: no reply, card or run ever has it."""
    from intergen.tools.manage_packages import INSTALL_PLAN
    if not isinstance(call.arguments, dict) or INSTALL_PLAN not in call.arguments:
        return call
    return replace(call, arguments={
        key: value for key, value in call.arguments.items() if key != INSTALL_PLAN})


def reading_alone(call: ToolCall) -> ToolCall:
    """The call of the reading alone, for a model's line that is one plain
    reading with filters behind its pipes (`lspci | grep -i wireless`); any
    other call as it is.

    The run tool has no shell, so such a line was refused whole, for a reading
    the same tool makes when it is asked for alone. The filters are never run:
    the call that comes back is what the gates decide, the record holds and the
    model is told, and it carries what was left off (ToolCall.left_off). A line
    that names one of the install's secret files anywhere stays whole, and is
    refused as that."""
    line = call.arguments.get("command") if isinstance(call.arguments, dict) else None
    if call.name != "run_command" or not isinstance(line, str):
        return call
    from intergen.tools.run_command import reading_and_filters
    split = reading_and_filters(line)
    if split is None or _names_an_install_secret(call.arguments, ("command",)):
        return call
    reading, filters = split
    return replace(call, arguments={**call.arguments, "command": reading}, left_off=filters)


def _read_whole_or_withheld(call: ToolCall, result: ToolResult) -> ToolResult:
    """The result of a reading whose filters were left off, withheld from the
    model when it is longer than the model is handed whole
    (llm.WHOLE_READING_CHARS): what the filter was to find may stand in the
    part cut off, and a model that does not see it says it is not there."""
    from intergen.llm import WHOLE_READING_CHARS
    if not call.left_off or len(result.content or "") <= WHOLE_READING_CHARS:
        return result
    return replace(result, content_withheld=True, withheld_reason=(
        f"`{call.arguments['command']}` ran, but it printed more than I can read whole, so I "
        f"can't say what is in it and what is not. You can read all of it by running that "
        f"command in a terminal."))


#: The outcome of an install of a package that is here already.
ALREADY_HERE = "already_installed"
FILE_CHANGED = "file_changed"


def _already_here(call: ToolCall) -> "ActDescription | None":
    """An install that would leave its package as it is, refused before any card with the
    package's state in its place: a card for it asked a person to approve nothing
    (2026-12-22, "install firefox" with firefox here, 18 times). None for any other call.
    Read by the registry from the plan it has just made itself (with_install_plan), and not
    in describe_call, which a call as the model wrote it reaches as well."""
    from intergen.tools.manage_packages import INSTALL_PLAN
    if call.name != "manage_packages":
        return None
    state = (call.arguments.get(INSTALL_PLAN) or {}).get("installed")
    if not state:
        return None
    words = (f"{call.arguments['package']} is on this machine already, so there is nothing "
             f"to install. {state}")
    return ActDescription("", (), False, words, False, words, ALREADY_HERE)


#: What a package card says of its own Allow. The act told after the card is gone leaves
#: it out: no approval is waited for, and the command handed over carries no --yes.
PKM_PAUSE_NOTE = " Approving this answers pkm's own confirmation pause (--yes)."


def _pkm_sentence(commands: tuple[tuple[str, ...], ...], plan: dict | None = None) -> str:
    if plan is not None:
        sentence = _install_sentence(commands[0][-1], plan)
    else:
        sentence = ", then ".join(_pkm_act(argv) for argv in commands)
        sentence = sentence[:1].upper() + sentence[1:] + "."
    if any("--yes" in argv for argv in commands):
        sentence += PKM_PAUSE_NOTE
    return sentence


_SYSTEMCTL_CHANGES = {
    "start": "Start", "stop": "Stop", "restart": "Restart", "reload": "Reload",
    "enable": "Enable", "disable": "Disable", "mask": "Mask",
    "unmask": "Unmask",
}
_SYSTEMCTL_READS = {
    "status": "Show the status of {unit}",
    "is-active": "Check whether {unit} is running",
    "is-enabled": "Check whether {unit} is enabled",
    "is-failed": "Check whether {unit} has failed",
    "show": "Show the properties of {unit}",
    "cat": "Show the unit file of {unit}",
    "list-dependencies": "List the dependencies of {unit}",
}
_SYSTEMCTL_LISTINGS = {
    "list-units": "List the units",
    "list-unit-files": "List the unit files",
    "list-timers": "List the timers",
    "list-sockets": "List the sockets",
}


def _systemctl_sentence(argv: tuple[str, ...]) -> str:
    """One systemctl command line, in words, read from its own argv."""
    words = [w for w in argv[1:] if w != "--user"]
    verb = words[0] if words else ""
    unit = words[1] if len(words) > 1 else ""
    manager = ("your own (user) service manager" if "--user" in argv
               else "the system service manager")
    if verb == "daemon-reload":
        return (f"Reload the configuration of {manager}: it re-reads every unit "
                f"file, and no unit is started or stopped.")
    if verb in _SYSTEMCTL_CHANGES:
        return f"{_SYSTEMCTL_CHANGES[verb]} {unit} on {manager}."
    if verb in _SYSTEMCTL_READS:
        return _SYSTEMCTL_READS[verb].format(unit=unit) + f" on {manager}."
    if verb in _SYSTEMCTL_LISTINGS:
        matching = f" matching {unit}" if unit else ""
        return f"{_SYSTEMCTL_LISTINGS[verb]}{matching} on {manager}."
    return f"Run systemctl {shlex.join(words)} on {manager}."


def _no_argv_sentence(name: str, args: dict[str, Any]) -> str | None:
    """The fixed sentence for a tool with no command line, naming its one
    argument; None for a tool this table does not know."""
    if name == "read_file":
        return f"Read the file {args.get('path', '')}."
    if name == "analyze_file":
        return f"Analyze the file {args.get('path', '')}."
    if name == "web_search":
        return f"Search the web for {str(args.get('query', ''))!r}."
    if name == "take_screenshot":
        source = str(args.get("source", "") or "")
        return "Take a screenshot" + (f" ({source})." if source else ".")
    if name == "open_application":
        if args.get("list_apps"):
            return "List the applications that can be opened."
        return f"Open the application {str(args.get('name', ''))!r}."
    return None


def _write_target_state(target: Path) -> str | None:
    """What a write's target names when its card is drawn: None when nothing
    is there, "directory", "file" (anything else that is there), or "unknown"
    when it could not be looked at."""
    try:
        st = os.lstat(target)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError:
        return "unknown"
    return "directory" if stat_module.S_ISDIR(st.st_mode) else "file"


def describe_call(tool_call: "ToolCall",
                  tool: "BaseTool | None" = None) -> ActDescription:
    """THE description of a call's act, derived from the argv the tool's own
    builder returns for it. Every consent surface renders this one result."""
    tool_call = with_home_folder(tool_call)
    name = tool_call.name
    args = tool_call.arguments if isinstance(tool_call.arguments, dict) else {}
    tier = _classify_risk_tier(tool, args, name) if tool is not None else (
        _classify_risk_tier(_builtin_tool(name), args, name))
    root = tier is ToolRiskTier.PRIVILEGED_STATE_CHANGING
    if name == "manage_packages":
        from intergen.tools.manage_packages import INSTALL_PLAN, ManagePackagesTool
        pkg_tool = (tool if isinstance(tool, ManagePackagesTool)
                    else ManagePackagesTool())
        commands = pkg_tool.build_commands(args)
        if commands is None:
            reason = (pkg_tool.validate_arguments(args)
                      or "the package tool builds no command for these "
                         "arguments")
            return ActDescription("", (), root, reason)
        built = tuple(tuple(argv) for argv in commands)
        plan = args.get(INSTALL_PLAN) if args.get("action") == "install" else None
        return ActDescription(_pkm_sentence(built, plan), built, root)
    if name == "manage_services":
        from intergen.tools.manage_services import (
            ManageServicesTool, daemon_reload_naming_a_unit)
        svc_tool = (tool if isinstance(tool, ManageServicesTool)
                    else ManageServicesTool())
        refusal = daemon_reload_naming_a_unit(args)
        if refusal:
            return ActDescription("", (), root, refusal)
        argv = svc_tool.build_command(args)
        if argv is None:
            return ActDescription(
                "", (), root,
                f"'{args.get('action', '')}' needs a service name; nothing "
                f"was proposed")
        return ActDescription(_systemctl_sentence(tuple(argv)), (tuple(argv),),
                              root)
    if name == "run_command":
        from intergen.tools.run_command import (
            _SHELL_CONSTRUCT_CHARS, EMPTY_COMMAND_WORDS, SHELL_CONSTRUCT_WORDS,
            UNPARSEABLE_WORDS)
        command = str(args.get("command", "") or "").strip()
        if not command:
            return ActDescription("", (), root, "Error: empty command", True,
                                  EMPTY_COMMAND_WORDS, "invalid_arguments")
        offending = sorted({c for c in command if c in _SHELL_CONSTRUCT_CHARS})
        if offending:
            shown = ", ".join(repr(c) for c in offending)
            # run_command's own words for the same refusal (its execute()),
            # given here, before any card, instead of after an approval.
            return ActDescription(
                "", (), root,
                "This tool runs a single command with no shell, so shell "
                "constructs are not supported (found: " + shown + "). Pipes, "
                "redirection, ; && & , command substitution $(), subshells, "
                "and newlines can't be used here — ask for one plain command "
                "at a time.", True, SHELL_CONSTRUCT_WORDS, "shell_refused")
        try:
            words = shlex.split(command)
        except ValueError as exc:
            return ActDescription(
                "", (), root,
                f"Could not parse the command (unbalanced quotes?): {exc}", True,
                UNPARSEABLE_WORDS, "invalid_arguments")
        several, answered = _install_named_by(command)
        if len(several) > 1 and answered:
            return ActDescription(
                "", (), root,
                "One package is installed at a time here, so that its card "
                "can name everything it brings; nothing was proposed.", False,
                "I install one package at a time, so that you see everything "
                "it brings before you say yes; ask me for one of them",
                "invalid_arguments")
        from intergen.safety import names_private_tmp
        named = names_private_tmp(words)
        if named:
            # A path under the assistant's own /tmp or /var/tmp names nothing
            # the person sees: run_command's own refusal (its execute()), given
            # here, before any card.
            from intergen.tools.run_command import private_tmp_record
            return ActDescription("", (), root, private_tmp_record(*named), False,
                                  tool_process.PRIVATE_TMP_WORDS, "private_tmp")
        from intergen.safety import default_in_private_tmp
        default = default_in_private_tmp(words)
        if default:
            # A program that would read or write there by its own default:
            # run_command's own refusal (its execute()), given here, before any
            # card.
            from intergen.tools.run_command import private_tmp_default_record
            return ActDescription("", (), root, private_tmp_default_record(*default),
                                  False, tool_process.PRIVATE_TMP_WORDS, "private_tmp")
        program = words[0]
        # Resolved as run_command's execute resolves it, in the person's process
        # and under the privileged runner alike: on the fixed TOOL_PATH, so the
        # card names the program that starts.
        if "/" in program:
            resolved = os.path.abspath(program)
        else:
            resolved = shutil.which(program, path=tool_process.TOOL_PATH)
        argv = (resolved or program, *words[1:])
        from intergen.safety import what_a_command_sends
        sends = what_a_command_sends(command)
        replacement = ""
        if (words[:-2] in (["mv", "-T", "--update=all", "--"],
                           ["cp", "-T", "-P", "--remove-destination", "--"])
                and all(os.path.isabs(path) for path in words[-2:])):
            replacement = f" This will replace {words[-1]!r} if it exists."
        return ActDescription(
            f"Run {shlex.join(argv)} as its own short-lived process.{replacement}"
            + (f" {sends}" if sends else ""),
            (argv,), root)
    if name == "write_file":
        from intergen import dispatch_token
        path_text = str(args.get("path", "") or "")
        if not path_text:
            return ActDescription("", (), root, "Error: no path provided")
        try:
            named = dispatch_token.expanduser_for_install_owner(path_text)
            if not named.is_absolute():
                return ActDescription(
                    "", (), root,
                    f"the path {path_text!r} is relative, and a relative path "
                    f"is resolved against a working directory no card can "
                    f"show; nothing was proposed — name the file by its full "
                    f"path, or start it with ~/")
            target = dispatch_token.resolved_for_a_write(named)
        except Exception as exc:  # noqa: BLE001 — the tool's own refusal path
            return ActDescription("", (), root, f"{type(exc).__name__}: {exc}")
        # The file would land in the person's /tmp, but the assistant reads only
        # its own private one (tool_process.in_the_assistants_tmp): it could
        # never read back or show what it wrote there.
        directory = tool_process.in_the_assistants_tmp(named, target)
        if directory:
            return ActDescription(
                "", (), root,
                f"{target} is under {directory}, and the {directory} the "
                f"assistant reads is its own private one, so it could not read "
                f"back or show the file; nothing was proposed", False,
                tool_process.PRIVATE_TMP_WORDS, "private_tmp")
        # The act as the tool will do it, from what is at the target now: a
        # card never says "if it exists" about a file the tool can see.
        content = str(args.get("content", "") or "")
        size = len(content)
        chars = f"{size} character{'' if size == 1 else 's'}"
        # The card shows the text whole on every surface, or there is no card.
        if len(content.encode("utf-8", "surrogatepass")) > MAX_WRITTEN_TEXT_BYTES:
            most = f"{MAX_WRITTEN_TEXT_BYTES // 1024} KB"
            return ActDescription(
                "", (), root,
                f"the text to write is {chars} long, more than a card can show "
                f"whole, and nothing is written that you could not read first; "
                f"nothing was proposed — ask for it in parts of at most {most}",
                False,
                f"the text is longer than a card can show you whole, and I write "
                f"nothing you could not read first; ask for it in parts of at "
                f"most {most}", "invalid_arguments")
        there, left_out = _write_target_state(target), None
        if there == "directory":
            return ActDescription(
                "", (), root,
                f"{target} is a directory, not a file, so nothing can be "
                f"written to it; nothing was proposed")
        if args.get("create_only"):
            if there == "file":
                return ActDescription(
                    "", (), root,
                    f"{target} already exists, and a create never replaces a "
                    f"file; nothing was proposed")
            sentence = (f"Create the new file {target} with {chars}; a file "
                        f"already there is refused, never replaced")
        elif args.get("append"):
            if there is None:
                sentence = f"Append {chars} to {target}, a new file"
            elif there == "unknown":
                sentence = (f"Append {chars} to the end of {target}; whether a "
                            f"file is already there could not be checked, and "
                            f"one that is keeps what it holds")
            else:
                sentence = (f"Append {chars} to the end of {target}, on a new "
                            f"line after what it holds now")
        elif there is None:
            sentence = f"Write {chars} to {target}, a new file"
        elif there == "unknown":
            sentence = (f"Write {chars} to {target}; whether a file is already "
                        f"there could not be checked, and one that is will "
                        f"have its content replaced")
        else:
            left_out = lines_left_out(target, content)
            sentence = (f"Write {chars} to {target}; this file exists and "
                        f"{_what_stays(left_out, size)}")
        if args.get("create_dirs"):
            sentence += "; missing parent directories are created"
        added = bool(args.get("append")) and there is not None
        return ActDescription(sentence + ".", (), root, text=content,
                              text_heading=_text_heading(content, added, left_out))
    if name in ("read_file", "analyze_file"):
        path_text = str(args.get("path", "") or "")
        if path_text:
            # The path as the tool resolves it (its execute()), and as asked:
            # under the assistant's own /tmp or /var/tmp, it is not the file
            # the person means, and the tool refuses it in the same words.
            asked = os.path.abspath(os.path.expanduser(path_text))
            directory = tool_process.in_the_assistants_tmp(asked, Path(asked).resolve())
            if directory:
                return ActDescription(
                    "", (), root,
                    f"{path_text!r} is under {directory}, and the {directory} "
                    f"the assistant reads is its own private one, not the one "
                    f"the person sees; nothing was proposed", False,
                    tool_process.PRIVATE_TMP_WORDS, "private_tmp")
    sentence = _no_argv_sentence(name, args)
    if sentence is not None:
        return ActDescription(sentence, (), root)
    payload = json.dumps(args, sort_keys=True)
    return ActDescription(
        f"Send this to the external tool {name}: {payload} — what it does with "
        f"it is decided outside this machine's own tools.", (), root)


def _builtin_tool(name: str) -> "BaseTool | None":
    """A fresh instance of a built-in tool by name, for a caller that has none
    to hand (the risk tier reads the tool's own classification)."""
    from intergen.tools.manage_packages import ManagePackagesTool
    from intergen.tools.manage_services import ManageServicesTool
    from intergen.tools.run_command import RunCommandTool
    from intergen.tools.write_file import WriteFileTool
    return {"manage_packages": ManagePackagesTool,
            "manage_services": ManageServicesTool,
            "run_command": RunCommandTool,
            "write_file": WriteFileTool}.get(name, lambda: None)()


#: The most lines of a file a card names by their words, and the most characters
#: that a second one and the next may fill: the card's first line stays in view.
_LINES_NAMED, _NAMED_CHARS = 5, 240


def _what_stays(left_out: "tuple[int, list[tuple[int, str]]] | None", size: int) -> str:
    """What the card's sentence says becomes of a file that a write of ``size`` characters replaces, by the
    count of its lines alone (add_to_file.lines_left_out): the sentence is also told in the conversation and
    on a notice's command line, so the words of the file stand in _text_heading."""
    becomes = "its content will be replaced" if size else "will be emptied"
    if left_out is None:
        return (f"{becomes}; what it holds could not be read as text, so the "
                f"lines that go are not named")
    lines, gone = left_out[0], len(left_out[1])
    if not size:
        return becomes
    if not lines:
        return "holds no text now"
    if not gone:
        return f"{becomes}; every line of text in it stays"
    if gone == lines:
        return f"{becomes}; no line of text in it stays"
    return (f"{becomes}; {gone} of its {lines} lines of text "
            f"{'is' if gone == 1 else 'are'} left out")


def _text_heading(content: str, added: bool,
                  left_out: "tuple[int, list[tuple[int, str]]] | None") -> str:
    """The card's line above the text of a write, with the count of its lines:
    a text that goes on below what a surface shows at once is seen to. Before
    it, the lines of the file that the text leaves out, the first in their
    words, with the straight quotes a line of code is full of, and the rest
    by their count."""
    gone = left_out[1] if left_out else []
    named: list[str] = []
    for number, line in gone[:_LINES_NAMED]:
        told = f"line {number}, {name_in_quotes(line, '“”„‟')}"
        if named and len("; ".join((*named, told))) > _NAMED_CHARS:
            break
        named.append(told)
    more = len(gone) - len(named)
    if more:
        named.append(f"and {more} more line{'' if more == 1 else 's'}")
    where = f"What will be left out of it: {'; '.join(named)}. " if named else ""
    where += "What will be added at its end" if added else "What will stand in it"
    if not content:
        return f"{where}: nothing."
    lines = content.count("\n") + (not content.endswith("\n"))
    return f"{where}, {lines} line{'' if lines == 1 else 's'}:"


def written_text(tool_call: "ToolCall") -> tuple[str, str] | None:
    """(the card's heading, the whole text) of a file write, from describe_call;
    None for every other act."""
    act = describe_call(tool_call)
    return None if act.text is None else (act.text_heading, act.text)


def card_action_description(tool_call: "ToolCall") -> tuple[str, str]:
    """(what, command) for a state-changing action: the plain-language sentence
    and the concrete command line, both from describe_call — so the card shows
    the shell-joined argv the tool's own builder returns, and for a tool with no
    command line the sentence naming its act.

    Lives here, beside honest_handoff_message, because more than one surface
    needs it: the web review card renders it, and the router renders it when a
    dispatch it drove was denied at the gate. Two copies would drift, and the
    drift would be invisible — each surface would look right on its own.
    """
    act = describe_call(tool_call)
    return act.what, act.shown


def _sudo_at_a_terminal(act: ActDescription, argv) -> bool:
    """Whether one of the act's commands goes to a person with sudo before it:
    the act runs as root here, the command needs root by its own program's
    classification (_needs_root_by_its_own_classification), and it does not
    act on the account itself (a --user command)."""
    return (act.root and not _runs_as_the_account(shlex.join(argv))
            and _needs_root_by_its_own_classification(argv))


def terminal_needs_root(act: ActDescription) -> bool:
    """Whether any command of the act goes to a person with sudo before it."""
    return any(_sudo_at_a_terminal(act, argv) for argv in act.commands)


def _terminal_line(act: ActDescription) -> str:
    """The act's command line as a person types it at a terminal: pkm's --yes
    dropped (a person there answers pkm's own pause), and sudo before each
    command that needs root by its own classification when the act runs as
    root (_sudo_at_a_terminal): none when it runs on the person's own manager,
    none before a read such as `systemctl --failed`, and none before a command
    that acts on the account itself (a --user command)."""
    lines = []
    for argv in act.commands:
        words = [w for w in argv
                 if not (os.path.basename(argv[0]) == "pkm" and w == "--yes")]
        line = shlex.join(words)
        lines.append(f"sudo {line}" if _sudo_at_a_terminal(act, words)
                     else line)
    return " && ".join(lines)


def handoff_command(tool_call: "ToolCall") -> str:
    """The concrete command to hand a person for an action they can run
    themselves — ONLY for tools whose action maps to a real command line
    (manage_packages / manage_services / run_command), and only for a call that
    is not refused. Empty for tools where no such line exists (write_file /
    take_screenshot / analyze_file / …), so the honest handoff omits a bogus
    command rather than inventing one."""
    if tool_call.name not in ("manage_packages", "manage_services", "run_command"):
        return ""
    act = describe_call(tool_call)
    if act.refusal or not act.commands:
        return ""
    return _terminal_line(act)


#: How the registry's result opens when a tool's own argument validation
#: refused a call, before the gate and before any card; the refusal message
#: reads the reason after it.
VALIDATION_REFUSED = "Validation error: "


def _secret_refusal_told(tool_call: "ToolCall",
                         tool_result: "ToolResult") -> str:
    """What a person is told about a call the registry refused for naming one of
    the assistant's own credential files: the action's kind and the credential
    refusal, nothing of the call. Computed from the call's arguments alone, since
    describing the act reads a write's target, and the target is the credential
    file. A command that also carries a shell construct is told that after the
    credential refusal, in run_command's own words: the screen that refused it
    first before the credential screen came first told the person that much, and
    they keep it."""
    line = refusal_without_handoff(tool_call, tool_result)
    if tool_call.name != "run_command":
        return line
    from intergen.tools.run_command import (_SHELL_CONSTRUCT_CHARS,
                                            SHELL_CONSTRUCT_WORDS)
    args = tool_call.arguments if isinstance(tool_call.arguments, dict) else {}
    command = str(args.get("command", "") or "")
    if not any(c in _SHELL_CONSTRUCT_CHARS for c in command):
        return line
    return f"{line} Separately, {SHELL_CONSTRUCT_WORDS}."


def gate_refusal_message(tool_call: "ToolCall", tool_result: "ToolResult",
                         tool_obj: "BaseTool | None" = None) -> str:
    """What a person is told when the registry did NOT run a held/denied action.

    A BLOCKED action (a destructive command the safety tier hard-refuses) NEVER
    gets a "run it yourself" command — that would hand the person the very thing
    the block exists to prevent (fail-closed, security-first); it is told in the
    block's own words. A call whose command line may not be handed over
    (handoff_withheld) is told the kind of action and why it did not run, and
    nothing of the call itself; any other call refused before any card gets its
    reason; the person's own call with no command line is told the action and
    why (refusal_without_handoff). A state-changing action of the person's own
    that was denied, or that had no consent surface, gets the 3-part honest
    handoff, so the person is honestly advised of the real path forward rather
    than dead-ended.

    THE SINGLE SOURCE for every surface. The web panel's tool-call loop renders
    its refusal here, and so does the router when a dispatch it drove was denied
    at the card — before that, the router delivered the registry's audit string
    ("Tool call denied by user via review modal.") to the person, because the
    renderer written for this case could not be reached from that path.

    A REFUSAL IN ITS OWN WORDS (ToolResult.refusal) is told in them: the launch
    boundary's entry and remedy, the shell-free executor's reason, a tool's own
    check, the image gate's sentence. Code-owned words, so they are never a
    command to run; told in the classifier's line, or as the approval a person
    could not give here, they dropped what the person needs to mend it.

    A CALL THAT NAMED A CREDENTIAL FILE is told the credential refusal from its
    arguments alone (_secret_refusal_told), before any description of its act.
    """
    if getattr(tool_result, "outcome", "") == "secret_refused":
        return _secret_refusal_told(tool_call, tool_result)
    if getattr(tool_result, "blocked", False):
        return refusal_without_handoff(tool_call, tool_result)
    # A refusal's own words, and a reason, can name the call's operand: shown
    # through the display sanitizer, as every consent surface shows them.
    words = sanitize_for_display(str(getattr(tool_result, "refusal", "") or "").strip())
    if words:
        if (getattr(tool_result, "executed", True)
                or getattr(tool_result, "outcome", "") in (ALREADY_HERE, FILE_CHANGED)):
            # Refused after its act ran (the image gate): the words say what
            # was refused, and nothing claims that nothing ran. Nor of an
            # install of what is here: its words answer the person whole.
            return words
        return f"Nothing was run: {words.rstrip('.')}."
    act = describe_call(tool_call, tool_obj)
    if act.blocked:
        return refusal_without_handoff(tool_call, tool_result)
    withheld = handoff_withheld(tool_call, tool_result, tool_obj)
    content = str(getattr(tool_result, "content", "") or "")
    reason = act.refusal or (content[len(VALIDATION_REFUSED):]
                             if content.startswith(VALIDATION_REFUSED) else "")
    if reason and not withheld:
        # Refused before any card: the reason, never a command to run.
        return f"Nothing was run: {sanitize_for_display(reason).rstrip('.')}."
    command = handoff_command(tool_call)
    if withheld or not command:
        return refusal_without_handoff(tool_call, tool_result,
                                       name_the_call=not withheld)
    return honest_handoff_message(act.what, command, terminal_needs_root(act),
                                  outcome=getattr(tool_result, "outcome", "") or "")


def refused_as_written(tool_call: "ToolCall", tool_result: "ToolResult",
                       *typed: str) -> str:
    """Why a call the model made ran nothing, in words for the model, when how
    the call was written is all that was refused; "" for every other result.

    Four such calls: a command line for a shell, which run_command has none of;
    a line blocked only for a program that cannot run in here
    (safety.reading_not_run_here); an act on a service with no service named;
    and a file read by a name that is not there. The model is told these words
    and has one more try. A person told them read a sentence about our tools as
    the answer to "find my resume", and a hard refusal as the answer to "my wifi
    is slow". A line or a file name that stands in ``typed``, the turn's own
    text, is the person's: they are told why it was not run or read."""
    if tool_result.success or getattr(tool_result, "executed", True):
        return ""
    args = tool_call.arguments if isinstance(tool_call.arguments, dict) else {}
    outcome = getattr(tool_result, "outcome", "") or ""
    content = str(tool_result.content or "").removeprefix(VALIDATION_REFUSED)
    said = "\n".join(" ".join((text or "").split()) for text in typed).casefold()
    if tool_call.name == "manage_services":
        named = str(args.get("service") or "").strip()
        return content if outcome == "invalid_arguments" and not named else ""
    if tool_call.name in ("read_file", "analyze_file"):
        name = os.path.basename(str(args.get("path") or "").strip())
        return content if outcome == "not_found" and name.casefold() not in said else ""
    line = " ".join(str(args.get("command") or "").split())
    if tool_call.name != "run_command" or not line or line.casefold() in said:
        return ""
    if not getattr(tool_result, "blocked", False):
        if outcome != "shell_refused" or not content:
            return ""
        from intergen.tools.run_command import plain_retry
        # Keep the original quoting and spaces inside arguments. Only
        # the model's existing retry message may name this suggestion.
        plain = plain_retry(str(args["command"]))
        if plain:
            retry = json.dumps({**args, "command": plain}, ensure_ascii=False)
            return f"{content} Retry run_command with {retry}."
        return content
    from intergen.safety import reading_not_run_here
    from intergen.tools.run_command import (_SHELL_CONSTRUCT_CHARS,
                                            SHELL_CONSTRUCT_WORDS)
    why = reading_not_run_here(line)
    if why and _SHELL_CONSTRUCT_CHARS & set(line):
        why += f" And {SHELL_CONSTRUCT_WORDS}."
    return why


def one_more_try(tool_call: "ToolCall", why: str) -> str:
    """What the model is told before its one more try: the call it made, ``why``
    it was refused (refused_as_written), and what it may do now."""
    call = json.dumps(tool_call.arguments, ensure_ascii=False)
    return (f"You have already called {tool_call.name} for this request, with "
            f"{call}. That call was refused and nothing ran. {why}\n"
            f"Now make one call that keeps to this, or answer the request in "
            f"words if no call can. The person has not seen that call: do not "
            f"mention it.")


# ── A HELD ACT THAT SUCCEEDED, TOLD IN THE CODE'S WORDS (2026-11-04) ──────────
#
# A call that changes something is told its success from the tool's own result,
# never in a model's paraphrase of it. Told by the model, a write's success came
# back as "the command was added to the file" over a result that said "Created
# <path> (1 lines)" (the 2B, a write-to-path ask): an act the tool did not do,
# and "added" would tell a replace as an append. The card describes the act from
# the call before it runs (describe_call); this is the same act after it ran,
# from the result: a write's created, replaced or unchanged and the whole path,
# its size from the call's own content (the figure the card showed; the result
# carries a line count, never a size), and a command's own line with what it
# printed. The four built-in tools whose held acts change something have the
# line, and so has an application opened: the launch tool's own sentence says
# what became of it, and told by the model a program just started was "already
# running" (the 9B, 2026-12-23). Every other tool is told as before (a
# screenshot's picture is what the person asked to have described, and a
# handler outside this machine's own tools says what it did in its own result).
_SUCCESS_LINE_TOOLS = frozenset({"write_file", "manage_services",
                                 "manage_packages", "run_command"})


def _the_held_act(tool_call: "ToolCall", tool_obj: "BaseTool | None" = None) -> str:
    """How the code names an act it tells the outcome of: the command line of
    its card, or a write by its path, shown through the display sanitizer as
    every consent surface shows it. "" for a call the code does not tell: one
    of another tool, one that changes nothing (its tier), and one its own tool
    refuses before any card."""
    name = tool_call.name
    args = tool_call.arguments if isinstance(tool_call.arguments, dict) else {}
    if name not in _SUCCESS_LINE_TOOLS:
        return ""
    tool_obj = tool_obj if isinstance(tool_obj, BaseTool) else _builtin_tool(name)
    if _classify_risk_tier(tool_obj, args, name) not in (
            ToolRiskTier.USER_SCOPE_STATE_CHANGING,
            ToolRiskTier.PRIVILEGED_STATE_CHANGING):
        return ""
    if name == "write_file":
        path = sanitize_for_display(str(args.get("path", "") or ""))
        return f"The write to {path}" if path else "The write"
    act = describe_call(tool_call, tool_obj)
    return "" if act.refusal else sanitize_for_display(act.command_line or "")


def _the_write_told(args: dict[str, Any], content: str) -> str:
    """write_file's success from its own result: "Created P (N lines)",
    "Updated P:" or "Appended N characters to P:" over a diff, or "No changes needed — … : P", with the
    never-list's untrusted banner kept first when the result opens with it."""
    from intergen.tools.write_file import _UNTRUSTED_BANNER
    banner = ""
    if content.startswith(_UNTRUSTED_BANNER):
        banner, content = _UNTRUSTED_BANNER, content[len(_UNTRUSTED_BANNER):]
    first = content.split("\n", 1)[0]
    size = len(str(args.get("content", "") or ""))
    chars = f"{size} character{'' if size == 1 else 's'}"
    # The path is the act's object: shown through the display sanitizer below,
    # as every consent surface shows it. A shape this does not know stays the
    # tool's own words.
    if first.startswith("Created ") and first.endswith(")") and " (" in first:
        path = sanitize_for_display(first[len("Created "):first.rindex(" (")])
        line = (f"Created {path}, a new empty file." if size == 0 else
                f"Wrote {chars} to {path}, a new file.")
    elif first.startswith("Updated ") and first.endswith(":"):
        path = sanitize_for_display(first[len("Updated "):-1])
        line = (f"Emptied {path}: what it held was replaced with nothing."
                if size == 0 else
                f"Wrote {chars} to {path}, replacing what it held.")
    elif first.startswith("Appended ") and first.endswith(":") and " to " in first:
        path = sanitize_for_display(first.split(" to ", 1)[1][:-1])
        words = str(args.get("content", "") or "").strip("\n")
        # A short line is told as it was added, a longer text by its size.
        added = (f'"{sanitize_for_display(words)}"'
                 if len(words) <= 60 and "\n" not in words else chars)
        line = f"Added {added} to {path}, after what it held."
    elif first.startswith("No changes needed") and ": " in first:
        path = sanitize_for_display(first.split(": ", 1)[1])
        line = f"{path} already held exactly that, so nothing was changed."
    else:
        # A shape this does not know is told in the tool's own words, never
        # handed to the model.
        line = outside_words.shown(content.strip())
    return banner + line


def _the_launch_told(tool_call: "ToolCall", content: str) -> str:
    """open_application's own sentence for the application it was asked to
    open, whatever became of it ("Launched Firefox", "Firefox did not stay
    running: ..."): the tool writes it for a person. "" for its list of
    applications, a reading the model may phrase."""
    if isinstance(tool_call.arguments, dict) and tool_call.arguments.get("list_apps"):
        return ""
    told = outside_words.plain(sanitize_for_display(str(content or "").strip()))
    return told if not told or told.endswith((".", "!", "?")) else f"{told}."


def success_line(tool_call: "ToolCall", content: str,
                 tool_obj: "BaseTool | None" = None) -> str:
    """The code-owned line for a call of the four tools above that SUCCEEDED
    and whose act changes something (its risk tier is user-scope or privileged
    state-changing), from the tool's own result `content`; "" for a call that
    changes nothing (a read, which the model may phrase), for any other tool
    but open_application (_the_launch_told), and for a call its own tool
    refuses before any card (it never ran as a held act, so there is no act to
    tell).

    THE SINGLE SOURCE for every surface, as gate_refusal_message is for a call
    that ran nothing: the router's template step, its model tool route and the
    browser's stream path all tell a success from here, so the model is never
    asked to say what a state-changing act did."""
    if tool_call.name == "open_application":
        return _the_launch_told(tool_call, content)
    act = _the_held_act(tool_call, tool_obj)
    if not act:
        return ""
    content = str(content or "")
    if tool_call.name == "write_file":
        return _the_write_told(
            tool_call.arguments if isinstance(tool_call.arguments, dict) else {}, content)
    # What the command printed is its own output.
    printed = content.strip()
    if not printed or printed == "(no output)":
        return f"{act} finished successfully, with no output."
    return f"{act} finished successfully. It printed:\n\n{outside_words.block(printed.split(chr(10)))}"


# ── A HELD ACT THAT FAILED, TOLD IN THE CODE'S WORDS (2026-12-23) ─────────────
#
# The other half of the line above. A held act that ran and did not succeed was
# still handed to the model: over an install that ended with exit 1 it said the
# package was installed, over a password request the person had dismissed that
# the safety layer had blocked the write, and where the tool asked for a
# terminal it left that step out. The tool's own words give the reason; what is
# written around them for the record (the labels of the streams, the exit
# status, the registry's measurements of a privileged dispatch) is left out.

#: The registry's list at the end of a failed privileged dispatch's result
#: (_privileged_failure_result): what it measured, then what the runner's
#: starter said on its error stream.
_DISPATCH_REPORT_RE = re.compile(
    r" \[exit code: -?\d+; " + re.escape(_PKEXEC_RUNNER_PATH) + r": (?P<rest>.*)\]\Z",
    re.DOTALL)
#: How the result of a dispatch whose wait ran out opens (_execute_privileged's
#: own sentences follow, written for the person as well).
_NOT_KNOWN_OPENS = "the outcome of {tool} is not known. "
#: How that result opens when the program it started printed nothing.
_DISPATCH_UNEXPLAINED = "the privileged dispatch of {tool} did not complete (exit "
#: What pkexec prints when it ends without starting the program (pkexec(1)),
#: beside what the person is told; the last is the machine's lack of a way to
#: ask, where the person's own terminal has one.
_NO_PASSWORD_ASKED = "your password could not be asked for here"
_PKEXEC_STARTED_NOTHING = (
    ("Error executing command as another user: Request dismissed",
     "the request for your password was dismissed"),
    ("Error executing command as another user: Not authorized",
     "administrator rights were not given"),
    ("Error creating textual authentication agent: ", _NO_PASSWORD_ASKED),
)
_ERROR_STREAM_RE = re.compile(r"^\[stderr\][ \t]*\n?", re.MULTILINE)
_EXIT_STATUS_RE = re.compile(r"^\[exit code: -?\d+\][ \t]*(?:\n|\Z)", re.MULTILINE)
#: pkm's completion line for one package of a transaction (pkm/output.py,
#: Reporter.installed): its place and the transaction's count.
_INSTALLED_OF_RE = re.compile(r"^[ \t]*Installed[ \t]+\S+ \S+[ \t]+\[(\d+)/(\d+)\][ \t]*$",
                              re.MULTILINE)
#: The most lines of a failed run's words a person is told; the whole of what
#: it printed stays beside the answer.
_FAILURE_LINES = 12
#: The tools that write the exit status of every run that failed into its result:
#: words of theirs without one, and with no other end recorded (the result's
#: outcome), have no run behind them.
_WRITES_ITS_EXIT_STATUS = frozenset({"run_command", "manage_packages"})


def _why_it_failed(tool_name: str, content: str) -> tuple[str, str]:
    """(why nothing was started, the run's own words) of a failed result: the
    first only where pkexec ended without starting the program, and then
    without the second."""
    report = _DISPATCH_REPORT_RE.search(content)
    if report:
        content = content[:report.start()]
        said = report["rest"].partition("; it said: ")[2].strip()
        if content.startswith(_DISPATCH_UNEXPLAINED.format(tool=tool_name)):
            for words, told in _PKEXEC_STARTED_NOTHING:
                if said.startswith(words):
                    return told, ""
            content = said
    # A command says why on either stream, pkm on its error stream alone.
    said = (_ERROR_STREAM_RE.sub("", content) if tool_name == "run_command"
            else _ERROR_STREAM_RE.split(content)[-1])
    words = _EXIT_STATUS_RE.sub("", said).strip()
    return "", "" if words == "(no output)" else words


def _who_reported(tool_call: "ToolCall", act: str, content: str) -> str:
    """Whose words a failed run's are: "it", or the command of a sequence they
    stand under (an update refreshes the index, then upgrades)."""
    from intergen.tools.manage_packages import SEQUENCE_COMMAND_LINE
    if tool_call.name != "manage_packages":
        return "it"
    named = [line.removeprefix(SEQUENCE_COMMAND_LINE) for line in content.split("\n")
             if line.startswith(SEQUENCE_COMMAND_LINE)]
    return next((command for command in reversed(named) if command and command in act), "it")


def _the_capture_not_made(tool_call: "ToolCall", content: str) -> str:
    """take_screenshot's failure from its own result ("Capture failed: ...")."""
    source = (tool_call.arguments.get("source")
              if isinstance(tool_call.arguments, dict) else None)
    what = "a picture with the webcam" if source == "webcam" else "the screenshot"
    why = outside_words.plain(sanitize_for_display(
        " ".join(content.strip().removeprefix("Capture failed:").split()))).rstrip(".")
    return (f"I couldn't take {what}: {why}." if why else
            f"I couldn't take {what}, and no reason was given.")


def failure_line(tool_call: "ToolCall", tool_result: "ToolResult",
                 tool_obj: "BaseTool | None" = None) -> str:
    """The code-owned line for a call success_line would tell that RAN AND DID
    NOT SUCCEED: that the act did not succeed, or did not finish, or that it is
    not known whether it succeeded (the result's outcome), and the tool's own
    words for why, by their end where they are long; words with no run behind
    them, as the tool wrote them; how many packages a transaction had
    installed before it stopped; and the line to type, where the tool asks for
    a terminal or no password could be asked for here, on the terms every
    refusal hands one over (handoff_withheld). A capture that failed is told
    too, with its reason: there is no picture for the model to describe, and it
    offered to install a part that was in place. "" for a success, for a call
    that did not run or that a boundary refused in its own words
    (gate_refusal_message tells those), and for every other call success_line
    does not tell."""
    if (getattr(tool_result, "success", False)
            or not getattr(tool_result, "executed", True)
            or getattr(tool_result, "blocked", False)
            or getattr(tool_result, "refusal", "")):
        return ""
    content = str(getattr(tool_result, "content", "") or "")
    if tool_call.name == "open_application":
        return _the_launch_told(tool_call, content)
    if tool_call.name == "take_screenshot":
        return _the_capture_not_made(tool_call, content)
    act = _the_held_act(tool_call, tool_obj)
    if not act:
        return ""
    ended = getattr(tool_result, "outcome", "")
    not_started, words = _why_it_failed(tool_call.name, content)
    if (words and not ended and tool_call.name in _WRITES_ITS_EXIT_STATUS
            and "[exit code: " not in content):
        return words
    what = f"{act} did not succeed"
    if ended == RUN_NOT_FINISHED:
        what = f"{act} did not finish"
    elif ended == RUN_OUTCOME_NOT_KNOWN:
        named = act.replace("The write", "the write", 1) if tool_call.name == "write_file" else act
        what = f"It is not known whether {named} succeeded"
    if not_started:
        told = f"{act} did not succeed: {not_started}, so nothing was done."
    elif content.startswith(_NOT_KNOWN_OPENS.format(tool=tool_call.name)):
        told = f"{what}. {words.removeprefix(_NOT_KNOWN_OPENS.format(tool=tool_call.name))}"
    elif not words:
        told = (f"{what}: what ran it ended without saying what it had done."
                if ended == RUN_OUTCOME_NOT_KNOWN else f"{what}, and it gave no reason.")
    else:
        lines = words.split("\n")
        who = _who_reported(tool_call, act, content)
        reported = (f"{'It' if who == 'it' else who} reported:" if len(lines) <= _FAILURE_LINES
                    else f"The end of what {who} reported:")
        came = _INSTALLED_OF_RE.findall(content)
        so_far = (f" {came[-1][0]} of {came[-1][1]} packages were installed before it stopped."
                  if came else "")
        told = (f"{what}.{so_far} {reported}\n\n"
                + outside_words.block("\n".join(lines[-_FAILURE_LINES:]).strip().split("\n")))
    tool_obj = tool_obj if isinstance(tool_obj, BaseTool) else _builtin_tool(tool_call.name)
    if (not_started == _NO_PASSWORD_ASKED
            or "interactive terminal" in " ".join(words.split())):
        command = ("" if handoff_withheld(tool_call, tool_result, tool_obj)
                   else handoff_command(tool_call))
        if command:
            told += ("\n\nYou can do it yourself in a terminal:\n\n"
                     f"`{sanitize_for_display(command)}`")
    return told


def handoff_withheld(tool_call: "ToolCall", tool_result: "ToolResult | None" = None,
                     tool_obj: "BaseTool | None" = None) -> str:
    """Why the command line of a call that ran nothing must NOT be handed to the
    person, or "" when it may be. A refusal that hands the refused call back as
    "you can do it yourself" turns the refusal into an instruction in the
    product's own voice, so the line is handed over only for the person's own
    ask, and never for:

      * a call whose arguments name an install secret: the registry's own
        screen, asked of the same arguments with the tool's command-line
        parameters, so the renderer and the screen cannot disagree;
      * a call that is not the person's own ask: the provenance the gate read
        once ingress was weighed (ToolResult.effective_provenance), or, for a
        result that carries none, the call's declared one; anything but
        user_direct is a command the person did not give, a page's among them;
      * a call its own tool refused as invalid (a verb the tool does not have),
        or a call naming a tool there is none of: the line would tell the
        person to run a command that cannot work, and the name is the call's;
      * a call its tool's safety tier refuses outright (BLOCKED): the block
        exists to stop that very command, on every path that could repeat it;
      * a call the shell-free executor refused (outcome shell_refused): its line
        is not one plain command, and that refusal is never handed to a person
        as a command to run (ActDescription.blocked), now that its result
        carries its own words rather than the classifier's flag;
      * a call refused outright before any review (REFUSED_WITHOUT_REVIEW: a
        forbidden zone, a governance hard deny): never the assistant's to take,
        so the person is told it, as the zone's own refusal tells them, without
        the command typed out for them.
    """
    arguments = tool_call.arguments if isinstance(tool_call.arguments, dict) else {}
    params = (getattr(tool_obj, "command_line_parameters", ()) or ()) if tool_obj is not None else ()
    secret = _names_an_install_secret(arguments, params)
    if secret is not None:
        return f"the arguments name {secret}"
    provenance = (getattr(tool_result, "effective_provenance", "") or ""
                  if tool_result is not None else "")
    if not provenance:
        provenance = getattr(tool_call.source_of_request, "value", "") or ""
    if provenance != Provenance.USER_DIRECT.value:
        return f"the call is not the person's own ask ({provenance or 'no provenance'})"
    if getattr(tool_result, "outcome", "") == "invalid_arguments" or (
            tool_obj is not None and tool_obj.validate_arguments(arguments)):
        return "its own tool refused the arguments"
    if getattr(tool_result, "outcome", "") == "unknown_tool":
        return "there is no tool by that name"
    if getattr(tool_result, "blocked", False) or (
            tool_obj is not None
            and tool_obj.classify_safety(arguments) == SafetyTier.BLOCKED):
        return "its tool's safety tier refuses it outright"
    if getattr(tool_result, "outcome", "") == "shell_refused":
        return "the shell-free executor refuses it outright"
    if getattr(tool_result, "outcome", "") == REFUSED_WITHOUT_REVIEW:
        return "it was refused outright before any review"
    return ""


# The answers a review callback gives the registry. Only an approval runs the
# held call. "deny" and "deny_conversation" are the person's own refusal and are
# recorded as theirs. The outcomes below are what a review surface answers when
# no person decided, and each is recorded as what happened: a refusal the person
# gave must be told apart, in the record, from a card that went unanswered or a
# review that never worked. An answer the registry does not know is recorded as
# a failed review, and nothing runs on it.
REVIEW_APPROVALS = frozenset({"allow_once", "allow_conversation"})


def _consent_state(user_outcome: str) -> str:
    """The consent state an audit outcome word records, in four words a reader
    of the decision path can use without the list in build_audit_record:
    not_asked (no review was needed and the call ran), granted (the person
    approved it at the card), refused (the person, the gate or the registry said
    no), asked_not_granted (a card was needed and nobody approved it). A word
    this does not know is returned as unknown:<word>, never guessed at. An
    ingress suffix ("+ingress_...") is about the call's result, not its consent,
    and is read past."""
    word = (user_outcome or "").split("+", 1)[0]
    if word == "executed":
        return "not_asked"
    if word in ("allowed_once", "allowed_conversation"):
        return "granted"
    if word in ("denied", "deny_conversation", "egress_blocked",
                "refused_without_review", "dispatch_token_failed",
                SEARCH_NOT_ASKED):
        return "refused"
    if word in ("no_review_ui", "review_timed_out", "review_refused",
                "review_failed", "review_ended"):
        return "asked_not_granted"
    return f"unknown:{word}"
REVIEW_TIMED_OUT = "review_timed_out"
REVIEW_REFUSED = "review_refused"
REVIEW_FAILED = "review_failed"
REFUSED_WITHOUT_REVIEW = "refused_without_review"
REVIEW_ENDED = "review_ended"
# A held call with no review surface at all: nothing could ask the person, so
# nothing runs, and the record says that rather than that they refused.
NO_REVIEW_UI = "no_review_ui"
# The person approved a privileged call and the single-use token that carries
# that approval to the root boundary could not be minted: nothing runs, and
# the record says the token failed, not that the person refused.
DISPATCH_TOKEN_FAILED = "dispatch_token_failed"
# An action the router does not offer again in a conversation because it did
# not run when it was offered before (the loop-killer's handoff).
HANDED_OFF_BEFORE = "handed_off_before"
_REVIEW_NOT_DECIDED = {
    REVIEW_TIMED_OUT: "the review card was not answered before its deadline",
    REVIEW_REFUSED: ("a review card for this call was already open, so a "
                     "second one was refused"),
    REVIEW_FAILED: ("the review card could not be shown, or its answer could "
                    "not be read"),
    REFUSED_WITHOUT_REVIEW: ("this machine refuses the action outright, so no "
                             "review card was raised"),
    REVIEW_ENDED: ("the request it belonged to ended before anyone "
                   "answered its review card"),
}


# The reason a handoff gives for a call that ran nothing, one per outcome the
# registry records on the result (ToolResult.outcome). An outcome not listed
# keeps the handoff's general sentence.
_NOT_RUN_WHY = {
    "denied": "You declined it at the review card, so I didn't run it.",
    "deny_conversation": ("You declined it at the review card for the rest of "
                          "this conversation, so I didn't run it."),
    REVIEW_TIMED_OUT: ("I asked for your approval, and the question wasn't answered "
                       "in time, so it was not done. Ask me again when you're ready "
                       "to answer."),
    REVIEW_REFUSED: "A review card for it was already open, so nothing ran.",
    # True of a window that closed by itself and of one that never opened.
    REVIEW_FAILED: ("I couldn't get your approval: the question closed or couldn't be "
                    "shown, so it was not done. Ask me again when you're ready to "
                    "answer."),
    REFUSED_WITHOUT_REVIEW: ("This machine refuses that action outright, so "
                             "nothing ran."),
    REVIEW_ENDED: ("The request it belonged to ended before its review "
                   "card was answered, so nothing ran."),
    NO_REVIEW_UI: ("There's no way to ask for your approval here, so nothing "
                   "ran."),
    # The recovery step rides with the reason: the record names it, and a
    # person told only that the approval failed has no way to mend it.
    DISPATCH_TOKEN_FAILED: ("You approved it, but the approval couldn't be "
                            "confirmed to the system (its signing key is "
                            "missing or unreadable), so nothing ran. Running "
                            "'intergen setup' provisions the key again."),
    "escalation_refused": ("This assistant runs with administrator actions "
                           "turned off, so nothing ran."),
    "gate_rejected": "It was refused before it reached a review, so nothing ran.",
    # Not the registry's: the router's loop-killer, for an action it does not
    # offer again because it did not run when it came up earlier.
    HANDED_OFF_BEFORE: ("It didn't run when it came up earlier in this "
                        "conversation, so I'm not offering it again."),
}


#: What the audit record of a held call that leaves the machine says first:
#: the class it was held for, never what was read before it (2026-10-22).
NETWORK_EGRESS_HELD = (
    "Held: the call sends a request off this machine, and the person had not "
    "asked for it directly with nothing from outside read in the conversation")

#: What a held act's card says holds it when the behavior matrix would run it
#: ("= execute") and another rule holds it: that rule, never the matrix's cell
#: (2026-11-17). A privileged act waits for the person's approval and then for
#: the administrator password.
HELD_AS_ADMINISTRATOR = (
    "Held: this action runs as administrator, so it waits for your approval, "
    "and then the system asks for your password.")
#: A held act that runs in the person's own process (_classify_risk_tier:
#: held_in_person), by tool.
HELD_IN_PERSON = {
    "run_command": (
        "Held: a command that can start a program or change your own files, "
        "repositories or processes runs only after you see it, and runs as you."),
    "write_file": (
        "Held: a change to a file in your own home is made only after you see "
        "it, and is made as you."),
    "manage_services": (
        "Held: a change to your own services is made only after you see it, "
        "and is made as you."),
}
HELD_IN_PERSON_ANY = (
    "Held: this action changes something in your own account, so it runs "
    "only after you see it, and runs as you.")


#: What came before the model from outside, in the words of a write's card, by
#: kind; {} is its name, in quotes (name_in_quotes).
_READ_FROM_OUTSIDE = {
    "search": "the results of the web search {}",
    "page": "the web page {}",
    "file": "the file {}",
    "screen": "a picture of the screen",
    "camera": "a picture the camera took",
    "picture": "the picture {}",
    "command": "what the command {} brought back",
    "printed": "what the command {} printed",
    "log": "the last log lines of the service {}",
    "tool": "what the outside tool {} answered",
    # A conversation opened again whose file keeps no list (IngressTracker.take_up).
    "not known": "not known, for it was saved without a list",
}
#: How many of them a card names, the latest; the others are counted.
_NAMED_ON_A_CARD = 4


def read_before_sentence(tool_name: str, tracker: IngressTracker) -> str:
    """What the card of a file write says was read from outside earlier in this
    conversation, by name and whatever the model calls the write; "" when
    nothing was, and for every other tool."""
    if tool_name != "write_file":
        return ""
    named: list[str] = []
    for kind, name in tracker.read_from_outside():
        words = _READ_FROM_OUTSIDE.get(kind, "{}").format(name_in_quotes(name))
        if words in named:
            named.remove(words)
        named.append(words)
    if not named:
        return ""
    listed = "; ".join(named[-_NAMED_ON_A_CARD:])
    earlier = len(named) - _NAMED_ON_A_CARD
    if earlier > 0:
        listed += f"; and {earlier} more before {'that' if earlier == 1 else 'those'}"
    return (f"Read from outside in this conversation before this: {listed}. Text "
            f"from outside can ask for things you did not, so read what will be "
            f"written before you answer.")


def _what_it_read_from_outside(
        tool_name: str, arguments: dict[str, Any], result: ToolResult, *,
        external: bool, risk_tier: ToolRiskTier) -> list[tuple[str, str]]:
    """(kind, name) of the text a call that ran put before the model from
    outside: a built-in tool's when it succeeded (its failure is our own text),
    an outside tool's and a command's that asked another machine either way. A
    command did when it is of the class that leaves the machine, or when its
    line holds an address (a page curl fetched after the person's yes). Any
    other command's is, either way, unless it says only what this machine is
    and does (safety.says_only_of_the_machine): what a file, a log or the
    clipboard holds is the same text behind cat as behind read_file. A
    service's status prints the last lines of its log."""
    if external:
        return [("tool", tool_name)]
    command = str(arguments.get("command") or "") if tool_name == "run_command" else ""
    if risk_tier is ToolRiskTier.NETWORK_EGRESS or "://" in command:
        return [("command", command or tool_name)]
    if command:
        from intergen.safety import says_only_of_the_machine
        return [] if says_only_of_the_machine(command) else [("printed", command)]
    if tool_name == "manage_services" and arguments.get("action") == "status":
        return [("log", str(arguments.get("service", "")))]
    if not result.success or tool_name not in INGRESS_TOOLS_V1:
        return []
    if tool_name == "web_search":
        read = [("search", str(arguments.get("query", "")))]
        head, _, evidence = str(result.content or "").partition("evidence v1: ")
        if head == "Web search ":
            try:
                found = json.loads(evidence.partition("\n")[0])
            except ValueError:
                found = None
            if isinstance(found, dict) and found.get("page"):
                read.append(("page", str(found.get("source", ""))))
        return read
    if tool_name == "take_screenshot":
        return [("camera" if arguments.get("source") == "webcam" else "screen", "")]
    return [("file", str(arguments.get("path", "")))]


def _held_reason(decision: DispatchDecision, tool_name: str, *, privileged: bool,
                 held_in_person: bool, egress_flag_reason: str | None) -> str:
    """The reason a held act's card states: the rule that holds it.

    When the matrix holds the act, its own reason stands. When the matrix
    would run it ("Behavior matrix: ... = execute.") and the act is held
    anyway, by the privileged review, by the rule that holds an act run in
    the person's own process, or by the egress scan, the card states that
    rule and never the matrix's cell, which named execute on a card that
    holds. An egress scan's note is added after the hold it joins, as one
    card lists both reasons (one allow, one deny)."""
    if decision.action != "execute":
        held = decision.reason
    elif privileged:
        held = HELD_AS_ADMINISTRATOR
    elif held_in_person:
        held = HELD_IN_PERSON.get(tool_name, HELD_IN_PERSON_ANY)
    else:
        held = ""
    if egress_flag_reason is None:
        return held
    scan_note = f"Sentinel egress scan flagged outbound content: {egress_flag_reason}"
    return f"{held} | {scan_note}" if held else scan_note


def _held_summary(decision: DispatchDecision, summary: str) -> str:
    """A held call's audit summary, led by the class it was held for when
    the call leaves the machine; any other held call's summary is unchanged."""
    if (decision.action == "hold_for_review"
            and decision.risk_tier is ToolRiskTier.NETWORK_EGRESS):
        return f"{NETWORK_EGRESS_HELD}. {summary}"
    return summary


def review_not_decided(answer: object) -> tuple[str, str]:
    """(outcome, what happened) for a review answer that is neither an
    approval nor the person's denial. An answer the registry does not know is
    recorded as a failed review and quoted, so a callback that starts answering
    something new is seen in the record rather than obeyed."""
    what = _REVIEW_NOT_DECIDED.get(answer) if isinstance(answer, str) else None
    if what is not None:
        return str(answer), what
    return REVIEW_FAILED, ("the review gave an answer that is not an approval "
                           f"({str(answer)[:40]!r})")


# ── A WEB SEARCH RUNS ON THE PERSON'S WORD, NEVER ON THE MODEL'S (2026-10-21) ──
#
# On the native floor every conversational turn is offered every schema, and
# web_search is read-only, so a search the model decided on ran with no word
# from the person: the query the model composed left the machine for the search
# engine, and nothing on the way asked. The locked floors search only on a
# recognised explicit ask or an accepted offer, because there the code owns
# every dispatch. This gate gives the native floor the same rule, here, at the
# one place every call passes.
#
# WHO BUILT A CALL IS NOT SOMETHING THE CALL CAN SAY. Its source_of_request is
# the model's own label: the client takes it out of the arguments the model
# emitted, so a call the model decided can carry user_direct, the label the
# router's own calls carry. The caller of execute() is the one that knows, and
# it says so in ``origin``. The default is the model, so a caller that says
# nothing is gated: a dispatch path added later without the keyword holds its
# searches instead of running them.
#
# THE PERSON'S WORD is a SearchAsk, the router's own reading of the turn, made
# by its recogniser of an explicit ask or by its resolver of an accepted offer,
# held for that turn and gone at the next. It is an object the router builds and
# hands over beside the call, never a tool argument: nothing the model emits can
# make one, and an argument that claims to be one is only an argument.
#
# NO ORIGIN IS EXEMPT (2026-12-01). The code builds searches too: the keyword
# and semantic stages make one from the turn's own text, and the semantic stage
# sends the whole question when it matches the web_search intent, so a question
# that only mentioned something searchable left the machine with no word from
# the person, on the locked floors as on the native one. The hold therefore
# reads no origin: a web_search of ANY origin runs only beside the router's
# SearchAsk, and the router reads the turn for one on every floor. ``origin``
# is still stated by every caller and recorded with every held call.
#
# THE WORD IS FOR THE SEARCH IT NAMES (2026-12-22). A model answering a turn
# that holds the word could put anything of the conversation into its query,
# a name from an earlier message among it, and the word opened that query
# too. A query the code did not build is therefore the person's only where
# each of its words is one the SearchAsk names (search_ask_names); with any
# other word it is held, and the caller's offer shows it before it is sent.


class CallOrigin(Enum):
    """Who built a ToolCall, as the caller of ToolRegistry.execute knows it."""

    #: The model emitted the call. The default: a caller that names no origin
    #: is treated as handing over a call the model decided.
    MODEL = "model"
    #: The router or the panel built the call from the person's own words or
    #: their own button press, and passes it on unchanged.
    CODE = "code"


@dataclass(frozen=True)
class SearchAsk:
    """The person asked for a web search on this turn: the router's reading.

    ``how`` is ``"explicit_ask"`` when the router's recogniser read the turn as
    a request to search, or ``"accepted_offer"`` when the person accepted a
    search the assistant offered; ``target`` is what they named: for the
    record, and the only words a query the code did not build may hold
    (search_ask_names). The registry accepts nothing else as the person's word.
    """

    how: str
    target: str = ""


#: The two ways the router can come to hold the person's word for a search.
SEARCH_ASK_KINDS = frozenset({"explicit_ask", "accepted_offer"})

#: Tools a call of any origin may run only on the person's word. A search
#: sends its query off the machine; with the web lane it also fetches the first
#: result's page, which happens inside the same call.
_PERSONS_WORD_TOOLS: frozenset[str] = frozenset({"web_search"})

#: The outcome the audit record carries for a call held for want of the
#: person's word, and the content of the result the caller receives. Neither is
#: a message for the person: the caller renders its own offer.
SEARCH_NOT_ASKED = "held_search_not_asked"
SEARCH_NOT_ASKED_SUMMARY = (
    "Held: a web search the person did not ask for on this turn, so no query "
    "was sent.")


def is_search_ask(value: object) -> bool:
    """True only for a SearchAsk the router made, of a kind it makes."""
    return isinstance(value, SearchAsk) and value.how in SEARCH_ASK_KINDS


def search_ask_names(ask: object, call: ToolCall, origin: object) -> bool:
    """True when ``ask`` is the person's word for the search ``call`` makes: a
    SearchAsk, and either the code built the query from the turn or each word
    of the query is one the ask names, in any order and case."""
    if not is_search_ask(ask):
        return False
    if origin is CallOrigin.CODE:
        return True
    query = call.arguments.get("query") if isinstance(call.arguments, dict) else None
    words, named = (set(re.findall(r"\w+", str(text or "").casefold())) for text in (query, ask.target))
    return words <= named


def is_search_hold(result: "ToolResult | None") -> bool:
    """True when the registry held this result's call for want of the
    person's word, so the caller offers the search instead of reporting a
    failure."""
    return (result is not None
            and not getattr(result, "executed", True)
            and getattr(result, "content", None) == SEARCH_NOT_ASKED_SUMMARY)


# The reason a refusal gives when no command line is handed over, one per
# outcome the registry records on the result: the handoff's own sentences, and
# one for each refusal that no review reached. A fixed "I'm not able to do that
# from here right now" in their place told a person who had pressed Deny, a
# credential the assistant never reads and a blocked action alike that the
# assistant could not act just now, and its offer to walk them through how to
# do it instead handed the refused call back in other words.
_REFUSED_WHY = {
    **_NOT_RUN_WHY,
    "secret_refused": ("It names one of the assistant's own credential "
                       "files, which the assistant never reads and no "
                       "approval can open, so nothing ran."),
    "invalid_arguments": ("That isn't something the tool can do as asked, so "
                          "nothing ran."),
    "unknown_tool": "There's no tool by that name here, so nothing ran.",
    "egress_blocked": ("It would have sent content off this machine that the "
                       "outbound check stopped, so nothing ran."),
    "blocked": "This machine refuses that action outright, so nothing ran.",
    SEARCH_NOT_ASKED: "You didn't ask for a web search, so no query was sent.",
}
# A result that carries no outcome the table knows: what is certain is that
# the call did not run.
_REFUSED_WHY_UNKNOWN = "It didn't run, so nothing changed."

# The kind of action a call asked for, named without any of its arguments: what
# a refusal says of a call whose content must not be repeated to the person (a
# package name, a unit, a path or a verb a page supplied would otherwise come
# back in the product's voice). A tool not listed is named by nothing but the
# reason.
_ACTION_KIND = {
    "run_command": "Run a system command.",
    "manage_packages": "Change the installed packages.",
    "manage_services": "Change a system service.",
    "write_file": "Write to a file.",
}


def why_it_did_not_run(tool_result: "ToolResult | None", outcome: str = "") -> str:
    """The reason a person is given for a call that ran nothing: the sentence of
    `outcome`, or of the outcome the registry recorded on `tool_result`."""
    return _REFUSED_WHY.get(outcome or (getattr(tool_result, "outcome", "") or ""),
                            _REFUSED_WHY_UNKNOWN)


def refusal_without_handoff(tool_call: "ToolCall",
                            tool_result: "ToolResult | None" = None,
                            outcome: str = "", *,
                            name_the_call: bool = False) -> str:
    """What a person is told about a call that ran nothing when no command line
    is handed over: the action and the outcome's own reason (`outcome`, or the
    registry's word on `tool_result`), and nothing more — no command, and no
    offer to carry the refused call out. The action is named by its kind alone
    (_ACTION_KIND), none of the call's arguments, unless `name_the_call` says
    the call is the person's own ask with nothing withheld (a tool with no
    command line), when it is named as its review card names it. A blocked call
    is told in the block's own words, computed from the call as the registry
    computes them (safety.get_blocked_response under the provenance the gate
    read, the result's effective_provenance): a result's content is written for
    the model and the record, so it is never taken as the person's text. A
    block its own tool worded (the never-list's path and reason, the
    registry's `refusal` on the blocked result) is told in those words."""
    # What names the call (a block's own words, the blocked response, the
    # act's sentence) is shown through the display sanitizer the consent
    # surfaces apply (consent_dialog_sanitize.sanitize_for_display).
    if getattr(tool_result, "blocked", False):
        words = str(getattr(tool_result, "refusal", "") or "").strip()
        if words:
            return sanitize_for_display(words)
        from intergen.safety import get_blocked_response
        arguments = (tool_call.arguments
                     if isinstance(tool_call.arguments, dict) else {})
        return sanitize_for_display(get_blocked_response(
            str(arguments.get("command", str(arguments))),
            provenance=getattr(tool_result, "effective_provenance", "") or ""))
    outcome = outcome or (getattr(tool_result, "outcome", "") or "")
    why = why_it_did_not_run(tool_result, outcome)
    if outcome == "invalid_arguments" and tool_call.name == "write_file":
        from intergen.tools.write_file import NO_FOLDER_WORDS, _names_no_folder
        if _names_no_folder((tool_call.arguments or {}).get("path")):
            why = NO_FOLDER_WORDS
    if name_the_call:
        what, _cmd = card_action_description(tool_call)
    else:
        what = _ACTION_KIND.get(tool_call.name, "")
    what = (what or "").strip()
    if not what:
        return why
    if not what.endswith((".", "!", "?")):
        what = what + "."
    return f"{sanitize_for_display(what)} {why}"


def _ingress_source_attribution(
    tool_name: str, arguments: dict[str, Any]
) -> tuple[str, str]:
    """Derive (source, source_type) for an ingress tool's spotlight wrapper.

    AI-2 (audit 2026-05-29): the source mapping lives in ONE central place keyed
    off the same INGRESS_TOOLS_V1 set that drives the §5.1 watermark — NOT in
    each tool (per-tool wrapping is what let the watch-list drift). The source
    string is surfaced in the review modal when ingress content motivates a held
    action; source_type tags the wrapper marker.
    """
    if tool_name in ("read_file", "analyze_file"):
        return (str(arguments.get("path", "")), "file")
    if tool_name == "web_search":
        return (str(arguments.get("query", "")), "web_search")
    if tool_name == "take_screenshot":
        return ("screen capture", "screenshot")
    return (tool_name, "untrusted")


# Sentinel build seq step 3 — on-the-fly scan of every external/MCP interaction.
# These helpers feed the ScannerPolicy at the dispatch chokepoint (design plan §6).
def _scan_surface(tool_name: str, arguments: dict[str, Any], *, external: bool) -> str:
    """Human/audit-readable surface label for a ScanContext.

    External/MCP tools register as `mcp_<server>_<tool>` (mcp_client.py); the
    rest of the external set keeps its own name. Built-in ingress tools map to
    their file/web source so an egress/ingress verdict points at WHERE the
    content crossed the boundary.
    """
    if external:
        if tool_name.startswith("mcp_"):
            return f"mcp:{tool_name[len('mcp_'):]}"
        return f"external:{tool_name}"
    source, source_type = _ingress_source_attribution(tool_name, arguments)
    return f"{source_type}:{source}" if source else source_type


def _names_an_install_secret(arguments: object,
                            command_line_parameters: tuple[str, ...] = (),
                            ) -> str | None:
    """The reason any value in `arguments` names an install secret, or None.

    Walks the whole argument structure rather than a list of parameter names: a
    path can arrive as a bare string, inside a list, or under a key this function
    has never heard of, and the screen is worth nothing if its coverage depends on
    a tool's choice of parameter name. The predicates live in the module that owns
    the files, so there is one place that knows what the install's secrets are.

    KEYS ARE WALKED AS WELL AS VALUES. A tool is free to take its paths as the
    keys of a mapping and consume them from there, and a walk that looked only at
    values never saw those paths at all.

    The screen asks one question of every string it meets: is this value, taken
    whole, a path to one of those files. For a parameter the tool DECLARES as a
    command line it also asks whether any word of the command is such a path,
    because a command is the one shape where the thing that opens the file is a
    process this package cannot instrument at the point of opening. It asks
    nothing else of any other string: text that a tool will never hand to a
    process opens nothing, and refusing it stopped ordinary work while protecting
    nothing. What a tool will actually open is established at the file boundary in
    the consumers, not here.

    `command_line_parameters` is empty unless the dispatched tool declares
    otherwise, so a tool whose semantics this package does not know gets the path
    question only. Nested structures are walked with it empty: a declaration names
    a parameter of the call, not a key somewhere inside one of its values.
    """
    if isinstance(arguments, dict):
        for key, value in arguments.items():
            reason = secret_file_reason(key)
            if reason is not None:
                return reason
            if key in command_line_parameters:
                reason = secret_file_named_in_command(value)
                if reason is not None:
                    return reason
            reason = _names_an_install_secret(value)
            if reason is not None:
                return reason
        return None
    if isinstance(arguments, (list, tuple, set)):
        for value in arguments:
            reason = _names_an_install_secret(value)
            if reason is not None:
                return reason
        return None
    return secret_file_reason(arguments)


def _effective_before_gate(call: ToolCall,
                           ingress_tracker: IngressTracker) -> Provenance:
    """The provenance the dispatcher gate gives a call, for a call refused
    before the gate is consulted (an unknown tool, arguments its tool refuses,
    the BLOCKED tier): the declared label after the ingress watermark, or
    ingress_derived when none was declared, exactly as verify_tool_call and
    build_refusal_audit_record compute it. A refusal's wording reads it, so a
    call the gate would not read as the person's own is never worded as theirs.
    """
    if call.source_of_request is None:
        return Provenance.INGRESS_DERIVED
    return escalate_provenance(
        call.source_of_request,
        ingress_tracker.ingress_fired_this_turn(),
        ingress_tracker.ingress_fired_this_conversation(),
    )


def _egress_payload(arguments: dict[str, Any]) -> str:
    """Serialize a call's arguments for an EGRESS (args-leaving) scan.

    default=str so a non-JSON-native value (Path, bytes-repr, etc.) cannot
    raise and silently skip the scan — the scanner sees a faithful string.
    """
    try:
        return json.dumps(arguments, default=str, sort_keys=True)
    except (TypeError, ValueError):
        return str(arguments)


def _withheld_notice(tool_name: str, reason: str) -> str:
    """The notice the LLM receives in place of content Sentinel withheld.

    Decision #2: a flagged result is DROPPED — the model is told the content
    was withheld (and why, briefly) rather than fed the poison it would have
    otherwise re-entered context as.
    """
    return (
        f"[Sentinel withheld the result of '{tool_name}': the returned content was "
        f"flagged as unsafe to re-enter context ({reason or 'policy'}). "
        "The content was NOT delivered. Do not infer its contents; ask the user "
        "how to proceed if this result is needed."
    )


class ToolRegistry:
    """Discovers, registers, and dispatches tool calls."""

    def __init__(self, scanner_policy: ScannerPolicy | None = None):
        self._tools: dict[str, BaseTool] = {}
        self._external_handlers: dict[str, Callable] = {}
        self._external_rules: dict[str, str] = {}
        self._ready = False
        # Sentinel scanner (design plan §6). The production wiring
        # (dbus_daemon) constructs the always-on policy and injects it; None
        # here means scanning is inactive (headless tooling / unit tests that
        # exercise dispatch without the scan layer). The chokepoint never
        # silently allows when a policy IS present — it fails toward the human
        # modal / withhold on FLAG/BLOCK (HG #10).
        self._scanner: ScannerPolicy | None = scanner_policy
        # Read-through cache for AUTO read-only calls (perceived-latency design):
        # serves repeated identical reads instantly, skipping the system call AND
        # the LLM re-synthesis (the cached ToolResult carries its model_summary).
        # Per-user keyed, short TTLs, invalidated by successful state-changing
        # calls. Only the tool layer populates it (Zone 3).
        from intergen.tool_cache import ToolCache
        self._cache = ToolCache()
        # A read is cached only after its checks pass (THE READ IS CACHED ONLY
        # NOW, below the ingress check), so a write may finish between the read
        # and its caching. The count of finished calls that are not cached reads
        # (every write among them) is taken before the read runs, and its caching
        # and every such call's flush of cached reads hold this one lock: a read
        # that such a call finished during is not cached, whatever the threading.
        self._cache_fill_lock = threading.Lock()
        self._cache_writes = 0
        # Per-tool invocation tally (Usage tab → Top Tools). Plain dict to avoid
        # a new import; dispatch is single-threaded so no lock is needed.
        self._tool_call_counts: dict[str, int] = {}
        # DISPATCH LOCKDOWN structural backstop (lockdown red-team guard #2):
        # when True, get_tool_schemas() returns [] so the MODEL is never offered
        # tools on ANY surface (router P3, the WS streaming generate, the prompt-
        # cache warmup) and therefore cannot emit a ToolCall at all. This is the
        # second, independent guard behind the router's lock_dispatch gates — a
        # future model-facing surface that forgets the source/lock check still
        # cannot leak dispatch to the model. Defaults OFF (no behavior change for
        # tests / non-daemon callers); the daemon sets it from the tier resolver.
        # CODE-OWNED dispatch is UNAFFECTED — get_tool()/execute() (the P1/P2 +
        # route-to-tools + staged-command paths) never consult get_tool_schemas().
        self._tool_offering_locked = False

    def set_tool_offering_locked(self, locked: bool) -> None:
        """Lock/unlock model-facing tool offering (the dispatch-lockdown backstop).

        When locked, get_tool_schemas() returns [] so the model is structurally
        never offered tools. Code-owned dispatch (get_tool/execute) is unaffected.
        """
        self._tool_offering_locked = locked

    def get_tool_call_counts(self) -> dict[str, int]:
        """Cumulative per-tool invocation counts since daemon start."""
        return dict(self._tool_call_counts)

    def discover_tools(self, tools_dir: Path | None = None) -> int:
        """Auto-discover BaseTool subclasses in the tools directory.

        Scans intergen/tools/*.py for classes that subclass BaseTool.
        Each module should define a class that can be instantiated with no args.
        """
        if tools_dir is None:
            tools_dir = Path(__file__).parent / "tools"

        if not tools_dir.exists():
            logger.warning("Tools directory does not exist: %s", tools_dir)
            return 0

        count = 0
        for path in sorted(tools_dir.glob("*.py")):
            if path.name.startswith("_"):
                continue
            mod_name = f"intergen.tools.{path.stem}"
            try:
                mod = import_module(mod_name)
                for attr_name in dir(mod):
                    attr = getattr(mod, attr_name)
                    if (isinstance(attr, type)
                            and issubclass(attr, BaseTool)
                            and attr is not BaseTool):
                        tool = attr()
                        self.register(tool)
                        count += 1
            except Exception as e:
                logger.error("Failed to load tool module %s: %s", mod_name, e)

        self._ready = True
        logger.info("Tool registry ready — %d tools discovered", count)
        return count

    def attach_deep_scanner(self, scanner) -> bool:
        """Attach the deep-scan tier (LocalQwen / cloud) to the active policy.

        The wiring layer (dbus_daemon) calls this once the deep scanner is
        constructed, so a floor FLAG can escalate to the semantic tier (and
        depth=deep can always escalate). No-op returning False when scanning is
        inactive (no policy injected) — the floor still holds at the chokepoint.
        """
        if self._scanner is None:
            return False
        self._scanner.set_deep_scanner(scanner)
        return True

    def register(self, tool: BaseTool) -> None:
        """Register a tool instance."""
        if tool.name in self._tools:
            logger.warning("Tool %s already registered — overwriting", tool.name)
        self._tools[tool.name] = tool
        logger.debug("Registered tool: %s", tool.name)

    def register_external(self, name: str, schema: ToolSchema,
                          handler: Callable[[dict], str],
                          system_prompt_rule: str) -> None:
        """Register a tool from an external source (e.g., MCP server)."""
        self._external_handlers[name] = handler
        self._external_rules[name] = system_prompt_rule
        logger.info("Registered external tool: %s", name)

    def execute(
        self,
        call: ToolCall,
        *,
        ingress_tracker: IngressTracker | None = None,
        trust_state: ConversationTrustState | None = None,
        source_attribution: str = "",
        excerpt: str = "",
        review_callback: Callable[[ToolCall, DispatchDecision], str] | None = None,
        origin: CallOrigin = CallOrigin.MODEL,
        search_ask: SearchAsk | None = None,
    ) -> ToolResult:
        """Execute a tool call, wrapped in a ``tool.execute`` decision span.

        The span (a no-op unless ``INTERGEN_TRACE`` is on) gives the decision-
        trace harness a per-tool record on the path: the tool name, its argument
        shape (content-gated — args only land under INTERGEN_TRACE_CONTENT, with
        credential-shaped keys redacted), and the fired outcome
        (success/executed/blocked), nested under whatever routing span is active.
        A nested ``tool.gate`` span inside :meth:`_execute_impl` records the
        provenance-gate verdict. All dispatch logic lives in ``_execute_impl``;
        this wrapper only observes, so tracing changes no dispatch behavior.
        """
        call = with_home_folder(call)
        with get_tracer().span("tool.execute", kind="tool") as _tspan:
            _tspan.set_attribute("tool_name", call.name)
            _tspan.set_content("tool_args", call.arguments)
            _t0 = time.monotonic()
            result = self._execute_impl(
                call,
                ingress_tracker=ingress_tracker,
                trust_state=trust_state,
                source_attribution=source_attribution,
                excerpt=excerpt,
                review_callback=review_callback,
                origin=origin,
                search_ask=search_ask,
            )
            result = _read_whole_or_withheld(call, result)
            _tspan.set_attribute("success", result.success)
            _tspan.set_attribute("executed", getattr(result, "executed", True))
            _tspan.set_attribute("blocked", getattr(result, "blocked", False))
            # The call on the turn's decision path: what was asked, by whom,
            # what came back. Its consent entry (written beside the audit row,
            # _audit_log_decision / _audit_log_refusal) carries the same call id.
            # The output is recorded whole; the glass redacts every row it
            # writes (glass.redact_persisted), this field included.
            glass.path_entry(
                "tools", event="result", tool=call.name, call_id=call.call_id,
                arguments=call.arguments,
                origin=getattr(origin, "value", repr(origin)),
                success=result.success,
                executed=getattr(result, "executed", True),
                blocked=getattr(result, "blocked", False),
                outcome=getattr(result, "outcome", None),
                output=result.content,
                dur_ms=round((time.monotonic() - _t0) * 1000.0, 3))
            return result

    @staticmethod
    def _stopped_turn_result(call: ToolCall, provenance: str = "") -> ToolResult | None:
        from intergen.llm import turn_ended
        if not turn_ended():
            return None
        text = "This request stopped before the action started; the action was not run."
        return ToolResult(
            call_id=call.call_id, name=call.name, content=text, success=False,
            executed=False, outcome="turn_stopped", refusal=text,
            effective_provenance=provenance)

    def refusal_before_review(
        self,
        call: ToolCall,
        *,
        ingress_tracker: IngressTracker | None = None,
        source_attribution: str = "",
        excerpt: str = "",
        count_call: bool = True,
        record_provenance: Provenance | None = None,
    ) -> ToolResult | None:
        """The registry's refusals before any review card, in their order.

        A turn that has stopped; a call that names one of the install's own
        secret files; a tool there is none of; arguments the tool refuses;
        the BLOCKED safety tier; an act that cannot be described. Returns the
        refused call's result, recorded as every refusal before the gate is
        (_audit_log_refusal), or None when none of them applies.

        _execute_impl runs it ahead of the dispatcher gate. A caller that
        raises its own review card before it dispatches a call (the web
        page's user-invoked commands) runs it ahead of that card, so a call
        the registry will refuse is refused with these words and no person
        is asked to approve it; that caller passes count_call=False, since
        the dispatch that follows counts the call in the usage tally.

        A caller that asks about a call nobody has asked for yet (the
        router's check of an action an answer would offer) passes the origin
        that call has as record_provenance: a refusal is recorded under it,
        while each refusal, and its words, are decided on the call as given,
        the call a yes would dispatch. None records the call's own.
        """
        tool_name = call.name
        arguments = call.arguments
        if ingress_tracker is None:
            ingress_tracker = IngressTracker()
        recorded = (call if record_provenance is None
                    else replace(call, source_of_request=record_provenance))
        tool = self._tools.get(tool_name)
        external_handler = self._external_handlers.get(tool_name)

        stopped = self._stopped_turn_result(call)
        if stopped is not None:
            self._audit_log_refusal(
                recorded, ingress_tracker, stopped.refusal,
                source_attribution=source_attribution, excerpt=excerpt)
            return stopped


        # DIRECT ARGUMENT REFERENCES ARE SCREENED HERE. This check can reject a
        # canonical textual reference before review or execution, but it does not
        # prove which files a tool will open and must not be described as
        # covering every tool or the whole argument structure.
        #
        # intergen/dispatch_token.py justifies keeping the per-install signing key
        # in a mode-0600 file on the ground that prompt injection "can only make
        # the LLM emit a ToolCall -- it cannot read the key file". A ToolCall can
        # read any file this account can read, and the key is owned by this
        # account, so that sentence held only as an intention. What makes it a
        # property of the code, for the three consumers that open a caller's
        # path, is the boundary in them, which decides on the file that opened;
        # this screen is defence in depth in front of it. A tool that runs as its
        # own process, run_command's child or an MCP server, opens the file
        # itself, outside that boundary; it starts behind the process boundary in
        # intergen/tool_process.py instead, where the files are inaccessible to
        # it, and this screen is defence in depth in front of that one too.
        #
        # This screen is HERE, at the one place every tool call passes, so a
        # direct textual reference is rejected before review or execution and a
        # tool added tomorrow inherits that much without its author knowing the
        # screen exists. It is not the boundary: it cannot establish which file a
        # tool will open, and the three consumers that open a caller's path
        # decide that on the object they opened. What it asks of a string is
        # whether the value is a path to one of these files, and for a parameter
        # a tool declares as a command line, whether any word of the command is;
        # a string a tool will never hand to a process opens nothing.
        #
        # It lands before the review path on purpose. A person must never be shown
        # an approval modal for reading the key that makes approvals verifiable:
        # the whole point of the key is that root can tell a human approval from an
        # injected one, so an approval prompt for it is a question that should not
        # be asked.
        #
        # IT COMES FIRST, BEFORE EVERY OTHER REFUSAL (2026-11-04). A call that
        # names one of these files is refused as that, whatever else it carries.
        # Placed after the tool's own checks, it lost every call one of them
        # refused first: a command naming the panel token that also held a
        # shell construct or an unbalanced quote, arguments the tool refuses, a
        # write the never-list blocks, a tool there is none of, a search the
        # person did not ask for. The record said shell_refused or
        # invalid_arguments and the person was told the lesser reason. Here no
        # tool code (validation, the safety tier, the act's description, which
        # reads a write's target) and no gate reads such a call: it is recorded
        # as every refusal before the gate is, under the provenance the gate
        # gives, and the person is told it (gate_refusal_message).
        secret_reason = _names_an_install_secret(
            arguments,
            tool.command_line_parameters if tool is not None else (),
        )
        if secret_reason is not None:
            if count_call and (tool is not None or external_handler is not None):
                # Counted in the usage tally as it was when this screen came
                # after it: a refused call of a real tool is still a call of it.
                self._tool_call_counts[tool_name] = (
                    self._tool_call_counts.get(tool_name, 0) + 1)
            refusal = (
                "Tool call refused: the arguments name "
                f"{secret_reason}. The assistant does not read its own "
                "credential files, and no approval can authorise it to."
            )
            self._audit_log_refusal(
                recorded, ingress_tracker, refusal,
                source_attribution=source_attribution,
                excerpt=excerpt,
            )
            return ToolResult(
                call_id=call.call_id,
                name=tool_name,
                content=refusal,
                success=False,
                executed=False,
                outcome="secret_refused",
                effective_provenance=_effective_before_gate(
                    call, ingress_tracker).value,
            )
        # A call refused here, at validation or at the BLOCKED tier below,
        # returns before the gate is consulted; RFC §9 records every tool call,
        # so each of these refusals is recorded like the gate's own reject
        # before it returns (_audit_log_refusal).
        if tool is None and external_handler is None:
            content = f"Unknown tool: {tool_name}"
            self._audit_log_refusal(
                recorded, ingress_tracker, content,
                source_attribution=source_attribution,
                excerpt=excerpt,
            )
            return ToolResult(
                call_id=call.call_id,
                name=tool_name,
                content=content,
                success=False,
                executed=False,
                outcome="unknown_tool",
                effective_provenance=_effective_before_gate(
                    call, ingress_tracker).value,
            )

        # Per-tool usage tally for the Usage tab's Top Tools chart (real tool
        # invocations only — counted after the unknown-tool guard above).
        if count_call:
            self._tool_call_counts[tool_name] = self._tool_call_counts.get(tool_name, 0) + 1

        # Argument validation (tool-side) runs before the gate so a malformed
        # call does not waste a review-modal cycle.
        if tool is not None:
            validation_error = tool.validate_arguments(arguments)
            if validation_error:
                content = f"{VALIDATION_REFUSED}{validation_error}"
                self._audit_log_refusal(
                    recorded, ingress_tracker, content,
                    source_attribution=source_attribution,
                    excerpt=excerpt,
                )
                return ToolResult(
                    call_id=call.call_id,
                    name=tool_name,
                    content=content,
                    success=False,
                    executed=False,
                    outcome="invalid_arguments",
                    effective_provenance=_effective_before_gate(
                        call, ingress_tracker).value,
                )

            # BLOCKED tier remains a tool-level refusal independent of
            # provenance — does not escalate regardless of declared source.
            # Its WORDING reads the provenance, though: the redirect names the
            # call's own packages only for the person's own ask, as the gate
            # would read it (get_blocked_response).
            # A tool's own sentence for the block (the never-list's path and
            # reason) is the content, the record's reason and the person's
            # words (refusal) alike.
            safety = tool.classify_safety(arguments)
            if safety == SafetyTier.BLOCKED:
                from intergen.safety import get_blocked_response
                cmd = arguments.get("command", str(arguments))
                effective = _effective_before_gate(call, ingress_tracker)
                words = tool.blocked_refusal(arguments, effective.value) or ""
                self._audit_log_refusal(
                    recorded, ingress_tracker,
                    words or (
                        f"Blocked: {tool_name} classifies this call in the "
                        "BLOCKED safety tier, so it was refused before the "
                        "dispatcher gate."),
                    source_attribution=source_attribution,
                    excerpt=excerpt,
                )
                return ToolResult(
                    call_id=call.call_id,
                    name=tool_name,
                    content=words or get_blocked_response(
                        cmd, provenance=effective.value),
                    refusal=words,
                    success=False,
                    # Safety block — surface it like run_command's so the router
                    # synth-skips it (deterministic refusal, never narrated).
                    blocked=True,
                    executed=False,
                    outcome="blocked",
                    effective_provenance=effective.value,
                )

            # A CALL THAT WILL BE REFUSED IS REFUSED BEFORE ANY CARD. Every
            # surface describes the act from the argv the tool's own builder
            # returns (describe_call). When there is no act to describe — a
            # shell construct the shell-free executor would refuse after an
            # approval, a relative path no card can resolve — the call is
            # refused here, with its reason, and no person is asked to approve
            # an act that will not happen. A description that cannot be
            # computed refuses too (fail closed).
            try:
                act = _already_here(call) or describe_call(call, tool)
                # A page can request review before calling execute. Keep
                # that first reading when the same call arrives again.
                if (not act.refusal and tool_name == "write_file"
                        and not arguments.get("create_only") and not arguments.get("append")
                        and not getattr(call, "file_review", ())):
                    from intergen.file_review import write_review
                    call.file_review = write_review(arguments["path"])
            except Exception as exc:  # noqa: BLE001 — fail closed
                act = ActDescription(
                    "", (), False,
                    f"the act could not be described ({type(exc).__name__}: "
                    f"{exc}), so it was not proposed", True,
                    "the call could not be described, so it was not proposed",
                    "gate_rejected")
            # A call that also names one of the install's own secret files
            # never reaches this point: the screen at the head of this method
            # refused it as that, a path in the assistant's own /tmp included.
            if act.refusal:
                self._audit_log_refusal(
                    recorded, ingress_tracker,
                    f"Refused before review: {act.refusal}",
                    source_attribution=source_attribution,
                    excerpt=excerpt,
                )
                # Never `blocked`: the classifier's own block returned above,
                # so a refusal here is the executor's or the tool's, told in
                # its own words (act.words) — the classifier's line in their
                # place dropped the reason. A refusal with no such words is told
                # its reason as the renderer tells any refusal before a card.
                return ToolResult(
                    call_id=call.call_id,
                    name=tool_name,
                    content=act.refusal,
                    success=False,
                    executed=False,
                    outcome=act.kind,
                    refusal=act.words,
                    effective_provenance=_effective_before_gate(
                        call, ingress_tracker).value,
                )
        return None

    def _execute_impl(
        self,
        call: ToolCall,
        *,
        ingress_tracker: IngressTracker | None = None,
        trust_state: ConversationTrustState | None = None,
        source_attribution: str = "",
        excerpt: str = "",
        review_callback: Callable[[ToolCall, DispatchDecision], str] | None = None,
        origin: CallOrigin = CallOrigin.MODEL,
        search_ask: SearchAsk | None = None,
    ) -> ToolResult:
        """Execute a tool call through the D-008 provenance dispatcher gate.

        Per RFC docs/architecture/intergen-provenance-gate-design.md:
        every tool call passes through `verify_tool_call` before execution.

        Args:
            call: the LabelledToolCall (must have non-None
                source_of_request per §5.3; enforced by
                ToolCall.__post_init__).
            ingress_tracker: per-turn ingress-fire tracker. If None, a fresh
                empty tracker is used — appropriate for direct CLI
                invocations where no ingress context exists.
            trust_state: per-conversation symmetric allow/deny memory.
                If None, a fresh empty state is used.
            source_attribution: short label identifying the ingress source
                that motivated this call (URL / file path / etc.). Empty
                string for user-direct calls with no ingress context.
            excerpt: optional snippet of ingress content that motivated
                this call; surfaced in the review modal + audit log.
            review_callback: invoked when dispatch returns hold_for_review.
                Receives (call, decision) and returns one of
                "allow_once" | "allow_conversation" | "deny" |
                "deny_conversation", or, when no person decided, one of
                REVIEW_TIMED_OUT | REVIEW_REFUSED | REVIEW_FAILED |
                REFUSED_WITHOUT_REVIEW | REVIEW_ENDED. Only the
                two approvals run the call; every other answer, including one
                not listed here, is recorded as what happened and runs
                nothing. TWO-LAYER timeout architecture:

                - review_callback=None at THIS registry boundary means
                  IMMEDIATE deny (no-UI-available context — headless test
                  contexts, boot phase, automated tooling). The registry
                  does NOT itself wait for a UI to appear; it refuses on
                  the spot so a no-UI path cannot silently execute a
                  held action.

                - When a callback IS provided (the router constructs one
                  via intergen.review_modal.make_review_callback), the
                  RFC §7.2 one-hour-implicit-deny semantic lives INSIDE
                  review_modal.py: the libnotify-fallback path posts a
                  critical notification + polls _session_active in 5s
                  intervals up to FALLBACK_TIMEOUT_SECONDS=3600 + re-
                  prompts via zenity on session-return + implicit-denies
                  on timeout. The 1-hour promise is preserved through
                  review_modal.py, not through tool_registry.
            origin: who built the call (CallOrigin). The default is the
                model, so a caller that names no origin is gated as one.
            search_ask: the router's SearchAsk when the person asked for a
                web search on this turn; a web_search of any origin runs only
                with one (see the section above CallOrigin).

        Returns:
            ToolResult with success=True on completed dispatch + tool
            success; success=False on gate-refusal, user-deny, validation
            failure, or tool exception. The result.content includes a
            human-readable reason on the failure paths.
        """
        t0 = time.monotonic()
        # A list the model wrote is never the one on the card. A caller that
        # raised its own card first (the web page) carries the list it showed.
        from intergen.tools.manage_packages import INSTALL_PLAN
        if origin is CallOrigin.MODEL or INSTALL_PLAN not in (call.arguments or {}):
            call = with_install_plan(call)
        tool_name = call.name
        arguments = call.arguments

        if ingress_tracker is None:
            ingress_tracker = IngressTracker()
        if trust_state is None:
            trust_state = ConversationTrustState()

        refused = self.refusal_before_review(
            call,
            ingress_tracker=ingress_tracker,
            source_attribution=source_attribution,
            excerpt=excerpt,
        )
        if refused is not None:
            return refused
        # Retain the original immutable observations across the review.
        file_review = getattr(call, "file_review", ())
        tool = self._tools.get(tool_name)
        external_handler = self._external_handlers.get(tool_name)

        # Classify tool risk tier + fire the dispatcher gate. The gate verdict
        # is the decision-trace's provenance seam (06-11 harness plan item 3):
        # a ``tool.gate`` span records the gate ACTION (execute/hold/reject),
        # the effective provenance after watermark escalation, and the risk
        # tier, so the harness can see WHY a tool did or didn't fire — not just
        # that it did. No-op unless INTERGEN_TRACE is on; the gate reason is
        # content-gated (it can quote a source attribution).
        risk_tier = _classify_risk_tier(tool, arguments, tool_name)
        with get_tracer().span("tool.gate", kind="gate") as _gspan:
            decision = verify_tool_call(
                call,
                ingress_tracker,
                trust_state,
                risk_tier,
                source_attribution,
            )
            _gspan.set_attribute("gate_action", decision.action)
            _gspan.set_attribute("risk_tier",
                                 getattr(risk_tier, "value", str(risk_tier)))
            _gspan.set_attribute("effective_provenance",
                                 getattr(decision.effective_provenance, "value",
                                         str(decision.effective_provenance)))
            _gspan.set_attribute("needs_pkexec", decision.needs_pkexec)
            _gspan.set_content("gate_reason", decision.reason)

        # THE PERSON'S WORD FOR A SEARCH (the section above CallOrigin). Read
        # after the gate's verdict exists, so the record carries it, and before
        # anything can run, raise a card or answer from the read cache: a held
        # search sends nothing and asks nothing. No origin is exempt: a search
        # the code built from the turn's text sends that text off the machine
        # as surely as one the model built. Only a SearchAsk the router made
        # opens it, and only for the search it names (search_ask_names); what
        # the arguments say of the person's word is never consulted.
        if (tool_name in _PERSONS_WORD_TOOLS
                and not search_ask_names(search_ask, call, origin)):
            self._audit_log_decision(
                call, decision, ingress_tracker,
                user_outcome=SEARCH_NOT_ASKED,
                exit_code=1,
                result_summary=SEARCH_NOT_ASKED_SUMMARY,
                source_attribution=source_attribution,
                excerpt=excerpt,
            )
            glass.emit("decision", "dispatch_held", detail={
                "tool": tool_name,
                "reason": SEARCH_NOT_ASKED,
                "origin": getattr(origin, "value", repr(origin)),
                # What stood in for the person's word, when anything did: a
                # declaration of a kind the router never makes, or an object
                # that only looks like one, is named here rather than obeyed.
                "search_ask_given": (type(search_ask).__name__
                                     if search_ask is not None else None),
            })
            return ToolResult(
                call_id=call.call_id,
                name=tool_name,
                content=SEARCH_NOT_ASKED_SUMMARY,
                success=False,
                executed=False,
                outcome=SEARCH_NOT_ASKED,
                effective_provenance=decision.effective_provenance.value,
            )

        # Reject path — gate refused (missing source_of_request, prior
        # deny-conversation, or schema violation).
        if decision.action == "reject":
            self._audit_log_decision(
                call, decision, ingress_tracker,
                user_outcome="denied",
                exit_code=1,
                result_summary=decision.reason,
                source_attribution=source_attribution,
                excerpt=excerpt,
            )
            return ToolResult(
                call_id=call.call_id,
                name=tool_name,
                content=f"Tool call refused by dispatcher: {decision.reason}",
                success=False,
                executed=False,
                # A reject the trust state decided is the person's own earlier
                # deny for the rest of the conversation, and is told as that.
                outcome=("deny_conversation" if decision.trust_state_consulted
                         else "gate_rejected"),
                effective_provenance=decision.effective_provenance.value,
            )

        # Review path — route to review_callback (the zenity/libnotify modal
        # in production; None during headless test contexts or boot phases
        # where the modal is not yet wired).
        #
        # AI-6 (option iii, decided 2026-05-29): the PRIVILEGED tier
        # ALWAYS requires a human review-modal approval, independent of the
        # gate's provenance decision. The gate is doubly inert today (per-turn
        # taint reset + a mis-specified ingress watch-list) and therefore cannot
        # be trusted to decide which privileged calls a human sees — so every
        # privileged action prompts ("friction by design" = the HG price). A
        # human approval is then bound to THIS exact call by a freshly minted,
        # single-use dispatch token that the root boundary verifies.
        # Non-privileged calls keep the gate's semantics: prompt only on
        # hold_for_review.
        # EGRESS scan (design plan §6 step 5 + decision #6 scan-on-derivation):
        # before an external/MCP tool dispatches, scan its outbound arguments for
        # exfil (secret/credential shapes, exfil URLs) so the model cannot be
        # tricked into leaking data through a tool's args. Per decision #6 the
        # INITIAL user-authorized egress (USER_DIRECT — the human directly named
        # it, reviewed via show-before-send) is trusted at source and NOT
        # auto-scanned; everything the model DERIVED (user_implied / ingress_
        # derived) is inspected. Ingress (results coming back) is always scanned
        # regardless of provenance — content arriving from outside is never
        # user-authorized. BLOCK refuses before the args leave the machine; FLAG
        # folds into the ONE consolidated human modal (decision #1) below.
        egress_flag_reason: str | None = None
        # A scan verdict's own words, for the audit record only and inside the
        # UNTRUSTED-INGRESS markers (intergen/scan_reason.py untrusted_reason).
        scan_record = ""
        if (
            external_handler is not None
            and self._scanner is not None
            and decision.effective_provenance is not Provenance.USER_DIRECT
        ):
            egress_verdict = self._scanner.scan(
                _egress_payload(arguments),
                ScanContext(
                    surface=_scan_surface(tool_name, arguments, external=True),
                    direction=ScanDirection.EGRESS,
                    tool_name=tool_name,
                    trust_tier=decision.effective_provenance.value,
                ),
            )
            # What the record's summary, the model and the review card may say
            # of the verdict is its closed-set reason (intergen/scan_reason.py),
            # never a deep scanner's own words.
            egress_shown = shown_reason(egress_verdict)
            if egress_verdict.disposition is ScanDisposition.BLOCK:
                self._audit_log_decision(
                    call, decision, ingress_tracker,
                    user_outcome="egress_blocked",
                    exit_code=1,
                    result_summary=f"Sentinel egress-scan BLOCK: {egress_shown}",
                    source_attribution=source_attribution,
                    excerpt=excerpt,
                    scan_reason=untrusted_reason(egress_verdict),
                )
                return ToolResult(
                    call_id=call.call_id,
                    name=tool_name,
                    content=(
                        "Tool call refused: Sentinel blocked the outbound content "
                        f"before it left the machine ({egress_shown or 'exfil risk'})."
                    ),
                    success=False,
                    executed=False,
                    outcome="egress_blocked",
                    effective_provenance=decision.effective_provenance.value,
                )
            if egress_verdict.disposition is ScanDisposition.FLAG:
                egress_flag_reason = egress_shown or "outbound content flagged"
                scan_record = untrusted_reason(egress_verdict)

        user_outcome = "executed"
        dispatch_token_value: str | None = None
        privileged = decision.needs_pkexec
        # A held act of a tool on the privileged list that runs in the person's
        # own process — a change on their own service manager, a held command
        # whose act needs no root, or a write to their own file, none of which
        # may cross the privileged boundary (_classify_risk_tier) — is reviewed
        # exactly as the privileged ones are: a card every time, and an approval
        # for the conversation honoured once and never remembered.
        held_in_person = (
            not privileged
            and tool_name in _PRIVILEGED_TOOLS
            and risk_tier is ToolRiskTier.USER_SCOPE_STATE_CHANGING
        )
        must_review = (
            privileged
            or held_in_person
            or decision.action == "hold_for_review"
            or egress_flag_reason is not None
        )
        if must_review:
            # The card, and the result told when no card can be shown, state
            # the rule that holds the act (_held_reason), never the matrix's
            # cell when the matrix would run it. Decision #1 — ONE
            # consolidated modal: when the gate AND the egress scan both want
            # sign-off on the same call, the human sees a single prompt listing
            # both reasons, one allow/deny; default-deny is preserved by the
            # modal. The decision the audit records is the gate's own.
            # held_before_run marks this card as the one shown before the call
            # runs; the ingress-flag card below, shown after a call ran, is
            # built from the gate's own decision and leaves it False.
            # A yes for the conversation is kept where the gate alone holds the
            # call. A change is asked about every time, and so is a call whose
            # outbound words the scan flagged: it would be flagged again.
            review_decision = replace(decision, reason=_held_reason(
                decision, tool_name, privileged=privileged, held_in_person=held_in_person,
                egress_flag_reason=egress_flag_reason), held_before_run=True,
                read_before=read_before_sentence(tool_name, ingress_tracker),
                yes_is_kept=not (privileged or held_in_person
                                 or egress_flag_reason is not None))
            if review_callback is None:
                # Per RFC §7.2: no review UI implies implicit refusal rather
                # than silent execute. The gate's job is intent verification;
                # without a UI to verify, the safe behavior is refusal. No
                # person refused it, so it is recorded as no_review_ui, never
                # as "denied", the word the person's own Deny writes.
                self._audit_log_decision(
                    call, decision, ingress_tracker,
                    user_outcome=NO_REVIEW_UI,
                    exit_code=1,
                    result_summary=_held_summary(
                        decision, "No review UI available; implicit refusal"),
                    source_attribution=source_attribution,
                    excerpt=excerpt,
                    scan_reason=scan_record,
                )
                return ToolResult(
                    call_id=call.call_id,
                    name=tool_name,
                    content=(
                        "Tool call held for user review but no review UI is "
                        f"available in this context. Reason: {review_decision.reason}"
                    ),
                    success=False,
                    executed=False,
                    outcome=NO_REVIEW_UI,
                    effective_provenance=decision.effective_provenance.value,
                )

            # The review surface lives outside the registry and can fail. A
            # callback that raised decided nothing: nothing runs, the record
            # says the review failed and keeps the exception, and no one is
            # recorded as having decided.
            review_error: Exception | None = None
            try:
                user_choice = review_callback(call, review_decision)
            except Exception as exc:
                logger.error("review callback failed for %s: %r",
                             tool_name, exc)
                review_error = exc
                user_choice = REVIEW_FAILED
            if user_choice in ("deny", "deny_conversation"):
                if user_choice == "deny_conversation":
                    record_user_decision(
                        UserDecision.now_utc(user_choice),
                        call, trust_state, source_attribution,
                    )
                self._audit_log_decision(
                    call, decision, ingress_tracker,
                    user_outcome=(
                        "denied" if user_choice == "deny" else "deny_conversation"
                    ),
                    exit_code=1,
                    result_summary=_held_summary(
                        decision, "User denied via review modal"),
                    source_attribution=source_attribution,
                    excerpt=excerpt,
                    scan_reason=scan_record,
                )
                return ToolResult(
                    call_id=call.call_id,
                    name=tool_name,
                    content="Tool call denied by user via review modal.",
                    success=False,
                    executed=False,
                    # The line above is this result's AUDIT record; it is not a
                    # message for the person who pressed deny. The mark is what
                    # tells every delivery path to render its own refusal rather
                    # than deliver that sentence (see gate_refusal_message).
                    denied_by_user=True,
                    outcome=("denied" if user_choice == "deny"
                             else "deny_conversation"),
                    effective_provenance=decision.effective_provenance.value,
                )
            if user_choice not in REVIEW_APPROVALS:
                # Nobody approved it and nobody denied it: the card went
                # unanswered, a second card under an open id was refused, or
                # the review could not be shown or its answer read. Nothing
                # runs, and the record says which — never that the person
                # denied it, and never, for an answer not known here, that it
                # was approved.
                outcome, what = review_not_decided(user_choice)
                self._audit_log_decision(
                    call, decision, ingress_tracker,
                    user_outcome=outcome,
                    exit_code=1,
                    result_summary=_held_summary(decision, f"Not run: {what}" + (
                        f" ({type(review_error).__name__}: {review_error})"
                        if review_error is not None else "")),
                    source_attribution=source_attribution,
                    excerpt=excerpt,
                    scan_reason=scan_record,
                )
                unanswered = ToolResult(
                    call_id=call.call_id,
                    name=tool_name,
                    content=f"Nothing was run: {what}.",
                    success=False,
                    executed=False,
                    outcome=outcome,
                    effective_provenance=decision.effective_provenance.value,
                )
                from intergen.llm import bound_turn_stop
                stop = bound_turn_stop()
                if outcome == REVIEW_ENDED and getattr(stop, "reason", "") == "timeout":
                    # The turn's time ran out at this card: that is what the turn's
                    # reply says, whichever surface sends it (TurnStop.text).
                    stop.unanswered = gate_refusal_message(
                        call, replace(unanswered, outcome=REVIEW_TIMED_OUT), tool)
                return unanswered
            # Approved (allow_once / allow_conversation) — proceed to execution.
            if privileged:
                # No allow-for-conversation caching for the privileged tier
                # (closes the AI-14 cache landmine): each privileged action is a
                # FRESH human approval + a FRESH single-use token. An
                # allow_conversation choice is honored as allow_once and is
                # NEVER recorded to trust_state, so a prior conversation-allow
                # can never auto-satisfy a later privileged dispatch.
                user_outcome = "allowed_once"
                try:
                    dispatch_token_value = mint_token(
                        tool_name, arguments, os.getuid(),
                    )
                except DispatchTokenError as exc:
                    # The human approved, but without a verifiable token the root
                    # boundary cannot confirm that approval — fail CLOSED rather
                    # than dispatch an unbacked privileged action. The only
                    # decision the person made was an approval, so the record
                    # names the token, never "denied".
                    logger.error(
                        "dispatch-token mint failed for %s: %s", tool_name, exc
                    )
                    self._audit_log_decision(
                        call, decision, ingress_tracker,
                        user_outcome=DISPATCH_TOKEN_FAILED,
                        exit_code=1,
                        result_summary=f"dispatch-token mint failed: {exc}",
                        source_attribution=source_attribution,
                        excerpt=excerpt,
                        scan_reason=scan_record,
                    )
                    return ToolResult(
                        call_id=call.call_id,
                        name=tool_name,
                        content=(
                            "Privileged action approved, but the approval token "
                            "could not be minted (signing key missing or "
                            "unreadable); refusing dispatch. Run 'intergen setup' "
                            "to (re)provision the dispatch key."
                        ),
                        success=False,
                        executed=False,
                        outcome=DISPATCH_TOKEN_FAILED,
                        effective_provenance=decision.effective_provenance.value,
                    )
            elif (user_choice == "allow_conversation"
                    and review_decision.yes_is_kept):
                record_user_decision(
                    UserDecision.now_utc(user_choice),
                    call, trust_state, source_attribution,
                )
                user_outcome = "allowed_conversation"
            else:
                user_outcome = "allowed_once"

        stopped = self._stopped_turn_result(call, decision.effective_provenance.value)
        if stopped is not None:
            self._audit_log_decision(
                call, decision, ingress_tracker, user_outcome=user_outcome,
                exit_code=1, result_summary=stopped.refusal,
                source_attribution=source_attribution, excerpt=excerpt)
            return stopped
        if file_review:
            from intergen.file_review import changed_file
            reason = changed_file(file_review, write_path=arguments["path"] if tool_name == "write_file" else None)
            if reason:
                self._audit_log_decision(
                    call, decision, ingress_tracker, user_outcome=user_outcome,
                    exit_code=1, result_summary=reason,
                    source_attribution=source_attribution, excerpt=excerpt)
                return ToolResult(
                    call_id=call.call_id, name=tool_name, content=reason, refusal=reason,
                    outcome=FILE_CHANGED, success=False, executed=False,
                    effective_provenance=decision.effective_provenance.value)
        # Execute path — dispatch to tool or external handler.
        # When decision.needs_pkexec is True AND the tool is a built-in
        # (external handlers cannot route through pkexec — they live in
        # a separate trust domain and have their own authentication
        # surface), route through the pkexec runner per the build-system
        # coordinator's 49a585ca integration contract. Otherwise direct
        # tool.execute() in the user context. Per RFC §6 line 161 the
        # provenance gate (intent) ran upstream of this point and
        # PolicyKit (authentication) runs at pkexec invocation; both
        # fire for privileged operations.
        #
        # THE CALL IS UNDER WAY from here until its result is in hand, and the
        # turn's mark says so (intergen.turn_work): which tool, since when, and
        # the longest its own limits let it run. A surface that bounds the turn
        # by its own working time reads the mark and does not charge the turn
        # for it.
        # A fresh read to cache once its checks pass: (uid, the count of writes
        # before it ran, a copy of the tool's own result). Set by the read-through
        # branch below on a miss; a served copy and every other call leave it None.
        cache_fill = None
        with turn_work.under_way(tool_name,
                                 self._run_bound_s(tool, arguments, decision)):
            if tool is not None:
                try:
                    if decision.needs_pkexec:
                        result = self._dispatch_via_pkexec(
                            call, tool_name, arguments, dispatch_token_value,
                        )
                        if not result.executed and not result.effective_provenance:
                            # A refusal before anything started (the escalation
                            # posture) is told under the provenance the gate read,
                            # as every other refusal is (handoff_withheld).
                            result.effective_provenance = (
                                decision.effective_provenance.value)
                    elif tool_name == "write_file":
                        # Never made in the daemon's own process: a write that is
                        # not privileged is the person's own (_classify_risk_tier),
                        # made in a service of their own user manager.
                        result = self._dispatch_in_the_persons_process(
                            call, tool_name, arguments)
                    else:
                        # Read-through cache for AUTO read-only calls: a fresh hit
                        # skips the system call (and downstream re-synthesis). Privileged
                        # (pkexec) calls are never cached — they take the branch above.
                        _uid = os.getuid()
                        result = self._cache.get(tool_name, arguments, _uid)
                        if result is None:
                            from intergen import turn_wait
                            from copy import deepcopy
                            if turn_wait.configured():
                                from intergen.tools.write_file import _never_list_untrusted
                                # Execution can consult the process policy cache.
                                # Its first load belongs to the owner, before a
                                # worker that may remain after this turn has ended.
                                try:
                                    policy_unavailable = _never_list_untrusted()
                                except Exception as exc:
                                    logger.error("Execution policy load failed (%s)",
                                                 type(exc).__name__)
                                    policy_unavailable = True
                                if policy_unavailable:
                                    words = ("This call was not started because the "
                                             "execution policy could not be loaded.")
                                    self._audit_log_refusal(
                                        call, ingress_tracker, words,
                                        source_attribution=source_attribution,
                                        excerpt=excerpt)
                                    return ToolResult(
                                        call_id=call.call_id, name=tool_name,
                                        content=words, success=False, executed=False,
                                        outcome="policy_unavailable", refusal=words,
                                        effective_provenance=decision.effective_provenance.value)
                            writes_before = self._cache_writes
                            result = turn_wait.run(
                                tool.execute, deepcopy(arguments),
                                label=tool_name, may_complete=True)
                            # Not cached here: the read is cached only once its
                            # checks below pass, as this copy of what the tool
                            # returned, taken before any check or marker touches it.
                            if (self._cache.is_cacheable(tool_name, arguments)
                                    and getattr(result, "success", False)):
                                cache_fill = (_uid, writes_before, replace(result))
                    # THE CALL'S ID ON ITS RESULT. A tool is handed the arguments,
                    # never the call, so every built-in tool builds its result with
                    # an empty call_id, and a cached read is a copy of an earlier
                    # call's result. The result is this call's: it carries this
                    # call's id, so an answer composed from it names the call and
                    # the answer-to-dispatch check joins on the id, not the name.
                    result.call_id = call.call_id
                    exit_code = 0 if result.success else 1
                    if getattr(result, "image_data", None):
                        # A picture the tool produced meets the image gate here,
                        # before the result leaves the registry (intergen.image_ingress).
                        result = self._gate_tool_picture(result, tool_name, arguments)
                        exit_code = 0 if result.success else 1
                    # Invalidate cached reads after a successful state-changing call
                    # (no-op for read-only tools). Covers both dispatch paths above.
                    # Any call that is not a cached read counts as a write for a
                    # read under way (over-counting costs only a later re-read).
                    if result.success:
                        with self._cache_fill_lock:
                            if not self._cache.is_cacheable(tool_name, arguments):
                                self._cache_writes += 1
                            self._cache.invalidate_for_write(
                                tool_name, arguments, os.getuid())
                except Exception as e:  # noqa: BLE001 — wrap into ToolResult
                    elapsed_ms = (time.monotonic() - t0) * 1000
                    logger.error(
                        "Tool %s failed in %.0fms: %s", tool_name, elapsed_ms, e
                    )
                    result = ToolResult(
                        call_id=call.call_id,
                        name=tool_name,
                        content=f"Error executing {tool_name}: {e}",
                        success=False,
                        # Raised in the middle of the call: what it had done by
                        # then is not established.
                        outcome=RUN_OUTCOME_NOT_KNOWN,
                    )
                    exit_code = 1
            else:
                # External handler dispatch (MCP / cloud / etc.)
                try:
                    from intergen import turn_wait
                    if turn_wait.configured():
                        # As a built-in tool's call is made (above): in the
                        # turn's worker, so the person's Stop and the turn's
                        # time limit reach it, and an MCP call is stopped with
                        # its server before the reply (intergen/mcp_client.py).
                        from copy import deepcopy
                        result_text = turn_wait.run(
                            external_handler, deepcopy(arguments),
                            label=tool_name, may_complete=True)
                    else:
                        result_text = external_handler(arguments)  # type: ignore[misc]
                    result = ToolResult(
                        call_id=call.call_id,
                        name=tool_name,
                        content=result_text,
                        success=True,
                    )
                    exit_code = 0
                except Exception as e:  # noqa: BLE001
                    logger.error("External tool %s failed: %s", tool_name, e)
                    result = ToolResult(
                        call_id=call.call_id,
                        name=tool_name,
                        content=f"Error: {e}",
                        success=False,
                    )
                    exit_code = 1

        elapsed_ms = (time.monotonic() - t0) * 1000
        logger.debug(
            "Tool %s completed in %.0fms (%d chars)",
            tool_name, elapsed_ms, len(result.content),
        )

        # INGRESS scan (design plan §6 step 10 + decision #2): before a result
        # from an external/MCP tool OR an INGRESS_TOOLS_V1 tool re-enters the LLM
        # context, scan it for injection content. ALWAYS scanned regardless of
        # provenance — content arriving from outside is never user-authorized.
        #   BLOCK -> withhold: the model gets a "result withheld" notice, never
        #            the poison (decision #2, high-confidence drop).
        #   FLAG  -> the human modal (decision #2, medium-confidence); a deny or
        #            a no-UI context fails closed to withhold (HG #10); an
        #            approval admits the content and is recorded as one.
        # Runs BEFORE the audit write so the audit reflects the withhold outcome;
        # the verdict reason (not the raw poison) is what lands in the log.
        # External/MCP content is scanned whenever it will re-enter context —
        # success OR failure (defense-in-depth, peer-review hardening). The router feeds
        # result.content back to the LLM unconditionally, so a handler that returns
        # FAILURE carrying outside-influenced text must not bypass the scan: the
        # stated guarantee ("content from outside is ALWAYS scanned regardless of
        # provenance") has to hold on the failure path too. Built-in INGRESS_TOOLS_V1
        # results keep the success gate — their failure content is our own local
        # error string, not outside text. (The scanner ALLOWs empty content, so an
        # empty result still short-circuits cleanly.)
        result_summary = result.content
        content_withheld = getattr(result, "content_withheld", False) is True
        scan_ingress = self._scanner is not None and (
            external_handler is not None
            or (result.success and tool_name in INGRESS_TOOLS_V1)
        )
        if scan_ingress:
            # G3-22 structured returns / D-3: when a tool emits a model_summary,
            # the SUMMARY is the model-facing field — the router and web server
            # feed `model_summary or content` back to the model. So the summary
            # is a NEW model-facing trust boundary and MUST be scanned, not just
            # `content`. Scan BOTH (content = the full source, catches injection
            # anywhere incl. the middle a head/tail summary would drop; summary =
            # the derived model-facing text, catches injection in a non-subset
            # transform). Injection in EITHER blocks; a block withholds BOTH so a
            # poisoned summary can never reach the model behind a clean content
            # or vice-versa. (docs/architecture/intergen-structured-tool-returns-
            # design.md §7.)
            scan_text = result.content
            if result.model_summary is not None:
                scan_text = f"{result.content}\n{result.model_summary}"
            ingress_verdict = self._scanner.scan(
                scan_text,
                ScanContext(
                    surface=_scan_surface(
                        tool_name, arguments, external=external_handler is not None
                    ),
                    direction=ScanDirection.INGRESS,
                    tool_name=tool_name,
                ),
            )
            # What the notice, the review card and the record's summary may say
            # of the verdict: its closed-set reason (intergen/scan_reason.py);
            # its own words go to the record only, inside the markers.
            ingress_shown = shown_reason(ingress_verdict)
            scan_record = "\n".join(
                r for r in (scan_record, untrusted_reason(ingress_verdict)) if r)
            if ingress_verdict.disposition is ScanDisposition.BLOCK:
                content_withheld = True
                result.content_withheld = True
                result.withheld_reason = (
                    "The content check blocked it "
                    f"({ingress_shown}).")
                user_outcome = f"{user_outcome}+ingress_blocked"
                result_summary = (
                    f"Sentinel ingress-scan BLOCK: {ingress_shown}; "
                    "content withheld from context"
                )
                result.content = _withheld_notice(tool_name, ingress_shown)
                # Withhold the model-facing summary too — else the model would
                # fall through to a scanned-clean notice but a poisoned summary
                # could survive. None => router/web fall back to content (= the
                # withheld notice).
                result.model_summary = None
            elif ingress_verdict.disposition is ScanDisposition.FLAG:
                flag_decision = replace(
                    decision,
                    reason=(
                        "Sentinel ingress scan flagged the returned content: "
                        f"{ingress_shown}"
                    ),
                )
                # The call has already run here, so a callback that raised
                # must still leave its record: the content is withheld and the
                # review recorded as failed, the exception kept.
                flag_error: Exception | None = None
                if review_callback is None:
                    choice = None
                else:
                    try:
                        choice = review_callback(call, flag_decision)
                    except Exception as exc:
                        logger.error("ingress-flag review callback failed for "
                                     "%s: %r", tool_name, exc)
                        flag_error = exc
                        choice = REVIEW_FAILED
                # Only an approval admits the flagged content; any other
                # answer withholds it, an answer not known here included.
                if choice not in REVIEW_APPROVALS:
                    content_withheld = True
                    result.content_withheld = True
                    if choice in ("deny", "deny_conversation"):
                        result.withheld_reason = (
                            "You denied use of the flagged content "
                            f"({ingress_shown}).")
                        user_outcome = f"{user_outcome}+ingress_flag_denied"
                        result_summary = (
                            f"Sentinel ingress-scan FLAG denied: {ingress_shown}; "
                            "content withheld from context"
                        )
                    else:
                        # Nobody denied it: withheld all the same, and recorded
                        # as what happened rather than as the person's refusal.
                        outcome, what = (
                            (NO_REVIEW_UI, "no review surface was available")
                            if review_callback is None
                            else review_not_decided(choice))
                        result.withheld_reason = (
                            "The flagged content was not approved for use: "
                            f"{what} ({ingress_shown}).")
                        user_outcome = f"{user_outcome}+ingress_flag_{outcome}"
                        if flag_error is not None:
                            what = (f"{what}; {type(flag_error).__name__}: "
                                    f"{flag_error}")
                        result_summary = (
                            f"Sentinel ingress-scan FLAG not approved ({what}): "
                            f"{ingress_shown}; content withheld from context"
                        )
                    result.content = _withheld_notice(tool_name, ingress_shown)
                    result.model_summary = None
                else:
                    # The person approved it: the content is admitted, and the
                    # record names that approval and the verdict's reason, never
                    # the flagged text as its summary.
                    user_outcome = f"{user_outcome}+ingress_flag_approved"
                    result_summary = (
                        f"Sentinel ingress-scan FLAG approved ({choice}): "
                        f"{ingress_shown}; content admitted to context"
                    )

        # THE READ IS CACHED ONLY NOW, its checks passed: still a success after
        # the picture gate, not withheld, and allowed outright by the content
        # check where one applies (a flagged read the person admitted is not
        # cached: the next ask reads again and is checked again). A check that
        # refused it, or that the turn's bound ended (that ends the turn before
        # this line), leaves nothing cached; so does a write that finished while
        # the read was under way, since its words may predate the write.
        if (cache_fill is not None and result.success and not content_withheld
                and (not scan_ingress
                     or ingress_verdict.disposition is ScanDisposition.ALLOW)):
            fill_uid, writes_before, unchecked_copy = cache_fill
            with self._cache_fill_lock:
                if self._cache_writes == writes_before:
                    self._cache.put(tool_name, arguments, fill_uid, unchecked_copy)

        # Audit-log the dispatch decision + execution outcome (+ scan verdict).
        self._audit_log_decision(
            call, decision, ingress_tracker,
            user_outcome=user_outcome,
            exit_code=exit_code,
            result_summary=result_summary,
            source_attribution=source_attribution,
            excerpt=excerpt,
            scan_reason=scan_record,
        )

        # Record this tool fire in the per-turn tracker so subsequent
        # dispatches in the same conversation turn observe it in their
        # watermark history per RFC §5.1 — the tracker captures what
        # fired BEFORE the call under review, so the record happens
        # AFTER our dispatch decision on this call.
        ingress_tracker.record_tool_call(tool_name)
        if result.executed and not content_withheld:
            for kind, name in _what_it_read_from_outside(
                    tool_name, arguments, result, risk_tier=risk_tier,
                    external=external_handler is not None):
                ingress_tracker.record_read_from_outside(kind, name, by=tool_name)

        # AI-2 (audit 2026-05-29): spotlight ingress output at this CENTRAL
        # dispatch chokepoint — wrap any successful result from an INGRESS_TOOLS_V1
        # tool OR an external/MCP tool in UNTRUSTED-INGRESS markers BEFORE it
        # re-enters the LLM context, so the model is structurally aware of the
        # trust boundary and labels any follow-on action ingress_derived (RFC §10
        # spotlighting). Sentinel build seq step 3 BROADENS this to external/MCP:
        # MCP is the canonical outside-party surface, even more than read_file.
        # Withheld content is NOT spotlighted (the notice is our own text, not
        # untrusted ingress). The same INGRESS_TOOLS_V1 set drives both this and
        # the §5.1 watermark, so the two cannot drift apart (the AI-13 root cause).
        # External/MCP results are spotlighted success-or-not (matching the
        # ingress-scan reach above — defense-in-depth); built-in
        # INGRESS_TOOLS_V1 keeps the success gate (failure content is our own text).
        if (
            not content_withheld
            and (
                external_handler is not None
                or (result.success and tool_name in INGRESS_TOOLS_V1)
            )
        ):
            source, source_type = _ingress_source_attribution(tool_name, arguments)
            if not is_wrapped(result.content):
                result.content = wrap_ingress_content(
                    result.content, source, source_type)
            # The model_summary is ALSO model-facing untrusted ingress (D-3), so
            # wrap it with the same markers — the model must see the trust
            # boundary on whichever field it synthesizes from. The is_wrapped
            # guards keep this idempotent if a cached result is re-served (the
            # ToolCache keeps the copy taken before the checks and this wrapping,
            # so a hit enters unwrapped; whatever enters, do not double-wrap).
            if (result.model_summary is not None
                    and not is_wrapped(result.model_summary)):
                result.model_summary = wrap_ingress_content(
                    result.model_summary, source, source_type)

        return result

    @staticmethod
    def _run_bound_s(tool: BaseTool | None, arguments: dict[str, Any],
                     decision: DispatchDecision) -> float | None:
        """The longest this call may run under its own limits: the wait on
        the privileged runner for a call dispatched through it, else the
        tool's own (BaseTool.run_bound_s); None when neither sets one, or
        when the tool cannot say. The value only decides how a waiting
        surface accounts for the call, so a tool that cannot say is told as
        one with no limit and the call runs exactly as before."""
        if tool is None:
            return None
        if decision.needs_pkexec:
            return float(_DISPATCH_WAIT_MAX_SECONDS)
        try:
            return tool.run_bound_s(arguments)
        except Exception as exc:  # noqa: BLE001 — accounting only, never a stop
            logger.warning("%s could not state its own limit for this call "
                           "(%r); it is charged as the server's time",
                           tool.name, exc)
            return None

    @staticmethod
    def _gate_tool_picture(result: ToolResult, tool_name: str,
                           arguments: dict[str, Any]) -> ToolResult:
        """A picture a tool produced (a screen capture) meets the image gate
        before the result leaves the registry. Admitted: the result is returned
        as it is, its picture registered for the model layer. Refused: the
        result carries the gate's own sentence as its refusal and no picture —
        the model never sees it, and every delivery path tells the sentence
        without a synthesis hop (gate_refusal_message). It stays executed: the
        capture ran, and the record keeps that. It is not `blocked`, which is
        the safety classifier's alone; told as a safety block, the sentence was
        kept only where the call happened to carry no command."""
        from intergen import image_ingress
        source, source_type = _ingress_source_attribution(tool_name, arguments)
        admission = image_ingress.admit(
            result.image_data, source=source, source_type=source_type)
        if admission.admitted:
            return result
        sentence = image_ingress.refusal_text(admission)
        return ToolResult(
            call_id=result.call_id, name=result.name,
            content=sentence,
            success=False, executed=True, image_data=None,
            outcome="image_refused", refusal=sentence,
        )

    #: The longest a write in the person's own process may run (its service's
    #: RuntimeMaxSec): the old bytes read for the diff, the signed never-list
    #: checked once, the new bytes written.
    _PERSON_WRITE_SECONDS = 60

    def _dispatch_in_the_persons_process(
        self,
        call: ToolCall,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> ToolResult:
        """Make an approved write that is the person's own in their own process.

        The process is a transient service of the person's own user manager,
        started behind the boundary every tool process starts behind
        (tool_process.launch_argv): the daemon's hardening, the install's
        credential files masked, the manager's sockets out of reach, and the
        umask 0077, so a new file has the mode the privileged path gives it
        (0600) and a new directory 0700. The write is write_file's own execute
        (write_file.PERSON_SIDE_LAUNCHER, this package imported from where the
        daemon imported it), its arguments on the service's standard input as
        one JSON object and its result read back from standard output. A start
        the manager refused is told as not started, in the manager's words, and
        whatever the write reports, a refusal in the kernel's words included,
        is told as it reports it. Nothing is retried as root.
        """
        from intergen.tools import write_file
        request = {name: arguments[name] for name in write_file._REQUEST_FIELDS
                   if name in arguments}
        package_root = str(Path(write_file.__file__).resolve().parents[2])
        unit = tool_process.new_unit_name()

        def not_made(words: str) -> ToolResult:
            return ToolResult(
                call_id=call.call_id, name=tool_name,
                content=f"This write was not made: {words}", success=False,
                executed=False, outcome="not_started", refusal=words)

        try:
            launch = tool_process.launch_argv(
                [tool_process.PYTHON, "-I", "-B", "-c",
                 write_file.PERSON_SIDE_LAUNCHER, package_root],
                unit=unit, runtime_max_sec=self._PERSON_WRITE_SECONDS,
                write_environment=True, umask="0077")
        except tool_process.ToolProcessNotStarted as exc:
            logger.error("write_file not started: %s", exc)
            return not_made(str(exc))
        try:
            from functools import partial
            from intergen import turn_wait
            completed = turn_wait.run_process(
                launch, input=json.dumps(request), label=tool_name,
                cleanup=partial(tool_process.stop_unit, unit),
                timeout=(self._PERSON_WRITE_SECONDS
                         + tool_process.CLIENT_GRACE_SECONDS),
                stopped_with_it=(
                    f"The write was stopped with this request, so "
                    f"{str(arguments.get('path', ''))!r} is as it was before "
                    f"the write, unless the new content had already replaced "
                    f"it whole; it is never left half-written."))
        except subprocess.TimeoutExpired:
            # The service outlives a client that gave up, so it is stopped
            # rather than left to finish a write no one will be told about.
            tool_process.stop_unit(unit)
            return ToolResult(
                call_id=call.call_id, name=tool_name,
                content=("The write's process did not answer within "
                         f"{self._PERSON_WRITE_SECONDS} seconds and was "
                         "stopped; the file may or may not have been "
                         "changed."),
                success=False)
        except OSError as exc:
            return not_made(f"the write's process could not be started ({exc})")
        launched, stderr = tool_process.read_launch_report(
            completed.stderr, unit)
        if not launched:
            reason = (stderr.strip()
                      or f"systemd-run exited {completed.returncode}")
            logger.error("write_file not started: %s", reason)
            return not_made(f"the write's process was not started ({reason})")
        lines = completed.stdout.strip().splitlines()
        try:
            fields = json.loads(lines[-1]) if lines else None
        except ValueError:
            fields = None
        if (not isinstance(fields, dict)
                or set(fields) != set(write_file.RESULT_FIELDS)):
            logger.error("write_file's process ended without its result "
                         "(exit %d): %s", completed.returncode, stderr.strip())
            return ToolResult(
                call_id=call.call_id, name=tool_name,
                content=("The write's process ended without saying what it "
                         f"did (exit {completed.returncode}): "
                         f"{stderr.strip() or 'no output'}"),
                success=False)
        if stderr.strip():
            logger.info("write_file's process said: %s", stderr.strip())
        return ToolResult(call_id=call.call_id, name=tool_name,
                          content=str(fields["content"]),
                          success=bool(fields["success"]),
                          executed=bool(fields["executed"]),
                          outcome=str(fields["outcome"] or ""),
                          refusal=str(fields["refusal"] or ""))

    @staticmethod
    def _dispatch_via_pkexec(
        call: ToolCall,
        tool_name: str,
        arguments: dict[str, Any],
        dispatch_token: str | None = None,
    ) -> ToolResult:
        """Route a privileged tool call through the pkexec runner.

        PolicyKit (authentication) wraps a thin sh shim at
        /usr/bin/intergen-privileged-runner that hands off to
        `python3 -m intergen.privileged_dispatch --request-id <request_id>` in
        root context. The privileged dispatcher re-validates against the same
        _PRIVILEGED_TOOLS allowlist + per-tool argument schema the gate
        consulted; defense-in-depth at the trust boundary.

        TWO THINGS CHANGED HERE, 2026-08-24, and they share this one call.

        1. WHO STARTS THE RUNNER. The daemon no longer starts pkexec as its own
           child. Its unit sets NoNewPrivileges=yes, which every child inherits
           and which cannot be cleared; under that flag the kernel ignores
           pkexec's setuid bit, so pkexec starts unprivileged, sees its own
           effective uid is not root, and refuses with exit 127 BEFORE PolicyKit
           is contacted. That is why no install of R001.1 could perform any
           privileged action. The daemon now asks its own systemd user manager
           to start a short-lived unit that runs the same pkexec invocation. The
           manager is not running under the flag, so the unit's process does not
           carry it. Measured on real hardware: a caller carrying the flag asked
           the manager to run a probe and the probe reported NoNewPrivs 0, with
           the caller's own context reporting 1 in the same capture.

           The daemon's hardening is not touched, and the PolicyKit action is
           the same narrow, purpose-built one whose exec.path names this runner.
           The unit is deliberately plain: imposing NoNewPrivileges on it would
           reproduce the defect exactly.

        2. WHAT IS ON THE COMMAND LINE. The tool arguments and the approval
           token used to be argv words 3, 4 and 5, and a command line is
           world-readable through /proc for the life of the process. They now
           travel in an owner-only file (intergen.privileged_request); the
           command line carries the tool's name and the request's identifier.
           pkexec still scrubs the environment; this does not fight that, it
           changes what needs to survive.

        3. ONE AUTHENTICATION IS ONE CALL (2026-10-22). pkexec chooses the
           PolicyKit action from the program and its first argument, so the
           tool's name selects the tool's own action, auth_admin with no keep,
           whose prompt names the kind of action. pkexec asks PolicyKit about
           its parent, and the parent of every runner is this account's user
           manager: a kept authorization would have covered any runner the
           account asked that manager for in the next five minutes. The name is
           the action's class, never its arguments.

        A None token means a privileged dispatch was reached without a minted
        approval — fail CLOSED rather than invoke the runner tokenless (the
        runner and dispatcher also refuse, but refusing here avoids the round
        trip and makes the invariant explicit). A request that cannot be written
        also fails closed: the only other way to carry those values is the
        command line, and that is the exposure being closed.

        Return shape: ToolResult constructed from the runner's stdout and exit
        code. systemd-run --wait propagates the unit's exit status as its own
        (measured), so 0 = success and non-zero = failure (validation, refusal,
        an authentication denial, or the manager itself failing to start it).
        """
        # THE POSTURE IS READ FIRST, BEFORE ANYTHING IS STAGED OR STARTED.
        # Under a refusing posture nothing is written to disk, no unit is asked
        # for, and no process is started — so there is no path from here to an
        # authentication dialog. The row is emitted on BOTH postures: a daemon
        # that escalates and one that refuses must be told apart from the record
        # alone, never inferred from the absence of a line.
        posture = privileged_escalation_posture()
        glass.emit("dispatch", "privileged_escalation", detail={
            "tool": tool_name,
            "escalates": posture.allows,
            "setting": posture.setting,
            "source": posture.source,
            "variable": PRIVILEGED_ESCALATION_ENV,
        })
        if not posture.allows:
            logger.warning(
                "privileged dispatch of %s refused at the boundary: %s=%r "
                "(only %r permits escalation)",
                tool_name, PRIVILEGED_ESCALATION_ENV, posture.setting,
                ESCALATION_ALLOWED,
            )
            return ToolResult(
                call_id=call.call_id,
                name=tool_name,
                content=(
                    f"This assistant is running with administrator actions "
                    f"turned off, so {tool_name} was refused before anything "
                    f"was started. Nothing was changed on this machine and no "
                    f"password was asked for. You can still make the change "
                    f"yourself in a terminal."
                ),
                success=False,
                executed=False,
                outcome="escalation_refused",
            )

        if dispatch_token is None:
            logger.error(
                "privileged dispatch of %s reached without an approval token; "
                "refusing", tool_name,
            )
            # Nothing was dispatched: refused before the runner, told in these
            # words, never narrated as a run that errored.
            words = (f"{tool_name} cannot be dispatched without the approval "
                     f"token a person's approval mints, so it was refused (fail "
                     f"closed)")
            return ToolResult(
                call_id=call.call_id,
                name=tool_name,
                content=(
                    f"Privileged tool {tool_name} cannot be dispatched without a "
                    "human-approval token; refusing (fail closed)."
                ),
                success=False,
                executed=False,
                outcome="not_started",
                refusal=words,
            )

        try:
            request_path = privileged_request.write_request(
                tool_name, arguments, dispatch_token,
            )
        except privileged_request.RequestError as exc:
            logger.error(
                "cannot stage the privileged request for %s: %s", tool_name, exc,
            )
            words = (f"the privileged request for {tool_name} could not be "
                     f"written, so the action was not dispatched: {exc}")
            return ToolResult(
                call_id=call.call_id,
                name=tool_name,
                content=words,
                success=False,
                executed=False,
                outcome="not_started",
                refusal=words,
            )

        # A recognisable unit name so the dispatch is findable in the journal
        # afterwards; random so two dispatches in flight cannot collide.
        unit_name = f"intergen-privileged-{secrets.token_hex(8)}"

        # WHAT CROSSES THE BOUNDARY IS AN IDENTIFIER, NOT A PATH (2026-08-24).
        # The runner used to receive the request file's full path and root
        # defended itself by inspecting whatever it found there. Those checks
        # remain, but the input class they defend against no longer needs to
        # exist: the request reference on this command line is thirty-two hex
        # characters, and the privileged side derives the path itself from the
        # uid pkexec reports. A traversal, an absolute path or a symlinked
        # parent is not rejected here — it cannot be written down. The tool's
        # name rides ahead of it (2026-10-22): it is how pkexec picks the
        # tool's PolicyKit action, and the root side refuses a request naming
        # any other tool.
        request_id = privileged_request.request_id_for(request_path)

        # Collect anything a previous dispatch left behind. The one path that
        # deliberately leaves a request is the timeout below, where the unit
        # outlives this client and may still be about to read it; the next
        # dispatch is the natural moment to decide that a leftover has stopped
        # being possibly-in-flight. Housekeeping only — it never refuses a
        # dispatch, and the bound is far longer than the unit's own ceiling.
        collected = privileged_request.prune_stale_requests()
        if collected:
            logger.info(
                "collected %d stale privileged request(s) left by earlier "
                "dispatches", len(collected),
            )

        # The transient unit's properties are FIXED and request-independent.
        # The user manager is a launch mechanism, not an authenticity boundary,
        # so nothing about the request may influence how the unit is
        # configured.
        #
        # EXACTLY ONE property is set, and it is a bound rather than a policy:
        # RuntimeMaxSec stops a runner that never returns from holding the
        # boundary open forever. Killing this process would not do it — with
        # --wait, systemd-run is a client, and the unit outlives it — so the
        # ceiling has to be on the unit. NoNewPrivileges is deliberately NOT
        # named, not even as "no": the default is already no, and a unit that
        # mentions the flag at all is one edit away from reproducing the defect
        # this whole design exists to correct.
        #
        # Not quiet: a start the user manager refuses and a runner that ran and
        # failed both exit 1, and only systemd-run's start line tells them apart
        # (tool_process.read_launch_report).
        argv = [
            _SYSTEMD_RUN, "--user", "--collect", "--wait", "--pipe",
            f"--unit={unit_name}",
            f"--property=RuntimeMaxSec={_DISPATCH_UNIT_MAX_SECONDS}",
            # Everything after this is the command. A request identifier is
            # generated by us and is hex, but separating explicitly means no
            # future argument shape can be read as an option.
            "--",
            "pkexec", _PKEXEC_RUNNER_PATH, tool_name, request_id,
        ]

        from intergen import turn_wait
        leave_request = False
        try:
            # The unit meets the gate every tool's service meets: a drop-in or
            # dependency directory the account can change would apply to it
            # (intergen-privileged-.service.d, intergen-.service.d, service.d
            # and the rest), and could replace the command the person's
            # authentication approves. Refused before anything is started, and
            # the request written above is discarded in the finally below.
            try:
                tool_process.check_unit_dropins(f"{unit_name}.service")
            except tool_process.ToolProcessNotStarted as exc:
                logger.error("privileged dispatch of %s not started: %s",
                             tool_name, exc)
                # Told in these words (the directory, the reason, the remedy),
                # never as the approval a person could not give here.
                words = (f"{tool_name} was not dispatched, and no password "
                         f"was asked for: {exc}")
                return ToolResult(
                    call_id=call.call_id,
                    name=tool_name,
                    content=words,
                    success=False,
                    executed=False,
                    outcome="not_started",
                    refusal=words,
                )
            # THE PERSON'S STOP REACHES THE RUNNER (2026-12-01). Killing this
            # client never stopped the unit, and once the dialog is answered the
            # runner is root, out of the person's manager's reach. So the Stop is
            # handed on: written beside the request, where the runner looks
            # before it spends the approval, and then the request is withdrawn.
            # A request still there was never acted on, so the unit (pkexec at
            # its dialog, still the person's own process) is stopped and nothing
            # runs; a request already read leaves the client to carry the
            # runner's own answer, which the reply waits for and reads.
            stop_seen = {"handed": False, "withdrawn": False, "forced": False}

            def hand_on_the_stop() -> bool:
                privileged_request.write_stop(request_id)
                stop_seen["handed"] = True
                if not privileged_request.discard_request(request_path):
                    return False
                stop_seen["withdrawn"] = True
                tool_process.stop_unit(unit_name)
                return True

            # WHILE THE STOPPED COMMAND ENDS, this side says whether Force stop may be
            # pressed (the system's manager says whether the command's service still
            # runs, by the request's own name) and leaves the second press beside the
            # request, once.
            work = turn_work.current()
            wind = work.wind if work is not None else None
            kept = _what_a_stop_keeps(tool_name, arguments)
            the_commands_unit = tool_process.new_unit_name(request_id)

            def look_at_its_end() -> None:
                if (wind is None or kept is None or not stop_seen["handed"]
                        or stop_seen["withdrawn"]):
                    return
                wind.begin(kept)
                wind.look(lambda: tool_process.service_running(
                    the_commands_unit, system=True))
                if wind.forced() and not stop_seen["forced"]:
                    stop_seen["forced"] = True
                    try:
                        privileged_request.write_force(request_id)
                    except (OSError, privileged_request.RequestError) as exc:
                        wind.not_handed_on = True
                        logger.error("the Force stop of %s could not be handed on: %s",
                                     tool_name, exc)

            try:
                completed = turn_wait.run_process(
                    argv, label=tool_name,
                    timeout=_DISPATCH_WAIT_MAX_SECONDS,
                    look=look_at_its_end,
                    cleanup=lambda: privileged_request.discard_stop(request_id),
                    on_stop=hand_on_the_stop,
                    judge=lambda answer: privileged_stop_verdict(
                        answer, request_id, withdrawn=stop_seen["withdrawn"]),
                    settle_s=lambda: (_DISPATCH_WAIT_MAX_SECONDS if stop_seen["handed"]
                                      else turn_wait.ACTION_SETTLE_S),
                )
            except turn_wait.WaitEnded:
                # The Stop was handed on above, or, when it could not be
                # written, the reply says the action may still complete.
                leave_request = True
                raise
            except subprocess.TimeoutExpired:
                # LEAVE THE REQUEST. Every other failure here means the runner
                # never got there, so removing it is this side's half of the
                # contract. A timeout is the one case where that is false: the
                # unit outlives this client by construction, so the runner may
                # be about to read the very file this would delete. Removing it
                # would not clean anything up — it would turn a dispatch that
                # was going to complete into one that fails at the privilege
                # boundary, and make an already-unknown outcome less knowable.
                # prune_stale_requests above is what eventually collects it.
                leave_request = True
                # THE OUTCOME IS NOT KNOWN, and saying anything more definite
                # would be a claim this code cannot support. systemd-run was a
                # client; the unit outlives it. By the time this fires the
                # runner may never have started, may be waiting on a dialog
                # nobody answered, or may have spent the approval and completed
                # the action. "It failed" would be false comfort, and it is the
                # sentence that would make an automatic retry look safe, so it
                # is not said. Nothing is retried here: a fresh approval proves
                # a person authorized the action, not that the previous attempt
                # did not perform it.
                logger.error(
                    "privileged dispatch of %s exceeded %ss with no answer; "
                    "outcome unknown (unit %s)",
                    tool_name, _DISPATCH_WAIT_MAX_SECONDS, unit_name,
                )
                return ToolResult(
                    call_id=call.call_id,
                    name=tool_name,
                    content=(
                        _NOT_KNOWN_OPENS.format(tool=tool_name) + "The "
                        f"privileged dispatch did not report within "
                        f"{_DISPATCH_WAIT_MAX_SECONDS} seconds, so it was "
                        f"abandoned here — but the unit that carries it runs "
                        f"independently of this wait, and the action may have "
                        f"been performed. It has NOT been attempted again, "
                        f"because repeating an action that may already have "
                        f"happened is a decision for you rather than for this "
                        f"program. What ran is the transient unit "
                        f"{unit_name}; its own record is the account of what "
                        f"happened."
                    ),
                    success=False, outcome=RUN_OUTCOME_NOT_KNOWN,
                )
            except FileNotFoundError as exc:
                logger.error(
                    "cannot start the privileged runner for %s: %s",
                    tool_name, exc,
                )
                words = (f"{_SYSTEMD_RUN} is not available, so the privileged "
                         f"runner for {tool_name} could not be started. It is "
                         f"part of systemd; if it is missing the installation "
                         f"is broken upstream of this point.")
                return ToolResult(
                    call_id=call.call_id,
                    name=tool_name,
                    content=words,
                    success=False,
                    # The runner never started, so nothing was dispatched.
                    executed=False,
                    outcome="not_started",
                    refusal=words,
                )
            except OSError as exc:
                logger.error(
                    "privileged dispatch invocation failed for %s: %s",
                    tool_name, exc,
                )
                return ToolResult(
                    call_id=call.call_id,
                    name=tool_name,
                    content=f"privileged dispatch invocation error: {exc}",
                    success=False,
                    executed=False,
                    outcome="not_started",
                    refusal=(f"the privileged runner for {tool_name} could not "
                             f"be started ({exc.strerror or exc}), so nothing "
                             f"was dispatched"),
                )

            # What the runner and the program behind it wrote, the start line
            # and the summary taken out; without the start line the user
            # manager never started the runner, and stderr is its own words.
            launched, stderr = tool_process.read_launch_report(
                completed.stderr, f"{unit_name}.service")
            completed = subprocess.CompletedProcess(
                argv, completed.returncode, completed.stdout, stderr)
            if not launched:
                return ToolRegistry._privileged_failure_result(
                    call, tool_name, completed, request_id=request_id,
                    started=False,
                )

            if completed.returncode == 0:
                return ToolResult(
                    call_id=call.call_id,
                    name=tool_name,
                    content=completed.stdout.rstrip("\n"),
                    success=True,
                )

            return ToolRegistry._privileged_failure_result(
                call, tool_name, completed, request_id=request_id,
            )
        finally:
            # The runner removes the request as it reads it. This is the
            # caller's side of that contract: on any path where the runner
            # never got there — it was never started, it died early, the
            # manager refused — the request must not be left on disk, because
            # a request left behind is an approval token left behind.
            #
            # The single exception is a timed-out wait, which sets
            # leave_request: there the runner may still be holding it. See the
            # TimeoutExpired branch.
            if not leave_request:
                privileged_request.discard_request(request_path)

    #: What a path probe can establish. Each value is a MEASUREMENT, never a
    #: cause: "absent" means stat() said ENOENT, not that anyone is at fault.
    _PATH_ABSENT = "absent"
    _PATH_PRESENT = "present"
    _PATH_UNDETERMINED = "undetermined"

    @staticmethod
    def _probe_path(path: str) -> dict:
        """Report what the filesystem says about `path`. Infer nothing.

        `os.path.exists()` is a single boolean covering several different
        findings, and the diagnostic used to speak as though it covered one:

          * it answers False when the path is absent AND when a component of it
            cannot be traversed — absence and "permission denied" are different
            findings with different repairs;
          * it answers True for a directory, a socket, a device, and for a
            regular file that nothing on this system can execute.

        So this returns the states separately:

          absent        stat() reported ENOENT.
          undetermined  stat() failed some other way; `detail` says how, and
                        NOTHING about presence is claimed.
          present       stat() succeeded; `regular` and `executable` carry the
                        two further facts that decide whether it could run.

        Decided 2026-08-24: none of these is a cause, and no caller may turn
        one into a verdict about which component is at fault.
        """
        facts: dict[str, Any] = {
            "state": ToolRegistry._PATH_UNDETERMINED,
            "detail": "",
            "regular": None,
            "executable": None,
        }
        try:
            info = os.stat(path)
        except FileNotFoundError:
            facts["state"] = ToolRegistry._PATH_ABSENT
            return facts
        except NotADirectoryError as exc:
            facts["detail"] = (
                f"a component of the path is not a directory "
                f"({exc.strerror or exc})"
            )
            return facts
        except PermissionError as exc:
            facts["detail"] = (
                f"permission denied while resolving it ({exc.strerror or exc})"
            )
            return facts
        except OSError as exc:
            facts["detail"] = f"the check itself failed ({exc.strerror or exc})"
            return facts

        facts["state"] = ToolRegistry._PATH_PRESENT
        facts["regular"] = stat_module.S_ISREG(info.st_mode)
        try:
            facts["executable"] = os.access(path, os.X_OK)
        except OSError:
            facts["executable"] = None
        return facts

    #: What the manager probe can establish, on the same terms as _probe_path:
    #: each value is a MEASUREMENT and none of them is a cause.
    _MANAGER_RUNNING = "running"
    _MANAGER_ABSENT = "absent"
    _MANAGER_UNDETERMINED = "undetermined"

    @staticmethod
    def _probe_user_manager() -> dict:
        """Ask this account's systemd user manager about itself.

        The question is put the way the dispatch reaches the manager — through
        systemctl, over the same bus — rather than by looking for a file that
        the manager happens to create. That is the whole correction: the old
        probe read a path and the sentence it produced was about a manager, and
        an independent review measured the two disagreeing.

        `answer` carries the manager's own word whenever it gave one, so the
        diagnostic can quote a measurement instead of paraphrasing it. Three
        states, and the third is not a polite spelling of the second:

          running       the manager answered with a word describing itself.
                        "degraded" is in this state, because a degraded manager
                        is a running one and will start a unit.
          absent        the manager answered one of _MANAGER_ABSENT_ANSWERS.
          undetermined  the question could not be put, or was not answered in
                        time; `detail` says why and NOTHING about the manager
                        is claimed.
        """
        facts: dict[str, Any] = {
            "state": ToolRegistry._MANAGER_UNDETERMINED,
            "answer": "",
            "detail": "",
        }
        argv = [_SYSTEMCTL, "--user", "is-system-running"]
        try:
            completed = subprocess.run(
                argv, capture_output=True, text=True, check=False,
                timeout=_MANAGER_PROBE_TIMEOUT_SECONDS,
            )
        except FileNotFoundError:
            facts["detail"] = f"{_SYSTEMCTL} is not present, so it was not asked"
            return facts
        except subprocess.TimeoutExpired:
            facts["detail"] = (
                f"{_SYSTEMCTL} did not answer within "
                f"{_MANAGER_PROBE_TIMEOUT_SECONDS}s"
            )
            return facts
        except OSError as exc:
            facts["detail"] = f"the question could not be put ({exc})"
            return facts

        # is-system-running exits non-zero for every state except "running",
        # so the EXIT CODE is not the answer — the word is. An empty answer
        # with a non-zero code means it declined to say, which is undetermined.
        answer = (completed.stdout or "").strip().splitlines()
        answer = answer[0].strip() if answer else ""
        facts["answer"] = answer
        if not answer:
            facts["detail"] = (
                f"{_SYSTEMCTL} exited {completed.returncode} without naming a "
                f"state"
            )
            return facts
        if answer in _MANAGER_ABSENT_ANSWERS:
            facts["state"] = ToolRegistry._MANAGER_ABSENT
            return facts
        if answer == "unknown":
            facts["detail"] = f"{_SYSTEMCTL} answered {answer!r}"
            return facts
        facts["state"] = ToolRegistry._MANAGER_RUNNING
        return facts

    @staticmethod
    def _describe_user_manager(facts: dict) -> str:
        """One line of measured fact about the manager. No conclusion."""
        state = facts["state"]
        if state == ToolRegistry._MANAGER_RUNNING:
            return (
                f"systemd user manager: answered {facts['answer']!r} (checked "
                f"with {_SYSTEMCTL} --user is-system-running)"
            )
        if state == ToolRegistry._MANAGER_ABSENT:
            return (
                f"systemd user manager: answered {facts['answer']!r} (checked "
                f"with {_SYSTEMCTL} --user is-system-running)"
            )
        return f"systemd user manager: could not be determined ({facts['detail']})"

    @staticmethod
    def _describe_path(path: str, facts: dict) -> str:
        """One line of measured fact about `path`. No conclusion."""
        state = facts["state"]
        if state == ToolRegistry._PATH_ABSENT:
            return f"{path}: not present (checked)"
        if state == ToolRegistry._PATH_UNDETERMINED:
            return (
                f"{path}: presence could not be determined — "
                f"{facts['detail']} (checked)"
            )
        kind = "a regular file" if facts["regular"] else "NOT a regular file"
        if facts["executable"] is None:
            runnable = "executability could not be determined"
        elif facts["executable"]:
            runnable = "executable by this account"
        else:
            runnable = "NOT executable by this account"
        return f"{path}: present, {kind}, {runnable} (checked)"

    @staticmethod
    def _privileged_failure_result(
        call: ToolCall,
        tool_name: str,
        completed: Any,
        *,
        request_id: str = "",
        started: bool = True,
    ) -> ToolResult:
        """Build the failure ToolResult, stating ONLY what was measured.

        WHY THIS IS NARROWER THAN IT LOOKS. The exit codes on this path do not
        identify a cause, and an earlier version of this function spoke as if
        they did. Two claims in particular were inferences wearing a
        measurement's clothes:

          * "exit 126 means the authentication prompt was dismissed". pkexec(1)
            propagates the exit status of a program it successfully executed,
            and this runner ends in `exec python3 ...` — so a 126 can equally
            come from the CHILD. Telling a person their prompt was dismissed
            when the tool actually failed sends them to repeat an action that
            already ran, or to hunt an authentication problem that never
            happened.
          * "exit 127 with the runner present means pkexec never reached it, so
            the installed package is not at fault". Presence was read from
            os.path.exists(), which proves neither a regular file nor
            executability nor correct contents; and 127 can likewise be the
            child's own status. An independent review drove three genuinely
            different states — a directory, a regular file nothing can execute,
            and a healthy executable whose program returned 127 — and every one
            of them produced that same innocence verdict.

        Decided 2026-08-24: this function reports the exit code, whatever the
        boundary said on stderr, and a per-component probe of each thing the
        dispatch depends on. Where a component is MEASURABLY absent, that is
        stated, because it was established. Where it is not, the message says
        the exit code does not identify a cause on its own — which is true, and
        is more useful to someone repairing a system than a confident wrong
        answer.

        The runner's own words still lead when it got far enough to speak: that
        is the one account in this whole path that was produced by something
        which knew what it was doing.

        WHAT IT SAID, AS WELL AS WHY (2026-10-22). When the dispatcher's own
        result line ends the output for this request (PRIVILEGED_RESULT_PREFIX),
        the result built here takes its executed, blocked, outcome and refusal,
        so a refusal made under the runner arrives as the refusal it was rather
        than as a run that errored; the line itself is not part of the content.
        Without that line nothing about the call's shape is known, and the
        result is built as it always was.

        A START THE USER MANAGER DID NOT MAKE (`started` False). Without
        systemd-run's start line the manager never started the runner's
        service, so pkexec never ran and no password was asked for: that is
        established, so it is said, and the result is a dispatch not started
        (outcome not_started) with the manager's own words, never one that
        ran and did not complete.
        """
        shape, stdout_text = read_privileged_result_line(
            completed.stdout, request_id)
        stdout_message = stdout_text.rstrip("\n")
        stderr_message = completed.stderr.rstrip("\n")

        runner_facts = ToolRegistry._probe_path(_PKEXEC_RUNNER_PATH)
        systemd_run_facts = ToolRegistry._probe_path(_SYSTEMD_RUN)
        manager_facts = ToolRegistry._probe_user_manager()

        if stdout_message:
            # The runner reached its own logic and said why it stopped. That is
            # the most specific account anyone has; it leads.
            headline = stdout_message
        elif systemd_run_facts["state"] == ToolRegistry._PATH_ABSENT:
            headline = (
                f"{_SYSTEMD_RUN} is not present (checked), so the privileged "
                f"runner for {tool_name} could not be started"
            )
        elif manager_facts["state"] == ToolRegistry._MANAGER_ABSENT:
            # ONLY the manager's own word produces this sentence. An
            # undetermined probe deliberately falls through to the
            # nothing-was-established headline below: reporting "I could not
            # tell" as "it is not running" is the defect this branch corrects,
            # and it would be a strange place to reintroduce it.
            headline = (
                f"this account's systemd user manager answered "
                f"{manager_facts['answer']!r}, so the privileged runner for "
                f"{tool_name} could not be started"
            )
        elif not started:
            headline = (
                f"the user manager did not start the privileged runner for "
                f"{tool_name}, so nothing was dispatched and no password was "
                f"asked for"
            )
        elif runner_facts["state"] == ToolRegistry._PATH_ABSENT:
            headline = (
                f"the privileged runner is not present at "
                f"{_PKEXEC_RUNNER_PATH} (checked), so {tool_name} could not be "
                f"dispatched"
            )
        else:
            headline = (
                f"the privileged dispatch of {tool_name} did not complete "
                f"(exit {completed.returncode}). This exit code does not "
                f"identify a cause on its own — it is returned both by the "
                f"privilege boundary and by the program it runs — so what was "
                f"measured is listed rather than guessed at"
            )

        measured = [
            f"exit code: {completed.returncode}",
            ToolRegistry._describe_path(_PKEXEC_RUNNER_PATH, runner_facts),
            ToolRegistry._describe_path(_SYSTEMD_RUN, systemd_run_facts),
            ToolRegistry._describe_user_manager(manager_facts),
        ]
        if stderr_message:
            measured.append(f"it said: {stderr_message}")
        content = f"{headline} [{'; '.join(measured)}]"
        logger.error(
            "privileged dispatch of %s failed: rc=%s runner=%s systemd_run=%s "
            "manager=%s stderr=%r",
            tool_name, completed.returncode, runner_facts,
            systemd_run_facts, manager_facts, stderr_message,
        )
        result = ToolResult(
            call_id=call.call_id,
            name=tool_name,
            content=content,
            success=False,
        )
        if not started:
            return replace(result, executed=False, outcome="not_started",
                           refusal=content)
        if shape is None:
            # The dispatcher ends every failure with its own line. Where the
            # runner was started, and neither that line came nor pkexec said
            # that it started nothing, what was done is not known.
            reached = (stdout_message or headline.startswith(
                _DISPATCH_UNEXPLAINED.format(tool=tool_name)))
            started_nothing = any(stderr_message.startswith(words)
                                  for words, _told in _PKEXEC_STARTED_NOTHING)
            return (replace(result, outcome=RUN_OUTCOME_NOT_KNOWN)
                    if reached and not started_nothing else result)
        return replace(
            result,
            executed=shape["executed"],
            blocked=shape["blocked"],
            outcome=shape["outcome"],
            refusal=shape["refusal"],
        )

    @staticmethod
    def _audit_log_decision(
        call: ToolCall,
        decision: DispatchDecision,
        ingress_tracker: IngressTracker,
        *,
        user_outcome: str,
        exit_code: int,
        result_summary: str,
        source_attribution: str,
        excerpt: str,
        scan_reason: str = "",
    ) -> None:
        """Best-effort audit log write per RFC §9."""
        record = build_audit_record(
            call=call,
            decision=decision,
            ingress_tracker=ingress_tracker,
            user_outcome=user_outcome,
            exit_code=exit_code,
            result_summary=result_summary,
            source_attribution=source_attribution,
            excerpt=excerpt,
            scan_reason=scan_reason,
        )
        write_record(record)
        # The same decision on the turn's decision path, joined to the audit
        # row by the turn id the row now carries and to the call by its id.
        glass.path_entry(
            "tools", event="consent", tool=call.name, call_id=call.call_id,
            consent=user_outcome, consent_state=_consent_state(user_outcome),
            exit_code=exit_code, gate_action=getattr(decision, "action", None),
            effective_provenance=getattr(decision.effective_provenance,
                                         "value", None),
            needs_pkexec=getattr(decision, "needs_pkexec", None),
            result_summary=result_summary)

    @staticmethod
    def _audit_log_refusal(
        call: ToolCall,
        ingress_tracker: IngressTracker,
        reason: str,
        *,
        source_attribution: str,
        excerpt: str,
    ) -> None:
        """Best-effort audit log write per RFC §9 for a call refused before
        the dispatcher gate was consulted, so no DispatchDecision exists: the
        record says denied, exit code 1, with the reason as its summary."""
        write_record(build_refusal_audit_record(
            call=call,
            ingress_tracker=ingress_tracker,
            reason=reason,
            source_attribution=source_attribution,
            excerpt=excerpt,
        ))
        glass.path_entry(
            "tools", event="consent", tool=call.name, call_id=call.call_id,
            consent="denied", consent_state="refused_before_the_gate",
            exit_code=1, reason=reason)

    def get_tool(self, name: str) -> BaseTool | None:
        """Get a registered tool by name."""
        return self._tools.get(name)

    def get_schemas(self, names: set[str] | None = None) -> list[dict]:
        """Get OpenAI-compatible schemas for the given tools (or all)."""
        schemas = []
        for tool in self._tools.values():
            if names is None or tool.name in names:
                schemas.append(tool.schema.to_openai())
        return schemas

    def only_reads(self, call: ToolCall) -> bool:
        """Whether a call is one of a tool held here that reads this machine:
        nothing is changed, nothing leaves it (ToolRiskTier.READ_ONLY)."""
        tool = self.get_tool(call.name)
        return tool is not None and _classify_risk_tier(
            tool, call.arguments, call.name) is ToolRiskTier.READ_ONLY

    def get_tool_schemas(self, names: set[str] | None = None) -> list[ToolSchema]:
        """Get ToolSchema objects for the given tools (or all).

        DISPATCH LOCKDOWN backstop: returns [] when tool-offering is locked, so
        the model is never offered tools on any surface and cannot emit a
        ToolCall. Code-owned dispatch does not call this method, so it is
        unaffected. (See set_tool_offering_locked.)
        """
        if self._tool_offering_locked:
            return []
        schemas = []
        for tool in self._tools.values():
            if names is None or tool.name in names:
                schemas.append(tool.schema)
        return schemas

    def get_all_names(self) -> list[str]:
        """Return all registered tool names."""
        return list(self._tools.keys()) + list(self._external_handlers.keys())

    def classify_safety(self, tool_name: str,
                        arguments: dict[str, Any]) -> SafetyTier:
        """Classify the safety tier for a specific tool invocation."""
        tool = self._tools.get(tool_name)
        if tool is None:
            return SafetyTier.CONFIRM
        return tool.classify_safety(arguments)

    def build_prompt_rules(self, active_tools: set[str] | None = None) -> str:
        """Build numbered system prompt rules for active tools.

        Only includes rules for tools that are in the active set.
        """
        rules = [
            "When the user's request can be answered from your training data "
            "alone, answer directly without calling a tool.",
            "When the user asks about the current state of their system "
            "(files, packages, services, hardware), ALWAYS use a tool.",
            "Never fabricate system information. If unsure, use a tool to check.",
        ]

        for tool in self._tools.values():
            if active_tools is None or tool.name in active_tools:
                rules.append(
                    f"Tool '{tool.name}': {tool.description}"
                )

        for name, rule in self._external_rules.items():
            if active_tools is None or name in active_tools:
                rules.append(rule)

        numbered = "\n".join(f"{i + 1}. {r}" for i, r in enumerate(rules))
        return "Tool usage guidelines:\n" + numbered

    @property
    def ready(self) -> bool:
        return self._ready

    @property
    def tool_count(self) -> int:
        return len(self._tools) + len(self._external_handlers)
