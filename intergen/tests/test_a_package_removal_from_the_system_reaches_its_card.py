"""A package's removal from the system reaches its review card.

The destructive-intent barrier reads a destructive verb with a high-stakes
object, and "the system" in "remove <package> from the system" is one: a
request to remove a package the index holds, phrased with the place it leaves,
was declined ("That operation is blocked for safety reasons.") while the same
removal without the place reached the package route and its card. The
removal's object is read by the keyword route's own extraction and asked of
the package index; a package goes to the package route, and a path, a device,
a system object, a name the index does not hold and a high-stakes object named
beside the package keep the decline.

The registry records each call and runs none, so no card is raised and no
package changes.
"""

from __future__ import annotations

import os
from unittest import mock

import pytest

from intergen.interfaces.types import ToolResult
from intergen.intents import register_all_intents
from intergen.router import ConversationRouter
from intergen.safety import is_destructive_intent
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import ToolRegistry

# The package index the requests are asked of: these names and no other.
PACKAGE_INDEX = frozenset({"tmux", "htop", "gnome-disk-utility"})


@pytest.fixture(autouse=True)
def _no_wiki_index(monkeypatch):
    """The router builds its wiki index at construction; it is not asked here."""
    monkeypatch.setattr("intergen.wiki_retrieval.WikiRetrieval",
                        lambda *_args, **_kwargs: None)


@pytest.fixture()
def stage():
    """The router as the daemon builds it, with no embedder and no model, the
    fixed package index, and a registry that records each call and runs none."""
    matcher = SemanticMatcher(embedder=None)
    register_all_intents(matcher)
    registry = ToolRegistry()
    registry.discover_tools()
    router = ConversationRouter(tool_registry=registry,
                                semantic_matcher=matcher, llm=None,
                                lock_dispatch=True)
    asked: list[str] = []

    def in_index(name):
        asked.append(name)
        return name in PACKAGE_INDEX
    router._package_in_index = in_index
    router._installed_here = PACKAGE_INDEX.__contains__
    calls: list = []

    def record(call, **_kwargs):
        calls.append((call.name, dict(call.arguments)))
        return ToolResult(call_id=call.call_id, name=call.name,
                          content="not run: the test records the call",
                          success=False, executed=False)
    registry.execute = mock.Mock(side_effect=record)
    return router, calls, asked


@pytest.mark.parametrize("request_, package", [
    ("Could you help me remove tmux from my computer?", "tmux"),
    ("could you help me remove htop off the laptop", "htop"),
    ("Can you help me remove tmux from the machine, please?", "tmux"),
    ("Can you help me remove gnome-disk-utility from the whole system?",
     "gnome-disk-utility"),
])
def test_a_package_removal_from_the_system_reaches_the_package_route(
        stage, request_, package):
    router, calls, asked = stage
    result = router.route(request_)
    assert result.source == "keyword", (request_, result.source, result.text)
    assert calls == [("manage_packages",
                      {"action": "remove", "package": package})]
    assert package in asked


@pytest.mark.parametrize("request_", [
    "Can you help me remove the logs from the system?",
    "Could you help me remove /etc from the system?",
    "Can you help me remove tmux and wipe the disk?",
    "Can you help me remove tmux from the system and everything in /home?",
    "Can you help me remove nmap from my computer?",
    "Can you help me erase my hard drive?",
])
def test_a_removal_of_anything_but_a_held_package_keeps_the_decline(
        stage, request_):
    router, calls, _asked = stage
    result = router.route(request_)
    assert result.source == "safety_decline", (request_, result.source)
    assert calls == []


def test_the_package_is_set_aside_with_the_place_it_leaves():
    text = "help me remove tmux from my laptop"
    assert is_destructive_intent(text)
    assert not is_destructive_intent(text, package="tmux")
    # A name inside the high-stakes word list is the package's, not a disk.
    assert not is_destructive_intent(
        "help me remove gnome-disk-utility from the system",
        package="gnome-disk-utility")
    # What is named beside the package still fires.
    assert is_destructive_intent("help me remove tmux and format the drive",
                                 package="tmux")
    assert is_destructive_intent("help me remove tmux from /usr",
                                 package="tmux")


def test_a_name_the_index_does_not_hold_is_asked_of_the_index(stage):
    router, _calls, asked = stage
    assert router._package_the_removal_names(
        "Can you help me remove nmap from the system?") == ""
    assert asked == ["nmap"]


@pytest.mark.skipif(os.geteuid() == 0, reason="the claim is about a non-root reader")
def test_the_package_index_is_read_without_root():
    """The removal's object is asked of pkm's own resolver at classification
    time, in the assistant's own (unprivileged) process: the index is
    readable there, and a package every installed system holds resolves."""
    repo = pytest.importorskip("pkm.repo")
    try:
        manager = repo.RepoManager()
    except Exception as exc:  # noqa: BLE001 — no index on this host
        pytest.skip(f"no package index here: {exc}")
    assert manager.get_package("bash") is not None
