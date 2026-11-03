"""A core-count question reads lscpu, never nproc.

nproc counts the logical CPUs the kernel schedules, twice the cores on a
processor that runs two threads per core, and the keyword selector answered
"how many cores" with it, stated as cores ("This machine has 8 CPU cores." on
a four-core laptop). The question now runs lscpu, whose summary carries the
model with its counts, and its answer is the CPU summary.
"""

from __future__ import annotations

from unittest import mock

import pytest

from intergen.interfaces.types import ToolResult
from intergen.intents import register_all_intents
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import ToolRegistry

# lscpu's shape for a four-core processor running two threads per core.
LSCPU = """Architecture:             x86_64
CPU(s):                   8
On-line CPU(s) list:      0-7
Vendor ID:                GenuineIntel
Model name:               Example(R) Core(TM) Q5-1000 CPU @ 1.00GHz
Thread(s) per core:       2
Core(s) per socket:       4
Socket(s):                1
"""


@pytest.fixture(autouse=True)
def _no_wiki_index(monkeypatch):
    """The router builds its wiki index at construction; it is not asked here."""
    monkeypatch.setattr("intergen.wiki_retrieval.WikiRetrieval",
                        lambda *_args, **_kwargs: None)


@pytest.mark.parametrize("question", [
    "How many cores are in this laptop?",
    "how many cores do I have",
    "how many cores does my machine have?",
])
def test_a_core_count_question_runs_lscpu(question):
    matcher = SemanticMatcher(embedder=None)
    register_all_intents(matcher)
    registry = ToolRegistry()
    registry.discover_tools()
    router = ConversationRouter(tool_registry=registry,
                                semantic_matcher=matcher, llm=None,
                                lock_dispatch=True)
    calls: list = []

    def record(call, **_kwargs):
        calls.append((call.name, dict(call.arguments)))
        return ToolResult(call_id=call.call_id, name=call.name,
                          content="not run: the test records the call",
                          success=False, executed=False)
    registry.execute = mock.Mock(side_effect=record)
    router.route(question)
    assert calls == [("run_command", {"command": "lscpu"})], question


def test_the_core_count_answer_is_the_cpu_summary():
    said = ConversationRouter._template_synthesis(
        "how many cores do I have?", LSCPU, "run_command",
        executed_command="lscpu", succeeded=True)
    assert said is not None and said.startswith("CPU: Example Core Q5-1000"), said
