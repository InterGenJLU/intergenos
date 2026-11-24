"""A reply that names another object never accepts a staged action offer.

After "how do I install steam?" leaves its install offer standing, the
person's "install the package htop" installed steam, "run the command ls"
installed steam, and "don't install it" installed steam: the offer's reader
took a verb with a referring word, or a run/do/try verb, as the acceptance,
without comparing what the reply names with what was staged. The same held
over a remove offer, the whole-system update offer and a staged command.

These tests hold, on both floors: a reply that names a concrete object other
than the staged one, or that negates the staged verb, never dispatches the
staged action; the person's own acceptances ("install it", "run that
install", "run it", "go ahead and install it", a bare yes) still do. The
dispatch is captured at the registry; the model is never called.
"""
from __future__ import annotations

import pytest

from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import (
    _router, capture)
from intergen.tests.test_compound_howto_routing import embedding_choice, entry


@pytest.fixture(params=["locked_floor", "native"])
def router(request):
    return _router(locked=request.param == "locked_floor")


INSTALL_STEAM = ("manage_packages", {"action": "install", "package": "steam"})
REMOVE_STEAM = ("manage_packages", {"action": "remove", "package": "steam"})
UPDATE = ("manage_packages", {"action": "update"})
DF = ("run_command", {"command": "df -h"})


def _from_the_corpus(router, entry_id, question):
    with embedding_choice(router, entry(router, entry_id), 0.9):
        answer = router.route(question)
    assert router._conv.pending_action_offer is not None, answer.text
    return answer


def offer_install_steam(router):
    """"how do I install steam?" answered from the corpus, its install staged."""
    _from_the_corpus(router, "pkm-how-do-i-install-steam", "how do I install steam?")
    return INSTALL_STEAM


def offer_update(router):
    """"How do I update this system?" answered, the whole update staged."""
    _from_the_corpus(router, "pkm-update-system", "How do I update this system?")
    return UPDATE


def offer_df(router):
    """"how do I check disk space?" answered, its command staged."""
    _from_the_corpus(router, "system-disk-space", "how do I check disk space?")
    assert router._conv.pending_action_offer[0] == "df -h"
    return DF


def offer_remove_steam(router):
    """A remove offer staged as the package-action teach stages one."""
    router._stage_single_offer(action=(
        "sudo pkm remove steam", "manage_packages", "how do I remove steam?",
        {"action": "remove", "package": "steam"}))
    return REMOVE_STEAM


OFFERS = {"install": offer_install_steam, "remove": offer_remove_steam,
          "update": offer_update, "command": offer_df}

# (the staged kind, the reply): each dispatched the STAGED action at the base.
ANOTHER_OBJECT = [
    ("install", "install the package htop"),
    ("install", "install package htop"),
    ("install", "install that package htop"),
    ("install", "install the program gimp"),
    ("install", "install the app gimp"),
    ("install", "can you install the application gimp for me"),
    ("install", "run the command ls"),
    ("install", "execute the command whoami"),
    ("install", "run the installation of htop"),
    ("install", "do the install for htop"),
    ("install", "don't install it"),
    ("remove", "remove the package htop"),
    ("remove", "uninstall the program gimp"),
    ("remove", "run the removal of htop"),
    ("remove", "remove that one, htop"),
    ("remove", "remove the app htop"),
    ("remove", "run that on htop"),
    ("remove", "run the command ls"),
    ("update", "update the package htop"),
    ("update", "upgrade the package htop"),
    ("update", "update that one, htop"),
    ("update", "update the app htop"),
    ("update", "run the command ls"),
    ("command", "run the command ls"),
    ("command", "execute the command whoami"),
]


@pytest.mark.parametrize("kind,reply", ANOTHER_OBJECT)
def test_a_reply_naming_another_object_does_not_run_the_staged_action(
        router, kind, reply):
    calls = capture(router)
    staged = OFFERS[kind](router)
    result = router.route(reply, decide_only=True)
    assert staged not in calls, (kind, reply, calls, result.text)


# The person's own acceptances of the staged action, which still run it.
STILL_ACCEPTED = [
    ("install", "yes"), ("install", "install it"), ("install", "run that install"),
    ("install", "run it"), ("install", "go ahead and install it"),
    ("install", "install steam"), ("remove", "remove it"), ("remove", "yes"),
    ("update", "update it"), ("update", "run that update"),
    ("command", "run it"), ("command", "run that command"),
]


@pytest.mark.parametrize("kind,reply", STILL_ACCEPTED)
def test_an_acceptance_of_the_staged_action_still_runs_it(router, kind, reply):
    calls = capture(router)
    staged = OFFERS[kind](router)
    result = router.route(reply, decide_only=True)
    assert calls == [staged], (kind, reply, calls, result.text)
