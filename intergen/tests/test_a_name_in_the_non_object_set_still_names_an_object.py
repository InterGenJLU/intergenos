"""A name inside the reply's non-object word set is still a name.

Over a staged steam install, "install the package make" installed steam: the
reply reader dropped every word of its non-object set before it compared, and
eleven of those words are package or command names (as, at, file, go,
install, just, make, more, script, users, yes), so the reply read as naming
nothing and was taken as the acceptance. The same held over a remove offer,
the whole-system update offer and a staged command; for "install this
instead: make" and "install that package, make"; for the pro-verb follow-up
("do it for make", "go ahead with make", "run it on make" after a declined
offer, "do it for make" after an update was only talked about); and for the
follow-up action after a declined offer ("install that package, make").

These tests hold, on both floors: in a name's position each of the eleven
names another object, so the staged action never runs and the turn ends as
the same reply naming htop ends; the staged object named there still runs.
The dispatch is captured at the registry; the model is never called.
"""
from __future__ import annotations

from unittest.mock import Mock

import pytest

from intergen import request_frames
from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import (
    TALKED_ABOUT_UPDATING, _router, capture, said)
from intergen.tests.test_compound_howto_routing import embedding_choice, entry

INSTALL_STEAM = ("manage_packages", {"action": "install", "package": "steam"})
REMOVE_STEAM = ("manage_packages", {"action": "remove", "package": "steam"})
UPDATE = ("manage_packages", {"action": "update"})
DF = ("run_command", {"command": "df -h"})

# The eleven words of the non-object set that are package or command names
# (the local package index and the PATH, 2026-11-24).
NAMES = ("as", "at", "file", "go", "install", "just", "make", "more",
         "script", "users", "yes")


def _offer(router, kind):
    if kind == "remove":
        router._stage_single_offer(action=(
            "sudo pkm remove steam", "manage_packages", "how do I remove steam?",
            {"action": "remove", "package": "steam"}))
        return REMOVE_STEAM
    eid, question, staged = {
        "install": ("pkm-how-do-i-install-steam", "how do I install steam?", INSTALL_STEAM),
        "update": ("pkm-update-system", "How do I update this system?", UPDATE),
        "command": ("system-disk-space", "how do I check disk space?", DF),
    }[kind]
    with embedding_choice(router, entry(router, eid), 0.9):
        router.route(question)
    assert router._conv.pending_action_offer is not None, kind
    return staged


def _declined_steam(router):
    staged = _offer(router, "install")
    router.route("no")
    assert router._conv.pending_action_offer is None
    return staged


def _talked_about_updating(router):
    said(router, "please update this system", TALKED_ABOUT_UPDATING)
    return UPDATE


# (the entry point, its setup, the reply's form)
FORMS = [
    ("offer reader", lambda r: _offer(r, "install"), "install the package {}"),
    ("offer reader", lambda r: _offer(r, "remove"), "remove the package {}"),
    ("offer reader", lambda r: _offer(r, "update"), "update the package {}"),
    ("offer reader", lambda r: _offer(r, "command"), "run the command {}"),
    ("offer reader", lambda r: _offer(r, "install"), "install this instead: {}"),
    ("offer reader", lambda r: _offer(r, "install"), "install that package, {}"),
    ("offer reader", lambda r: _offer(r, "remove"), "remove this instead: {}"),
    ("offer reader", lambda r: _offer(r, "update"), "update this instead: {}"),
    ("pro-verb", _declined_steam, "do it for {}"),
    ("pro-verb", _declined_steam, "go ahead with {}"),
    ("pro-verb", _declined_steam, "run it on {}"),
    ("pro-verb", _talked_about_updating, "do it for {}"),
    ("follow-up", _declined_steam, "install that package, {}"),
]


def _turn(locked, setup, reply):
    router = _router(locked=locked)
    # A removal of a core package gets a separate confirmation. Give the
    # test name and its control the same tier regardless of the host.
    router._pkm_record = Mock(spec_set=["installed"])
    router._pkm_record.installed.return_value = {"tier": "extra"}
    calls = capture(router)
    staged = setup(router)
    calls.clear()
    try:
        result = router.route(reply, decide_only=True)
    except AssertionError as refused:
        # The model's mock refuses every call: the turn reached the model.
        if "unexpected model call" not in str(refused):
            raise
        return staged, list(calls), "the model", ""
    return staged, list(calls), result.source, (result.text or "")[:120]


def _as_control(calls, word, control):
    """The calls with the reply's name written as the control's: its shape."""
    return [(name, {k: (control if k in ("package", "command", "name") and v == word else v)
                    for k, v in dict(args).items()})
            for name, args in calls]


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("word", NAMES)
@pytest.mark.parametrize("form", range(len(FORMS)),
                         ids=[f"{e}: {f.format('W')}" for e, _s, f in FORMS])
def test_a_name_in_the_set_never_runs_the_staged_action(locked, word, form):
    _entry, setup, shape = FORMS[form]
    staged, calls, source, text = _turn(locked, setup, shape.format(word))
    assert staged not in calls, (shape.format(word), calls, source, text)
    # The control is a name outside the set: ls where the reply asks for a
    # command (htop is an application there), htop elsewhere.
    if word == "install":
        # The one name that is also the action's verb: where the routes after
        # the offer read it as the verb, nothing is dispatched (they ask which
        # package, or the turn reaches the model, whose own call the dispatch
        # gate holds); where they read it as the name, the name is served.
        assert all("install" in (a.get("package"), a.get("command"), a.get("name"))
                   for _n, a in calls), (shape.format(word), calls, source, text)
        return
    if shape.startswith("run the command") and word in request_frames._NAMES_NOTHING:
        # "as", "at" and "just" lead a phrase about the command ("run the command
        # as root", "... at noon", "... just once"), so there they name none: the
        # staged command does not run, and neither does another.
        assert calls == [], (shape.format(word), calls, source, text)
        return
    control = "ls" if shape.startswith("run the command") else "htop"
    _c_staged, c_calls, c_source, c_text = _turn(locked, setup, shape.format(control))
    assert (source, _as_control(calls, word, control)) == (c_source, c_calls), (
        shape.format(word), source, calls, text, c_source, c_calls, c_text)


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("word", ["file", "go", "make"])
def test_a_core_name_stages_only_the_named_removal(locked, word):
    router = _router(locked=locked)
    router._pkm_record = Mock(spec_set=["installed"])
    router._pkm_record.installed.return_value = {"tier": "core"}
    _offer(router, "remove")
    calls = capture(router)
    result = router.route(f"remove the package {word}", decide_only=True)
    assert calls == []
    assert result.source == "core_package_offer"
    assert router._conv.pending_action_offer[3] == {"action": "remove", "package": word}


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("form", [0, 1, 4, 5, 6, 8, 9, 10, 12])
def test_the_staged_object_named_there_still_runs(locked, form):
    _entry, setup, shape = FORMS[form]
    staged, calls, _source, _text = _turn(locked, setup, shape.format("steam"))
    assert staged in calls, (shape.format("steam"), calls)
