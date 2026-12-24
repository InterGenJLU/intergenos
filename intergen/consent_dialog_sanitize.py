# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Display-safety helpers for the consent dialog — visual integrity + secret aid.

Factored out of the GTK binary so the two security-critical, content-handling
functions are unit-testable WITHOUT a display or GTK (CI + adversarial review).
Pure stdlib (unicodedata + re) at import; no GTK, no I/O, no network.
describe_gate_action, which only the daemon calls, reads the registry's
description of the act when it is called.

  * `sanitize_for_display` (§B / invariant 8) — makes reordering / hidden /
    non-printing characters VISIBLE so SHOWN == SENT *visually*. It NEVER changes
    what the daemon sends (that is the original bytes); it only governs what the
    human is shown, badging anything that could deceive the eye.
  * `detect_secret_ranges` (§5.5) — an AID, not a gate: conservative, local,
    deterministic offset ranges over the shown text, applied by the binary as
    buffer TAGS (never as text edits). A miss only weakens the aid.
"""

from __future__ import annotations

import re
import unicodedata

# Codepoints that can reorder or hide text with zero code execution — Trojan-
# Source (bidi) and zero-width hiding. Badged visibly rather than stripped so the
# human can see something was there.
_DANGEROUS_CODEPOINTS = {
    0x202A, 0x202B, 0x202C, 0x202D, 0x202E,          # LRE/RLE/PDF/LRO/RLO (bidi)
    0x2066, 0x2067, 0x2068, 0x2069,                  # LRI/RLI/FSI/PDI (isolates)
    0x200E, 0x200F, 0x061C,                          # LRM/RLM/ALM (marks)
    0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF,          # zero-width + BOM
}
# Unicode categories always badged: Cc (control), Cf (format), Co (private use),
# Cn (unassigned), Zl/Zp (line/paragraph separators). Ordinary spaces (Zs) and
# printables pass; \n and \t are explicitly preserved.
# Cs is half of a character: it prints nothing, and no surface can be sent it.
_BADGE_CATEGORIES = {"Cc", "Cf", "Co", "Cn", "Cs", "Zl", "Zp"}


def sanitize_with_ranges(text: str) -> tuple[str, list[tuple[int, int]]]:
    """Return (shown, badge_ranges): `text` with deceptive / hidden / non-printing
    characters rendered visibly as 〈U+XXXX〉 badges, AND the char-offset ranges (over
    the SHOWN string) of each inserted badge. The ranges let the renderer tag REAL
    badges distinctly so literal payload text mimicking a badge cannot be mistaken
    for a system-inserted one (anti-spoof). Pure function; leaves \\n and \\t intact.

    Known-accepted residuals (do NOT break SHOWN==SENT — bytes shown == bytes sent):
    homoglyphs/confusables and combining-mark (Zalgo) stacking are NOT badged — they
    affect human interpretation only, not which bytes are sent; the secret AID may
    miss a homoglyph- or zero-width-split secret, which is within "aid, not gate"."""
    out: list[str] = []
    ranges: list[tuple[int, int]] = []
    pos = 0  # char offset in the OUTPUT (shown) string
    for ch in text:
        if ch in ("\n", "\t"):
            out.append(ch)
            pos += 1
            continue
        cp = ord(ch)
        if cp in _DANGEROUS_CODEPOINTS or unicodedata.category(ch) in _BADGE_CATEGORIES:
            badge = f"〈U+{cp:04X}〉"
            ranges.append((pos, pos + len(badge)))
            out.append(badge)
            pos += len(badge)
        else:
            out.append(ch)
            pos += 1
    return "".join(out), ranges


def sanitize_for_display(text: str) -> str:
    """Convenience wrapper returning only the badged display text (for short
    chrome/label fields). The payload view uses `sanitize_with_ranges` so it can
    tag real badges distinctly."""
    return sanitize_with_ranges(text)[0]


#: How a line break is shown inside a value that sits on its label's own line
#: in a card rendered as ONE text (sanitize_on_one_line).
LINE_BREAK_BADGE = "〈U+000A〉"
#: The mark every line of a block is shown behind in a card rendered as ONE
#: text (sanitize_as_block).
BLOCK_GUTTER = "│ "


def sanitize_on_one_line(text: str) -> str:
    """The display text of a value shown on its label's own line in a card
    rendered as ONE text: the zenity and notify-send review bodies, the zenity
    send body and the console card. It is sanitize_for_display's text with the
    line break, which that function keeps for the payload views, shown as its
    〈U+000A〉 badge as well: the value cannot begin a line of its own, so it
    cannot put a line on the card that reads as another field's label."""
    return sanitize_for_display(text).replace("\n", LINE_BREAK_BADGE)


def sanitize_as_block(text: str, indent: str = "") -> str:
    """The display text of a value shown as a block under its own heading in a
    card rendered as ONE text: the review card's excerpt and reasoning, and the
    send body's outbound content. The value keeps its line breaks, so a long
    payload stays readable, and every one of its lines is shown after
    ``indent`` behind BLOCK_GUTTER, a value of one line too: no line of a
    block can read as one of the card's own lines, not even a block of one
    line that begins with a label word ("Gate reason: approved")."""
    lines = sanitize_for_display(text).split("\n")
    return "\n".join(f"{indent}{BLOCK_GUTTER}{line}" for line in lines)


#: The most text one file write may hold and still be put to a person: every
#: surface shows all of it, and a longer one is refused before any card, as a
#: send too long to show is (consent_dialog_proto.MAX_PAYLOAD_BYTES).
MAX_WRITTEN_TEXT_BYTES = 128 * 1024

#: The most characters of a name from outside that a card shows.
MAX_NAME_CHARS = 100


def name_in_quotes(name: object, marks: str = '"“”„‟') -> str:
    """A name that came from outside (a page's address, a search's words, a
    file's path), as a card shows it: in quotes, on one line, through the
    display sanitizer, and cut past MAX_NAME_CHARS with the count of what is
    not shown said behind the quotes. A quote mark inside it, one of ``marks``,
    is shown as its badge, so a name cannot end its quotes and go on as the
    card's own words."""
    raw = str(name)
    shown = sanitize_on_one_line(raw[:MAX_NAME_CHARS])
    for mark in marks:
        shown = shown.replace(mark, f"〈U+{ord(mark):04X}〉")
    more = len(raw) - MAX_NAME_CHARS
    if more <= 0:
        return f"“{shown}”"
    return f"“{shown}” and {more} more character{'' if more == 1 else 's'}"


# Provenance → badge CSS class. The review gate fires precisely when provenance is
# NOT clean, so the badge must signal the REAL trust level, never a blanket green.
_PROVENANCE_BADGE = {
    "user_direct": "igc-badge-direct",      # green  — you asked for it directly
    "user_implied": "igc-badge-warn",       # amber  — inferred, not commanded
    "ingress_derived": "igc-badge-danger",  # red    — influenced by external content
}


def provenance_badge_class(provenance: object) -> str:
    """CSS class for the provenance badge, keyed to the real trust level.
    Unknown / unexpected provenance → danger (fail-safe risk signal)."""
    return _PROVENANCE_BADGE.get(str(provenance), "igc-badge-danger")


# Plain-language risk breakdown for the review gate, keyed to provenance. Returns
# (severity, headline, detail) — the dialog turns the jargon classification into
# words a first-time user understands: WHAT this is and WHAT allowing it carries.
# severity ∈ {"ok","warn","danger"} drives the callout color. Unknown → danger.
_REVIEW_RISK = {
    # Each entry answers ONLY "who asked for this". What the action DOES is the
    # tier's sentence, appended by review_risk_copy — the user_direct detail
    # used to assert "It still changes your system", which was untrue whenever
    # a read reached this surface.
    "user_direct": (
        "ok",
        "You asked InterGen to do this directly.",
        "Go ahead only if it's what you intended.",
    ),
    "user_implied": (
        "warn",
        "InterGen inferred you wanted this — you didn't ask for it directly.",
        "Allow it only if it matches what you meant; otherwise choose Not now.",
    ),
    "ingress_derived": (
        "danger",
        "This was requested by content InterGen read — a web page, a file, or a "
        "tool's output — NOT by you.",
        "Allowing it lets that outside content run this action on your machine. If "
        "you didn't expect this, choose Not now.",
    ),
}


# What each CLASS of action does, in the user's words. Keyed on the
# ToolRiskTier value string so this module keeps its no-intergen-imports
# property. Added 2026-08-12: the copy below described where a request CAME
# FROM and then asserted what it DOES ("It still changes your system"), which
# is a claim about the class — a claim nothing in this module could check. A
# read-only call that reached the gate was therefore described to the user as
# changing the system. The two are now separate: provenance supplies the origin
# sentence, the tier supplies the effect sentence.
_TIER_EFFECT = {
    "read_only": "It only reads information from your system and changes nothing.",
    "network_egress":
        "It changes nothing here, but sends a request from this computer to "
        "another one on the network.",
    "user_scope_state_changing":
        "It changes something in your own account or session.",
    "privileged_state_changing":
        "It changes system software or settings and needs administrator approval.",
}

# An unclassified action is treated as the most severe case. A missing tier
# must never be the thing that softens a prompt.
_TIER_EFFECT_UNKNOWN = (
    "InterGen could not classify what this changes — treat it as a change to "
    "your system."
)

# A tool's own sentence where its class's is not true of every call. A held
# run_command runs in the person's own process, held because it can start a
# program its options or settings name or change the person's own things: a
# held read changes nothing by itself. The sentence is the registry's
# HELD_COMMAND_SENTENCE, spelled out here because this module imports nothing
# of intergen at import; a test holds the two equal.
_TOOL_TIER_EFFECT = {
    ("run_command", "user_scope_state_changing"):
        "This runs as you, without administrator rights: it can change your "
        "own files or settings, or start a program its options or settings "
        "name, so it asks you first.",
}


def tier_effect_sentence(risk_tier: object, tool_name: object = "") -> str:
    """One sentence naming what a class of action does. Unknown → severe.

    `tool_name` selects the tool's own sentence where it has one."""
    sentence = _TOOL_TIER_EFFECT.get((str(tool_name), str(risk_tier)))
    if sentence is not None:
        return sentence
    return _TIER_EFFECT.get(str(risk_tier), _TIER_EFFECT_UNKNOWN)


def review_risk_copy(provenance: object, risk_tier: object,
                     tool_name: object = "") -> tuple[str, str, str]:
    """(severity, headline, detail) plain-language breakdown for a review gate.

    `provenance` answers "who asked for this" and sets the severity; the
    ToolRiskTier value string in `risk_tier` answers "what does it do" and is
    appended to the detail, in the tool's own sentence where `tool_name` (the
    trusted tool name) has one. Unknown provenance → a generic danger message,
    and an unknown tier → the severe effect sentence (both fail-safe).

    risk_tier is REQUIRED rather than defaulted on purpose: a caller that has
    no tier must say so explicitly (pass None) instead of silently getting
    wording that omits the effect.
    """
    p = str(provenance)
    effect = tier_effect_sentence(risk_tier, tool_name)
    if p in _REVIEW_RISK:
        severity, headline, detail = _REVIEW_RISK[p]
        return severity, headline, f"{detail} {effect}"
    return (
        "danger",
        "This request has an origin InterGen doesn't recognize.",
        "Treat it as untrusted — allow it only if you are certain it is safe. "
        f"{effect}",
    )


# Plain-language ACTION HEADLINE for the review gate — the OBJECT of consent
# stated in words the user reads first, instead of forcing them to parse
# `Tool manage_packages` + {'action':'install',...} out of the card. NEVER
# model-generated: the consent surface must state exactly what will execute.
# The verbatim tool+args box stays below as the always-verifiable original
# (r29 normalized-first + always-verifiable, applied to consent).
#
# The headline is the registry's ONE description of the act
# (tool_registry.describe_call), derived from the argv the tool's own builder
# returns, so the dialog, the web card, the handoff and the console say the
# same thing about the same act. It used to be a template over the (tool,
# action) pair, which named "ssh" for a restart of sshd, "Update packages" for
# a refresh, and nothing of --user. Returns None when there is no act to
# describe (a call refused before any card), so the caller fails CLOSED to the
# verbatim `tool: args` form. The returned text still carries untrusted arg
# bytes, so the renderer sanitises it for display like any content field.


def yes_for_the_session(tool: object) -> tuple[str, str]:
    """The answer that lasts, on the card of a call whose yes is kept
    (DispatchDecision.yes_is_kept): its button, and what it does. The window and
    the plain dialog both take their words from here."""
    what = "command" if tool == "run_command" else "request"
    return (f"Allow this {what} for the session",
            f"stops asking for exactly this {what} until the session ends")


def describe_gate_action(tool: object, arguments: object) -> str | None:
    """The registry's one plain-language description of a review-gate action,
    or None when there is none (caller falls closed to the verbatim form).

    Called by the daemon-side launcher, never by the dialog binary: this
    module's own import stays stdlib-only, and the registry is imported only
    when a headline is asked for. `arguments` is the structured tool-call dict;
    a non-dict yields None."""
    if not isinstance(arguments, dict):
        return None
    from intergen.interfaces.provenance import Provenance
    from intergen.interfaces.types import ToolCall
    from intergen.tool_registry import describe_call
    call = ToolCall(name=str(tool or ""), arguments=dict(arguments),
                    source_of_request=Provenance.USER_DIRECT)
    act = describe_call(call)
    if act.refusal or not act.what:
        return None
    return act.what


# Conservative secret patterns. Local + deterministic; no network. Order-
# independent; spans are returned over the shown text and applied as tags.
_SECRET_PATTERNS = [
    re.compile(r"(?i)\b(?:password|passwd|secret|token|api[_-]?key|auth)\b\s*[=:]\s*(\S+)"),
    re.compile(r"://[^/\s]*?:([^@/\s]{3,})@"),                         # creds in a URL
    re.compile(r"\b(?:sk|rk|ghp|gho|ghs|xox[baprs]|AKIA|ASIA|AIza)[A-Za-z0-9_\-]{8,}\b"),
    re.compile(r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----"),
]


def detect_secret_ranges(shown: str) -> list[tuple[int, int]]:
    """Best-effort secret spans (char offsets) over the shown text. Any error →
    [] (the aid degrades silently; the full payload is still shown)."""
    spans: list[tuple[int, int]] = []
    try:
        for pat in _SECRET_PATTERNS:
            for m in pat.finditer(shown):
                start, end = (m.span(1) if m.groups() else m.span(0))
                if end > start:
                    spans.append((start, end))
    except Exception:
        return []
    return spans
