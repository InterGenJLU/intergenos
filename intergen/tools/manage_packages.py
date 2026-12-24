# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Package management via pkm — InterGenOS's native package manager.

pkm may not be installed yet (it's being promoted from build tool to
system tool). This module gracefully handles its absence and provides
clear feedback when pkm isn't available.

Safety tiers:
  auto    — list, search, info, verify
  confirm — install, remove, update

The schema's enum, the builder, the tier tables below and the router's mapping
name ONE set of actions. "upgrade" and "uninstall" are not actions of this
tool: the router maps those words onto update and remove, and an action
outside the enum is refused before any review card (validate_arguments).
"""

from __future__ import annotations

import json
import logging
import os
import re
import shlex
import shutil
import signal
import subprocess
import time
from typing import Any

from intergen import http_deadline
from intergen.interfaces.tool import BaseTool, MachineReach
from intergen.interfaces.types import RUN_NOT_FINISHED, SafetyTier, ToolResult, ToolSchema

#: The package manager as the system ships it. A MUTATION names this path
#: rather than resolving "pkm" through PATH: this branch runs as root, and a
#: root process that resolves a bare program name is trusting whatever PATH
#: happens to say. Read-only actions run as the user and keep using the
#: resolved path, because there is no privilege there to misplace.
PKM_VENDOR_PATH = "/usr/bin/pkm"

#: Actions that change the system. These are exactly the actions that reach
#: this tool through the privileged dispatcher, and the only ones the root
#: invariant below applies to.
MUTATING_SUBCOMMANDS = ("install", "remove", "update")

#: Every action this tool takes, in the order its schema lists them.
ACTIONS = ("list", "search", "info", "install", "remove", "verify", "update")

#: The generic nouns a person names a program's kind with ("the firefox app"),
#: which a search drops: no package's name is one of these words.
_GENERIC_PROGRAM_NOUNS = frozenset({
    "app", "apps", "application", "applications", "program", "programs"})

#: How long pkm's upgrade may run before this tool stops it. An upgrade of every
#: package is the longest act here, so it is bounded by the privileged dispatch
#: unit's own ceiling (tool_registry._DISPATCH_UNIT_MAX_SECONDS, 900 s) less the
#: index refresh's 120 s and 60 s for the dispatcher's own work, so this
#: tool's bound never fires after the unit's.
COMMAND_TIMEOUT_SECONDS = 120
UPGRADE_TIMEOUT_SECONDS = 720


def _command_timeout(cmd: list[str]) -> int:
    return (UPGRADE_TIMEOUT_SECONDS if cmd[1:2] == ["upgrade"]
            else COMMAND_TIMEOUT_SECONDS)

#: How execute names each command of a sequence above that command's own
#: output, and the commands a failed one left unrun after it. The record of
#: what ran reads both (conversation_state.ConversationState.record_execution),
#: so each command's output is kept as that command's and no other's.
SEQUENCE_COMMAND_LINE = "$ "
SEQUENCE_NOT_RUN = "Not run, because the command above failed: "

#: How often a running mutation looks at whether the person stopped it.
STOP_POLL_SECONDS = 0.2

#: pkm's last line when a TERM stopped it (pkm/stop.py STOPPED_PREFIX), the
#: verbs its account uses, and what a package or repository name may be.
PKM_STOPPED_PREFIX = "pkm stopped: "
_PKM_VERBS = frozenset({"installed", "removed", "upgraded", "refreshed"})
_PKM_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9+._@-]{0,127}$")
_ACTION_VERB = {"install": "installed", "remove": "removed", "update": "upgraded"}


# What an install brings, read before its card and carried in the call beside
# what was asked (tool_registry.with_install_plan): the card lists it, the
# approval is given for it (the token is over the arguments), and pkm is handed
# it in this variable and installs that list or nothing (pkm/cli.py,
# _only_the_install_approved).
INSTALL_PLAN = "install_plan"
APPROVED_INSTALL_ENV = "PKM_APPROVED_INSTALL"
#: pkm's exit status for an install it did not begin because its list is not
#: that one (pkm/cli.py, EXIT_NOT_AS_APPROVED).
NOT_AS_APPROVED = 4


def _with_the_approved_list(arguments: dict[str, Any]) -> dict[str, str]:
    """pkm's environment for an install. A call that carries no list was
    approved for the package it names, and for that one alone."""
    approved = (arguments.get(INSTALL_PLAN) or {}).get("packages")
    if approved is None:
        approved = {str(arguments.get("package", "") or "").strip(): None}
    return {**os.environ, APPROVED_INSTALL_ENV: json.dumps(approved)}


def _run_stoppable(cmd: list[str], timeout: int, action, **how) -> tuple[subprocess.CompletedProcess, bool]:
    """Run one pkm command of a mutation, looking at the person's Stop
    (action.stopped()) every STOP_POLL_SECONDS. Once it is set pkm is sent ONE
    TERM, which it holds as pkm/stop.py says: it stops at its next point
    between packages, never inside a package's write, and says what it did.
    It is then waited for. Returns the completed process and whether the TERM
    was sent. At the command's own limit pkm is killed, as subprocess.run's
    timeout does."""
    child = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, **how)
    deadline = time.monotonic() + timeout
    termed = False
    while True:
        try:
            out, err = child.communicate(timeout=STOP_POLL_SECONDS)
            break
        except subprocess.TimeoutExpired:
            pass
        if not termed and action.stopped():
            child.send_signal(signal.SIGTERM)
            termed = True
        if time.monotonic() >= deadline:
            child.kill()
            child.communicate()
            raise subprocess.TimeoutExpired(cmd, timeout)
    return subprocess.CompletedProcess(cmd, child.returncode, out, err), termed


def _pkm_stop_account(stdout: str) -> dict | None:
    """pkm's own account of a stopped command, its last line, checked: the
    verbs pkm's, every name a package or repository name. None when there is
    none or it is not that shape."""
    last = (stdout or "").rstrip("\n").rpartition("\n")[2]
    if not last.startswith(PKM_STOPPED_PREFIX):
        return None
    try:
        account = json.loads(last[len(PKM_STOPPED_PREFIX):])
    except ValueError:
        return None
    if not isinstance(account, dict):
        return None

    def names(value):
        return isinstance(value, list) and all(
            isinstance(name, str) and _PKM_NAME_RE.match(name) for name in value)

    verb, also, finished = account.get("verb"), account.get("also"), account.get("finished")
    if (verb not in _PKM_VERBS or not names(account.get("done"))
            or not names(account.get("not_done")) or not isinstance(also, dict)
            or not all(other in _PKM_VERBS and names(listed) for other, listed in also.items())
            or not (finished is None or names([finished]))):
        return None
    return {"verb": verb, "done": account["done"], "also": also,
            "not_done": account["not_done"], "finished": finished}


def _account_words(account: dict) -> str:
    """The facts of pkm's account, in its own order. No time is said."""
    verb = account["verb"]
    words = []
    if account["finished"]:
        words.append(f"{account['finished']} was being written when the stop came, "
                     f"and was finished.")
    words.append(f"{verb.capitalize()}: {', '.join(account['done'])}." if account["done"]
                 else f"Nothing was {verb}.")
    for other, listed in account["also"].items():
        words.append(f"{other.capitalize()}: {', '.join(listed)}.")
    if account["not_done"]:
        words.append(f"Not {verb}: {', '.join(account['not_done'])}.")
    return " ".join(words)


#: A pkm that ended after the stop and did not say what it had done.
NO_ACCOUNT_WORDS = ("pkm ended after the stop without its account of what it had done, "
                    "so what it changed is not known here.")


def pkm_stop_words(stdout: str) -> str | None:
    """What a stopped pkm says it did and did not do, or None without its account."""
    account = _pkm_stop_account(stdout)
    return None if account is None else _account_words(account)


def _stopped_words(commands: list[list[str]], index: int, verb: str, *,
                   began: bool, account: dict | None = None, returncode: int = 0) -> str:
    """What the person's Stop left done and not done, from the command it came
    in (`index`; `began` False when that command was not started)."""
    refreshed_first = len(commands) > 1 and commands[0][1:2] == ["sync"]
    if not began:
        if index == 0:
            return f"pkm was not started, so nothing was {verb}."
        return "The package index was refreshed. The upgrade was not begun, so nothing was upgraded."
    told = (_account_words(account) if account is not None else
            f"pkm ended after the stop without its account of what it had done "
            f"(exit status {returncode}), so what it changed is not known here.")
    if refreshed_first and index == 0:
        return (f"The package index refresh was stopped. {told} "
                f"The upgrade was not begun, so nothing was upgraded.")
    if refreshed_first:
        return f"The package index was refreshed. {told}"
    return told

log = logging.getLogger(__name__)

# Subcommands that are read-only
AUTO_SUBCOMMANDS = frozenset({"list", "search", "info", "verify"})

# Subcommands that modify the system
CONFIRM_SUBCOMMANDS = frozenset(MUTATING_SUBCOMMANDS)

# Header pkm prints for a package listing, e.g. "  Installed packages (824):"
# (pkm/cli.py cmd_list). The count lives in the parens — the most-asked
# question is "how many?", so it leads the model summary.
_LIST_HEADER_RE = re.compile(
    r"^\s*(?P<kind>\w[\w ]*?) packages \((?P<count>\d+)\):", re.MULTILINE
)
# An entry line of that listing (pkm/cli.py _print_pkg_entry): four spaces, the
# name, two spaces, the version, then [tier] and a status. The package's
# description follows it on lines indented eight, and is never an entry.
_LIST_ENTRY_RE = re.compile(r"^ {4}(?P<name>[A-Za-z0-9][\w+.@-]*) {2,}\S")
# How many package names to sample into the model summary.
_LIST_SAMPLE = 10


def summarize_package_list(content: str) -> str | None:
    """Build a concise model-facing summary of a `pkm list` dump.

    pkm prints a header line carrying the exact count, then one entry line
    per package, "name  version  [tier]" indented four, with the package's
    description word-wrapped beneath it, indented eight (pkm/cli.py cmd_list).
    The full dump is ~42 KB for 824 packages — far too large for the local
    2B to ingest on the synthesis hop (G3-22: 319 s, zero tokens). This
    returns a few-hundred-byte summary that leads with the exact count and a
    small name sample, so the model can answer "how many packages?" fast and
    state the count exactly. The caller keeps the full dump as ToolResult
    .content for the user-facing transcript.

    Returns None when the output does not look like a pkm listing (unexpected
    format / error text) — the caller then leaves model_summary=None and the
    4000-char floor in continue_after_tool_call still guards the model.
    """
    header = _LIST_HEADER_RE.search(content)
    if header is None:
        return None
    kind = header.group("kind").strip().lower()
    count = int(header.group("count"))

    # One name per entry line. A description line is indented deeper and its
    # first word is no package: sampling it handed the model "Python",
    # "Library" and "Access" as installed packages, five of the ten names on
    # an 877-package list (2026-11-04), beside a count note that claimed them.
    names: list[str] = []
    for line in content.splitlines():
        entry = _LIST_ENTRY_RE.match(line)
        if entry:
            names.append(entry.group("name"))
            if len(names) >= _LIST_SAMPLE:
                break

    sample = ", ".join(names)
    more = count - len(names)
    more_note = f" (+{more} more)" if more > 0 else ""
    # Purely factual, salient-first — clean for BOTH the model synthesis AND the
    # user-facing tool card that displays this line (D-2). The "report counts
    # exactly / don't enumerate long lists / full output already shown to the
    # user" steering lives generically in LLMRouter._SYNTHESIS_RULES (its rule on counts),
    # so it is NOT repeated here where it would leak model plumbing into the UI.
    return f"{count} {kind} packages. Sample: {sample}{more_note}."


class ManagePackagesTool(BaseTool):
    """Manage packages via pkm (InterGenOS package manager)."""

    # Its action decides (leaves_with).
    leaves_the_machine = MachineReach.BY_ARGUMENTS

    def leaves_with(self, arguments: dict[str, Any]) -> bool:
        """The four readings act on this machine alone: search and info read the package
        index kept here, and none of the four refreshes it, not even an old or a missing one
        (test_a_package_reading_is_made_on_the_ask.py records every connection each tries).
        install and update reach the package mirror. remove changes this machine, and any
        other action, or none, is not read here: each counts as a call that leaves."""
        return arguments.get("action") not in AUTO_SUBCOMMANDS

    @property
    def name(self) -> str:
        return "manage_packages"

    @property
    def description(self) -> str:
        return (
            "Manage installed SOFTWARE PACKAGES (applications and libraries) on "
            "this system using pkm. Supports: list, search, info, install, "
            "remove, verify, update — all operating on software packages ONLY. "
            "update refreshes the package index (pkm sync) and then upgrades "
            "every installed package that has a newer build (pkm upgrade --all), "
            "or only the package named. This does NOT list printers, hardware, "
            "devices, services, or files; for any of those, use run_command "
            "instead. Install, remove and update require user confirmation."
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
                        "enum": list(ACTIONS),
                        "description": "Package operation to perform.",
                    },
                    "package": {
                        "type": "string",
                        "description": (
                            "Package name (required for install/remove/info/"
                            "verify; with update, only that package is "
                            "upgraded)."),
                    },
                    "query": {
                        "type": "string",
                        "description": "Search query (for search action).",
                    },
                },
                "required": ["action"],
            },
            safety_tier=SafetyTier.CONFIRM,
        )

    def validate_arguments(self, arguments: dict[str, Any]) -> str | None:
        """The structural checks, then the one the builder holds: an action that
        needs a package or a query and names none is refused here, in words,
        before the dispatcher gate and before any review card. A card for an
        install that names no package asks a person to approve something that
        would then refuse to run."""
        error = super().validate_arguments(arguments)
        if error:
            return error
        if self.build_commands(arguments, pkm="pkm") is not None:
            return None
        action = str(arguments.get("action", "") or "")
        if action == "search":
            return ("'search' needs a query; nothing was run — say what to "
                    "search for")
        return (f"'{action}' needs a package name (the 'package' argument); "
                f"nothing was proposed — say which package to {action}")

    def classify_safety(self, arguments: dict[str, Any]) -> SafetyTier:
        """Classify based on the action subcommand."""
        action = arguments.get("action", "")
        if action in AUTO_SUBCOMMANDS:
            return SafetyTier.AUTO
        if action in CONFIRM_SUBCOMMANDS:
            return SafetyTier.CONFIRM
        return SafetyTier.CONFIRM

    def run_bound_s(self, arguments: dict[str, Any]) -> float | None:
        # Each command of the call's sequence under its own limit, in turn.
        commands = self.build_commands(arguments)
        if not commands:
            return None
        return float(sum(_command_timeout(cmd) for cmd in commands))

    def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Execute the package management action."""
        action = arguments.get("action", "")
        package = arguments.get("package", "")
        log.info("Package operation: %s %s", action, package or "(all)")
        query = arguments.get("query", "")

        # THE ROOT INVARIANT (added 2026-08-24).
        #
        # A mutating action arrives here only after the privileged dispatcher
        # has carried it across the boundary once and verified the approval
        # token, so this code is running as root. That used to be guaranteed by
        # construction — the builder assembled ["pkexec", "pkm", ...] and the
        # transition happened here. That construction was removed because it
        # bought a second crossing with no PolicyKit action and no token; what
        # it left behind was an ASSUMPTION stated in a comment.
        #
        # This is that assumption turned into a check. If a mutating action
        # reaches this tool without root, the honest outcome is a refusal that
        # says so — not an unprivileged `pkm install` whose failure the user has
        # to decode. Read-only actions are deliberately outside the invariant:
        # they classify AUTO, run as the user by design, and reading your own
        # machine's state needs no privilege.
        if action in MUTATING_SUBCOMMANDS and os.geteuid() != 0:
            return ToolResult(
                call_id="", name=self.name,
                content=(
                    f"the package action '{action}' changes the system and must "
                    f"run as root, but this process is running as uid "
                    f"{os.geteuid()} (checked). It was not attempted. A "
                    f"state-changing package action reaches this tool through "
                    f"the privileged dispatcher, which is what makes it root; "
                    f"arriving here without that means the dispatch path was "
                    f"bypassed."
                ),
                success=False,
                # Nothing was attempted: told in the refusal's own words,
                # never narrated as a run that errored.
                executed=False,
                outcome="not_started",
                refusal=(f"the package action '{action}' changes the system "
                         f"and must run as root, but this process is running "
                         f"as uid {os.geteuid()} (checked), so it was not "
                         f"attempted"),
            )

        # Which pkm to run. A mutation names the vendor path; a read-only action
        # resolves it. See PKM_VENDOR_PATH.
        if action in MUTATING_SUBCOMMANDS:
            pkm_path = PKM_VENDOR_PATH
            if not (os.path.isfile(pkm_path) and os.access(pkm_path, os.X_OK)):
                return ToolResult(
                    call_id="", name=self.name,
                    content=(
                        f"the package manager is not present as an executable "
                        f"at {pkm_path} (checked), so '{action}' was not "
                        f"attempted."
                    ),
                    success=False,
                    executed=False,
                    outcome="unavailable",
                    refusal=(f"the package manager is not present as an "
                             f"executable at {pkm_path} (checked), so "
                             f"'{action}' was not attempted"),
                )
        else:
            pkm_path = shutil.which("pkm")
            if pkm_path is None:
                return ToolResult(
                    call_id="", name=self.name,
                    content=(
                        "pkm is not installed on this system yet. "
                        "pkm is this system's native package manager — it needs to "
                        "be promoted from build tool to system tool before package "
                        "management is available."
                    ),
                    success=False,
                    executed=False,
                    outcome="unavailable",
                    refusal=("pkm, this system's package manager, is not "
                             "installed here yet, so nothing was looked up"),
                )

        # Build the pkm commands: the one builder every consent surface
        # describes, so what runs here is what the person approved.
        commands = self.build_commands(arguments, pkm=pkm_path)
        if commands is None:
            return ToolResult(
                call_id="", name=self.name,
                content=f"Invalid action or missing parameters for '{action}'",
                success=False,
                executed=False,
                outcome="invalid_arguments",
                refusal=("no package command can be built from what was asked "
                         "(an action the tool does not have, or a package "
                         "name missing)"),
            )

        # A mutation runs as root under the privileged runner, as a started
        # action whose stopped() is the person's Stop (privileged_dispatch):
        # once it is set nothing new begins, and the pkm running is handed it.
        started = (http_deadline.current_action()
                   if action in MUTATING_SUBCOMMANDS else None)
        verb = _ACTION_VERB.get(action, "changed")
        output_parts: list[str] = []
        returncode = 0
        how = {"env": _with_the_approved_list(arguments)} if action == "install" else {}
        for index, cmd in enumerate(commands):
            if started is not None and started.stopped():
                return self._stopped(output_parts, _stopped_words(
                    commands, index, verb, began=False), executed=index > 0)
            timeout = _command_timeout(cmd)
            # A command of a sequence is named above its own output, so the
            # refresh's lines are never read as the upgrade's.
            if len(commands) > 1:
                output_parts.append(SEQUENCE_COMMAND_LINE + shlex.join(cmd))
            termed = False
            try:
                if started is not None:
                    result, termed = _run_stoppable(cmd, timeout, started, **how)
                else:
                    result = subprocess.run(
                        cmd, capture_output=True, text=True, timeout=timeout, **how,
                    )
            except subprocess.TimeoutExpired:
                output_parts.append(
                    f"pkm {cmd[1]} timed out after {timeout} seconds")
                return ToolResult(
                    call_id="", name=self.name,
                    content="\n".join(output_parts), success=False,
                    outcome=RUN_NOT_FINISHED,
                )
            except OSError as e:
                output_parts.append(f"Failed to execute pkm: {e}")
                return ToolResult(
                    call_id="", name=self.name,
                    content="\n".join(output_parts), success=False,
                )
            if result.stdout:
                output_parts.append(result.stdout)
            if result.stderr:
                output_parts.append(f"[stderr] {result.stderr}")
            if result.returncode != 0:
                output_parts.append(f"[exit code: {result.returncode}]")
            if how and result.returncode == NOT_AS_APPROVED:
                # Nothing was begun: told in pkm's own words, never narrated
                # as a run that failed.
                return ToolResult(
                    call_id="", name=self.name, content="\n".join(output_parts),
                    success=False, executed=False, outcome="not_started",
                    refusal=" ".join((result.stderr or "").split())
                    .removeprefix("✗ ").removeprefix("error: "))
            if termed:
                # pkm stopped at a point of its own and said what it did; one
                # that ran to its end before any point reads as finished.
                account = _pkm_stop_account(result.stdout)
                if account is not None or result.returncode != 0:
                    return self._stopped(output_parts, _stopped_words(
                        commands, index, verb, began=True, account=account,
                        returncode=result.returncode), executed=True)
            returncode = result.returncode
            if returncode != 0 and index + 1 < len(commands):
                # The upgrade does not run on an index the refresh failed to
                # read: the sequence stops at the first failure, and says so.
                skipped = " && ".join(shlex.join(c) for c in commands[index + 1:])
                output_parts.append(SEQUENCE_NOT_RUN + skipped)
                break

        content = "\n".join(output_parts) if output_parts else "(no output)"
        # G3-22 real fix: `list` returns the full ~42 KB/824-package dump,
        # which times out the 2B on synthesis. Hand the MODEL a concise
        # structured summary (count + sample); the USER keeps the full
        # `content` unchanged. Other actions (info/search/verify) are
        # already small/salient → model_summary stays None (pass-through).
        model_summary = None
        if action == "list" and returncode == 0:
            model_summary = summarize_package_list(content)
        return ToolResult(
            call_id="", name=self.name,
            content=content,
            success=returncode == 0,
            model_summary=model_summary,
        )

    def _stopped(self, output_parts: list[str], words: str, *, executed: bool) -> ToolResult:
        """The person's Stop ended the mutation: the words are its refusal."""
        return ToolResult(
            call_id="", name=self.name,
            content="\n".join(output_parts + [words]),
            success=False, executed=executed, outcome="stopped", refusal=words,
        )

    @staticmethod
    def program_for(action: str) -> str:
        """The pkm an action runs: the vendor path for a mutation, the resolved
        one for a read (see PKM_VENDOR_PATH)."""
        if action in MUTATING_SUBCOMMANDS:
            return PKM_VENDOR_PATH
        return shutil.which("pkm") or "pkm"

    def build_commands(self, arguments: dict[str, Any],
                       pkm: str | None = None) -> list[list[str]] | None:
        """THE builder: the pkm command lines this call runs, in order, or None
        when the arguments name no act this tool can run.

        `pkm` is the program to invoke; by default the one program_for names.
        It is a parameter so the mutating and read-only paths can differ in
        WHICH pkm they name without this builder deciding privilege policy, and
        so a description can name it the way the person would type it.

        Every consent surface describes the call from this list (one command
        line per entry, joined with &&), so the card, the handoff, the dialogs
        and the model's guard can only show what runs.
        """
        action = str(arguments.get("action", "") or "")
        package = str(arguments.get("package", "") or "").strip()
        query = str(arguments.get("query", "") or "").strip()
        if pkm is None:
            pkm = self.program_for(action)
        if action == "list":
            return [[pkm, "list"]]
        elif action == "search":
            # The kind of program a person names is no part of its name: pkm
            # searched "firefox app", matched nothing, and the answer said
            # Firefox was absent with firefox 140.9.0esr installed (measured
            # on the 9B, 2026-11-03). The generic nouns go before the search.
            query = " ".join(word for word in query.split()
                             if word.lower() not in _GENERIC_PROGRAM_NOUNS)
            if not query:
                return None
            return [[pkm, "search", query]]
        elif action in ("info", "verify"):
            if not package:
                return None
            return [[pkm, action, package]]
        # State-changing package actions need root, and by the time this builder
        # runs they already HAVE it. manage_packages is on the privileged
        # allowlist and these actions classify CONFIRM, so the dispatcher routes
        # them through the transient unit -> pkexec -> the privileged runner ->
        # the root-side dispatcher, which verifies the human-approval token
        # before calling execute(). This code is running as root inside that
        # dispatcher.
        #
        # Decided 2026-08-24: build no second privilege transition here. It used
        # to construct ["pkexec", "pkm", ...], which bought nothing and cost a
        # crossing that had no PolicyKit action of its own, carried no approval
        # token binding it to what the person approved, and ran from the
        # environment the runner deliberately scrubbed — so it could not have
        # raised a prompt anyone could answer even if it tried. One approval,
        # one crossing, one gate.
        #
        # The read-only actions above (list/search/info/verify) never reach the
        # privileged path at all: they classify AUTO and run as the user, which
        # is correct — reading your own machine's state changes nothing.
        elif action in ("install", "remove"):
            if not package:
                return None
            # --yes, because the consent is already given and bound: the
            # person approved this exact action in the assistant's dialog and
            # the approval token carries it to the runner. The command then
            # runs with no terminal attached, where pkm refuses a removal, and
            # an install that pulls in more than the package named, unless
            # --yes says the question has been answered.
            return [[pkm, action, "--yes", package]]
        elif action == "update":
            # The update is ONE act under one approval: the index refresh, then
            # the upgrade. pkm reads "update" as "sync", a refresh that never
            # changes an installed package, and a bare "pkm upgrade" refuses to
            # run, so the act a person means by "update" is these two commands.
            # --all upgrades every installed package with a newer signed build
            # and leaves held packages and linux-kernel as they are (pkm's own
            # --ignore-holds and --allow-kernel-replace are not passed); --yes
            # answers the pause, as above.
            if package:
                return [[pkm, "sync"], [pkm, "upgrade", "--yes", package]]
            return [[pkm, "sync"], [pkm, "upgrade", "--all", "--yes"]]
        return None
