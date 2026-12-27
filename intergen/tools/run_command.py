# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Shell command execution with tiered safety classification.

Safety tiers:
  auto    — read-only commands (ls, cat, grep, df, ps, uname, etc.)
  confirm — write commands (mkdir, cp, mv, chmod, chown, etc.)
  blocked — destructive commands (disk/filesystem wipes, recursive deletes, etc.),
            and any command that changes a path write_file refuses in every
            context: the never-list, its floor and InterGen's own state trees

When uncertain, defaults to 'confirm'. The classifier errs on the side
of caution — a write command misclassified as 'auto' is dangerous,
but a read command misclassified as 'confirm' is merely annoying.
"""

from __future__ import annotations

import errno
import logging
import os
import re
import shlex
import shutil
import subprocess
import threading
import time
from collections.abc import Iterator
from typing import Any

from intergen import http_deadline, tool_process, turn_work
from intergen.dispatch_token import expanduser_for_install_owner
from intergen.interfaces.tool import BaseTool, MachineReach
from intergen.interfaces.types import RUN_NOT_FINISHED, SafetyTier, ToolResult, ToolSchema
from intergen.safety import (classify_command, command_leaves_the_machine, default_in_private_tmp,
                             names_private_tmp, protected_path_refusal,
                             what_a_stop_keeps)

log = logging.getLogger(__name__)

# Shell control / substitution / redirection metacharacters. The run_command
# tool executes a SINGLE argv command with shell=False (M8-1 leg 0) — it never
# spawns a shell — so an input carrying any of these is declined fail-closed
# rather than mis-executed (a shell line the user meant as a pipeline would
# otherwise pass its operators as literal args to the first program). This is
# defense-in-depth clarity on top of the structural guarantee: with shell=False,
# execve cannot reach a shell, so a string that joins two commands with a
# separator cannot run its second command on its own — classifier present or
# absent. The classify_command gate stays as the second, independent layer.
_SHELL_CONSTRUCT_CHARS = frozenset("|&;<>()$`\n\r")

# The refusals this tool makes before its process starts, in the words a person
# reads (ToolResult.refusal). They name nothing of the call itself, so a
# refused command is never repeated back in the product's voice; its detail
# stays in the result's content, for the model and the record. The registry's
# refusal before any card (describe_call) tells the same refusals in the same
# words.
EMPTY_COMMAND_WORDS = "the command is empty"
SHELL_CONSTRUCT_WORDS = (
    "this tool runs a single command with no shell, so shell constructs can't "
    "be used here: pipes, redirection, ; && &, command substitution $(), "
    "subshells and newlines. Ask for one plain command at a time")
UNPARSEABLE_WORDS = ("the command could not be split into words (a quote left "
                     "open?)")

def _signs(command: str) -> Iterator[tuple[int, str, str]]:
    """Each sign of a command line, its place, and the quote it stands in: ""
    for a sign a shell reads, a backslash for an escaped one and for the quote
    marks and backslashes themselves."""
    quote, escaped = "", False
    for at, sign in enumerate(command):
        if escaped:
            escaped = False
            yield at, sign, "\\"
        elif sign == "\\" and quote != "'":
            escaped = True
            yield at, sign, "\\"
        elif sign in ("'", '"') and quote in ("", sign):
            quote = "" if quote else sign
            yield at, sign, "\\"
        else:
            yield at, sign, quote


def plain_retry(command: str) -> str:
    """Suggest one command to the model. Never change the call being checked."""
    if any(c in command for c in "\n\r\0"):
        return ""
    line = command.strip()
    # Only unquoted operators count. In particular the 2 must start a
    # word, so removing it cannot change an argument ending in a digit.
    operators = {at for at, sign, quote in _signs(line)
                 if not quote and sign in "|> \t"}
    head = re.search(r"\|[ \t]*head[ \t]+-[0-9]+$", line)
    if head and head.start() in operators:
        line = line[:head.start()].rstrip()
    redirect = re.search(r"[ \t]2>/dev/null(?=[ \t]|$)", line)
    if redirect and redirect.start() in operators and redirect.start() + 2 in operators:
        line = (line[:redirect.start()] + line[redirect.end():]).strip()
    if not line or line == command.strip() or _SHELL_CONSTRUCT_CHARS.intersection(line):
        return ""
    try:
        words = shlex.split(line)
    except ValueError:
        return ""
    if not words or not words[0] or classify_command(line) is SafetyTier.BLOCKED:
        return ""
    return line


def home_written_out(command: str) -> str:
    """The command with the person's home folder in the place of every ~ that is
    a word or begins one with ~/, unquoted: a shell puts it there, and this tool
    has none, so the program was handed the ~ itself. ~name, a quoted ~ and one
    inside a word stay as typed."""
    if "~" not in command:
        return command
    home = shlex.quote(str(expanduser_for_install_owner("~")))
    made, begins = [], True
    for at, sign, quote in _signs(command):
        if begins and not quote and sign == "~" and (command[at + 1:at + 2] or "/") in "/ \t":
            sign = home
        begins = not quote and sign.isspace()
        made.append(sign)
    return "".join(made)


#: The programs that pick or order the lines and fields a pipe hands them. One
#: that counts or adds up is no such filter (wc, grep -c, awk's END): its number
#: stands nowhere in the reading.
_FILTERS = frozenset({"grep", "head", "tail", "sort", "awk", "cut"})
_COUNTS_RE = {"grep": re.compile(r"(?:^|\s)-(?:-cou|[A-Za-z]*c)"),
              "awk": re.compile(r"\bEND\b")}


def reading_and_filters(command: str) -> tuple[str, tuple[str, ...]] | None:
    """(the reading, the filters) of a line that is one plain reading by the
    safety classifier with nothing but filters behind its pipes; else None. Any
    other sign of a second command, a redirection or a substitution makes the
    line more than that; a quoted one is a sign of its word."""
    parts, start = [], 0
    for at, sign, quote in _signs(command):
        after = command[at + 1:at + 2]
        if (quote in ("'", "\\") or quote and sign not in "$`"
                or quote and sign == "$" and after in (quote, " ")):
            continue
        if sign == "|" and after not in ("|", "&"):
            parts.append(command[start:at].strip())
            start = at + 1
        elif sign in _SHELL_CONSTRUCT_CHARS:
            return None
    reading, *filters = parts + [command[start:].strip()]
    if not filters or _SHELL_CONSTRUCT_CHARS & set(reading):
        return None
    for each in filters:
        try:
            program = shlex.split(each)[0]
        except (ValueError, IndexError):
            return None
        counts = _COUNTS_RE.get(program)
        if program not in _FILTERS or counts is not None and counts.search(each):
            return None
    if classify_command(reading) is not SafetyTier.AUTO:
        return None
    return reading, tuple(filters)


# What a person is told when the sandbox refused the command a system call (its
# service ended on signal SYS, the system call filter's): the command ran and
# was stopped, so these are told as they stand, never as "nothing was run".
SANDBOX_REFUSED_WORDS = (
    "The assistant's sandbox refused a system call this command made, and "
    "stopped the command before it finished: it ended on signal SYS. That limit "
    "is the assistant's own, not your account's.")


#: What a person reads of a command their Stop ended, by how the manager saw it end
#: (tool_process.wind_down).
STOPPED_WORDS = {
    "stopped": ("The command {} was stopped. It may have left partial output, and what it had "
                "already asked a service to do may still happen."),
    "cut off": ("The command {} was cut off by Force stop. It may have left something "
                "half-done, and what it had already asked a service to do may still happen."),
    "timed out": ("The command {} did not end when it was told to, so the system ended "
                  "it 90 seconds later. It may have left something half-done, and what it "
                  "had already asked a service to do may still happen."),
    "running": ("The command {} was told to end, and whether it has ended could not be "
                "read. It may still be running."),
    "not begun": "The command {} was stopped before it started, so nothing ran.",
}


def as_named(command: str) -> str:
    """The command as a reply names it: whole, or the beginning of a long one."""
    command = command.strip()
    return f"`{command if len(command) <= 80 else command[:79] + chr(0x2026)}`"


def end_stopped_command(service: tool_process.ToolService, wind,
                        command: str) -> str | tuple[str, str]:
    """The closer a started command hands its action (http_deadline.hand_over): end
    it, wait until it has ended, and say what the person reads of it. A package
    change says what pkm's own account says was done and was not."""
    how = tool_process.wind_down(service, wind if wind is not None else turn_work.WindDown())
    if how == "finished":
        return how
    if how == "stopped" and service.kept == "package":
        from intergen.tools.manage_packages import NO_ACCOUNT_WORDS, pkm_stop_words
        result = service.result
        words = pkm_stop_words(result.stdout) if result is not None else None
        if words is None and result is not None and result.returncode == 0 \
                and not service.ended_by_a_signal():
            # It had no further point at which to stop, so it did the whole of it.
            return "finished"
        return how, words or NO_ACCOUNT_WORDS
    return (("running" if how == "running" else "stopped"),
            STOPPED_WORDS[how].format(as_named(command)))


def private_tmp_record(word: str, directory: str) -> str:
    """The record of a command refused for naming a path under the assistant's
    own /tmp or /var/tmp (names_private_tmp): its result's content, given before
    any card (describe_call) and by execute alike."""
    return (f"This command was not run: {word!r} names {directory}, and the "
            f"{directory} a command sees here is the assistant's own private "
            f"one, not the one the person sees.")


def private_tmp_default_record(program: str, directory: str | None) -> str:
    """The record of a command refused because the program it runs would read or
    write under the assistant's own /tmp or /var/tmp by its own default, or
    because where it would cannot be read (default_in_private_tmp, directory
    None): its result's content, given before any card (describe_call) and by
    execute alike."""
    if directory is None:
        return (f"This command was not run: whether {program}, or a command it "
                f"runs, would read or write under /tmp or /var/tmp could not be "
                f"read from its words, and the /tmp and /var/tmp a command sees "
                f"here are the assistant's own private ones, not the ones the "
                f"person sees.")
    return (f"This command was not run: {program} reads or writes under "
            f"{directory} by its own default when no option names another "
            f"place, and the {directory} a command sees here is the "
            f"assistant's own private one, not the one the person sees.")

# How long a command may run: the seconds it asks for, 30 when it asks for
# none, never more than 300 (the schema's "timeout" parameter).
DEFAULT_TIMEOUT_SECONDS = 30
MAX_TIMEOUT_SECONDS = 300


def _command_timeout(arguments: dict[str, Any]) -> int:
    return min(arguments.get("timeout", DEFAULT_TIMEOUT_SECONDS),
               MAX_TIMEOUT_SECONDS)

# AI-4: the safety tier tables + destructive-pattern denylist + compound
# decomposition that used to live here now live in the single strong
# classifier intergen.safety.classify_command (a strict superset of the
# prior per-tool checks). classify_safety() below delegates to it so there is
# one classifier to audit and no weaker second copy to drift.

MAX_OUTPUT_BYTES = 65536  # 64 KB — truncate beyond this


class RunCommandTool(BaseTool):
    """Execute a single command (shell=False) with tiered safety classification."""

    # Its command line decides (leaves_with).
    leaves_the_machine = MachineReach.BY_ARGUMENTS

    def leaves_with(self, arguments: dict[str, Any]) -> bool:
        """A command line that sends a request to a host its words name
        (safety.command_leaves_the_machine: dig, ping, a remote's fetch). That
        parse reads AUTO commands only: a CONFIRM command's destination is not
        parsed, and it runs only after its card, every time, so this answers
        False for it and the card is its hold. A call with no command line is
        read as one that leaves."""
        command = arguments.get("command") if isinstance(arguments, dict) else None
        return not isinstance(command, str) or command_leaves_the_machine(command)

    #: This tool hands `command` to a process, so the dispatcher's credential
    #: screen reads its words as well as the value whole.
    command_line_parameters = ("command",)

    @property
    def name(self) -> str:
        return "run_command"

    @property
    def description(self) -> str:
        return (
            "Execute a single command on this system — the general-purpose tool "
            "for any system query or action that has no dedicated tool of its "
            "own. Use this to list printers (lpstat -p -d), show hardware and "
            "devices, inspect files, check the network, and similar. Runs ONE "
            "command with no shell: pipes, redirection, ; && &, command "
            "substitution and subshells are not supported — ask for one plain "
            "command at a time. Patterns such as *.txt are not expanded: the "
            "program is handed the words as typed, so name the files instead "
            "(a pattern the program matches itself, as find -name and grep "
            "--include, is handed to it as it must be). "
            "Read-only commands run automatically. Write "
            "commands require user confirmation. Destructive commands are blocked."
        )

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters={
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "The shell command to execute.",
                    },
                    "timeout": {
                        "type": "integer",
                        "description": "Timeout in seconds (default 30, max 300).",
                        "default": 30,
                    },
                },
                "required": ["command"],
            },
            safety_tier=SafetyTier.CONFIRM,  # default; overridden by classify_safety
        )

    def blocked_refusal(self, arguments: dict[str, Any],
                        provenance: str = "") -> str | None:
        """The never-list's sentence for a command its classifier refuses for a
        path InterGen never changes: the first such path, and why."""
        return protected_path_refusal(str(arguments.get("command", "")),
                                      own_ask=provenance == "user_direct")

    def classify_safety(self, arguments: dict[str, Any]) -> SafetyTier:
        """Classify command safety tier.

        AI-4: delegates to the single strong classifier in intergen.safety
        (classify_command), which is a strict superset of the per-tool checks
        that used to live here — base-command + destructive-pattern blocks,
        compound decomposition, and the AUTO/CONFIRM tables. Keeping one
        classifier means one place to audit and no weaker second copy to drift.
        """
        command = arguments.get("command", "").strip()
        if not command:
            return SafetyTier.BLOCKED
        return classify_command(command)

    def run_bound_s(self, arguments: dict[str, Any]) -> float | None:
        # The command's own limit, then the client's grace for the unit's
        # answer (the subprocess wait below).
        return float(_command_timeout(arguments)
                     + tool_process.CLIENT_GRACE_SECONDS)

    def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Execute the command."""
        deadline = time.monotonic() + self.run_bound_s(arguments)
        command = arguments.get("command", "").strip()
        timeout = _command_timeout(arguments)

        if not command:
            return ToolResult(
                call_id="",
                name=self.name,
                content="Error: empty command",
                success=False,
                executed=False,
                outcome="invalid_arguments",
                refusal=EMPTY_COMMAND_WORDS,
            )

        safety = self.classify_safety(arguments)
        log.info("Command classified: %s → %s", command, safety.value)

        if safety == SafetyTier.BLOCKED:
            log.warning("Blocked dangerous command: %s", command)
            return ToolResult(
                call_id="",
                name=self.name,
                content=f"Command blocked by safety classifier: {command}",
                success=False,
                # Structured signal so the router's synthesis hop can detect a
                # HARD safety block deterministically (not by string-matching
                # content) and skip narrating it — otherwise the model fabricates
                # success on a blocked destructive command (the dd-wipe finding).
                blocked=True,
                # Nothing ran: the classifier refused it before any process.
                executed=False,
                refusal=protected_path_refusal(command, own_ask=True) or "",
            )

        # M8-1 leg 0 — the executor no longer speaks shell. Decline any input
        # carrying a shell construct fail-closed: this tool runs ONE argv
        # command with shell=False, so pipes / redirection / ; / && / & /
        # command substitution / subshells / newlines have no meaning here.
        # Structurally, removing the shell is what closes the classifier-vs-shell
        # parse disagreement (a benign leading token followed by a second command
        # joined by a separator the classifier under-counted): the second command
        # can never run on its own. This decline is the loud, honest surface for it.
        offending = sorted({c for c in command if c in _SHELL_CONSTRUCT_CHARS})
        if offending:
            shown = ", ".join(repr(c) for c in offending)
            log.warning("Refused shell-construct command (shell-free executor): %s", command)
            return ToolResult(
                call_id="",
                name=self.name,
                content=(
                    "This tool runs a single command with no shell, so shell "
                    "constructs are not supported (found: " + shown + "). Pipes, "
                    "redirection, ; && & , command substitution $(), subshells, "
                    "and newlines can't be used here — ask for one plain command "
                    "at a time."
                ),
                success=False,
                # Nothing ran, so the synthesis hop must not narrate a success;
                # and it is the executor's refusal, not the classifier's, so it
                # is told in its own words rather than as a safety block.
                executed=False,
                outcome="shell_refused",
                refusal=SHELL_CONSTRUCT_WORDS,
            )

        # Tokenize into an argv vector — no shell parsing, no word-splitting a
        # shell would do beyond quotes. shlex raises on unbalanced quotes; that
        # is unparseable input, refused fail-closed.
        try:
            argv = shlex.split(command)
        except ValueError as e:
            log.warning("Refused unparseable command: %s — %s", command, e)
            return ToolResult(
                call_id="",
                name=self.name,
                content=f"Could not parse the command (unbalanced quotes?): {e}",
                success=False,
                executed=False,
                outcome="invalid_arguments",
                refusal=UNPARSEABLE_WORDS,
            )
        if not argv:
            return ToolResult(
                call_id="",
                name=self.name,
                content="Error: empty command",
                success=False,
                executed=False,
                outcome="invalid_arguments",
                refusal=EMPTY_COMMAND_WORDS,
            )

        # The /tmp and /var/tmp the command's service sees are the assistant's
        # own (PrivateTmp, tool_process.TOOL_TMP_IS_PRIVATE), so a path there
        # names nothing the person can see: refused before any process starts,
        # in the words the refusal before the card uses (describe_call).
        named = names_private_tmp(argv)
        if named:
            log.warning("Refused a command naming the assistant's own %s: %s",
                        named[1], command)
            return ToolResult(
                call_id="",
                name=self.name,
                content=private_tmp_record(*named),
                success=False,
                executed=False,
                outcome="private_tmp",
                refusal=tool_process.PRIVATE_TMP_WORDS,
            )
        # A program that would read or write there by its own default, no word
        # naming the place: the same refusal, before any process starts.
        default = default_in_private_tmp(argv)
        if default:
            log.warning("Refused a command whose program's own default is the "
                        "assistant's own %s: %s",
                        default[1] or "/tmp or /var/tmp, or cannot be read", command)
            return ToolResult(
                call_id="",
                name=self.name,
                content=private_tmp_default_record(*default),
                success=False,
                executed=False,
                outcome="private_tmp",
                refusal=tool_process.PRIVATE_TMP_WORDS,
            )

        # The command runs as its own transient service, where the install's
        # credential files cannot be opened, with an environment written for
        # it and nothing inherited (intergen/tool_process.py). The program is
        # resolved here first, on the fixed system PATH the command runs with,
        # never this process's own: a directory the account can write, first
        # in an inherited PATH, would decide which program a name starts. A
        # name that is not installed there reads as it always did.
        program = argv[0]
        resolved = (os.path.abspath(program) if "/" in program
                    else shutil.which(program, path=tool_process.TOOL_PATH))
        # What a stop must not cut is asked of a command run as administrator alone:
        # one run as the person has no root and can gain none (DAEMON_HARDENING, and
        # sudo and pkexec refused), so it writes no system package.
        action = http_deadline.current_action()
        kept = (what_a_stop_keeps(command)
                if tool_process.under_the_privileged_runner() else "")
        unit = tool_process.new_unit_name(action.name if action is not None else "")
        service = tool_process.ToolService(unit, kept)
        try:
            # Not collected: a service that fails keeps the manager's record of
            # how it ended until it is read below (tool_process.service_end).
            launch = tool_process.launch_argv(
                [resolved] + argv[1:], unit=unit,
                runtime_max_sec=max(1, int(timeout)),
                write_environment=True, collect=False,
                kept=bool(kept)) if resolved else None
        except tool_process.ToolProcessNotStarted as e:
            log.error("Command not started: %s — %s", command, e)
            return ToolResult(
                call_id="",
                name=self.name,
                content=f"This command was not run: {e}",
                success=False,
                # Nothing ran, so the synthesis hop must not narrate a success;
                # the launch boundary's own words (the entry, the reason, the
                # remedy) are what the person reads, never the classifier's line.
                executed=False,
                outcome="not_started",
                refusal=str(e),
            )

        try:
            if resolved is None:
                raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), program)
            log.debug("Executing: %s (timeout=%ds, unit %s)", argv, timeout, unit)
            started = time.monotonic()
            remaining = deadline - started
            if remaining <= 0:
                return ToolResult(
                    call_id="", name=self.name, success=False,
                    content="The command's time budget ended before it started.",
                    executed=False, outcome="not_started",
                    refusal="the command's time budget ended before it could start",
                )
            # The service outlives its client, so it is the started action's
            # own before the client asks for it: when the turn that started it
            # ends (the person's Stop or its time limit), the turn's owner ends it,
            # the request stays open until it has ended, and the reply says how
            # (end_stopped_command). A turn already stopped starts nothing
            # (http_deadline.ActionStopped).
            http_deadline.hand_over(
                lambda: end_stopped_command(
                    service, action.wind if action is not None else None, command),
                STOPPED_WORDS["not begun"].format(as_named(command)))
            try:
                result = subprocess.run(
                    launch,
                    shell=False,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    # The command gets its own limit. The declared additional
                    # grace belongs to cleanup, not to a second full wait. One
                    # that is never cut is told to end at its limit by its
                    # service's own, and is waited for until it has.
                    timeout=None if kept else min(timeout, remaining),
                )
            except subprocess.TimeoutExpired:
                service.returned.set()
                # The service outlives a client that gave up, so stop it rather
                # than leave the command running after its answer is given, and
                # clear it if the stop left it failed.
                tool_process.stop_unit(unit, deadline=deadline)
                tool_process.service_end(unit, deadline=deadline)
                raise
            except BaseException:
                service.returned.set()
                raise
            service.result = result
            service.returned.set()
            launched, stderr = tool_process.read_launch_report(result.stderr, unit)
            if not launched:
                # The manager never started the command (systemd-run's start
                # line is absent, on either manager): told so in the launcher's
                # own words, never as a run that failed.
                reason = stderr.strip() or f"systemd-run exited {result.returncode}"
                log.error("Command not started: %s — %s", command, reason)
                words = f"the command's process was not started ({reason})"
                return ToolResult(
                    call_id="",
                    name=self.name,
                    content=f"This command was not run: {words}",
                    success=False,
                    executed=False,
                    outcome="not_started",
                    refusal=words,
                )
            # How a service that ended non-zero ended, from the manager's own
            # record (and the failed unit cleared): systemd-run's 1 is the same
            # for a program that exited 1 and one the sandbox stopped.
            ended = (service.ended(deadline=None if kept else deadline)
                     if result.returncode != 0 else None)
            at_its_limit = (result.returncode != 0
                            and time.monotonic() - started >= timeout)
            if at_its_limit and not kept:
                # The service's own RuntimeMaxSec ended the command.
                raise subprocess.TimeoutExpired(argv, timeout)
            stdout = result.stdout

            # Truncate if too large
            if len(stdout) > MAX_OUTPUT_BYTES:
                stdout = stdout[:MAX_OUTPUT_BYTES] + f"\n... (truncated at {MAX_OUTPUT_BYTES} bytes)"
            if len(stderr) > MAX_OUTPUT_BYTES:
                stderr = stderr[:MAX_OUTPUT_BYTES] + f"\n... (truncated at {MAX_OUTPUT_BYTES} bytes)"

            output_parts = []
            if stdout:
                output_parts.append(stdout)
            if stderr:
                output_parts.append(f"[stderr]\n{stderr}")
            if at_its_limit:
                output_parts.append(f"[told to end at its limit of {timeout:g} seconds, "
                                    f"and waited for until it had]")
            elif ended is not None and ended.signal:
                output_parts.append(
                    f"[ended by signal {ended.signal}"
                    f"{' (core dumped)' if ended.code == 'dumped' else ''}]")
            elif result.returncode != 0:
                output_parts.append(f"[exit code: {result.returncode}]")

            # The command ran in its service's user namespace, where every owner
            # and group but the account's own reads as nobody or nogroup: said
            # once after an output that names one (tool_process.NAMESPACE_FACT).
            # A read of the account database is the database's record, not that
            # view, and says so instead (tool_process.ACCOUNT_DATABASE_FACT).
            content = "\n".join(output_parts) if output_parts else "(no output)"
            if (result.returncode == 0
                    and tool_process.reads_the_account_database(command)):
                content = tool_process.with_account_database_fact(content)
            else:
                content = tool_process.with_namespace_fact(content)

            if result.returncode == 0:
                log.info("Command succeeded: %s", command)
            else:
                log.warning("Command failed (exit %d, %s): %s", result.returncode,
                            ended, command)

            if ended is not None and ended.signal == "SYS":
                # The system call filter stopped it: told as the sandbox's
                # refusal, never as a command that failed with a bare exit 1. It
                # ran, so nothing claims that nothing ran.
                return ToolResult(
                    call_id="",
                    name=self.name,
                    content=content,
                    success=False,
                    executed=True,
                    outcome="sandbox_refused",
                    refusal=SANDBOX_REFUSED_WORDS,
                )

            return ToolResult(
                call_id="",
                name=self.name,
                content=content,
                success=result.returncode == 0,
                outcome=(RUN_NOT_FINISHED if at_its_limit or (ended is not None and ended.signal)
                         else ""),
            )

        except subprocess.TimeoutExpired as expired:
            log.warning("Command timed out after %gs: %s", expired.timeout, command)
            return ToolResult(
                call_id="",
                name=self.name,
                content=f"Command timed out after {expired.timeout:g} seconds: {command}",
                success=False, outcome=RUN_NOT_FINISHED,
            )
        except OSError as e:
            log.error("Command execution error: %s — %s", command, e)
            # Nothing started: the program is not installed here (raised above
            # when it does not resolve), or the launcher itself could not be
            # executed. Told so, never narrated as a run that errored.
            if resolved is None:
                words = (f"{program!r} is not a program installed on this "
                         f"machine, so there was nothing to run")
            else:
                words = (f"the command's process could not be started "
                         f"({e.strerror or e})")
            return ToolResult(
                call_id="",
                name=self.name,
                content=f"Command execution error: {e}",
                success=False,
                executed=False,
                outcome="not_started",
                refusal=words,
            )
