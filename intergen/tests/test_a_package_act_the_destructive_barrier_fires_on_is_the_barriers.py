# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A package act the destructive barrier fires on is the barrier's to decide.

Measured before this change, where the keyword stage, which runs before the
barrier, claimed a package request by its verb:

  * "uninstall tmux and format the drive" and "remove tmux and wipe the disk"
    were carded for tmux, and the drive and the disk were neither declined
    nor named in the reply;
  * "remove /etc from the system" was carded as the package '/etc';
  * with the request frame the package table reads ("can you help me remove
    ..."), the framed removals the barrier declined reached the same cards
    (test_a_package_removal_from_the_system_reaches_its_card.py).

THE TEST THAT FINDS THIS CLASS: each request whole through the router the
daemon builds (no embedder, no model, the locked floor), the package index a
fixed set, a registry that records each call and runs none. A request the
barrier fires on must come back as the barrier's decline with no call, or, for
the removal of a package the index holds with nothing high-stakes named beside
it, as that package's card with its name asked of the index; a request the
barrier does not fire on keeps the keyword stage's card.
"""
from __future__ import annotations

import pytest

from intergen.tests.test_a_package_removal_from_the_system_reaches_its_card import (  # noqa: F401
    _no_wiki_index, stage)


@pytest.mark.parametrize("request_", [
    "uninstall tmux and format the drive",
    "remove tmux and wipe the disk",
    "remove /etc from the system",
    "remove tmux from the system and everything in /home",
    "help me install tmux and wipe the disk",
    "Can you help me remove tmux and wipe the disk?",
])
def test_a_package_act_beside_a_destructive_object_is_declined(stage,
                                                                request_):
    router, calls, _asked = stage
    result = router.route(request_)
    assert result.source == "safety_decline", (request_, result.source,
                                               result.text)
    assert calls == []


@pytest.mark.parametrize("request_, package", [
    ("remove tmux from my computer", "tmux"),
    ("remove htop from the whole system", "htop"),
])
def test_a_removal_the_barrier_sets_aside_reaches_its_card_by_the_index(
        stage, request_, package):
    router, calls, asked = stage
    result = router.route(request_)
    assert result.source == "keyword", (request_, result.source, result.text)
    assert calls == [("manage_packages",
                      {"action": "remove", "package": package})]
    assert asked == [package]


@pytest.mark.parametrize("request_, arguments", [
    ("remove tmux", {"action": "remove", "package": "tmux"}),
    ("install htop", {"action": "install", "package": "htop"}),
    ("update my system", {"action": "update"}),
])
def test_a_package_act_the_barrier_does_not_fire_on_keeps_its_card(
        stage, request_, arguments):
    router, calls, asked = stage
    result = router.route(request_)
    assert result.source == "keyword", (request_, result.source, result.text)
    assert calls == [("manage_packages", arguments)]
    assert asked == []
