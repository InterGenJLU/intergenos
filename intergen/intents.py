# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""InterGen intent registration — wires tools into the semantic matcher.

Registers keyword patterns (Layer 1) and semantic examples (Layer 2)
for each of the 7 core tools. This is the glue between user input
and tool dispatch — without it, everything falls through to P3 LLM
tool calling.
"""

from __future__ import annotations

import re

from intergen.semantic import _TRAILING_FILLER, SemanticMatcher
from intergen.request_frames import READ_FILE_REQUEST, read_request_frame
from intergen.safety import _COMMAND_PREFIX
from intergen import verb_forms


# WD-1 (2026-07-09): an optional leading courtesy / show-me / imperative prefix so a
# PREFIXED explicit web-search dispatch ("show me search the web for …", "if you don't
# mind, search the web for …") still anchors on the web-search keyword patterns instead
# of landing in freeform. Whitelisted leads ONLY — a non-dispatch lead ("why would you",
# "don't", "i wouldn't") is deliberately absent, so a non-dispatch sentence that merely
# contains "search the web" is not captured. Kept ^-anchored (a prefix, not free-floating).
_WEB_DISPATCH_LEAD = (
    r"(?:(?:please|kindly|hey|ok|okay|so|now|well|could you|can you|would you|"
    r"will you|i want you to|i'?d like you to|i'?d like to|i need you to|show me|"
    r"yes|yeah|yep|sure|"
    r"if you don'?t mind,?|would you mind,?)[,\s]+)*")
# The affirmative leads (yes/yeah/yep/sure) were added 2026-08-25 from field language:
# a user who has just been offered a search answers "yes, do a web search for X". They
# are safe HERE and only here because every pattern that uses this lead REQUIRES an
# explicit web-search phrase after it — a bare "yes" matches nothing, which the field
# fixture asserts as its own case.


# A document a person asks to have fetched from the internet: "a recipe for
# banana bread", "me a free sewing pattern". Read by web_search's "find / look
# for / search for <document>" pattern and, as a lookahead, by the package
# search, which registers first and must leave the request to it; defined once
# so the two cannot drift apart.
WEB_DOCUMENT_OBJECT = (
    r"(?:me\s+)?(?:a|an|the|some)?\s*"
    r"(?:\w+\s+){0,3}?(?:recipe|pattern|instructions|tutorial|manual|template)\b"
)

# Boot/startup performance complaints → real boot timing (systemd-analyze), not
# a fabricated or deflected answer. ONE shared pattern, referenced by BOTH the
# system_info intent gate (_register_system_info) and the command selector
# (router._natural_language_to_command), so the two can never drift: a complaint
# that routes to the intent is guaranteed to also resolve to a command. (They
# HAD drifted — the intent allowed a 15-char boot↔slow gap, the selector only
# 12, so "boot is extremely slow" matched the intent but the selector missed it
# and the turn deflected to the LLM.) Gaps stay bounded so a "boot…slow" form
# can't span unrelated clauses; a bare "boot" key is avoided to dodge "reboot".
BOOT_PERF_COMPLAINT_PATTERN = (
    r"(?:took|taking|takes).{0,15}to\s+(?:boot|start)"
    r"|(?:slow|sluggish|long|forever|laggy).{0,10}(?:boot|start)"
    r"|(?:boot|start ?up|startup|booting).{0,15}"
    r"(?:slow|sluggish|long|forever|ages|takes|took)"
    r"|\bboot\s+time\b"
)

# The file-search clause the run_command keyword gate claims, shared with the
# selector for the same reason the boot-performance pattern above is shared: the
# gate that CLAIMS a clause and the selector that RESOLVES it must not be able
# to drift apart. They had drifted here too, and it cost more than a deflection:
# two of the four arms below — "big" and "hidden" — were claimed by this gate
# and resolved to nothing, so the clause was recognised and then dropped to the
# freeform path. The selector now reads this very constant and answers every arm
# of it, and a test walks the alternation so a fifth word cannot be added
# without an answer to go with it.
FILE_SEARCH_PATTERN = (
    r"^find\s+(?:the\s+|all\s+|my\s+)?(?:largest|biggest|big|hidden)\b"
)

# A question about the person's own account: the groups they are in, one group
# by its name, whether they are an administrator, their login shell, their home
# directory, their user id, their account's name. Each arm below is a whole
# sentence: it opens the question and closes on its object, with nothing before
# it but the lead words and nothing after it but the closing words (both lists
# below the arms: where on this machine, when, a courtesy) and the mark that
# ends it. An arm open on either side claimed another question by the words it shares
# with one of these, and the template then answered the arm's question instead:
# "can I sudo without typing a password?" was told Yes from the administrators'
# group, "can I use sudo in a shell script?" was told the login shell, "why am I
# in the wheel group?" was told Yes. A sentence no arm closes on, a question
# about two of them among them, goes where any other sentence goes.
#
# Read by the system_info keyword gate, and through own_account_arm by the
# selector (router._natural_language_to_command) and the template that answers
# the question, so the gate that claims it, the read that is built and the
# answer that is chosen cannot drift apart. The selector answers every arm from
# the account database, by the person's name: the process's own identity will
# not do, because inside the assistant's sandbox a tool's process sees the
# person's other groups as nogroup. Every arm has the person as its subject
# ("am I", "do I", "my"), so a question about groups or shells in general is not
# claimed, and a how-to ("how do I change my shell") is not either.
#
# A named group is the word before "group", and never a word that picks out no
# group ("any group", "that group", "a group") or that judges the person's
# groups rather than naming one ("the right group"). Any other word is answered
# as the group of that name, root, sudo and admin among them: whether the
# record lists that group.
_NOT_A_GROUP_NAME = (
    r"(?:the|a|an|any|some|every|each|no|that|this|these|those|which|what|whose|"
    r"my|your|his|her|its|our|their|another|other|all|one|same|right|wrong|"
    r"correct|proper)\b"
)
OWN_ACCOUNT_ARMS = (
    ("groups", (
        r"(?:what|which)\s+groups?\s+(?:am\s+i\s+(?:in|on|a\s+member\s+of|(?:a\s+)?part\s+of)"
        r"|do\s+i\s+(?:belong\s+(?:to|in)|have))",
        r"(?:what\s+are|list|show(?:\s+me)?|tell\s+me)\s+my\s+(?:current\s+)?groups",
        r"my\s+(?:current\s+)?groups",
        # Whether the person is in any group at all: the groups answer it.
        r"am\s+i\s+(?:in|a\s+member\s+of|(?:a\s+)?part\s+of)\s+(?:any|a|some|every)\s+groups?",
    )),
    ("named_group", (
        r"am\s+i\s+(?:currently\s+)?(?:in|a\s+member\s+of|(?:a\s+)?part\s+of)\s+(?:the\s+)?"
        r"(?!" + _NOT_A_GROUP_NAME + r")(?P<group_name>[\w.-]+)\s+group",
    )),
    ("admin", (
        r"does\s+(?:this|my)\s+(?:login|account)\s+have\s+admin(?:istrator)?"
        r"\s+(?:rights|access|privileges|permissions?)",
        r"is\s+(?:this|my)\s+login\s+an\s+admin(?:istrator)?",
        r"is\s+this\s+(?:account\s+an\s+admin(?:istrator)?|an\s+admin(?:istrator)?\s+account)",
        r"am\s+i\s+(?:an?\s+)?(?:admin|administrator|sudoer|superuser)",
        r"am\s+i\s+in\s+(?:the\s+)?sudoers(?:\s+(?:file|list))?",
        r"do\s+i\s+(?:currently\s+)?have\s+(?:admin|administrator|sudo|root|superuser)"
        r"(?:\s+(?:rights|privileges|access|permissions?))?",
        r"can\s+i\s+(?:use\s+)?sudo",
        r"is\s+my\s+(?:account|user)\s+(?:an?\s+)?(?:admin|administrator)(?:\s+account)?",
    )),
    ("shell", (
        r"(?:what|which)\s+shell\s+(?:do\s+i\s+use|am\s+i\s+using)",
        r"(?:what(?:'s|\s+is)|show(?:\s+me)?|tell\s+me)\s+my\s+"
        r"(?:current\s+|login\s+|default\s+|user\s+)?shell",
    )),
    ("home", (
        r"where(?:'s|\s+is)\s+my\s+home(?:\s+(?:directory|folder|dir))?",
        r"(?:what(?:'s|\s+is)|show(?:\s+me)?|tell\s+me)\s+my\s+home\s+(?:directory|folder|dir)",
    )),
    ("uid", (
        r"(?:what(?:'s|\s+is)|show(?:\s+me)?|tell\s+me)\s+my\s+(?:uid|user\s+id)",
        r"what\s+(?:uid|user\s+id)\s+am\s+i",
    )),
    # The account's name: the record `id <name>` prints names it.
    ("user", (
        r"who\s+am\s+i",
        r"what\s+user\s+am\s+i",
        r"(?:what(?:'s|\s+is)|show(?:\s+me)?|tell\s+me)\s+my\s+"
        r"(?:user\s*name|login(?:\s+name)?|account\s+name)",
    )),
)

# WORDS AROUND THE QUESTION THAT CHANGE NOTHING OF IT. An arm closed on the
# question alone, so a sentence that opened with a word of address or of
# segue ("hey, what groups am I in?", "btw, what's my home directory?", "right
# now, what groups am I in?") or closed with a courtesy, a word of when or a
# phrase naming this machine ("what's my shell please?", "am I an admin on
# this laptop?", "what groups am I in, right now?") was handed to the model,
# or to the live-data offer, while one read of the account database answers
# it (a second reading, 2026-11-04: 30 such sentences on the model and 31 on
# the offer). Each arm is read with them: before it, up to two of the lead
# words below, each with or without a comma or a colon after it; after it,
# any number of the closing words, each after a space or a comma: the
# courtesy the matcher strips from a request (semantic._TRAILING_FILLER), the
# words of when, and a phrase that names this machine as another_place_named
# reads one ("here", "on here", "on this laptop", "on my computer"). Each list
# is closed: a word not in it ("without typing a password", "on that server")
# still closes no arm. A qualifier is admitted only for the shapes whose fact
# it leaves unchanged: group membership cannot answer password or script use.
OWN_ACCOUNT_LEADS = (
    "hey", "hi", "hello", "so", "ok", "okay", "well", "please", "btw",
    "by the way", "also", "and", "intergen", "quick question", "one more thing",
    "tell me", "can you tell me", "could you tell me", "do you know",
    "right now", "now",
)
OWN_ACCOUNT_WHEN = ("right now", "now", "currently", "at the moment", "today",
                    "at this moment", "at present")
# The words a phrase names this machine by: "this", "these" or a determiner of
# one's own before the machine (another_place_named's _MACHINES and
# _MACHINE_DETERMINERS, below).
_THIS_MACHINE_WORDS = (
    "machine", "computer", "pc", "box", "system", "workstation", "laptop",
    "desktop", "device")
# The adjectives that keep "this machine" this machine: they say where it is
# or which one is meant, never that it is another. Between "this" or "these"
# and the machine word, any other adjective or a possessive ("this third
# machine", "this friend's server") names a machine that is not this one.
_LOCAL_MACHINE_ADJECTIVES = ("own", "local", "current", "present", "very", "same",
                             "exact", "particular", "specific")
# All of one machine is still that machine: "the whole system", "my entire
# computer", "this whole laptop". They are read before a word that names a
# single machine and after "this" or "these" alone: a network or a home holds
# other machines as well, so all of it is not this one.
_WHOLE_MACHINE_ADJECTIVES = ("whole", "entire")
_OTHER_MACHINE_ADJECTIVES = (
    "other", "remote", "second", "different", "neighbouring", "neighboring",
    "next", "spare", "backup", "work")
# The parts of a machine: a phrase whose last word is one of these names a
# part of this machine, whatever determines it.
_MACHINE_PARTS = frozenset(
    "disk disks drive drives ssd ssds hdd hdds nvme partition partitions "
    "filesystem filesystems fs root volume volumes mount mounts mountpoint "
    "folder folders directory directories dir dirs memory ram swap space "
    "storage cpu cpus processor processors core cores gpu gpus wifi wi-fi "
    "ethernet interface interfaces battery port ports clock timezone zone "
    "screen display monitor monitors kernel".split())
_ACCOUNT_QUALIFIERS = ("without a password", "in a shell script", "at home")
_DEMONSTRATIVE_MACHINE_WORDS = _THIS_MACHINE_WORDS + (
    "machines", "computers", "pcs", "boxes", "systems", "workstations",
    "laptops", "desktops", "devices", "server", "servers", "host", "hosts",
    "vm", "vms", "container", "containers", "phone", "router")


def _words_pattern(phrases) -> str:
    return "|".join(r"\s+".join(map(re.escape, p.split()))
                    for p in sorted(set(phrases), key=len, reverse=True))


def _own_account_lead() -> str:
    return r"(?:(?:" + _words_pattern(OWN_ACCOUNT_LEADS) + r")\s*[,:]?\s+){0,2}"


# The closing phrases a question carries, at most: a bounded repetition, so a
# sentence that repeats a closing and then fails to close is refused in time
# linear in its length, never by trying every way to split the repeats.
_CLOSINGS_AT_MOST = 4


def _own_account_closing(qualifiers=_ACCOUNT_QUALIFIERS) -> str:
    machine = "|".join(_THIS_MACHINE_WORDS)
    local = _words_pattern(_LOCAL_MACHINE_ADJECTIVES)
    # "this" or "these" keeps this machine through the local adjectives and a
    # part of it named as the machine's role ("this memory server") alone.
    keeps = _words_pattern(_LOCAL_MACHINE_ADJECTIVES + tuple(_MACHINE_PARTS))
    return (r"(?:" + _words_pattern(_TRAILING_FILLER + OWN_ACCOUNT_WHEN + qualifiers)
            + r"|(?:on\s+)?here|(?:on|in)\s+(?:this|these)\s+(?:(?:" + keeps + r")\s+){0,3}(?:"
            + "|".join(_DEMONSTRATIVE_MACHINE_WORDS) + r")"
            r"|(?:on|in)\s+(?:my|the|our)\s+(?:local|current|present)\s+(?:server|host)"
            r"|(?:on|in)\s+(?:my|the|our)\s+(?:(?:" + local + r")\s+)?(?:" + machine + r"))")


def _own_account_pattern(place: str = "") -> str:
    """Each shape closes only on words its account record can answer."""
    arms = []
    for arm, shapes in OWN_ACCOUNT_ARMS:
        variants = []
        for shape in shapes:
            qualifiers = _ACCOUNT_QUALIFIERS
            if arm == "admin":
                qualifiers = ("at home",)
            elif arm == "shell" and r"my\s+" not in shape:
                qualifiers = ("without a password", "at home")
            variants.append(r"(?:" + shape + r")" + place
                            + r"(?:\s*,?\s+(?:" + _own_account_closing(qualifiers) + r")){0,%d}" % _CLOSINGS_AT_MOST)
        arms.append(f"(?P<{arm}>" + "|".join(variants) + ")")
    return (r"^\s*" + _own_account_lead() + "(?:" + "|".join(arms)
            + r")\s*,?\s*[?.!]*\s*$")


OWN_ACCOUNT_PATTERN = _own_account_pattern()

# THE OWN ACCOUNT ASKED OF ANOTHER MACHINE ("do I have root on that server?",
# "what groups am I in on my other laptop?"). This machine's account database
# is not read for it (router._this_machines_read), and no arm claims it, so it
# went to the model, which answered about a machine it cannot see ("No — I run
# as your user and get elevated only through the system's own authorization
# step.", 2026-11-03). The keyword gate claims it by this pattern, an arm and a
# closing phrase whose last word is a machine, and the code answers that it is
# not this machine's to read (router._another_place_read), never a yes or a
# no. Which phrases name this machine is another_place_named's to say ("on my
# laptop" does): the pattern only claims, and the answer reads the place.
OTHER_MACHINE_WORDS = (
    "server", "servers", "machine", "machines", "computer", "computers", "pc",
    "pcs", "box", "boxes", "host", "hosts", "laptop", "laptops", "desktop",
    "desktops", "workstation", "workstations", "vm", "vms", "container",
    "containers", "phone", "router", "device", "devices", "system", "systems", "vps")
# The same holds for a service, a site or a place the person has an account
# or a machine at ("am I in some group on github?", "what's my uid on
# google.com?", "what's my login shell at home?"): asked of github, the
# model answered "You are in the 128000000 group on github", and "No, you are
# not an administrator on GitHub" (2026-11-04). A phrase that only qualifies the
# question ("without a password", "in a shell script", "on startup") names
# none of these, and goes on as before.
OTHER_SERVICE_WORDS = (
    "github", "gitlab", "bitbucket", "codeberg", "sourcehut", "aws", "azure",
    "gcp", "google", "cloud", "dropbox", "docker", "home", "work", "school",
    "office")
_SITE_RE = re.compile(r"[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}")
# The closing phrase of a question asked of another machine, a service, a site
# or a place: a preposition, at most four words, and a machine's or a
# service's word or a site's name.
_ELSEWHERE_PLACE = (
    r"\s+(?:on|in|at|of|from)\s+(?:[\w'-]+\s+){0,4}?(?:"
    + "|".join(OTHER_MACHINE_WORDS + OTHER_SERVICE_WORDS) + "|" + _SITE_RE.pattern + r")")
OWN_ACCOUNT_ELSEWHERE_PATTERN = _own_account_pattern(_ELSEWHERE_PLACE)


def names_another_machine(place: str | None) -> bool:
    """Whether ``place``, a closing phrase another_place_named read as another
    place, names another machine: its last word is a machine's."""
    words = (place or "").lower().rstrip("?.!").split()
    return bool(words) and words[-1] in OTHER_MACHINE_WORDS


# The program a how-to is asked inside ("in a shell script", "in bash", "from
# the terminal"): a closing phrase another_place_named reads that is neither a
# machine nor the question's own object. "for a package", "for updates", "at
# my old files" and "at a set time each night" are what the question asks
# about, and taken for a context they were dropped from the retrieval:
# "how do I check for updates" was taught the firewall's how-to.
_PROGRAM_CONTEXT_PREPOSITIONS = frozenset("in from inside within".split())
_PROGRAM_CONTEXT_WORDS = frozenset("script scripts shell bash terminal".split())


def names_a_program_context(place: str | None) -> bool:
    """Whether ``place``, a closing phrase another_place_named read as another
    place, names the program a how-to is asked inside: it opens with in, from,
    inside or within, and its last word is a script's, a shell's or the
    terminal's."""
    words = (place or "").lower().rstrip("?.!").split()
    return (len(words) >= 2 and words[0] in _PROGRAM_CONTEXT_PREPOSITIONS
            and words[-1] in _PROGRAM_CONTEXT_WORDS)


def names_another_account_place(place: str | None) -> bool:
    """Whether ``place``, a closing phrase another_place_named read as another
    place, names a machine, a service, a site or a place the person's account
    could be at: its last word is a machine's or a service's, or a site's
    name ("google.com")."""
    words = (place or "").lower().rstrip("?.!").split()
    return bool(words) and (words[-1] in OTHER_MACHINE_WORDS + OTHER_SERVICE_WORDS
                            or _SITE_RE.fullmatch(words[-1]) is not None)
_OWN_ACCOUNT_RE = re.compile(OWN_ACCOUNT_PATTERN, re.IGNORECASE)


def own_account_arm(text: str) -> tuple[str, str | None] | None:
    """The arm of OWN_ACCOUNT_PATTERN that claims `text` as a whole sentence,
    with the group a named_group arm names as the sentence spells it, or None
    for a sentence no arm closes on. The one reading of the question: the
    selector builds its read and the template chooses its answer from this arm,
    and neither searches the sentence for a word."""
    m = _OWN_ACCOUNT_RE.search(text or "")
    if m is None:
        return None
    arm = next(arm for arm, _shapes in OWN_ACCOUNT_ARMS if m.group(arm) is not None)
    return arm, m.group("group_name") if arm == "named_group" else None


# A QUESTION ABOUT TWO OR MORE OF THE ARMS AT ONCE ("what is my home directory
# and my shell?", "what's my shell, my home directory and my uid?", "what
# groups am I in and am I an admin?"). No arm closes on it, so it went to the
# model, which ran a shell construct the executor refuses and relayed the
# refusal as the answer: "Nothing was run: this tool runs a single command with
# no shell ..." (2026-11-04, 11 of the 225 sentences asked on the 9B). Each part
# is an arm's question: an arm's shape, or the words an arm reads after "my"
# with the first part's words before its "my" left out ("and my shell"), or a
# group's name with the first part's words before its group left out ("am I
# in the wheel group and the audio group"), joined by "and", a comma or "&",
# with the lead words before the first part and the closing words after the
# last. The parts are split into the arms' own sentences
# (own_account_compound_parts), the elided words restored from the first part
# ("what is my home directory and my shell" -> "what is my shell"), and each
# is answered by its arm through the decomposer's split. A compound with a
# part no arm reads ("and my IP address", "and why") is no such compound, and
# goes on as before.
_OWN_ACCOUNT_JOIN = (r"\s*,\s*(?:and\s+)?|\s+(?:and|or)\s+|\s*&\s*"
                     r"|\?\s+(?:and\s+)?")
_OWN_ACCOUNT_SHAPES = "|".join(
    shape for _arm, shapes in OWN_ACCOUNT_ARMS for shape in shapes
).replace("(?P<group_name>", "(?:")
# The words each arm reads after "my", from the arms' own shapes, and a group
# named as the named_group arm names one.
_OWN_ACCOUNT_OBJECTS = "|".join(dict.fromkeys(
    shape[shape.index(r"my\s+") + len(r"my\s+"):]
    for _arm, shapes in OWN_ACCOUNT_ARMS for shape in shapes if r"my\s+" in shape)) + "|name"
_OWN_ACCOUNT_SHORT_FRAME = (
    r"(?:what(?:'s|\s+(?:is|are))|where(?:'s|\s+is)|give\s+me|show(?:\s+me)?|tell\s+me)")
_OWN_ACCOUNT_FIRST = (r"(?:" + _OWN_ACCOUNT_SHAPES + r"|(?:"
                      + _OWN_ACCOUNT_SHORT_FRAME + r"\s+)?my\s+(?:"
                      + _OWN_ACCOUNT_OBJECTS + r"))")
_OWN_ACCOUNT_GROUP_NAMED = r"(?:the\s+)?(?!" + _NOT_A_GROUP_NAME + r")[\w.-]+\s+group"


def _own_account_compound_pattern(place: str = "") -> str:
    when = r"(?:\s+(?:" + _words_pattern(OWN_ACCOUNT_WHEN) + r")){0,%d}" % _CLOSINGS_AT_MOST
    part = (r"(?:" + _OWN_ACCOUNT_FIRST + r"|(?:my\s+)?(?:" + _OWN_ACCOUNT_OBJECTS + r")"
            + r"|" + _OWN_ACCOUNT_GROUP_NAMED + r")" + when)
    return (r"^\s*" + _own_account_lead() + r"(?P<first>(?:" + _OWN_ACCOUNT_FIRST
            + r")" + when + r")"
            r"(?P<rest>(?:(?:" + _OWN_ACCOUNT_JOIN + r")" + part + r"){1,7})" + place
            + r"(?P<closing>(?:\s*,?\s+(?:" + _own_account_closing() + r")){0,%d})\s*,?\s*[?.!]*\s*$" % _CLOSINGS_AT_MOST)


_OWN_ACCOUNT_COMPOUND_RE = re.compile(_own_account_compound_pattern(), re.IGNORECASE)
# The same compound asked of another machine, a service, a site or a place:
# the keyword gate claims it, and the code answers once that it is not this
# machine's to read (router._another_place_read).
OWN_ACCOUNT_COMPOUND_ELSEWHERE_PATTERN = _own_account_compound_pattern(_ELSEWHERE_PLACE)


def names_own_account_facts(text: str) -> bool:
    """Whether `text` is a question about two or more of the arms' facts."""
    return own_account_compound_parts(text) is not None


def _account_part_question(part: str, frame: str = "", group_frame: str = "") -> str | None:
    """Restore only an account fact the same arm reader can answer."""
    if own_account_arm(part) is not None:
        return part
    if group_frame:
        candidate = group_frame + re.sub(r"^the\s+", "", part, flags=re.IGNORECASE)
        if own_account_arm(candidate) is not None:
            return candidate
    subject = re.sub(r"^" + _OWN_ACCOUNT_SHORT_FRAME + r"\s+", "", part,
                     flags=re.IGNORECASE)
    if not re.match(r"my\s+", subject, re.IGNORECASE):
        subject = "my " + subject
    subject = re.sub(r"^my\s+name\b", "my username", subject, flags=re.IGNORECASE)
    for prefix in dict.fromkeys((frame, "what is ", "what are ", "where is ", "show me ")):
        candidate = prefix + subject
        if own_account_arm(candidate) is not None:
            return candidate
    return None


def own_account_compound_parts(text: str) -> list[str] | None:
    """The arms' own sentences of a question about two or more of the arms'
    facts, in the order asked, or None when a part is one no arm closes on as
    a sentence of its own or with the first part's words restored."""
    m = _OWN_ACCOUNT_COMPOUND_RE.search(text or "")
    if m is None:
        return None
    first = _account_part_question(m.group("first"))
    if first is None:
        return None
    frame = re.match(r"(.*?\b)my\s", first, re.IGNORECASE)
    named = own_account_arm(first)
    group_frame = (first[:first.lower().rindex(named[1].lower())]
                   if named is not None and named[0] == "named_group" else None)
    parts = [first]
    for part in re.split(_OWN_ACCOUNT_JOIN, m.group("rest"), flags=re.IGNORECASE)[1:]:
        part = _account_part_question(part, frame.group(1) if frame else "",
                                      group_frame or "")
        if part is None:
            return None
        parts.append(part)
    closing = m.group("closing")
    if closing:
        parts = [part + closing for part in parts]
        if any(own_account_arm(part) is None for part in parts):
            return None
    return parts


# A QUESTION ABOUT ANOTHER PLACE. The tables and templates that answer with a
# reading of this machine and no model between them (the direct answers, the
# address answer, the command selector and the system-information templates)
# found their question by its words wherever the words stood, so a sentence
# about another place was answered with this machine's value: "how much disk
# space do I have on github?" was told this machine's disk, and "what time is
# it in Tokyo?" this machine's clock.
#
# The place is the phrase that closes the sentence, as with the account arms
# above: a preposition and at most five words after it, read after the words
# of when ("now", "right now", "today", "at the moment"), of this place
# ("here") and of courtesy ("please", "for me"), and after a phrase that names
# no place at all ("in total", "in gb", "in human-readable form", "for a
# while"). The phrase names this machine when its words are
#   - "here", or a path ("/", "/home", "~/Downloads");
#   - a part of a machine (a disk, a drive, a partition, a folder, the root
#     filesystem, the memory, the wifi, a port, the time zone), whatever its
#     determiner: "that folder" is a folder of this machine;
#   - a machine, its network or its home folder (machine, computer, pc, box,
#     system, workstation, laptop, desktop, network, home) with "my", "the"
#     or "our" and nothing between: "my computer", "the network", "in my
#     home", but not "my other computer", "my work laptop", "my home network"
#     or "at home";
#   - anything at all after "this" or "these": "this laptop", "this vm".
# A part that belongs to something ("my server's disk") is read as what it
# belongs to. Anything else names another place: another machine ("that
# server", "a vm", "my phone", "my work laptop"), a service ("github", "aws"), a
# place ("home", "work", "tokyo"), a program ("a shell script"), a purpose
# ("scripting"). A sentence that closes on no such phrase names no place: it
# is a question about this machine, and the reading answers it.
_PLACE_PREPOSITIONS = frozenset(
    "on in at from for of without inside within across over via through under".split())
# An address with a user ("root@web1") is one word.
_PLACE_WORD_RE = re.compile(r"[\w'./~%+@-]+")
# Closing words that say when, say here, or ask politely: none names another
# place.
_PLACE_CLOSING_WORDS = (
    ("right", "here"), ("here",), ("right", "now"), ("now",), ("today",),
    ("currently",), ("at", "the", "moment"),
    ("at", "this", "moment"), ("at", "present"),
    # A time tail is a closed list, never a pattern: these days and its
    # like, and the forms typed one key off that the questions of the class
    # held ("is secure boot on these dyas", "at thiis moment"), which were
    # read as another place.
    ("these", "days"), ("nowadays",), ("these", "dyas"), ("currntly",),
    ("at", "thiis", "moment"), ("at", "ths", "moment"), ("at", "this", "moemnt"),
    ("please",), ("thanks",),
    ("thank", "you"), ("for", "me"), ("already",), ("again",), ("exactly",),
    ("precisely",), ("roughly",), ("approximately",), ("too",), ("as", "well"),
)
# The words of a clause, never of the noun phrase a preposition governs: a
# preposition followed by one of these ("what time of day is it") closes no
# place.
_NOT_IN_A_PLACE_PHRASE = frozenset(
    "i you we they he she is are am was were be been being do does did have "
    "has had can could will would should may might must what which who how "
    "why when where if there to into onto i'm it's that's what's".split())
# Phrases after a preposition that name no place: a quantity or its unit, a
# form of the answer, a span of time, the person, a referent.
_NO_PLACE_PHRASES = frozenset({
    "total", "gb", "gib", "mb", "mib", "tb", "tib", "kb", "kib", "bytes",
    "megabytes", "gigabytes", "terabytes", "percent", "percentage", "%",
    "human-readable form", "human-readable format", "human readable form",
    "human readable format", "human-readable", "short", "detail", "details",
    "general", "summary", "a word", "a nutshell", "plain english", "english",
    "words", "numbers", "a list", "a table", "one line", "a sentence", "use",
    "me", "us", "it", "them", "day", "the day", "a glance", "long", "so long",
    "a while", "ages", "a long time", "seconds", "minutes", "hours", "days",
})
# A requested representation is retained for the reader to decline when its
# fixed output cannot provide it, including units previously treated as filler.
VALUE_FORMATS = frozenset({
    "gb", "gib", "mb", "mib", "tb", "tib", "kb", "kib", "bytes",
    "megabytes", "gigabytes", "terabytes", "percent", "percentage", "%",
    "human-readable form", "human-readable format", "human readable form",
    "human readable format", "human-readable", "short", "detail", "details",
    "summary", "a word", "a nutshell", "plain english", "english", "french",
    "words", "numbers", "a list", "a table", "one line", "a sentence",
    "military time", "iso 8601",
})
_NO_PLACE_PHRASES = _NO_PLACE_PHRASES - VALUE_FORMATS

_MACHINES = frozenset(
    "machine computer pc box system workstation laptop desktop device network home".split())
_MACHINE_DETERMINERS = frozenset(("my", "the", "our"))
_LOCAL_CONTEXT_WORDS = frozenset(
    "localhost intergenos linux terminal shell bash gnome background "
    "downloads documents pictures music videos desktop public templates lan systemd account".split())


def _is_local_interface(name: str) -> bool:
    """Read interface names at the turn; the naming convention is a fallback."""
    from pathlib import Path
    try:
        return name.casefold() in {entry.name.casefold() for entry in Path('/sys/class/net').iterdir()}
    except OSError as exc:
        import logging
        logging.getLogger(__name__).warning("Cannot read interface names; using naming fallback: %s", exc)
        return name == "lo" or re.fullmatch(r"(?:eth|wlan|enp|eno|ens|wlp|wlo)\d[\w.-]*", name) is not None


def _without_closing_words(words: list[str]) -> list[str]:
    stripped = True
    while stripped and words:
        stripped = False
        for closing in _PLACE_CLOSING_WORDS:
            if tuple(words[-len(closing):]) == closing:
                words = words[:-len(closing)]
                stripped = True
                break
    return words


def _is_possessive(word: str) -> bool:
    return word.endswith("'s") and word not in ("it's", "that's", "what's")


def _phrase_head(phrase: list[str]) -> str:
    return next((w for w in reversed(phrase) if not w.replace(".", "").isdigit()), "")


def _is_loopback_address(word: str) -> bool:
    import ipaddress
    try:
        return ipaddress.ip_address(word.strip("[]")).is_loopback
    except ValueError:
        return False


def _demonstrative_names_this_machine(phrase: list[str]) -> bool:
    """"this" or "these" names this machine through the local-machine
    adjectives and the here words alone ("this machine", "this very laptop",
    "this box right here"), and a part of it whatever qualifies the part ("this
    second disk"). Any other adjective or a possessive before the machine word
    names another machine ("this third machine", "this friend's server"),
    unless the possessive is the machine's own ("this machine's disk").

    The machine word is the first one the phrase names; what follows it says
    when or how, never which machine ("this machine yet", "this computer
    yourself"). A phrase that names no machine and no part names no other
    machine either ("in this turn", "in this list"), unless an adjective of
    another machine is among its words ("this other one", "this remote")."""
    words = list(phrase)
    if len(words) > 1 and words[-1] == "here":
        words = words[:-2] if words[-2] in ("right", "over") and len(words) > 2 else words[:-1]
    def keeps(modifiers: list[str]) -> bool:
        # A part named as the machine's role keeps it too: "this memory server".
        return all(w in _LOCAL_MACHINE_ADJECTIVES or w in _WHOLE_MACHINE_ADJECTIVES
                   or w in _MACHINE_PARTS for w in modifiers)
    for i, word in enumerate(words[1:], 1):
        if _is_possessive(word):
            return word[:-2] in _DEMONSTRATIVE_MACHINE_WORDS and keeps(words[1:i])
        if word in _MACHINE_PARTS:
            return True
        if word in _DEMONSTRATIVE_MACHINE_WORDS:
            return keeps(words[1:i])
    return not any(word in _OTHER_MACHINE_ADJECTIVES for word in words[1:])


def _phrase_names_this_machine(phrase: list[str]) -> bool:
    if phrase[0] in ("this", "these"):
        return _demonstrative_names_this_machine(phrase)
    for i, word in enumerate(phrase[:-1]):
        if _is_possessive(word):
            # "my server's disk" is a part of what it belongs to.
            return _phrase_names_this_machine(phrase[:i] + [word[:-2]])
    if phrase == ["here"] or (len(phrase) == 1 and _is_loopback_address(phrase[0])):
        return True
    # The loopback with a port is still this machine ("127.0.0.1:8089",
    # "localhost:8089"); another address with a port is another place.
    if (len(phrase) == 2 and phrase[1].isdigit()
            and (phrase[0] == "localhost" or _is_loopback_address(phrase[0]))):
        return True
    if phrase in (["your", "end"], ["your", "side"], ["your", "system"],
                  ["my", "sd", "card"], ["my", "usb", "stick"], ["my", "external"]):
        return True
    if (len(phrase) == 3 and phrase[0] in _MACHINE_DETERMINERS
            and phrase[1] in ("local", "current", "present")
            and phrase[2] in ("server", "host")):
        return True
    if len(phrase) == 1 and phrase[0][:1] in ("/", "~"):
        return True
    head = _phrase_head(phrase)
    # A part is this machine's whatever qualifies it: "my second disk", "my
    # work folder", "my backup drive".
    if head in _MACHINE_PARTS:
        return True
    if any(word in _OTHER_MACHINE_ADJECTIVES for word in phrase):
        return False
    import socket
    if (head in _LOCAL_CONTEXT_WORDS
            or head == socket.gethostname().lower()
            or _is_local_interface(head)):
        return len(phrase) == 1 or (len(phrase) == 2 and (phrase[0] in _MACHINE_DETERMINERS
                                                          or phrase[0] == "interface"))
    if not (head in _MACHINES and phrase[0] in _MACHINE_DETERMINERS):
        return False
    if len(phrase) == 2:
        return True
    return len(phrase) == 3 and (
        phrase[1] in _LOCAL_MACHINE_ADJECTIVES
        or (phrase[1] in _WHOLE_MACHINE_ADJECTIVES and head in _THIS_MACHINE_WORDS))


# The lead-ins that open a question with a preposition and name no place: they
# say how the question follows from what came before, when it is asked, or
# whose view it is. Every other leading phrase is the question's place ("on
# web1, what's my kernel?", "at my mom's, what's my ip?").
_DISCOURSE_LEADS = frozenset((
    "on second thought", "on second thoughts", "on further thought", "on reflection",
    "on the other hand", "on the one hand", "on the whole", "on balance", "on average",
    "on the contrary", "on top of that", "on top of this", "on that note", "on this note",
    "on a side note", "on a related note", "on another note", "on a different note",
    "on a separate note", "on a lighter note", "on a serious note", "on a positive note",
    "on the plus side", "on the minus side", "on the bright side", "on the downside",
    "on the upside", "on the flip side", "on the face of it", "on closer inspection",
    "on purpose", "on occasion", "on the way", "on my way", "on the fly", "on a whim",
    "on that subject", "on this subject", "on that topic", "on this topic", "on the topic",
    "in fact", "in short", "in brief", "in sum", "in summary", "in conclusion", "in general",
    "in particular", "in addition", "in any case", "in either case", "in that case",
    "in this case", "in which case", "in any event", "in that event", "in other words",
    "in the end", "in the meantime", "in the meanwhile", "in the interim", "in the first place",
    "in the second place", "in the long run", "in the short run", "in the long term",
    "in the short term", "in the past", "in the future", "in the beginning", "in my opinion",
    "in my humble opinion", "in my view", "in my experience", "in your opinion", "in your view",
    "in our opinion", "in theory", "in practice", "in principle", "in reality", "in truth",
    "in effect", "in essence", "in turn", "in return", "in contrast", "in comparison",
    "in hindsight", "in retrospect", "in a word", "in a nutshell", "in a sense", "in some sense",
    "in a way", "in some ways", "in many ways", "in passing", "in all", "in total",
    "in all honesty", "in all fairness", "in fairness", "in the same way", "in the same vein",
    "in that regard", "in this regard", "in that respect", "in this respect", "in that sense",
    "in this sense", "in simple terms", "in plain terms", "in plain english", "in layman's terms",
    "in the final analysis", "in due course", "in time", "in advance", "in a moment",
    "in a minute", "in a second", "in the morning", "in the afternoon", "in the evening",
    "in other news", "in case",
    "at last", "at least", "at first", "at any rate", "at this point", "at that point",
    "at the moment", "at this moment", "at present", "at the same time", "at once", "at most",
    "at best", "at worst", "at times", "at all", "at the very least", "at the very most",
    "at first glance", "at first sight", "at a glance", "at heart", "at bottom", "at any time",
    "at this time", "at that time", "at the time", "at the outset", "at the start", "at the end",
    "at the beginning", "at this stage", "at that stage", "at a minimum", "at a guess",
    "at random", "at length", "at the latest", "at the earliest", "at the end of the day",
    "at this rate", "at that rate", "at night", "at noon", "at midnight",
    "within reason",
))


def _is_dotted_address(word: str) -> bool:
    """An IPv4 address: a place, never a number that closes the sentence."""
    import ipaddress
    try:
        return ipaddress.ip_address(word).version == 4
    except ValueError:
        return False


def _place_phrase(text: str) -> tuple[str, int, int] | None:
    """A leading or closing place phrase and its exact span in the sentence."""
    leading = re.match(
        r"^\s*((?:on|in|at|inside|within)\s+[\w'./~+@-]+(?:\s+[\w'./~+@-]+){0,4}?)"
        r"\s*,?\s+(?=(?:what|which|how|who|am|do|can|is|are|time|date)\b)",
        text or "", re.IGNORECASE)
    if leading:
        # The whole lead, not the shortest match: "at any time, what's my
        # kernel?" opens on "at any time", never on "at any".
        opening = " ".join(text.lower().replace(",", " , ").split())
        if not any(opening.startswith(lead + " ") for lead in _DISCOURSE_LEADS):
            return leading.group(1).lower(), leading.start(), leading.end()
    inverted = re.fullmatch(r"\s*([\w/+-]+(?:\s+[\w/+-]+){0,3})\s+(time|date)\s*[?.!]*",
                            text or "", re.IGNORECASE)
    if inverted:
        from intergen.router import _short_clock_place
        if _short_clock_place(inverted.group(1)):
            return "in " + inverted.group(1).lower(), inverted.start(1), inverted.end(1)
    # A word keeps the dots inside it ("google.com", "~/.config"), never the
    # ones that close the sentence ("on my disk.", "on the disk...").
    spans = [(m.group().lower().rstrip("."), m.start(), m.end())
             for m in _PLACE_WORD_RE.finditer(text or "")]
    spans = [s for s in spans if s[0]]
    while True:
        words = _without_closing_words([s[0] for s in spans])
        spans = spans[:len(words)]
        start = next((i for i in range(len(words) - 1, max(len(words) - 7, -1), -1)
                      if words[i] in _PLACE_PREPOSITIONS), None)
        if start is None:
            return None
        if words[start] == "of":
            # Keep a place's internal 'of': the isle of man, the united states
            # of america. A question's own 'of' remains part of its subject
            # ("the status of nginx", "the uptime of sshd.service") unless the
            # words after it name another machine, service or site.
            outer = next((i for i in range(start - 1, max(len(words) - 8, -1), -1)
                          if words[i] in ("in", "at", "on")), None)
            if outer is not None:
                start = outer
            elif not names_another_account_place(" ".join(words[start:])):
                return None
        phrase = words[start + 1:]
        if not phrase or any(w in _NOT_IN_A_PLACE_PHRASE for w in phrase):
            return None
        joined = " ".join(phrase)
        if joined in _NO_PLACE_PHRASES or (all(w.replace(".", "").isdigit() for w in phrase)
                                           and not any(map(_is_dotted_address, phrase))):
            spans = spans[:start]
            continue
        return " ".join(words[start:]), spans[start][1], spans[-1][2]


def _another_place(text: str) -> tuple[str, int, int] | None:
    found = _place_phrase(text)
    if found is None or _phrase_names_this_machine(found[0].split()[1:]):
        return None
    return found


def without_a_local_place(text: str, *, preserve_scope: bool = False) -> str:
    """The question alone when a phrase explicitly names this machine."""
    found = _place_phrase(text)
    if found is None or not _phrase_names_this_machine(found[0].split()[1:]):
        return text
    phrase = found[0].split()
    before = text[:found[1]].rstrip()
    head = next((word for word in reversed(phrase[1:])
                 if not word.replace(".", "").isdigit()), "")
    # A local component, directory or network is the reading's scope, not
    # filler naming the machine. Its consumer needs the original words.
    scoped = (head in _MACHINE_PARTS
              or head in {"network", "home", "downloads", "documents", "pictures",
                          "music", "videos", "public", "templates"}
              or head[:1] in ("/", "~"))
    if (phrase[0] == "of" or (len(phrase) == 2 and phrase[1] in _MACHINE_PARTS)
            or (preserve_scope and scoped)
            or re.search(r"\b(?:is|are)$", before, re.IGNORECASE)):
        return text
    return (text[:found[1]].rstrip() + text[found[2]:]).strip(" ,")


_PATH_SHAPED_WORD = re.compile(
    r"^(?:\"[^\"]+\"|\'[^\']+\'|(?:~|\$HOME|\$\{HOME\})(?:/\S*)?|/\S+|[\w.-]+/\S+"
    r"|[\w-][\w.-]*\.\w+)[.,!?]*$")


def names_a_path_object(phrase: str) -> bool:
    """True when a closing phrase's first word after its preposition is
    path-shaped — a relative or absolute path, ~ or $HOME after any of the
    place prepositions, or a bare file name with an extension after at, in,
    to or into — so an action whose tool takes a path has its object there,
    never a place ("write hello to a file at notes.txt" writes notes.txt
    here; "install nginx at home" and "run uptime on web1.example.com" name
    a place). A dotted address is never a file name."""
    words = phrase.split()
    if len(words) < 2 or words[0].lower() not in ("at", "in", "on", "to", "into"):
        return False
    word = words[1]
    if _is_dotted_address(word.rstrip(".,!?")):
        return False
    if _PATH_SHAPED_WORD.match(word) is None:
        return False
    bare_name = not word.startswith(("/", "~", "$", "'", '"')) and "/" not in word
    return not (bare_name and words[0].lower() == "on")


def another_place_named(text: str) -> str | None:
    """The closing phrase of `text` when it names a place that is not this
    machine ("on github", "at home", "in a shell script"), or None for a
    sentence about this machine: one that closes on no place, on a phrase that
    names none, or on this machine or one of its parts. The one reading of the
    question's object for every table and template that answers with a
    reading of this machine and no model between."""
    found = _another_place(text)
    return found[0] if found is not None else None


def without_another_place(text: str) -> str | None:
    """`text` with the phrase that names another place taken out ("what's my
    hostname on that server?" -> "what's my hostname?"), or None for a
    sentence that names none: the question a table answers for this machine
    when the person asked it about another place."""
    found = _another_place(text)
    if found is None:
        return None
    return (text[:found[1]].rstrip() + text[found[2]:]).strip()
# THE WRITE-TO-PATH ASK, shared with the write builder for the same reason: the
# ask the gate claims is the ask the builder reads. "write the word hello to the
# file /tmp/note.txt" names what to write and where, and no pattern of the write
# table claimed it: they read a target only as an absolute path directly after
# "to", so it, every ask naming ~, $HOME or a bare file name, every put and
# store, and every "the file <path>" went on to the model, which on the locked
# floor answered with a claim about the file and a shell redirection it cannot
# run (measured 2026-11-03). The target is where the request ends: a path as
# typed, ~ or $HOME, a relative name or a bare file name, after "the file",
# "a file at" or "a file called" when the person says so. Content-first verbs
# give the content between the verb and the last connector before the target,
# target-first verbs after "with" or "containing", and "the following" gives it
# after the target.
_WRITE_TARGET_INTRO = (
    r"(?:(?:the|a|an|my)\s+)?(?:new\s+)?(?:text\s+)?file\s+"
    r"(?:(?:called|named)\s+|at\s+)?")
_WRITE_AT_ITS_END = r"(?:the\s+(?:end|bottom)\s+of\s+)?"
# The signs that print nothing: one that turns the writing's direction, one of no
# width. A bare file name that holds one is read with it, as a path that holds
# one is, and every card shows it by its badge ("invoice〈U+202E〉fdp.txt").
_UNPRINTED = "\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff"
_WRITE_TARGET = (
    r"(?P<target>\"[^\"]+\"|'[^']+'"
    r"|(?:~|\$HOME|\$\{HOME\})(?:/[^\s\"']*)?"
    r"|/[^\s\"']+"
    r"|[\w.-]+/[^\s\"']+"
    r"|[\w-][\w" + _UNPRINTED + r".-]*\.\w+)")
# The rights a request asks for behind its target ("as administrator"). They are
# read past, never followed: who a write runs as is the write tool's decision,
# told on its card, and the builder takes them only where the tool needs them.
_WRITE_RIGHTS = (
    r"(?:[\s,]+(?P<rights>as\s+(?:an?\s+|the\s+)?(?:administrator|admin|root|superuser)"
    r"|with\s+(?:sudo|(?:administrator|admin|root)\s+(?:rights|privileges|permissions))))?")
# "even if ..." behind the target sets no condition: the write is asked for
# whatever else holds, and what the write tool and its gate decide, they decide
# as for the write alone.
_WRITE_REGARDLESS = (
    r"(?:[\s.,;]+(?:(?:(?:please|just)\s+)?do\s+(?:it|so|that|this)\s+)?"
    r"(?P<regardless>even\s+if)\b[^.?!\n]*)?")
_WRITE_CLOSING = (
    _WRITE_RIGHTS + _WRITE_REGARDLESS + r"(?:[\s,]+(?:" + "|".join(
        r"\s+".join(map(re.escape, t.split()))
        for t in sorted(_TRAILING_FILLER, key=len, reverse=True))
    + r"))*[\s,]*[.!?]*$")
WRITE_CONTENT_FIRST = (
    r"^(?P<verb>write|save|append|put|store)\s+(?P<content>.+)\s+"
    r"(?:to|into|in)\s+(?:" + _WRITE_TARGET_INTRO + r")?" + _WRITE_TARGET
    + _WRITE_CLOSING)
WRITE_TARGET_FIRST = (
    r"^(?P<verb>create|overwrite|write|save)\s+(?:" + _WRITE_TARGET_INTRO
    + r")?" + _WRITE_TARGET + r"\s+(?:with|containing)\s+(?P<content>.+)$")
WRITE_THE_FOLLOWING = (
    r"^(?P<verb>write|save|append|add|put|store)\s+"
    r"(?:the\s+following|(?:this|these)(?=[^\n]*\n))\s+"
    r"(?:(?:lines?|text|words?|commands?)\s+)?"
    r"(?:to|into|in)\s+(?:" + _WRITE_AT_ITS_END + _WRITE_TARGET_INTRO + r")?"
    + _WRITE_TARGET + r"\s*(?::|\n)\s*(?P<content>[\s\S]+)$")
# A target followed by an explicit introduction to a block of text.
WRITE_WITH_BODY = (
    r"^(?P<verb>write|save|create|overwrite)\s+(?:to\s+)?(?:"
    + _WRITE_TARGET_INTRO + r")?" + _WRITE_TARGET
    + r"[ \t]+(?:with|containing)[ \t]+(?:this|the text|the following)[ \t]*:[ \t]*\r?\n"
    r"(?P<content>[\s\S]+)$")
# An incomplete introduction can still name a destination. This is used
# only to check a line boundary. It never claims a write or supplies text.
WRITE_DESTINATION = (
    r"^(?:add|write|save|append|put|store)\s+(?:.+\s+)?(?:to|into|in)\s+"
    + _WRITE_AT_ITS_END + r"(?:" + _WRITE_TARGET_INTRO + r")?" + _WRITE_TARGET + r"$")
# "add" is an append, and a verb of every day as well ("add me to the group",
# "add page numbers to ~/report.pdf"): it is a write only where the request says
# that what it adds is text, in quotes or by a word for text ("the line ...",
# "the command ls"). A quoted name alone is no file of it ("add 'milk' to
# 'shopping'"): the word file stands before it, or a path or an ending in it.
WRITE_ADD = (
    r"^(?P<verb>add)\s+(?P<content>\"[^\"]+\"|'[^']+'|“[^”]+”|‘[^’]+’"
    r"|the\s+(?:words?|text|line|phrase|sentence|string|command)\s+\S.*?)\s+"
    r"(?:to|into|in)\s+" + _WRITE_AT_ITS_END
    + r"(?:" + _WRITE_TARGET_INTRO + r"|(?![\"'][^\"'/.]*[\"']))" + _WRITE_TARGET
    + _WRITE_CLOSING)

# THE -ING FORMS OF THE LEADING VERBS. Every pattern below reads a leading
# verb in its base form, so "executing uname -r", "capturing the screen" and
# "creating /tmp/x with hello" were claimed by no table and went on to the
# model. Each table names the forms it claims by (leading_forms), read as the
# verb by its patterns and by its builder, and a few its builder reads for a
# request the semantic stage claimed (read_forms). Each form of every leading
# verb was measured against the semantic stage before it was admitted, on
# 2026-11-03 against the shipped embedding server: a form the semantic stage
# already claims with the call its base form gets stays out ("taking a
# screenshot", "listing installed packages", "checking disk usage"), and so
# does a form that opens an everyday sentence a table's pattern reads as a
# request ("running late today", "getting started", "starting to feel better",
# "searching for my keys"). The measurement, form by form, is the fixture of
# intergen/tests/test_a_leading_verbs_ing_form_is_read_as_the_verb.py.

# The status questions about one unit that no other rule claims, shared with the
# service argument builder for the same reason as the two patterns above: the
# rule that claims "check nginx" or "what is the current status of
# systemd-journald?" and the builder that reads the unit out of it read the same
# words. A unit name is systemd's spelling (letters, digits and @ . : _ -), one
# word, optionally followed by "service", "unit" or "daemon", and nothing after
# it but the closing mark. Registered LAST (_register_service_status), so every
# "check" another carrier already claims ("check disk", "check if docker is
# installed", "check /etc/hostname") keeps its carrier.
SERVICE_UNIT_WORD = r"[\w@.:-]+"
SERVICE_CHECK_PATTERN = (
    rf"^check\s+(?:on\s+)?(?:the\s+)?(?P<unit>{SERVICE_UNIT_WORD})"
    r"(?:\s+(?:service|unit|daemon))?\s*[?.!]*$"
)
SERVICE_STATUS_OF_PATTERN = (
    r"^(?:what(?:'s|\s+is)\s+)?(?:the\s+)?(?:current\s+)?status\s+of\s+"
    rf"(?:the\s+)?(?P<unit>{SERVICE_UNIT_WORD})(?:\s+(?:service|unit|daemon))?"
    r"\s*[?.!]*$"
)


def register_all_intents(matcher: SemanticMatcher) -> None:
    """Register all keyword and semantic intents for core tools."""
    _register_run_command(matcher)
    _register_read_file(matcher)
    _register_write_file(matcher)
    _register_manage_packages(matcher)
    # open_application BEFORE manage_services: its keyword carries an explicit
    # app-name list (terminal/firefox/calculator/…), so an ambiguous "start <X>"
    # resolves to the app launch when X is a known app ("start the terminal"),
    # while a service name not in the list ("start the ssh service") falls
    # through to manage_services. P1 keyword returns the FIRST registered match,
    # so the more-specific intent must register first. P2 is an argmax over the
    # candidates that clear their own threshold, which is order-free — it was NOT
    # order-free while a higher-scoring ineligible candidate could displace an
    # eligible one; see intergen/tests/test_semantic_candidate_integrity.py.
    # take_screenshot AFTER manage_packages, for the same first-match reason:
    # "find a screenshot tool" is an ask for SOFTWARE and must keep the package
    # carrier, while "take a screenshot" is an instruction to capture.
    _register_take_screenshot(matcher)
    _register_open_application(matcher)
    _register_manage_services(matcher)
    _register_web_search(matcher)
    _register_system_info(matcher)
    _register_analyze_file(matcher)
    # LAST, for the first-match reason above: these status questions are claimed
    # only when no carrier registered earlier claims the sentence.
    _register_service_status(matcher)


def _register_run_command(matcher: SemanticMatcher) -> None:
    matcher.register_keyword_pattern(
        "run_command",
        [
            # Not "run a web search for ...": web_search's own grammar names
            # that dispatch, and run_command, registered first, claimed it and
            # built nothing, so the turn went to the model (measured
            # 2026-11-03).
            r"^run\s+(?!(?:a|an|another)\s+web\s*search\b)",
            r"^execute\s+",
            r"^shell\s+",
            r"^\$\s+",
            r"^kill\s+",
            FILE_SEARCH_PATTERN,
            # File COPY -> run_command(cp ...): "put/copy/move the contents of X
            # into/to Y", "copy X to /Y". Routed here (the extractor builds a
            # CONFIRM-tier `cp src dst`, or clarifies if src/dst aren't clean paths)
            # NOT to write_file, which would write the literal words "the contents
            # of X". The dest "/"-anchor on the bare-copy form avoids stealing
            # "copy this to the clipboard".
            r"^(?:put|copy|move)\s+(?:the\s+)?contents?\s+of\s+.+\b(?:in)?to\s+\S",
            r"^copy\s+\S+\s+(?:in)?to\s+~?/\S",
        ],
        tool_name="run_command",
        leading_forms=verb_forms.RUN_COMMAND_LEADING_FORMS,
    )
    matcher.register_intent(
        "run_command",
        [
            "run this command",
            "execute this in the terminal",
            "run a shell command",
            "can you run",
            "execute the following",
            "type this in the terminal",
            # action-surface recall (grounded misses, 2B embedder)
            "list the printers",
            "show me the running processes",
            "list the available printers",
            "what processes are running",
            "pull up the running processes",
            "kill the hung process",
            "find the largest files",
            "run the disk check",
        ],
        threshold=0.88,
        tool_name="run_command",
    )


def _register_read_file(matcher: SemanticMatcher) -> None:
    matcher.register_keyword_pattern(
        "read_file",
        [
            READ_FILE_REQUEST,
        ],
        tool_name="read_file",
        leading_forms=verb_forms.READ_FILE_LEADING_FORMS,
    )
    matcher.register_intent(
        "read_file",
        [
            "show me the contents of this file",
            "read this file",
            "what's in this file",
            "display the file",
            "cat this file",
            "let me see that config file",
            "open this file and show me",
            "print the log file",
        ],
        threshold=0.88,
        tool_name="read_file",
    )


def _register_write_file(matcher: SemanticMatcher) -> None:
    matcher.register_keyword_pattern(
        "write_file",
        [
            r"^(?:write|save|create|edit|modify|update|change)\s+(?:the\s+)?(?:file\s+)?/",
            r"^append\s+to\s+/",
            # "<verb> <content> to /path" — the natural form ("save this to
            # /tmp/notes.txt", "append this line to /etc/hosts") where content
            # sits between the verb and the path, so the path is not adjacent.
            r"^(?:write|save|append)\s+.*\bto\s+/\S",
            # The write-to-path ask in every target it names (above).
            WRITE_CONTENT_FIRST,
            WRITE_TARGET_FIRST,
            WRITE_THE_FOLLOWING,
            WRITE_WITH_BODY,
            WRITE_ADD,
        ],
        tool_name="write_file",
        leading_forms=verb_forms.WRITE_FILE_LEADING_FORMS,
    )
    matcher.register_intent(
        "write_file",
        [
            "write this to a file",
            "save this configuration",
            "create a new file with this content",
            "edit this config file",
            "modify the settings file",
            "update the configuration",
            "add this line to the file",
            "change the value in this file",
            # action-surface recall (grounded misses, 2B embedder)
            "save this to a file",
            "write this text to a file",
            "append this line to the file",
            "save this note to a file",
        ],
        threshold=0.90,
        tool_name="write_file",
    )


# What a person calls a piece of SOFTWARE when they do not know its name.
# Read by the "find me software" keyword patterns below and defined once here so
# the two patterns cannot drift apart. Program kinds only: the document nouns
# (recipe, pattern, instructions, tutorial, manual, template) belong to
# web_search, which registers its own forms for them.
_PROGRAM_KIND_NOUN = (
    r"(?:editor|browser|player|viewer|reader|client|app|apps|application|"
    r"applications|program|programs|tool|tools|manager|utility|ide|terminal|"
    r"emulator|launcher|recorder)"
)

# The words a person puts between "a" and the kind of program: none, an
# adjective, or a compound describing what it does. `\w` is NOT the right class
# for them, and that single character is a whole recall hole: `\w` is
# [A-Za-z0-9_], so it cannot cross the hyphen in "note-taking", and
# "find a note-taking app" reached no carrier while "find a pdf editor"
# dispatched. Hyphens and apostrophes are ordinary inside the name of a kind of
# program ("note-taking", "screen-recording", "e-book"), so the class admits
# them; the two-token cap is unchanged, and a hyphenated compound is ONE token,
# which is what leaves room for an adjective beside it in "find a good
# note-taking app". Defined once and read by every pattern and by the argument
# extractor, so recognition and extraction cannot drift apart.
_PROGRAM_KIND_FILLER = r"(?:[\w'-]+\s+){0,2}?"

# The whole object of a "find me software" ask, capturing the kind asked for:
# "a good note-taking app" -> "good note-taking app". The router's argument
# extractor imports this so the shape it reads is the shape that was matched.
PROGRAM_KIND_OBJECT = (
    r"(?:a|an)\s+(" + _PROGRAM_KIND_FILLER + _PROGRAM_KIND_NOUN + r")\b"
)

# The verbs that open an ask for software. "find" and "look for" are search
# verbs; "get" and "is there" are not, which is why the argument extractor's
# search-term helper — which requires a search verb by design, so a raw sentence
# can never become the package query — cannot read them. All three phrasings are
# recognised, so all three must extract.
PROGRAM_KIND_REQUEST = (
    r"^(?:(?:find|get|look\s+for)\s+(?:me\s+|us\s+)?|is\s+there\s+)"
    + PROGRAM_KIND_OBJECT
)

# "get me vlc", "grab firefox", "fetch the gimp package": a get, grab, fetch or
# give ask names a package only when its object is one package-shaped word that
# ends the request — the name alone, or "the <name> package". The pattern read
# "the verb, then any word" until 2026-11-03, so "give me the time", "get me the
# date" and "give me a number" were claimed by the package tool, and since a
# builder that installed the word after the verb would offer to install "time",
# none was written and "get me vlc" was claimed and dropped as well. An article
# before anything but the word "package", a possessive, a second word and a
# number leave the request to the stages after this one. The courtesy a clause
# keeps ("get me vlc please", "grab firefox for me?") is the matcher's own
# trailing filler, so the end of the request is found past it. The argument
# builder imports this, so the name it installs is the name that matched:
# group 1 in "the <name> package", group 2 otherwise.
# The end of a request: the courtesy it closes with, as many as close it, and
# its mark.
_REQUEST_END = (
    r"(?:[\s,]+(?:" + "|".join(
        r"\s+".join(map(re.escape, t.split()))
        for t in sorted(_TRAILING_FILLER, key=len, reverse=True))
    + r"))*\s*[.!?]*$"
)

GET_PACKAGE_REQUEST = (
    r"^(?:get|grab|fetch|give)\s+(?:me\s+|us\s+)?"
    r"(?:the\s+([a-z][\w.+-]*)\s+package|([a-z][\w.+-]*)(?:\s+package)?)"
    + _REQUEST_END
)

# A request frame ahead of an install or a removal: "I'd like you to help me
# install nginx please", "help me remove steam", "can you please help me
# uninstall vlc". The keyword stage read only a bare verb at the start, and the
# normalizer strips one lead it knows ("i would like you to", not "i'd like you
# to", and never "help me"), so a framed ask reached no rule on the locked floor
# and the model gave instructions for an act the package route carries out
# (measured on the 2B, 2026-11-03). The frame is read here, ahead of these
# verbs only: the normalizer's own list is unchanged, so no other table reads
# "help me" as a courtesy.
PACKAGE_REQUEST_FRAME = (
    r"(?:(?:please|kindly|go\s+ahead\s+and|can\s+you|could\s+you|would\s+you|"
    r"will\s+you|i\s+(?:want|need)\s+(?:you\s+)?to|"
    r"i(?:['’]d|\s+would)\s+like\s+(?:you\s+)?to|help\s+me(?:\s+to)?)"
    r"[,\s]+)+"
)

# The words that name the whole machine or a referent, never one package: a
# question about the system's currency or a roll-back of "it" is not a
# question about a package called "system" or "it".
_NOT_A_PACKAGE = (r"(?!(?:system|computer|machine|laptop|pc|os|everything|"
                  r"it|this|that|them)\b)")

# "bring htop up to date": the update of one package, read as "update htop"
# is; "bring everything up to date" and "bring my system up to date" the
# update of every package, read as "update everything" is. Group 1 is the
# package, None for the whole machine.
BRING_UP_TO_DATE_REQUEST = (
    r"^bring\s+(?:(?:all\s+(?:of\s+)?)?(?:my|the|this)\s+"
    r"(?:system|computer|machine|laptop|pc|packages)|everything|"
    r"all\s+(?:of\s+)?(?:my\s+|the\s+)?packages|"
    r"(?:the\s+|my\s+)?" + _NOT_A_PACKAGE + r"([a-z][\w.+-]*)"
    r"(?:\s+package)?)\s+up[\s-]+to[\s-]+date" + _REQUEST_END
)

# "check for updates and install them", "run the updates", "make sure
# everything is up to date": the update of every package in the words people
# use, read as "update everything" is. The first was split at its "and", and
# "install them" alone was asked which package it meant; the others reached the
# model.
_THE_UPDATES = (r"(?:(?:all|any|the|an?|my|of)\s+)*(?:(?:new|latest|newest|available|pending|waiting|"
                r"outstanding|full|security|system|software|package)\s+)*(?:updates?|upgrades?|patches)")
_PUT_THEM_IN = r"(?:(?:download|get)\s+and\s+)?(?:install|apply|run|do)"
_THEN = r"\s*,?\s*(?:and\s+then|and|then)\s+"
_WHAT_IS_FOUND = (
    r"(?:(?:them|it|those|these|everything|all|any)(?:\s+(?:all|of\s+(?:them|it)))?"
    r"(?:\s+(?:that\s+)?(?:you|it)\s+finds?|\s+(?:that\s+)?(?:there\s+)?(?:are|is)(?:\s+(?:available|there|needed))?)?"
    r"|what(?:ever)?\s+(?:you\s+find|there\s+is)|" + _THE_UPDATES + r"(?:\s+(?:that\s+)?you\s+find)?)"
    r"(?:\s*,?\s+if\s+(?:there\s+(?:are|is)(?:\s+any)?|you\s+find\s+(?:any|some)|any|needed|necessary))?")
UPDATE_EVERYTHING_REQUEST = (
    r"^(?:" + PACKAGE_REQUEST_FRAME + r")?(?:"
    r"(?:(?:check|look|search|scan)\s+for|(?:check|see|find\s+out)\s+(?:if|whether)\s+there(?:\s+(?:are|is)|['’]s))\s+"
    + _THE_UPDATES + r"(?:\s+(?:available|waiting|pending))?" + _THEN + _PUT_THEM_IN + r"\s+" + _WHAT_IS_FOUND
    + r"|(?:find|get|download)\s+" + _THE_UPDATES + _THEN + _PUT_THEM_IN + r"\s+" + _WHAT_IS_FOUND
    + r"|(?:(?:check|look|search)\s+for|check|find|get|download)\s+and\s+" + _PUT_THEM_IN + r"\s+" + _THE_UPDATES
    + r"|(?:apply|run|do|perform|start|install)\s+" + _THE_UPDATES
    + r"|(?:get|download)\s+(?:all\s+)?(?:the\s+)?(?:latest|newest)\s+(?:(?:system|software|package)\s+)?updates"
    r"|make\s+sure\s+(?:that\s+)?(?:everything|(?:my|the|this)\s+(?:system|computer|machine|laptop|pc)"
    r"|all\s+(?:of\s+)?(?:my|the)\s+(?:packages|programs|apps|software))\s+(?:is|are)\s+"
    r"(?:all\s+|fully\s+)?up[\s-]+to[\s-]+date)" + _REQUEST_END
)


def asks_to_update_everything(text: str) -> bool:
    """Whether the whole request asks for every package to be updated."""
    return re.match(UPDATE_EVERYTHING_REQUEST, " ".join((text or "").split()), re.IGNORECASE) is not None


# "is htop up to date?": the installed record against the package index,
# answered in code (package_questions.currency_answer). Group 1 is the
# package.
PACKAGE_CURRENCY_QUESTION = (
    r"^is\s+(?:the\s+|my\s+)?" + _NOT_A_PACKAGE + r"([a-z][\w.+-]*)"
    r"(?:\s+package)?\s+(?:up[\s-]+to[\s-]+date|outdated|"
    r"out[\s-]+of[\s-]+date|the\s+latest(?:\s+(?:version|release))?)"
    + _REQUEST_END
)

# "roll back htop", "downgrade htop to the previous version", "roll htop back",
# and "roll back the last update": answered in code from pkm's history and its
# rollback cache (package_questions.rollback_answer). pkm has no roll-back
# command, and the request was the model's to act on. Group 1 or group 2 is
# the package; neither, for the last upgrade pkm recorded.
PACKAGE_ROLLBACK_REQUEST = (
    r"^(?:(?:roll[\s-]*back|downgrade)\s+(?:the\s+|my\s+)?"
    + _NOT_A_PACKAGE + r"(?!(?:last|latest|most)\b)([a-z][\w.+-]*)"
    r"(?:\s+package)?(?:\s+to\s+(?:the|its|an?)\s+(?:previous|earlier|older|"
    r"old|last)\s+(?:version|release))?"
    r"|roll\s+(?:the\s+|my\s+)?" + _NOT_A_PACKAGE + r"([a-z][\w.+-]*)"
    r"(?:\s+package)?\s+back"
    r"|(?:roll[\s-]*back|undo)\s+(?:the\s+|my\s+)?(?:last|latest|most\s+recent)"
    r"\s+(?:package\s+)?(?:update|upgrade))" + _REQUEST_END
)

# "Is Steam app available?", "do you have htop?", "can I get vlc?", "is gimp
# in the repo?": whether a package is installed here, offered by the package
# index, or neither, answered in code from the two reads pkm info makes
# (package_questions.availability_answer). No rule claimed the question, so
# on the locked floor the model answered it from a wiki passage with nothing
# read (measured on the 2B, 2026-11-04). These are not keyword patterns: the
# router claims such a question for the package route only when pkm's record
# answers it (ConversationRouter._keyword_claim), because "is an update
# available?" has this shape, and a claim of it would hand the package
# table's builder the word "update". Group "name" is the package. "kind"
# (app, application, program, software, package), "index" ("packaged", "in
# the repo") and "install" ("to install") name it as a package, and a name pkm
# does not know is then said to be absent; "a" ("is a pdf app available?",
# "is there a music app?") describes a program rather than naming one, which
# the package search answers, and such a name is left to the stages after
# this one, as is a name asked about with none of them ("is wifi
# available?").
_SOFTWARE_NOUN = r"(?:app|application|program|software|package)"
_ON_THIS_MACHINE = (r"(?:here|on\s+intergenos|(?:on|for)\s+(?:this|my|the)\s+"
                    r"(?:system|computer|machine|laptop|pc))")
PACKAGE_AVAILABLE_QUESTION = (
    r"^is\s+(?:(?P<a>an?)\s+|the\s+|my\s+)?" + _NOT_A_PACKAGE
    + r"(?P<name>[a-z][\w.+-]*)(?:\s+(?P<kind>" + _SOFTWARE_NOUN + r"))?\s+"
    r"(?:available|offered|(?P<index>packaged|in\s+the\s+(?:repo|repos|"
    r"repository|repositories|package\s+index)))"
    r"(?:\s+(?P<install>to\s+install|for\s+install(?:ation)?)|\s+"
    + _ON_THIS_MACHINE + r")?" + _REQUEST_END
)
PACKAGE_HAVE_QUESTION = (
    r"^(?:do\s+(?:you|we|i)\s+have|can\s+(?:i|we)\s+get)\s+"
    r"(?:(?P<a>an?)\s+|the\s+)?" + _NOT_A_PACKAGE
    + r"(?P<name>[a-z][\w.+-]*)(?:\s+(?P<kind>" + _SOFTWARE_NOUN + r"))?"
    r"(?:\s+" + _ON_THIS_MACHINE + r")?" + _REQUEST_END
)
PACKAGE_THERE_QUESTION = (
    r"^is\s+there\s+(?P<a>an?)\s+" + _NOT_A_PACKAGE
    + r"(?P<name>[a-z][\w.+-]*)\s+" + _SOFTWARE_NOUN
    + r"(?:\s+(?:available|" + _ON_THIS_MACHINE + r"))?" + _REQUEST_END
)


# The -ing forms the package table claims by, each read as its verb
# (leading_forms, measured as THE -ING FORMS note above says). The record's
# installed check reads the forms of its own verbs from here
# (package_questions.INSTALLED_CHECK_FORMS), so the table and the record read
# "checking if htop is installed" alike: one list, never a copy.
PACKAGE_LEADING_FORMS = verb_forms.PACKAGE_LEADING_FORMS


def _register_manage_packages(matcher: SemanticMatcher) -> None:
    matcher.register_keyword_pattern(
        "manage_packages",
        [
            # Read the command behind the prefix with the shared grammar;
            # the package tool owns its authorization and dispatcher.
            r"^" + _COMMAND_PREFIX + r"pkm\s+",
            r"^package\s+info\s+[\w.+-]+\s*[.!?]*$",
            r"^(?:install|remove|uninstall|update|upgrade)\s+(?:package\s+)?",
            # "search" is split out with a negative lookahead so a WEB search
            # ("search the web/online/internet for ...") is NOT stolen by the
            # package-search keyword (it was — registration order put packages
            # before web_search). A package search ("search for a markdown
            # editor") still matches.
            # A document to fetch ("search for a recipe for banana bread") is
            # web_search's too, by the same pattern it is registered with; the
            # package search, registered first, searched the package index for
            # "recipe for banana bread" (measured 2026-11-03).
            r"^search\s+(?!(?:the\s+)?(?:web|internet|online)\b)"
            r"(?!for\s+" + WEB_DOCUMENT_OBJECT + r")"
            r"(?:for\s+)?(?:a\s+|the\s+)?(?:package\s+)?",
            GET_PACKAGE_REQUEST,
            # An install or a removal behind a request frame, "bring <name> up
            # to date", "is <name> up to date?" and the roll-back asks: each
            # expression's own comment says what it reads.
            r"^" + PACKAGE_REQUEST_FRAME + r"(?:install|remove|uninstall)\s+",
            BRING_UP_TO_DATE_REQUEST,
            PACKAGE_CURRENCY_QUESTION,
            PACKAGE_ROLLBACK_REQUEST,
            r"^what packages?\s+",
            r"^list\s+(?:installed\s+)?packages?",
            r"^show\s+(?:me\s+)?(?:my\s+|all\s+)?(?:installed\s+)?packages?\b",
            r"^is\s+\w+\s+installed",
            # The same question in the two other shapes the field uses. Only
            # "is X installed" had a pattern, so "check if docker is installed"
            # (the exact clause the whole-battery re-drive recorded) and "do I
            # have docker installed" (a sentence this intent's own embedding
            # examples list) reached the deterministic rung as nothing at all.
            # On a box whose embedding server is down these are the ONLY route
            # to the carrier, which is why they are patterns and not more
            # examples.
            r"^(?:check|see)\s+(?:if|whether)\s+(?:the\s+)?[\w.+-]+\s+"
            r"(?:package\s+)?is\s+installed\b",
            r"^do\s+(?:i|we|you)\s+have\s+(?:the\s+)?[\w.+-]+\s+"
            r"(?:package\s+)?installed\b",
            r"^is\s+there\s+a\s+package",
            r"^do\s+(?:you|we|i)\s+have\s+a\s+package",
            # explicit "...package..." version/info queries belong to pkm, not
            # run_command's uname (which answers the kernel string, not the
            # package release) — anchored on the word "package" to stay narrow
            r"^what\s+version\s+of\s+.+\bpackage",
            # ── FIND ME SOFTWARE (2026-08-26). "find a pdf editor" is how a
            # person asks for a program, and no rung claimed it: no keyword
            # pattern matched, and measured against the live embedding server on
            # a dual-GPU workstation its best similarity across the ENTIRE intent
            # corpus was 0.5968 — under every intent's own threshold, so the
            # semantic rung had no candidate to admit. The clause landed in a
            # freeform model turn built with_tools=False and the model invented
            # system state ("You don't have a dedicated PDF editor installed,
            # but qpdf is available") with no tool having run. Confirmed on the
            # live daemon the same day: glass turn bca447f55988c2d4,
            # semantic_score=0.5968062877655029, source=llm_freeform,
            # tool_count=0. The extractor could already handle the clause —
            # _extract_arguments returns {"action": "search", "query": "pdf
            # editor"} for it — so only the recognition was missing.
            #
            # WHY DETERMINISTIC AND NOT MORE EMBEDDING EXAMPLES. Both were
            # measured against the live embedder. Adding example sentences pulls
            # the clause over the bar, and pulls three questions that must NOT
            # dispatch over it too: "what is a pdf editor" reaches 0.8989, "how
            # do I edit a pdf" 0.9136 and "tell me about pdf editors" 0.8870,
            # all above the router's 0.85 admission bar, because the embedding
            # is dominated by the OBJECT ("pdf editor") while the thing that
            # separates a request from a question is the LEADING VERB. A keyword
            # pattern reads exactly that. This is the same argument the
            # web_search registration below already makes for its own forms.
            #
            # The noun list is program kinds only. It deliberately excludes the
            # document nouns web_search owns (recipe/pattern/instructions/
            # tutorial/manual/template) and does not touch run_command's
            # "^find ... largest/biggest/hidden" file searches; both were held as
            # controls in the measurement, along with "find my car keys" and
            # "find a good movie to watch", which must reach no carrier at all.
            r"^(?:find|get)\s+(?:me\s+)?" + PROGRAM_KIND_OBJECT,
            r"^is\s+there\s+" + PROGRAM_KIND_OBJECT,
        ],
        tool_name="manage_packages",
        leading_forms=PACKAGE_LEADING_FORMS,
        read_forms=verb_forms.MANAGE_PACKAGES_READ_FORMS,
    )
    matcher.register_intent(
        "manage_packages",
        [
            "install a package",
            "remove this package",
            "search for a package",
            "list installed packages",
            "is this package installed",
            "what packages do I have",
            "uninstall this software",
            "find a package called",
            "show package information",
            "check what version is installed",
            # Messy/fragment examples
            "install firefox",
            "do I have git?",
            "is python installed",
            "get me htop",
            "remove that package",
            "what version of gcc",
            # action-surface recall (grounded misses, 2B embedder)
            "do I have docker installed",
            "add the obs-studio package",
            "is docker installed",
            "add a package",
            "show my installed packages",
            "show me what packages are installed",
            # ── FIELD LANGUAGE (2026-08-25). "How do I update this system?" is the
            # first thing a new user asks, and the shipped corpus had no form of it:
            # measured, it reached 0.5575 on manage_packages while write_file's
            # "update the configuration" outranked it at 0.7104. Updating the SYSTEM
            # is package management; updating a CONFIGURATION is not, and the two
            # were close enough in the old corpus for the wrong one to lead.
            "how do I update this system",
            "how do I update my computer",
            "update this system",
            "update my system",
            "can you update the system for me",
            "are there any updates for this machine",
            "how do I install updates",
            "keep this system up to date",
        ],
        threshold=0.85,
        tool_name="manage_packages",
    )


_SCREEN_SURFACE = r"(?:my|the|this)\s+(?:(?:active|current|whole|entire)\s+)?(?:screen|desktop|window)"
_OTHER_CAMERA = r"(?:with|using|via)\s+(?:(?:my|the|a|this|your|mobile)\s+){0,2}(?:phone|camera|webcam)\b"
_SCREEN_CAPTURE = (
    r"(?:(?:take|grab|capture|get|snap)\s+(?:me\s+)?(?:an?\s+|another\s+)?"
    r"(?:screen\s?shot|screen\s+capture)"
    rf"|(?:take|grab|capture|snap)\s+(?:an?\s+)?(?:picture|image|photo)\s+of\s+{_SCREEN_SURFACE}"
    rf"|(?:capture|screenshot)\s+{_SCREEN_SURFACE})\b"
    rf"(?!\s+{_OTHER_CAMERA})"
)

# A name can qualify a window, but "the file on the desktop" is a
# different object. Only a screen-specific noun can name a program
# directly. A snapshot of a disk or VM is not a picture.
_NAMED_SURFACE = (
    r"(?:(?!(?:on|in|of|from|with|at|for)\b)[\w'-]+\s+){0,6}"
    r"(?:screen|desktop|display|monitor|window|app|application)"
)
_CAPTURE_OBJECT = (
    rf"(?:screen\s?(?:shot|capture|grab)(?:\s+of\s+(?:{_NAMED_SURFACE}|[\w'-]+(?:\s+[\w'-]+){{0,2}}))?"
    rf"|snapshot(?:\s+of\s+{_NAMED_SURFACE})?"
    rf"|(?:picture|image|photo)\s+of\s+{_NAMED_SURFACE})"
)
_CAPTURE_CLAUSE = re.compile(
    r"(?:(?:take|grab|capture|make|get|snap|mind taking|i (?:want|need)|show me)\s+"
    rf"(?:me\s+)?(?:(?:an?|another)\s+)?{_CAPTURE_OBJECT}"
    rf"|(?:show me|look at)\s+(?P<surface>{_NAMED_SURFACE})\s+by capturing it"
    rf"|(?:capture|screenshot|snap)\s+{_NAMED_SURFACE})(?:\s+now)?", re.I)
_CAPTURE_JOIN = re.compile(r",?\s+(?:and(?:\s+then)?|then|to)\s+|[,:;]\s*", re.I)
_OTHER_SOURCE = re.compile(
    r"\b(?:remote|other|another machine|elsewhere|server|vm|virtual machine|disk|phone|camera|webcam)\b", re.I)


# "Can you snap a window to the left" places a window, it takes no picture of one.
_PLACES_A_WINDOW = re.compile(
    r"\bsnap\w*\b[^.?!]*\bwindows?\b[^.?!]*\b(?:left|right|top|bottom|sides?|edges?|corners?|half|halves|next to|apart|together)\b"
    r"|\bsnap\w*\s+(?:(?:my|the|a|two|both|all)\s+)?windows\b", re.I)


def _local_surface(clause: str) -> bool:
    return not _OTHER_SOURCE.search(clause) and not _PLACES_A_WINDOW.search(clause) and not another_place_named(clause)


def wants_one_capture(text: str) -> bool:
    """A wish for one image, with no reading or other request attached."""
    clause = text.rstrip(" .!")
    return bool(re.match(r"i (?:want|need)\s+", clause, re.I)
                and _CAPTURE_CLAUSE.fullmatch(clause) and _local_surface(clause))


def asks_to_read_capture(text: str) -> bool:
    """A request for a new local picture plus a question about its contents."""
    if (_PLACES_A_WINDOW.search(text)
            or not re.search(r"\b(?:screen(?:shot|grab|capture)?|snapshot|desktop|display|monitor|window|app|application)\b",
                             text, re.I)):
        return False
    from intergen.decomposer import _SENTENCE_END
    from intergen.request_asked import asks_for_an_act
    from intergen.router import _clock_ask, _names_a_live_subject

    if re.search(r"""[/\\~"“”\x60]|(?<!\w)'|\w\.\w""", text):
        return False
    question = []
    found = False
    for sentence in _SENTENCE_END.split(text):
        if not sentence.strip():
            continue
        plain = read_request_frame(sentence.strip()).text
        # A check can introduce the actual instruction after a colon.
        plain = re.sub(r"^i (?:need|want) a (?:\w+ ){0,2}check:\s*", "", plain, flags=re.I)
        parts = _CAPTURE_JOIN.split(plain, maxsplit=1)
        capture = _CAPTURE_CLAUSE.fullmatch(parts[0].strip())
        if not capture:
            question.append(plain)
            continue
        # The "at" in "look at" belongs to the verb, not the location.
        if found or not _local_surface(capture["surface"] or capture[0]):
            return False
        found = True
        question.extend(parts[1:])
    if not found or not question:
        return False

    for clause in question:
        # Keep a separate action, a file operand or an independent
        # question on its own route. A position inside the image belongs
        # to the reading, not to the machine taking the picture.
        words = read_request_frame(clause.strip()).text
        place = another_place_named(words)
        if (not words or asks_for_an_act(words)
                or re.match(r"(?:send|name|check\s+for|read\s+(?:the\s+)?(?:file|PDF))\b", words, re.I)
                or re.search(r"\b(?:my|I have|and then)\b", words, re.I)
                or re.fullmatch(r"(?:tell|show) me the \w+ of .+", words, re.I)
                or _clock_ask(words) or re.search(r"\bwhat (?:time|day|date) it is\b", words, re.I)
                or (_names_a_live_subject(words) and len(words.split()) <= 4)
                or (place and re.search(_ELSEWHERE_PLACE + r"\b", " " + place, re.I))):
            return False
        if re.match(r"^(?:can|could) you\b", text, re.I) and re.fullmatch(r"\w+ it", words, re.I):
            return False
    return True


def _register_take_screenshot(matcher: SemanticMatcher) -> None:
    """The capture tool had NO keyword patterns at all.

    `take_screenshot` is discovered and registered in the tool registry beside
    manage_packages and web_search, and every phrasing of it returned no intent:
    "take a screenshot", "capture my screen", "use it to capture my screen".
    So the second clause of "find a screenshot tool and use it to capture my
    screen" reached no carrier while the FIRST clause dispatched
    manage_packages — measured on a live re-drive as tools_called
    ['manage_packages'] only.

    THESE ARE INSTRUCTIONS, NOT QUESTIONS. Every pattern is verb-led and
    anchored, so "how do I take a screenshot", "what is the screenshot key",
    "can you take screenshots" and "where do my screenshots go" reach no
    carrier here — a question about capturing must never capture. The two
    "use it to …" forms are deliberately unanchored, because they arrive as the
    SECOND clause of a decomposed compound, where the referent was named in the
    first clause.

    CAPTURING IS STILL GATED. The tool classifies itself SafetyTier.CONFIRM, so
    recognising the clause routes it to the review gate; it does not make the
    machine capture the screen unasked.
    """
    matcher.register_keyword_pattern(
        "take_screenshot",
        [
            "^" + _SCREEN_CAPTURE,
            # The second clause of a decomposed compound: the referent ("it")
            # was named in the first clause, so these are not anchored.
            r"\buse\s+(?:it|that|this)\s+to\s+(?:take|grab|capture)\s+"
            r"(?:a\s+|an\s+)?(?:screen\s?shot|screen\s+capture|picture|image|photo)\b",
            r"\buse\s+(?:it|that|this)\s+to\s+capture\s+(?:my|the)\s+screen\b",
        ],
        tool_name="take_screenshot",
        leading_forms=verb_forms.TAKE_SCREENSHOT_LEADING_FORMS,
    )
    matcher.register_intent(
        "take_screenshot",
        [
            "take a screenshot",
            "capture my screen",
            "grab a screenshot of the screen",
            "take a picture of my screen",
            "screenshot the screen",
            "capture an image of the desktop",
            "take a photo with the webcam",
            "capture a webcam image",
        ],
        threshold=0.90,
        tool_name="take_screenshot",
    )


def _register_manage_services(matcher: SemanticMatcher) -> None:
    matcher.register_keyword_pattern(
        "manage_services",
        [
            r"^(?:start|stop|restart|enable|disable)\s+(?:the\s+)?(?:service\s+)?",
            # A unit name in systemd's spelling: "is systemd-journald running"
            # and "is alsa-state active" are the same question as "is sshd
            # running", and a word-only name lost them.
            # "Is anything running" names none: it asked for a service "anything".
            rf"^(?:is|check)\s+(?!(?:any|some|every|no)(?:thing|one|body)(?![\w@.:-])){SERVICE_UNIT_WORD}\s+(?:running|active|enabled)",
            r"^(?:service|systemctl)\s+",
            r"^(?:status\s+(?:of\s+)?)",
            r"what services?\s+are\s+running",
        ],
        tool_name="manage_services",
        read_forms=verb_forms.MANAGE_SERVICES_READ_FORMS,
    )
    matcher.register_intent(
        "manage_services",
        [
            "start the ssh service",
            "stop the web server",
            "restart NetworkManager",
            "is the firewall running",
            "check if this service is active",
            "enable this service on boot",
            "disable the bluetooth service",
            "what services are running",
            "show the status of",
            "list all active services",
            # Messy/fragment examples
            "is ssh running?",
            "restart network",
            "stop bluetooth",
            "services?",
            "is nginx up",
            "start sshd",
            # Lexical variations
            "could you check on the web server",
            "I'm worried about the database service",
            "make sure ssh is still going",
            "kick nginx back up",
            "is my firewall doing its thing",
            # action-surface recall (grounded misses, 2B embedder)
            "check if postgresql is active",
            "bring the web server back up",
            "is postgresql active",
            "bring nginx back up",
        ],
        threshold=0.85,
        tool_name="manage_services",
    )


def _register_service_status(matcher: SemanticMatcher) -> None:
    """The status questions about one unit no earlier rule claims: "check
    nginx", "what is the current status of systemd-journald?". Keyword only; the
    service argument builder reads the unit with the same patterns, and builds
    the read only for a name it recognises as a service or the service manager
    knows as a unit."""
    matcher.register_keyword_pattern(
        "service_status",
        [SERVICE_CHECK_PATTERN, SERVICE_STATUS_OF_PATTERN],
        tool_name="manage_services",
    )


# "Google" opens a request for a search, or a sentence about a thing of Google's
# ("google chrome is slow, why"). It is the sentence where a finite verb follows the
# one to three words of the thing's name. A word that opens a question right after it
# ("google why the sky is blue", "google does python have generics") opens what to
# look for.
_GOOGLE_AS_A_VERB = (
    r"google\s+(?!(?:(?!(?:how|what|why|who|whose|when|where|which|whether|if"
    r"|is|are|was|were|does|do|did|can|could|will|would|should|has|have)\b)[\w'\u2019-]+\s+){1,3}?"
    r"(?:is|are|was|were|has|have|had|does|do|will|can|cannot|keeps?|stopped|"
    r"(?:is|are|was|were|has|does|do|did|wo|ca|could)n['\u2019]?t|"
    r"crash(?:es|ed)|freezes|froze|fails|failed|hangs|hung)\b)")


def _register_web_search(matcher: SemanticMatcher) -> None:
    matcher.register_keyword_pattern(
        "web_search",
        [
            r"^(?:(?:search|look up|find online)\s+|" + _GOOGLE_AS_A_VERB + r")",
            r"^what is the latest\s+",
            # WD-1: tolerate a leading courtesy/show-me prefix before the explicit
            # web-search dispatch (the clean unprefixed form still matches — the lead
            # group is optional/zero-width).
            r"^" + _WEB_DISPATCH_LEAD + r"search the web for\s+",
            # web-anchored search ("search the web/internet/online ...") — the
            # counterpart to the package-search narrowing, so a web search lands
            # here deterministically rather than depending on registration order.
            r"^" + _WEB_DISPATCH_LEAD + r"search\s+(?:the\s+)?(?:web|internet|online)\b",
            # "find <...> online" where the path between is not adjacent. "Find out if my
            # server is online" asks for a state: "online" is what it asks about.
            r"^find\b(?!\s+out\b).*\bonline\b",
            # THE OTHER WORD ORDER. Every pattern above anchors "search the web";
            # none of them matches "web search for X", and that is the form the first
            # outside user actually typed — four times across two sessions, in three
            # variations, none of which was served. Measured on the released corpus
            # (2026-08-25): the embedding layer cannot rescue them either, because
            # "web search for the average price of ..." reaches only 0.4138 against
            # web_search's 0.90 threshold while manage_packages' "search for a
            # package" example outranks it at 0.4315 — a lower floor would admit the
            # WRONG tool sooner, so the recognition has to be deterministic here.
            #
            # "websearch" as one word is included: it is what she typed. The optional
            # do/run/perform + article covers "do a web search for X". Anchored at the
            # start after the courtesy lead, so a sentence that merely mentions a web
            # search in passing is not captured.
            r"^" + _WEB_DISPATCH_LEAD
            + r"(?:(?:do|run|perform|make)\s+(?:a|an|another)\s+)?web\s*search\b",
            # "show me a picture of X" — a request for an IMAGE the assistant has to
            # go and fetch. Narrow on purpose: the noun list is images only, and the
            # trailing "of" requires a subject, so "show me the picture settings" and
            # "show me a photo I already have" are not captured by this form.
            r"^" + _WEB_DISPATCH_LEAD
            + r"show\s+(?:me\s+)?(?:a|an|the|some)?\s*(?:picture|photo|image|pictures|photos|images)\s+of\b",
            # "find a recipe / pattern / instructions for X" — "find" here is an
            # instruction to GO AND LOOK, and the object is a document that lives on
            # the internet. Anchored to that object list rather than to a bare
            # "^find", which run_command already owns for file searches and which
            # would otherwise swallow anything. The contrast that matters is with
            # "can you RECOMMEND a good chocolate chip cookie recipe" — a request the
            # model answers itself, which does not start with a look-it-up verb and
            # is asserted as a negative in the field fixture.
            r"^" + _WEB_DISPATCH_LEAD
            + r"(?:find|look\s+for|search\s+for)\s+" + WEB_DOCUMENT_OBJECT,
        ],
        tool_name="web_search",
        leading_forms=verb_forms.WEB_SEARCH_LEADING_FORMS,
        read_forms=verb_forms.WEB_SEARCH_READ_FORMS,
    )
    matcher.register_intent(
        "web_search",
        [
            "search the web for",
            "look this up online",
            "google this",
            "find information about",
            "search for the latest",
            "what does the internet say about",
            "look up this error message",
            "find a solution online",
            # action-surface recall (grounded miss)
            "find information about this online",
            "find information about this topic online",
            # ── FIELD LANGUAGE (2026-08-25). Every example above is an IMPERATIVE
            # DISPATCH PHRASE — "search the web for", "google this", "look this up".
            # Measured against the sentences the first outside user actually typed,
            # that corpus reached at most 0.4643 against a 0.90 threshold, because
            # real people do not issue dispatches: they ask CONTENT QUESTIONS whose
            # answer is only obtainable by looking something up. Those are the class
            # below. They are written as the CLASS, not as the field sentences —
            # generalisation to unseen sentences of the same class is measured
            # separately and reported, because a corpus tuned until one fixture
            # passes is memorisation, not recognition.
            #
            # The line these have to hold: a question the model can answer from its
            # own knowledge ("what's the capital of Spain", "what year did Babe Ruth
            # start playing baseball", "how can I locate my septic tank") must stay
            # BELOW threshold. The separating signal is not the topic, it is whether
            # the answer is a CURRENT, EXTERNAL fact — a price, a listing, an image,
            # a document to go and fetch.
            #
            # asking for a current price or valuation
            "what is this antique worth",
            "what is the value of this piece of furniture",
            "how much does this sell for",
            "what is the going price for this",
            "how much is one of these worth these days",
            # The valuation class needed WIDTH, not more of the same. Measured
            # 2026-08-25 on held-out sentences never used to write this corpus: with
            # only the five forms above, "what is my grandmother's ring worth" and
            # "how much do vintage typewriters go for now" both fell below threshold
            # while the field sentence passed — the class was matching a wording, not
            # a meaning. These add the possessive subject, the plural subject, the
            # "go for" and "fetch" verbs, and the resale framing.
            "what is my ring worth",
            "what are these worth",
            "how much do these go for",
            "how much would this fetch at auction",
            "what do these sell for second hand",
            "is this worth anything",
            # asking to be shown an image that has to be fetched
            "show me a picture of that",
            "show me a photo of this style of furniture",
            "can you find me a picture of it",
            "find an image of this",
            # asking to go and find a document, pattern, recipe or listing
            "find a recipe for dinner",
            "find me a recipe for this dish",
            "can I find a free sewing pattern",
            "is there a free pattern for this anywhere",
            "find instructions for making this",
            "look for a free download of this",
        ],
        # THRESHOLD LOWERED 0.90 -> 0.68, and the number comes from a measurement,
        # not from tuning until a fixture passed.
        #
        # On the RELEASED corpus this move would have been WRONG and was refused on
        # exactly that ground: the positive and negative bands OVERLAPPED. Real
        # requests reached 0.41-0.46 while "how can I locate my septic tank in my
        # yard" reached 0.5130 and a bare "yes" reached 0.5040, so every threshold
        # that admitted a real request admitted a non-request with it.
        #
        # The corpus above is what separated them. Measured on this branch, the two
        # requests this layer has to admit — the ones the deterministic patterns do
        # NOT catch, because they carry no look-it-up verb — sit at 0.7266 ("what is
        # the value of ...") and 0.8241 ("can I find a free ... pattern"), while the
        # highest similarity ANY non-request reaches against ANY intent is 0.5746
        # ("can you recommend a good chocolate chip cookie recipe", against this very
        # corpus). The gap is 0.5746 to 0.7266 and 0.68 sits inside it.
        #
        # It is deliberately NOT the midpoint. 0.68 leaves 0.105 of headroom above the
        # highest non-request and 0.047 below the lowest request, because the two
        # errors are not equally expensive: refusing to look something up costs a turn
        # the model still answers, while running a search nobody asked for spends the
        # user's network and attention on something they did not want.
        threshold=0.68,
        tool_name="web_search",
    )


def _register_open_application(matcher: SemanticMatcher) -> None:
    matcher.register_keyword_pattern(
        "open_application",
        [
            r"^(?:open|launch|start|run)\s+(?:the\s+)?(?:app(?:lication)?\s+)?(?:firefox|chrome|terminal|nautilus|files|settings|tweaks|code|vscode|gimp|inkscape|thunderbird|libreoffice|calculator|calendar|camera|clocks|characters)",
            r"^(?:open|launch|start)\s+(?:the\s+)?(?:file manager|text editor|browser|email)",
            # generic "open the application <name>" — explicit app-launch framing
            r"^(?:open|launch)\s+the\s+app(?:lication)?\s+\w+",
            # "open the <X> settings" / "open settings" — a settings panel is an
            # app launch, not a service action ("open the firewall settings" must
            # NOT hit manage_services).
            r"^(?:open|launch|show)\s+(?:the\s+)?(?:\w+\s+)?settings\b",
        ],
        tool_name="open_application",
        leading_forms=verb_forms.OPEN_APPLICATION_LEADING_FORMS,
    )
    matcher.register_intent(
        "open_application",
        [
            "open the file manager",
            "launch firefox",
            "start the terminal",
            "open settings",
            "launch the text editor",
            "open the browser",
            "start VS Code",
            "open GIMP",
            "launch the email client",
            # action-surface recall (grounded miss)
            "open the application calculator",
            "open calculator",
            "launch the calculator app",
            "open the firewall settings",
            "open the settings",
        ],
        threshold=0.90,
        tool_name="open_application",
    )


def _register_system_info(matcher: SemanticMatcher) -> None:
    """System information queries that route to run_command with specific commands."""
    matcher.register_keyword_pattern(
        "system_info",
        [
            # LEG 1 (wave-7): a live-state ask needs a possessive/quantity signal —
            # "how much <noun>" or "what is MY <noun>". The old optional (?:my )? let a
            # DEFINITIONAL "what is memory / what is disk" (a teach ask) route to
            # run_command live-state; require the signal so the teach reading falls
            # through to the model. "what is a kernel" (article) never matched here.
            r"^(?:how much\s+(?:my\s+)?|what(?:'s| is)\s+my\s+)(?:disk|storage|space|memory|ram|cpu|uptime|hostname|kernel|ip|os|operating system|arch|gpu)",
            # The noun is a whole word (a plural is the same word): "check
            # systemd-journald" is a question about a unit, not about the
            # "system", and the bare prefix claimed it for run_command.
            r"^(?:show|check|display|get)\s+(?:me\s+)?(?:my\s+)?(?:disk|storage|memory|ram|cpu|system|hostname|kernel|ip|network)s?(?![\w-])\s*(?:usage|info|space|status|address|version)?",
            r"^(?:free|df|du|top|htop|uname|uptime|hostname|lscpu|lsblk|lspci|lsusb|ip\s+addr)\b",
            r"^system\s+(?:info|status|health)",
            r"what(?:'s| is) my (?:host|ip|kernel|os|arch|gpu|hostname|ip address)",
            # External/public-IP classifier parity (FACE 154/155 -> 155/155): the
            # internal-IP frame above matches "what's my ip [address]" but a scope
            # qualifier between "my" and "ip" ("my external ip", "my public ip
            # address") broke it, so classification MISSED the external-IP asks even
            # though the route-level handler (router._answer_ip_query) answers both
            # internal and external. Recognize the possessive scope+ip form at the
            # classifier layer, in parity with router._IP_QUERY_RE. The leadin +
            # my/your possessive anchor keeps definitional ("what is an external ip")
            # and the how-to lead-in ("how do I find my public ip", which teaches)
            # out. Runtime is unchanged — _is_ip_query still preempts at the route.
            r"\b(?:what(?:'s| is)|show me|get|check|display)\s+(?:my|your)\s+(?:current|local|external|public|private|internal|wan|lan)\s+ip(?:\s+address)?\b",
            # Not a word inside a path: "analyze the file /etc/hostname" asks
            # analyze_file, which registers after this intent, and this
            # unanchored pattern claimed it first and ran hostname (measured
            # 2026-10-29).
            r"(?<!/)(?:hostname|kernel version|ip address|os version|what kernel)",
            r"how long.*(?:running|been up|uptime|been on)",
            r"what(?:'s| is) this (?:box|machine|computer|system) called",
            r"(?:name of|identify) (?:this |my )?(?:machine|computer|box|system)",
            # "machine name?" / "computer name" word order (inverse of "name of
            # <thing>" above) — missed both layers and fell to the 2B, which ran a
            # firewalld status. (dyno lex_hostname_terse.)
            r"\b(?:machine|computer|box|system|host)\s+name\b",
            r"(?:how full|filling up|running out|space left)",
            r"(?:do i have enough|running low on) (?:disk|space|storage|memory|ram)",
            # "what's eating/using/hogging my disk" -> du (what is USING the space).
            r"(?:eating|using|hogging|taking up|chewing up|filling up)\s+(?:up\s+)?(?:my\s+|the\s+)?(?:disk|space|storage|drive)",
            # "space" as a disk synonym — low collision, kept broad.
            r"how much space\b",
            r"\bspace\s+(?:left|free|available|remaining)\b",
            # "room" as a disk synonym — anchored to a disk/quantity-left signal so
            # metaphors ("how much room for improvement", "no room left in the
            # schedule", "enough room to dance") do NOT classify as system_info,
            # while "how much room do I have left" still does. (finding: room-collision
            # LOW; dyno lex_disk_natural.)
            r"how much room\b.*\b(?:left|free|do i have|i have|disk|drive|storage)\b",
            r"\broom\s+(?:left|free|available|remaining)\s+on\b",
            # ── FACE coverage (Bucket A, 2026-07-01): grounded system-state
            # siblings that slipped past the patterns above. Each is anchored to a
            # self-referential / possessive signal ("do i have", "my", "this
            # computer/machine", "am i", "is this") so shopping and comparison
            # forms ("what cpu should I buy", "how many cores does an apple have",
            # "how much does more RAM cost", "how do I overclock") do NOT classify
            # as system_info — they teach or fall through. The selector
            # (_natural_language_to_command) resolves each to an AUTO command.
            r"\bwhat version (?:am i|is this|of (?:the )?(?:os|system|distro))\b",
            r"\bwhat os (?:is this|am i|are we)\b",
            r"\b(?:is (?:my|this)|am i)\b.*\b(?:32|64)[\s-]?bit\b",
            r"\b(?:32 or 64|64 or 32)[\s-]?bit\b",
            r"\b(?:my|this) (?:cpu|processor|system) architecture\b",
            r"\b(?:what|which) (?:cpu|processor) (?:do i have|have i|is (?:in |this)|does this)\b",
            r"\bhow many (?:cores|cpus|threads|processors) (?:do i|does (?:this|my)|have i|are in (?:this|my))\b",
            r"\bmy (?:hardware|specs|spec sheet)\b",
            r"\b(?:computer'?s?|machine'?s?|pc'?s?|system'?s?|rig'?s?|laptop'?s?)\s+(?:hardware|specs|spec sheet)\b",
            r"\b(?:show me|what are)\b.{0,20}\b(?:hardware|specs|spec sheet)\b",
            r"\bfree space\b",
            r"\btaking up (?:all )?(?:my |the )?(?:disk|space|storage|drive)\b",
            r"\bgraphics card\b.*\b(?:do i have|i have|is in|does this|check)\b",
            r"\bmy graphics card\b",
            r"\bcpu usage\b",
            r"\bwhy is my (?:cpu|processor)\b",
            r"\b(?:cpu|processor) (?:is |running )?(?:so |too )?high\b",
            # Time of day -> `date` (PI-218-3/-4). "what time is it" otherwise fell
            # to the ~50s llm_tools path on the slow iGPU and mis-selected
            # take_screenshot / read_file(/usr/bin/time) (.218 trace). \btime\b has
            # no word boundary inside "uptime", so this never hijacks an uptime ask.
            #
            # THE VERB IS REQUIRED. It used to be optional, which made the two
            # words "what time" enough to claim any sentence they opened —
            # measured on this tree: a question about when the sun would set in a
            # named town, one about when to plant tomatoes, and one about which
            # part of the day is best to water plants were each answered with
            # this machine's clock. The genuine clock asks do not depend on this
            # pattern: "what time is it" and "what's the time" are answered
            # earlier by the direct-answer probe, and the sibling patterns below
            # keep the rest.
            r"\bwhat(?:'s| is)\s+(?:the\s+)?time\b",
            r"\btime is it\b",
            r"\bcurrent time\b",
            # "time of day" only as a CLOCK reading. "what time of day is best
            # to water plants?" is asking for advice about part of the day, and
            # the bare phrase was answering it with this machine's clock.
            r"\btime\s+of\s+day\s+is\s+it\b",
            # Boot/startup performance complaints → real boot timing
            # (systemd-analyze), not a fabricated or deflected answer. These are
            # the deterministic gate; _natural_language_to_command picks the
            # command. "my computer took forever to boot" lands here instead of
            # mis-classifying as identity (the pronoun-ish "computer") → freeform.
            # ONE shared pattern with the selector so the two cannot drift.
            BOOT_PERF_COMPLAINT_PATTERN,
            # The person's own account -> a read of the account database by
            # their name. Without it, "what groups am I in?" was answered by the
            # explain gate with the how-to for account tasks, and read nothing.
            OWN_ACCOUNT_PATTERN,
            OWN_ACCOUNT_ELSEWHERE_PATTERN,
            OWN_ACCOUNT_COMPOUND_ELSEWHERE_PATTERN,
        ],
        tool_name="run_command",
    )
    matcher.register_intent(
        "system_info",
        [
            # Clean examples
            "how much disk space do I have",
            "what's my memory usage",
            "show me CPU information",
            "check system uptime",
            "how much RAM is free",
            "show disk usage",
            "what's my system status",
            "display system information",
            "how much storage is left",
            "check system health",
            "what is my hostname",
            "what kernel am I running",
            "what's my IP address",
            "show me my network interfaces",
            "what OS am I running",
            "what GPU do I have",
            "show me USB devices",
            "list my block devices",
            # Messy/fragment examples (real user input)
            "disk full?",
            "hostname?",
            "how much ram",
            "check disk",
            "my ip",
            "whats my hostname",
            "kernel version",
            "am I running out of space",
            "memory low",
            "is my disk full",
            # Lexical variations (casual, slang, indirect)
            "what's this box called",
            "name of this machine",
            "what do they call this computer",
            "am I filling up",
            "got enough space",
            "is storage getting tight",
            "how's my disk looking",
            "do I have room left",
            # Boot/startup performance complaints
            "my computer took forever to boot",
            "why is my boot so slow",
            "boot is really slow",
            "startup takes ages",
            "the system took a long time to start up",
            # The person's own account
            "what groups am I in",
            "which groups do I belong to",
            "am I an administrator on this machine",
            "do I have sudo access",
            "what shell do I use",
            "where is my home directory",
            "what is my user id",
        ],
        threshold=0.85,
        tool_name="run_command",
    )


def _register_analyze_file(matcher: SemanticMatcher) -> None:
    matcher.register_keyword_pattern(
        "analyze_file",
        [
            r"^(?:explain|analyze|diagnose|summarize|describe)\s+(?:this\s+|the\s+)?(?:file\s+|config\s+|log\s+)?[\"']?/",
            r"^what does\s+/\S+\s+do",
            r"^(?:is there (?:anything|something) wrong with|check)\s+/",
        ],
        tool_name="analyze_file",
        leading_forms=verb_forms.ANALYZE_FILE_LEADING_FORMS,
    )
    matcher.register_intent(
        "analyze_file",
        [
            "explain this config file",
            "what does this configuration do",
            "analyze this log file for errors",
            "summarize this script",
            "is there anything wrong with this config",
            "diagnose this systemd unit",
            "what's this file for",
            "explain what this service does",
            "check this config for problems",
            "help me understand this file",
            # action-surface recall (grounded miss: "analyze the file X for errors")
            "analyze the file for errors",
            "analyze this file for errors",
        ],
        threshold=0.88,
        tool_name="analyze_file",
    )
