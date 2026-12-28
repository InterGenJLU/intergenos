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
_HERE = r"(?: here| on (?:this|my|the) (?:computer|machine|laptop|pc|system|box))?"
_USERS = re.compile(
    r"(?:who(?P<other> else)? has (?:an |a local )?account"
    r"|(?:which|what) (?:local )?users have accounts"
    r"|(?:list|show|which|what) (?:the |all )?(?:local )?(?:user )?accounts(?: are)?)" + _HERE)
_LOGIN = r"(?:this|my) (?:login|account)"
_ADMIN = re.compile(
    rf"(?:does {_LOGIN} have admin(?:istrator)? (?:rights|privileges|access|permissions)"
    rf"|is {_LOGIN} an admin(?:istrator)?|is this an admin(?:istrator)? account)" + _HERE)
_GROUPS = re.compile(
    rf"(?:(?:which|what) groups (?:is {_LOGIN} in|does {_LOGIN} belong to)"
    rf"|list (?:the )?groups for {_LOGIN})" + _HERE)


def _local_accounts(router, words: str) -> str | None:  # noqa: ANN001
    users = _USERS.fullmatch(words)
    admin = _ADMIN.fullmatch(words)
    if not users and not admin and not _GROUPS.fullmatch(words):
        return None
    stopped = asked.ran_nothing(router, "the local account records")
    if stopped:
        return stopped
    try:
        if users:
            other = users["other"]
            names = accounts.local_users(_ROOT, excluding=getuid() if other else None)
            if not names:
                return f"I found no {'other ' if other else ''}regular local user accounts."
            people = asked.listed([asked.quoted(name) for name in names])
            has = "has a regular local account" if len(names) == 1 else "have regular local accounts"
            return f"{people} {has} here{' besides yours' if other else ''}."
        groups = accounts.local_groups(_ROOT, getuid())
    except (OSError, ValueError, RuntimeError):
        if users:
            return "I couldn't read the local account list, so check Settings → System → Users."
        return "I couldn't read your local group memberships, so run `id` in a terminal to check them."
    if admin:
        membership = "is in" if "wheel" in groups else "is not in"
        return f"Your account {membership} wheel, the local administrators’ group on InterGenOS."
    listing = asked.listed([asked.quoted(name) for name in groups])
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
