# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Everything that belongs to ONE conversation, in one object.

WHY THIS MODULE EXISTS. The assistant serves every browser tab, the console and
the desktop bus from a single router object. Until this module existed, that
router also HELD the conversation: one history, one consent record, one ingress
watermark, one set of pending offers, one grounding window, one handed-off set,
one turn index, one first-interaction flag. So there was exactly one
conversation on the machine no matter how many people or tabs were talking, and
the surfaces that say "new session" or "switch session" could not end one
without ending them all.

WHAT IS HERE. A plain container holding exactly the state a conversation reset
replaces, and a factory that builds a fresh one. Nothing in this module makes
policy: the router still decides what a turn does, and the frontends still
decide which conversation a turn belongs to. The container's only rule is that
two conversations never share a mutable object — every list, set and record is
built per conversation, so a decision taken in one cannot appear in another.

WHO OWNS ONE. The browser server keeps one per connected client, replaced when
that client starts a new conversation and cleared when it switches to another.
The desktop bus keeps one for its own conversation. A router constructed
directly — by a test, or by any single-frontend caller — is given one at
construction, because a router that is not shared is not multiplexed.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from intergen.interfaces.types import Message
from intergen.file_review import FileReview

__all__ = ["ConversationState", "ExecutedOutput", "command_line",
           "new_conversation_state"]


@dataclass(frozen=True)
class ExecutedOutput:
    """One run on the record of what ran: the registry tool that ran, the
    command line it ran ("" for a tool that runs none, a run recorded with no
    call, or an output no command of the call can be shown to have printed),
    and what it returned, its full content and the summary the model was given
    when the tool made one. A call that runs a sequence of commands (the
    package tool's update: the index refresh, then the upgrade) is one run per
    command that ran, each holding its own output.

    `success` is whether the run succeeded, by its tool's own word: True,
    False, or None when its result cannot say (_run_success). It is never True
    by default: a run recorded without it is one whose success is not known.
    `resolved_path` is the file target a successful file tool opened; None
    says the record cannot name one and cannot back a claim about a file.
    `capture_source` is the source a successful capture tool was asked to use."""

    tool: str
    command: str
    texts: tuple[str, ...]
    success: bool | None = None
    resolved_path: str | None = None
    capture_source: str | None = None


#: The tools whose every result says whether its act succeeded: each sets
#: `success` itself on every path rather than leaving the result's default
#: (interfaces/types.py ToolResult), and so do the registry's own paths around
#: them (a tool that raised, the privileged dispatch, whose runner hands the
#: tool's own word back as its exit code). These are the tools
#: ToolRegistry.discover_tools registers. An external handler returns text
#: alone, which the registry records as a success whatever the text says, so
#: such a result's success says nothing about its act.
_RESULTS_SAY_SUCCESS = frozenset((
    "analyze_file", "manage_packages", "manage_services", "open_application",
    "read_file", "run_command", "take_screenshot", "web_search", "write_file",
))


def _run_success(result: Any, tool: str) -> bool | None:
    """Whether the run that returned `result` succeeded, by its tool's own
    word: False when the result says it failed, whatever the tool; True when
    it says it succeeded and the tool is one whose results say so
    (_RESULTS_SAY_SUCCESS); None, not known, for any other result."""
    said = getattr(result, "success", None)
    if said is False:
        return False
    if said is True and tool in _RESULTS_SAY_SUCCESS:
        return True
    return None


# The registry's words for a card nobody decided (tool_registry's
# REVIEW_TIMED_OUT, REVIEW_FAILED and REVIEW_ENDED) and for one the person
# declined.
CARD_NOT_ANSWERED = frozenset({"review_timed_out", "review_failed", "review_ended"})
CARD_DECLINED = "denied"


def command_line(call: Any) -> str:
    """The command line a tool call runs, read from the builder that runs it:
    run_command's own command, the pkm argument lists the package tool builds
    (its update action runs `pkm sync && pkm upgrade --all --yes`), the
    systemctl line of a service action; "" for a tool that runs no command
    line, or for no call."""
    if call is None:
        return ""
    args = call.arguments if isinstance(call.arguments, dict) else {}
    if call.name == "run_command":
        return str(args.get("command", "") or "")
    if call.name == "manage_packages":
        from intergen.tools.manage_packages import ManagePackagesTool
        commands = ManagePackagesTool().build_commands(args, pkm="pkm")
        return " && ".join(" ".join(argv) for argv in commands or ())
    if call.name == "manage_services":
        from intergen.tools.manage_services import ManageServicesTool
        argv = ManageServicesTool().build_command(args)
        return " ".join(argv) if argv else ""
    return ""


def _successful_file_path(call: Any, tool: str, output: Any) -> str | None:
    """The file a successful registered tool reports or resolved to open.

    File tools have no shell command line. Their deterministic result names
    the opened path when it can; analysis may return only the analysis, so its
    resolved call argument is the remaining evidence.
    """
    if tool not in ("read_file", "write_file", "analyze_file",
                    "take_screenshot"):
        return None
    said = output if isinstance(output, str) else ""
    first = said.splitlines()[0] if said else ""
    path = None
    if tool == "read_file" and first.startswith("File: "):
        path = first[6:].rsplit(" (", 1)[0]
    elif tool == "write_file":
        if first.startswith("Created "):
            path = first[8:].rsplit(" (", 1)[0]
        elif first.startswith("Updated "):
            path = first[8:].removesuffix(":")
        else:
            written = re.match(r"Wrote\s+\d+\s+\w+\s+to\s+(.+)$", first)
            if written:
                path = written.group(1)
    elif tool == "take_screenshot":
        captured = re.search(r", kept at ([^\]\n]+)\]$", said)
        path = captured.group(1) if captured else None
    if path and Path(path).is_absolute():
        return path
    if tool == "take_screenshot":
        return None
    args = call.arguments if call is not None and isinstance(
        call.arguments, dict) else {}
    requested = args.get("path")
    if not isinstance(requested, str) or not requested:
        return None
    if tool == "write_file":
        from intergen import dispatch_token
        try:
            return str(dispatch_token.expanduser_for_install_owner(
                requested).resolve())
        except (dispatch_token.InstallOwnerUnresolved, OSError, RuntimeError,
                ValueError):
            return None
    try:
        return str(Path(requested).expanduser().resolve())
    except (OSError, RuntimeError, ValueError):
        return None


def _pkm_words(text: str) -> list[str] | None:
    """The words of a pkm command line as the package tool's builder names
    them, the program by its base name (execute runs pkm by its vendor path);
    None for text that is no pkm command line."""
    try:
        words = shlex.split(text)
    except ValueError:
        return None
    if not words or words[0].rsplit("/", 1)[-1] != "pkm":
        return None
    return ["pkm", *words[1:]]


def _names_the_unrun(line: str, unrun: list[list[str]]) -> bool:
    """Is `line` the package tool's note that the commands `unrun` were not
    run? A failed privileged run's report (ToolRegistry._privileged_failure_
    result) follows the content's last line on that same line, after " [", so
    the note is read with and without it."""
    from intergen.tools.manage_packages import SEQUENCE_NOT_RUN
    if not line.startswith(SEQUENCE_NOT_RUN):
        return False
    named = line[len(SEQUENCE_NOT_RUN):]
    for text in (named, named.split(" [", 1)[0]):
        segments = text.split(" && ")
        if len(segments) == len(unrun) and all(
                _pkm_words(segment) == argv
                for segment, argv in zip(segments, unrun)):
            return True
    return False


def _package_sequence_runs(call: Any, content: Any) -> list[tuple[str, str]] | None:
    """Each command of a package call's sequence that ran, as (its command
    line, its own output), read from the content the package tool returned;
    None for a call that runs one command or none.

    One call of the package tool's update runs two commands under one approval,
    the index refresh and then the upgrade, and execute writes each command's
    output under a "$ <command>" line of its own, stops at the first command
    that fails and names the ones it did not run. Kept as one run, the
    refresh's own "Package index updated." and "All packages are up to date."
    were read as the upgrade's report, and "Your system is now up to date."
    after an update whose upgrade failed read as a result that was produced.

    Every line is given to the command it came from or to none. A content
    that does not open with the first command's line shows no command of the
    sequence running (the privileged runner refused it, or the tool stopped
    before it), so it is one run with no command line. A command named in the
    note of commands not run did not run, wherever a line naming it appears,
    and a command's output starts at the LAST line naming it: a line of an
    earlier command's output that reads like the next command's own line is
    still that earlier command's output."""
    if call is None or getattr(call, "name", "") != "manage_packages":
        return None
    from intergen.tools.manage_packages import (
        ManagePackagesTool, SEQUENCE_COMMAND_LINE,
    )
    args = call.arguments if isinstance(call.arguments, dict) else {}
    commands = ManagePackagesTool().build_commands(args, pkm="pkm")
    if not commands or len(commands) < 2 or not isinstance(content, str):
        return None

    def names(line: str, argv: list[str]) -> bool:
        return (line.startswith(SEQUENCE_COMMAND_LINE)
                and _pkm_words(line[len(SEQUENCE_COMMAND_LINE):]) == argv)

    lines = content.split("\n")
    if not names(lines[0], commands[0]):
        return [("", content)]
    ran = len(commands)
    for index in range(1, len(commands)):
        if any(_names_the_unrun(line, commands[index:]) for line in lines):
            ran = index
            break
    starts = [0]
    for argv in commands[1:ran]:
        named_at = [at for at in range(starts[-1] + 1, len(lines))
                    if names(lines[at], argv)]
        if not named_at:
            break
        starts.append(named_at[-1])
    ends = starts[1:] + [len(lines)]
    return [(" ".join(commands[index]),
             "\n".join(lines[start + 1:end]).strip("\n"))
            for index, (start, end) in enumerate(zip(starts, ends))]


#: The argument by which a call names what it acts on, and of what kind it is.
_NAMING_ARGUMENTS = {"manage_packages": ("package", "package"),
                     "manage_services": ("service", "service"),
                     "open_application": ("name", "application")}


def _names_of_call(call: Any) -> "tuple[tuple[str, str], ...]":
    """What a call names, as (kind, name) pairs; a package call may name more
    than one. A model may have made the call: a text that is no name is none."""
    key, kind = _NAMING_ARGUMENTS.get(getattr(call, "name", ""), ("", ""))
    arguments = getattr(call, "arguments", None)
    said = str(arguments.get(key) or "").strip() if key and isinstance(arguments, dict) else ""
    return tuple((kind, name) for name in (
        said.replace(",", " ").split() if kind == "package" else [said.removesuffix(".service")])
        if re.fullmatch(r"[\w@.+:-]+(?: [\w@.+:-]+){0,4}", name))


@dataclass
class ConversationState:
    """The state of one conversation.

    The fields are exactly what ``ConversationRouter.reset_conversation_state``
    replaces, under the names the router used when it owned them:

    ``history``               the model-facing buffer the prompt is built from
    ``trust_state``           allow/deny decisions the user made for this
                              conversation (D-008 RFC section 5.3)
    ``ingress_tracker``       the per-turn and per-conversation ingress
                              watermarks (D-008 RFC section 5.1)
    ``pending_action_offer``  an offered command awaiting a yes or no
    ``pending_ipv6_offer``    the follow-up IPv6 offer awaiting a yes or no
    ``pending_memory_offer``  an offered preference awaiting a yes or no
    ``pending_search_offer``  the question an offered web search would answer
                              (a live-data question, or a search the model
                              wanted and the person had not asked for),
                              awaiting a yes or no
    ``action_offer_ttl``      turns the preventive-grounding window stays open
    ``offer_in_recent_history`` whether that window is open for THIS turn
    ``offer_topic_terms``     the offered command's content words
    ``handed_off_commands``   commands already declined or handed off here,
                              each beside why its command line was withheld
                              when it did not run ("" when it was handed over)
    ``transcript``            every exchange this conversation has had, in
                              order and verbatim, never trimmed
    ``executed_outputs``      the output of every tool that ran in this
                              conversation, failed or not, in order, each
                              beside its tool and command line
    ``turn_index``            the relevance index over this conversation's turns
    ``first_interaction``     whether nothing has been said yet
    ``memory_session_id``     the long-term memory session this conversation
                              records into, or None when memory is not wired
    ``turn``                  the router's working notes for the turn this
                              conversation is serving, under the router's own
                              names for them (ConversationRouter's _TurnNote)
    """

    history: list[Message] = field(default_factory=list)
    trust_state: Any = None
    ingress_tracker: Any = None
    pending_action_offer: tuple[str, str, str] | None = None
    pending_write_review: FileReview = field(default=(), repr=False)
    pending_ipv6_offer: str | None = None
    pending_memory_offer: tuple[str, str, str, str] | None = None
    # The question a standing web-search offer would answer. Held because the
    # offer and the acceptance are two different turns: without it the "yes"
    # arrives with nothing behind it and is routed as a brand-new sentence,
    # which is how three accepted offers in one person's first three days ran
    # no search at all.
    pending_search_offer: str | None = None
    # The follow-up action path (2026-10-20). ``last_lapsed_offer`` is the
    # action offer that lapsed THIS turn: a turn that is neither yes nor no
    # lapses the offer before the follow-up resolver runs, and "run that
    # install" names exactly the command that just lapsed. Cleared at the
    # start of every turn. ``pending_referent_gap`` is the ONE question the
    # resolver asked when a follow-up named nothing it could find —
    # (verb, kind), and behind them the names where the talk had named more
    # than one, so a bare name on the next turn answers it. Cleared by
    # any other turn.
    last_lapsed_offer: tuple | None = None
    pending_referent_gap: tuple[str, ...] | None = None
    # The action offer the person declined or let lapse, carried to the very
    # next turn and no further: a reply there that names its act with a
    # negation or as a question ("you didn't install it") is asked once about
    # it, never re-entered as a request for it.
    refused_offer: tuple | None = None
    # The person's own acts whose card did not run them this turn, each as an
    # offer holds an act (its line, its tool, "", its arguments) with the
    # registry's word for why behind it. Taken by the very next turn's opening
    # and no further: an act nobody answered stands there as the offer a yes,
    # a no, a stop or a change answers; one the person declined can only be
    # changed (ConversationRouter._take_the_act_just_asked).
    acts_not_run: list[tuple] = field(default_factory=list)
    # Whether the turn being served came with a picture (the panel's image
    # button), which "what is this" then asks of.
    with_a_picture: bool = False
    action_offer_ttl: int = 0
    offer_in_recent_history: bool = False
    offer_topic_terms: frozenset[str] = frozenset()
    # The loop-killer's record: each command that did not run when it came up,
    # beside the registry's reason its command line was withheld then
    # (tool_registry.handoff_withheld), or "" when it was handed over. The
    # action is not offered again, and a line withheld once is withheld again:
    # read back without the reason, a command refused outright would be handed
    # over the second time it came up.
    handed_off_commands: dict[str, str] = field(default_factory=dict)
    # Every exchange, in order, verbatim, unbounded — (user_input, response).
    #
    # `history` is the MODEL-FACING buffer and is trimmed in place to the last
    # twenty messages, so the opening exchange is destroyed once a conversation
    # is ten turns old. `turn_index` holds verbatim exchanges too, but it is
    # queried by semantic similarity and only ever holds a turn the embedder
    # managed to embed — so neither can answer an ORDINAL question about the
    # conversation ("what was my first question"), and the assistant answered
    # one with a later turn. This list is the record those questions read: no
    # model, no embedder, no trim. It is display/answer state only and is never
    # placed in a prompt, so it cannot grow the model's context.
    transcript: list[tuple[str, str]] = field(default_factory=list)
    # What every tool that RAN in this conversation returned, failed or not,
    # verbatim and in order, each run beside the tool and the command line that
    # produced it and whether it succeeded — the code-owned record of what this
    # conversation actually executed. The claim screen reads it (safety.screen_execution_claim): an
    # answer quoting an output held here gives an account of a result that was
    # produced, as long as it names the tool that produced it, and an output
    # found only in an earlier ANSWER was not necessarily produced at all (a
    # how-to answer can show what a command would print). Written by
    # record_execution at every place a result comes back from the tool
    # registry, with the call that produced it; never placed in a prompt.
    executed_outputs: list[ExecutedOutput] = field(default_factory=list)
    turn_index: Any = None
    first_interaction: bool = True
    memory_session_id: str | None = None
    # What the turn being served is in the middle of: an earlier part's result,
    # the object an earlier clause named, the review callback its frontend
    # handed it, and the rest of the router's notes for one turn. Kept here, not
    # on the router, because one router serves every conversation at once: the
    # panel's second part held its earlier result on the router, and a question
    # asked on the bus meanwhile was sent to the model with it.
    turn: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # Built here rather than defaulted in the annotation so that two
        # conversations can never be handed the same record by accident — the
        # defect this whole object exists to close.
        from intergen.interfaces.provenance import (
            ConversationTrustState, IngressTracker,
        )
        if self.trust_state is None:
            self.trust_state = ConversationTrustState()
        if self.ingress_tracker is None:
            self.ingress_tracker = IngressTracker()

    def clear(self) -> None:
        """Return this conversation to the state a fresh one starts in.

        In place, not by replacement: the frontends and the router hold
        references to this object, and handing back a new one would leave a
        caller writing into the conversation the user just ended.

        The turn index and the memory session are NOT cleared here — both are
        built from components the router owns, so the router replaces them (see
        ``ConversationRouter.reset_conversation_state``). Everything else a
        conversation carries is cleared here, in one place, so a slot added
        later is cleared by the same code that clears the rest.
        """
        self.history.clear()
        self.trust_state.reset()
        self.ingress_tracker.reset_conversation()
        self.clear_offers()
        # Loop-killer set is per-conversation: a fresh conversation may re-offer
        # an action a prior (discarded) one declined.
        self.handed_off_commands.clear()
        # The verbatim transcript is per-conversation like everything else here:
        # a discarded conversation's first question must not be readable as the
        # fresh one's.
        self.transcript.clear()
        # So is the record of what ran: an output a discarded conversation
        # produced is no result of the fresh one's.
        self.executed_outputs.clear()
        self.first_interaction = True
        # And the notes of a turn: the object a discarded conversation's clause
        # named is not what the fresh one's "it" refers to.
        self.turn.clear()

    def keep_names(self, *named: "tuple[str, str]") -> None:
        """Keep what the turn being served names by code, as (kind, name)
        pairs: its exchange is written with them (Message.names)."""
        held = tuple(self.turn.get("_answers_names") or ())
        self.turn["_answers_names"] = held + tuple(
            pair for pair in dict.fromkeys(named) if pair[1] and pair not in held)

    def record_execution(self, result: Any, call: Any = None) -> None:
        """Keep what a tool that RAN returned, failed or not: its full content,
        and the summary the model was given when the tool made one, beside the
        tool and the command line of `call`, the call that produced it, and
        whether it succeeded (_run_success); a call that ran a sequence of
        commands as one run per command that ran, each beside its own output
        (_package_sequence_runs). A result the gate refused, the person denied
        or the safety classifier blocked ran nothing, so nothing of it is
        kept but what its call acts on (keep_names)."""
        self.keep_names(*_names_of_call(call))
        if result is None or not getattr(result, "executed", False):
            self._keep_the_act_not_run(result, call)
            return
        if getattr(result, "blocked", False):
            return
        tool = str(getattr(result, "name", "") or getattr(call, "name", "") or "")
        content = getattr(result, "content", None)
        summary = getattr(result, "model_summary", None)
        success = _run_success(result, tool)
        runs = _package_sequence_runs(call, content)
        split = runs is not None
        if runs is None:
            runs = [(command_line(call), content)]
        for index, (command, output) in enumerate(runs):
            # The summary is of the whole result, so the last run keeps it.
            last = index == len(runs) - 1
            texts = tuple(text for text in (output, summary if last else None)
                          if isinstance(text, str) and text.strip())
            # A sequence stops at its first command that fails
            # (ManagePackagesTool.execute), so each command of it that ran
            # before the last succeeded: the result's own word is the last's.
            succeeded = success if last or success is None else True
            # A command of a sequence that ran is on the record even when it
            # printed nothing, so the latest run is the command that ran last.
            if texts or (split and command):
                self.executed_outputs.append(ExecutedOutput(
                    tool=tool, command=command, texts=texts,
                    success=succeeded,
                    resolved_path=(_successful_file_path(call, tool, output)
                                   if succeeded is True else None),
                    capture_source=(str((call.arguments or {}).get(
                        "source", "screenshot"))
                        if succeeded is True and tool == "take_screenshot"
                        and call is not None
                        and isinstance(call.arguments, dict) else None)))

    def _keep_the_act_not_run(self, result: Any, call: Any) -> None:
        """Keep an act whose card nobody answered, or that the person declined
        there, for the next turn (acts_not_run). Only an act of the person's
        own asking as the gate read it: another origin's is asked for anew."""
        outcome = getattr(result, "outcome", "")
        if (call is None or outcome not in CARD_NOT_ANSWERED | {CARD_DECLINED}
                or getattr(result, "effective_provenance", "") != "user_direct"
                or call.name not in ("write_file", "manage_packages",
                                     "manage_services", "run_command")):
            return
        args = dict(call.arguments) if isinstance(call.arguments, dict) else {}
        # The line as a person types it: pkm's --yes is the tool's own.
        line = (command_line(call).replace(" --yes", "")
                or str(args.get("path", "") or ""))
        if line:
            self.acts_not_run.append((
                line, call.name, "",
                None if call.name == "run_command" else args, outcome))

    def clear_offers(self) -> None:
        """Withdraw every offer awaiting a yes or no, and the grounding window
        that rides on one.

        Part of ``clear``, and also what emptying the model buffer needs beside
        it: an offer outliving the buffer it was made in is still taken up by
        a bare "yes" the person types afterwards.
        """
        # F3 (offer/accept fix, 2026-07-01): ALL offer slots, not just memory —
        # a "yes" in a fresh conversation must never bind to an action or ipv6
        # offer staged in a discarded one (the stale-bind-across-reset hole).
        self.pending_action_offer = None
        self.pending_write_review = ()
        self.pending_ipv6_offer = None
        self.pending_memory_offer = None
        self.pending_search_offer = None
        self.last_lapsed_offer = None
        self.pending_referent_gap = None
        self.refused_offer = None
        self.acts_not_run = []
        # M3(ii) option B + PI-Z29: the preventive-grounding window is
        # per-conversation — a discarded conversation's offer must not inject a
        # no-dispatch note into a fresh one. Clear the TTL AND the topic terms.
        self.action_offer_ttl = 0
        self.offer_in_recent_history = False
        self.offer_topic_terms = frozenset()


def new_conversation_state(embedder: Any = None,
                           window_turns: int = 10) -> ConversationState:
    """Build a conversation with its own record of everything.

    ``embedder`` is the shared embedding client the router was given. When one
    is present the conversation gets its OWN relevance index over its own turns,
    so a retrieval in one conversation cannot surface another's exchanges. A
    failure to build the index degrades this conversation to its raw history
    window and is never allowed to take a caller down — the same guarded
    construction the router used when it owned the index.
    """
    state = ConversationState()
    if embedder is not None:
        try:
            from intergen.memory import SessionTurnIndex
            state.turn_index = SessionTurnIndex(
                embedder, window_turns=max(1, window_turns))
        except Exception:  # noqa: BLE001 — memory must never be a startup risk
            import logging
            logging.getLogger(__name__).warning(
                "M2b session memory disabled for this conversation: "
                "SessionTurnIndex failed to construct; the raw history window "
                "is the only context.", exc_info=True)
            state.turn_index = None
    return state
