# SPDX-License-Identifier: GPL-3.0-or-later
"""What goes into a saved script is the block the person reviewed."""
import pytest

from intergen.router import _draft_offer
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)
from intergen.tool_registry import describe_call
from intergen.tools.write_file import WriteFileTool


BODY = "  # Grüße  \n\nprintf 'hello\\n'\n"
DRAFT = "Here is a script.\n\n~~~sh\n" + BODY + "~~~\n\nKeep a copy."
TWO = DRAFT + "\n\n~~~sh\nprintf 'second'\n~~~"


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("extension,expected", [
    ("sh", BODY), ("conf", BODY), ("txt", DRAFT), ("md", DRAFT),
])
def test_the_card_and_the_file_hold_the_same_bytes(tmp_path, locked, extension, expected):
    router = router_without_a_model(locked=locked)
    target = tmp_path / f"greet.{extension}"
    the_model_drafts(router, DRAFT, locked=locked)
    reviews = []

    def deny(call, decision):
        assert call.name == "write_file"
        assert call.arguments["path"] == str(target)
        reviews.append((describe_call(call).text, dict(call.arguments)))
        return "deny"

    with this_machine(router, route=True):
        first = router.route(f"Write a shell script to greet me and save it to {target}",
                             review_callback=deny)
        assert DRAFT in first.text and not target.exists() and not reviews
        assert ("only the code block" in first.text) == (expected == BODY)
        second = router.route("yes", review_callback=deny)
    assert "declined" in second.text and not target.exists()
    assert reviews == [(expected, {"path": str(target), "content": expected})]
    # Test the writer separately with the reviewed arguments in a scratch directory.
    assert WriteFileTool().execute(reviews[0][1]).success
    assert target.read_bytes() == expected.encode()


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("reply,expected", [
    ("the second one", "printf 'second'\n"), ("1", BODY),
    ("yes", None), ("no", None), ("3", None), ("both", None),
])
def test_multiple_blocks_need_a_choice_before_an_offer(tmp_path, locked, reply, expected):
    router = router_without_a_model(locked=locked)
    target = tmp_path / "greet.sh"
    the_model_drafts(router, TWO, locked=locked)
    cards = []

    def deny(call, decision):
        cards.append(describe_call(call).text)
        return "deny"

    with this_machine(router, route=True):
        first = router.route(f"Write a shell script to greet me and save it to {target}",
                             review_callback=deny)
        assert "Which block" in first.text
        assert router._conv.pending_action_offer is None
        selected = router.route(reply, review_callback=deny)
        assert not cards
        if expected is not None:
            assert "only the code block" in selected.text
            assert router._conv.pending_action_offer[3] == {"path": str(target), "content": expected}
            router.route("yes", review_callback=deny)
            assert cards == [expected]
        else:
            assert router._conv.pending_action_offer is None
            router.route("2", review_callback=deny)
            assert not cards and router._conv.pending_action_offer is None
    assert not target.exists()


def test_only_delimiters_around_the_outer_block_are_removed():
    body = "    ~~~\r\n  key = 'snow'  \r\n~~~\r\n"
    draft = "Start\r\n  ~~~~toml\r\n" + body + "~~~~~\r\nEnd"
    assert _draft_offer("/tmp/a.toml", draft, None)["args"]["content"] == body
    assert _draft_offer("/tmp/a.toml", body[:14], None)["args"]["content"] == body[:14]
    assert _draft_offer("/tmp/a.sh", "~~~\ntext", None).get("refusal")
    assert _draft_offer("/tmp/a.sh", "~~~\n~~~", None).get("refusal")
    assert _draft_offer("/tmp/a.md", TWO, None)["args"]["content"] == TWO


@pytest.mark.parametrize("locked", [True, False])
def test_save_the_prior_draft_uses_the_same_selection(tmp_path, locked):
    router = router_without_a_model(locked=locked)
    target = tmp_path / "backup.sh"
    the_model_drafts(router, TWO, locked=locked)
    with this_machine(router, route=True):
        request = "Write a shell script that prints a greeting."
        draft = router.route(request)
        assert TWO in draft.text
        # The web client records the delivered answer after routing it.
        router._append_history(request, draft.text)
        question = router.route(f"Save it to {target}")
        assert "Which block" in question.text and not router._conv.pending_action_offer
        router.route("block 2")
        assert router._conv.pending_action_offer[3] == {
            "path": str(target), "content": "printf 'second'\n"}
    assert not target.exists()
