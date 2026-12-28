# SPDX-License-Identifier: GPL-3.0-or-later
"""An editor's save between the offer and the act requires a new request."""
from unittest import mock

import pytest

from intergen.tests.test_a_write_inside_the_persons_home_runs_as_the_person import (
    _Cell, _no_model_and_no_root)
from intergen.tests.test_named_file_changes import CASES, private_home, private_log  # noqa: F401
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("when", ["before_yes", "during_review"])
@pytest.mark.parametrize("index, action, verb", [
    (0, "source", "renamed"), (7, "source", "moved"), (5, "source", "copied"),
    (2, "source", "moved to the Trash"), (1, "source", "deleted"),
    (3, "destination", "renamed"), (4, "destination", "moved"),
    (6, "destination", "copied"), (0, "collision", "renamed")])
def test_the_named_file_is_still_the_one_offered(private_home, locked, when, index, action, verb):
    question, _, src, dst, replace = CASES[index]
    source = private_home / src
    target = private_home / dst if dst else None
    source.write_text("original")
    if replace:
        target.write_text("previous")
    changed = source if action == "source" else target
    router = router_without_a_model(locked=locked)
    cell, cards = _Cell(), []

    def save():
        edit = changed.with_name("saved.tmp")
        edit.write_text("new text")
        edit.replace(changed)

    def review(call, decision):
        cards.append(call)
        if when == "during_review":
            save()
        return "allow_once"

    with _no_model_and_no_root(router._tools, cell):
        offer = router.route(question, review_callback=review)
        assert offer.source == "file_lifecycle_offer", offer.text
        assert not cards and source.read_text() == "original"
        command = router._conv.pending_action_offer[0]
        if when == "before_yes":
            save()
        with mock.patch("intergen.tool_process.service_end", return_value=None):
            result = router.route("yes", review_callback=review)
    assert not cell.root and not cell.refused_starts
    assert not router._conv.pending_action_offer
    assert len(cards) == 1
    assert cards[0].arguments == {"command": command}
    assert "file_review" not in repr(cards[0])
    assert changed.is_file() and changed.read_text() == "new text", result.text
    if action != "source":
        assert source.read_text() == "original"
    elif target:
        assert not target.exists()
    assert not list(private_home.rglob("Trash/files/" + source.name))
    if action == "collision":
        assert result.tool_results and not result.tool_results[-1].success
    else:
        assert result.text == (f"{changed.name} has changed since I asked you. "
                               f"Nothing was {verb}. Ask me again if you still want it.")
        assert not any(r.executed for r in result.tool_results)
