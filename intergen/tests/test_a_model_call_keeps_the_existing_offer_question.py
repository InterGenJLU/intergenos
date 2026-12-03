"""A model's call for an offered object keeps the existing question."""
import asyncio
import json
import pytest
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.router import HeldByTheDispatchGate
from intergen.web_server import WebServer, ConnectionContext
from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import _router, capture
from intergen.tests.test_compound_howto_routing import embedding_choice, entry
from intergen.tests.test_a_package_call_without_its_package_takes_the_one_named import _Model, _WS

@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("path", ["tools", "panel"])
@pytest.mark.parametrize("forbidden", [False, True], ids=["no-acceptance", "no-tools"])
def test_the_models_call_preserves_the_question_without_dispatch(locked, path, forbidden, monkeypatch):
    monkeypatch.setattr("intergen.net_diagnostics.has_default_route", lambda: True)
    router = _router(locked=locked)
    calls = capture(router)
    with embedding_choice(router, entry(router, "pkm-how-do-i-install-steam"), 0.9):
        offer = router.route("how do I install steam?")
    print("EXCHANGE " + json.dumps({"offer": offer.text, "calls": calls}))
    reply = "do not use tools" if forbidden else "no"
    answer = router.route(reply, decide_only=True)
    assert calls == []
    print("EXCHANGE " + json.dumps({"reply": reply, "answer": answer.text, "calls": calls}))
    call = ToolCall(name="manage_packages", arguments={"action": "install", "package": "steam"},
                    call_id="offered-install", source_of_request=Provenance.USER_DIRECT)
    if path == "tools":
        if forbidden:
            held = router._execute_the_models_call(call)
            assert isinstance(held, ToolResult) and held.outcome == "turn_forbids_tools", held
            words = held.content
        else:
            with pytest.raises(HeldByTheDispatchGate) as caught:
                router._execute_the_models_call(call)
            held = caught.value.result
            assert held.source == "explain_offer_ask_once", held
            words = held.text
    else:
        model = _Model(call)
        server = WebServer(router=router, llm=model, tools=router._tools, governance=None)
        ctx = ConnectionContext(client_id="proof", source_interface="web", ws=_WS(),
                                conversation=router._conv)
        async def stream():
            queue = asyncio.Queue()
            sentinel = object()
            await queue.put(call)
            await queue.put(sentinel)
            return await server._process_llm_stream(ctx, "proof", queue, sentinel,
                                                    [], [], [], [], [], turn_text=reply)
        words = asyncio.run(stream())
    print("EXCHANGE " + json.dumps({"model_call": call.name, "answer": words, "calls": calls}))
    assert calls == []
    if not forbidden:
        assert "steam" in words and "yes or no" in words, words
        assert router._conv.pending_action_offer is not None
    else:
        assert "not to run commands or use tools" in words, words
