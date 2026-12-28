# SPDX-License-Identifier: GPL-3.0-or-later
"""The write goes only to the version the person saw at review."""
import pytest

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.tests.test_a_write_inside_the_persons_home_runs_as_the_person import (
    _Cell, _no_model_and_no_root)
from intergen.tests.test_named_file_changes import private_home, private_log  # noqa: F401
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model
from intergen.tool_registry import card_action_description, gate_refusal_message


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("change", ["replace", "edit", "remove", "create", "link", "unchanged"])
@pytest.mark.parametrize("early_card", [False, True], ids=["at_review", "before_dispatch"])
def test_write_checks_what_was_on_the_card(private_home, locked, change, early_card):
    router = router_without_a_model(locked=locked)
    target = private_home / "Documents/draft.txt"
    if change != "create":
        target.write_text("original")
    link = private_home / "link.txt"
    if change == "link":
        link.symlink_to(target)
    arguments = {"path": "~/link.txt" if change == "link" else "~/Documents/draft.txt",
                 "content": "requested"}
    call = ToolCall(name="write_file", arguments=dict(arguments),
                    source_of_request=Provenance.USER_DIRECT)
    cell, cards = _Cell(), []

    def save():
        if change == "replace":
            other = target.with_name("edit.tmp")
            other.write_text("new text")
            other.replace(target)
        elif change in ("edit", "create"):
            target.write_text("new text")
        elif change == "remove":
            target.unlink()
        elif change == "link":
            other = target.with_name("other.txt")
            other.write_text("new text")
            link.unlink()
            link.symlink_to(other)

    def review(proposed, decision):
        cards.append(card_action_description(proposed))
        assert proposed.arguments == arguments
        if not early_card:
            save()
        return "allow_once"

    with _no_model_and_no_root(router._tools, cell):
        if early_card:
            assert router._tools.refusal_before_review(call, count_call=False) is None
            card_action_description(call)
            save()
        result = router._tools.execute(call, review_callback=review)
    assert not cell.root and not cell.refused_starts
    if change == "unchanged":
        assert result.success and target.read_text() == "requested"
        return
    assert not result.executed and not result.success and not cell.services
    assert gate_refusal_message(call, result) == (
        "draft.txt has changed since I asked you. Nothing was written. "
        "Ask me again if you still want it.")
    if change == "remove":
        assert not target.exists()
    elif change == "link":
        assert target.read_text() == "original" and link.read_text() == "new text"
    else:
        assert target.read_text() == "new text"


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("existed", [True, False])
def test_a_draft_offer_also_keeps_the_first_reading(private_home, locked, existed):
    router = router_without_a_model(locked=locked)
    path = private_home / "Documents/draft.txt"
    if existed:
        path.write_text("original")
    cell = _Cell()
    args = {"path": str(path), "content": "the draft"}
    with _no_model_and_no_root(router._tools, cell):
        offer = router._offer_the_file_act(
            {"tool": "write_file", "display": str(path), "args": args, "label": "Save the draft"},
            "save my draft", 0)
        assert offer.source == "file_lifecycle_offer"
        edit = path.with_name("edit.tmp")
        edit.write_text("new text")
        edit.replace(path)
        reply = router.route("yes", review_callback=lambda c, d: "allow_once")
    assert path.read_text() == "new text" and not cell.services and not cell.root
    assert reply.text == ("draft.txt has changed since I asked you. Nothing was written. "
                          "Ask me again if you still want it.")
