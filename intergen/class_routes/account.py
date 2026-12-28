"""The route of the person's own account: whether it may use sudo here, and
which groups it is in, from the account database, by the read and in the words
of the own-account question (router._own_account_command and
ConversationRouter._summarize_own_account), its Yes or No put into words.
Whether sudo asks for a password stands in rules that only root can read, and
is told as not read.
"""

from __future__ import annotations

from os import getuid
from pathlib import Path
import re

from intergen import router as walk
from intergen.readings import accounts
from intergen.class_routes import asked
from intergen.intents import own_account_arm
from intergen.request_asked import asks_after_the_own_sudo

_ROOT = Path("/")
_ACCOUNTS = r"(?:local )?(?:user )?(?:accounts|logins|users)"
_USERS = asked.frames(
    _ACCOUNTS,
    r"who(?: else)? has (?:a |an )?(?:local )?(?:user )?(?:account|login){here}",
    r"who(?: else)? uses {machine}",
    r"who(?: else)? (?:can|could|may) (?:log|sign) in{here}",
    r"(?:which|what) (?:local )?users have (?:accounts|a login|an account){here}",
    r"(?:list|show|which|what) (?:the |all )?{thing}(?: are| exist)?{here}",
    r"how many {thing}(?: are(?: there)?| exist| do (?:i|we) have| does {machine} have)?{here}")
_MAY_SIGN_IN = re.compile(r"\b(?:can|could|may) (?:log|sign) in\b")
_GUEST = asked.frames(
    r"(?:a |any )?guest (?:user|login|account)", *asked.HAVE,
    r"are there (?:any )?guest (?:users|accounts|logins){here}")
_GROUPS = asked.frames(
    r"(?:this|my) (?:user|account|login)",
    r"(?:which|what) groups (?:is {thing} (?:in|a member of|part of)|does {thing} belong to){here}",
    r"list (?:the )?groups (?:for|of) {thing}{here}")


def _guest() -> str:
    result = accounts.read(_ROOT)
    if result["status"] != "ok":
        raise ValueError("unreadable accounts")
    if any(row["name"] == "guest" for row in result["readings"]):
        return ("This computer lists a local account named guest, but that alone doesn't show "
                "whether guests can sign in.")
    return "I found no local account named guest on this computer."


def _local_accounts(router, words: str) -> str | None:  # noqa: ANN001
    guest = _GUEST.fullmatch(words)
    users = guest or _USERS.fullmatch(words)
    if not users and not _GROUPS.fullmatch(words):
        return None
    stopped = asked.ran_nothing(router, "the local account records")
    if stopped:
        return stopped
    try:
        if guest:
            return _guest()
        if users:
            other = words.startswith("who else ")
            names = accounts.local_users(_ROOT, excluding=getuid() if other else None)
            if words.startswith("how many "):
                noun = "account" if len(names) == 1 else "accounts"
                return f"This computer has {len(names)} regular local user {noun}."
            if not names:
                return f"I found no {'other ' if other else ''}regular local user accounts."
            people = asked.listed([asked.quoted(name) for name in names])
            has = "has a regular local account" if len(names) == 1 else "have regular local accounts"
            # The list shows who has an account. Whether its password is locked, only root can read.
            limit = " An account can be locked, and I can't see that from here." if _MAY_SIGN_IN.search(words) else ""
            return f"{people} {has} here{' besides yours' if other else ''}.{limit}"
        groups = accounts.local_groups(_ROOT, getuid())
    except (OSError, ValueError, RuntimeError):
        if users:
            return "I couldn't read the local account list, so check Settings → System → Users."
        return "I couldn't read your local group memberships, so run `id` in a terminal to check them."
    listing = ", ".join(asked.quoted(name) for name in groups)
    return f"Your local group is {listing}." if len(groups) == 1 else f"Your local groups are {listing}."


_WITH_A_WORD = ("password", "passwordless", "typing", "nopasswd")
# Before "group" these name none: they judge one that the person has in mind.
_NAMES_NO_GROUP = frozenset("required needed necessary relevant appropriate suitable usual expected special specific "
                            "certain particular mentioned right correct proper".split())
# How the own-account answer opens, and how a route says the same.
_OPENINGS = (("Yes. The ", "Your account can use sudo: the "), ("No. The ", "By its groups your account cannot use sudo: the "))


def _of_the_account(router, question: str) -> str | None:  # noqa: ANN001
    """The answer to an own-account question, from the account database."""
    command = walk._own_account_command("admin")
    record = command and router._run_fixed_command(command)
    told = router._summarize_own_account(question, record) if record else None
    for opening, words in _OPENINGS:
        if told and told.startswith(opening):
            told = words + told.removeprefix(opening)
    return told


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    arm, group = own_account_arm(typed) or (None, None)
    if arm is None:
        local = _local_accounts(router, asked.in_short(typed))
        if local:
            return asked.answered(router, turn, local, "account")
    unnamed = arm == "named_group" and group.lower() in _NAMES_NO_GROUP
    if not unnamed and not (arm is None and asks_after_the_own_sudo(typed)):
        return None
    words, told = asked.said(typed), asked.ran_nothing(router, "your account's groups")
    if told is None and unnamed:
        groups = _of_the_account(router, "what groups am I in?")
        told = groups and f"Which group do you mean by “{group}”? {groups}"
    elif told is None:
        told = _of_the_account(router, "am I an admin?")
        if told and asked.holds(words, _WITH_A_WORD):
            told = ("Whether sudo asks you for your password I have not read: that stands in this machine's sudo "
                    "rules, which only root can read. As InterGenOS ships them, sudo asks for it. `sudo -k -n true` in "
                    "a terminal shows it: it ends without a word where none is asked for, and says that a password "
                    f"is required where one is. {told}")
        elif told and asked.holds(words, ("need sudo", "need root")):
            told += (" What you need it for I cannot tell from your message: a change to the system needs it "
                     "(packages, services, files outside your home), and your own files and a look around do not.")
    return told and asked.answered(router, turn, told, "account")
