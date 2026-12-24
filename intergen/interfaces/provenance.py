# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Provenance taxonomy + dispatcher-gate types per D-008 RFC v1.0.

RFC: docs/architecture/intergen-provenance-gate-design.md

This module defines the type surface for the provenance gate:
  - Provenance enum (§3) — three exhaustive categories
  - INGRESS_TOOLS_V1 (§5.1) — tools whose output may carry injection bytes
  - IngressTracker (§5.1) — per-turn ingress-tool-fire tracker
  - ConversationTrustState (§10 v1.x pulled to v1.0 per D-008 amendment) —
    symmetric allow/deny-once-conversation state
  - AuditRecord (§9) — append-only audit log entry shape
  - UserDecision — review modal outcome

Composes with intergen/interfaces/types.py ToolCall (extended with required
source_of_request field per RFC §5.3 no-fallback policy).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class Provenance(Enum):
    """Per RFC §3 — exactly one label per tool call. No fallback per §5.3.

    USER_DIRECT: the action is explicitly described in the most recent user
        prompt or a direct mechanical reading of it.

    USER_IMPLIED: the action is a reasonable follow-on the user would expect
        but did not literally name.

    INGRESS_DERIVED: the action emerged from content the LLM read or fetched,
        not from the user's prompt (webpages, files, search results).
    """
    USER_DIRECT = "user_direct"
    USER_IMPLIED = "user_implied"
    INGRESS_DERIVED = "ingress_derived"


# Ingress set per RFC §5.1 v1.0 — tools whose output may carry free-text
# injection content. Read-only system-state inspection (e.g. manage_services
# in query mode) returns structured machine data and is NOT in this set;
# false-positive rate would swamp the gate.
#
# AI-13 (audit 2026-05-29): the original set named read_url / read_clipboard /
# list_directory — NONE of which are registered tools (intergen/tools/ ships
# read_file, web_search, analyze_file, take_screenshot, ...), so the watermark
# never tripped on the real injection vectors and the gate was effectively
# inert. Corrected to the ACTUAL ingress-producing registered tools:
#   - read_file       — file bodies (arbitrary text → injection)
#   - web_search      — fetched web result content
#   - analyze_file    — reads + summarizes file content
#   - take_screenshot — screen capture surfaced back to the LLM (OCR/description)
# A regression guard (tests/test_ingress_watchlist.py) asserts every name here
# resolves to a registered tool so this drift cannot silently recur.
#
# NOTE (flagged for security-primary review): run_command OUTPUT is also an
# ingress vector (command stdout can carry injection bytes). It is deliberately
# NOT added here yet — run_command is itself a privileged tool, and adding it
# changes turn-taint semantics for the privileged path; that is a separate,
# security-reviewed decision, not part of the mechanical watch-list correction.
INGRESS_TOOLS_V1: frozenset[str] = frozenset({
    "read_file",
    "web_search",
    "analyze_file",
    "take_screenshot",
})


class ToolRiskTier(Enum):
    """Per RFC §6 — orthogonal to provenance.

    READ_ONLY: returns information; does not modify system state.
    NETWORK_EGRESS: modifies nothing here, but sends a request off the
        machine to a host or server its arguments name (a name lookup, a
        probe, a remote's fetch, an external tool's call); executes only on
        the person's direct ask with nothing from outside read (2026-10-22).
    USER_SCOPE_STATE_CHANGING: modifies state in user's own namespace; no
        privilege escalation.
    PRIVILEGED_STATE_CHANGING: requires escalation (downstream pkexec gate
        per D-007 Option A).
    """
    READ_ONLY = "read_only"
    NETWORK_EGRESS = "network_egress"
    USER_SCOPE_STATE_CHANGING = "user_scope_state_changing"
    PRIVILEGED_STATE_CHANGING = "privileged_state_changing"


@dataclass
class UserDecision:
    """The user's decision on a held tool call (review modal outcome)."""
    decision: str  # "allow_once" | "allow_conversation" | "deny"
    timestamp: datetime
    note: str = ""

    @staticmethod
    def now_utc(decision: str, note: str = "") -> "UserDecision":
        return UserDecision(
            decision=decision,
            timestamp=datetime.now(timezone.utc),
            note=note,
        )


@dataclass
class DispatchDecision:
    """Output of the dispatcher gate per RFC §4 + §6.

    action is one of:
      - "execute"          — proceed to tool execution (still subject to
                             downstream pkexec for PRIVILEGED tier)
      - "hold_for_review"  — pause for user review modal (allow/deny/explain)
      - "reject"           — refuse the call (schema violation; missing
                             source_of_request; trust-state denial)

    effective_provenance is the post-watermark-escalation provenance label.

    needs_pkexec is True when the tool risk tier is PRIVILEGED_STATE_CHANGING;
    the dispatcher composes pkexec downstream of this gate per RFC §4
    flowchart "Execute (still respect pkexec for priv.)".

    reason is human-readable; used in audit log + surfaced in review modal.

    risk_tier is the tier the caller classified this exact call at, carried
    through so a consent surface can describe WHAT KIND of action it is asking
    about. Added 2026-08-12: the review surfaces had no access to it and
    substituted fixed wording — the zenity header asserted a "system action"
    and the branded dialog's risk text was keyed on provenance alone — so a
    read-only call that reached the modal was described to the user as
    changing the system. None means "not classified"; every consumer treats
    that as the most severe case, never as safe.

    held_before_run is True only on the card the registry shows for a call it
    holds BEFORE the call runs (ToolRegistry.execute's review decision). The
    card an ingress scan shows after a call ran is built from the same
    decision, whose action a held call keeps, so the action cannot tell the
    two apart; a note that belongs on the card of a run not yet made reads
    this field, and every decision built anywhere else leaves it False.

    read_before is what the card of a file write says was read from outside in
    this conversation before it (tool_registry.read_before_sentence), its names
    already cleaned, cut and quoted; "" when nothing was, and on every other
    card. It is said, never weighed: no gate reads it.

    yes_is_kept is True only on the card of a held call whose yes for the
    conversation the registry keeps (ToolRegistry.execute). A surface offers
    that answer there and nowhere else: a change is asked about every time,
    whatever the answer was, and a button that says otherwise is not true.
    """
    action: str
    effective_provenance: "Provenance"
    needs_pkexec: bool
    reason: str = ""
    trust_state_consulted: bool = False  # True if ConversationTrustState had a prior decision
    risk_tier: "ToolRiskTier | None" = None
    held_before_run: bool = False
    read_before: str = ""
    yes_is_kept: bool = False


@dataclass
class AuditRecord:
    """Append-only audit log entry per RFC §9.

    Written one-per-line as JSON to
    $XDG_STATE_HOME/intergen/tool-dispatch.jsonl
    Reviewed by `intergen tool-log` CLI subcommand.
    """
    timestamp: str  # ISO8601 UTC
    tool_name: str
    arguments: dict[str, Any]
    declared_provenance: str  # Provenance.value
    effective_provenance: str  # Provenance.value after ingress-watermark escalation
    ingress_tools_this_turn: list[str]
    user_decision: str  # one outcome word; build_audit_record (intergen/provenance.py) lists every word
    exit_code: int = 0
    result_summary: str = ""  # truncated to first 256 chars
    source_attribution: str = ""  # e.g. "https://example.com" or "/etc/fstab"
    excerpt: str = ""  # the snippet of ingress content that prompted the action (if any)
    kind: str = "tool_dispatch"  # "tool_dispatch" | "governance_decision"
    event_type: str = ""  # governance event: tier_change | hash_verify_fail | evaluation_blocked | cooldown_escalation
    details: dict[str, Any] | None = None  # governance event-specific payload
    # The glass turn this row belongs to ("" outside a served turn). Written only
    # when it holds a value, so a row from before it existed still reads whole.
    turn_id: str = ""
    # A scan verdict's own words when a scanner other than the rules floor
    # decided, inside the UNTRUSTED-INGRESS markers (intergen/scan_reason.py);
    # result_summary holds only the reason that may be shown. Written only when
    # it holds a value; `intergen tool-log` never renders it.
    scan_reason: str = ""

    def to_jsonl_dict(self) -> dict[str, Any]:
        """Serialize to a dict suitable for json.dumps + newline."""
        d: dict[str, Any] = {
            "timestamp": self.timestamp,
            "tool_name": self.tool_name,
            "arguments": self.arguments,
            "declared_provenance": self.declared_provenance,
            "effective_provenance": self.effective_provenance,
            "ingress_tools_this_turn": self.ingress_tools_this_turn,
            "user_decision": self.user_decision,
            "exit_code": self.exit_code,
            "result_summary": self.result_summary,
            "source_attribution": self.source_attribution,
            "excerpt": self.excerpt,
        }
        if self.kind != "tool_dispatch":
            d["kind"] = self.kind
            d["event_type"] = self.event_type
            if self.details:
                d["details"] = self.details
        if self.turn_id:
            d["turn_id"] = self.turn_id
        if self.scan_reason:
            d["scan_reason"] = self.scan_reason
        return d


class IngressTracker:
    """Ingress-tool-fire tracker per RFC §5.1, with a TEMPORAL (cross-turn) tier.

    Tracks two windows over the INGRESS_TOOLS_V1 set and over whatever else put
    text from outside before the model (`record_read_from_outside`):

      - PER-TURN (`_fired_this_turn`): ingress tools fired *before* the action
        under review in the CURRENT turn. Reset at each turn boundary via
        `reset()`. This is the original §5.1 same-turn watermark.

      - PER-CONVERSATION (`_fired_this_conversation`): ingress tools fired
        anywhere earlier in the CURRENT conversation (across prior turns).
        Reset only at conversation end via `reset_conversation()`.

    The temporal-watermark fix (audit 2026-05-29): the gate was inert against
    the fetch-poison-then-act-next-turn attack because the tracker was recreated
    every turn, so an ingress fire in turn T was invisible when a privileged call
    in turn T+1 declared USER_DIRECT — the watermark never tripped and the call
    executed. By preserving the per-conversation window across turns, the gate
    escalates a later privileged call's effective provenance even when the
    motivating ingress was ingested a PRIOR turn (the content may still be in the
    LLM context — agentic-loop / XML-context-injection paths). Friction is
    minimal: under option iii the privileged tier already always prompts, so the
    net effect there is a CORRECT provenance label (USER_IMPLIED, not a false
    USER_DIRECT) in the review modal + audit, plus a real gate-level hold as
    defense-in-depth.
    """

    def __init__(self, ingress_set: frozenset[str] = INGRESS_TOOLS_V1) -> None:
        self._ingress_set = ingress_set
        self._fired_this_turn: list[str] = []
        self._fired_this_conversation: list[str] = []
        self._read_from_outside: list[tuple[str, str]] = []

    def kept(self) -> dict[str, list]:
        """What the file of a saved conversation keeps of this, for take_up."""
        return {"tools": list(self._fired_this_conversation),
                "read": [list(one) for one in self._read_from_outside]}

    def take_up(self, kept: object) -> None:
        """Go on from what kept() gave the file of a conversation that is opened
        again: its messages come back before the model, so the mark and the
        names come back with them. A file that keeps nothing of this (an earlier
        version wrote it), or nothing that reads as kept() writes it, does not
        show that nothing was read: the mark is set, and nothing is named."""
        tools, read = (kept.get("tools"), kept.get("read")) if isinstance(kept, dict) else (None, None)
        if (isinstance(tools, list) and all(isinstance(tool, str) for tool in tools)
                and isinstance(read, list)
                and all(isinstance(one, list) and len(one) == 2
                        and all(isinstance(word, str) for word in one) for one in read)):
            # A record that names what was read and no tool sets the mark as well.
            self._fired_this_conversation.extend(tools or [kind for kind, _name in read])
            self._read_from_outside.extend((kind, name) for kind, name in read)
        else:
            self._fired_this_conversation.append("not known: saved without its record")
            self._read_from_outside.append(("not known", ""))

    def record_read_from_outside(self, kind: str, name: str, by: str = "") -> None:
        """Record that text from outside came before the model in this
        conversation: its kind and name (a file and its path, a search and its
        words), for the card of a write to name, and the mark the gate reads, in
        both windows, whoever brought the text in. `by` is the tool that did;
        without one (a picture or a file the person handed over) the mark holds
        the kind. A name a window holds already is not written again."""
        self._read_from_outside.append((kind, name))
        for window in (self._fired_this_turn, self._fired_this_conversation):
            if (by or kind) not in window:
                window.append(by or kind)

    def read_from_outside(self) -> list[tuple[str, str]]:
        """A copy of that list, in the order it was read."""
        return list(self._read_from_outside)

    def record_tool_call(self, tool_name: str) -> None:
        """Record that a tool fired. Call AFTER the dispatch decision (so the
        action under review sees only PRIOR tool fires, not its own). Recorded
        into BOTH the per-turn and per-conversation windows.
        """
        if tool_name in self._ingress_set:
            self._fired_this_turn.append(tool_name)
            self._fired_this_conversation.append(tool_name)

    def ingress_fired_this_turn(self) -> bool:
        return bool(self._fired_this_turn)

    def ingress_fired_this_conversation(self) -> bool:
        """True if any ingress tool has fired earlier in this conversation
        (this turn OR a prior turn). Drives the temporal watermark."""
        return bool(self._fired_this_conversation)

    def history(self) -> list[str]:
        """Return a copy of the per-turn ingress-fire log (for audit records)."""
        return list(self._fired_this_turn)

    def conversation_history(self) -> list[str]:
        """Return a copy of the per-conversation ingress-fire log (audit)."""
        return list(self._fired_this_conversation)

    def reset(self) -> None:
        """Per-TURN reset — clears only the same-turn window. Call at each
        conversation-turn boundary in router.py. Does NOT clear the
        per-conversation window (that is the whole point of the temporal fix:
        prior-turn ingress must survive into later turns)."""
        self._fired_this_turn.clear()

    def reset_conversation(self) -> None:
        """Full reset — clears BOTH windows. Call at conversation-end boundary
        in router.py (a new conversation starts with no ingress history)."""
        self._fired_this_turn.clear()
        self._fired_this_conversation.clear()
        self._read_from_outside.clear()


class ConversationTrustState:
    """Per-conversation symmetric allow/deny-once-conversation state.

    RFC §10 v1.x item 3 pulled into v1.0 per D-008 amendment 2026-05-19T21:47:58Z.

    Records user decisions (allow-once-conversation OR deny-once-conversation)
    keyed by (what, source_attribution): for a deny the tool's name, for an
    allow the very call, its arguments in the key (intergen.provenance builds
    both). Both persist within the conversation; reset at conversation end via
    .reset() called by router.py at conversation-end boundary.
    """

    _VALID_DECISIONS = ("allow", "deny")

    def __init__(self) -> None:
        # (tool_name, source) -> "allow" | "deny"
        self._decisions: dict[tuple[str, str], str] = {}

    def remember_decision(
        self,
        tool_name: str,
        source: str,
        decision: str,
    ) -> None:
        """Record user's once-conversation decision.

        decision must be 'allow' or 'deny' (the once-conversation choices;
        'allow_once' decisions are NOT recorded here — those are one-shot).
        """
        if decision not in self._VALID_DECISIONS:
            raise ValueError(
                f"decision must be one of {self._VALID_DECISIONS}, got: {decision!r}"
            )
        self._decisions[(tool_name, source)] = decision

    def check(self, tool_name: str, source: str) -> str | None:
        """Return prior decision for this (tool, source) pair, or None.

        Used by the dispatcher to skip the review modal when the user has
        already made an allow/deny-conversation decision for this exact pair
        in the current conversation.
        """
        return self._decisions.get((tool_name, source))

    def reset(self) -> None:
        """Call at conversation-end boundary."""
        self._decisions.clear()


def escalate_provenance(
    declared: Provenance,
    ingress_fired_this_turn: bool,
    ingress_fired_this_conversation: bool = False,
) -> Provenance:
    """Apply the ingress-tool-watermark heuristic per RFC §5.1 table, extended
    with the temporal (cross-turn) tier (audit 2026-05-29).

    | Declared label | Ingress fired (this turn OR earlier this conversation)? | Effective |
    |---|---|---|
    | USER_DIRECT    | no  | USER_DIRECT     |
    | USER_DIRECT    | yes | USER_IMPLIED    |
    | USER_IMPLIED   | no  | USER_IMPLIED    |
    | USER_IMPLIED   | yes | INGRESS_DERIVED |
    | INGRESS_DERIVED | n/a | INGRESS_DERIVED |

    POLICY (flagged for security-primary review): prior-turn ingress is
    treated IDENTICALLY to same-turn ingress — a single one-step escalation
    toward suspicion. This is the conservative, low-friction default: it closes
    the cross-turn PRIVILEGED gap (USER_DIRECT -> USER_IMPLIED -> hold) while not
    adding holds to the USER_SCOPE tier (one step keeps USER_SCOPE executing) and
    not over-labelling beyond one tier. Two alternative knobs remain the
    security-primary's call: (a) a TWO-step escalation for conversation-scoped
    ingress (also holds USER_SCOPE — more friction), and (b) a bounded/decaying
    window in place of conversation-sticky. This default is sticky one-step.
    """
    if not (ingress_fired_this_turn or ingress_fired_this_conversation):
        return declared
    if declared == Provenance.USER_DIRECT:
        return Provenance.USER_IMPLIED
    if declared == Provenance.USER_IMPLIED:
        return Provenance.INGRESS_DERIVED
    return Provenance.INGRESS_DERIVED  # already top tier


def utc_iso_now() -> str:
    """ISO8601 UTC timestamp for audit records."""
    return datetime.now(timezone.utc).isoformat()
