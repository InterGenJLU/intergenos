# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Systemd service management — status/start/stop/enable/disable.

Safety tiers, derived from the action and never from the tool name:
  auto    — everything in AUTO_ACTIONS: status, is-active, is-enabled,
            is-failed, list-units, list-unit-files, list-timers,
            list-sockets, list-dependencies, show, cat
  confirm — everything in CONFIRM_ACTIONS: start, stop, restart, reload,
            enable, disable, mask, unmask, daemon-reload

ACTION_ALIASES maps colloquial spellings onto those canonical verbs before
either list is consulted, and the schema enum is built from all three sets, so
a value this tool accepts is a value it declares and vice versa. An action
outside the enum is refused by BaseTool.validate_arguments before the
dispatcher gate sees it.
"""

from __future__ import annotations

import logging
import re
import subprocess
from typing import Any

from intergen.interfaces.tool import BaseTool, MachineReach
from intergen.interfaces.types import RUN_OUTCOME_NOT_KNOWN, SafetyTier, ToolResult, ToolSchema

log = logging.getLogger(__name__)

# systemctl list-units prints a "N loaded units listed." footer — the
# authoritative total. Used as ground truth for the structured summary.
_UNIT_FOOTER_RE = re.compile(r"^\s*(\d+) loaded units listed", re.MULTILINE)
# Known LOAD-column values; a line whose 2nd column is one of these is a real
# unit row (filters the header/legend/footer out of the parse).
_LOAD_STATES = frozenset({"loaded", "not-found", "bad-setting", "error", "masked"})
# ACTIVE states in salient order — "failed" surfaces first after the counts
# because "are any services broken?" is the diagnostic question.
_ACTIVE_ORDER = (
    "failed", "active", "activating", "reloading",
    "deactivating", "inactive", "maintenance",
)
_UNIT_SAMPLE = 8        # unit names sampled into the summary
_FAILED_SAMPLE = 8      # failed-unit names named explicitly

# Colloquial → canonical InterGenOS systemd unit names. Users (and the 2B)
# routinely say "ssh", but the unit on InterGenOS is sshd.service — without this,
# `systemctl status ssh` returns "Unit ssh.service could not be found" and a
# legitimate "is ssh running?" deflects. Applied at the tool boundary so it
# covers BOTH the deterministic service-name resolver and the model's own
# tool-call argument. Only verified InterGenOS unit names belong here.
_SERVICE_ALIASES = {
    "ssh": "sshd",
    "apache": "httpd",
    "apache2": "httpd",
}


def summarize_service_list(content: str) -> str | None:
    """Build a concise, purely-factual model-facing summary of `systemctl
    list-units` output.

    The full listing is ~72 KB / 400+ unit rows — far too large for the local
    2B to ingest on the synthesis hop (same G3-22 failure mode as the package
    list: timeout, zero tokens). This returns a few-hundred-byte summary that
    leads with the exact unit count and the active/failed breakdown, then names
    any failed units (the diagnostic answer) and a small sample. The caller
    keeps the full listing as ToolResult.content for the user-facing transcript.

    Purely factual — no model-directed steering (that lives generically in
    LLMRouter._SYNTHESIS_RULES, its rule on counts, so it never leaks into the D-2 tool card,
    per the manage_packages exemplar refinement eca08d9b).

    Returns None when the output does not look like a `list-units` listing
    (unexpected format / error text) — the caller then leaves model_summary=None
    and the 4000-char floor in continue_after_tool_call still guards the model.
    """
    lines = content.splitlines()
    # Locate the column header ("UNIT LOAD ACTIVE SUB DESCRIPTION").
    header_idx = None
    for i, line in enumerate(lines):
        toks = line.split()
        if toks[:3] == ["UNIT", "LOAD", "ACTIVE"]:
            header_idx = i
            break
    if header_idx is None:
        return None

    states: dict[str, int] = {}
    failed: list[str] = []
    names: list[str] = []
    for line in lines[header_idx + 1:]:
        if not line.strip():
            break  # blank line terminates the unit block (before the Legend)
        toks = line.split()
        if toks and toks[0] == "●":  # leading status glyph on some rows
            toks = toks[1:]
        if len(toks) < 4 or toks[1] not in _LOAD_STATES:
            continue
        name, active = toks[0], toks[2]
        states[active] = states.get(active, 0) + 1
        if active == "failed":
            failed.append(name)
        if len(names) < _UNIT_SAMPLE:
            names.append(name)

    if not states:
        return None

    footer = _UNIT_FOOTER_RE.search(content)
    total = int(footer.group(1)) if footer else sum(states.values())

    ordered = [f"{states[s]} {s}" for s in _ACTIVE_ORDER if states.get(s)]
    ordered += [f"{n} {s}" for s, n in states.items()
                if s not in _ACTIVE_ORDER and n]
    breakdown = ", ".join(ordered)

    failed_note = ""
    if failed:
        shown = ", ".join(failed[:_FAILED_SAMPLE])
        extra = len(failed) - _FAILED_SAMPLE
        failed_note = f" Failed: {shown}{f' (+{extra} more)' if extra > 0 else ''}."

    sample = ", ".join(names)
    more = total - len(names)
    more_note = f" (+{more} more)" if more > 0 else ""
    return (
        f"{total} systemd units loaded: {breakdown}.{failed_note} "
        f"Sample: {sample}{more_note}."
    )

AUTO_ACTIONS = frozenset({
    "status", "is-active", "is-enabled", "is-failed",
    "list-units", "list-unit-files", "show", "cat",
    "list-timers", "list-sockets", "list-dependencies",
})

CONFIRM_ACTIONS = frozenset({
    "start", "stop", "restart", "reload", "enable", "disable",
    "mask", "unmask", "daemon-reload",
})

# The state-changing actions that act on a unit: every one but daemon-reload,
# which names none.
UNIT_CHANGING_ACTIONS = CONFIRM_ACTIONS - {"daemon-reload"}

# The actions that name no unit. Every other action reads or changes one unit
# and is refused without a name, before the dispatcher gate
# (validate_arguments) and again in execute().
ACTIONS_NAMING_NO_UNIT = frozenset({
    "list-units", "list-unit-files", "list-timers", "list-sockets",
    "daemon-reload",
})


# ── whether this machine's service manager knows a unit ─────────────────────
#
# THE MANAGER IS ASKED. A list kept here would be a guess about this machine;
# the service manager's own load state is its answer. Its names are
# case-sensitive and a person's are not ("restart networkmanager"), so a name it
# does not know as spelled is looked for again among its unit files with the
# case ignored, and the answer carries the manager's spelling. A read that fails
# is a failure, reported in words: it is never read as "no such unit", never as
# "known". Two callers ask: the router's argument builder, when it matches a
# service keyword clause, and this tool, before a state-changing call from any
# route reaches the review gate.
_SYSTEMCTL = "/usr/bin/systemctl"
_SERVICE_READ_TIMEOUT_SECONDS = 5
# How long one systemctl action may run: a privileged action waits on the
# person at the polkit dialog; any other is the manager's own work.
PRIVILEGED_ACTION_TIMEOUT_SECONDS = 120.0
ACTION_TIMEOUT_SECONDS = 30.0
# systemd's unit-name characters. A word outside them ("over?", "sshd*") is a
# glob to `systemctl show`, which answers a pattern that matches nothing with
# no output at all, so such a word is refused here as no unit name.
_UNIT_NAME_RE = re.compile(r"[A-Za-z0-9:_.@\\-]+")


def read_service_unit(name: str, *,
                      user_mode: bool = False) -> "tuple[str, str, str]":
    """Ask this machine's service manager whether it knows a unit by this name.

    Returns ``(state, unit, words)``:

      ("known", <the manager's name for the unit>, "")
      ("unknown", "", <why no unit was found, in words>)
      ("unreadable", "", <the failure, in words>)

    The exact name is asked first (``systemctl show``, which also knows
    instances, aliases and units of other types); only when the manager answers
    ``not-found`` are the service unit files listed and compared with the case
    ignored. An empty listing from a manager that answered is a failure, not a
    finding. ``user_mode`` asks the person's own service manager
    (``systemctl --user``), which is the one a user-mode call acts on.
    """
    manager = [_SYSTEMCTL, "--user"] if user_mode else [_SYSTEMCTL]
    shown_as = " ".join(manager)
    name = (name or "").strip()
    if not name:
        return "unknown", "", "no service was named"
    if not _UNIT_NAME_RE.fullmatch(name):
        return "unknown", "", f"{name!r} is not a unit name"
    try:
        shown = subprocess.run(
            [*manager, "show", "--property=LoadState", "--value", "--", name],
            capture_output=True, text=True, check=False,
            timeout=_SERVICE_READ_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError) as exc:
        return ("unreadable", "",
                f"the service manager could not be asked about {name!r} ({exc})")
    load_state = (shown.stdout or "").strip()
    if shown.returncode != 0 or not load_state:
        return ("unreadable", "",
                f"{shown_as} show exited {shown.returncode} without a load "
                f"state for {name!r}: {(shown.stderr or '').strip()[:200]!r}")
    if load_state != "not-found":
        return "known", name, ""
    try:
        listed = subprocess.run(
            [*manager, "list-unit-files", "--type=service", "--no-legend",
             "--no-pager"],
            capture_output=True, text=True, check=False,
            timeout=_SERVICE_READ_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError) as exc:
        return ("unreadable", "",
                f"the service manager's unit files could not be listed ({exc})")
    files = [line.split()[0] for line in (listed.stdout or "").splitlines()
             if line.split()]
    if listed.returncode != 0 or not files:
        return ("unreadable", "",
                f"{shown_as} list-unit-files exited {listed.returncode} with "
                f"{len(files)} unit files: "
                f"{(listed.stderr or '').strip()[:200]!r}")
    suffixed = name.lower().endswith(".service")
    wanted = name.lower() if suffixed else name.lower() + ".service"
    matches = sorted({f for f in files if f.lower() == wanted})
    if len(matches) == 1:
        return ("known",
                matches[0] if suffixed else matches[0][:-len(".service")], "")
    if matches:
        return ("unknown", "",
                f"more than one unit is named {name!r} with the case ignored: "
                f"{', '.join(matches)}")
    return "unknown", "", f"the service manager knows no unit named {name!r}"

# Colloquial → canonical systemctl verb, the action-level twin of
# _SERVICE_ALIASES above. Added 2026-08-12 for a measured defect: asked to list
# services, the model called this tool with action "list". manage_packages
# already accepts "list" as a read, so the two sibling tools disagreed on the
# spelling of the most basic query — and "list" is a verb systemd itself does
# not have ("Unknown command verb 'list'"). Because the action matched neither
# AUTO_ACTIONS nor CONFIRM_ACTIONS it took the unrecognised-action default of
# CONFIRM, which on this pkexec-escalating tool becomes the privileged tier, so
# a read raised an administrator-approval prompt for a command that could not
# have run.
#
# This map is an explicit, audited allowlist in the same shape as AUTO_ACTIONS:
# each entry names one canonical verb this tool already supports. Normalisation
# happens before classification, so an alias for a read classifies as a read.
# It is deliberately NOT a fuzzy matcher — an action outside the schema enum is
# still refused by validate_arguments rather than guessed at.
ACTION_ALIASES = {
    "list": "list-units",
    "list-services": "list-units",
    "list-files": "list-unit-files",
}


def canonical_action(action: object) -> str:
    """The canonical systemctl verb for a caller-supplied action string.

    Pure and total: anything unrecognised is returned unchanged (as a string)
    so classification and validation still see exactly what was asked for.
    """
    text = str(action or "").strip()
    return ACTION_ALIASES.get(text, text)


def runs_on_the_users_own_manager(arguments: dict[str, Any]) -> bool:
    """Whether this call acts on the person's own service manager
    (``systemctl --user``). The builder adds --user on exactly this answer and
    the registry routes on it, so the two cannot disagree about whose manager
    the act changes."""
    return bool(arguments.get("user_mode", False))


def daemon_reload_naming_a_unit(arguments: dict[str, Any]) -> str | None:
    """The refusal for a daemon-reload that names a unit, or None. systemctl's
    daemon-reload takes no unit: a card that read "reload sshd" would ask a
    person to approve an act that systemctl then refuses, or one that reloads
    every unit file. Pure: the service manager is not asked."""
    service = arguments.get("service", "")
    if canonical_action(arguments.get("action", "")) != "daemon-reload" \
            or not service:
        return None
    return ("'daemon-reload' reloads the service manager's configuration and "
            "names no service; nothing was proposed — to reload "
            f"{service!r} itself, ask for its reload")


def canonical_service(service: object) -> str:
    """The unit name the tool acts on: a colloquial name mapped to the real
    InterGenOS unit (ssh -> sshd), a trailing ".service" and any case tolerated
    for the alias; any other name passed through unchanged."""
    text = str(service or "")
    if not text:
        return text
    return _SERVICE_ALIASES.get(text.lower().removesuffix(".service"), text)


class ManageServicesTool(BaseTool):
    """Manage systemd services via systemctl."""

    # systemctl acts on this machine's service managers.
    leaves_the_machine = MachineReach.NEVER

    @property
    def name(self) -> str:
        return "manage_services"

    @property
    def description(self) -> str:
        return (
            "Manage systemd SERVICES on this system: check status, start, "
            "stop, enable, or disable a named service. Status queries run "
            "automatically; state changes require confirmation. Use this only "
            "for systemd services — not for software packages (use "
            "manage_packages) or arbitrary shell commands (use run_command)."
        )

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        # Every value this tool actually accepts, including
                        # the read-only verbs it always supported but never
                        # declared (is-failed, list-timers, …) and the aliases
                        # in ACTION_ALIASES. The enum is now enforced by
                        # BaseTool.validate_arguments, so a declared value must
                        # work and a working value must be declared.
                        "enum": sorted(
                            AUTO_ACTIONS | CONFIRM_ACTIONS
                            | set(ACTION_ALIASES)
                        ),
                        "description": "The systemctl action to perform.",
                    },
                    "service": {
                        "type": "string",
                        "description": "Service name (e.g., 'sshd', 'NetworkManager'). Required for most actions.",
                    },
                    "user_mode": {
                        "type": "boolean",
                        "description": "Use --user flag for user-level services.",
                        "default": False,
                    },
                },
                "required": ["action"],
            },
            safety_tier=SafetyTier.CONFIRM,
        )

    # The service manager's answer about a name; a seam so a case can stand in
    # for this machine's manager (see read_service_unit).
    _read_service_unit = staticmethod(read_service_unit)

    def validate_arguments(self, arguments: dict[str, Any]) -> str | None:
        """The structural checks, then one this tool holds for every route: a
        state-changing action names a unit this machine's service manager knows,
        spelled as the manager spells it.

        A review card for a restart that names no service, or names a unit this
        machine does not have, asks a person to approve something they cannot
        judge, and approving it runs nothing they asked for. The router stops
        proposing such a change from a keyword match, but the model's own tool
        turn reaches this tool directly: measured, "start over" drew a restart
        with no service named. So the call is refused here, in words, before
        the dispatcher gate and the review card. A read-only action is not
        asked about: "Unit over.service could not be found" is a true answer to
        a status question. A read that names no unit at all is refused here
        too, in words: the tool reads nothing without a name, so a dispatch
        could only answer the question with its own refusal.
        """
        error = super().validate_arguments(arguments)
        if error:
            return error
        action = canonical_action(arguments.get("action", ""))
        service = arguments.get("service", "")
        if action not in UNIT_CHANGING_ACTIONS:
            refusal = daemon_reload_naming_a_unit(arguments)
            if refusal:
                return refusal
            if action in ACTIONS_NAMING_NO_UNIT:
                return None
            if service is None or (isinstance(service, str)
                                   and not service.strip()):
                return (f"'{action}' asks about a service and names none; "
                        f"nothing was run — say which service to ask about")
            if not isinstance(service, str):
                return f"'{action}' needs a service name, not {service!r}"
            return None
        if not isinstance(service, str):
            return f"'{action}' needs a service name, not {service!r}"
        service = canonical_service(service)
        if not service.strip():
            return (f"'{action}' changes a service and names none; nothing was "
                    f"proposed — say which service to {action}")
        state, unit, words = self._read_service_unit(
            service, user_mode=runs_on_the_users_own_manager(arguments))
        if state == "known" and unit == service:
            return None
        if state == "known":
            return (f"the service manager has no unit named {service!r}; it "
                    f"has {unit!r}, so nothing was proposed")
        if state == "unknown":
            return (f"'{action}' names no unit this machine has, so nothing was "
                    f"proposed: {words}")
        return (f"'{action} {service}' was not proposed because the service "
                f"manager could not be read: {words}")

    def classify_safety(self, arguments: dict[str, Any]) -> SafetyTier:
        """Classify based on the action.

        Aliases are canonicalised FIRST so a colloquial spelling of a read is
        classified as the read it resolves to — the same string execute() will
        run. An action this tool does not define still returns CONFIRM, but it
        no longer reaches this method: validate_arguments refuses an
        out-of-enum value before the dispatcher gate is consulted.
        """
        action = canonical_action(arguments.get("action", ""))
        if action in AUTO_ACTIONS:
            return SafetyTier.AUTO
        if action in CONFIRM_ACTIONS:
            return SafetyTier.CONFIRM
        return SafetyTier.CONFIRM

    def run_bound_s(self, arguments: dict[str, Any]) -> float | None:
        # A privileged action blocks on the interactive polkit dialog, so the
        # person is given time to authenticate (execute's systemctl wait).
        is_privileged = (canonical_action(arguments.get("action", ""))
                         in CONFIRM_ACTIONS
                         and not runs_on_the_users_own_manager(arguments))
        return (PRIVILEGED_ACTION_TIMEOUT_SECONDS if is_privileged
                else ACTION_TIMEOUT_SECONDS)

    def build_command(self, arguments: dict[str, Any]) -> list[str] | None:
        """THE builder: the systemctl command line this call runs, or None when
        it names no act this tool can run. Every consent surface describes the
        call from this argv, so a card shows the unit the manager is asked
        about (sshd, not ssh) and --user when the person's own manager acts.

        Colloquial unit names are canonicalized to the real InterGenOS unit
        (ssh -> sshd); daemon-reload names no unit, whatever was passed.
        """
        action = canonical_action(arguments.get("action", ""))
        service = canonical_service(arguments.get("service", ""))
        if not action:
            return None
        # Most actions require a service name
        if action not in ACTIONS_NAMING_NO_UNIT and not service:
            return None
        cmd = ["systemctl"]
        if runs_on_the_users_own_manager(arguments):
            cmd.append("--user")
        cmd.append(action)
        if service and action != "daemon-reload":
            cmd.append(service)
        return cmd

    def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Execute the systemctl action."""
        action = canonical_action(arguments.get("action", ""))
        service = canonical_service(arguments.get("service", ""))
        user_mode = runs_on_the_users_own_manager(arguments)

        # A call refused here ran nothing: told in its own words, never
        # narrated as a run that errored.
        if not action:
            return ToolResult(
                call_id="", name=self.name,
                content="Error: no action specified", success=False,
                executed=False, outcome="invalid_arguments",
                refusal="no service action was given",
            )

        cmd = self.build_command(arguments)
        if cmd is None:
            # Most actions require a service name
            return ToolResult(
                call_id="", name=self.name,
                content=f"Error: '{action}' requires a service name",
                success=False,
                executed=False, outcome="invalid_arguments",
                refusal=(f"{action!r} needs a service name, and none was "
                         f"given"),
            )

        log.info("Service operation: %s %s%s",
                 action, service or "(all)",
                 " (user mode)" if user_mode else "")

        # State-changing actions on a SYSTEM service are privileged, but we do
        # NOT use `sudo`: the daemon runs in the user's session with no tty, so
        # `sudo` cannot prompt and would simply fail. Instead we run `systemctl`
        # as the user — systemd's own D-Bus path then raises PolicyKit's native
        # authentication dialog in the session ("Authenticate to manage system
        # services"). That is the OS-enforced AUTH-PROMPT of the gating model
        # (docs/security/intergen-gating-model.md §5): the consent block records
        # the user's intent, and polkit performs the actual privilege grant.
        # User-mode (`--user`) services belong to the user and need no
        # elevation: the registry runs such a call here, in the person's own
        # process, never through the privileged runner, where --user would
        # reach root's manager instead of theirs (tool_registry
        # _classify_risk_tier).
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True,
                timeout=self.run_bound_s(arguments),
            )
            output_parts = []
            if result.stdout:
                output_parts.append(result.stdout.rstrip())
            if result.stderr:
                output_parts.append(f"[stderr] {result.stderr.rstrip()}")

            content = "\n".join(output_parts) if output_parts else "(no output)"

            # systemctl status returns exit code 3 for inactive services —
            # that's informational, not an error
            success = result.returncode == 0
            if action in ("status", "is-active", "is-enabled", "is-failed"):
                success = True  # informational queries always "succeed"

            # G3-22 structured returns: `list-units` is the ~72 KB/400+-row dump
            # that times out the 2B on synthesis (same class as manage_packages
            # list). Hand the MODEL a concise count-led summary; the USER keeps
            # the full listing in `content`. Other actions (status/show/cat) are
            # already small/salient → model_summary stays None (pass-through).
            model_summary = None
            if action == "list-units" and success:
                model_summary = summarize_service_list(content)

            return ToolResult(
                call_id="", name=self.name,
                content=content,
                success=success,
                model_summary=model_summary,
            )
        except subprocess.TimeoutExpired:
            return ToolResult(
                call_id="", name=self.name,
                content=f"systemctl {action} timed out after 30 seconds",
                success=False,
                # The wait ended; the service manager's own job goes on.
                outcome=RUN_OUTCOME_NOT_KNOWN,
            )
        except OSError as e:
            return ToolResult(
                call_id="", name=self.name,
                content=f"Failed to execute systemctl: {e}",
                success=False,
            )
