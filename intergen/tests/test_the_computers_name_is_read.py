# SPDX-License-Identifier: GPL-3.0-or-later
"""The computer's name is read, in the words people use for it, and never left to a model to make up."""
import pytest

from intergen.interfaces.types import ToolResult
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model, the_model_drafts
from intergen.tools.run_command import RunCommandTool


@pytest.fixture(params=(True, False), ids=("locked", "native"))
def router(request, monkeypatch):
    made = router_without_a_model(locked=request.param)
    the_model_drafts(made, "It is called MadeUp.", locked=request.param)
    made.ran = []

    def run(tool, arguments):
        made.ran.append(arguments["command"])
        return ToolResult(call_id="", name="run_command", success=True, content="copper")

    monkeypatch.setattr(RunCommandTool, "execute", run)
    return made


@pytest.mark.parametrize("question", (
    "what's my computer's name?", "What is this computer's name", "what’s my laptop’s name?", "what is the name of this computer?",
    "what's the name of my PC?", "what is my computer called?",
))
def test_the_name_is_the_one_the_machine_has(router, question):
    answer = router.route(question)
    assert "copper" in answer.text and "MadeUp" not in answer.text, answer.text
    assert router.ran == ["hostname"]


@pytest.mark.parametrize("request_", (
    "how do I change my computer's name?", "change my computer's name to bob", "what is a good name for my computer?",
    "what's the name of the computer in 2001: A Space Odyssey?", "what is a computer's name?", "can I change my computer's name?",
))
def test_a_change_or_another_name_is_no_question_for_it(router, request_):
    router.route(request_)
    assert "hostname" not in router.ran
