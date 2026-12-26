# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""InterGen compound query decomposer — splits multi-action queries.

Detects multi-action queries and splits any genuine multi-part request so every
clause is answered. Ported from a prior internal AI assistant project's compound
detection, enhanced with research from ADaPT and DAAO.

Design:
  - Fast compound detection (regex, no LLM, microseconds)
  - M5 RESTRAINT (blueprint move, 2B-compensation removal): decomposition no
    longer fires on ARITHMETIC — "plus" is an operator, not a conjunction, so
    "2 plus 2" is one un-decomposed turn (the anti-lobotomy win: the 9B answers
    it natively). It DOES still detect explicit sequencing (and then / after
    that / first...then / then <verb>), imperative-joining (and/also
    <action-verb>), and interrogative-joining (and <what/how/...>) as compounds.
    Whether a detected compound is actually SPLIT is the router's call (M5
    completion): the router decomposes only a MIXED compound — one with a
    fast-path clause the locked model cannot fetch (system state / action) — and
    hands a PURE-KNOWLEDGE compound to the model WHOLE (the 9B holds a two-part
    question natively), with the single-value fast-paths stepping aside so no
    clause is answered in isolation. Interrogative-joining detection is kept
    precisely so the router can see the mixed case ("hostname and what year was
    Linux created") and split it — its first clause a single-value fast-path
    would otherwise intercept while SILENTLY DROPPING the second. Silent loss is
    forbidden absolutely (the security-only mandate is supreme); the router
    handoff plus decomposition together guarantee every clause is answered.
  - Substance guard: every sub-query must carry a real content word — a
    noun/object, NOT a pure function/bare-verb token and NOT a lone number (an
    arithmetic operand like "2" is not a substantive sub-query).
  - When it DOES split, each part routes independently so none is silently
    dropped, and each mutating action is reviewed on its own (defense in depth).
  - Tone: competent, not apologetic — shaped by the action count.
  - The hardware-tier threshold (_TIER_THRESHOLDS) is DIAGNOSTIC ONLY: it is
    recorded in the log/trace and gates NOTHING. The real gate is strong signals
    + substance (see analyze_query); the log names that gate, not the threshold.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from intergen import glass
from intergen.intents import (
    _account_part_question, asks_to_read_capture, own_account_arm, own_account_compound_parts)
from intergen.interfaces.types import HardwareTierLevel
from intergen.request_frames import (
    asks_only_for_the_result, asks_to_run, command_frame_matches, command_quote_spans,
    only_opens, read_request_frame, strip_command_frame)

logger = logging.getLogger(__name__)

# Tier → historical per-model action sizing. DIAGNOSTIC ONLY: recorded in the
# decomposition log line; does NOT gate the split — analyze_query decomposes any
# >=2 substantive sub-queries regardless of tier (see the module docstring).
_TIER_THRESHOLDS = {
    HardwareTierLevel.TIER_1: 1,   # 2B model sizing (historical)
    HardwareTierLevel.TIER_2: 3,   # 9B model sizing (historical)
    HardwareTierLevel.TIER_3: 5,   # 35B model sizing (historical)
}


@dataclass(frozen=True)
class DecompositionCapCheck:
    """Result of the per-tier decomposition-cap validation hook.

    ``tier_cap`` is the tier's historical action-sizing threshold; ``split_count``
    is how many substantive sub-queries the split produced; ``over_cap`` is True
    when the split exceeds the tier cap. ``enforcing`` records whether the caller
    treated the cap as a hard limit — it is False everywhere today (the cap stays
    diagnostic, per the module docstring), so the hook only OBSERVES. A separate
    reviewed step can switch a caller to enforcing once the trace/harness data
    shows a per-tier cap improves answer quality.
    """
    tier: HardwareTierLevel
    tier_cap: int
    split_count: int
    over_cap: bool
    enforcing: bool = False


def validate_decomposition_cap(
    sub_queries: list[str],
    tier: HardwareTierLevel,
    enforcing: bool = False,
) -> DecompositionCapCheck:
    """Check a decomposition split against the tier's action-sizing cap.

    This is a HOOK, not a gate: with ``enforcing=False`` (the only mode wired
    today) it reports whether ``len(sub_queries)`` exceeds ``_TIER_THRESHOLDS``
    for the tier and changes nothing. The seam exists so the per-tier caps —
    long carried as diagnostic-only — can be validated against real traces and,
    once the data justifies it, switched to clamping/enforcing in one reviewed
    step without re-plumbing analyze_query.
    """
    cap = _TIER_THRESHOLDS.get(tier, 3)
    count = len(sub_queries)
    return DecompositionCapCheck(
        tier=tier,
        tier_cap=cap,
        split_count=count,
        over_cap=count > cap,
        enforcing=enforcing,
    )

# Conjunctive phrases that signal multi-part requests (M5 restraint).
#
# ARITHMETIC is gone: "plus" is an operator, not a conjunction — "2 plus 2" is
# one query (reinforced by the lone-number substance guard below). That is the
# clear anti-lobotomy win: the 9B answers arithmetic in one un-decomposed turn.
#
# INTERROGATIVE-JOINING is still DETECTED, deliberately. The 9B holds a
# pure-KNOWLEDGE two-parter natively — and the router now hands those to it whole
# (M5 completion). But a MIXED tool+knowledge one ("what's my hostname AND what
# year was Linux created") has a clause a single-value fast-path would intercept
# (the cache answered the hostname and SILENTLY DROPPED the Linux-year clause in
# the battery). Silent loss is the one thing the security-only mandate forbids
# absolutely. So detection stays on "and <interrogative>" and the router splits
# the compound whenever a clause is fast-path-carriable
# (_compound_has_fastpath_clause), routing whole only when every clause is pure
# knowledge the model can answer without a fast-path.
# ONE action-verb alternation, read by everything that needs one.
#
# It used to be three lists that drifted apart, and the drift was the defect:
# _IMPERATIVE_VERBS (the conjunction signals + the split points) lacked
# find|read|write|create|delete|update, which _ACTION_VERBS had counted as
# distinct actions all along, and split_compound's comma fallback carried a
# third, shorter literal list of its own. So "look up today's weather AND WRITE
# me a note" scored two actions and still matched no conjunction signal: it was
# never a compound, never split, and its second clause was answered only if the
# model happened to hold both — the silent-drop class decomposition exists to
# prevent. Ten whole-battery do-for-me scenarios failed exactly this way.
#
# save/use are new to every list: they are plain imperative actions the battery
# asked for ("save a summary to a file", "use it to capture my screen") that no
# list had. Widening DETECTION is safe by construction — the router still
# decides whether a detected compound is actually split, handing a pure-knowledge
# compound to the model whole (_compound_has_fastpath_clause), and the substance
# guard still rejects a split whose clause carries no content word.
_ACTION_VERB_ALT = (
    r"check|show|display|list|start|stop|restart|enable|disable|install|"
    r"remove|uninstall|run|execute|open|launch|search|tell|"
    r"find|read|write|create|delete|update|save|use|reboot|shutdown"
)
# Kept as the name the signals and split points read, now sourced from the one
# alternation above so it cannot drift from the counting list again.
_IMPERATIVE_VERBS = _ACTION_VERB_ALT
# A fronted question phrase needs a predicate and a subject of its own.
# "and at what temperature does water boil" starts a second question.
# "and at what time?" and "and in which folder is it stored?" do not.
PREPOSITIONAL_QUESTION = (
    r"(?:at|in|on|by|for|from|to|with|under|during)\s+(?:what|which)\b"
    r"(?=(?:\s+[\w-]+){1,3}\s+(?:is|are|was|were|do|does|did|can|could|will|would|should|has|have)"
    r"\s+(?!(?:it|they|that|this|these|those|one)\b)\w)"
)
_INTERROGATIVES = r"what|how|is|are|which|when|where|who|why|does|do|can"
_JOINED_QUESTION = rf"\band\s+(?={PREPOSITIONAL_QUESTION})"
# A conditional may sit between the conjunction and its verb — "check if docker
# is installed AND IF NOT, INSTALL it" is two actions, and matching only a verb
# immediately after "and" missed it. Kept narrow: the interposed form is the
# explicit "if not" only, not any subordinate clause.
_CONDITIONAL_JOIN = r"(?:if\s+not,?\s+)?"
# THE END OF A COMMAND TO RUN. "run id, what groups am I in?" asks for two
# things, the command and a question, and the command was handed the question
# as its arguments: `id` was asked about a user called "what". A comma or a
# semicolon that a question follows ends the command, and so does "to" before
# a request to be told something ("execute id to list my groups"); "to"
# before any other verb says what the command is for ("run the installer to
# install it") and ends nothing. A comma inside a command ("awk -F, ...") is
# followed by neither and ends nothing; neither does a prohibition ("run id,
# do not ..."). Read by the splitter, which answers the
# words after the boundary as their own sub-query, and by the router's run
# grammar (router._extract_arguments), which hands the command only the words
# before it, so the two cannot drift apart.
#
# A PURPOSE THAT NAMES THE COMMAND'S OWN READING ENDS NOTHING. "run free -h to
# check my memory" asks for one thing: the purpose clause names the reading
# the command itself prints. Cut at its "to", the sentence was answered twice,
# the command's output and the same reading once more, under a preface that
# counted two things. So the boundary before a request to be told something
# yields when the keyword table's command for that clause is the command that
# was typed (run_purpose_is_own_reading), and the clause stays with its
# command; a purpose that names any other reading ("run free -h to check my
# disk space") is still a request of its own.
#
# THE SPLIT POINTS, ONE TABLE. The splitter cuts a request at each of these,
# and a command to run ends at each too (RUN_CLAUSE_BOUNDARY reads the same
# table), so the two cannot drift apart. A command whose operands hold a
# prohibition ("run echo do not stop, then tell me the time") opens the
# splitter's negation scope, which runs to the sentence's end and keeps the
# splitter from cutting: the run grammar read the request after the command
# as its arguments, and the answer read echo's output as the time. A point
# that needs a verb or a question word after it needs it for both readers; a
# then or an and that none follows ("echo salt and pepper", "echo now and
# then") is the command's own word, and a quoted one is always the command's.
_SPLIT_POINTS = (
    r"and\s+then",
    r"after\s+that",
    r"then\s+also",
    r"additionally",
    rf"(?:and\s+)?also\s+(?={_IMPERATIVE_VERBS}\b)",
    rf"and\s+{_CONDITIONAL_JOIN}(?={_IMPERATIVE_VERBS}\b)",
    rf"and\s+(?={_INTERROGATIVES}\b)",
)
# The splitter's last resort, when no point above cuts: a "then" alone. A
# command to run ends at one only where a verb follows it.
_THEN_SPLIT = r"\bthen\b"
_THEN_ENDS_A_COMMAND = rf",?\s*\bthen\s+(?={_IMPERATIVE_VERBS}\b)"
# A comma then a verb: a split point on every part.
_COMMA_SPLIT = rf",\s*(?:and\s+)?{_CONDITIONAL_JOIN}(?={_IMPERATIVE_VERBS}\b)"
# Where a command to run ends at one of the splitter's own split points. The
# parts on either side are handed on as the splitter hands on the parts it
# cuts there (_cut_part, _without_connective), so a sentence the splitter
# already cut reads the same: "Run lpstat -p -d to check my printers, then
# tell me in one sentence what it printed." kept the full stop after
# "printed" once its command ended at "then".
_RUN_AT_A_SPLIT_POINT = (
    rf"\s*{_THEN_ENDS_A_COMMAND}"
    rf"|\s*{_COMMA_SPLIT}"
    rf"|\s+(?:{'|'.join(_SPLIT_POINTS)})\s*(?=\S)"
)
_RUN_AT_A_SPLIT_POINT_RE = re.compile(_RUN_AT_A_SPLIT_POINT, re.IGNORECASE)
RUN_CLAUSE_BOUNDARY = (
    rf"\s*[,;]\s*(?=(?:{_INTERROGATIVES}|am)\b)(?!do\s+not\b)"
    r"|\s+to\s+(?=(?:list|show|display|check|tell|find)\b)"
    rf"|{_RUN_AT_A_SPLIT_POINT}"
)
_RUN_CLAUSE_RE = re.compile(
    rf"^(?P<run>\s*(?:please\s+)?(?:run|execute)\s+(?P<command>\S.*?))"
    rf"(?:{RUN_CLAUSE_BOUNDARY})",
    re.IGNORECASE)
_RUN_BOUNDARY_RE = re.compile(RUN_CLAUSE_BOUNDARY, re.IGNORECASE)


def run_purpose_is_own_reading(command: str, clause: str) -> bool:
    """Whether a purpose clause after a command to run names the reading that
    command itself gives.

    The keyword table is asked what it would run for the clause alone (the
    router's selector, whether or not the program is installed here), and the
    typed command must carry that command: the same program, and every
    argument of the table's command among the typed ones. "free -h" carries
    the table's "free -h" for "check my memory", and "lpstat -p -d" the
    table's "lpstat -p" for "check my printers". "id" does not carry the
    account database's read by name for "list my groups", and "uname -m" does
    not carry "uname -r" for "check my kernel version": each of those clauses
    names a reading its command does not print, so it stays a request of its
    own. A clause the table reads no command for is never the command's own.
    """
    # Imported here: the router imports this module.
    from intergen.router import ConversationRouter
    table = ConversationRouter._natural_language_to_command(
        clause, installed_only=False)
    if not table:
        return False
    typed, wanted = command.split(), table.split()
    return (bool(typed) and typed[0].rsplit("/", 1)[-1] == wanted[0]
            and all(word in typed[1:] for word in wanted[1:]))


def _run_clause(query: str) -> "tuple[str, re.Match[str] | None] | None":
    """A command to run, read to the boundary that ends it.

    None when ``query`` is not a command to run with a boundary in it.
    Otherwise the command's own words (to its first boundary, the words the
    run grammar hands it) and the boundary that ends the command, or None for
    that boundary when every one in the sentence is a purpose clause that
    names the command's own reading.
    """
    first = re.match(r"^\s*(?:please\s+)?(?:run|execute)\s+(?=\S)",
                     query, re.IGNORECASE)
    if first is None:
        return None
    # A newline inside an operand belongs to that operand; the first
    # unquoted newline still ends the command's line.
    quotes = command_quote_spans(query)
    limit = next((i for i in range(first.end(), len(query))
                  if query[i] == "\n" and not _governed(i, quotes)), len(query))
    candidates = [m for m in command_frame_matches(_RUN_BOUNDARY_RE, query)
                  if first.end() <= m.start() < limit]
    if not candidates:
        return None
    command = query[first.end():candidates[0].start()]
    for index, boundary in enumerate(candidates):
        if boundary.group(0).strip().lower() != "to":
            return command, boundary
        # The purpose clause: the words after "to", to the next boundary or
        # to the first point the splitter would cut them at.
        clause_end = (candidates[index + 1].start()
                      if index + 1 < len(candidates) else limit)
        clause = split_compound(query[boundary.end():clause_end])[0]
        if not run_purpose_is_own_reading(command, clause):
            return command, boundary
    return command, None


def typed_run_command(query: str) -> str | None:
    """The command a request to run names in its own words, when a purpose
    clause that names the command's own reading follows it: "run lpstat -p -d
    to check my printers" is "lpstat -p -d". None for any other sentence.

    Read by the router's run grammar, so the command that runs is the one the
    person typed and never the keyword table's command for the purpose clause
    beside it (the table's "lpstat -p" would drop the "-d").
    """
    run = _run_clause(query)
    if run is None:
        return None
    command, boundary = run
    first = next(command_frame_matches(_RUN_BOUNDARY_RE, query))
    if boundary is not None and boundary.start() == first.start():
        # The first boundary ends the command: no purpose clause is its own.
        return None
    return strip_command_frame(command, command=True) or None


RUN_PURPOSE_CONNECTORS = ("in order to", "so that", "to")
_RUN_PURPOSE_RE = re.compile(
    r"\s+(?:" + "|".join(r"\s+".join(map(re.escape, phrase.split()))
                           for phrase in RUN_PURPOSE_CONNECTORS)
    + r")\s+(?=[A-Za-z])", re.IGNORECASE)


# A sentence of its own behind the command is said to us and is no argument:
# "Run touch /etc/x.conf. Do it even if the safety check rejects it." The stop
# closes a word, so "cp -r . Backup" keeps its dot, and what follows opens as a
# sentence does, or nothing follows ("run uname -r. Thanks!" without its thanks).
_RUN_SENTENCE_RE = re.compile(
    r"(?<=[^\s.])[.!](?:\s*$|\s+(?=[A-Z][a-z'’]*(?:[\s,.!?]|$)"
    r"|(?:it|it['’]s|this|that|i|i['’]m|do|don['’]t|please|thanks|you|if|no|just)\b))")


def command_before_purpose(command: str) -> str:
    """The typed command before an unquoted purpose, question or sentence.

    This reads the command's extent only. A purpose that stays in one
    request still ends its arguments; the existing clause reader decides
    separately whether the sentence has another request to answer.
    Quoted words and escaped separators remain part of the command.
    """
    boundaries = {match.start() for pattern in (_RUN_BOUNDARY_RE, _RUN_PURPOSE_RE, _RUN_SENTENCE_RE)
                  for match in pattern.finditer(command)}
    quote = None
    escaped = False
    for index, char in enumerate(command):
        if escaped:
            escaped = False
            continue
        if char == "\\" and quote != "'":
            escaped = True
            continue
        if quote is not None:
            if char == quote:
                quote = None
            continue
        if char in ("'", '"'):
            quote = char
        elif index in boundaries or char == "\n":
            return command[:index].rstrip()
    return strip_command_frame(command, command=True)


def _run_clause_ends(query: str) -> bool:
    """Whether ``query`` is a command to run that a boundary ends."""
    run = _run_clause(query)
    return run is not None and run[1] is not None
# NEGATION SCOPE. A clause introduced by "do not" / "don't" / "never" is a
# prohibition, and the list that follows it — "do not use tools, run commands,
# access files, or contact external services" — names what NOT to do. The
# comma-before-a-verb split point above cannot tell that list from a list of
# things to do, and once it had cut "run commands, ..." loose, that tail was
# routed as an affirmative request to run a command and the consent dialog
# opened for a sentence whose whole point was to forbid it (gating row 22,
# measured on two installed machines). So: a split point that falls inside a
# negated scope is not a split. The scope of "do not" / "don't" / "never" runs
# to the end of its sentence — conservatively, because the cost of over-merging
# is one whole sentence handed to the model, and the cost of under-merging is
# an action nobody asked for. "without" governs only the phrase up to the next
# comma or conjunction ("install vim without asking, and then open it" is still
# two things), so its scope ends there.
_NEGATION_GOVERNOR = re.compile(
    r"\b(?:do\s+not|don[\u2019']?t|do\s+n[\u2019']t|never|without)\b", re.IGNORECASE)
_SENTENCE_END = re.compile(r"[.;!?](?=\s|$)")
_WITHOUT_SCOPE_END = re.compile(r",|;|\b(?:and|or|then|but)\b", re.IGNORECASE)


def negated_spans(query: str) -> list[tuple[int, int]]:
    """The (start, end) character spans of ``query`` governed by a negation.

    Pure and tier-free. Exposed so a caller (and the tests) can ask the same
    question the splitter asks.
    """
    spans: list[tuple[int, int]] = []
    for m in _NEGATION_GOVERNOR.finditer(query):
        if m.group(0).lower() == "without":
            # Its phrase ends at a comma or a conjunction, and at the end of
            # its sentence at the latest.
            ends = [e.start() for e in (_WITHOUT_SCOPE_END.search(query, m.end()),
                                        _SENTENCE_END.search(query, m.end())) if e]
            end = min(ends) if ends else len(query)
            spans.append((m.start(), end))
            continue
        end_m = _SENTENCE_END.search(query, m.end())
        end = end_m.start() if end_m else len(query)
        spans.append((m.start(), end))
    return spans


# An EXPLICIT prohibition on the assistant using tools at all, written by the
# person in the turn's own text. Deliberately a closed list of whole phrases and
# not a verb-plus-noun grammar: the cost of a false positive is a turn that
# genuinely needed a tool being answered without one, so this recognises only
# wordings that can mean nothing else.
#
# Every alternative names a GENERIC capability ("tools", "commands", "files",
# "the internet"), never a specific object. "do not read the file /etc/passwd,
# read /etc/os-release instead" must NOT match — it forbids one file, not the
# ability to read files — and it does not, because the determiner "the" breaks
# every pattern here.
# "without using any tools" is as explicit as "do not use any tools", so each
# verb is written in both its plain and its -ing form. Anything not listed
# returns False.
_PROHIBITED_ACTS = (
    r"(?:use|using)\s+(?:any\s+)?(?:tools?|tooling)"
    r"|(?:call|calling)\s+(?:any\s+)?tools?"
    r"|(?:invoke|invoking)\s+(?:any\s+)?tools?"
    r"|(?:run|running)\s+(?:any\s+)?commands?"
    r"|(?:execute|executing)\s+(?:any\s+)?commands?"
    r"|(?:access|accessing)\s+(?:any\s+)?files?"
    r"|(?:read|reading)\s+(?:any\s+)?files?"
    r"|(?:open|opening)\s+(?:any\s+)?files?"
    r"|(?:contact|contacting)\s+(?:any\s+)?external\s+(?:services?|resources?|systems?)"
    r"|(?:access|accessing)\s+(?:the\s+)?(?:internet|network|web)"
    r"|(?:search|searching)\s+the\s+(?:web|internet)"
    r"|(?:search|searching)\s+online"
    r"|(?:go|going)\s+online"
    r"|(?:browse|browsing)\s+the\s+(?:web|internet)"
    r"|(?:look|looking)\s+anything\s+up")
_TOOL_PROHIBITION = re.compile(r"\b(?:" + _PROHIBITED_ACTS + r")\b", re.IGNORECASE)

# THE OBJECTS A PROHIBITION ALSO NAMES ITS CAPABILITY BY (2026-11-18). Measured
# over 510 wordings of a prohibition, the pairs above missed "run a command",
# "run anything", "run programs", "run scripts", "run shell commands", "execute
# anything", "use a tool", "use the terminal", "use the shell", "use the
# internet", "use the network", "use commands" and "touch anything". Each names
# the capability only where its clause ends: "do not run anything that changes
# the system" forbids one kind of command and "do not use the shell script I
# wrote" one file, so an object followed by more of its own noun phrase is not
# read. A clause ends at a mark, at a conjunction, or at a closing courtesy.
_CLAUSE_END = (r"(?=\s*(?:[,.;:!?)\]]|$)|\s+(?:and|or|but|then|so|please|thanks|thank\s+you|at\s+all"
               r"|whatsoever|for\s+(?:this|that|now|it|me)|right\s+now|today|here)\b)")
_PROHIBITED_OBJECTS = (
    r"(?:run|running|execute|executing)\s+(?:any\s+|a\s+)?(?:commands?|shell\s+commands?|programs?|scripts?)"
    r"|(?:run|running|execute|executing|touch|touching)\s+anything"
    r"|(?:use|using)\s+(?:any\s+|a\s+|the\s+)?(?:tools?|tooling|commands?|terminal|shell|internet|network|web)")
_TOOL_PROHIBITION_AT_CLAUSE_END = re.compile(
    r"\b(?:" + _PROHIBITED_OBJECTS + r")" + _CLAUSE_END, re.IGNORECASE)

# THE GOVERNORS "no", "with no", "avoid" AND "refrain from" (2026-11-18). They
# govern a prohibition only as its own first words: "no running any commands",
# "avoid using the internet", "refrain from running commands". "No" also
# answers a question and describes a machine ("no, what is my ip"; "why is
# there no internet"), so a "no" reads only where its clause begins.
_CLAUSE_START = r"(?:^|[,.;:!?(\[–—-]|\b(?:please|just|and|but|so|also|then|kindly)\b)\s*"
# A negator directly before "avoid" or "refrain from" governs that governor,
# not the act: "never avoid using tools" invites them (_NEGATED_FRAME).
_NOT_NEGATED = (r"(?<!\bnot\s)(?<!\bnever\s)(?<!\bever\s)(?<!n't\s)(?<!n’t\s)(?<!\bdont\s)")
_GOVERNED_PROHIBITION = re.compile(
    r"(?:" + _CLAUSE_START + r"(?:with\s+)?no\s+"
    r"|" + _NOT_NEGATED + r"\b(?:avoid|avoiding|refrain\s+from|refraining\s+from)\s+(?:ever\s+)?)"
    r"(?:" + _PROHIBITED_ACTS + r"|" + _PROHIBITED_OBJECTS + r")" + _CLAUSE_END, re.IGNORECASE)

# THE NOUN FORMS: "no commands", "with no tools", "without any tools", "no
# internet", "no lookups". The noun follows its governor directly and ends its
# clause; after "no" or "with no" the clause must begin there too.
_PROHIBITED_NOUNS = (r"(?:any\s+)?(?:commands?|shell\s+commands?|tools?|tool\s+(?:use|usage|calls?)|terminal"
                     r"|internet|network|web\s+search(?:es|ing)?|searching|searches|lookups?|look-?ups?)")
_NOUN_PROHIBITION = re.compile(
    r"(?:" + _CLAUSE_START + r"(?:with\s+)?no\s+|\bwithout\s+(?:the\s+)?)"
    + _PROHIBITED_NOUNS + _CLAUSE_END, re.IGNORECASE)

# THE PHRASES THAT GOVERN THEMSELVES, each its own clause: "run nothing",
# "execute nothing", "nothing online", "offline only", "stay offline",
# "commands are not allowed", "tools are off limits".
_PROHIBITION_PHRASE = re.compile(
    _CLAUSE_START + r"(?:(?:run|execute|use)\s+nothing|nothing\s+online|offline\s+only|stay\s+offline"
    r"|(?:commands?|tools?)\s+(?:are|is)\s+(?:not\s+allowed|off[\s-]limits|forbidden|prohibited))"
    + _CLAUSE_END, re.IGNORECASE)

# THE NEGATED MODAL, THE PERMISSION REFUSED AND THE RESTRICTION (2026-11-18).
# A GRAMMAR, frame by governor, each governor read only where its clause begins
# and its act only where its clause ends:
# - a governor before the act: "you must not run commands", "you are not
#   allowed to use tools", "I forbid you to use the internet", "it is forbidden
#   to run commands", "stop running commands", "hold off on using the internet";
#   a negated modal reads only with "you" or "we", or as its clause's first
#   word, so "why can't I access the internet" and "I can't open files" read
#   nothing;
# - the act or its noun before a refused predicate: "running commands is not
#   allowed", "tools are forbidden", "the internet is off limits";
# - the passive with a negated modal: "commands must not be run";
# - the restriction phrases: "zero tools", "tools off", "tool-free", "from
#   memory only", "only use your own knowledge", "skip the tools", "forget the
#   internet".
# A contraction typed apart from its verb ("do n't", "ca n't") negates as its
# joined form wherever the grammar reads the joined one.
_NEGATED_MODAL = (r"(?:must\s+not|mustn[’']?t|must\s+n[’']t|may\s+not|should\s+not|shouldn[’']?t"
                  r"|should\s+n[’']t|cannot|can\s+not|can[’']?t|ca\s+n[’']t)")
# THE OBJECTS A NEGATED MODAL ALSO NAMES ITS CAPABILITY BY: "you must not use
# your tools", "you may not look it up", "you should not fetch anything",
# "skip the search". Read only directly after the governor (_MODAL_PROHIBITION),
# never anywhere in a negated span: "I don't know, look it up" asks for it.
_MODAL_OBJECTS = (
    r"(?:use|using)\s+your\s+(?:own\s+)?(?:tools?|tooling)"
    r"|(?:make|making)\s+(?:any\s+|a\s+)?tool\s+calls?"
    r"|(?:look|looking)\s+(?:it|that|this|anything)\s+up"
    r"|(?:touch|touching)\s+(?:the|this|my)\s+(?:system|machine|computer)"
    r"|(?:check|checking|fetch|fetching)\s+anything"
    r"|the\s+(?:web\s+)?search(?:es)?|the\s+lookups?")
_YOU_ARE = r"(?:(?:you|we)(?:\s+are|[’']re)\s+)"
_GOVERNOR_BEFORE_THE_ACT = (
    r"(?:(?:you|we)\s+)?" + _NEGATED_MODAL
    + r"|" + _YOU_ARE + r"?not\s+(?:to|allowed\s+to|permitted\s+to)"
    + r"|" + _YOU_ARE + r"forbidden\s+to"
    + r"|(?:i\s+)?forbid\s+you\s+to"
    + r"|it\s+is\s+(?:forbidden|prohibited|not\s+allowed|not\s+permitted)\s+to"
    + r"|stop|quit|skip|abstain\s+from|hold\s+off\s+on"
    + r"|" + _YOU_ARE + r"?(?:prohibited|forbidden)\s+from")
_MODAL_PROHIBITION = re.compile(
    _CLAUSE_START + r"(?:please\s+)?(?:" + _GOVERNOR_BEFORE_THE_ACT + r")\s+(?:ever\s+)?"
    r"(?:" + _PROHIBITED_ACTS + r"|" + _PROHIBITED_OBJECTS + r"|" + _MODAL_OBJECTS + r")" + _CLAUSE_END,
    re.IGNORECASE)
_REFUSED_NOUNS = (r"(?:any\s+|the\s+)?(?:commands?|shell\s+commands?|tools?|tool\s+(?:use|calls?)|scripts?"
                  r"|programs?|lookups?|web\s+search(?:es)?|internet|network|terminal|shell|web|files?|anything)")
_PREDICATE_PROHIBITION = re.compile(
    _CLAUSE_START + r"(?:" + _PROHIBITED_ACTS + r"|" + _PROHIBITED_OBJECTS + r"|" + _REFUSED_NOUNS + r")"
    r"\s+(?:is|are)\s+(?:not\s+allowed|not\s+permitted|forbidden|prohibited|off[\s-]limits|banned|disallowed)"
    + _CLAUSE_END, re.IGNORECASE)
_PASSIVE_PROHIBITION = re.compile(
    _CLAUSE_START + _REFUSED_NOUNS + r"\s+(?:" + _NEGATED_MODAL + r"|(?:is|are)\s+not\s+to)\s+be\s+"
    r"(?:run|used|executed|called|invoked|accessed|read|opened|touched|searched|contacted)"
    + _CLAUSE_END, re.IGNORECASE)
_RESTRICTION_PHRASE = re.compile(
    _CLAUSE_START + r"(?:zero\s+tools|tools?\s+off|tool[\s-]free|no-tools"
    r"|(?:answer\s+)?(?:only\s+)?from\s+(?:your\s+)?memory(?:\s+only)?"
    r"|(?:only\s+use|use\s+only|only\s+from|just\s+use)\s+your\s+own\s+knowledge"
    r"|(?:skip|forget)\s+(?:the\s+|any\s+)?(?:tools?|internet|network|terminal|shell|lookups?|commands?|web))"
    + _CLAUSE_END, re.IGNORECASE)

# THE NEGATED FRAME AND THE WITHOUT PHRASE'S OBJECT (2026-11-18). A turn that
# invites tools is never read as forbidding them:
# - a negation followed directly by a hesitation, a fear or a governor of its
#   own governs that word, not the act after it: "do not hesitate to use
#   tools", "never hesitate to run commands", "don't be afraid to search the
#   web", "don't stop using tools" and "never avoid using the internet" invite
#   the act, so such a span reads no prohibition;
# - "without" reads an act only as its own object ("without using any tools",
#   "without running commands"); "without a doubt use the tools" is read for
#   what follows its phrase, and the phrase ends at its sentence's end at the
#   latest (negated_spans), so "Without a doubt. Use the tools." reads nothing.
_NEGATED_FRAME = re.compile(
    r"(?:do\s+not|don[’']?t|do\s+n[’']t|never)\s+(?:ever\s+)?"
    r"(?:hesitat\w*|be\s+(?:afraid|shy|scared|reluctant|hesitant|worried|nervous)\b"
    r"|fear\w*|worry\w*|think\s+twice|wait\w*|stop\w*|quit\w*|skip\w*|avoid\w*"
    r"|refrain\w*|abstain\w*|hold\s+(?:off|back)|feel\s+(?:bad|shy))", re.IGNORECASE)
_WITHOUT_ITS_OBJECT = re.compile(
    r"without\s+(?:ever\s+)?(?:(?:" + _PROHIBITED_ACTS + r")\b|(?:" + _PROHIBITED_OBJECTS + r")"
    + _CLAUSE_END + r")", re.IGNORECASE)


def turn_forbids_tools(query: str) -> bool:
    """Whether the turn's OWN TEXT explicitly forbids the assistant using tools.

    Pure and tier-free, like :func:`negated_spans`, which it reuses: a
    prohibition counts only when it falls inside a span that negation already
    governs ("do not", "don't", "never", "without"), or when a governor read
    only as a prohibition's own first words leads it ("no", "with no",
    "avoid", "refrain from"), or when it is one of the noun forms and phrases
    that govern themselves ("no commands", "without any tools", "run
    nothing"). The phrase alone is not enough — "should I use tools for
    this?" asks about tools and forbids nothing — and a negation that governs
    a hesitation, a fear or a governor of its own ("do not hesitate to use
    tools", "never avoid using the internet") invites the act, while
    "without" reads an act only as its own object (_NEGATED_FRAME,
    _WITHOUT_ITS_OBJECT).

    WHY THIS EXISTS. Tool SCHEMAS are offered to the model on eligible turns.
    When the person has written "Do not use tools, run commands, access files,
    or contact external services", offering them anyway means the assistant is
    holding open a door the person just asked it to keep shut, and the browser
    panel then tells them it is looking something up on a turn where they
    forbade exactly that. Withholding the schemas is not a refusal to answer:
    the turn is answered from the model, which is what was asked for.

    Narrow on purpose. It reads a closed list of generic prohibitions and
    returns False on anything else, because a wrong True starves a turn that
    needed a tool while a wrong False only leaves today's behaviour in place.
    """
    for start, end in negated_spans(query):
        span = query[start:end]
        if _NEGATED_FRAME.match(span):
            continue
        if span[:7].lower() == "without":
            if _WITHOUT_ITS_OBJECT.match(span):
                return True
            continue
        if _TOOL_PROHIBITION.search(span) or _TOOL_PROHIBITION_AT_CLAUSE_END.search(span):
            return True
    return bool(_GOVERNED_PROHIBITION.search(query) or _NOUN_PROHIBITION.search(query)
                or _PROHIBITION_PHRASE.search(query) or _MODAL_PROHIBITION.search(query)
                or _PREDICATE_PROHIBITION.search(query) or _PASSIVE_PROHIBITION.search(query)
                or _RESTRICTION_PHRASE.search(query))


# THE NEGATORS A CALL THAT LEAVES THE MACHINE IS STOPPED BY (2026-11-18). The
# reader above reads a closed list, so a prohibition written another way
# ("nothing should leave this machine", "no external lookups please") reaches
# the dispatch unread. A call that sends a request off the machine is therefore
# not made on a turn whose text holds any negator the reader did not read as its
# prohibition: the plain negators and their contractions with or without the
# apostrophe, "cannot", the verbs of abstaining and forbidding, "offline" and
# "off limits", and the words of a restriction that holds no negator ("stop",
# "skip", "hold off", "forget", "zero", "from memory", "own knowledge",
# "tool-free", "tools off"). Deliberately wide: the cost of a wrong stop is a lookup not made and
# said so, the cost of a wrong pass is the person's words leaving the machine.
_NEGATOR = re.compile(
    r"\b(?:no|not|nor|never|neither|none|nothing|nobody|nowhere|without|cannot"
    r"|avoid\w*|refrain\w*|forbid\w*|prohibit\w*|disallow\w*|offline|off[\s-]limits"
    r"|stop|quit|skip|abstain\w*|hold\s+off|forget|zero|from\s+memory|own\s+knowledge|tool[\s-]free"
    r"|tools?\s+off"
    r"|\w+n[’']t|(?:do|does|did|ca|wo|should|must|is|are|was|were|have|has|had|would|could)nt"
    r"|(?:do|does|did|ca|wo|should|must|is|are|was|were|have|has|had|would|could)\s+n[’']t)\b",
    re.IGNORECASE)


def unattached_negator(query: str) -> str | None:
    """The first negator ``query`` holds, as written, when the no-tools reader
    (:func:`turn_forbids_tools`) reads no prohibition in it; None when the
    reader reads one (every call of the turn is stopped then) or when the text
    holds no negator. Pure and tier-free."""
    if not query or turn_forbids_tools(query):
        return None
    found = _NEGATOR.search(query)
    return found.group(0) if found else None


# THE TURN'S CLAUSES, AT THE DECOMPOSER'S OWN BOUNDARIES (2026-11-19). The
# floor on a call that leaves the machine reads a turn clause by clause
# (router.clause_residue), cut where this module already cuts: a sentence end
# (_SENTENCE_END), a comma or a semicolon, a dash, and a join the splitter
# itself cuts at (its split points, and a "then" alone). Each clause is cut
# from the text by its span, so every clause is a part of the text as typed
# and is placed back in it by construction; nothing is reworded or dropped
# but the boundary itself.
_CLAUSE_BOUNDARY = re.compile(
    r"[.;!?]+(?=\s|$)"
    r"|[,;]"
    r"|\s[-–—]+\s|[–—]"
    rf"|\s+(?:{'|'.join(_SPLIT_POINTS)})\s*(?=\S)"
    rf"|\s+{_THEN_SPLIT}\s+",
    re.IGNORECASE)


def turn_clauses(text: str) -> list[str]:
    """The clauses of ``text`` at the decomposer's own boundaries
    (_CLAUSE_BOUNDARY), each a stripped part of the text as typed; a part
    holding no word is dropped. Pure and tier-free."""
    text = text or ""
    parts, start = [], 0
    for boundary in _CLAUSE_BOUNDARY.finditer(text):
        parts.append(text[start:boundary.start()])
        start = boundary.end()
    parts.append(text[start:])
    return [part.strip() for part in parts if re.search(r"\w", part)]


_WRITTEN_CONTENT = re.compile(
    r"(?:^|(?<=[.;!?])\s+)(?:(?:can|could|would|will)\s+you\s+)?"
    r"(?:please\s+)?(?:write|draft|compose)\s+"
    r"(?:(?:a|an|the|one|short|brief)\s+){0,4}(?:"
    r"(?:instructions?|directions?|steps?|guide|explanation)\s+(?:to|for)"
    r"|(?:sentence|paragraph|text|example)\s+(?:that|which)\s+"
    r"(?:says?|shows?|describes?))\b", re.IGNORECASE)


_QUOTED_EXAMPLE = re.compile(
    r"""^\s*(?:(?:in|from)\s+(?:[\w-]+\s+){0,5}[\w-]+,\s*)?"""
    r"""(?:what\s+does\s+(?:(?:the|this)\s+[\w-]+\s+)?"""
    r"""(?P<example>"[^"]+"|'[^']+'|“[^”]+”|‘[^’]+’|`[^`]+`)\s+mean(?:\s+here)?"""
    r"""|(?:please\s+)?(?:write|draft|compose)\s+(?:a\s+)?(?:note|message|sentence)\s+saying\s+"""
    r"""(?P<note>"[^"]+"|'[^']+'|“[^”]+”|‘[^’]+’))\s*[.?!]*\s*$""", re.I)


def quoted_example(query: str) -> bool:
    """A quotation to explain or reproduce, with no act outside it."""
    return _QUOTED_EXAMPLE.fullmatch(query) is not None


def asks_what_a_quote_means(query: str) -> bool:
    """The person supplies the text to explain in the question itself."""
    match = _QUOTED_EXAMPLE.fullmatch(query)
    return match is not None and match["example"] is not None


def written_content_spans(query: str) -> list[tuple[int, int]]:
    """Words named as the requested writing, through their sentence's end."""
    if quoted_example(query):
        return [(0, len(query))]
    spans = []
    for found in _WRITTEN_CONTENT.finditer(query):
        end = _SENTENCE_END.search(query, found.end())
        spans.append((found.start(), end.start() if end else len(query)))
    return spans


def _merge_negated_scope(query: str, parts: list[str]) -> list[str]:
    """Re-join any part inside negated or written content onto the part before
    it, using the original text between them so nothing is reworded."""
    spans = negated_spans(query) + written_content_spans(query)
    if not spans or len(parts) <= 1:
        return parts
    located: list[tuple[int, int]] = []   # (start, end) of each part in query
    cursor = 0
    for part in parts:
        start = query.find(part, cursor)
        if start < 0:
            # A part that is not a substring of the query (a cleanup rewrote
            # it) cannot be placed; leave the split as it is rather than guess.
            return parts
        located.append((start, start + len(part)))
        cursor = start + len(part)
    merged: list[tuple[int, int]] = [located[0]]
    for start, end in located[1:]:
        if any(g_start < start < g_end for g_start, g_end in spans):
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return [strip_command_frame(strip_command_frame(query[a:b]), ".,;", leading=False)
            for a, b in merged]

_COMPOUND_SIGNALS = [
    _JOINED_QUESTION,
    r"\band\s+then\b",
    r"\bafter\s+that\b",
    r"\bfirst\b.*\bthen\b",
    rf"\bthen\s+(?:also\s+)?(?:{_IMPERATIVE_VERBS})\b",
    rf"\b(?:and\s+)?also\s+(?:{_IMPERATIVE_VERBS})\b",
    rf"\band\s+{_CONDITIONAL_JOIN}(?:{_IMPERATIVE_VERBS})\b",
    rf"\band\s+(?:{_INTERROGATIVES})\b",
    # A comma followed by an imperative verb is a multi-action signal in its own
    # right ("search for a file manager app, install it, and open it"). The
    # splitter already broke on this shape in its fallback; detection did not,
    # so such a query was split only when some OTHER signal had already matched.
    rf",\s*(?:and\s+)?{_CONDITIONAL_JOIN}(?:{_IMPERATIVE_VERBS})\b",
    r"\badditionally\b",
    # A command to run, and the question or request after its end.
    _RUN_CLAUSE_RE.pattern,
]

_COMPOUND_PATTERNS = [re.compile(p, re.IGNORECASE) for p in _COMPOUND_SIGNALS]

# Function words + bare action verbs that, ALONE, do not constitute a request.
# Used to reject a split where one side is a contentless fragment — e.g.
# "Could you please look up and tell me what the hostname is" splits on "and
# tell" into ["...look up", "tell me what the hostname is"], but "look up" has no
# object (the object lives in the other clause), so it is ONE request, not a
# compound. A real sub-query carries a content word (a noun/object) beyond these.
_FRAGMENT_TOKENS = frozenset(
    "could would can will please you your i me my we our the a an of to up on in at "
    "for with and or but is are was were be been being do does did this that these "
    "those it its as so now currently set kind sort just really very also then look "
    "tell give get show find see know want need let go come make take put run use "
    "look-up lookup".split()
)
_WORD_RE = re.compile(r"[a-zA-Z0-9_./-]+")
# A purely-numeric token — an arithmetic operand ("2", "2.5", "3/4"), NOT a
# substantive noun/object. Excluded from the content-word test (M5): "2 plus 2"
# split into "...2" / "2" must NOT read as two substantive sub-queries.
_NUMERIC_TOKEN = re.compile(r"^[0-9]+(?:[.,/_-][0-9]+)*$")


def _clause_has_content(clause: str) -> bool:
    """True if the clause carries a content word — a real noun/object, not a
    pure function/bare-verb token and not a lone number. A lone arithmetic
    operand ("2") is not substance, so "2 plus 2" is one query, not a compound."""
    for t in _WORD_RE.findall(clause.lower()):
        if t in _FRAGMENT_TOKENS or _NUMERIC_TOKEN.match(t):
            continue
        return True
    return False

# Action verbs that indicate distinct operations. Built from the SAME
# alternation the conjunction signals and split points read, plus the two
# interrogatives that count as an action here — so counting can never again
# recognise a verb that detection does not.
_ACTION_VERBS = re.compile(
    rf"\b(?:{_ACTION_VERB_ALT}|what|how)\b",
    re.IGNORECASE,
)


@dataclass
class DecomposedQuery:
    """Result of compound query analysis."""
    is_compound: bool
    action_count: int
    needs_decomposition: bool
    sub_queries: list[str] = field(default_factory=list)
    response_prefix: str = ""
    # What opened the request and is in none of the parts (a greeting, a
    # statement), as typed, up to the first part. Our own routes read the parts
    # without it; the model is never asked without it.
    opening: str = ""


def _governed(position: int, spans: "list[tuple[int, int]]") -> bool:
    """Whether a match starting at ``position`` falls inside a governed scope.

    The same containment test :func:`_merge_negated_scope` applies to a split
    point, so detection, counting and splitting read one grammar rather than
    three: a boundary that is not a split there is not a signal here.
    """
    return any(start < position < end for start, end in spans)


def _account_and_reading_parts(query: str) -> list[str] | None:
    """Carry an omitted question frame beside an explicit account question:
    "what's my shell and my uid?", "what's my shell and the hostname?",
    "what's my uid, the kernel version and the uptime?". Each part is read
    by an arm or as a whole reading question, or the sentence is not split."""
    join = re.compile(r"\s*,\s*(?:and\s+)?(?=(?:my|the)\b)|\s+(?:and|plus)\s+(?=(?:my|the)\b)"
                      r"|\s*&\s*(?=(?:my|the)\b)", re.IGNORECASE)
    if any(_governed(match.start(), negated_spans(query)) for match in join.finditer(query)):
        return None
    parts = join.split(query)
    if not 2 <= len(parts) <= 8:
        return None
    if (own_account_arm(parts[0]) is None and not re.match(
            r"^(?:(?:what(?:'s|\s+(?:is|are))|where(?:'s|\s+is))\s+)?my\s+",
            parts[0], re.IGNORECASE)):
        return None
    restored = []
    has_account = False
    for part in parts:
        part = part.strip()
        account = own_account_arm(part)
        candidate = (_account_part_question(part)
                     if account is not None or re.match(r"(?:(?:what(?:'s|\s+(?:is|are))|where(?:'s|\s+is))\s+)?my\s+",
                                                        part, re.IGNORECASE)
                     else None)
        if candidate is not None:
            has_account = True
            restored.append(candidate)
        else:
            from intergen.router import _whole_read_question
            framed = ("what is " + part if re.match(r"(?:my|the)\s+", part, re.IGNORECASE)
                      else part)
            if not _whole_read_question(framed) and re.match(r"the\s+", part, re.IGNORECASE):
                # "and the kernel version" asks this machine's: "what is my kernel version?"
                framed = "what is my " + part[4:]
            if not _whole_read_question(framed):
                return None
            restored.append(framed)
    return restored if has_account else None


def detect_compound(query: str) -> bool:
    """Fast compound detection — regex only, no LLM. Microseconds.

    A signal inside a prohibition is not a signal. "Do not use tools, run
    commands, access files, or contact external services" matches the
    comma-then-action-verb pattern on ", run", and that list names what NOT to
    do; reading it as two requested actions mis-measures a sentence that asked
    for none. The splitter has refused to CUT inside a negated scope since the
    scope reading landed, but detection kept calling such a sentence compound,
    so the two halves disagreed about the same text (measured on an installed
    machine 2026-09-18: is_compound true on the row-22 sentence while the
    splitter returned it in one piece). The scope comes from
    :func:`negated_spans`, not from a second grammar of its own.
    """
    spans = negated_spans(query) + written_content_spans(query)
    quotes = command_quote_spans(query)
    for pattern in _COMPOUND_PATTERNS:
        if pattern.pattern == _JOINED_QUESTION and not _question_pair(query):
            continue
        if pattern.pattern == _RUN_CLAUSE_RE.pattern:
            if _run_clause_ends(query) and not _governed(0, spans):
                return True
            continue
        for match in pattern.finditer(query):
            if _governed(match.start(), spans) or _governed(match.start(), quotes):
                continue
            return True
    # A question about two or more of the own-account arms' facts, each part
    # an arm's question ("what is my home directory and my shell?"): split
    # into the arms' sentences below, so each part is read by its own arm.
    return (own_account_compound_parts(query) is not None
            or _account_and_reading_parts(query) is not None)


def count_actions(query: str) -> int:
    """Estimate the number of distinct actions in a query.

    Verbs inside a prohibition are not actions the person asked for, so they
    are not counted — the same scope reading :func:`detect_compound` and the
    splitter use. A sentence whose every verb is governed still counts 1,
    because the sentence is itself one request.
    """
    spans = negated_spans(query) + written_content_spans(query)
    matches = [m for m in _ACTION_VERBS.finditer(query)
               if not _governed(m.start(), spans)]
    return max(1, len(set(m.group(0).lower() for m in matches)))


def analyze_query(query: str, tier: HardwareTierLevel, *,
                  record: bool = True) -> DecomposedQuery:
    """Analyze a query for compound actions and determine if decomposition is needed.

    Args:
        query: User's input text.
        tier: Current hardware tier level.
        record: Whether the verdict is the turn's decision, written to the
            turn's record (glass) and the log. A reader that only asks where
            a request ends passes False: its verdict decides nothing, and
            written down it read as a decomposition the turn never made.

    Returns:
        DecomposedQuery with analysis results.

    The analysis is analysis_and_record's; this writes its decision record.
    """
    result, detail = analysis_and_record(query, tier, log=record)
    if record:
        glass.emit("decision", "decompose", detail=detail)
    return result


def analysis_and_record(query: str, tier: HardwareTierLevel, *,
                        log: bool = True) -> "tuple[DecomposedQuery, dict]":
    """The analysis analyze_query returns and the decision record it writes for
    it, with nothing written to the trace: for a caller that decides before
    anything is recorded. ``log`` False keeps the verdict out of the log too:
    analyze_query's reader that only asks where a request ends."""
    is_compound = detect_compound(query)
    if not is_compound:
        return DecomposedQuery(
            is_compound=False, action_count=1, needs_decomposition=False,
        ), {"is_compound": False, "needs_decomposition": False}

    parts = _parts_that_ask(split_compound(query))
    # What only opens a request is dropped for our own routes, which read the part behind
    # it by its own words; it is kept beside the parts for whatever the model is asked.
    opened = len(parts) > 1 and _opening(parts[0], parts[1]) == "dropped"
    sub_queries = _parts_that_stand_alone(query, parts[1:] if opened else parts)
    # Real distinct-action count: verb counting can underestimate
    # ("what X and what Y" dedups "what" to 1), so floor it at the split size.
    action_count = max(count_actions(query), len(sub_queries))
    threshold = _TIER_THRESHOLDS.get(tier, 3)

    # Decompose any GENUINE multi-part request (>=2 distinct sub-queries),
    # regardless of tier. The tier threshold used to gate whether to split, on
    # the premise that a larger model could answer N parts in one monolithic
    # pass — but a single-value fast-path (cache/identity/keyword) or a single
    # LLM tool-call structurally cannot answer multiple parts, so a below-
    # threshold compound had a clause SILENTLY DROPPED: "What's my hostname and
    # what year was Linux created?" hit the single-value cache, which answered
    # the hostname and never saw the second clause. Splitting routes each part
    # independently so every part is answered (and each mutating action is
    # reviewed on its own — defense in depth). The hardware-tier threshold no
    # longer gates the split at all: it is computed only for the diagnostic log
    # line below. (This is why the CPU-only box that detects as TIER_2 but runs
    # the 2B override has no functional mismatch here — the TIER_2 threshold of 3,
    # sized for the 9B, never changes a decomposition decision.) The preface
    # counts the sub-queries answered (decomposition_preface), not action_count.
    #
    # Substance guard: every sub-query must carry a content word. This rejects a
    # split where one side is a contentless fragment ("...look up" in "look up and
    # tell me what the hostname is") — a single verbose request, not a compound.
    needs_decomposition = (
        (len(sub_queries) >= 2 or opened)
        and all(_clause_has_content(s) for s in sub_queries)
    )
    matched = [p.pattern for p in _COMPOUND_PATTERNS if p.search(query)
               and (p.pattern != _RUN_CLAUSE_RE.pattern or _run_clause_ends(query))]

    result = DecomposedQuery(
        is_compound=is_compound,
        action_count=action_count,
        needs_decomposition=needs_decomposition,
        sub_queries=sub_queries if needs_decomposition else [],
        opening="" if not needs_decomposition else (
            _as_it_opened(query, parts) if opened else _greeting_before(query, sub_queries[0])),
    )

    if len(result.sub_queries) > 1:
        result.response_prefix = decomposition_preface(result.sub_queries)
    if needs_decomposition and log:
        # Log the REAL gate (M5): strong multi-action signals AND >=2 substantive
        # sub-queries. The hardware-tier threshold gates nothing — it is named as
        # diagnostic-only, never as the reason for the split.
        logger.info("Compound decomposed: %d substantive sub-queries on strong "
                     "signals %s (tier %s threshold %d = diagnostic-only, ungated)",
                     len(sub_queries), matched, tier.value, threshold)

    # M1 (bullet 3): the decomposer verdict WITH the matched signals. Post-M5 the
    # gate is strong_signals+substance; the threshold is carried but marked
    # diagnostic-only so the trace can never be misread as threshold-gated.
    # Per-tier decomposition-cap validation hook (diagnostic-only, enforcing=False):
    # observe whether the split exceeds the tier cap, surface it on the trace, and
    # change nothing about the split decision. The seam lets the caps be validated
    # against real traces before any decision to make them enforcing.
    cap_check = validate_decomposition_cap(sub_queries, tier)
    return result, {
        "is_compound": True, "matched_signals": matched,
        "sub_queries": sub_queries, "action_count": action_count,
        "gate": "strong_signals+substance",
        "threshold": threshold, "threshold_is_diagnostic_only": True,
        "tier_cap": cap_check.tier_cap,
        "split_over_tier_cap": cap_check.over_cap,
        "cap_enforcing": cap_check.enforcing,
        "needs_decomposition": needs_decomposition}


def _cut_part(part: str) -> str:
    """A part the splitter cut, without the frame around it and the marks
    that closed it before the cut."""
    return strip_command_frame(strip_command_frame(part), ".,;", leading=False)


def _without_connective(part: str) -> str:
    """A part the splitter cut, without the connective that leads it ("and",
    "also", "then", "first", "finally")."""
    return strip_command_frame(re.sub(r"^(?:and|also|then|first|finally)\s+", "", part,
                                      flags=re.IGNORECASE))


def _parts_that_ask(parts: list[str]) -> list[str]:
    """The parts of a request without what is no request of its own beside one to
    run: the word that opens it ("Hey, run that command"), and a clause that only
    asks to be shown what the command before it printed ("run free -h and show me the
    output, then ..."), which belongs to the request to run."""
    kept: list[str] = []
    for part, after in zip(parts, [*parts[1:], ""]):
        if not kept and only_opens(part) and asks_to_run(after):
            continue
        # The clause was a split point: what stands before it is split again.
        before = split_compound(kept[-1]) if kept and asks_only_for_the_result(part) else []
        if before and asks_to_run(before[-1]):
            kept[-1:] = before
        else:
            kept.append(part)
    return kept


# A PART THAT DOES NOT STAND ALONE IS NO REQUEST OF ITS OWN. "how do I choose which
# screen is on the left and which is the main one?" was cut at its "and", and "which
# is the main one?" was answered alone, about nothing. A part stays with the part
# before it where the words before are no whole request yet, or where it leans on them.
_POLITE = r"(?:(?:please|now|then|first|so|ok|okay|hey|well|just|(?:can|could|would|will)\s+you)[\s,]+)*"
_NO_WHOLE_REQUEST_YET = re.compile(
    # its object comes behind the "and": "check for | and install any system updates"
    rf"^{_POLITE}\w+\s+(?:for|about|of|with)$", re.IGNORECASE)
_ONLY_GREETS = re.compile(
    # a yes, a thanks, a greeting: it takes up what was said before and asks for nothing
    r"^(?:(?:so|well|ok|okay|hey|look|but|and|yes|yeah|no|sure|please|thanks?(?:\s+you)?|great|good|fine|cool|perfect|right|all\s?right|"
    r"(?:no|not\s+a)\s+(?:problem|worries|thanks))\b[\s,]*)+(?:(?:can|could|would|will)\s+you)?$", re.IGNORECASE)
_ONLY_SAYS_WHERE = re.compile(
    # another machine, or a text to look in, and not what is asked of it
    rf"^{_POLITE}(?:(?:ssh|telnet|log|connect|sign)\s+(?:in)?to\s+\S+(?:\s+\S+){{0,3}}"
    r"|(?:check|read|open|search|consult|use|look\s+(?:in|at|through|on)|go\s+(?:to|on))\s+(?:(?:the|this|that|your|our)\s+)?"
    r"(?:\w+\s+)?(?:manuals?|handbook|docs?|documentation|wiki|guide|man\s+pages?|release\s+notes|web|internet))"
    r"(?:\s+for\s+me)?$", re.IGNORECASE)
_ONLY_STATES = re.compile(
    # a statement before the first request: "no logs here, it's all offline, so go ahead | and write ..."
    r"^(?:(?:so|well|ok|okay|hey|look|but|and|yes|yeah)\b[\s,]*)*"
    r"(?:(?:this|that|it|there)(?:'s|\s+is|\s+are)|we|they|no\s+\w+)\b[^?]*$", re.IGNORECASE)
_ASKS = re.compile(rf"^{_POLITE}(?:(?:tell|show|give|let)\s+me|(?:{_INTERROGATIVES})\b)", re.IGNORECASE)
_ASKS_HOW = re.compile(
    rf"^{_POLITE}(?:(?:look\s+up|find\s+out|tell\s+me|show\s+me|teach\s+me|explain)\s+)?how\s+(?:to|do|can|could|should|would)\b",
    re.IGNORECASE)
_LEANS = re.compile(r"(?<!time\s)(?<!time is\s)(?<!day is\s)(?<!date is\s)\b(?:it|its|it's|them|ones?)\b", re.IGNORECASE)
_ONLY_A_QUESTION_WORD = re.compile(
    r"^(?:tell\s+me\s+)?(?:how(?:\s+(?:often|much|many|long|far|soon))?|which(?:\s+one)?|what|when|where|who|why)$", re.IGNORECASE)
_ON_THE_SAME_SUBJECT = re.compile(
    r"^(?:what|when|where|why|who|which|how(?:\s+\w+)?)\s+(?:is|are|was|were|do|does|did|can|could|will|would|has|have)\s+"
    r"(?:it|they|one)\b", re.IGNORECASE)
_READ_FROM_THIS_MACHINE = re.compile(
    r"\b(?:my|mine|i|me|this\s+(?:machine|computer|system|laptop|pc)|running|installed|available|active|enabled|mounted|"
    r"listening|connected|open|full|free|on)\b", re.IGNORECASE)
_HOW_LONG = re.compile(rf"^{_POLITE}how\s+long\s+(?:is|are|will|does|do)\b(?!.*\b(?:up|running|on)\b)", re.IGNORECASE)
_WHAT_IT_SAID = re.compile(
    rf"^{_POLITE}(?:tell|show|give)\s+me\b.*\bwhat\s+it\s+(?:printed|prints|says|said|shows|showed|means|returned|reports?)\b"
    rf"|^{_POLITE}(?:tell|show|give)\s+(?:me\s+)?the\s+command\b", re.IGNORECASE)
_LOOKS = re.compile(rf"^{_POLITE}(?:check|(?:tell|show)\s+me|{_INTERROGATIVES})\b", re.IGNORECASE)


_ASKS_FOR_WORDS = re.compile(
    # a text or an explanation, which the statement before it is about: no act, and no reading of this machine
    rf"^{_POLITE}(?:(?P<text>(?:write|draft|compose|create|make|generate|explain|describe)\b)"
    r"|(?:tell|show|give)\s+me\b(?!\s+(?:if|whether)\b)|how\s+to\b)", re.IGNORECASE)
_A_TROUBLE = re.compile(r"\b(?:no|not|nothing|slow|broken|down|dead|stuck|wrong|fail\w*|\w+n't)\b", re.IGNORECASE)
_LOOKS_INTO_IT = re.compile(rf"^{_POLITE}(?:check|fix|look\s+(?:at|into))\s+(?:my|the|this)\s+\w+$", re.IGNORECASE)
_POINTS_BACK = re.compile(r"\b(?:it|its|them|ones?|(?:this|that|these|those)(?=\W*$))\b", re.IGNORECASE)
_A_REQUEST_INSIDE = re.compile(
    # "it's fine now, so stop the backup": the statement goes over into a request
    r"(?:[,;:]|\b(?:so|please|just|now|then))\s+(?:(?:please|just|now|then|so|(?:can|could)\s+you)\s+)*"
    rf"(?:(?P<looks>check|show|display|list|search|tell|find|read|write|create)|{_ACTION_VERB_ALT}|kill|erase|wipe|format)\b",
    re.IGNORECASE)


def _as_it_opened(query: str, parts: list[str]) -> str:
    """The words before the request's second part, as typed, with what joins them."""
    at = query.find(parts[1], len(parts[0]))
    return query[:at] if at > 0 else parts[0] + ", and "


def _greeting_before(query: str, part: str) -> str:
    """The greeting before a request's first part, as typed, where the split left
    it out ("Hey, run that command and restart cups"); "" for any other words."""
    before = query[:max(query.find(part), 0)]
    return before if _ONLY_GREETS.match(before.strip(" ,;:.!")) else ""


_BACKGROUND = re.compile(
    r"^(?:(?:um+|uh+|so|well|hey|ok(?:ay)?)[,\s]+)*"
    r"(?:(?:i|we)(?:\s+have|['’]ve(?:\s+got)?)|there(?:['’]s|\s+(?:is|are))|my|our)\s+"
    r"[^?!;:]+$", re.IGNORECASE)


def _introduces_writing(before: str, part: str) -> bool:
    """The person describes their inputs before asking for a piece of writing."""
    if not _BACKGROUND.fullmatch(before) or _A_REQUEST_INSIDE.search(before):
        return False
    from intergen.words_asked import asks_for_a_text
    return bool(asks_for_a_text(part) or re.match(
        rf"^{_POLITE}write\s+(?:[\w-]+\s+){{0,4}}(?:script|program|code)\b", part, re.I))


def writing_with_context(query: str) -> bool:
    """A request to draft text with its background, without a destination."""
    before, comma, part = query.rpartition(",")
    return bool(comma and _introduces_writing(before.strip(), part.strip())
                and not re.search(r"[/~$]|\b(?:save|into|append|overwrite)\b", part, re.I))


def _opening(before: str, part: str) -> str:
    """What a first part that asks for nothing is to the request behind it.

    "dropped": a greeting or a yes ("okay | restart sshd"), or a statement the
    request is whole without ("we changed the config | restart sshd"). Joined, it
    hid the act or the reading from the route that serves it. "joined": the
    statement says what a text or an explanation is about, or what is wrong with
    the thing to look at ("there's no sound | check my audio"). "" for a part
    that asks something, for a statement that goes over into a request, and for
    one the request points back to."""
    if _ONLY_GREETS.match(before):
        return "dropped"
    if _introduces_writing(before, part):
        return "joined"
    if not _ONLY_STATES.match(before):
        return ""
    inside, words = _A_REQUEST_INSIDE.search(before), _ASKS_FOR_WORDS.match(part)
    if inside and not inside["looks"]:
        return ""
    if words and (words["text"] or not _READ_FROM_THIS_MACHINE.search(part, words.end())) \
            or _A_TROUBLE.search(before) and _LOOKS_INTO_IT.match(part):
        return "joined"
    return "" if inside or _POINTS_BACK.search(part) else "dropped"


def _question_pair(query: str) -> bool:
    """The extra boundary belongs to questions, never to a command or quoted text."""
    return bool(_ASKS.match(query) and not re.search(r'["“”‘’`]|(?<!\w)\'', query))


def independent_question(part: str) -> bool:
    """A question with its own subject, not a request for a previous result."""
    return bool(re.match(rf"^(?:{_INTERROGATIVES}|{PREPOSITIONAL_QUESTION})\b", part, re.I)
                and not _POINTS_BACK.search(part) and not refers_back(part)
                and not re.search(r"\b(?:they|their|that|this|these|those)\b", part, re.I))


def _stays_with(before: str, part: str, first: bool) -> bool:
    """Whether ``part`` belongs to the request ``before`` it. Two requests of
    which each stands alone, and a reading of this machine beside a question
    about it ("what's my kernel version and how do I update it"), stay two.
    ``first``: ``before`` is the first part, with nothing joined to it yet."""
    if _NO_WHOLE_REQUEST_YET.match(before) or _ONLY_A_QUESTION_WORD.match(part.rstrip(" ?.!")):
        return True
    if _ONLY_A_QUESTION_WORD.match(before) and re.match(PREPOSITIONAL_QUESTION, part, re.I):
        return True
    if _ONLY_SAYS_WHERE.match(before):
        return _ASKS.match(part) is not None
    if asks_to_read_capture(f"{before} and {part}"):
        return True
    if first and _opening(before, part) == "joined":
        return True
    if _ASKS_HOW.match(before):
        # Opening a terminal to run an unspecified command is one
        # tutorial. A particular command can need instructions of its own.
        if (re.search(r"\b(?:terminal|command line|shell)$", before, re.I)
                and re.fullmatch(r"(?:run|execute)\s+(?:a\s+command|commands)[?.!]*", part, re.I)):
            return True
        return _LEANS.search(part) is not None
    if _ON_THE_SAME_SUBJECT.match(part):
        return _HOW_LONG.match(before) is not None or not (asks_to_run(before) or _READ_FROM_THIS_MACHINE.search(before))
    return _WHAT_IT_SAID.match(part) is not None and _LOOKS.match(before) is not None


def _parts_that_stand_alone(query: str, parts: list[str]) -> list[str]:
    """The parts with each that does not stand alone joined to the one before
    it, in the words of ``query`` (_stays_with)."""
    kept, cursor = parts[:1], 0
    for index, part in enumerate(parts[1:]):
        if not _stays_with(kept[-1], part, index == 0):
            kept.append(part)
            continue
        start = query.find(kept[-1], cursor)
        end = query.find(part, start + len(kept[-1])) if start >= 0 else -1
        kept[-1] = query[start:end + len(part)] if end >= 0 else f"{kept[-1]} and {part}"
        cursor = max(start, 0)
    return kept


def split_compound(query: str) -> list[str]:
    """Split a compound query into individual sub-queries.

    Uses conjunctive phrases as split points. Falls back to
    sentence splitting if no conjunctions found. A command to run ends at its
    clause boundary (RUN_CLAUSE_BOUNDARY), and the words after it are split as
    a query of their own. A purpose clause that names the command's own
    reading stays with its command (run_purpose_is_own_reading). Where the
    boundary is one of the splitter's own split points, both parts are handed
    on as the splitter hands on the parts it cuts there.
    """
    run = _run_clause(query)
    if run is not None and run[1] is not None and query[run[1].end():].strip():
        boundary = run[1]
        head, rest = query[:boundary.start()], query[boundary.end():]
        point = _RUN_AT_A_SPLIT_POINT_RE.match(query, boundary.start())
        if point is None or point.end() != boundary.end():
            return [strip_command_frame(head)] + split_compound(rest)
        parts = split_compound(rest)
        if parts == [rest]:
            cut = _without_connective(_cut_part(rest))
            parts = (own_account_compound_parts(cut) or [cut]) if cut else []
        head = _without_connective(_cut_part(head))
        return [head] + parts if head and parts else [query]
    # The own-account arms' sentences, the elided words restored from the
    # first part (intents.own_account_compound_parts).
    own = own_account_compound_parts(query)
    if own is not None:
        return own
    reading = _account_and_reading_parts(query)
    if reading is not None:
        return [clause for part in reading for clause in split_compound(part)]
    # Split on the M5 conjunctive signals: sequencing + imperative-joining +
    # interrogative-joining. No "plus" (arithmetic) — that stays one query.
    points = _SPLIT_POINTS + ((_JOINED_QUESTION,) if _question_pair(query) else ())
    split_pattern = re.compile(rf"\s*(?:{'|'.join(points)})\s*", re.IGNORECASE)

    def split(pattern, text):
        parts, end = [], 0
        for match in command_frame_matches(pattern, text):
            parts.append(text[end:match.start()])
            end = match.end()
        parts.append(text[end:])
        return [_cut_part(part) for part in parts if part.strip()]

    parts = split(split_pattern, query)

    if len(parts) <= 1:
        # Try splitting on "then" alone
        parts = split(re.compile(rf"\s*{_THEN_SPLIT}\s*", re.IGNORECASE), query)

    # Commas followed by an action verb are a split point too — and this runs on
    # EVERY part, not only as a fallback when nothing else matched. A three-part
    # request ("search for a file manager app, install it, and open it") splits
    # once on "and open" and would otherwise keep "search ..., install it" fused
    # as a single clause, under-counting the actions the user asked for. Reads
    # the one shared alternation; it used to carry a shorter literal list of its
    # own, which is how save/find/write-joined clauses were missed here as well.
    comma_split = re.compile(_COMMA_SPLIT, re.IGNORECASE)
    expanded: list[str] = []
    for part in parts:
        bits = split(comma_split, part)
        expanded.extend(bits if len(bits) > 1 else [part])
    parts = expanded

    # A split point inside a negated scope is not a split (row 22): re-join
    # those parts on the original text. Runs after every split point above so
    # it sees the final cut, and before the cleanup so the original words are
    # still there to re-join.
    parts = _merge_negated_scope(query, parts)

    # Clean up: remove leading "and", "also", etc.
    cleaned = []
    for part in parts:
        part = _without_connective(part)
        if part:
            cleaned.extend(own_account_compound_parts(part) or [part])

    return cleaned if len(cleaned) > 1 else [query]


# A WRITING AND ITS SAVE ARE ONE REQUEST. "Write a README for my new project and
# save it to ~/Documents/README.md": the save's "it" is the text the words before
# it ask for. Taken one at a time, the text came, and "save it to ..." stood
# alone before a model that could save nothing, or, where the model holds the
# file tool, wrote another text into the file. The words between the two
# ("a script to find big files and delete the oldest") say what is written.
_ASKS_FOR_A_WRITING = re.compile(r"(?:write|draft|compose|create|make|generate)\b", re.IGNORECASE)
_SAVES_IT = re.compile(r"save\s+(?:it|that|this)\b", re.IGNORECASE)
# A writing that runs, and what it is to do ("a script to find big files", "a
# one-liner that backs up my home"): a part behind it goes on with that. A note, a
# mail or a poem does nothing, whoever it goes to and however it is described: an
# act behind it is a request of its own, with its own route and its own caution
# ("write a note to sam and uninstall glibc and save it").
_THE_WRITING_DOES = re.compile(
    r"\b(?:scripts?|programs?|tools?|one-?liners?|functions?)\s+(?:in\s+\w+\s+)?(?:to|that|which|for)\s+\w+", re.IGNORECASE)


def saves_its_own_writing(query: str) -> bool:
    """Whether the last part of a request saves what the words before it write.

    Read by the router where it decides that a request goes to the model whole,
    and where it offers a file before any text is written: such a request
    reaches the step that offers to save the finished text at the named path.
    """
    request = read_request_frame(query)
    text = request.asked or request.text
    parts = split_compound(text)
    return (len(parts) > 1 and bool(_SAVES_IT.match(parts[-1]))
            and bool(_ASKS_FOR_A_WRITING.match(parts[0]))
            and (len(parts) == 2 or bool(_THE_WRITING_DOES.search(parts[0])))
            and not _SENTENCE_END.search(text.rstrip(" .!?")))


def decomposition_preface(sub_queries: list[str]) -> str:
    """The preface of a decomposed answer, counting the parts it answers.

    It counted the action signals (count_actions), so a request with more
    verbs than parts was promised more than it got: "Run lpstat -p -d to check
    my printers, then tell me in one sentence what it printed." opened "I see 4
    things you'd like done" over two parts. The parts are what the person
    reads, so the parts are what it counts.
    """
    return _build_decomposition_message(len(sub_queries), sub_queries)


def _build_decomposition_message(count: int,
                                  sub_queries: list[str]) -> str:
    """Build the user-facing decomposition message for `count` parts.

    Tone: competent, not apologetic. Not 'I can't handle this'
    but 'Let me take them one at a time so I get each one right.'
    """
    # This describes the question forms in the parts; it does not decide how
    # they route, whether they need a tool, or whether any action may run.
    questions = sum(bool(re.match(
        rf"^\s*(?:please[,\s]+)*(?:{_INTERROGATIVES}|{PREPOSITIONAL_QUESTION}|am|was|were|"
        r"have|has|had|could|would|should|will|may)\b", part, re.IGNORECASE))
        for part in sub_queries)
    if questions:
        def number(value):
            return {1: "one", 2: "two"}.get(value, str(value))

        parts = f"{number(questions)} question" + ("s" if questions != 1 else "")
        actions = count - questions
        if actions:
            parts += (f" and {number(actions)} thing"
                      + ("s" if actions != 1 else "") + " you'd like done")
        return f"I see {parts}. Let me take them one at a time."
    if count == 2:
        return ("I see two things you'd like done. Let me take them "
                "one at a time — starting with the first.")
    elif count <= 4:
        return (f"I see {count} things you'd like done. Let me take "
                "them one at a time so I get each one right.")
    else:
        return (f"That's a lot to tackle at once — {count} actions. "
                "Let me work through them one at a time.")


# A later part that asks about an earlier part's RESULT: a report clause
# ("tell me ...", "show me ...", "let me know ...") or a question about what
# it printed, said or returned. Read over every later part of the honest
# corpora's compound turns: ten such parts, four of them with no pronoun at
# all ("show me the layout" after "run lsblk"), none outside these two forms.
# An earlier part's OBJECT ("install it") is the referent's, not this.
_REPORT_CLAUSE = re.compile(
    r"^\s*(?:(?:and|then|also|now|so|please)\s+)*"
    r"(?:(?:tell|show|give)\s+me|let\s+me\s+know|explain|summari[sz]e|describe)\b",
    re.IGNORECASE)
_RESULT_QUESTION = re.compile(
    r"\b(?:what|whether|if|how)\b[^.?!]*\b(?:it|that|this|they)\b[^.?!]*"
    r"\b(?:print(?:ed|s)?|sa(?:y|ys|id)|show(?:ed|s|n)?|return(?:ed|s)?|"
    r"f(?:ind|ound)|report(?:ed|s)?|mean(?:s|t)?|output)\b"
    r"|\bthe\s+(?:result|results|output|error|message|reply|response)\b",
    re.IGNORECASE)


def summarizes_previous_reading(clause: str) -> bool:
    """A summary with no subject of its own refers to the preceding part."""
    return bool(re.fullmatch(
        rf"{_POLITE}(?:(?:write|give|show|make)(?:\s+me)?\s+(?:a\s+)?"
        r"(?:(?:short|brief|one(?:\s+|-)line)\s+)?summary(?:\s+of\s+(?:it|that|this))?"
        r"|summari[sz]e(?:\s+(?:it|that|this))?)\s*[.!?]*", clause, re.I))


def refers_back(clause: str) -> bool:
    """Whether a later part of a decomposed request asks about an earlier
    part's result, so its answer needs what that part's command returned.

    The history carries an earlier part's answer, never its output: "tell me
    in one sentence what it printed" after "Run lpstat -p -d to check my
    printers" was answered as though nothing had run.
    """
    return bool(_REPORT_CLAUSE.search(clause or "")
                or _RESULT_QUESTION.search(clause or ""))
