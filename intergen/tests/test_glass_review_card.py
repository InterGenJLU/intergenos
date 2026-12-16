"""The review card's sent frame and the answer it received are visible in glass."""

import asyncio
from types import SimpleNamespace

import pytest

from intergen import glass, tool_registry, web_server
from intergen.interfaces.provenance import DispatchDecision, Provenance
from intergen.interfaces.types import ToolCall


def test_review_card_frame_and_own_deny_are_joined_and_secret_removed(
        tmp_path, monkeypatch):
    log = glass.GlassLogger(log_dir=str(tmp_path))
    monkeypatch.setattr(glass, "_glass", log)
    secret = "postgresql://intergen:hunter2@localhost:5432/intergen"
    turn_id = "planted-review-card"
    call = ToolCall(
        name="run_command",
        arguments={"command": f"/usr/bin/echo {secret}"},
        call_id="planted-card",
        source_of_request=Provenance.USER_DIRECT,
    )
    decision = DispatchDecision(
        action="hold_for_review",
        effective_provenance=Provenance.USER_DIRECT,
        needs_pkexec=False,
        reason="Held for review",
    )
    risk_tier = tool_registry._classify_risk_tier(
        tool_registry._builtin_tool(call.name), call.arguments, call.name)
    frames = []
    ctx = SimpleNamespace(open_gates={}, gate_stops={}, gate_end_reasons={},
                          client_id="planted", ws=None)

    class Socket:
        async def send_json(self, frame):
            frames.append(frame)
            if frame.get("type") == "gate_prompt":
                ctx.open_gates[frame["tool_call_id"]].set_result("deny")

    ctx.ws = Socket()
    stub = SimpleNamespace(
        _card_action_description=web_server.WebServer._card_action_description)
    with glass.turn(turn_id, "test"):
        answer = asyncio.run(web_server.WebServer._render_review_card(
            stub, ctx, turn_id, call, risk_tier, decision,
            precise=True, card_id=call.call_id))

    assert answer == "denied"
    assert [frame["type"] for frame in frames] == ["gate_prompt", "gate_resolved"]
    assert secret in frames[0]["card"]["command"]
    rows = list(glass.read_rows(tmp_path / "glass.jsonl"))
    shown = [row for row in rows if row["phase"] == "consent"
             and row["event"] == "review_card_shown"]
    answered = [row for row in rows if row["phase"] == "consent"
                and row["event"] == "review_card_answer"]
    assert len(shown) == 1, rows
    assert len(answered) == 1, rows
    assert shown[0]["turn_id"] == answered[0]["turn_id"] == turn_id
    assert shown[0]["detail"]["card_id"] == call.call_id
    assert answered[0]["detail"] == {
        "card_id": call.call_id,
        "tool": call.name,
        "call_name_missing": False,
        "answer": "deny",
        "outcome": "denied",
    }
    assert secret not in (tmp_path / "glass.jsonl").read_text()
    assert "<redacted:url-with-password>" in (tmp_path / "glass.jsonl").read_text()


def test_real_review_callback_keeps_the_card_and_answer_on_the_turn(
        tmp_path, monkeypatch):
    log = glass.GlassLogger(log_dir=str(tmp_path))
    monkeypatch.setattr(glass, "_glass", log)
    turn_id = "planted-review-callback"
    call = ToolCall(
        name="run_command", arguments={"command": "/usr/bin/echo hello"},
        call_id="planted-bridge-card",
        source_of_request=Provenance.USER_DIRECT,
    )
    decision = DispatchDecision(
        action="hold_for_review",
        effective_provenance=Provenance.USER_DIRECT,
        needs_pkexec=False, reason="Held for review",
    )
    frames = []
    ctx = SimpleNamespace(open_gates={}, gate_stops={}, gate_end_reasons={},
                          client_id="planted", ws=None)

    class Socket:
        async def send_json(self, frame):
            frames.append(frame)
            if frame.get("type") == "gate_prompt":
                ctx.open_gates[frame["tool_call_id"]].set_result("deny")

    class WebStub:
        _card_action_description = staticmethod(
            web_server.WebServer._card_action_description)
        _render_review_card = web_server.WebServer._render_review_card

        def _governance_hard_deny(self, _call):
            return False

    ctx.ws = Socket()
    stub = WebStub()
    stub._tools = SimpleNamespace(get_tool=tool_registry._builtin_tool)

    async def serve():
        callback = web_server.WebServer._make_web_review_callback(
            stub, ctx, turn_id, asyncio.get_running_loop())
        return await asyncio.to_thread(callback, call, decision)

    with glass.turn(turn_id, "test"):
        choice = asyncio.run(serve())

    assert choice == "deny"
    assert [frame["type"] for frame in frames] == ["gate_prompt", "gate_resolved"]
    rows = list(glass.read_rows(tmp_path / "glass.jsonl"))
    paired = [row for row in rows if row["phase"] == "consent"
              and row["event"] in ("review_card_shown", "review_card_answer")]
    assert [(row["event"], row["turn_id"]) for row in paired] == [
        ("review_card_shown", turn_id), ("review_card_answer", turn_id)]


@pytest.mark.parametrize("ended", [False, True])
def test_card_rows_keep_the_sent_frame_when_the_call_loses_its_name(
        tmp_path, monkeypatch, ended):
    observed = []
    for missing in (False, True):
        state = tmp_path / ("missing" if missing else "intact")
        state.mkdir()
        monkeypatch.setattr(glass, "_glass", glass.GlassLogger(log_dir=str(state)))
        call = ToolCall(name="run_command", arguments={"command": "/usr/bin/echo hi"},
                        call_id="card-1", source_of_request=Provenance.USER_DIRECT)
        tier = tool_registry._classify_risk_tier(
            tool_registry._builtin_tool(call.name), call.arguments, call.name)
        frames = []
        ctx = SimpleNamespace(open_gates={}, gate_stops={}, gate_end_reasons={},
                              client_id="planted", ws=None)

        class Socket:
            async def send_json(self, frame):
                frames.append(frame.copy())
                if frame.get("type") == "gate_prompt":
                    if missing:
                        del call.name
                    if ended:
                        ctx.gate_end_reasons[call.call_id] = "conversation ended"
                    ctx.open_gates[call.call_id].set_result("deny")

        ctx.ws = Socket()
        stub = SimpleNamespace(
            _card_action_description=web_server.WebServer._card_action_description)
        with glass.turn("card-planted", "web"):
            answer = asyncio.run(web_server.WebServer._render_review_card(
                stub, ctx, "card-planted", call, tier,
                precise=True, card_id=call.call_id))
        rows = [(row["event"], row["detail"])
                for row in glass.read_rows(state / "glass.jsonl")
                if row["event"] in ("review_card_shown", "review_card_answer")]
        observed.append((answer, frames, rows))
    assert observed[0][:2] == observed[1][:2]
    for normal, missing_row in zip(observed[0][2], observed[1][2]):
        assert normal[0] == missing_row[0]
        assert {k: v for k, v in normal[1].items() if k != "call_name_missing"} == {
            k: v for k, v in missing_row[1].items() if k != "call_name_missing"}
        assert normal[1]["call_name_missing"] is False
        assert missing_row[1]["call_name_missing"] is True
    assert [row[0] for row in observed[1][2]] == [
        "review_card_shown", "review_card_answer"]
    assert observed[1][0] == ("ended" if ended else "denied")
    print("card_missing_name", ended, repr(observed[1]), flush=True)
