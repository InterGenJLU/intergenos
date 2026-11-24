# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The package tool's get/grab/fetch/give pattern claims a request only when
its object is a package's name.

The defect, measured 2026-11-02 against the keyword builders' enumeration:
the pattern read "get, grab, fetch or give, then any word", so "give me the
time", "get me the date", "give me the contents of notes.txt" and "give me a
number" were claimed by the package tool, and the builder could not build
from the word after it without offering to install "time" — so it built
nothing, and "get me vlc" was claimed and dropped as well.

The pattern now reads one package-shaped word that ends the request: the
name alone, or "the <name> package". An article before anything but the
word "package", a possessive, a second word, a number and a file's contents
all leave the request to the stages after it. The builder reads the same
expression the pattern is registered with, so the name it installs is the
name that matched, and a referent ("get me it") names no package.

THE TEST THAT FINDS THIS CLASS: each request is asked of the keyword stage
as a turn reaches it, with the tool registry recording every call it is
asked to make and running none; the negatives are not claimed by the
package tool, and each named package is handed to the tool's install.
"""

import pytest

from intergen.tests.test_the_keyword_builders_hand_each_tool_its_object import (  # noqa: F401
    _no_wiki_index, stage)

NOT_A_PACKAGE = (
    "give me the time",
    "get me the date",
    "give me today's date",
    "give me the contents of notes.txt",
    "give me a number",
    "give me a random number",
    "get me the weather",
    "give me 5 minutes",
)

NAMED = (
    ("get me vlc", "vlc"),
    ("get me htop", "htop"),
    ("grab firefox", "firefox"),
    ("fetch gimp", "gimp"),
    ("give me obs-studio", "obs-studio"),
    ("get me the gimp package", "gimp"),
    ("get me vlc please", "vlc"),
    ("grab firefox for me?", "firefox"),
)


def _claimed(router, request):
    for intent in router._semantic._keyword_intents:
        if intent.intent_id == "manage_packages":
            return any(p.search(request) for p in intent.patterns)
    raise AssertionError("manage_packages registers no keyword pattern")


@pytest.mark.parametrize("request_", NOT_A_PACKAGE)
def test_a_request_without_a_package_name_is_not_claimed(stage, request_):
    router, calls, _launcher = stage
    calls.clear()
    assert not _claimed(router, request_), request_
    router._try_keyword_match(request_)
    assert not any(name == "manage_packages" for name, _args in calls), (
        request_, calls)


@pytest.mark.parametrize("request_,package", NAMED,
                         ids=[n[0] for n in NAMED])
def test_a_named_package_is_handed_to_the_install(stage, request_, package):
    router, calls, _launcher = stage
    calls.clear()
    router._turn_typed_text = request_  # the turn's text as typed, as a routed turn holds it
    router._try_keyword_match(request_)
    assert calls == [("manage_packages",
                      {"action": "install", "package": package})], (
        request_, calls)


def test_a_referent_names_no_package(stage):
    router, calls, _launcher = stage
    calls.clear()
    router._try_keyword_match("get me it")
    assert calls == [], calls


# A phrasal verb's particle and an everyday noun are package-shaped words, and
# were offered as installs ("Install the package 'started'", measured
# 2026-11-03); a name the package index does not hold is left to the stages
# after this one, never offered. The fixture's index holds the named packages
# above and none of these.
NOT_IN_THE_INDEX = (
    "get started",
    "give up",
    "grab lunch",
    "fetch water",
    "get lost",
    "get going",
    "get ready",
    "get me frobnicator",
)


@pytest.mark.parametrize("request_", NOT_IN_THE_INDEX)
def test_a_name_the_index_does_not_hold_is_not_offered(stage, request_):
    router, calls, _launcher = stage
    calls.clear()
    result = router._try_keyword_match(request_)
    assert (calls, result.handled) == ([], False), (request_, calls)
