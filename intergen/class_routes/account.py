"""The route of the person's own account: whether it may use sudo here, and
which groups it is in, from the account database, by the read and in the words
of the own-account question (router._own_account_command and
ConversationRouter._summarize_own_account), its Yes or No put into words.
Whether sudo asks for a password stands in rules that only root can read, and
is told as not read.
"""

from __future__ import annotations

from intergen import router as walk
from intergen.class_routes import asked
from intergen.intents import own_account_arm
from intergen.request_asked import asks_after_the_own_sudo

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
