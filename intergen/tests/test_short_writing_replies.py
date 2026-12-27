# SPDX-License-Identifier: GPL-3.0-or-later
"""A short draft answers the turn that requested it, on either generation path."""
import pytest

from intergen import route_dispatch as rd
from intergen.interfaces.types import Message, MessageRole
from intergen.llm import ContextMessage, LLMRouter, question_text, tool_request_messages
from intergen.tests.test_requested_changes import machine


@pytest.mark.parametrize("question, reply", [
    ("suggest a name for a coffee shop", "Copper Kettle"),
    ("what rhymes with table?", "cable fable gable label sable stable"),
    ("change this to past tense: I walk to school", "I walked to school"),
    ("capitalize this: new york city", "New York City"),
])
@pytest.mark.parametrize("deferred", [True, False])
def test_only_the_question_named_with_confidence_allows_short_words(machine, monkeypatch, question, reply, deferred):
    router = machine.router
    llm = LLMRouter(config=None)
    margin = rd.kind_named("words").least_margin
    machine._fresh("")
    monkeypatch.setattr(router, "_named", lambda _: rd.Named("words", margin))
    answer = router.route(question, decide_only=deferred)
    machine._stop_where_an_ask_was_not_stated()
    assert answer.source in ("llm_freeform", "llm_tools")
    if deferred:
        # A different turn may run before the original answer is composed.
        machine._fresh("")
        monkeypatch.setattr(router, "_named", lambda _: rd.Named("words", margin - .001))
        later = router.route("suggest a name for a cafe", decide_only=True)
        with router.bind_turn(later):
            llm._run_semantic_health(reply, router._build_messages("suggest a name for a cafe"))
            assert "short_nonsense" in llm._last_semantic_flags
        with router.bind_turn(answer):
            messages = router._build_messages(question)
    else:
        call = router._llm.chat if answer.source == "llm_freeform" else router._llm.stream_with_tools
        messages = list(call.call_args.args[0])
    messages.append(ContextMessage(role=MessageRole.USER, content="A reminder"))
    assert question_text(messages) == question
    system, _, last = tool_request_messages(messages)
    assert llm._to_openai_messages([last]) == [{"role": "user", "content": question}]
    for request in (messages, [system, last]):
        llm._run_semantic_health(reply, request)
        assert not llm._last_semantic_flags
        llm._run_semantic_health(reply + "\ufffd", request)
        assert "charset_sanity" in llm._last_semantic_flags
    llm._run_semantic_health("plepp", [system, last, Message(role=MessageRole.USER, content="Remove htop")])
    assert "short_nonsense" in llm._last_semantic_flags
