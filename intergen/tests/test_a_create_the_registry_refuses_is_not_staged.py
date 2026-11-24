# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A create, a save or an explain offer the registry refuses is not staged.

THE DEFECT. Three router sites stage an action offer for a later yes: an
explain or teach answer's action (_offer_act), a typed file or folder create
(_try_file_lifecycle) and the save of a generated text
(_maybe_stage_generate_and_save). The two create sites staged the call with
no word from the registry, so the person was asked to say yes to a call the
registry then refused before any card: a folder or a file under the
assistant's private /tmp, a folder the install never changes.

THE RULE PINNED HERE. Each site asks the registry's own refusals before any
card (refusal_before_review) of the very call a yes dispatches, and stages
nothing it refuses: a refused create or save is told in the registry's words
with Nothing was staged, and a refused explain action is not offered, the
answer staying the teaching it is. A create the registry would not refuse is
still offered. Each site is reached by a whole turn through route(), with the
real router, registry and tools; the model is a stand-in, the assistant's
/tmp is private as under the daemon's unit, the install's owning home is a
scratch directory, and the registry's execute is stood in, so nothing runs.
"""

from __future__ import annotations

import json
from unittest import mock

import pytest

from intergen import dispatch_token, tool_process
from intergen.howto import HowtoCorpus
from intergen.interfaces.types import LLMResponse
from intergen.consent_dialog_sanitize import sanitize_for_display
from intergen.router import ConversationRouter, detect_file_lifecycle_intent
from intergen.tests.test_truth_screens import _router
from intergen.tool_registry import gate_refusal_message

ARTIFACT = ("Here is a hello world script:\n```python\n"
            "print(\"Hello, World!\")\n```")


@pytest.fixture(autouse=True)
def _no_wiki_index(monkeypatch):
    monkeypatch.setattr("intergen.wiki_retrieval.WikiRetrieval",
                        lambda *_args, **_kwargs: None)


@pytest.fixture()
def home(tmp_path, monkeypatch):
    """The install's owning home, the person's home and a turn record, all
    scratch; the assistant's /tmp private as under the daemon's unit."""
    home = tmp_path / "home"
    (home / ".config" / "intergen").mkdir(parents=True)
    (home / ".config" / "intergen" / "web-token").write_text("STAND-IN\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("INTERGEN_GLASS", raising=False)
    monkeypatch.setattr(dispatch_token, "_owning_home", lambda: home)
    monkeypatch.setattr(tool_process, "private_tmp_directories",
                        lambda: ("/tmp", "/var/tmp"))
    return home


def _turn_router():
    router = _router(locked=True)
    router._tools.execute = mock.Mock(
        side_effect=AssertionError("a call was dispatched"))
    return router


def _registry_words(router, ask, draft=None):
    """The registry's own words for the call a yes to this create would
    dispatch, with Nothing was staged: what the person is told instead."""
    spec = detect_file_lifecycle_intent(ask, prior_draft=draft)
    call, _ = ConversationRouter._staged_offer_call(
        spec["display"], spec["tool"], spec["args"])
    refused = router._tools.refusal_before_review(call, count_call=False)
    assert refused is not None, call
    told = gate_refusal_message(call, refused, router._tools.get_tool(call.name))
    return sanitize_for_display(f"{told} Nothing was staged.")


def _assert_refused_and_nothing_staged(router, result):
    assert result.text.endswith("Nothing was staged."), result.text
    assert router._conv.pending_action_offer is None, result.text
    router._tools.execute.assert_not_called()


@pytest.mark.parametrize("ask", [
    "make a folder called work in /tmp",
    "create a file called notes.txt in /tmp",
])
def test_a_create_under_the_private_tmp_is_told_and_not_staged(home, ask):
    router = _turn_router()
    result = router.route(ask)
    _assert_refused_and_nothing_staged(router, result)
    assert result.text == _registry_words(router, ask), result.text


def test_a_folder_the_install_never_changes_is_told_and_not_staged(home):
    router = _turn_router()
    ask = "make a folder called intergen in ~/.config"
    result = router.route(ask)
    _assert_refused_and_nothing_staged(router, result)
    assert result.text == _registry_words(router, ask), result.text


def test_a_create_the_registry_allows_is_still_offered(home):
    router = _turn_router()
    router.route("create a file called notes.txt in my home folder")
    staged = router._conv.pending_action_offer
    assert staged is not None and staged[1] == "write_file", staged
    router._tools.execute.assert_not_called()


@pytest.mark.parametrize("where, offered", [
    ("to /tmp/hello.py", False),
    ("", True),
])
def test_a_generated_texts_save_the_registry_refuses_is_not_staged(
        home, where, offered):
    router = _turn_router()
    router._llm.chat = mock.Mock(return_value=LLMResponse(
        text=ARTIFACT, model="local", local=True, quality_passed=True))
    # "generate" is not a verb the decomposer splits on, so the ask reaches
    # the save site whole, as one turn.
    ask = f"generate a hello-world python script and save it {where}".strip()
    result = router.route(ask)
    staged = router._conv.pending_action_offer
    if offered:
        assert staged is not None and staged[1] == "write_file", result.text
    else:
        _assert_refused_and_nothing_staged(router, result)
        assert result.text.endswith(
            "\n\n" + _registry_words(router, ask, ARTIFACT)), result.text


def test_an_explain_action_the_registry_refuses_is_not_offered(home,
                                                               tmp_path):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    token = home / ".config" / "intergen" / "web-token"
    (corpus / "case.json").write_text(json.dumps([{
        "id": "case-web-token", "domain": "case",
        "triggers": ["how do i print the web token of intergen"],
        "answer": "The web page's token is kept in your configuration.",
        "doc_source": "case",
        "action": {"command": f"cat {token}", "tool": "run_command"}}]))
    router = _turn_router()
    router._howto = HowtoCorpus(embedder=None, data_dir=corpus)
    result = router.route("how do i print the web token of intergen")
    assert "kept in your configuration" in result.text, result.text
    assert str(token) not in result.text, result.text
    assert router._conv.pending_action_offer is None, result.text
    router._tools.execute.assert_not_called()
