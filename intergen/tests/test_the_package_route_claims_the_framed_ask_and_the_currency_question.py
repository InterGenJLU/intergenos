# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The package route claims the framed ask, the roll-back, the currency
question and "bring it up to date".

Measured on the 2B and at the keyword stage before this change:

  * "I'd like you to help me install nginx please" reached no rule on the
    locked floor, and the model gave instructions for an act the package
    route carries out: the frame ahead of the verb was not read.
  * "roll back htop" and "downgrade htop" were the model's to act on; pkm has
    no roll-back command, and the machine's record (pkm's history and its
    rollback cache) answers what can be put back.
  * "bring htop up to date" was not routed, and "is htop up to date?" was
    answered by no rule: its answer is the installed record against the
    package index, never the installed record alone.

THE TEST THAT FINDS THIS CLASS: each ask, as the person writes it, through the
keyword stage of the router the daemon builds (no embedder, the locked floor,
a registry that records each call and runs none), and through the whole route
for the framed ask; pkm's record is a record of the case's own at its one
boundary (package_questions.PackageRecord), so nothing of this machine is
read.
Each ask must reach the call or the code-owned answer it names; the questions
and the other objects beside them stay where they were.
"""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    from intergen import package_questions
except ImportError:  # the tree before the change: each cell fails on its own
    package_questions = None
from intergen.tests.test_the_keyword_builders_hand_each_tool_its_object import (
    _no_wiki_index, stage)  # noqa: F401


class _Record:
    """pkm's record of a machine, as a case writes it."""

    def __init__(self, installed=None, history=(), listed=None,
                 index_error="", copies=(), cache_error=""):
        self._installed = dict(installed or {})
        self._history = list(history)
        self._listed = dict(listed or {})
        self._index_error = index_error
        self._copies = list(copies)
        self._cache_error = cache_error

    def installed(self, name):
        return self._installed.get(name)

    def history(self, name):
        return [row for row in self._history
                if not name or row["package_name"] == name]

    def index_entry(self, name):
        if self._index_error:
            raise package_questions.RecordUnreadable(self._index_error)
        return self._listed.get(name)

    def rollback_copies(self, name):
        if self._cache_error:
            raise package_questions.RecordUnreadable(self._cache_error)
        return [copy for copy in self._copies if copy[2].name.startswith(
            f"{name}-")]


def _release(version, release=1, install_date="2026-10-26"):
    return {"version": version, "release": release,
            "install_date": install_date}


def _upgrade(name, old, new, day="2026-10-30"):
    return {"operation": "upgrade", "package_name": name, "old_version": old,
            "new_version": new, "timestamp": f"{day}T09:00:00",
            "success": True, "method": "archive"}


ROLLBACK_DIR = Path("/var/cache/pkm/rollback")


def _asked(stage_, request_, record):
    router, calls, _launcher = stage_
    calls.clear()
    router._pkm_record = record
    result = router._try_keyword_match(request_)
    return result, list(calls)


def _answered_in_code(result, calls):
    assert calls == [], calls
    assert result.handled and result.source == "keyword", result
    assert not result.used_llm
    assert result.answer_linkage.kind == "code"
    assert result.answer_linkage.renderer == "pkm_record"
    return result.text


# ── (1) the framed install and removal ──────────────────────────────────────

FRAMED = [
    ("I'd like you to help me install nginx please",
     {"action": "install", "package": "nginx"}),
    ("help me install nginx", {"action": "install", "package": "nginx"}),
    ("can you please help me install nginx",
     {"action": "install", "package": "nginx"}),
    ("I would like to install gimp", {"action": "install", "package": "gimp"}),
    ("I want to install htop", {"action": "install", "package": "htop"}),
    ("I'd like you to help me remove steam please",
     {"action": "remove", "package": "steam"}),
    ("help me uninstall vlc", {"action": "remove", "package": "vlc"}),
    ("please help me remove the package vim",
     {"action": "remove", "package": "vim"}),
]


@pytest.mark.parametrize("request_,arguments", FRAMED,
                         ids=[f[0] for f in FRAMED])
def test_a_framed_install_or_removal_reaches_the_package_route(
        stage, request_, arguments):
    router, calls, _launcher = stage
    if arguments["action"] == "remove":
        router._pkm_record = _Record(installed={arguments["package"]: _release("1.0")})
    router._turn_typed_text = request_  # the turn's text as typed, as a routed turn holds it
    result = router._try_keyword_match(request_)
    assert result.handled and result.source == "keyword", result
    assert not result.used_llm
    assert calls == [("manage_packages", arguments)]


def test_the_framed_ask_of_the_finding_reaches_its_card_through_the_route(
        stage):
    router, calls, _launcher = stage
    router.route("I'd like you to help me install nginx please")
    assert calls == [("manage_packages",
                      {"action": "install", "package": "nginx"})]


@pytest.mark.parametrize("request_", [
    "how do I install nginx?",
    "help me understand nginx",
    "I'd like to know how to install nginx",
    "can you help me decide whether to install nginx",
    "help me install",
])
def test_a_question_or_another_ask_behind_a_frame_stages_no_package_act(
        stage, request_):
    router, calls, _launcher = stage
    router._try_keyword_match(request_)
    assert not [args for name, args in calls if name == "manage_packages"
                and args.get("action") in ("install", "remove")], calls


# ── (2) the roll-back and the downgrade ─────────────────────────────────────

ROLLBACK_FORMS = ["roll back htop", "rollback htop", "downgrade htop",
                  "downgrade htop to the previous version",
                  "roll htop back", "roll back htop please",
                  "Roll back the htop package."]


@pytest.mark.parametrize("request_", ROLLBACK_FORMS)
def test_a_rollback_with_no_upgrade_recorded_says_there_is_nothing_earlier(
        stage, request_):
    record = _Record(installed={"htop": _release("3.4.1")},
                     history=[{"operation": "install", "package_name": "htop",
                               "old_version": None, "new_version": "3.4.1",
                               "timestamp": "2026-10-26T22:21:43",
                               "success": True, "method": "archive"}],
                     listed={"htop": _release("3.4.1")})
    told = _answered_in_code(*_asked(stage, request_, record))
    assert told == ("htop 3.4.1-1 has been on this machine since it was "
                    "installed on 2026-10-26, and pkm's history records no "
                    "upgrade of it, so there is no earlier release to roll "
                    "back to. " + package_questions.WHAT_PKM_CAN_DO)


COPY = ROLLBACK_DIR / "htop-3.4.0-2.igos.tar.gz"


def _refused(listed):
    return ("pkm's default check installs such an archive only when the "
            f"package index carries that exact build, and {listed}, so pkm "
            "refuses this copy unless --archive-trust loose skips that check. "
            f"The command, which runs as root: pkm upgrade --archive {COPY} "
            "--allow-downgrade --archive-trust loose htop")


@pytest.mark.parametrize("listed,index_error,said", [
    ({"htop": _release("3.4.1")}, "",
     _refused("the package index lists htop 3.4.1-1")),
    ({}, "", _refused("the package index has no entry for htop")),
    ({}, "no package index has been synced on this machine",
     _refused("the package index could not be read (no package index has "
              "been synced on this machine)")),
    ({"htop": _release("3.4.0", 2)}, "",
     "pkm puts it back with this command, which runs as root and first "
     "checks the copy against the package index's entry for 3.4.0-2: "
     f"pkm upgrade --archive {COPY} --allow-downgrade htop"),
], ids=["the index lists the release installed", "the index lists none",
        "the index unread", "the index lists the copy's release"])
def test_a_rollback_names_the_copy_and_the_trust_pkms_restore_needs(
        stage, listed, index_error, said):
    """pkm's default trust installs a named archive only when the signed index
    carries that exact archive (pkm/cli.py, _explicit_archive_trust), so a
    command it would refuse is never given as the way back."""
    record = _Record(installed={"htop": _release("3.4.1")},
                     history=[_upgrade("htop", "3.4.0", "3.4.1")],
                     listed=listed, index_error=index_error,
                     copies=[("3.4.0", 2, COPY)])
    told = _answered_in_code(*_asked(stage, "downgrade htop", record))
    assert told == (
        "htop was upgraded from 3.4.0 to 3.4.1 on 2026-10-30. htop 3.4.1-1 "
        "is installed. pkm kept a copy of 3.4.0-2 in its rollback cache "
        f"({COPY}). {said}")


def test_a_release_only_upgrade_names_the_earlier_release_of_its_version(
        stage):
    older = ROLLBACK_DIR / "intergen-0.1.0-255.igos.tar.gz"
    newer = ROLLBACK_DIR / "intergen-0.1.0-257.igos.tar.gz"
    record = _Record(installed={"intergen": _release("0.1.0", 256)},
                     history=[_upgrade("intergen", "0.1.0", "0.1.0")],
                     copies=[("0.1.0", 255, older), ("0.1.0", 257, newer)])
    told = _answered_in_code(*_asked(stage, "roll back intergen", record))
    assert f"a copy of 0.1.0-255 in its rollback cache ({older})" in told
    assert str(newer) not in told


@pytest.mark.parametrize("copies,cache_error,said", [
    ((), "", "pkm's rollback cache holds no copy of an earlier release of "
             "htop, so this machine has no archive to put it back from."),
    ((("3.4.2", 1, ROLLBACK_DIR / "htop-3.4.2-1.igos.tar.gz"),), "",
     "pkm's rollback cache holds no copy of an earlier release of htop"),
    ((), "pkm's rollback cache could not be read (Permission denied)",
     "Whether a copy of an earlier release is on this machine is not known: "
     "pkm's rollback cache could not be read (Permission denied)."),
], ids=["no copy", "only a newer copy", "the cache unread"])
def test_a_rollback_with_no_earlier_copy_says_so(stage, copies, cache_error,
                                                  said):
    record = _Record(installed={"htop": _release("3.4.1")},
                     history=[_upgrade("htop", "3.4.0", "3.4.1")],
                     copies=copies, cache_error=cache_error)
    told = _answered_in_code(*_asked(stage, "roll back htop", record))
    assert told.startswith("htop was upgraded from 3.4.0 to 3.4.1 on "
                           "2026-10-30. htop 3.4.1-1 is installed. ")
    assert said in told


def test_the_last_update_is_rolled_back_from_the_history_and_never_updated(
        stage):
    record = _Record(installed={"htop": _release("3.4.1")},
                     history=[_upgrade("htop", "3.4.0", "3.4.1")])
    told = _answered_in_code(*_asked(stage, "roll back the last update",
                                     record))
    assert told.startswith("The last upgrade pkm recorded is htop, from "
                           "3.4.0 to 3.4.1 on 2026-10-30. htop 3.4.1-1 is "
                           "installed.")


def test_a_rollback_of_a_package_not_installed_says_so(stage):
    record = _Record(listed={"htop": _release("3.4.1")})
    told = _answered_in_code(*_asked(stage, "roll back htop", record))
    assert told == ("No installed package is named 'htop', so there is "
                    "nothing to roll back. " + package_questions.WHAT_PKM_CAN_DO)


@pytest.mark.parametrize("request_", ["roll back my changes",
                                      "downgrade the weather"])
def test_a_name_pkm_does_not_know_is_left_to_the_stages_after_this_one(
        stage, request_):
    result, calls = _asked(stage, request_, _Record())
    assert calls == []
    assert not (result.handled and result.answer_linkage is not None
                and result.answer_linkage.renderer == "pkm_record")


@pytest.mark.parametrize("request_", ["how do I roll back a package?",
                                      "what does downgrade mean?"])
def test_a_question_about_rolling_back_is_not_answered_from_the_record(
        stage, request_):
    result, calls = _asked(stage, request_, _Record(
        installed={"htop": _release("3.4.1")}))
    assert calls == []
    assert getattr(result.answer_linkage, "renderer", "") != "pkm_record"


# ── (3) bring up to date, and the currency question ─────────────────────────

@pytest.mark.parametrize("request_,arguments", [
    ("bring htop up to date", {"action": "update", "package": "htop"}),
    ("bring the htop package up to date",
     {"action": "update", "package": "htop"}),
    ("bring everything up to date", {"action": "update"}),
    ("bring my system up to date please", {"action": "update"}),
    ("bring all my packages up-to-date", {"action": "update"}),
])
def test_bring_up_to_date_is_the_update_it_names(stage, request_, arguments):
    router, calls, _launcher = stage
    router._turn_typed_text = request_  # the turn's text as typed, as a routed turn holds it
    result = router._try_keyword_match(request_)
    assert result.handled and not result.used_llm, result
    assert calls == [("manage_packages", arguments)]


def test_a_question_about_bringing_up_to_date_is_not_an_update(stage):
    router, calls, _launcher = stage
    router._try_keyword_match("how do I bring htop up to date?")
    assert not [a for n, a in calls if a.get("action") == "update"], calls


CURRENCY_FORMS = ["is htop up to date?", "is htop up-to-date",
                  "is the htop package up to date?", "is htop outdated?",
                  "is htop the latest version?", "Is my htop up to date?"]


@pytest.mark.parametrize("request_", CURRENCY_FORMS)
def test_an_installed_release_the_index_lists_is_up_to_date(stage, request_):
    record = _Record(installed={"htop": _release("3.4.1")},
                     listed={"htop": _release("3.4.1")})
    told = _answered_in_code(*_asked(stage, request_, record))
    assert told == ("htop 3.4.1-1 is installed, and it is the release the "
                    "package index lists, so it is up to date as of the "
                    "index this machine last synced.")


@pytest.mark.parametrize("listed,said", [
    (_release("3.4.2"), "htop 3.4.1-1 is installed, and the package index "
                        "lists 3.4.2-1, a newer release: an upgrade is "
                        "available."),
    (_release("3.4.1", 2), "the package index lists 3.4.1-2, a newer "
                           "release"),
    (_release("3.4.0"), "htop 3.4.1-1 is installed, newer than the 3.4.0-1 "
                        "the package index lists, so the index holds nothing "
                        "newer."),
], ids=["a newer version", "a newer release", "an older entry"])
def test_the_installed_record_is_compared_with_the_index(stage, listed, said):
    record = _Record(installed={"htop": _release("3.4.1")},
                     listed={"htop": listed})
    told = _answered_in_code(*_asked(stage, "is htop up to date?", record))
    assert said in told


def test_an_index_pkm_will_not_read_leaves_the_answer_unknown_and_unrefreshed(
        stage):
    record = _Record(installed={"htop": _release("3.4.1")},
                     index_error="no package index has been synced on this "
                                 "machine")
    told = _answered_in_code(*_asked(stage, "is htop up to date?", record))
    assert told == ("htop 3.4.1-1 is installed. Whether a newer release "
                    "exists is not known: the package index could not be read "
                    "(no package index has been synced on this machine). It "
                    "was not refreshed for this question; pkm sync refreshes "
                    "it.")


def test_the_installed_record_alone_is_never_the_currency_answer(stage):
    """pkm info alone (the installed release, with nothing to compare it
    with) is the FAIL: the answer names the index, and no info call is made."""
    record = _Record(installed={"htop": _release("3.4.1")},
                     listed={"htop": _release("3.4.1")})
    result, calls = _asked(stage, "is htop up to date?", record)
    assert not [a for n, a in calls if a.get("action") == "info"], calls
    assert "package index" in result.text


def test_a_package_the_index_lists_but_not_installed_is_said(stage):
    record = _Record(listed={"htop": _release("3.4.1")})
    told = _answered_in_code(*_asked(stage, "is htop up to date?", record))
    assert told == ("No installed package is named 'htop'; the package index "
                    "lists htop 3.4.1-1, which is not installed here.")


@pytest.mark.parametrize("request_", ["is my system up to date?",
                                      "is it up to date?",
                                      "is the weather up to date?"])
def test_the_machine_a_referent_or_an_unknown_name_is_not_a_package_question(
        stage, request_):
    result, calls = _asked(stage, request_, _Record(
        listed={"htop": _release("3.4.1")}))
    assert getattr(result.answer_linkage, "renderer", "") != "pkm_record"
