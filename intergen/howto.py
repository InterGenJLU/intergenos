# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""InterGen teaching how-to corpus — curated, VERIFIED answers for the explain intent.

Sibling to ``reference.py``. Where :class:`ReferenceIndex` grounds the FREEFORM path
with facts the small model paraphrases, this corpus serves curated, verified answers
*directly* for the EXPLAIN intent (PI-218-2). A 2B model emitting system commands from
its own weights is a silent-failure risk — it will confidently hand a user ``apt
install`` or wrong ``pkm`` syntax. For the high-frequency / high-risk how-tos we hand
the user a CHECKED answer, not a generated guess: "turn unverified assumptions into
checked gates" applied to the assistant's own output (security-first).

Retrieval is RAG over the already-running ``nomic-embed`` model — the SAME embedder the
:class:`~intergen.semantic.SemanticMatcher` uses, injected in, no new model loaded. A
deterministic keyword-overlap fallback keeps the corpus answering when the embedding
server is down (graceful degradation, never go dark).

Design invariants (mirroring reference.py):
  - READ-ONLY, in-tree, query-scoped. No new writable state.
  - GROUND-TRUTH FILTERED. An entry whose ``requires`` binaries are not on PATH is
    never surfaced (so the corpus cannot teach a command for a tool that was removed).
  - SINGLE SOURCE OF TRUTH. Every entry carries a ``doc_source`` — the wiki/``docs``
    page it must agree with — so the teaching corpus and the documentation cannot drift.
"""

from __future__ import annotations

import json
import logging
import os
import re
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from intergen import glass

if TYPE_CHECKING:  # numpy is an embedding-path-only dep — keep it out of the import
    import numpy as np

    from intergen.reference import ReferenceIndex

logger = logging.getLogger(__name__)


def _np():
    """Import numpy lazily (embedding path only) — keeps this module importable on a
    first-run system before the AI runtime deps are installed, exactly like
    ``intergen.semantic``; the corpus degrades to the keyword fallback instead of
    taking the daemon down."""
    import numpy as np
    return np


# Resolution order (mirrors intergen.voice / model_manager): explicit env override
# -> shipped system dir -> in-repo dev copy. The build installs the curated corpus
# to the system dir (read-only, on dm-verity, under the AI-immutable /usr/share/
# prefix so the AI can never rewrite its own teaching content); the in-tree copy is
# the dev fallback when running from source.
_ENV_DIR = "INTERGEN_HOWTO_DIR"
_SYSTEM_DIR = Path("/usr/share/intergen/howto")
_REPO_DIR = Path(__file__).resolve().parent / "data" / "howto"


def _default_data_dir() -> Path:
    """The first existing corpus dir in resolution order; the system dir if none
    exists yet (so the 'absent' warning names the shipped path)."""
    env = os.environ.get(_ENV_DIR)
    if env and Path(env).is_dir():
        return Path(env)
    if _SYSTEM_DIR.is_dir():
        return _SYSTEM_DIR
    return _REPO_DIR if _REPO_DIR.is_dir() else _SYSTEM_DIR


# A retrieval below this cosine is treated as "no curated answer" — the caller then
# answers generatively (still suppressing the auto-execute) rather than serving a
# weakly-related how-to. nomic-embed paraphrase cosines run high; 0.72 keeps genuine
# paraphrases while rejecting unrelated queries. Callers may override per context.
DEFAULT_THRESHOLD = 0.72
# The floor for a query that arrives WITHOUT an instructional prior (a plain
# imperative, which is an action to dispatch) or that names no procedure at all
# (an orientation ask) — only a strong match may capture those as teaching. On
# the embedding scale; the caller asks for it with ``strong=True`` rather than
# passing a number, because a floor is only meaningful on the scale of the path
# that produced the score.
STRONG_THRESHOLD = 0.82

# ── the keyword fallback's floors — MEASURED, not chosen ───────────────────
#
# When the embedding server is unavailable the corpus scores by word overlap
# instead of cosine, and a machine has been observed serving on that path. Its
# floors were originally chosen; these are read off the corpus itself.
#
# CALIBRATION (re-run 2026-10-29 against the shipped corpus — 162 entries,
# 436 triggers; harness: scripts/howto-keyword-calibration.py, which reproduces
# every keyword-path figure here. The healthy-path figures, and those named as
# the first measurement's, come from the first run, 2026-08-06, against 160
# entries and 414 triggers):
#   * POSITIVES — 331 held-out-trigger queries: each of the 331 triggers
#     belonging to an entry with two or more phrasings, removed from the index
#     and then asked. The corpus demonstrably covers each one, so each must be
#     served. Their query-normalized overlap runs 0.0-1.0, median 0.5.
#   * NEGATIVES — 20 off-corpus questions sharing ordinary words with real
#     triggers. The binding one is "how do I add a user to my gym membership":
#     it CONTAINS the real trigger "how do I add a user", so every word-overlap
#     score puts it at 0.5, inside the positive range. No single overlap floor
#     separates it without also refusing legitimate questions that add context
#     words — which is why there are two conditions, not one.
#   * What DOES separate it: its extra words (gym, membership) are unknown to
#     the corpus. Measured as the share of a query's content words present in
#     the corpus's trigger vocabulary, the off-corpus negatives reach at most
#     0.5 among those that clear the overlap floor, while the positives sit at
#     median 1.0 with a 5th percentile of 0.5. KEYWORD_MIN_KNOWN_SHARE is the
#     lowest value that clears every measured negative.
#   * At these two floors: 249/331 positives served (75.2%) and 0/20 negatives.
#     The first measurement found 238/306 (77.8%) and 0/20, against 133/306
#     (43.5%) and 1/20 for the previous single chosen floor of 0.5 on a
#     Jaccard score — the earlier floor both refused most questions the corpus
#     covers AND served the hardest negative, because 0.5 was exactly that
#     negative's score and the gate admits equality.
#   * Each floor is the LOWEST value that clears every measured negative: the
#     off-corpus negatives peak at 0.3333 and the next positive score above
#     that is 0.4, so any floor in (0.3333, 0.4] gives identical verdicts and
#     0.34 is the one written down. Same rule for the strong floor below.
#   * MEASURED AGAINST THE HEALTHY PATH, which is what the degraded path stands
#     in for: run through the live embedding server, the first measurement's
#     306 positives are served 277 times (90.5%). The keyword floors above
#     agree with the embedding path's served/refused verdict on 249/306
#     (81.4%), and that is the maximum available — agreement is flat at 249
#     for every floor up to 0.4 and falls away above it. So the floor that the
#     off-corpus negatives force from below is also the floor that agrees best
#     with the healthy path; the two criteria pick the same number rather than
#     trading off.
#   * One measured disagreement runs the OTHER way and is a finding about the
#     embedding floor, not this one: the embedding path SERVES the gym-
#     membership negative (cosine 0.8480 against DEFAULT_THRESHOLD 0.72) while
#     the keyword path now refuses it. DEFAULT_THRESHOLD is outside this
#     calibration's scope and is left as it stands.
#
# WHAT THIS CANNOT DO, stated rather than implied: word overlap cannot tell a
# question the corpus answers from a question that merely reuses its words. It
# reliably rejects a query whose subject the corpus has never heard of, which is
# the off-corpus case; it does not certify that a served answer is the BEST one
# in the corpus. Entry selection on this path is measured at 54.6% exact-entry
# (136 of the 249 served; 50.8% at the first measurement, against 71.1% for the
# embedding path on the same queries). Part of the gap is the corpus carrying
# more than one entry for a task: serving either is a correct answer, and the
# measurement counts only one of them as exact, so the exact-entry share is a
# floor on how often this path is right, not a ceiling. The commonest misses at
# the re-run are a neighbouring task's entry: held out, five "remove" phrasings
# are served the install entry and three "install" phrasings the remove entry.
# The first measurement read the original candidate selection. Weak candidates
# now also need a shared subject before ranking and admission, and the re-run's
# figures are read through that selection; the measured score floors
# themselves remain unchanged.
KEYWORD_THRESHOLD = 0.34
KEYWORD_MIN_KNOWN_SHARE = 0.60
# The keyword-scale counterpart of STRONG_THRESHOLD, measured the same way
# against the queries the router actually sends with strong required — plain
# imperatives (an action to dispatch, not a lesson) and orientation asks that
# name no procedure. Of the 19 measured, the embedding path serves 5, all of
# them questions a trigger covers word for word (cosine 0.89-0.93); the 14 it
# refuses score at most 0.6667 on the keyword scale ("create a scripts folder",
# "remove the transmission package") while all five it serves score exactly
# 1.0. Any floor in (0.6667, 1.0] therefore reproduces the healthy path's
# verdict on 17 of the 19, and 0.68 is the lowest such value.
#
# THE TWO IT DOES NOT REPRODUCE are named below. An earlier draft of this floor
# sat at 0.51, measured against a strong-band population that did not yet
# include the action shapes; the full test suite caught it by way of a file-
# lifecycle offer that stopped firing, because the corpus began capturing
# "create a scripts folder" as teaching. The population here now carries those
# shapes so the same gap cannot reopen silently.
#
# TWO STRONG-BAND QUERIES CANNOT BE SEPARATED BY ANY FLOOR, and the harness
# names them rather than letting them pass quietly: "how do I use this" and
# "how does this work" reduce to one or two very common words that some trigger
# supplies in full, so they score 1.0 exactly as a real one-word question like
# "what is pkm" does. The embedding path refuses both; the keyword path serves
# them. That is the honest cost of word overlap standing in for meaning.
KEYWORD_STRONG_THRESHOLD = 0.68

# STARTUP EMBEDDING BATCH SIZE. The trigger corpus is embedded when the router is
# constructed, against an embedding server started with --parallel 1 and reached
# through a client whose default timeout is 30 s. Sending the whole corpus as one
# request makes the cost of that request grow with the corpus, and the failure is
# not confined to the request: the client gives up while the server keeps working,
# so the single slot is still occupied when the next embedding is asked for.
# Measured on an installed system 2026-08-25, on the wiki index which had the same
# shape: one gate run spent 609 s, of which 300 s was an abandoned whole-corpus
# request and another 300 s was a ONE-TEXT query embedding queued behind it. The
# wiki index was bounded into 32-passage requests then; this is the same bound for
# the same reason, on the same server, through the same client.
#
# THE WORK IS NOT BOUNDED — only the request is. The wiki index also carries a time
# budget and may finish later, because a wiki that is not yet embedded still answers
# by keyword. Teaching does not have that latitude: intergen/router.py records that
# it is an advertised feature that must always be on, and logs at CRITICAL when the
# corpus fails to load. So this loop runs until every trigger is embedded.
_EMBED_BATCH = 32

_WORD_RE = re.compile(r"[a-z0-9]+")
# Letters the word reader above does not read: a letter outside a-z, in any
# script. Until these were counted, a question written in another script lost
# every word but the Latin ones it carried, so "我用的是什么 shell？" (which shell
# am I using) read as "shell" alone, a trigger covered the whole of it, and the
# known-share condition read the question as fully known — measured on the
# shipped corpus, 10 of 12 such questions were served a curated answer the
# embedding path refuses. A run of these letters is a word the corpus does not
# know; an ideograph is a word on its own (see _unread_words).
_UNREAD_RE = re.compile(r"[^\W\d_a-z]+")
# High-frequency words that carry no retrieval signal — excluded from the keyword
# fallback so "how do I ..." boilerplate doesn't inflate overlap with every entry.
_STOPWORDS = frozenset((
    "how", "do", "i", "to", "the", "a", "an", "my", "is", "what", "whats",
    "can", "you", "me", "of", "on", "in", "for", "and", "it", "this", "that",
    "with", "show", "tell", "explain", "command", "s",
))

# These words describe asking or operating, rather than the subject requested.
# Keep short subject names such as IP and singular-fold ordinary plurals.
_SUBJECT_STOPWORDS = _STOPWORDS | frozenset((
    "am", "any", "are", "as", "at", "be", "been", "by", "current", "currently",
    "did", "does", "from", "get", "had", "has", "have", "if", "its", "just",
    "mine", "or", "our", "please", "set", "should", "so", "some", "than",
    "their", "them", "then", "there", "these", "they", "those", "up", "us",
    "use", "used", "using", "was", "we", "were", "when", "where", "which",
    "who", "why", "will", "would", "your", "yours", "check", "see", "find",
    "list", "run", "start", "stop", "add", "remove", "change", "make", "install",
    "installed", "installing", "system", "computer", "machine", "intergenos",
    "linux", "everything", "something", "fix", "repair",
))


def _subject_words(text: str, *, question: bool = False) -> set[str]:
    words = set()
    for word in re.findall(r"[^\W_]+", text.lower()):
        if word in _SUBJECT_STOPWORDS:
            continue
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        words.add(word)
    # Updating DNS names an object; an objectless update question names the
    # update operation itself. Do not let the verb override an explicit object.
    return (words - {"update", "upgrade"} or words) if question else words


# TWO THINGS A TURN NAMES OUTRIGHT, read before any likeness.
# THE ASSISTANT ITSELF: "you" names nothing to a comparison of words or of
# meaning, so "how do I turn you off" was nearest to the text on the computer's
# power, "how do I uninstall you" to the one on any package and "how do I delete
# you" to the one on a person's account. The turn that asks how the assistant
# is ended has one text; what it is stopped FROM ("stop you from searching the
# web"), or what is its own ("the assistant's logs"), is another question.
# THE WHOLE COMPUTER, asked to restart or to turn off with nothing beside it:
# it has the text on that, said as a question or as a request.
_ITSELF = (r"(?:you|yourself|inter\s?gen(?:\s+(?:ai|assistant))?|(?:the|this|an?|my)\s+"
           r"(?:(?:inter\s?gen|ai|local)\s+)*(?:assistant|ai|inter\s?gen))")
_ITS_UNIT = r"(?:\s+(?:service|daemon|unit|app|program))?"
_UNTIL_THE_END = (
    r"(?:\s+(?:completely|entirely|permanently|fully|for\s+good|forever|now|please|altogether|automatically|by\s+itself"
    r"|starting|running|(?:from|on|off)\s+(?:this|my|the)\s+(?:computer|pc|machine|laptop|system)"
    r"|from\s+(?:starting|running|launching)|(?:at|on)\s+(?:boot|login|startup|start)|in\s+the\s+background))*"
    r"(?=\s*(?:[.?!,;]|$)|\s+(?:and|or|but|if)\b)")
_ENDS_ITSELF = re.compile(
    rf"\b(?:(?:turn|switch|shut|power)\s+(?:off|down)\s+{_ITSELF}{_ITS_UNIT}"
    rf"|(?:turn|switch|shut|power)\s+{_ITSELF}{_ITS_UNIT}\s+(?:completely\s+)?(?:off|down|back\s+on)"
    rf"|(?:disable|deactivate|stop|quit|kill|restart|reboot|uninstall|remove|delete|erase|get\s+rid\s+of)\s+{_ITSELF}{_ITS_UNIT}"
    rf"|(?:use|run|work|keep)\b[^.?!]*\bwithout\s+{_ITSELF}"
    rf"|(?:don't|do\s+not)\s+(?:want|need)\s+{_ITSELF}){_UNTIL_THE_END}", re.IGNORECASE)
# What may stand before it: a question how, whether or what if, a wish, a request.
_ASKS_IT = re.compile(
    r"(?:(?:please|hey|hi|ok|okay|and|so|but|then)[\s,]+)*(?:(?:how|why|can|could|may|will|would|is\s+(?:it|there)"
    r"|what(?:'s|\s+is|\s+happens|\s+if|\s+do)|i(?:'d|\s+would)?\s+(?:want|like|need|wish)|show\s+me|tell\s+me\s+how|let\s+me)"
    r"\b[^.?!]*|i\s*|we\s*)?", re.IGNORECASE)
_COMPUTER = r"(?:(?:my|the|this)\s+(?:whole\s+)?)?(?:computer|pc|machine|laptop|system)"
_POWERS_THE_COMPUTER = re.compile(
    rf"(?:(?:please|hey|ok|okay|just|go\s+ahead\s+and|(?:can|could|would|will)\s+you|i\s+(?:want|need)\s+you\s+to)[\s,]+)*"
    rf"(?:(?:restart|reboot|shut\s*down|power\s+(?:off|down))(?:\s+{_COMPUTER})?"
    rf"|(?:turn|switch)\s+off\s+{_COMPUTER}|(?:turn|switch|shut|power)\s+{_COMPUTER}\s+(?:off|down))"
    rf"(?:[\s,]+(?:now|please|right\s+now|for\s+me|immediately|again))*\s*[.!?]*", re.IGNORECASE)


# Reference questions have two parts: the fact wanted (file, package,
# example, etc.) and the subject it describes. A page title by itself is
# insufficient. Match the whole question so a command, a second request or
# another product cannot acquire an answer by sharing its vocabulary.
_BOOK_PREFIX = re.compile(
    r"^(?:(?:according to|in|from) (?:the |our )?(?:intergenos )?(?:manual|wiki|guide|docs)[, ]+"
    r"|(?:check|consult|look in) the (?:manual|wiki|guide|docs)(?: for me)?(?: and |[, ]+))?"
    r"(?:(?:please[, ]+)?tell me )?", re.I)
_FILE_QUESTION = (r"(?:(?:which|what) file "
                  r"(?:holds|contains|lists|stores|defines)|where (?:do|can) i find)")
_ACCOUNTS_FILE = r"(?:which|what) file in the accounts guide (?:holds|contains|lists|defines)"
_GROUPS = r"(?:the )?(?:local group definitions|local groups|definitions of local groups)"
_INDEX = r"(?:mirror|repository|package|pkm) index"
_KEY = rf"(?:the )?(?:(?:public|trusted|verification) key for (?:the )?{_INDEX}|{_INDEX} (?:public|verification) key)"
_MODELS = r"(?:the )?(?:(?:downloaded|local|intergen) )?(?:models|model files)"
_OPT_OUT = r"(?:(?:after|on) (?:opting out of|disabling|turning off)|(?:after|when|if) i (?:disable|opt out of|turn off)) intergen"
_MODEL_LOCATION = (rf"(?:where are {_MODELS} (?:kept|stored|left)|"
                   rf"(?:which|what) (?:folder|directory) (?:still )?(?:holds|contains|stores) {_MODELS})")
_REPORT = r"(?:an? |the |this |my )?(?:bug |crash |issue )?report"
_ISSUE = r"(?:bug(?: report)?|feature request)"
_BINARY = (r"(?:a binary input(?: (?:in|to) intergenos| (?:mentioned |described )?in the introduction)"
           r"|binary firmware (?:shipped with|included in) intergenos)")
_GUIDE = r"(?:the |our )?(?:intergenos )?one[- ]page (?:guide|overview|summary)"

_REFERENCE_PATTERNS = {key: re.compile(pattern, re.I) for key, pattern in {
    "reference-groups": rf"(?:(?:{_FILE_QUESTION}|{_ACCOUNTS_FILE}) {_GROUPS}|where are {_GROUPS} (?:defined|stored|listed))",
    "reference-index-key": rf"(?:{_FILE_QUESTION} {_KEY}|where is {_KEY} (?:kept|stored))",
    "reference-signing": (
        rf"{_FILE_QUESTION} (?:the )?private (?:signing )?key for (?:the )?{_INDEX}"),
    "reference-models": rf"(?:{_OPT_OUT},? {_MODEL_LOCATION}|{_MODEL_LOCATION} {_OPT_OUT})",
    "reference-offline": (
        r"(?:which|what) package (?:ships|provides|installs|includes|contains|supplies) (?:the )?"
        r"(?:(?:offline|local) (?:intergenos )?(?:wiki|manual|documentation)"
        r"|(?:local copy of the )?(?:full )?(?:intergenos )?(?:wiki|manual|documentation) for offline (?:use|reading))"),
    "reference-issues": (
        r"(?:where|how) (?:do|can|should) (?:i|we) (?:(?:file|submit|send|open|post) (?:an? |my )?(?:ordinary |regular )?"
        rf"(?:intergenos {_ISSUE}(?: or (?:a )?{_ISSUE})?|{_ISSUE} (?:for|about|in) intergenos)"
        r"|report (?:an (?:ordinary )?)?intergenos bug|(?:report (?:a |an ordinary )?bug|request a feature) (?:in|for) intergenos)"),
    "reference-report-field": (
        r"(?:(?:my |the )?(?:app|program|application) crashed(?:[:,] [^?!;.]{1,120})?[.] )?"
        r"(?:which|what) (?:os )?(?:version|release) field "
        rf"(?:goes in {_REPORT}|should i (?:include|put) (?:in|with) {_REPORT}"
        rf"|does the troubleshooting guide (?:ask for|ask me to include (?:in|with) {_REPORT}))"),
    # A trailing "for me" may have been stripped as conversational filler.
    "reference-overview": (
        rf"(?:which|what) (?:part|section) of {_GUIDE} "
        r"(?:helps me decide|explains who intergenos is for|should i read)"
        r"(?: (?:to (?:see|decide|find out) )?(?:if|whether) intergenos is(?: right)?(?: for me)?)?"),
    "reference-firmware": (
        rf"(?:what(?: is|'s| would be) (?:an|one|a good) example of {_BINARY}|"
        r"(?:which|what) example of (?:a )?binary input does the introduction (?:give|mention)"
        r"(?: for (?:the )?(?:devices|hardware)(?: in my computer)?)?)"),
}.items()}


# What such a turn names and nothing else does: these texts stand in no index, so
# "how do I turn that off" is not drawn to the one on the assistant.
NAMED_ONLY = frozenset({"igos-assistant-off", "igos-timer", "igos-calendar-entry",
                        "pkm-update-failure", "pkm-repeat-update", "igos-release-support",
                        "pkm-package-sources", "pkm-update-one", "igos-first-steps", "igos-after-setup", "igos-final-check",
                        "igos-desktop-tour", "igos-learn", "igos-newer-release", "igos-release-notes", *_REFERENCE_PATTERNS})
# What the assistant does itself where it has tools: "lock the screen" gets the
# command to approve there, and these texts answer only who asks how. Where it has
# none, the act card teaches from them.
ASKED_HOW_ONLY = frozenset({"desktop-volume", "desktop-lock-the-screen", "desktop-default-browser", "net-open-a-port",
                            "files-empty-trash", "igos-set-alarm", "desktop-mute-microphone", "disk-how-do-i-clean-up-my-system"})
# Its steps erase what is there. A word of those steps ("open", "check", "partition") is no
# sign that they were asked for, so this text answers only what its own questions name.
ERASES = frozenset({"disk-encrypt-a-usb-stick"})
# How to make room on a disk: asked for in these words, a reading of what takes the space is no answer (router._passes_over).
MAKES_ROOM = frozenset({"disk-how-do-i-free-up-disk-space", "disk-how-do-i-clean-up-my-system"})
# WHAT A QUESTION HAS TO NAME FOR THESE TEXTS. The likeness alone gave "why is my
# internet so slow" the text on a slow computer, "how do I play a video" the one on
# a DVD, "how do I start a program" the one on what starts by itself, and "who made
# you", where no vectors are, the one on who makes InterGenOS.
_THIS_SYSTEM = (r"inter\s?gen\s?os|(?:this|the|your)\s+(?:operating\s+|linux\s+)?(?:system|distro|distribution|os|linux|project)"
                r"|this\s+(?:based|built|made|safe|secure)|linux\s+from\s+scratch")
_BY_ITSELF = (r"automatic(?:ally)?|auto-?start\w*|boot\w*|start-?up|log(?:s|ging)?[\s-]*(?:in|on)"
              r"|by\s+(?:itself|themselves)|on\s+(?:its|their)\s+own")
# Some words beside the thing ask for something else: "forget the wifi password I told you", "generate a strong password for me".
_NOT = r"^(?!.*\b(?:{0})\b).*"
# Who signs in: the asker, or whoever stands between the verb and the act ("can my employee sign in", "let a guest log in").
_SOMEBODY_ELSE = (r"guests?|visitors?|strangers?|another|others?|(?:any|some|every)(?:one|body)|child(?:ren)?|kids?|"
                  r"(?:can|could|may|will|would|should|does|let|allow|for) (?!(?:i|me|we|us|you|it|this|that|how|my (?:own )?(?:account|user|login))\b)"
                  r"(?:\w+ ){1,4}?(?:to )?(?:log|sign)[ -]?in|"
                  r"(?:login|sign-?in|account) (?:for|of) (?!(?:me|my (?:own )?(?:account|user|login)|myself)\b)\w+")
_NO_MORE = r"(?:stop|disable|turn(?:ing|ed)? off|switch(?:ing|ed)? off|get rid of|remove|undo)"
_THE_ASKER = r"(?:(?:turn|switch) on|enable|activate|set up|how (?:to|(?:do|can|could|would|should) (?:i|we))|can i|could i|i (?:want|need|would like|don'?t want)|i'?d like|my (?:own )?(?:account|user|login))"
HAS_TO_NAME = {entry: re.compile(rf"{_NOT.format(other)}\b(?:{thing})\b", re.IGNORECASE | re.DOTALL) for entry, (thing, other) in {
    "users-docker-access": (r"docker(?=.*\b(?:without (?:typing |using )?sudo|(?:regular|non-root) user|needing sudo)\b)|without sudo.*\bdocker", r"install|remove|uninstall|update|delete|stop docker|start docker"),
    "users-passwordless-command": (r"passwordless sudo|sudo(?=.*\b(?:passwordless|without (?:typing |entering |using )?(?:(?:a|my|the) )?password|stop asking for (?:a |my )?password)\b)", r"docker|install|remove|ssh|forgot|reset|change|wrong|lost|recover|group"),
    "pkm-automatic-checks": (r"(?:updates?|upgrades?)\b(?=.*\b(?:automatic(?:ally)?|timer)\b)|automatic(?:ally)?\b.*\b(?:updates?|upgrades?)", r"disable|stop|off|remove|uninstall|browser|firmware"),
    "igos-source-repository": (r"(?:repo|repository)\b.*\b(?:software development|version control|source control|programming)|(?:git|code|source) (?:repo|repository)", r"package|pkm|mirror|install|delete|remove|clone"),
    "self-how-it-works": (r"how (?:do you|does (?:intergen|the (?:local )?assistant)) (?:work|answer (?:my )?questions|process (?:my )?requests)(?: exactly)?(?=[?!. ]*$)", r"offline|without|online|script"),
    "net-nfs-sharing": (r"nfs(?=.*\b(?:shar(?:e|ing)|server|export)\b)|(?:share|sharing|export)\b.*\bnfs", r"disable|remove|stop|unmount|disconnect|delete|troubleshoot|error"),
    "pkm-package-holds": (r"(?:packages?|pkm|updater)\b.*\b(?:held|kept back|holds?|unhold)|(?:held|hold|unhold)\b.*\bpackages?", r"rollback|roll back|downgrade"),
    "pkm-preview-updates": (r"(?:check|list|see|preview|show)\b.*\b(?:updates?|upgrades?|upgraded|upgradable)", r"automatic(?:ally)?|timer|firmware|browser|install (?:all |the )?updates"),
    "pkm-hold-kernel": (r"kernel(?=.*\b(?:held|hold|pin|upgraded)\b)|(?:hold|pin|keep)\b.*\bkernel", r"boot|rollback|downgrade|remove|uninstall"),
    "pkm-package-files": (r"(?:files?|folder|contents|where)\b.*\b(?:package|firefox|program)|(?:package|firefox|program)\b.*\b(?:files?|folder|stored|installed)", r"remove|delete|profile|download|cache|history"),
    "users-password-manager": (r"passwords?|logins?", r"wi-?fi|wireless|sudo|root|forgot(?:ten)?|change|reset|last time|last login"),
    "system-restore-documents": (r"files?|documents?|photos?|pictures?|folders?|deleted?|trash|backups?|chronicle|version", r"package|packages|kernel"),
    "net-is-a-server-up": (r"servers?|web ?sites?|sites?|nas|host", r"install|set up|setup|start|restart|stop|web server|nfs|share|sharing"),
    "igos-clocks-countdown": (r"timer|countdown", r"systemd|service|update|boot|script|python|disable|remove|stop"),
    "igos-set-alarm": (r"alarm", r"systemd|service|script|python|disable|remove|stop|home|security"),
    "files-empty-trash": (r"(?:empty|clear)\b.*\btrash", r"restore|recover|undo|automatically|without|script"),
    "desktop-read-screenshot": (r"(?:screenshot|screen capture|capture my screen)\b.*\b(?:text|says|describe|read)|(?:read|describe|text)\b.*\b(?:screenshot|screen capture)", r"save|folder|delete|upload|email"),
    "media-play-a-dvd": (r"dvds?", r"burn|rip|copy"),
    "net-wifi-password": (r"pass(?:word|phrase|code)s?|key",
                          r"forget|told|remember|change|reset|set|(?:forgot|forgotten|lost)(?!.*\b(?:wi-?fi|wireless|network|router|internet)\b)"),
    # "Is my printer working" is a reading of the printer, and "my printer isn't working" the same words but one.
    "net-why-won-t-my-printer-print": (r"(?:is|does|wo|ca|did|are|do)n'?t|cannot|not|never|nothing|stuck|jam\w*|why|fix|trouble\w*|problems?|errors?|refus\w+|stopped|offline|paused",
                                       r"scan\w*|3d|buy|recommend|install|add|connect|share"),
    "disk-health": (r"health\w*|fail\w*|dying|die|dead|broken|bad\s+sectors?|smart|wear|worn|faulty|lifespan|ok|okay", r"battery|full|space|encrypt\w*|room|usb|stick|dvd|cd"),
    "disk-how-do-i-clean-up-my-system": (r"clean\w*|junk|rid|tidy|clear\s+(?:out|up)|leftovers?|unused|cruft|bloat\w*|declutter", r"keyboard|screen|desk|fan|dust|history|cookies|virus\w*|malware"),
    "user-how-do-i-delete-a-user": (r"users?|accounts?|logins?|person|people|someone|somebody|profile", r"e-?mail|online|google|facebook|microsoft|password|picture|photo"),
    "desktop-full-screen": (r"full\s?-?screen", r"game|record\w*|screenshot|resolution"),
    "access-reader": (r"screen[ -]?readers?|orca", r"whales?|wildlife|marine|qr|sd cards?|reader mode"),
    "access-blind": (r"blind(?:ness)?|without sight|can(?:not|.t) see the screen at all", r"colou?rs?|colou?rblind\w*|one eye|blind spot|carbon copy"),
    "access-speech": (r"aloud|out loud|text[ -]to[ -]speech|speech synthesi[sz]er|speak\w*.*(?:reply|replies|answers?|text)", r"speech[ -]to[ -]text|therap\w*|write|draft|wedding"),
    "access-dictation": (r"dictat\w*|speech[ -]to[ -]text|voice typ\w*|(?:speech|speak\w*|talk\w*|microphone).*(?:typ\w*|text)|typ\w*.*(?:speak\w*|voice)", r"record\w*|contract|terms|text[ -]to[ -]speech"),
    "access-mouse": (r"mouse keys?|keypad|number pad|(?:mouse|pointer).*keyboard|keyboard.*(?:mouse|pointer)|use a mouse.*move the pointer", r"ssh|speed|typing|scroll|wireless"),
    "access-hover": (r"hover\w*|dwell|click.*(?:without|automatically|still)|can.t (?:press|click).*button|mouse.*(?:stop moving|still)", r"double[ -]click|right[ -]click|touchpad"),
    "access-voice": (r"voice (?:control|commands?)|(?:control|run).*(?:voice|speaking)|(?:voice|spoken).*?(?:command\w*|open|control)|tell.*computer.*out loud", r"record\w*|calls?|chat|messages?|dictat\w*"),
    "access-keyboard": (r"(?:(?:on[ -]?)?screen|virtual|touch)[ -]?keyboard|keyboard.*(?:screen|tap)|typ\w*.*(?:screen|without.*keyboard|click\w*|mouse)", r"backlight|brightness|layout|lights?|phone"),
    "access-overview": (r"accessibility|disabilit(?:y|ies)|disabled users|desktop more accessible", r"policy|pension|rights|website"),
    "access-contrast": (r"contrast|stand out.*background", r"compare|photo\w*|pictures?|images?|printer|video"),
    "access-zoom": (r"magnif\w*|zoom\w*", r"firefox|browser|web|pages?|pdf|install\w*|meetings?|calls?|videos?|photos?|pictures?|windows? (?:open|clos\w*)"),
    "access-sticky": (r"sticky keys?|shortcut\w*.*(?:one|together)|(?:two|several|multiple) keys|ctrl.*separate\w*", r"dirt\w*|clean\w*|notes?|spill\w*|ssh"),
    "access-slow": (r"slow keys?|(?:quick|short|brief) taps?.*keys?|(?:keys?|keyboard).*(?:wait|quick|short|accident\w*|brief)|accident\w*.*key\w*", r"ssh|mouse|spare|battery|replacement"),
    "access-bounce": (r"bounce keys?|(?:key\w*|letters?).*(?:twice|shak\w*|double)|(?:double|second|duplicate|repeat\w*).*key\w*", r"ssh|password|holding|hold down"),
    "access-motion": (r"animations?|animating|(?:reduce|screen|desktop).*motion|desktop moving|windows? zooming", r"create|make an? animation|video|game|blender"),
    "access-colour": (r"colou?r[ -]?blind\w*|red.*green|green.*red|on and off.*colou?r|without colou?r|shapes.*switch\w*|colou?r filters", r"photos?|pictures?|images?|printer|camera|css"),
    "access-alerts": (r"visual (?:alerts?|bell)|flash\w*.*(?:alerts?|sounds?|beeps?)|(?:alerts?|sounds?|beeps?).*flash\w*|(?:deaf|hear).*alerts?", r"flash drive|pop[ -]?ups?|notifications?"),
    "desktop-touchpad": (r"touch[ -]?pad|track[ -]?pad|tap(?:ping)?|click(?:ing)?|two fingers?", r"(?:on[ -]?)?screen keyboard|virtual keyboard"),
    "desktop-alert-sound": (r"beep\w*|(?:alert|system|error|warning)\s+(?:sounds?|noises?)|ding\w*", r"bios|fan|start-?up|boot|smoke|speaker\s+test"),
    "system-backup-schedule": (r"chronicle|backups?|back(?:s|ed)? up", r"install|update|upgrade|remove|uninstall|restore|recover|deleted|last backup|back up now|phone"),
    "system-backup-location": (r"chronicle|backups?|backed up", r"install|update|upgrade|uninstall|delete|remove|restore|recover|schedule|skip|exclude|phone|what(?: is|['’]s) chronicle (?:used )?for"),
    "hw-automatic-sleep": (r"sleep\w*|suspend\w*", r"display|blank|monitor|disk|hibernate|hibernation|lid|accounts?|process|service|tabs?|apps?|stop|prevent|off|disable|never|won.t|can.t"),
    "net-browse-share": (r"shar(?:e|ed|es)|samba|smb|network folder", r"let|give|publish|make available|tv|television|nfs|printer|screen|share my|stop sharing"),
    "net-share-one-folder": (r"samba|(?:shar(?:e|ed|ing)|access)\b.*\bfolders?|folders?\b.*\b(?:shar(?:e|ed|ing)|access)", r"tv|television|stream|nfs|screen|printer|photo sharing|password|internet connection|open|browse|into|connect|address|stop|disable|remove|access (?:a |the )?shared"),
    "net-tv-folder": (r"(?:tv|television)\b.*\b(?:folders?|shar\w*|videos?|movies?)|(?:folders?|shar\w*|videos?|movies?)\b.*\b(?:tv|television)", r"blank|detected|sound|resolution|remote control|record"),
    "net-hidden-wifi": (r"wi-?fi|wireless|hidden network", r"password reset|hotspot|printer|bluetooth|forget|connected|conected|show password|vpn"),
    "hw-why-is-there-no-sound": (r"silent|quiet|sound|hear|speakers?|audio", r"microphone|mic|nobody|alert|beep|mute my|pair|bluetooth|printer|fan|keyboard|startup"),
    "hw-my-microphone-isn-t-working": (r"mic|microphone|hear me", r"mute my|turn off|disable|what is|input device|permission"),
    "hw-how-do-i-change-my-audio-output-device": (r"speakers?|head(?:phones?|set)|sound|audio|output device", r"microphone|input|pair|alert|startup|beep|mute|record|volume|bluetooth|silent"),
    "hw-my-webcam-isn-t-working": (r"camera|webcam|video call|see me", r"photos?|import|files|pair|hear|microphone|audio|sound|disable my|turn off|screen|display|record"),
    "disp-my-second-monitor-isn-t-detected": (r"monitor|screen|display|tv|hdmi", r"brightness|battery|printer|webcam|phone|wifi|sound|usb stick|resolution|refresh rate|wallpaper"),
    "hw-scan-pages": (r"scanner|scans?\b.*\b(?:documents?|paper|sheet|receipt|pages?|pdf|image|photo)|(?:document|paper|sheet|receipt|page|pdf|image|photo)\b.*\bscan", r"virus|malware|qr|ports?|network scan|barcode|anti-?virus|fingerprint|security"),
    "net-print-queue": (r"print(?:er|ing)?\b.*\b(?:queue|jobs?|waiting|stuck)|(?:jobs?|documents?)\b.*\b(?:print|printer|printing)", r"delete|cancel|remove|pause|resume|clear|web|package|save|pdf"),
    "hw-import-pictures": (r"(?:phones?|cameras?|android|iphone)\b.*\b(?:photos?|pictures?|images?)|(?:photos?|pictures?|images?)\b.*\b(?:phones?|cameras?|android|iphone)|bring (?:over (?:pictures|photos)|(?:pictures|photos) over)", r"webcam|call|meeting|bluetooth|pair|permission|disabled|missing|not showing|won.t show|delete|erase|backup|cloud|email|browser|server|drive"),
    "hw-sound-input": (r"input", r"keyboard|language|layout|hdmi|screen|video|terminal|file|mouse|password|text"),
    # The existing USB guide covers how to eject. This one explains why and where.
    "hw-eject-drive": (r"(?:what|why|where)\b.*\beject\w*|eject\w* (?:button|icon|mean\w*)", r"dvd|cd|tray|phone|camera|disc|drive bay|card reader|printer"),
    "disk-mount-meaning": (r"(?:what|mean\w*|explain)\b.*\b(?:mount(?:ed|ing)?|unmount(?:ing)?|mountpoints?)|(?:mount(?:ed|ing)?|unmount(?:ing)?|mountpoints?)\b.*\bmean\w*", r"nfs|smb|share|nas|image|iso|automatically|boot|password|encrypted|terminal|command|which|where"),
    "files-hidden-items": (r"hidden|dot|dotfiles?", r"network|wi-?fi|wireless|password|photos app|email|extension|delete|remove|connect|browser"),
    "files-home-directory": (r"home|personal folder", r"network|wi-?fi|browser|homepage|home page|back ?ups?|backed up|size|space|move|delete|server"),
    "files-trash-meaning": (r"trash|deleted?|deleting", r"empty|clear|recover|restore|wipe|permanently|backup|email|browser|package|user|account|history|password|service|wifi|uninstall|accident\w*|yesterday|mistake|back"),
    "files-zip-meaning": (r"zip|zipping|compressed folder", r"password|encrypt|corrupt|error|unzip|extract|unpack|open|make|create|how|code|install"),
    "net-wifi-pages-wont-load": (r"wi-?fi|wireless", r"password|hidden|bluetooth|printer|vpn|hotspot|airplane|forget|slow|disconnected|disconnects"),
    "everyday-import-bookmarks": (r"bookmarks?|favou?rites|import(?=.*\b(?:chrome|edge|browser)\b)", r"delete|remove|toolbar|bar|add|make|create"),
    "everyday-sign-a-pdf": (r"sign(?=.*\b(?:pdfs?|documents?|forms?|contracts?|letters?)\b)|signature", r"verify|gpg|key|keys|package|signing|email|out"),
    "igos-assistant-mail": (r"e-?mails?|mails?|inbox", r"set\s?up|configure|server|address|thunderbird|write|draft|reply|password|spam|account|program|app|application"),
    "users-automatic-login": (
        rf"{_THE_ASKER}\b.*\b(?:auto(?:matic)?[ -]?(?:log|sign)[ -]?in|"
        r"(?:sign|log)[ -]?in (?:automatically|without (?:typing |entering |using )?(?:(?:a|my|the) )?password))|"
        rf"{_NO_MORE}\b.*\bpassword\b.*\b(?:at|when|on|every time) .*\b(?:start\w*|boot\w*|log ?in|turn it on)",
        # The steps are for the asker's own account; whether somebody else gets in has a text of its own.
        rf"sudo|ssh|remote|server|websites?|browser|firefox|email|screen|unlock|keyring|change|reset|why|{_NO_MORE} (?:the |my )?auto\w*|(?:log|sign)[ -]?in off|{_SOMEBODY_ELSE}"),
    "users-forgot-password": (
        r"(?:forg[eo]t\w*|lost|remember|recall|know)\b.*\bpasswords?|passwords?\b.*\b(?:forg[eo]t\w*|lost)|forgotten passwords?",
        r"wi-?fi|wireless|network|router|internet|browser|firefox|websites?|e-?mail|online|google|sudo|zip|pdf|encrypt\w*|luks|mok|enrol\w*|save|saved|manager|keyring|app"),
    "users-why-a-password": (
        r"why\b.*\b(?:passwords?|(?:log|sign)[ -]?in)",
        r"sudo|ssh|remote|server|websites?|browser|firefox|e-?mail|wi-?fi|keyring|apps?|install\w*|updates?|package|pkm|wrong|fail\w*|not work\w*|can'?t|cannot|won'?t|accept\w*|reject\w*|change|forgot\w*"),
    # "Turn off automatic login" and "turn off the password at startup" are opposite wishes.
    "users-automatic-login-off": (
        rf"{_NO_MORE}\b.*\bauto(?:matic(?:ally)?)?\b|auto(?:matic)?[ -]?(?:log|sign)[ -]?in\b.*\boff|"
        r"(?:make|get|have|want|force)\b.*\bask(?:s|ing)? (?:me )?for (?:a|my|the) password|(?:logs?|signs?) me in (?:automatically|without)",
        r"why|how can i (?:log|sign)|sudo|ssh|remote|server|websites?|browser|firefox|email|wi-?fi|keyring|save|saving|saved|install|updates?|screen lock|lock screen|unlock|wake|suspend"),
    "users-others-sign-in": (
        rf"(?=.*\b(?:log|sign)[ -]?in\b).*\b(?:{_SOMEBODY_ELSE})",
        r"sudo|ssh|remote(?:ly)?|server|websites?|browser|firefox|e-?mail|wi-?fi|router|shared?|screen|unlock|keyring|disable|stop|turn off|who"),
    "users-groups-password": (
        r"groups?|username|(?:chang(?:e|ing)|(?:re)?set(?:ting)?|update|replace)\b.*\bpasswords?|passwords? (?:change|reset)",
        r"root|wi-?fi|wireless|e-?mail|browser|generate|strong|router|network|website|saved|"
        r"without\b.*\bpasswords?|reset (?:a |the )?password(?=[?.! ]*$)"),
    "user-how-do-i-change-the-root-password": (r"root\b.*\bpassword|password\b.*\broot", r"ssh|wi-?fi|browser|e-?mail"),
    "users-admin-account": (r"(?:admin(?:istrator)?s?|standard)\b.*\b(?:account|user|login|settings)|(?:users?|accounts?|login)\b.*\badmin(?:istrator)?", r"reset|delete|forgot|remove|install|passwordless"),
    "terminal-sudo-no-update": (r"sudo\b.*(?:--no-update|no-update| (?-i:-N))|no-update\b.*\bsudo", r"install|pkm|upgrade"),
    "pkm-install-firefox": (r"(?:instal\w*|get)\b.*\bfirefox|firefox\b.*\binstall\w*", r"add-?ons?|extensions?|without|remove|uninstall|update|upgrade|version|profile|default|already|plugins?|plugin|script"),
    "pkm-refresh-index": (r"(?:sync|refresh|updating)\b.*\b(?:index|list|install\w*|programs?)|pkm sync|(?:package|software) (?:index|list)", r"browser|firefox|contacts?|music|mirror|disable|fail\w*|error|automatic\w*|^\W*(?:sudo )?pkm \w+\W*$"),
    "pkm-waiting-updates": (r"updates?\b.*\b(?:waiting|pending|available)|(?:waiting|pending|available)\b.*\bupdates?", r"firmware|automati\w*|reboot|browser|security|error|check|failure"),
    "pkm-cache-keep": (r"(?:cache\w*|downloads?)\b.*\b(?:keep|two|2)|keep\b.*\b(?:downloads?|cache\w*)", r"browser|firefox|chrome|thunderbird|password|history|cookies|rollback"),
    "pkm-package-size": (r"(?:packages?|programs?|apps?)\b.*\b(?:space|size|room|disk)|(?:space|size|room|disk)\b.*\b(?:packages?|programs?|apps?)", r"free up|uninstall|largest|delete|cache|memory|ram"),
    "pkm-update-then-clean": (r"(?:updates?|upgrades?)\b.*\bcache", r"firefox|browser|cookies|without|keep|rollback|disable"),
    "pkm-removal-options": (r"(?:pkm|package\w*)\b.*\b(?:avoid|remov\w*|autoremove)|(?:avoid|before)\b.*\b(?:uninstall\w*|remov\w*|pkm)", r"file|folder|kernel|user|account|cache|version"),
    "everyday-set-up-email": (r"(?:set\s?up|add|configure|manually|detect|find)\b.*\b(?:e-?mail|mail|inbox|provider|thunderbird)|(?:mail|e-?mail|thunderbird|provider)\b.*\b(?:account|manually|detected|detect|setup|settings)", r"vpn|network provider|internet provider|wifi|router|delete|remove|write|compose|draft"),
    "everyday-mail-servers": (r"imap|pop3?|smtp|(?:mail|e-?mail|thunderbird)\b.*\b(?:server|incoming|outgoing)|(?:server|incoming|outgoing)\b.*\b(?:mail|e-?mail|thunderbird)", r"firewall|ssh|spam|hosting|self-host|web server|port forwarding|server room"),
    "everyday-reopen-tab": (r"tabs?\b.*\b(?:closed|clos(?:e|ing)|lost)|(?:closed|reopen|closing|recover|lost|undo|bring back)\b.*\btabs?", r"terminal|spreadsheet|indent|key|private|deleted?|clear|music|guitar"),
    "desktop-compose-accents": (r"accents?|compose key|accented", r"colou?rs?|background|speech|voice|music|change language|email"),
    "switch-steam-proton": (r"proton|windows games?|games?\b.*\bwindows|steam play", r"mail|vpn|remove|uninstall|update|password|steam account"),
    "igos-welcomer-purpose": (r"welcomer|welcome (?:screen|app|window)|first (?:login|boot) setup", r"browser|mail|firefox|message|email|picture|wallpaper|login screen"),
    "igos-chronicle-purpose": (r"chronicle", r"how (?:do|can) i (?:recover|restore|choose|set|delete)|schedule|password|frequency|deleted|accident|roll back|install"),
    "igos-help-getting-started": (r"first day|day one|help\b.*\b(?:set up|get started|after installation)|set up\b.*\bright away|ask you after installation", r"python|script|letter|speech|job|school|new user account|password"),
    "svc-remote-login-setup": (r"remote (?:login|access)|ssh (?:server|access)|log in\b.*\bssh", r"disable|off|firewall|tunnel|forward|wrong|refused|connect to|other server|desktop sharing"),
    "igos-firewall-purpose": (r"firewall", r"router|status|turned|running|check|active|enable|disable|port|off|turn on|ssh|vpn|now|right now|protecting|currently"),
    "user-how-do-i-change-my-login-shell": (r"shell", r"what (?:is|was) the default|which (?:login )?shell (?:is|does)"),
    "igos-build-method": (r"linux from scratch|lfs|(?:built|compiled) from source", r"git|game|browser|driver|firefox|pkm|app|kernel|python|video"),
    "igos-release-cycle": (r"rolling|releases?|updates? (?:come out|published)|(?:distro|distribution|intergenos) stable|(?:often|frequently).*updates?", r"firefox|chrome|python|game|firmware|app|browser|phone|fedora|arch|ubuntu|debian|install|failed|available"),
    "pkm-overview": (r"pkm|packages?|package (?:manager|management)", r"browser|firefox|email|mail|phone|debian|photo|offline|telemetry|dependencies|signatures?|downloads?|downgrade|rollback|speed|fast|who|made|authors?|compil\w*|from source"),
    "igos-open-source": (r"open source|source code|free software|licen[cs]e", r"firefox|windows|game|driver|video|music|image|photo|library|my code"),
    "igos-bug-report": (r"bugs?|submit an issue|report a problem", r"security|private|vulnerabilit\w*|firefox|thunderbird|browser|game|crash report|write"),
    "pkm-how-do-i-install-a-deb-file": (r"debs?|debian packages?|apt", r"history|ubuntu|debian system|repository|sources?"),
    "disk-how-big-is-this-folder": (r"folders?|director(?:y|ies)|du", r"\bmost\b.*\broom"),
    "net-wifi-pages-wont-load": (r"internet|online|(?:web)?sites?|(?:web)?pages?|load(?:s|ing)?|works?|working|browse|browsing", r"is (?:my|the|there) (?:a )?wi-?fi (?:connected|on|up)"),
    "pkm-why-administrator-rights": (r"why|root|sudo|passwords?|admin|administrators?|permissions?|rights|privileges?|authori[sz]ation", r"install \w+$"),
    "pkm-what-s-the-difference-between-snap-flatpak-and-a": (r"snap|snapd|flatpaks?|snaps", r"picture|photo|window|screen|screenshot|sound|camera|snap to|layout"),
    "igos-init-system": (r"init|systemd|service manager|starts the system services", r"restart|stop|disable|failed|timer|script|enable|start a|logs?|slow"),
    "igos-desktop-session": (r"desktop environment|gnome|wayland|x11|kde|desktop does intergenos use", r"switch|chang\w*|install|remove|themes?|wallpaper|version|crash\w*|extensions?|shortcut|screenshots?|remote|running now"),
    "igos-filesystem": (r"filesystems?|file system|ext4|root formatted|btrfs", r"snapshots?|external|usb|stick|memory card|my drive|on my|windows|repair|mount|convert|backup|what(?:'s| is) an? file ?system"),
    "igos-requirements": (r"requirements?|old(?:er)? (?:laptops?|pc|computer)|(?:ram|memory|cpu|disk space)\b.*\b(?:need\w*|install\w*)|hardware.*require\w*", r"games?|apps?|program|browser|steam|server|windows|firefox|video|models?|assistant|free|left|available|currently|usage|build"),
    "igos-processors": (r"arm(?:64)?|aarch64|raspberry pi|processors?.*support\w*|32[ -]?bit", r"where|monitor|chair|left|right|pain|emulat\w*|program|app|driver|windows|phone|how many|usage|games?|software|steam|wine|librar(?:y|ies)"),
    "igos-help-channels": (r"forum|intergenos help|help (?:with intergenos|for this distro)|get help(?=[?!. ]*$)|manual.*(?:distro|intergenos)", r"medical|crisis|hurt|emergency|health|legal|firefox|game|windows|account"),
    "igos-contribute": (r"contribute|submit a (?:change|patch)|send a patch|get involved|help the project", r"donate|money|rent|pension|group|school|python|firefox|security|kernel|install|download"),
    "igos-comparison": (r"(?:instead of|different from|apart from|over|compare (?:with|to)) (?:ubuntu|fedora|arch(?: linux)?)", r"based|dual boot|install|remove|files?|history|download|upgrade"),
    "igos-server": (r"server (?:edition|version|image)|edition for servers", r"web|database|game|mail|ssh|minecraft|sql|windows|ubuntu|print|media"),
    "igos-shell": (r"shell|bash", r"script|change|switch|install|remove|my shell|am i|using now|currently|gnome|zsh|fish|windows|command|write"),
    "igos-applications": (r"preinstalled|(?:apps?|software|applications?|browser|firefox)\b.*\b(?:come|comes|ship\w*|included)|comes? with (?:firefox|this distro)|default web browser", r"change|set|switch|make|updates?|uninstall|remove|installing|my phone|windows|game|cookies|extensions?|addons?|office|plugins?|download"),
    "igos-office": (r"office|word processor|libreoffice|use this for work", r"install|remove|uninstall|update|microsoft|windows|365|opening|crash\w*|pdf|spreadsheet|document|printer|email|address|hours|home office"),
    "igos-games": (r"games?|gaming|steam", r"install|remove|windows|proton|steam deck|account|password|requirements?|performance|update|controller|crash\w*|write|develop|make"),
    "igos-live-session": (r"live (?:mode|desktop|session|version|image|usb)|try .*(?:install\w*|intergenos)|from (?:a |the )?usb", r"create|make|burn|write|copy|stream|windows|ubuntu|record|video|camera|tv|music|radio|games?"),
    "igos-live-usb": (r"(?:inter\s?gen\s?os|live|installer)\b.*\busb|usb\b.*\b(?:inter\s?gen\s?os|live|installer)", r"photos?|music|files?|backup|recover|erase|format|windows installer|ubuntu|fedora|debian"),
    "igos-windows": (r"dual[ -]?boot|back to windows|back into windows|boot windows|keep windows|alongside windows|beside windows", r"app|games?|files?|copy|share|windows key|usb stick"),
    "igos-languages": (r"languages?|locale", r"programming|code|python|speak|understand|translate|browser|change|switch|add|spell|voice|assistant|model|learn"),
    "igos-storage-array": (r"raid(?:[0156]|10)?", r"repair|recover|rebuild|broken|degraded|game|party|boss|police"),
    "igos-restore": (r"btrfs snapshots?|system restore|restore points?|system snapshots?|snapshot.*system|system.*snapshot", r"deleted|remove|file|document|photo|virtual machine|windows|browser|camera|take a picture"),
    "igos-assistant-models": (r"ai models?|(?:different|local|another|intergen) model|gpu|graphics card", r"phone|update|driver|disk|size on disk|space|game|render|training|laptop model|printer|car|phone|buy|temperature|monitor|usage|how much|which gpu"),
    "igos-model-space": (r"(?:space|storage|big|large)\b.*\b(?:intergen|assistant|ai models?|local model)|(?:intergen|assistant|ai model).*(?:space|storage|download)", r"ram|video memory|gpu|free up|remove|delete|cache|which|what else"),
    "igos-assistant-abilities": (r"(?:assistant|intergen|the ai)\b.*\b(?:do|help|damage|break|change)", r"install|remove|disable|enable|start|stop|model|disk|privacy|search|internet|mail|offline|history|send|password|camera"),
    "pkm-catalog": (r"aur|arch user repository|how (?:many|big|large).*\b(?:repo\w*|packages?)", r"git|installed|disk|size on disk|memory|hold|cache|files"),
    "pkm-appimage": (r"appimages?", r"error|crash\w*|uninstall|remove|delete|permission|failed|won.t"),
    "pkm-binaries": (r"compile|compiled|build.*source|binaries|prebuilt", r"kernel|script|python|rust|code|error|compiler|driver|failed|how do i compile|how to compile"),
    "pkm-graphical": (r"gui|graphical|front[ -]?end", r"firefox|browser|firmware|driver|kernel|python|terminal emulator|database|ssh|text editor|server"),
    "pkm-privacy": (r"(?:pkm|package manager)\b.*\b(?:telemetry|usage|phone home|analytics|track|mirror|data)", r"browser|assistant|firefox|install|disable|turn off|remove"),
    "pkm-index-trust": (r"(?:index|pkm|packages?)\b.*\b(?:sign\w*|verif\w*|safe)|safe.*pkm|trust.*pkm", r"email|pdf|file|message|iso|secure boot|document|my key|installed|broken|error|failed|website|appimage|^\W*(?:sudo )?pkm \w+\W*$"),
    "pkm-old-versions": (r"downgrad\w*|(?:keep|save)\b.*\b(?:copy|copies|versions?)", r"remove|delete|clean|settings|version of pkm|which version|installed version"),
    "pkm-speed": (r"(?:pkm|package manager)\b.*\b(?:fast|quick)|(?:fast|quick\w*|how long).*(?:pkm|package download\w*)", r"boot|startup|game|browser|slow|stuck|failed|battery|support|video"),
    "pkm-dependencies": (r"dependenc\w*|required packages", r"remove|removal|orphan|broken|failed|list|show|which|why|missing|error"),
    "pkm-cleanup": (r"(?:pkm|package manager)\b.*\b(?:clean\w*|remove|delete|clear)", r"browser|firefox|cookies|history|keep|two|rollback|why|uninstall|hold"),
    "pkm-authorship": (r"(?:who|made|where|wrote)\b.*\b(?:pkm|package manager)|pkm made by", r"install|upgrade|remove|using|version|default"),
    "pkm-offline": (r"(?:pkm|package\w*)\b.*\b(?:offline|network|internet)|offline.*pkm", r"browser|firefox|video|music|mail|assistant|wifi|wi-fi|bluetooth|printer|web"),
    "pkm-graphics": (r"graphics drivers?|video drivers?|mesa|gpu driver", r"printer|windows|audio|rollback|remove|downgrade|failure|failed|broken|install"),
    "users-is-my-password-strong": (r"passwords?|passphrases?", r"generate|for\s+me|change|reset|forgot"),
    "desktop-open-a-program": (r"programs?|apps?|applications?|software|calculator|terminal|start\s+menu", r"install|add|remove|uninstall|delete|update|close|stop|kill|quit|end|automatic(?:ally)?|start-?up|boot|log\s?in|windows|exe|android|sudo|root|admin(?:istrator)?|permission|frozen|not\s+responding|crash\w*|firewall|internet|network|dock|default|files?|pdfs?|command|shortcut|key|use|write|make"),
    "desktop-window-size": (r"windows?", r"frozen|froze|stuck|hangs?|responding|programs?|exe|licen[cs]e|10|11|install|share|record|screenshot|transparent|side|two|both"),
    "desktop-profile-picture": (r"profile|account|users?|avatar|log\s?in|my\s+(?:own\s+)?(?:picture|photo|face)", r"background|wallpaper|print|scan"),
    "hw-my-bluetooth-isn-t-working": (r"bluetooth|pair\w*", r"how\s+do\s+i\s+(?:connect|pair|turn)"),
    "hw-how-do-i-connect-my-bluetooth-headphones": (r"bluetooth|wireless|pair\w*|connect\w*|airpods|earbuds|hook\s+up", r"mouse|keyboard|printer|monitor|wi-?\s?fi|internet|network|server|vpn|tv"),
    "disp-how-do-i-record-my-screen": (r"record\w*|screencast|capture", r"sound|voice|audio|picture"),
    "media-how-do-i-change-the-theme": (r"themes?|icons?|cursor|looks?|customi[sz]e|appearance", r"dock|size|bigger|smaller|like"),
    "media-how-do-i-change-my-wallpaper": (r"wallpapers?|backgrounds?|pictures?|photos?|images?", r"processes|program|noise|profile|account|user|avatar|log\s?in|logo|boot|icon|print|scan|import|phone|camera|open|view|delete|edit|music"),
    "trbl-my-system-froze-how-do-i-force-quit": (r"fro[sz]en?|lock(?:s|ed)\s+up|hangs?|hung|freez\w+|stuck", r"program|app|application|window|update"),
    "desktop-switch-windows": (r"windows?|programs?|apps?|(?:show|see|get\s+to)\s+(?:me\s+)?(?:the|my)\s+desktop", r"install|exe|record|screenshot|background|wallpaper|icons?|picture|side|two"),
    "pkm-do-i-need-to-reboot-after-updating": (r"updat\w*|upgrad\w*", r"how"),
    "file-how-do-i-edit-a-file-in-the-terminal": (r"nano|vim?|editor|terminal|command\s+line|edit", r"sudoers|fstab|grub|hosts|lines?|config\w*|pdfs?|photos?|pictures?|videos?"),
    "desktop-language": (r"languages?|german|french|spanish|italian|portuguese|dutch|polish|russian|chinese|japanese|korean|english", r"keyboard|type|typing|write|layout|programming|coding|models?|translat\w+|learn|speak|python"),
    "desktop-print": (r"print(?:s|ed|ing)?|save.*\bpdf", r"printers?|screen|stuck|cancel|job|3d"),
    "desktop-mute-microphone": (r"microphone|mic|mute", r"test|working|work|broken|always|listening|listens?|(?:using|uses) (?:my|the) mic(?:rophone)?|being used"),
    "desktop-is-anything-listening": (
        r"(?:microphone|mic)\b.*\b(?:always|used|listen(?:s|ing)?|record(?:s|ing)?|hears?)|(?:using|uses|listen(?:s|ing)?|record(?:s|ing)?|hears?)\b.*\b(?:microphone|mic)"
        r"|(?:computer|laptop|machine|pc|system|anyone|anybody|someone|somebody|anything|something) (?:\w+ )?(?:hears?|listen(?:s|ing)?)(?: to)?(?: me| us| in)?",
        r"music|radio|song|podcast|spotify|test|working|works?|broken|quiet|loud|zoom|teams|discord|call|meeting|how do i record|headset|headphones|"
        r"can'?t|cannot|doesn'?t|won'?t|nobody|why"),
    "net-internet-not-working": (r"internet|online|web\s?sites?|network", r"terminal|speed|slow|share|block"),
    "files-open": (r"files?|folders?|pdfs?|pictures?|photos?|images?|documents?|docx?|downloaded", r"terminal|vim|nano|editor|zip|7z|deb|exe|iso|share|encrypt|password|delete|root|sudo|edit|create|new|make|usb|stick"),
    "disk-make-a-bootable-usb-stick": (r"iso|bootable|installation\s+(?:stick|usb|medium|media)|on\s+a\s+(?:usb|stick|flash)", r"encrypt|password|files?|photos?|backup|format"),
    "svc-how-do-i-kill-a-frozen-program": (r"fro[sz]en?|freez\w+|stuck|hangs?|hung|crash\w*|unresponsive|respond\w*|won't\s+close|stop|kill|end|quit", r"windows|internet|boot|start-?up"),
    "media-how-do-i-set-a-custom-keyboard-shortcut": (r"shortcuts?|hot\s?keys?|key\s+combinations?|assign|(?:re)?bind", r"link|folder|assistant|intergen|terminal"),
    "media-how-do-i-change-the-keyboard-layout": (r"keyboards?|keys|layout", r"shortcuts?|bluetooth|wireless"),
    "media-how-do-i-change-the-default-application-for-pdfs": (r"default|different|another|other|change|instead|which\s+program|what\s+opens", r"browser|edit"),
    "hw-how-do-i-pair-a-bluetooth-mouse": (r"bluetooth|wireless|pair", r"headphones?|headset|speakers?|phone"),
    "user-what-is-sudo": (r"sudo", r"this(?! computer)|that|it|these|group|docker|password|remove|(?<!when i )install"),
    "user-how-do-i-run-a-command-as-admin": (r"admin(?:istrator)?|root|sudo|elevated|privileges?", r"password|group|user"),
    "net-wifi-connect": (r"wi-?\s?fi|wireless|wlan|internet|online|networks?", r"hidden|vpn|bluetooth|keyboard|mouse|printer|display|monitor"),
    "net-why-won-t-my-wifi-connect": (r"wi-?\s?fi|wireless|wlan|network", r"hidden|list|terminal"),
    "file-how-do-i-create-a-symlink": (r"sym\w*|link|shortcut\s+to", r"download|web|share"),
    "igos-assistant-open": (r"assistant|inter\s?gen(?!\s?os)|the\s+ai|(?:open|start|launch|find|reach|to|with|bring|get)\s+you(?:\s+(?:back|up|from|again))?(?!\s+(?:to|help|do|run|make|tell|show)\b)",
                            r"settings?|models?|offline|off|disable|uninstall|remove|stop|install|update|files?|folders?|documents?|search|trust|privacy|private|history|memory|remember|logs?|code|who|why"),
    "trbl-my-computer-is-running-really-slow":
        (r"computers?|pc|laptop|notebook|machine|system|desktop|everything|inter\s?gen\s?os", r"internet|network|wi-?fi"),
    "svc-which-programs-start-by-themselves": (_BY_ITSELF, r"services?|daemons?|units?"),
    "svc-how-do-i-make-a-program-start-automatically-when": (_BY_ITSELF, r"services?|daemons?|units?"),
    "igos-antivirus": (r"(?:anti-?)?virus(?:es)?|malware|spyware|trojans?|infected", r"write"),
    "igos-based-on": (_THIS_SYSTEM + r"|this (?:debian|arch|ubuntu)", r"instead|why|better|than|app|game|browser|package|website|are you|who|init|file ?system|shell|uses?"),
    "igos-who-makes-it": (_THIS_SYSTEM, r"instead|why"),
    "igos-is-it-safe": (_THIS_SYSTEM, r"instead|why"),
}.items()}
# WHAT AN APP OF THE DESKTOP DOES AND THE ASSISTANT DOES NOT: a timer, an alarm,
# a reminder, an entry in the calendar. One model promised to remind the person,
# another tried a command, "start a 5 minute timer" was asked which service it
# meant. It has to be THE THING ASKED FOR: behind it stand a time, a person or a
# purpose and never another thing ("a meeting agenda", "an alarm to waybar", "a
# timer in python"), and before it no file and no code. What a word leaves open
# goes on as before: a file that is not made costs more than this text missed. A
# timer of the system ("start the backup timer") is none of these, and a request
# with another beside it is split first.
_LEAD = (r"(?:(?:please|hey|hi|ok|okay|just|(?:can|could|would|will)\s+you|i\s+(?:want|need)\s+you\s+to|i'd\s+like\s+you\s+to)[\s,]+)*")
_REST = r"(?:[^.?!]|\.(?=\S))"
_NUMBER = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
_SPAN = (rf"(?:(?:\d+(?:[.,]\d+)?|an?|{_NUMBER}|fifteen|twenty|thirty|forty[ -]?five|sixty|ninety|half\s+an|a\s+(?:few|couple\s+of))"
         r"[\s-]*(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?|months?)(?:\s+and\s+a\s+(?:half|quarter)|\s+from\s+now)?)")
_CLOCK = (rf"(?:(?:\d{{1,2}}(?:[:.]\d{{2}})?|{_NUMBER}(?:\s+(?:fifteen|thirty|forty[ -]?five))?|(?:half|quarter)\s+(?:past|to)\s+(?:\d+|{_NUMBER}))"
          r"(?:\s*(?:[ap]\.?m\b\.?|o'?clock))?|noon|midday|midnight)")
_DAY = (r"(?:(?:later\s+)?today|later|tonight|tomorrow|(?:(?:this|next|every|each|the)\s+)?(?:(?:mon|tues|wednes|thurs|fri|satur|sun)days?|weekdays?|weekend"
        r"|morning|afternoon|evening|night)|(?:this|next|every|each)\s+(?:hour|day|week|month|year)"
        r"|(?:the\s+)?\d{1,2}(?:st|nd|rd|th)(?:\s+of\s+[a-z]+)?"
        r"|(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2}(?:st|nd|rd|th)?)")
_WHEN = (rf"(?:[\s,]+(?:(?:for|of|at|in|on|by|from|to|until|after|before|and)\s+)?(?:(?:about|around|exactly)\s+)?"
         rf"(?:every\s+)?(?:{_SPAN}|{_DAY}|{_CLOCK})(?![\w:]))+")
_KINDLY = r"(?:[\s,]+(?:now|please|right\s+now|for\s+me|thanks|thank\s+you))*\s*[.?!]*"
_MAKES = r"(?:set|start|create|make|add|give|put|schedule)(?:\s+(?:up|me|us))?\s+(?:(?:an?|another|my|some)\s+)?"
_FOR_IT = rf"(?:\s+(?:(?:for|called|named)|to\s+(?:wake|remind)\s+(?:me|us))\b{_REST}+)"
_A_FILE_OR_CODE = (r"(?:files?|folders?|director(?:y|ies)|documents?|docs?|notes?|notebooks?|scripts?|lines?|code|programs?|functions?|class(?:es)?"
                   r"|commands?|pages?|templates?|tables?|lists?|spreadsheets?|config(?:s|uration)?|accounts?)")
_NAMES_A_FILE_OR_CODE = re.compile(rf"\b{_A_FILE_OR_CODE}\b|[\w-]{{2,}}\.[a-z]\w{{0,4}}\b|(?:^|\s)[~/.][\w/.]", re.IGNORECASE)
_SETS_A_TIMER = re.compile(
    rf"{_LEAD}(?:remind\s+(?:me|us)(?:\s+(?:to|about|that)\s+{_REST}+|(?:\s+again)?{_WHEN}(?:\s+(?:to|about|that|of|for)\s+{_REST}+)?)"
    rf"|wake\s+(?:me|us)(?:\s+up)?(?:{_WHEN}{_FOR_IT}?)?"
    rf"|{_MAKES}(?:(?:kitchen|egg|countdown)\s+)?(?:timers?|countdowns?|stopwatch|alarms?)(?:{_WHEN}{_FOR_IT}?)?"
    rf"|{_MAKES}(?:{_SPAN}|{_CLOCK})\s+(?:(?:kitchen|egg|countdown)\s+)?(?:timer|countdown|alarm|reminder)(?:{_WHEN})?{_FOR_IT}?"
    rf"|{_MAKES}(?:new\s+)?reminders?(?:{_WHEN})?(?:\s+(?:about|that|for)\s+{_REST}+"
    # "a reminder to buy milk", and not "a reminder to my list", "to waybar", "to notes.txt".
    rf"|\s+to\s+(?!(?:the|an?|my|our|your|this|that|these|those)\b|\S*[./~]\S|(?:\S+\s+)?{_A_FILE_OR_CODE}\b)\S+\s+{_REST}+)?)"
    rf"{_KINDLY}", re.IGNORECASE)
_ADDS_TO_THE_CALENDAR = re.compile(
    rf"{_LEAD}(?:(?:add|put|enter|write|save)\s+{_REST}+\s+(?:to|on|in|into)\s+(?:my|the|our)\s+calendar(?:\s+app(?:lication)?)?"
    rf"(?:{_WHEN})?(?:\s+(?:for|with|about|called|named|at)\s+{_REST}+)?"
    r"|(?:schedule|book|plan|set\s+up|create|make|add)\s+(?:me\s+)?(?:an?|another|my|the)\s+"
    r"(?:(?!(?:for|of|about|named|called|in|to|with|from|on|at|the|and|or|that|which)\b)[\w'-]+\s+){0,2}"
    rf"(?:meeting|appointment|calendar\s+(?:entry|event))(?:{_WHEN})?(?:\s+(?:with|for|about|called|named|at)\s+{_REST}+"
    rf"|\s+to\s+(?:discuss|talk|review|go\s+over)\b{_REST}+)?){_KINDLY}", re.IGNORECASE)
_AND_ANOTHER = re.compile(
    r"(?:,|;|\band\b|\bthen\b)\s*(?:then\s+|also\s+)?(?:tell|show|look|check|open|what|what's|how|who|where|when|why|is|are|do|does|can"
    r"|could|give|list|find|turn|set|start|stop|install|update|remind|play|search|explain)\b", re.IGNORECASE)
_WITHOUT_ITS_APP = {
    "igos-timer": ("I can't set a timer, an alarm or a reminder, so none is set and nothing will remind you. The app that does it, "
                   "**Clocks**, isn't installed here: say \"install gnome-clocks\", and I ask you before anything is installed."),
    "igos-calendar-entry": ("I can't write to a calendar, so nothing is added. The app that does it, **Calendar**, isn't installed here: "
                            "say \"install gnome-calendar\", and I ask you before anything is installed."),
}
# THREE THINGS MORE, each named whole. The first two read as questions on this
# machine's state, which the text answers and no reading does; the third names a
# program that no text knows ("stop discord from starting automatically").
_WIFI = r"(?:(?:my|the|our|this|that)\s+)?(?:(?:home|current|saved|own)\s+)?(?:wi-?\s?fi|wireless|wlan)(?:'s|\s+network(?:'s)?)?"
_A_PASSWORD = r"(?:password|passphrase|passcode|key)"
_ASKS_THE_WIFI_PASSWORD = re.compile(
    rf"{_LEAD}(?:what(?:'s|s|\s+is|\s+was)|where(?:'s|\s+is|\s+(?:do|can)\s+i\s+(?:find|see))|show(?:\s+me)?|tell\s+me|give\s+me|find|get|see|look\s+up"
    rf"|i\s+(?:forgot|lost|need|don't\s+(?:know|remember)))\s+(?:{_WIFI}\s+{_A_PASSWORD}|(?:the\s+)?{_A_PASSWORD}\s+(?:of|for|to)\s+{_WIFI}){_KINDLY}",
    re.IGNORECASE)
_ASKS_FOR_A_VIRUS = re.compile(
    rf"{_LEAD}(?:(?:(?:do|does|could|might)\s+(?:i|we|{_COMPUTER})\s+have|have\s+i\s+got|has\s+{_COMPUTER}\s+got|is\s+there|are\s+there)\s+"
    rf"(?:(?:an?|any|some)\s+)?(?:computer\s+)?(?:virus(?:es)?|malware|spyware|trojans?)(?:\s+(?:on|in)\s+{_COMPUTER})?"
    rf"|is\s+{_COMPUTER}\s+infected(?:\s+(?:with|by)\s+(?:an?\s+)?(?:virus(?:es)?|malware))?){_KINDLY}", re.IGNORECASE)
_KEEPS_IT_FROM_STARTING = re.compile(
    rf"(?:how\s+(?:do|can|could|would)\s+(?:i|we)\s+|how\s+to\s+|{_LEAD})(?:stop|prevent|keep)\s+"
    rf"(?!(?:{_COMPUTER}|you|yourself|it|that|this|them)\b)(?!{_REST}*\b(?:services?|daemons?|units?)\b){_REST}+?\s+(?:from\s+)?"
    r"(?:(?:auto-?)?(?:start|launch)(?:ing)?(?:\s+up)?(?:\s+(?:automatically|by\s+itself|on\s+its\s+own|whenever|(?:at|on|with|when|after|every)\b[^.?!]*))"
    r"|(?:open|load|run|com)(?:n?ing|ing)?(?:\s+up)?\s+(?:at|on|when|after)\s+(?:the\s+)?(?:boot|start-?up|login|i\s+(?:log\s+in|start|boot|turn\s+on))\b[^.?!]*)"
    rf"{_KINDLY}", re.IGNORECASE)
# A question that only points at its thing ("how do I turn it off") asks about
# what was spoken of before, and not about the computer's power.
_ONLY_POINTS = re.compile(r"\b(?:it|that|this|them|these|those)\b(?!\s+(?:computer|pc|machine|laptop|system)\b)", re.IGNORECASE)


# The release policy has no observation of the local version. Constrain the
# whole question so "this version of Python" and device support stay separate.
_RELEASE = (r"(?:inter\s?gen\s?os|(?:my|this|the|our) (?:current |installed )?"
            r"(?:inter\s?gen\s?os )?(?:version|release|system|os))")
_END = r"(?:reach (?:its |the )?end[ -]of[ -]life|go eol|stop (?:getting|receiving) (?:security )?updates)"
_SUPPORT = re.compile(
    rf"(?:how long (?:is {_RELEASE}|will {_RELEASE} be) (?:still )?supported"
    rf"(?:,? and when (?:does|will) it {_END})?"
    rf"|when (?:does|will) {_RELEASE} {_END}"
    rf"|when (?:does|will) support for {_RELEASE} end"
    rf"|is {_RELEASE} (?:still )?supported"
    rf"|how long (?:does|will) {_RELEASE} (?:get|receive) (?:security )?updates"
    rf"|how long will (?:i|we) (?:get|receive) (?:security )?updates for {_RELEASE}"
    rf"|what(?:'s| is) the support (?:period|window|policy) for {_RELEASE}"
    rf"|when is {_RELEASE}'s (?:eol|end[ -]of[ -]life)"
    r"|what(?:'s| is) the inter\s?gen\s?os support policy"
    r"|does inter\s?gen\s?os (?:have|offer) (?:lts|long[ -]term support) releases"
    r"|do older (?:inter\s?gen\s?os )?releases (?:get|receive) security (?:fixes|updates))",
    re.IGNORECASE)


def asks_release_support(text: str) -> bool:
    """Duration of release support, including the duration of security updates."""
    return bool(_SUPPORT.fullmatch(" ".join(text.replace("’", "'").split()).rstrip("?.!")))


_INSTALL = r"(?:a |my |the |this )?(?:(?:new|fresh|brand[ -]new|clean) )?(?:inter\s?gen\s?os )?install(?:ation)?"
_HOW = r"how (?:(?:do|can|should) (?:i|we)|to)"
_SOURCES = re.compile(
    rf"{_HOW} (?:set up|configure) (?:my |the )?(?:pkm|package(?: manager)?) "
    rf"(?:sources|repositories|repos)(?: (?:after|on|following) {_INSTALL})?", re.IGNORECASE)
_INSTALLED = re.compile(
    rf"{_HOW} (?:check|verify|make sure) (?:that )?(?:everything|the system|all packages|inter\s?gen\s?os)"
    r"(?: was| were)? installed (?:correctly|properly|successfully)", re.IGNORECASE)
_CHECKLIST = re.compile(
    rf"(?:what(?:'s| is) the (?:recommended )?first[ -]boot checklist"
    r"|what (?:should|do) (?:i|we) do (?:first )?after installing "
    r"(?:(?:the|this|my) )?(?:inter\s?gen\s?os|(?:operating )?system|os)"
    r"|what are the first steps after (?:the )?installation"
    r"|i (?:just )?installed inter\s?gen\s?os[,!.]? what (?:now|next)"
    rf"|(?:first steps|what (?:now|next)) after {_INSTALL}"
    rf"|what(?:'s| is) the first thing (?:i|we) should (?:set up|do) on {_INSTALL}"
    rf"|what (?:should|do) (?:i|we) (?:do|set up)(?: first)? (?:on|after) {_INSTALL}"
    rf"|(?:{_HOW}|what are the steps to) (?:finish setting up(?: and locking down)?|secure|lock down) {_INSTALL})",
    re.IGNORECASE)


# A first login is a circumstance. Ask for a starting point as well,
# and match the entire turn so the name of an application stays with it.
_DESKTOP = r"(?:inter\s?gen\s?os|(?:my|this|the|our) (?:new )?(?:computer|machine|pc|laptop|(?:operating )?system|os|desktop))"
_NEW_ONE = r"a (?:new|fresh|clean) (?:computer|machine|pc|laptop|system|install(?:ation)?)"
_FIRST_TIME = (
    rf"(?:(?:i'm |i am )?new (?:here|to (?:this|{_DESKTOP}))"
    rf"|(?:i(?:'ve| have)? )?(?:just )?(?:installed|finished installing)(?: {_DESKTOP})?"
    rf"|(?:(?:this is|it's|it is) )?(?:my |our |the )?first (?:login|boot|time)"
    rf"(?: here| (?:on|using|with) {_DESKTOP})?)")
_BEGIN = (r"(?:what (?:now|next)|what(?:'s| is) next|what (?:do|should|can) (?:i|we) do(?: first| now| next)?"
          r"|(?:how|where) (?:do|can|should) (?:i|we) (?:start|begin|get started))")
_FIRST_DAY = re.compile(
    rf"(?:{_FIRST_TIME}[,!.:? -]+{_BEGIN}"
    rf"|{_BEGIN} (?:after installing(?: {_DESKTOP})?|(?:on|after) (?:my |the )?first (?:login|boot))"
    rf"|what (?:do|should|can) (?:i|we) do first (?:on|with) (?:{_DESKTOP}|{_NEW_ONE})"
    rf"|what (?:do|should|must) (?:i|we) (?:need to |have to )?(?:do|set up|configure|change|check)(?: first)? before (?:i|we) (?:can |start )?(?:to )?(?:use|using) (?:this|it|{_DESKTOP})"
    r"(?: (?:daily|every day|for real|for work|as my (?:main|daily) (?:computer|machine|system|driver)))?"
    rf"|what (?:do|should|must) (?:i|we) (?:need to |have to )?(?:set up|configure) first(?: (?:on|with) (?:{_DESKTOP}|{_NEW_ONE}))?"
    rf"|(?:is there anything|do (?:i|we) have) (?:to|(?:that )?(?:i|we) (?:should|need to|have to|must)) (?:set up|configure) first(?: (?:on|with) {_DESKTOP})?"
    rf"|what(?:'s| is| are) the first (?:things?|steps?) (?:(?:i|we) should do|to do|to take)? ?(?:on|with|after installing|after setting up) (?:{_DESKTOP}|{_NEW_ONE})"
    rf"|(?:(?:can|could|would) you )?(?:please )?(?:walk|take|guide|talk) me through (?:the )?(?:(?:first|initial|basic|system|computer|machine|desktop) )*(?:set ?up|first steps|setting (?:this|it|{_DESKTOP}) up|setting up (?:this|it|{_DESKTOP}))(?: (?:of|on|for) (?:this|it|{_DESKTOP}))?"
    rf"|(?:(?:can|could|would) you )?(?:please )?help me (?:set up {_DESKTOP}|set {_DESKTOP} up|get started (?:on|with) {_DESKTOP})"
    rf"|(?:how|where) (?:do|can|should) (?:i|we) (?:start|begin|get started) (?:on|with) {_DESKTOP})", re.I)
_TOUR = re.compile(rf"what (?:can|could) (?:i|we) do (?:on|with|using) {_DESKTOP}", re.I)
_BOOK = r"(?:(?:offline|online|local) )?(?:manual|user (?:manual|guide)|wiki|documentation|docs)"
_WHERE = r"(?:how|where) (?:do|can|should|could) (?:i|we)"
_LEARN = re.compile(
    rf"(?:{_WHERE} learn (?:to use|(?:more )?about) (?:this|{_DESKTOP})"
    rf"|{_WHERE} read (?:more )?about {_DESKTOP}"
    rf"|(?:where (?:is|are)|{_WHERE} (?:find|read|open|access)) (?:the )?(?:intergenos )?{_BOOK}"
    rf"(?: for {_DESKTOP})?(?: offline| online)?"
    rf"|is there (?:an? |any )?(?:intergenos )?{_BOOK}(?: for {_DESKTOP})?"
    rf"|does {_DESKTOP} (?:have|come with) (?:an? |any )?{_BOOK})", re.I)
_PRINTER_SETUP = re.compile(
    rf"{_HOW} (?:set up|add|connect|configure) (?:a|my|the|this) (?:new )?printer", re.I)
_EVERYDAY_PROGRAM = re.compile(
    r"(?:is there|do (?:you|we) have) "
    r"(?:an? (?:app|program)|something) "
    r"(?:like|similar to|instead of) "
    r"(?:microsoft )?(?:word|excel|powerpoint|outlook|office)", re.I)
_MANUAL_AGAIN = re.compile(
    r"(?:(?:(?:can|could|would) you )?(?:please )?"
    r"(?:look (?:it|that|this) up in|(?:check|consult)) the (?:manual|wiki)(?: for (?:it|that|this))?"
    r"|what does the (?:manual|wiki) say about (?:it|that|this))[?!.]*", re.I)
_NEWER = re.compile(
    rf"(?:is there a (?:new|newer|more recent) (?:intergenos (?:release|version)|(?:release|version) of {_DESKTOP})(?: available)?"
    r"|is this the (?:latest|newest|current) (?:intergenos )?(?:release|version)(?: of intergenos)?"
    r"|am i (?:on|running) the (?:latest|newest) (?:intergenos )?(?:release|version))", re.I)
_CHANGES = re.compile(
    rf"(?:what(?:'s| is|s) new (?:in|with) {_RELEASE}|what (?:has )?changed in {_RELEASE}"
    r"|where (?:do|can) i (?:read|find) the (?:intergenos )?release notes)", re.I)


# The commands themselves are asked for, with or without the shape they are to have.
_UPDATE_COMMANDS = re.compile(
    r"(?:(?:can|could|would) you )?(?:please )?(?:show|give|tell|list)(?: me)? (?:the |all the )?"
    r"(?:(?:system |package |pkm )?(?:update|upgrade) commands?|commands? (?:to|for|that) (?:update|updates|updating|upgrade|upgrading)"
    rf"(?: (?:everything|all (?:my )?packages|{_DESKTOP}))?)"
    r"(?: in a (?:code|command) block)?(?:,? (?:and |with )(?:a |one )?(?:short )?comments?(?: (?:on|for|to|beside) (?:each|every)(?: (?:one|line|command))?)?)?", re.I)


# "Find out if my server is online": the model tried an address of its own.
_IS_A_SERVER_UP = re.compile(
    r"(?:(?:(?:can|could|would) you )?(?:please )?(?:find out|check|see|tell me) (?:if|whether) (?:my|the|our) (?:home |own )?(?:server|web ?site|site|nas)(?: is|'s)?"
    r"|is (?:my|the|our) (?:home |own )?(?:server|web ?site|site|nas)) (?:currently |still )?(?:up|online|down|offline|reachable|alive|responding)(?: (?:right )?now)?", re.I)


def asks_for_manual_again(text: str) -> bool:
    """A request to check the previous answer in this system's manual."""
    return _MANUAL_AGAIN.fullmatch(" ".join(text.split())) is not None


def first_day_guide(text: str) -> str:
    """A whole question about starting out or reading the release notes."""
    said = " ".join(text.replace("’", "'").split()).rstrip("?.!")
    for pattern, entry in ((_FIRST_DAY, "igos-first-steps"), (_TOUR, "igos-desktop-tour"),
                           (_LEARN, "igos-learn"), (_NEWER, "igos-newer-release"),
                           (_CHANGES, "igos-release-notes")):
        if pattern.fullmatch(said):
            return entry
    return ""


def asks_package_sources(text: str) -> bool:
    """In a setup question 'pkm repositories' names the source of packages."""
    return bool(_SOURCES.fullmatch(" ".join(text.split()).rstrip("?.!")))


def installation_question(text: str) -> str:
    """Name the task only when the whole question is about the installation."""
    said = " ".join(text.replace("’", "'").split()).rstrip("?.!")
    if asks_package_sources(said):
        return "pkm-package-sources"
    if _INSTALLED.fullmatch(said):
        return "pkm-verify"
    if _CHECKLIST.fullmatch(said):
        return "igos-first-steps"
    return ""


def _reference_answer(said: str) -> str:
    question = _BOOK_PREFIX.sub("", said[re.match(_LEAD, said, re.I).end():]).rstrip("?.!")
    return next((key for key, pattern in _REFERENCE_PATTERNS.items() if pattern.fullmatch(question)), "")


def everyday_desktop(query: str) -> str:
    """Recognize a complete desktop question without claiming an action."""
    said = " ".join(query.replace("’", "'").casefold().split())
    # The layout language is open-ended. A second physical keyboard
    # or a keyboard shortcut needs different instructions.
    language = (r"(?!(?:a|an|the|my|bluetooth|wireless|wired|usb|external|physical|second|new|"
                r"another|mechanical|gaming|virtual|on-screen)\b)[^\W\d_]+(?:-[^\W\d_]+)*")
    if re.fullmatch(
            rf"(?:please,? )?{_HOW} add (?:an? |the )?(?:{language} keyboard(?: layout)?"
            rf"|keyboard(?: layout)? for {language}){_KINDLY}", said):
        return "desktop-keyboard-add"
    if re.fullmatch(
            rf"(?:please,? )?{_HOW} forget (?:a|the|my|this) (?:wi-?fi|wireless) "
            rf"(?:network|connection|password){_KINDLY}", said):
        return "desktop-forget-wifi"
    if re.fullmatch(
            rf"(?:what(?:'s| is) my (?:current )?(?:screen|display|monitor) resolution"
            rf"|what resolution is my (?:screen|display|monitor) using){_KINDLY}", said):
        return "desktop-resolution"
    return ""


def everyday_program(query: str) -> str:
    """Name the installed-program guide only for a whole alternative request."""
    said = " ".join(query.replace("\u2019", "'").split()).rstrip("?.!")
    return "everyday-word-app" if _EVERYDAY_PROGRAM.fullmatch(said) else ""


# The openings of a question, as the texts here list them.
_A_QUESTION = re.compile(r"(?:what|which|how|where|when|why|who|is|are|can|could|do|does|should|show me the|walk me through|find out (?:if|whether)|check (?:if|whether))\b")


def _whole_text(text: str) -> str:
    """Keep every word, including names, places and additional requests."""
    return " ".join(text.casefold().replace("’", "'").split()).rstrip("?.! ")


def _listed_form(text: str) -> str:
    """A question in the form two of them are compared by, or "" where it is none."""
    said = _whole_text(text)
    said = re.sub(r"^(?:please )?(?:(?:can|could|would) you )?(?:please )?(?=\w+ me\b)", "", said)
    return said if _A_QUESTION.match(said) else ""


def lists_the_question(entry: "HowtoEntry", query: str) -> bool:
    """Whether the entry lists this very question, word for word."""
    asked = _listed_form(query)
    return bool(asked) and any(_listed_form(trigger) == asked for trigger in entry.triggers)


# No tool here reaches a mailbox. "Can you check my email" was met with an offer to look at the network.
_ASKS_FOR_THE_MAIL = re.compile(
    r"\W*(?:(?:hey|hi|ok(?:ay)?|please|so)\W+)*(?:(?:can|could|would|will|do)\s+you\s+(?:please\s+)?)?"
    r"(?:check|read|see|look\s+(?:at|in|into|through)|go\s+through|search|show(?:\s+me)?|have\s+access\s+to|send|reply\s+to|answer|delete)\s+"
    r"(?:(?:all|any)\s+(?:of\s+)?)?(?:my|an?|the)\s+(?:(?:new|latest|last|unread|recent|old)\s+)?(?:e-?mails?|mails?|inbox|mailbox)"
    r"(?:\s+(?:for\s+me|from\s+here|please|now|today))*\W*", re.IGNORECASE)


def named_outright(query: str) -> str:
    """Return the guide explicitly requested by the whole turn, if any."""
    said = " ".join(query.replace("\u2019", "'").split())
    reference = _reference_answer(said) or everyday_desktop(said)
    if reference:
        return reference
    guide = first_day_guide(said)
    if guide:
        return guide
    if (program := everyday_program(said)):
        return program
    if _PRINTER_SETUP.fullmatch(said.rstrip("?.!")):
        return "net-how-do-i-add-a-printer"
    if asks_release_support(said):
        return "igos-release-support"
    if _IS_A_SERVER_UP.fullmatch(said.rstrip("?.!")):
        return "net-is-a-server-up"
    # A singular noun with no name asks how to choose one package. Only
    # the whole-system guide offers the full upgrade.
    if re.fullmatch(rf"{_HOW} (?:update|upgrade) (?:(?:this|that|one|a|the|a single|a specific) )"
                    r"(?:package|app|application|program)[?!.]*", said, re.I):
        return "pkm-update-one"
    if (re.fullmatch(rf"{_HOW} (?:update|upgrade) (?:everything|all (?:my )?packages)[?!.]*", said, re.I)
            or _UPDATE_COMMANDS.fullmatch(said.rstrip("?.!"))):
        return "pkm-update-system"
    setup = installation_question(said)
    if setup:
        return setup
    if _POWERS_THE_COMPUTER.fullmatch(said):
        return "desktop-power-off"
    if not _AND_ANOTHER.search(said, re.match(_LEAD, said, re.IGNORECASE).end()):
        if _SETS_A_TIMER.fullmatch(said):
            return "igos-timer"
        if _ADDS_TO_THE_CALENDAR.fullmatch(said) and not _NAMES_A_FILE_OR_CODE.search(said):
            return "igos-calendar-entry"
    found = _ENDS_ITSELF.search(said)
    if found is None:
        return next((entry for entry, asks in (("net-wifi-password", _ASKS_THE_WIFI_PASSWORD), ("igos-antivirus", _ASKS_FOR_A_VIRUS),
                                               ("igos-assistant-mail", _ASKS_FOR_THE_MAIL),
                                               ("svc-which-programs-start-by-themselves", _KEEPS_IT_FROM_STARTING))
                     if asks.fullmatch(said)), "")
    before = re.split(r"[.?!;]\s+", said[:found.start()])[-1]
    # A bare request that goes on is two: "turn yourself off and tell me the time".
    if not before.strip() and re.match(r"\s+and\b", said[found.end():]):
        return ""
    # "Can you write a script to stop the assistant" asks for the script.
    if _NAMES_A_FILE_OR_CODE.search(before):
        return ""
    return "igos-assistant-off" if _ASKS_IT.fullmatch(before) else ""


def _instruction_query(query: str) -> str:
    """Focus an instruction with its own subject after an introductory sentence."""
    instruction = re.search(
        r"[.!?]\s+(?=how\s+(?:(?:do|can|would|could|should)\s+(?:i|we|you)|to)\b)",
        query, re.IGNORECASE)
    if instruction is not None:
        focused = query[instruction.end():]
        if _subject_words(focused, question=True):
            return focused
    return query


def _shares_subject(query: str, entry: "HowtoEntry") -> bool:
    question = _subject_words(_instruction_query(query), question=True)
    subject = _subject_words(" ".join(entry.triggers))
    # An interface-status lesson does not discover an address observed outside
    # this machine. Sharing "IP" alone cannot satisfy that explicit qualifier.
    ip = {"ip", "ipv4", "ipv6"}
    external = {"public", "external", "egress"}
    if question.intersection(ip) and question.intersection(external):
        return bool(subject.intersection(ip | {"address"})
                    and subject.intersection(external))
    return bool(question.intersection(subject))


# A question why something needs administrator rights asks about that thing.
# "why does systemctl need sudo?" and "why does nginx need root?" shared every
# word but the program's with the lesson on why pkm needs them, so both were
# served pkm's answer, and so was "why do I need sudo?", which names no program
# at all. Such a question is eligible for an entry only when the entry's
# triggers name what the question asks about; the words that only say the
# question is about privilege are not a subject.
_PRIVILEGE_QUESTION_RE = re.compile(
    r"^\W*(?:(?:so|and|but|then|ok(?:ay)?)[\s,]+)*why\b"
    r"(?=.*\b(?:needs?|needed|requires?|required|asks?\s+for|wants?)\b)"
    r"(?=.*\b(?:sudo|root|superuser|administrator|admin)\b)", re.IGNORECASE)
_PRIVILEGE_WORDS = frozenset((
    "need", "needed", "require", "required", "ask", "want", "sudo", "root",
    "superuser", "administrator", "admin", "right", "privilege", "permission",
    "access", "elevated",
))


def _privilege_subject(query: str) -> "set[str] | None":
    """What a privilege question asks about (possibly nothing), or None when
    the query is not a question why something needs administrator rights."""
    if not _PRIVILEGE_QUESTION_RE.search(query):
        return None
    return _subject_words(query, question=True) - _PRIVILEGE_WORDS


@dataclass(frozen=True)
class HowtoAction:
    """The action a how-to answer can OFFER to perform (explain-first, then offer).

    Never auto-run: the router presents it behind a confirm and dispatches the
    command through the normal safety-gated tool path only on the user's yes."""

    command: str       # the exact command shape, e.g. "pkm upgrade"
    tool: str          # the InterGen tool that executes it, e.g. "manage_packages"
    # The structured arguments that tool takes for this action — manage_packages
    # → {"action": "install", "package": "steam"} — so the offer runs through the
    # tool's own path and never as a shell line (a staged "sudo pkm sync && …"
    # dispatched as run_command was blocked at the safety tier, 2026-10-19).
    # Pairs, so the entry stays hashable; empty when the tool takes the command.
    arguments: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class HowtoEntry:
    """One curated how-to: the verified answer + an optional offered action."""

    id: str
    domain: str
    triggers: tuple[str, ...]   # example phrasings — the retrieval/embedding index
    answer: str                 # the CURATED, verified answer (markdown)
    doc_source: str             # the wiki/docs page this must agree with (anti-drift)
    action: HowtoAction | None = None
    requires: tuple[str, ...] = ()   # binaries that must be on PATH to surface this


class HowtoCorpus:
    """Curated how-to corpus with RAG retrieval (+ keyword fallback).

    Construct with the SAME embedder callable the SemanticMatcher uses
    (``list[str] -> list[list[float]] | None``); pass the live :class:`ReferenceIndex`
    so entries are ground-truth-filtered by what is actually installed. Both are
    optional — with no embedder the corpus serves the keyword fallback; with no
    reference no ground-truth filter is applied (every entry is eligible)."""

    def __init__(
        self,
        embedder: Callable[[list[str]], "list[list[float]] | None"] | None = None,
        *,
        data_dir: "str | os.PathLike[str] | None" = None,
        reference: "ReferenceIndex | None" = None,
        entries: tuple[HowtoEntry, ...] | None = None,
    ) -> None:
        self._embedder = embedder
        self._reference = reference
        self._entries: list[HowtoEntry] = []
        # Flattened trigger index: parallel lists of trigger text + owning entry idx.
        self._trigger_texts: list[str] = []
        self._trigger_owner: list[int] = []
        self._trigger_words: list[set[str]] = []
        # Every content word any trigger uses. The keyword fallback asks how
        # much of a query this vocabulary accounts for: a question whose subject
        # the corpus has never heard of is out of domain no matter how many
        # ordinary words it happens to share with a trigger.
        self._vocabulary: set[str] = set()
        self._embeddings: "np.ndarray | None" = None

        if entries is None:
            self._load(Path(data_dir) if data_dir is not None else _default_data_dir())
        else:
            self._entries.extend(entries)
        self._whole_entries = {_whole_text(t): entry for entry in self._entries for t in entry.triggers}
        self._build_index()

    # ── loading ──────────────────────────────────────────────────────────────

    def _load(self, data_dir: Path) -> None:
        """Read every ``*.json`` domain file (each a list of entry dicts). A
        malformed file is skipped with a warning, never fatal — a bad corpus file
        must degrade the teaching feature, not crash the daemon."""
        if not data_dir.is_dir():
            logger.warning("howto: corpus dir %s absent; teaching corpus empty", data_dir)
            return
        for path in sorted(data_dir.glob("*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                logger.warning("howto: cannot read %s (%s); skipping", path.name,
                               type(exc).__name__)
                continue
            if not isinstance(raw, list):
                logger.warning("howto: %s is not a JSON list; skipping", path.name)
                continue
            for item in raw:
                entry = self._parse_entry(item, source_file=path.name)
                if entry is not None:
                    self._entries.append(entry)
        logger.info("howto: loaded %d curated how-to entries from %s",
                    len(self._entries), data_dir)

    @staticmethod
    def _parse_entry(item: object, *, source_file: str) -> "HowtoEntry | None":
        if not isinstance(item, dict):
            return None
        try:
            triggers = tuple(str(t) for t in item["triggers"] if str(t).strip())
            if not triggers:
                raise ValueError("no triggers")
            action_raw = item.get("action")
            action = None
            if isinstance(action_raw, dict) and action_raw.get("command"):
                raw_args = action_raw.get("arguments")
                arguments = (tuple(sorted((str(k), str(v))
                                          for k, v in raw_args.items()))
                             if isinstance(raw_args, dict) else ())
                action = HowtoAction(command=str(action_raw["command"]),
                                     tool=str(action_raw.get("tool", "")),
                                     arguments=arguments)
            return HowtoEntry(
                id=str(item["id"]),
                domain=str(item.get("domain", "")),
                triggers=triggers,
                answer=str(item["answer"]),
                doc_source=str(item.get("doc_source", "")),
                action=action,
                requires=tuple(str(r) for r in item.get("requires", ())),
            )
        except (KeyError, ValueError, TypeError) as exc:
            logger.warning("howto: malformed entry in %s (%s); skipping",
                           source_file, type(exc).__name__)
            return None

    def _build_index(self) -> None:
        """Flatten triggers and embed them once (if an embedder is available)."""
        for idx, entry in enumerate(self._entries):
            if entry.id in NAMED_ONLY:
                continue
            for trig in entry.triggers:
                self._trigger_texts.append(trig)
                self._trigger_owner.append(idx)
                trig_words = self._content_words(trig)
                self._trigger_words.append(trig_words)
                self._vocabulary |= trig_words
        if not self._trigger_texts or self._embedder is None:
            return
        # Bounded requests, unbounded work: every trigger is embedded, no single
        # request carries more than _EMBED_BATCH of them.
        vectors: list[list[float]] = []
        total = len(self._trigger_texts)
        while len(vectors) < total:
            start = len(vectors)
            batch = self._trigger_texts[start:start + _EMBED_BATCH]
            got = self._embedder(batch)
            if not got or len(got) != len(batch):
                # NOTHING PARTIAL IS PUBLISHED. A matrix covering only the triggers
                # that happened to embed first would rank queries by corpus order
                # rather than by meaning, and would do it silently.
                logger.warning(
                    "howto: embedding request for triggers %d-%d returned nothing "
                    "usable (%d of %d embedded); falling back to keyword retrieval",
                    start, start + len(batch) - 1, len(vectors), total)
                return
            vectors.extend(got)
        try:
            np = _np()
            arr = np.asarray(vectors, dtype=np.float32)
            if arr.ndim != 2 or arr.shape[0] != total:
                raise ValueError("shape mismatch")
            self._embeddings = arr
        except (ValueError, TypeError) as exc:
            logger.warning("howto: malformed trigger embeddings (%s); keyword "
                           "fallback only", type(exc).__name__)
            self._embeddings = None

    # ── retrieval ────────────────────────────────────────────────────────────

    @property
    def entry_count(self) -> int:
        return len(self._entries)

    @property
    def answers(self) -> "tuple[str, ...]":
        """The text of every entry, in the corpus's own order."""
        return tuple(entry.answer for entry in self._entries)

    def _eligible(self, entry: HowtoEntry) -> bool:
        """Ground-truth filter: every ``requires`` binary must be on PATH. Without a
        ReferenceIndex, no filtering (every entry eligible)."""
        if not entry.requires or self._reference is None:
            return True
        return all(self._reference.is_installed(t) for t in entry.requires)

    def setup_followup(self, query: str, previous: str) -> "HowtoEntry | None":
        """Continue only the guide just shown in this conversation."""
        said = " ".join(query.casefold().replace("’", "'").split()).rstrip(".?!")
        if asks_for_manual_again(said):
            # Only repeat guidance we just showed. A reference to the
            # manual never renews an offer or runs the action beside it.
            body, marker, citation = previous.partition("\n\nSource: [")
            if marker and ("\n" in citation or "](file://" not in citation
                           or ") · [online](" not in citation or not citation.endswith(")")):
                return None
            return next((entry for entry in self._entries
                         if entry.answer == body and entry.action is None
                         and entry.doc_source.startswith("wiki ") and self._eligible(entry)), None)
        guide = first_day_guide(said)
        if guide in ("igos-newer-release", "igos-release-notes"):
            source, target = "igos-first-steps", guide
        elif re.fullmatch(r"what (?:comes|do i do) after (?:i've |i have |i )?"
                        r"(?:done the updates|updated(?: the system)?) and "
                        r"(?:created|set up) my account", said):
            source, target = "igos-first-steps", "igos-after-setup"
        elif re.fullmatch(r"what(?:'s| is) the last thing (?:i should|to) check"
                          r"(?: before i (?:call it done|finish))?", said):
            source, target = "igos-after-setup", "igos-final-check"
        else:
            return None
        for entry in self._entries:
            if entry.id == source and (previous == entry.answer
                                       or previous.startswith(entry.answer + "\n\n")):
                return next((e for e in self._entries if e.id == target
                             and e.action is None and self._eligible(e)), None)
        return None

    def update_followup(self, query: str) -> "HowtoEntry | None":
        """Resolve a reference to the update just offered, never a new action."""
        said = " ".join(query.casefold().replace("’", "'").split()).rstrip(".?!")
        if re.fullmatch(r"how (?:do|can) i (?:undo (?:it|that)|roll (?:it|that) back)", said):
            target = "pkm-roll-back-an-update"
        elif re.fullmatch(r"what if (?:it|that) (?:fails|doesn't work|does not work)", said):
            target = "pkm-update-failure"
        elif re.fullmatch(r"how (?:do|can) i (?:run (?:it|that) again|repeat (?:it|that))", said):
            target = "pkm-repeat-update"
        else:
            return None
        return next((e for e in self._entries if e.id == target
                     and e.action is None and self._eligible(e)), None)

    def retrieve(self, query: str, *, threshold: float | None = None,
                 strong: bool = False,
                 vector: list[float] | None = None,
                 accept: "Callable[[HowtoEntry], bool] | None" = None
                 ) -> "tuple[HowtoEntry | None, float]":
        """Return the best-matching curated entry + its score, or ``(None, 0.0)``.

        Uses embedding cosine when the index is built, else a deterministic
        keyword-overlap fallback. The returned entry is always ground-truth-eligible.

        ``strong=True`` asks for the higher floor the router needs when a query
        carries no instructional prior, or names no procedure. Ask for it with
        this flag rather than by passing a number: the two retrieval paths score
        on different scales, so a caller cannot know which number is meaningful
        until it knows which path ran. The floor is chosen HERE, against the path
        that actually produced the score — before this, a cosine-scale floor was
        applied to keyword-scale scores whenever the embedding server was down,
        which refused nearly every query on a degraded machine.

        ``threshold`` still overrides both, for a caller that has measured its
        own floor on a known path (the calibration harness passes 0.0 to read raw
        scores).

        ``accept`` reads whether a candidate covers the requested procedure.
        It filters candidates before ranking without changing their scores.

        While a turn's decision path is collecting, what the retrieval weighed —
        the path that scored, the floor applied, the best candidates with their
        scores, why the winner was or was not admitted — is left as a note for
        the caller's retrieval entry (glass.path_note), keyed by the query. It is
        read from the same pass that decides the entry and decides nothing.
        """
        # A caller comparing two indexes supplies one vector for both. Do
        # not compare a cosine against a keyword or literal match score.
        if vector is not None and self._embeddings is None:
            return None, 0.0
        explain: "dict | None" = {} if glass.path_active() else None
        entry, score = self._retrieve(query, threshold, strong, explain, accept=accept, vector=vector)
        if entry is None and vector is None and (listed := self.own_question(query)) is not None:
            entry, score = listed, 1.0
            if explain is not None:
                explain.update(backend="listed", threshold=1.0, best_score=1.0,
                               best_entry=listed.id, reason="the text lists this very question")
        if explain is not None:
            glass.path_note("retrieval", store="howto", query=query, **explain)
        return entry, score

    def own_question(self, query: str, *, include_requests: bool = False) -> "HowtoEntry | None":
        """Return the eligible guide that lists this question. Only the last
        lookup before generation may include an unhandled request to act.
        That lookup keeps the entire request, even an introductory phrase."""
        if include_requests:
            entry = self._whole_entries.get(_whole_text(query or ""))
            return entry if entry is not None and self._eligible(entry) else None
        asked = _listed_form(query or "")
        return next((entry for entry in self._entries if self._eligible(entry)
                     and any(_listed_form(trigger) == asked for trigger in entry.triggers)), None) if asked else None

    def _retrieve(self, query: str, threshold: float | None, strong: bool,
                  explain: "dict | None", *,
                  vector: list[float] | None = None,
                  accept: "Callable[[HowtoEntry], bool] | None" = None
                  ) -> "tuple[HowtoEntry | None, float]":
        query = (query or "").strip()
        if not query or not self._entries:
            if explain is not None:
                explain["reason"] = ("an empty query" if not query
                                     else "no curated entry is loaded")
            return None, 0.0
        outright = named_outright(query)
        named = next((entry for entry in self._entries if entry.id == outright), None)
        if named is not None and outright in _WITHOUT_ITS_APP and not self._eligible(named):
            named = replace(named, answer=_WITHOUT_ITS_APP[outright], requires=())
        if named is not None and self._eligible(named):
            if explain is not None:
                explain.update(backend="named", threshold=1.0, strong=strong, best_score=1.0,
                               best_entry=named.id, reason="the turn names what this text is about")
            return named, 1.0
        if self._embeddings is not None:
            entry, score, keyword_path = self._retrieve_embedding(
                query, explain, **({"accept": accept} if accept is not None else {}),
                **({"vector": vector} if vector is not None else {}))
            if vector is not None and keyword_path:
                return None, 0.0
        else:
            entry, score = self._retrieve_keyword(
                query, explain, **({"accept": accept} if accept is not None else {}))
            keyword_path = True
        if threshold is not None:
            thr = threshold
        elif keyword_path:
            thr = KEYWORD_STRONG_THRESHOLD if strong else KEYWORD_THRESHOLD
        else:
            thr = STRONG_THRESHOLD if strong else DEFAULT_THRESHOLD
        if explain is not None:
            explain.setdefault("backend", "keyword" if keyword_path else "embedding")
            explain.update(threshold=thr, strong=strong, best_score=score,
                           best_entry=entry.id if entry is not None else None)
        if entry is None or score < thr or not self._eligible(entry):
            if explain is not None:
                explain.setdefault("reason", (
                    "no entry matched" if entry is None
                    else "the best score is below the threshold" if score < thr
                    else "the best entry needs a command that is not installed"))
            return None, score
        if accept is not None and not accept(entry) or (
                entry.id == "desktop-power-off" and _ONLY_POINTS.search(query)
                and not re.search(rf"\b{_COMPUTER}\b", query, re.IGNORECASE)):
            if explain is not None:
                explain["reason"] = "the entry does not cover the requested operation"
            return None, score
        strong_floor = KEYWORD_STRONG_THRESHOLD if keyword_path else STRONG_THRESHOLD
        if score < strong_floor and not _shares_subject(query, entry):
            if explain is not None:
                explain["reason"] = ("below the strong floor and the best entry "
                                     "shares no subject with the question")
            return None, score
        asked_about = _privilege_subject(query)
        if asked_about is not None and not asked_about.intersection(
                _subject_words(" ".join(entry.triggers)) - _PRIVILEGE_WORDS):
            if explain is not None:
                explain["reason"] = ("a question why something needs "
                                     "administrator rights, and the best "
                                     "entry's triggers do not name it")
            return None, score
        if explain is not None:
            explain["reason"] = "the best score reached the threshold"
        return entry, score

    # How many of the best candidates an explanation lists.
    _EXPLAIN_TOP = 5

    def _candidates(self, scored: "list[tuple[float, int]]") -> "list[dict]":
        """The best distinct entries of (score, trigger index) pairs, best first."""
        seen: set[int] = set()
        out: list[dict] = []
        for s, i in sorted(scored, key=lambda si: -si[0]):  # stable: ties keep order
            owner = self._trigger_owner[i]
            if owner in seen:
                continue
            seen.add(owner)
            out.append({"entry": self._entries[owner].id, "score": round(float(s), 6)})
            if len(out) == self._EXPLAIN_TOP:
                break
        return out

    def _unnamed(self, query: str) -> "set[int]":
        """The entries whose own thing the question does not name (HAS_TO_NAME)."""
        return {i for i, entry in enumerate(self._entries)
                if entry.id in HAS_TO_NAME and not HAS_TO_NAME[entry.id].search(query)}

    def _retrieve_embedding(self, query: str, explain: "dict | None" = None, *,
                            vector: list[float] | None = None,
                            accept: "Callable[[HowtoEntry], bool] | None" = None
                            ) -> "tuple[HowtoEntry | None, float, bool]":
        """The embedding match, plus whether the score actually came from the
        KEYWORD fallback — the caller needs that to pick a floor on the right
        scale when the embedding server goes away mid-session."""
        vectors = [vector] if vector is not None else self._embedder([query]) if self._embedder else None
        if not vectors:
            # Embedding server went away after index build — fall back this turn.
            if explain is not None:
                explain["backend"] = "keyword (the embedder returned nothing)"
            return (*self._retrieve_keyword(
                query, explain, **({"accept": accept} if accept is not None else {})), True)
        try:
            np = _np()
            q = np.asarray(vectors, dtype=np.float32)[0]
        except (ValueError, TypeError):
            if explain is not None:
                explain["backend"] = "keyword (the embedding was unreadable)"
            return (*self._retrieve_keyword(
                query, explain, **({"accept": accept} if accept is not None else {})), True)
        np = _np()
        mat = self._embeddings
        dot = mat @ q
        sims = dot / (np.linalg.norm(mat, axis=1) * np.linalg.norm(q) + 1e-8)
        allowed = {i for i, entry in enumerate(self._entries)
                   if accept is None or accept(entry)}
        unnamed = self._unnamed(query)
        scored = [(float(score), i) for i, score in enumerate(sims)
                  if self._trigger_owner[i] in allowed and self._trigger_owner[i] not in unnamed]
        if explain is not None:
            explain["candidates"] = self._candidates(scored)
            if accept is not None:
                explain["request_fit_rejected"] = [entry.id for i, entry in enumerate(self._entries)
                                                    if i not in allowed]
        if not scored:
            return None, 0.0, False
        _, best_trig = max(scored, key=lambda pair: pair[0])
        return (self._entries[self._trigger_owner[best_trig]],
                float(sims[best_trig]), False)

    def _retrieve_keyword(self, query: str, explain: "dict | None" = None, *,
                          accept: "Callable[[HowtoEntry], bool] | None" = None
                          ) -> "tuple[HowtoEntry | None, float]":
        """Deterministic fallback, two measured conditions (see the floors above).

        The score is the share of the QUERY's content words that a trigger
        supplies, so a terse question fully covered by a trigger scores high and
        a question that adds context words is not punished for the addition.
        (It was a Jaccard ratio over the union until this was measured: that
        normalization refused most of the questions the corpus demonstrably
        covers, because a longer query drags the denominator up.)

        The second condition asks how much of the query the corpus's vocabulary
        accounts for at all. It is what rejects a question that reuses corpus
        words to ask about something the corpus has never heard of — the shape a
        single overlap floor cannot separate, because such a query can contain a
        real trigger outright.
        """
        # An introductory sentence is context, not the instruction's subject.
        # Focus an explicit how-to after a sentence boundary only when it names
        # a subject of its own; a referential "how do I use it" keeps its context.
        unnamed = self._unnamed(query)
        query = _instruction_query(query)
        q_words = self._content_words(query)
        if not q_words:
            if explain is not None:
                explain.update(candidates=[], reason="the question has no content word")
            return None, 0.0
        best_entry: HowtoEntry | None = None
        best_score = 0.0
        best_width = 0
        scored: "list[tuple[float, int]]" = []
        allowed = {i for i, entry in enumerate(self._entries)
                   if accept is None or accept(entry)}
        if explain is not None and accept is not None:
            explain["request_fit_rejected"] = [entry.id for i, entry in enumerate(self._entries)
                                                if i not in allowed]
        for i, (t_words, owner) in enumerate(zip(self._trigger_words,
                                                 self._trigger_owner)):
            if not t_words or owner not in allowed or owner in unnamed:
                continue
            overlap = len(q_words & t_words)
            if not overlap:
                continue
            score = overlap / len(q_words)
            # Rank subject-bearing weak candidates before selecting a winner.
            # Otherwise a generic "which ... are installed" printer trigger
            # beats the package listing, and rejecting it later loses the
            # package answer that was already among the candidates.
            if score < KEYWORD_STRONG_THRESHOLD and not _shares_subject(
                    query, self._entries[owner]):
                continue
            if explain is not None:
                scored.append((score, i))
            # Ties go to the NARROWER trigger. Query coverage alone cannot
            # choose between "how do I verify a package" and a longer trigger
            # that also happens to contain those words: both supply the whole
            # question. The trigger carrying the least beside it is the one
            # about the question and not about something larger.
            if score > best_score or (score == best_score and best_entry is not None
                                      and len(t_words) < best_width):
                best_score = score
                best_width = len(t_words)
                best_entry = self._entries[owner]
        known = len(q_words & self._vocabulary) / len(q_words)
        if explain is not None:
            explain.update(candidates=self._candidates(scored),
                           known_share=round(known, 6))
        if known < KEYWORD_MIN_KNOWN_SHARE:
            logger.debug("howto: %r is out of the corpus's vocabulary "
                         "(known share %.2f) — refusing the keyword match",
                         query, known)
            if explain is not None:
                explain["reason"] = ("the question is out of the corpus's "
                                     "vocabulary")
            return None, best_score
        return best_entry, best_score

    @staticmethod
    def _content_words(text: str) -> set[str]:
        lowered = text.lower()
        words = {w for w in _WORD_RE.findall(lowered) if w not in _STOPWORDS}
        for run in _UNREAD_RE.findall(lowered):
            words.update(_unread_words(run))
        return words


def _unread_words(run: str) -> list[str]:
    """The words in a run of letters the reader does not read: each ideograph on
    its own, and the letters between ideographs as one word. The scripts that
    write with ideographs put no spaces between words, so a whole sentence in
    one of them is a single run; read as one word, it would let a single Latin
    word beside it make up half the question."""
    words: list[str] = []
    piece = ""
    for ch in run:
        if unicodedata.name(ch, "").startswith(("CJK UNIFIED IDEOGRAPH",
                                                "CJK COMPATIBILITY IDEOGRAPH")):
            if piece:
                words.append(piece)
                piece = ""
            words.append(ch)
        else:
            piece += ch
    if piece:
        words.append(piece)
    return words
