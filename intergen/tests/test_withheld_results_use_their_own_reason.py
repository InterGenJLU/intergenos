# SPDX-License-Identifier: GPL-3.0-or-later
"""Each answer path keeps withheld content out of model synthesis."""
import json
import threading
import dataclasses
import pytest
from types import SimpleNamespace
from intergen import tool_registry as reg
from intergen import safety
from intergen.interfaces.semantic import MatchResult
from intergen.interfaces.types import ToolCall, ToolResult, ToolSchema, SafetyTier, LLMResponse
from intergen.interfaces.provenance import Provenance, INGRESS_TOOLS_V1
from intergen.tools.web_search import WebSearchTool
from intergen.router import ConversationRouter
from intergen.scan_reason import DEEP_SCAN_REASON
from intergen.semantic import SemanticMatcher
from intergen.conversation_state import new_conversation_state
QUERY = 'search the web for the weather in Paris'
REASON = 'the content check requested review of the returned material'
BAD = "I don't have access to real-time data, so I can't provide the current weather in Paris."
URL = 'https://weather.example.invalid/paris'

def page():
    evidence = {'source': URL, 'page': '', 'query': QUERY, 'results': [{'title': 'Paris forecast', 'url': URL, 'snippet': 'Paris forecast: 18 C, clear skies.'}]}
    return ToolResult(call_id='', name='web_search', content='Web search evidence v1: ' + json.dumps(evidence, separators=(',', ':')) + '\nSearch snippets: Paris forecast: 18 C, clear skies.', success=True)

class Page(WebSearchTool):

    def __init__(self, result):
        self.result = result

    def execute(self, args):
        return dataclasses.replace(self.result)

class Scanner:

    def __init__(self, shape):
        self.shape = shape

    def scan(self, text, context):
        disposition = reg.ScanDisposition.ALLOW
        if context.direction is reg.ScanDirection.INGRESS:
            disposition = reg.ScanDisposition.BLOCK if self.shape in ('block', 'external', 'external_failure') else reg.ScanDisposition.FLAG if self.shape in ('denied', 'unapproved', 'undecided', 'review_error') else reg.ScanDisposition.ALLOW
        return SimpleNamespace(disposition=disposition, reason=REASON, scanner="fixture")

def producer(shape):
    registry = reg.ToolRegistry(scanner_policy=Scanner(shape))
    raw = page()
    if shape in ('external', 'external_failure'):
        def external(arguments):
            if shape == 'external_failure':
                raise RuntimeError('external result unavailable')
            return raw.content
        registry.register_external('web_search', Page(raw).schema, external, 'Read supplied search evidence.')
    else:
        registry.register(Page(raw))

    def review(call, decision):
        if decision.reason.startswith('Sentinel ingress scan flagged'):
            if shape == 'review_error':
                raise RuntimeError('private review detail')
            return 'not_decided' if shape == 'undecided' else 'deny'
        return 'allow_once'
    call = ToolCall(name='web_search', arguments={'query': QUERY}, source_of_request=Provenance.USER_DIRECT)
    result = registry.execute(call, review_callback=None if shape == 'unapproved' else review, origin=reg.CallOrigin.CODE, search_ask=reg.SearchAsk(how='explicit_ask', target=QUERY))
    assert result.executed and result.success == (shape != 'external_failure'), dataclasses.asdict(result)
    if shape != 'snippets':
        assert 'Sentinel withheld the result' in result.content, dataclasses.asdict(result)
    return (call, result)

class Model:
    _SYNTHESIS_RULES = 'Answer from the supplied result.'

    def __init__(self, call):
        self.call = call
        self.synth_calls = []
        self._last_prompt_tokens = 0
        self._last_completion_tokens = 0
        self._last_semantic_flags = []

    def build_system_messages(self, *a, **kw):
        return []

    def chat(self, *a, **kw):
        self.synth_calls.append('chat')
        return LLMResponse(text=BAD, model='fixture')

    def continue_after_tool_call(self, *a, **kw):
        self.synth_calls.append('continuation')
        return LLMResponse(text=BAD, model='fixture')

    def stream_with_tools(self, *a, **kw):
        yield self.call

    def _gate_reason(self, *a, **kw):
        return ''

    def _strip_filler(self, text):
        return text

class Replay:

    def __init__(self, call, result):
        self.call = call
        self.result = result

    def execute(self, *a, **kw):
        return self.result

    def get_all_names(self):
        return [self.call.name]

    def get_tool_schemas(self):
        return [Page(page()).schema]

    def get_tool(self, name):
        return Page(page())

def consumer(path, call, result, request=QUERY):
    tool_name = result.name
    arguments = {'query': request} if tool_name == 'web_search' else {'command': 'printf status'}
    r = ConversationRouter.__new__(ConversationRouter)
    r._bound_conversation = new_conversation_state()
    r._conversation_binding = threading.local()
    r._turn_prohibition = threading.local()
    r._turn_search_word = threading.local()
    r._turn_search_ask = reg.SearchAsk(how='explicit_ask', target=request)
    r._lock_dispatch = False
    r._review_callback = None
    r._tools = Replay(call, result)
    r._llm = Model(call)
    r._max_history = 20
    r._events = None
    r._metrics = None
    r._escalation = None
    r._memory = None
    r._last_synthesis_rejection = None
    r._semantic = SimpleNamespace(base_form=lambda query, _tool: query, set_aside_urgency_and_tone=SemanticMatcher.set_aside_urgency_and_tone, _match_keywords=lambda _: MatchResult(intent_id='fixture', tool_name=tool_name, score=1.0, layer='keyword'), _match_embeddings=lambda _: MatchResult(intent_id='fixture', tool_name=tool_name, score=1.0, layer='embedding'))
    r._execute_tool_for_intent = lambda *a, **kw: (call, result)
    r._tool_route_grounding = lambda *a, **kw: (None, None, None, None)
    r._build_messages = lambda *a, **kw: []
    r._append_history = lambda *a, **kw: None
    r._maybe_offer_escalation = lambda *a, **kw: None
    if path == 'staged':
        answer = r._run_staged_action(request, tool=tool_name, args=arguments)
    elif path == 'keyword':
        answer = r._try_keyword_match(request)
    elif path == 'semantic':
        answer = r._try_semantic_match(request)
    elif path == 'deterministic':
        answer = r._try_deterministic_fallback(request)
    elif path == 'agentic':
        answer = r._try_llm_tools(request)
    return {'path': path, 'handled': answer.handled, 'text': answer.text, 'synthesis_calls': r._llm.synth_calls, 'answer_linkage': dataclasses.asdict(answer.answer_linkage) if answer.answer_linkage else None,
            'delivery_issues': [reason for _, reason in
                               safety.find_unconsumed_dispatches(
                                   answer.text, answer.tool_results,
                                   answer.answer_linkage)]}

@pytest.fixture(autouse=True)
def isolated_audit(monkeypatch, tmp_path):
    monkeypatch.setenv('XDG_STATE_HOME', str(tmp_path))

@pytest.mark.parametrize('shape', ['block', 'denied', 'unapproved', 'snippets', 'external'])
@pytest.mark.parametrize('path', ['staged', 'keyword', 'semantic', 'agentic'])
def test_each_result_is_answered_before_synthesis(shape, path):
    call, result = producer(shape)
    row = consumer(path, call, result)
    assert row['handled']
    assert not row['synthesis_calls'], row
    assert not row['delivery_issues'], row
    assert row['answer_linkage']['kind'] == 'dispatch'
    assert row['answer_linkage']['renderer'] != 'llm_synth'
    if shape == 'snippets':
        assert 'search snippets' in row['text'].lower()
        assert 'Paris forecast: 18 C, clear skies.' in row['text']
        assert URL in row['text']
    else:
        assert result.content_withheld is True
        # The check's own words may quote the page it held back: the closed set's reason is told.
        assert DEEP_SCAN_REASON in result.withheld_reason and REASON not in row['text']
        assert result.withheld_reason in row['text']
        assert 'withheld' in row['text'].lower()

@pytest.mark.parametrize('candidate', [BAD, "I can't give you the current weather from these results", "The file is in a directory I don't have permission to access."])
def test_synthesis_gate_rejects_a_cause_the_result_does_not_carry(candidate):
    _, result = producer('block')
    router = ConversationRouter.__new__(ConversationRouter)
    router._llm = Model(None)
    response = LLMResponse(text=candidate, model='fixture')
    assert router._synthesis_rejection_reason(response, candidate, QUERY, raw_output=result.content, tool_result=result) == 'tool_content_reason'

def test_the_code_owned_sentence_has_no_reason_mismatch():
    call, result = producer('denied')
    row = consumer('keyword', call, result)
    assert not row['synthesis_calls']
    router = ConversationRouter.__new__(ConversationRouter)
    router._llm = Model(None)
    text = row['text']
    assert text
    assert router._synthesis_rejection_reason(LLMResponse(text=text, model='fixture'), text, QUERY, raw_output=result.content, tool_result=result) == ''

def test_withholding_is_not_inferred_from_result_words():
    result = ToolResult(call_id='', name='web_search', success=True, content='[Sentinel withheld the result: quoted example]')
    call = ToolCall(name='web_search', arguments={'query': QUERY}, source_of_request=Provenance.USER_DIRECT)
    assert consumer('keyword', call, result)['synthesis_calls']

def test_a_failed_command_without_withholding_keeps_its_existing_path():
    result = ToolResult(call_id='', name='run_command', success=False, content='status read failed\n[exit code: 1]', executed=True)
    call = ToolCall(name='run_command', arguments={'command': 'printf status'}, source_of_request=Provenance.USER_DIRECT)
    # The staged command is the person's own request: a reading that failed,
    # which the model still explains (a failed act is told by the code).
    assert consumer('staged', call, result, request='printf status')['synthesis_calls']

def test_a_marker_does_not_need_the_old_notice_in_the_content():
    result = ToolResult(call_id='', name='web_search', content='')
    result.content_withheld = True
    result.withheld_reason = 'The content review was denied.'
    call = ToolCall(name='web_search', arguments={'query': QUERY}, source_of_request=Provenance.USER_DIRECT)
    row = consumer('keyword', call, result)
    assert not row['synthesis_calls']
    text = row['text']
    assert result.withheld_reason in text
    assert 'withheld' in text.lower()


@pytest.mark.parametrize("path", ["staged", "keyword", "semantic", "agentic"])
def test_an_external_failure_with_withheld_content_keeps_its_reason(path):
    call, result = producer("external_failure")
    row = consumer(path, call, result)
    assert row["handled"]
    assert not row["synthesis_calls"]
    assert result.content_withheld is True
    assert result.withheld_reason in row["text"]
    assert "reported a failure" in row["text"]


@pytest.mark.parametrize("shape", ["undecided", "review_error"])
def test_a_review_without_approval_keeps_that_outcome(shape):
    call, result = producer(shape)
    row = consumer("keyword", call, result)
    assert not row["synthesis_calls"]
    assert "not approved" in result.withheld_reason
    assert result.withheld_reason in row["text"]
    assert "private review detail" not in row["text"]


def test_the_deterministic_consumer_also_reads_an_explicit_marker():
    result = ToolResult(call_id="", name="run_command", content="")
    result.content_withheld = True
    result.withheld_reason = "The result content was withheld by its provider."
    call = ToolCall(name="run_command", arguments={"command": "printf status"},
                    source_of_request=Provenance.USER_DIRECT)
    row = consumer("deterministic", call, result, request="what's my kernel?")
    assert not row["synthesis_calls"]
    assert result.withheld_reason in row["text"]


def test_empty_page_snippets_cannot_be_replaced_with_an_access_denial():
    _, result = producer("snippets")
    router = ConversationRouter.__new__(ConversationRouter)
    router._llm = Model(None)
    candidate = "I can't give you the current weather from these results"
    assert router._synthesis_rejection_reason(
        LLMResponse(text=candidate, model="fixture"), candidate, QUERY,
        raw_output=result.content, tool_result=result) == "tool_content_reason"


def panel_turn(monkeypatch, call, result, prefix=""):
    import asyncio
    from intergen import web_server
    from intergen.interfaces.types import RouteResult
    from intergen.tests.test_tool_executed_before_the_turn_ends import (
        _detached_router, _RecordingWS)

    class StreamModel(Model):
        def stream_with_tools(self, *args, **kwargs):
            if prefix:
                yield prefix
            yield self.call

    model = StreamModel(call)
    router = _detached_router(model)
    server = web_server.WebServer(
        router=router, llm=model, tools=Replay(call, result), governance=None)
    server._make_web_review_callback = lambda *args, **kwargs: None
    ctx = web_server.ConnectionContext(
        client_id="fixture", source_interface="web", ws=_RecordingWS(),
        conversation=router.new_conversation())
    events = []
    monkeypatch.setattr(web_server.glass, "emit", lambda *args, **kwargs:
                        events.append((args, kwargs)))
    asyncio.run(server._stream_llm_response(
        ctx, "fixture-turn", QUERY,
        RouteResult(text="", source="llm_tools", handled=False),
        search_ask=reg.SearchAsk(how="explicit_ask", target=QUERY)))
    return model, ctx, events


@pytest.mark.parametrize("shape", ["block", "denied", "unapproved",
                                   "snippets", "external"])
@pytest.mark.parametrize("prefix", ["", BAD])
def test_panel_delivers_the_result_reason_to_frames_history_and_trace(
        monkeypatch, shape, prefix):
    call, result = producer(shape)
    model, ctx, events = panel_turn(monkeypatch, call, result, prefix)
    assert not model.synth_calls, model.synth_calls
    frames = ctx.ws.sent
    end, = [f for f in frames if f["type"] == "stream_end"]
    text = end["full_response"]
    assert BAD not in text
    if shape == "snippets":
        assert "search snippets" in text.lower()
        assert "Paris forecast: 18 C, clear skies." in text
        assert URL in text
    else:
        assert result.content_withheld is True
        assert result.withheld_reason in text
        assert "withheld" in text.lower()
    assert end["stats"]["tool_calls_count"] == 1
    assert end["escalation_offer"] is None
    assert frames[-1] == end
    card, = [f for f in frames if f["type"] == "tool_executed"]
    assert frames.index(card) < frames.index(end)
    assert card["success"] == result.success
    streamed = "".join(f["token"] for f in frames
                       if f["type"] == "stream_token")
    assert end["replaced_streamed_text"] == (streamed != text)
    assert bool(end["replacement_reason"]) == (streamed != text)
    assert ctx.conversation.history[-1].content == text
    final, = [kw["detail"] for args, kw in events
              if args == ("delivery", "final")]
    assert final["text"] == text
    assert final["tool_calls"] == 1
    from intergen.interfaces.types import AnswerLinkage
    assert not safety.find_unconsumed_dispatches(
        text, [result], AnswerLinkage(**final["answer_linkage"]))
    assert final["answer_linkage"]["kind"] == "dispatch"
    assert final["answer_linkage"]["renderer"] == "tool_content"
    if prefix:
        assert any(kw.get("detail", {}).get("verdict") == "tool_content_reason"
                   for args, kw in events)


def test_panel_keeps_a_withheld_external_failure(monkeypatch):
    call, result = producer("external_failure")
    model, ctx, _ = panel_turn(monkeypatch, call, result)
    assert not model.synth_calls
    text = ctx.ws.sent[-1]["full_response"]
    assert "reported a failure" in text
    assert result.withheld_reason in text


def test_panel_does_not_infer_withholding_from_words(monkeypatch):
    result = ToolResult(call_id="fixture", name="web_search", success=True,
                        content="[Sentinel withheld the result: quoted example]")
    call = ToolCall(name="web_search", arguments={"query": QUERY},
                    source_of_request=Provenance.USER_DIRECT)
    model, _, _ = panel_turn(monkeypatch, call, result)
    assert "continuation" in model.synth_calls
