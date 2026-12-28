# SPDX-License-Identifier: GPL-3.0-or-later
"""A new user's questions should reach the right guide and leave other subjects alone."""
from pathlib import Path

import pytest

from intergen.howto import HowtoCorpus


@pytest.fixture(scope="module")
def corpus():
    return HowtoCorpus(data_dir=Path(__file__).resolve().parents[1] / "data/howto", embedder=None)


def _entry(corpus, question):
    entry, _ = corpus.retrieve(question)
    return entry.id if entry else None


def _check(corpus, key, expected, questions, others):
    entries = {item.id: item for item in corpus._entries}
    assert key in entries
    entry = entries[key]
    for word in expected:
        assert word.casefold() in entry.answer.casefold(), (key, word)
    for text in questions:
        assert text.casefold() not in {t.casefold() for t in entry.triggers}
    missed = [(q, _entry(corpus, q)) for q in questions if _entry(corpus, q) != key]
    taken = [q for q in others if _entry(corpus, q) == key]
    assert not (missed or taken), (key, missed, taken)


ACCOUNTS_OTHERS = (
    "reset my wireless password",
    "which password did i use last time",
    "are there any security updates",
    "is ssh running right now",
    "how do i change the login screen picture",
    "i want to remove a local user",
    "please generate a strong password for me",
    "delete my email account",
    "tell me the root of 81",
    "what is a standard keyboard layout",
)


@pytest.mark.parametrize("key, expected, questions", [
    ("users-groups-password", ("passwd", "Settings",), (
        "how do I change my own account password",
        "how can I reset my own login password",
        "how do I change my password here",
    )),
    ("user-how-do-i-change-the-root-password", ("sudo passwd root", "SSH",), (
        "how can I change the root password",
        "how do I reset the root password here",
        "how do I set the root password on this computer",
    )),
    ("users-admin-account", ("Administrator", "wheel",), (
        "what's the difference between a standard user and an administrator",
        "what does an administrator account mean",
        "how is an admin user different from a regular user",
    )),
    ("user-what-is-sudo", ("sudo", "password",), (
        "what does sudo mean when installing software",
        "what is sudo for when I install an app",
        "what is sudo on this computer",
    )),
    ("users-password-manager", ("Firefox", "password",), (
        "does Firefox save my passwords",
        "does my web browser save passwords",
        "where are passwords saved in Firefox",
    )),
    ("terminal-sudo-no-update", ("sudo --no-update", "cached",), (
        "what does the --no-update option do in sudo",
        "what does sudo --no-update mean",
        "what is the sudo no-update option",
    )),
])
def test_accounts_guidance(corpus, key, expected, questions):
    _check(corpus, key, expected, questions, ACCOUNTS_OTHERS)


def test_account_password_cannot_become_a_root_password(corpus):
    for who in ("my own account", "my login", "my personal account"):
        assert _entry(corpus, "reset the password on " + who) != "user-how-do-i-change-the-root-password"
    assert _entry(corpus, "how do I change my password") == "users-groups-password"
    assert _entry(corpus, "how do I change the root password") == "user-how-do-i-change-the-root-password"
