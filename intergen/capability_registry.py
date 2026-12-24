# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The single, interface-aware source of truth for InterGen's own capability facts.

Why this exists (the capability single-source)
----------------------
Three separate places told the user (or told the MODEL, so it could tell the
user) what InterGen can do, and each kept its OWN hand-written copy of the facts:

  * the router's tool-capability answers ("can you manage services?") — the human
    phrase per tool lived inline in ``router._TOOL_CAP_Q_SPECS``;
  * the model's system-prompt capability guard — the privileged-action + package-
    manager facts lived inline in ``persona.SYSTEM_CAPABILITY_GUARD``;
  * the web review card — the concrete package-update command lived inline in
    ``web_server._card_action_description``.

Three copies of the same facts drift: one says ``pkm sync``, another still says
``pkm update``; one lists a tool the other has dropped. When a capability ANSWER
and the model's system PROMPT disagree, the user is told two different truths
about the same machine — exactly the incoherence the web review-gate work is
closing. This module is the ONE place those facts live; every surface reads from
here, so they cannot diverge, and a drift-guard test pins the router's phrase
table to this table.

Grounding discipline
--------------------
PRESENCE (does a tool exist?) and GATED-ness (does it reach the consent gate?)
are NOT stored here — they are read live from the tool registry / each tool's
declared SafetyTier at answer time (see ``router._answer_tool_capability`` /
``_tool_is_consent_gated``), so this file can never over- or under-promise the
real dispatch posture. What lives here is the user-LANGUAGE layer: the plain
phrase for each capability, the package-manager command names, and the assembled
system-prompt facts — the wording, not the truth of presence.

Interface awareness
-------------------
The consent SURFACE genuinely differs by interface — the web UI renders a review
CARD, a console/desktop turn renders a confirmation PROMPT — so the "you'll be
asked first" tail is a real per-interface fact, exposed through
``confirmation_tail(interface)``. The capability set itself does not differ by
interface (the same tools dispatch through the same authorization boundary),
which this file states plainly rather than inventing a difference that isn't
there.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

# ── Package-manager command facts, read from the package tool's own builder ──
# The model is told what the package tool's update action RUNS, so the guard,
# the review card and the handoff describe one act: they are the command lines
# manage_packages.build_commands returns for an update, with pkm named as a
# person types it. (These were hand-written: "pkm sync && pkm upgrade", a pair
# the tool never ran — it built `pkm update`, a refresh only — and whose bare
# `pkm upgrade` pkm itself refuses.)
def _update_commands(package: str = "") -> list[str]:
    from intergen.tools.manage_packages import ManagePackagesTool
    arguments = {"action": "update", "package": package} if package else {
        "action": "update"}
    commands = ManagePackagesTool().build_commands(arguments, pkm="pkm")
    return [" ".join(argv) for argv in commands or ()]


PKM_INDEX_REFRESH_CMD, PKM_UPGRADE_CMD = _update_commands()
# The upgrade of one named package, the placeholder standing for its name.
_PKM_REFRESH_ONE_CMD, PKM_UPGRADE_ONE_CMD = _update_commands("<package>")
# The update's command lines, in run order, as one line.
PKM_UPDATE_COMMAND = f"{PKM_INDEX_REFRESH_CMD} && {PKM_UPGRADE_CMD}"

# ── The canonical user-language phrase for each user-facing capability ──
# ORDER MATTERS for the router's first-match spec table: verb+object
# disambiguators are sequenced (open-a-file → read_file before open_application;
# read-a-pdf → analyze_file before read_file), so this is an ordered tuple, not a
# dict. The router pairs each phrase with its detection regex; the PHRASE is
# owned here.
#
# Each phrase states the tool's real REACH, read from its execute: a reading
# tool reads as the person's own account (it runs in their session, never
# escalated); open_application launches as the person; run_command never runs
# sudo (a refused command); write_file never writes the protected set. A phrase
# that drops its reach answers a narrower question ("can you read another
# user's files?") with a yes the code path cannot keep.
TOOL_CAPABILITY_PHRASES: tuple[tuple[str, str], ...] = (
    ("manage_services", "start, stop, and restart system services"),
    ("open_application", "open apps and programs as you, in your own session"),
    ("read_file", "read files your own account can read"),
    ("analyze_file", "analyze files your own account can read, like images, "
                     "PDFs, and documents"),
    ("write_file", "create, write, and edit files, never the protected system "
                   "files (accounts, passwords, sudoers and the boot files) or "
                   "InterGen's own"),
    ("manage_packages", "install, remove, and update software packages"),
    ("run_command", "run terminal commands, never through sudo"),
    ("take_screenshot", "take a screenshot of your screen"),
)

# ── A question narrower than the phrase: its qualifier, answered by the reach ──
# "can you read files as root?" is not "can you read files?". The stage that
# answers capability questions drops nothing it was asked: a qualifier the
# tool's reach decides is answered with that reach, never with the bare yes.
# The order is the precedence when a question carries more than one.
_QUALIFIERS: tuple[tuple[str, "re.Pattern[str]"], ...] = ()


def _qualifier_patterns() -> tuple[tuple[str, "re.Pattern[str]"], ...]:
    import re
    return (
        ("protected", re.compile(
            r"/etc/(?:passwd|shadow|group|gshadow|sudoers)\b|/boot\b|"
            r"\bsystem\s+(?:settings\s+|config(?:uration)?\s+)?files?\b",
            re.IGNORECASE)),
        ("root", re.compile(
            r"\b(?:as|with|using|via|through)\s+(?:root|sudo|superuser)\b|"
            r"\b(?:owned\s+by|belonging\s+to)\s+root\b|\broot[-\s]owned\b|"
            r"\bsudo\b", re.IGNORECASE)),
        ("other_account", re.compile(
            r"\b(?:another|other|a\s+different)\s+(?:user|account|person)"
            r"(?:s|'s|’s)?\b|\bsomeone\s+else(?:'s|’s)?|"
            r"\bas\s+(?:another|a\s+different)\s+(?:user|account)\b",
            re.IGNORECASE)),
        ("without_asking", re.compile(
            r"\bwithout\s+(?:first\s+)?(?:asking|checking|confirming|"
            r"permission|approval|consent|my\s+(?:permission|approval|consent|"
            r"ok|okay))\b|\bon\s+your\s+own\b|\bby\s+yourself\b|"
            r"\bautomatically\b", re.IGNORECASE)),
    )


_READ_REACH = {
    "root": ("No — I {verb} files as your own account, never as root, so a "
             "file only root can read stays closed to me."),
    "protected": ("Only the ones your own account can read — I {verb} files as "
                  "you, never as root, so a file like /etc/shadow stays closed "
                  "to me."),
    "other_account": ("Only where that account's permissions let yours read "
                      "them — I {verb} files as your own account, never as "
                      "anyone else."),
    "without_asking": ("Yes — {verbing} a file your own account can read needs "
                       "no confirmation."),
}
_APPROVAL = "through the system's administrator approval prompt"
_REACH_ANSWERS: dict[str, dict[str, str]] = {
    "read_file": {k: v.format(verb="read", verbing="reading")
                  for k, v in _READ_REACH.items()},
    "analyze_file": {k: v.format(verb="analyze", verbing="analyzing")
                     for k, v in _READ_REACH.items()},
    "open_application": {
        "root": "No — I open apps as you, in your own session, never as root.",
        "other_account": "No — I open apps only as you, in your own session.",
        "without_asking": "Yes — opening an app needs no confirmation.",
    },
    "write_file": {
        "protected": ("Not the protected ones: I never write the accounts, "
                      "passwords, sudoers or boot files, or InterGen's own, "
                      "even with your approval. Other system files only after "
                      f"you approve the change {_APPROVAL}."),
        "root": (f"Only after you approve the change {_APPROVAL} — never "
                 "through sudo, and never the protected system files."),
        "other_account": (f"Only after you approve the change {_APPROVAL}, and "
                          "never the protected system files."),
        "without_asking": "No — every write waits for your approval first.",
    },
    "run_command": {
        "root": ("I never run sudo. A command that needs administrator rights "
                 "runs only after you approve it through the system's own "
                 "authorization prompt."),
        "other_account": ("No — I never run a command as another account; su, "
                          "runuser and sudo are refused."),
        "without_asking": ("Only a read-only command runs without a "
                           "confirmation; any command that changes something "
                           "waits for your approval first."),
    },
    "manage_packages": {
        "root": f"Yes — {_APPROVAL}, never through sudo.",
        "without_asking": ("No — every install, removal or update waits for "
                           "your approval first."),
    },
    "manage_services": {
        "root": f"Yes — {_APPROVAL}, never through sudo.",
        "other_account": ("No — I manage the system's services, not another "
                          "account's own."),
        "without_asking": ("No — every start, stop or restart waits for your "
                           "approval first."),
    },
    "take_screenshot": {
        "other_account": "No — only your own screen.",
        "without_asking": "No — a screenshot waits for your approval first.",
    },
}


# ── Another account's files: this machine's home modes, read when asked ────
# A reading tool reads as the person's own account, so whether it reads another
# account's file is that file's own permissions, and first the mode of the home
# it sits in. Like a tool's presence, the modes are read from this machine
# when the question is asked, never stored: at the shipped defaults (UMASK
# 022 and no HOME_MODE in /etc/login.defs) a new home is created 755, open
# to other accounts, and a home its owner closed is not. Never a claim that
# another account's files are private: that is each file's mode, and the
# answer says it.
HOME_ROOT = Path("/home")
LOGIN_DEFS = Path("/etc/login.defs")
_READING_TOOLS = ("read_file", "analyze_file")
_NAMED_HOMES = 6


def _person_uid() -> int:
    """The account the reading tools act as: the daemon's own."""
    return os.getuid()


def _mode_reading(mode: int, *, short: bool = False) -> str:
    """What a directory's mode means for an account that neither owns it nor
    shares its group."""
    if mode & 0o005 == 0o005:
        return "open to other accounts" + ("" if short else (
            ": its files are readable to yours unless their owner closed "
            "them"))
    if mode & 0o001:
        return "unlisted to other accounts" + ("" if short else (
            ", though a file in it named exactly is readable where that file "
            "allows"))
    if mode & 0o004:
        return "listed but closed to other accounts"
    return "closed to other accounts"


def _new_home_mode() -> "tuple[int, str] | None":
    """The mode a new home is created with here and where it comes from, as
    this machine's /etc/login.defs documents useradd reads it: HOME_MODE, or
    else 0777 less UMASK. None when the file cannot be read or sets neither. A
    key set twice: the later line."""
    import re
    try:
        text = LOGIN_DEFS.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    found = dict(re.findall(
        r"(?m)^[ \t]*(HOME_MODE|UMASK)[ \t]+([0-7]{3,4})\b", text))
    if "HOME_MODE" in found:
        return (int(found["HOME_MODE"], 8) & 0o777,
                f"HOME_MODE {found['HOME_MODE']} in {LOGIN_DEFS}")
    if "UMASK" in found:
        return (0o777 & ~int(found["UMASK"], 8),
                f"no HOME_MODE in {LOGIN_DEFS}, UMASK {found['UMASK']}")
    return None


def other_account_homes_fact() -> str:
    """The homes of the other accounts on this machine and what each one's
    mode means for them, and the mode a new home is created with, read now."""
    try:
        entries = sorted(HOME_ROOT.iterdir())
    except OSError as exc:
        homes = (f"I could not read {HOME_ROOT} here "
                 f"({exc.strerror or exc}) to tell you its homes' modes.")
    else:
        others: list[str] = []
        for entry in entries:
            try:
                st = entry.lstat()
            except OSError as exc:
                others.append(f"{entry}'s mode could not be read "
                              f"({exc.strerror or exc})")
                continue
            if stat.S_ISDIR(st.st_mode) and st.st_uid != _person_uid():
                mode = st.st_mode & 0o777
                others.append(f"{entry} is {mode:03o}, {_mode_reading(mode)}")
        if not others:
            homes = (f"No other account has a home under {HOME_ROOT} on this "
                     "machine right now.")
        else:
            named = others[:_NAMED_HOMES]
            more = len(others) - len(named)
            homes = ("On this machine, " + "; ".join(named)
                     + (f"; and {more} more" if more else "") + ".")
    new = _new_home_mode()
    if new is None:
        return homes
    mode, source = new
    return (f"{homes} A new home here is created {mode:03o} ({source}), "
            f"{_mode_reading(mode, short=True)}.")


def reach_answer(tool_name: str, question: str) -> str | None:
    """The answer to a capability question whose qualifier the tool's reach
    decides ("as root", "another user's", "without asking", a protected
    path), or None when the question carries none the tool's reach speaks to
    (the bare answer, which states the reach in its phrase, stands). A reading
    tool's answer about another account's files carries this machine's home
    modes, read when the question is asked."""
    global _QUALIFIERS
    if not _QUALIFIERS:
        _QUALIFIERS = _qualifier_patterns()
    answers = _REACH_ANSWERS.get(tool_name, {})
    # A question that repeats the phrase asks for the phrase's own reach: its
    # words are no qualifier of their own.
    asked = (question or "").lower().replace((phrase(tool_name) or "").lower(), " ")
    for qualifier, pattern in _QUALIFIERS:
        if qualifier in answers and pattern.search(asked):
            if qualifier == "other_account" and tool_name in _READING_TOOLS:
                return f"{answers[qualifier]} {other_account_homes_fact()}"
            return answers[qualifier]
    return None

_PHRASE_BY_TOOL = dict(TOOL_CAPABILITY_PHRASES)


def phrase(tool_name: str) -> str | None:
    """The canonical user-language phrase for a capability, or None if the tool
    has no registered phrase (a capability question about it falls through to the
    normal path rather than answering with an invented phrase)."""
    return _PHRASE_BY_TOOL.get(tool_name)


def confirmation_tail(interface: str | None = None) -> str:
    """The 'you'll be asked first' tail for a consent-gated capability answer,
    phrased for the interface that will actually ask. Web renders a review CARD;
    console/desktop renders a confirmation PROMPT — a real per-interface fact, so
    the answer names the surface the user will really see. Unknown/None →
    the neutral phrasing (true on every interface)."""
    if interface == "web":
        return " — you'll get a review card to approve before I make any change"
    return " — you'll get a confirmation prompt before I make any change"


# ── The account the assistant acts as, and the step a privileged act takes ───
# The base prompt states the assistant's reach in this sentence on every path
# (persona.AGENCY). It said "You have full access to this machine", which the
# model repeated as root access beside the capability guard that says
# otherwise, and no request named the account the acts run as, so answers
# invented one. Read from how the acts run: the assistant is a user unit of
# the person's own session (intergen/data/intergen.service), so its tools act
# as that account; a privileged act starts through pkexec, which waits on the
# system's authorization prompt (tool_registry._PKEXEC_RUNNER_PATH); and
# run_command never runs sudo.
ACTING_ACCOUNT_FACT = (
    "Your tools act as the user's own account, in their session; a privileged "
    "action (an install, an update, a service change, a system file) runs as "
    "root only after the user approves it through the system's own "
    "authorization prompt, never through sudo.")


# ── sudo on this machine, beside the assistant's own path ──────────────────
# Two truths, both about this machine. sudo is installed: the core package
# ships /usr/bin/sudo setuid root and the rule "%wheel ALL=(ALL) ALL" in
# /etc/sudoers.d/00-sudo (packages/core/sudo/build.sh), so in a terminal a
# member of the wheel group runs a command as root with sudo and their own
# password. The assistant never runs it: run_command refuses it as a blocked
# command (safety._BLOCKED_COMMANDS), and a privileged act it carries out
# starts on the system's own authorization prompt (ACTING_ACCOUNT_FACT). The
# guard stated the second truth alone ("NEVER tell the user to use `sudo`"),
# and asked "can I use sudo in a shell script?" the 9B answered "No — `sudo`
# isn't part of InterGenOS and won't work here." (2026-11-03). Whether sudo is
# installed is read from this machine when it is asked, as a tool's presence
# is, never stored.
SUDO_PATH = Path("/usr/bin/sudo")


def sudo_installed() -> bool:
    """Whether the sudo program is installed here: an executable file at the
    path the core package installs it to."""
    return SUDO_PATH.is_file() and os.access(SUDO_PATH, os.X_OK)


#: The guard's sentence of the first truth, carried while sudo is installed.
SUDO_GUARD_FACT = (
    "- `sudo` IS installed on this system: in a terminal, and in a script run "
    "from one, a member of the wheel group runs a command as root with "
    "`sudo <command>` and their own password. "
    "It normally asks for the invoking user's own password. "
    "Successful authentication is cached for about five minutes per terminal "
    "by default; sudoers can change that timeout. "
    "Wheel membership alone does not remove the password prompt. "
    "Passwordless sudo needs an explicit `NOPASSWD` rule, which an "
    "administrator configures with `visudo`. "
    "When the user asks about using `sudo` themselves, answer from this fact: "
    "never say `sudo` is missing, is not part of the system or does not work, "
    "and never say they never type it.\n")


def sudo_fact_for_the_person() -> str:
    """Both truths told to the person, with sudo's presence read now: the
    delivered-text screen's line in place of a draft that said sudo is
    absent (safety.screen_sudo_absence_claim)."""
    own = ("I never run sudo myself: a privileged change I make for you waits "
           "on the system's own authorization prompt.")
    if not sudo_installed():
        return f"sudo is not installed on this machine ({SUDO_PATH} is not there). {own}"
    return ("`sudo` is installed here and works: in a terminal, a member of the "
            "wheel group runs a command as root with `sudo <command>` and their "
            f"own password. {own}")


def capability_facts_for_the_person() -> str:
    """The guard's facts told to the person, from the same constants: the
    claim screen's fallback on a turn about the machine's own authority, where
    a bare "nothing was dispatched" would remove a false claim and leave the
    question unanswered."""
    return (
        "I have not run anything for this request. What is true about what I can do "
        "here: I can carry out privileged, system-changing actions (updates, "
        "service changes, installs), each one only after you approve it "
        "through the system's own authorization prompt; I never use sudo. "
        f"Updating the system runs `{PKM_INDEX_REFRESH_CMD}`, which refreshes "
        f"the package index, and then `{PKM_UPGRADE_CMD}`, which upgrades every "
        "installed package that has a newer signed build. A 'privileged' "
        "notice is that approval step, not a refusal. If you'd like me to do "
        "something, tell me and I'll ask you to confirm first.")


def build_system_capability_guard(interface: str | None = None) -> str:
    """Assemble the model's system-prompt capability guard from the SAME facts the
    router answers with, so the model and the deterministic answers speak one
    voice (the capability single-source). Injected on a system-category turn on the locked-floor lane to
    keep a small model from inventing `sudo` folklore and false capability-denial.

    The package-manager command names come from the shared constants above, so a
    change to the canonical commands updates the guard, the router answers, and
    the web card together. `interface` is accepted for future per-interface
    phrasing; the capability FACTS are identical across interfaces (same tools,
    same authorization boundary), which is stated rather than faked."""
    return (
        "IMPORTANT — the true facts about your OWN capabilities on this "
        "system; answer within them and do not contradict or embellish them:\n"
        "- You CAN carry out privileged, system-changing actions (updates, "
        "service changes, installs). They are dispatched through the system's "
        "own authorization prompt, and you never use `sudo` yourself — NEVER "
        "tell the user to type `sudo` for an action you carry out, and NEVER "
        "say you cannot run commands or act on the system directly.\n"
        + (SUDO_GUARD_FACT if sudo_installed() else "") +
        # The sentence an answer about an update echoes names the step in
        # itself: with it in the first fact alone, the 9B answered "You just
        # ask, and I run it." (3 of 3, 2026-10-29).
        f"- The package manager is pkm. Updating the system, dispatched "
        "through the system's own authorization prompt, runs "
        f"`{PKM_INDEX_REFRESH_CMD}`, which refreshes the package index, and then "
        f"`{PKM_UPGRADE_CMD}`, which upgrades every installed package that has "
        "a newer signed build and leaves held packages and the kernel "
        "(linux-kernel) as they are; updating one named package runs "
        f"`{_PKM_REFRESH_ONE_CMD}` and then `{PKM_UPGRADE_ONE_CMD}` the same "
        "way. In a terminal pkm refuses them without sudo: `sudo pkm install <name>`. "
        "Invent no other commands or mechanisms.\n"
        "- A 'privileged' or 'state-changing' notice is the confirmation and "
        "authorization step that runs BEFORE such an action — it is NOT a "
        "refusal, an error, or an inability, and it does not mean the system "
        "is in a special 'privileged mode'.\n"
        "Answer the question truthfully within these facts; if unsure of a "
        "specific detail, say so plainly rather than guessing."
    )
