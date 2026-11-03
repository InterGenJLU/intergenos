"""A package search drops the kind of program, and a no-match names no package.

"Is there a <name> app installed?" searched the package index for "<name>
app", matched nothing, and the answer said the application was absent from
the machine while its package was installed. The search now drops the generic
nouns (app, application, program and their plurals) before it runs, and a
search that matches nothing is answered in code as no package of that name in
the package index, never as an application missing from the machine.
"""

from __future__ import annotations

from unittest import mock

import pytest

from intergen.interfaces.types import ToolResult
from intergen.intents import register_all_intents
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import ToolRegistry
from intergen.tools.manage_packages import ManagePackagesTool


@pytest.fixture(autouse=True)
def _no_wiki_index(monkeypatch):
    """The router builds its wiki index at construction; it is not asked here."""
    monkeypatch.setattr("intergen.wiki_retrieval.WikiRetrieval",
                        lambda *_args, **_kwargs: None)


@pytest.mark.parametrize("query, searched", [
    ("tmux app", "tmux"),
    ("the htop App", "the htop"),
    ("an image editing program", "an image editing"),
    ("note-taking applications", "note-taking"),
    ("apps for music", "for music"),
    ("app-indicator", "app-indicator"),
])
def test_the_search_drops_the_generic_nouns(query, searched):
    commands = ManagePackagesTool().build_commands(
        {"action": "search", "query": query}, pkm="pkm")
    assert commands == [["pkm", "search", searched]]


def test_a_search_for_nothing_but_the_kind_builds_no_command():
    tool = ManagePackagesTool()
    assert tool.build_commands({"action": "search", "query": "an app"},
                               pkm="pkm") == [["pkm", "search", "an"]]
    assert tool.build_commands({"action": "search", "query": "application"},
                               pkm="pkm") is None
    assert tool.validate_arguments({"action": "search", "query": "programs"})


def test_a_question_about_an_app_searches_its_name():
    matcher = SemanticMatcher(embedder=None)
    register_all_intents(matcher)
    registry = ToolRegistry()
    registry.discover_tools()
    router = ConversationRouter(tool_registry=registry,
                                semantic_matcher=matcher, llm=None,
                                lock_dispatch=True)
    calls: list = []

    def record(call, **_kwargs):
        calls.append(registry.get_tool(call.name).build_commands(
            call.arguments, pkm="pkm"))
        return ToolResult(call_id=call.call_id, name=call.name,
                          content="not run: the test records the call",
                          success=False, executed=False)
    registry.execute = mock.Mock(side_effect=record)
    router.route("Is there a tmux app installed on here?")
    assert calls == [[["pkm", "search", "tmux"]]]


def test_a_search_that_matched_nothing_names_no_package():
    said = ConversationRouter._template_synthesis(
        "is there a zebracalc app installed?",
        "  No packages matching 'zebracalc'\n", "manage_packages")
    assert said == ("There's no package named 'zebracalc' in the package "
                    "index.")
    assert "machine" not in said


def test_the_no_match_answer_is_the_package_tools_alone():
    assert ConversationRouter._template_synthesis(
        "is there a zebracalc app installed?",
        "No packages matching 'zebracalc'", "run_command") != (
        "There's no package named 'zebracalc' in the package index.")


def test_a_search_with_matches_is_not_answered_by_the_no_match_line():
    said = ConversationRouter._template_synthesis(
        "is there a tmux app installed?",
        "Search results for 'tmux' (1 matches):\n"
        "    tmux  3.6b  [extra]  [installed]\n        Terminal multiplexer",
        "manage_packages")
    assert said is None or "no package named" not in said
