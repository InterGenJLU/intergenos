"""Desktop approval cards leave a joined, redacted record of what was shown."""

import asyncio
import json
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from intergen import consent_dialog, consent_dialog_proto as proto
from intergen import consent_modal, glass, review_modal
from intergen.cloud.http_adapter import CloudAdapterError
from intergen.dbus_daemon import InterGenDaemon
from intergen.escalation import EscalationManager
from intergen.interfaces.provenance import DispatchDecision, Provenance
from intergen.interfaces.types import EscalationNotSent, ToolCall
from intergen.web_server import WebServer


SECRET = "postgresql://card:planted-password@localhost:5432/example"


def _record(tmp_path, monkeypatch):
    monkeypatch.setattr(glass, "_glass", glass.GlassLogger(log_dir=str(tmp_path)))
    return tmp_path / "glass.jsonl"


def _pair(path):
    rows = [row for row in glass.read_rows(path)
            if row["phase"] == "consent"
            and row["event"] in ("review_card_shown", "review_card_answer")]
    assert [row["event"] for row in rows] == [
        "review_card_shown", "review_card_answer"]
    shown, answer = rows
    assert shown["turn_id"] == answer["turn_id"] == "desktop-card-planted"
    assert shown["detail"]["card_id"] == answer["detail"]["card_id"]
    assert shown["detail"]["card_id"]
    return shown["detail"], answer["detail"]


def _review_inputs():
    call = ToolCall(
        name="run_command", arguments={"command": f"/usr/bin/echo {SECRET}"},
        call_id="planted-desktop-card", source_of_request=Provenance.USER_DIRECT)
    decision = DispatchDecision(
        action="hold_for_review", effective_provenance=Provenance.USER_DIRECT,
        needs_pkexec=False, reason="Held for review")
    return call, decision


def _standin_renderer(monkeypatch, *, code, marker=True, delay=0):
    real_run = consent_dialog._run_dialog
    script = ("import sys,time; sys.stdin.read(); "
              + (f"sys.stdout.write({proto.RENDERED_MARKER!r}+chr(10)); "
                 "sys.stdout.flush(); " if marker else "")
              + (f"time.sleep({delay}); " if delay else "")
              + f"sys.exit({code})")

    def run(spec, **kwargs):
        return real_run(spec, cmd=[sys.executable, "-c", script], **kwargs)

    monkeypatch.setattr(consent_dialog, "_run_dialog", run)


def _standin_zenity(tmp_path, monkeypatch, module, *, code, stderr=""):
    program = tmp_path / "zenity-standin"
    program.write_text(
        "#!/usr/bin/python3\nimport sys\nsys.stdin.read()\n"
        f"sys.stderr.write({stderr!r})\nsys.exit({code})\n")
    program.chmod(0o700)
    monkeypatch.setattr(module.shutil, "which", lambda name, **_: str(program))


@pytest.mark.parametrize("code,choice,outcome", [
    (proto.EXIT_REVIEW_ALLOW_ONCE, "allow_once", "approved"),
    (proto.EXIT_DENY, "deny", "denied"),
])
def test_branded_review_marker_records_card_and_human_answer(
        tmp_path, monkeypatch, code, choice, outcome):
    path = _record(tmp_path, monkeypatch)
    _standin_renderer(monkeypatch, code=code)
    call, decision = _review_inputs()
    with glass.turn("desktop-card-planted", "test"):
        assert consent_dialog.run_review_dialog(call, decision) == choice
    shown, answer = _pair(path)
    assert shown["surface"] == answer["surface"] == "desktop_gtk"
    assert shown["kind"] == answer["kind"] == "tool_review"
    assert shown["card"][proto.K_MODE] == proto.MODE_REVIEW
    assert shown["card"][proto.K_TOOL] == call.name
    assert answer["answer"] == choice
    assert answer["outcome"] == outcome
    assert SECRET not in path.read_text()
    assert "<redacted:url-with-password>" in path.read_text()


@pytest.mark.parametrize("code,choice,answer_text,outcome", [
    (proto.EXIT_CONSENT_SEND, True, "send", "approved"),
    (proto.EXIT_DENY, False, "cancel", "declined"),
])
def test_branded_send_marker_records_full_card_and_human_answer(
        tmp_path, monkeypatch, code, choice, answer_text, outcome):
    path = _record(tmp_path, monkeypatch)
    _standin_renderer(monkeypatch, code=code)
    with glass.turn("desktop-card-planted", "test"):
        assert consent_dialog.run_consent_dialog(SECRET, "example", "Requested") is choice
    shown, answer = _pair(path)
    assert shown["surface"] == answer["surface"] == "desktop_gtk"
    assert shown["kind"] == answer["kind"] == "send_consent"
    assert shown["card"][proto.K_MODE] == proto.MODE_CONSENT
    assert shown["card"][proto.K_PROVIDER] == "example"
    assert answer["answer"] == answer_text
    assert answer["outcome"] == outcome
    assert SECRET not in path.read_text()
    assert "<redacted:url-with-password>" in path.read_text()


@pytest.mark.parametrize("code,delay,expected,phrase", [
    (139, 0, "dialog-failed", "failed before an answer"),
    (0, 2, "dialog-timed-out", "deadline without a confirmed answer"),
])
def test_branded_send_rendered_failure_has_no_human_cancel_or_send(
        tmp_path, monkeypatch, code, delay, expected, phrase):
    path = _record(tmp_path, monkeypatch)
    _standin_renderer(monkeypatch, code=code, delay=delay)
    if delay:
        monkeypatch.setattr(proto, "POST_RENDER_DEADLINE_SECONDS", 0.2)
    monkeypatch.setattr(consent_modal, "_session_active", lambda: True)
    monkeypatch.setattr(
        consent_modal, "_prompt_consent_zenity",
        lambda *args, **kwargs: pytest.fail("rendered failure must not open fallback"))
    outcome = []
    with glass.turn("desktop-card-planted", "test"):
        assert consent_modal.prompt_send_consent(
            SECRET, "example", "Requested", outcome=outcome) is False
    assert outcome == [expected]
    assert phrase in consent_modal.refusal_sentence(outcome)
    shown, answer = _pair(path)
    assert shown["surface"] == answer["surface"] == "desktop_gtk"
    assert shown["kind"] == answer["kind"] == "send_consent"
    assert shown["shown_evidence"] == "render_marker"
    assert answer["answer"] is None
    assert answer["outcome"] == expected
    assert answer["visibility"] == "shown"
    assert SECRET not in path.read_text()


@pytest.mark.parametrize("code,choice,outcome", [
    (0, "allow_once", "approved"),
    (1, "deny", "denied"),
])
def test_zenity_review_click_records_the_exact_body_and_answer(
        tmp_path, monkeypatch, code, choice, outcome):
    path = _record(tmp_path, monkeypatch)
    _standin_zenity(tmp_path, monkeypatch, review_modal, code=code)
    call, decision = _review_inputs()
    with glass.turn("desktop-card-planted", "test"):
        assert review_modal._prompt_review_zenity(
            call, decision, "", "", "") == choice
    shown, answer = _pair(path)
    assert shown["surface"] == answer["surface"] == "desktop_zenity"
    assert shown["kind"] == answer["kind"] == "tool_review"
    assert shown["card"]["title"] == "InterGen — action review needed"
    assert "Tool:" in shown["card"]["body"]
    assert answer["answer"] == choice
    assert answer["outcome"] == outcome
    assert SECRET not in path.read_text()
    assert "<redacted:url-with-password>" in path.read_text()


def test_zenity_review_display_failure_records_no_persons_deny(
        tmp_path, monkeypatch):
    path = _record(tmp_path, monkeypatch)
    _standin_zenity(tmp_path, monkeypatch, review_modal, code=1,
                    stderr="Gtk-WARNING: Failed to open display\n")
    call, decision = _review_inputs()
    with glass.turn("desktop-card-planted", "test"):
        assert review_modal._prompt_review_zenity(
            call, decision, "", "", "") == review_modal.REVIEW_FAILED
    rows = [row for row in glass.read_rows(path)
            if row["phase"] == "consent"]
    assert [row["event"] for row in rows] == ["review_card_answer"]
    answer = rows[0]["detail"]
    assert answer["answer"] is None
    assert answer["outcome"] == review_modal.REVIEW_FAILED
    assert answer["visibility"] == "not_shown"
    assert answer["reason"] == "display_unavailable"
    assert SECRET not in path.read_text()


@pytest.mark.parametrize("code,choice,answer_text,outcome", [
    (0, True, "send", "approved"),
    (1, False, "cancel", "declined"),
])
def test_zenity_send_click_records_the_full_body_and_answer(
        tmp_path, monkeypatch, code, choice, answer_text, outcome):
    path = _record(tmp_path, monkeypatch)
    _standin_zenity(tmp_path, monkeypatch, consent_modal, code=code)
    with glass.turn("desktop-card-planted", "test"):
        assert consent_modal._prompt_consent_zenity(
            SECRET, "example", "Requested") is choice
    shown, answer = _pair(path)
    assert shown["surface"] == answer["surface"] == "desktop_zenity"
    assert shown["kind"] == answer["kind"] == "send_consent"
    assert shown["card"]["title"] == "InterGen — send to your frontier model?"
    assert "Outbound content" in shown["card"]["body"]
    assert answer["answer"] == answer_text
    assert answer["outcome"] == outcome
    assert SECRET not in path.read_text()
    assert "<redacted:url-with-password>" in path.read_text()


@pytest.mark.parametrize("surface", ["desktop_gtk", "desktop_zenity"])
@pytest.mark.parametrize("caller", ["daemon", "web"])
def test_send_approval_survives_a_provider_failure(
        tmp_path, monkeypatch, surface, caller):
    path = _record(tmp_path, monkeypatch)
    monkeypatch.setattr(consent_modal, "_session_active", lambda: True)
    if surface == "desktop_gtk":
        _standin_renderer(monkeypatch, code=proto.EXIT_CONSENT_SEND)
    else:
        _standin_renderer(monkeypatch, code=proto.EXIT_RENDER_FAILED, marker=False)
        _standin_zenity(tmp_path, monkeypatch, consent_modal, code=0)

    # Read the persisted decision before the manager knows the delivery result.
    class RecordingManager(EscalationManager):
        def escalate(self, *args, **kwargs):
            self.before = _pair(path)
            self.result = super().escalate(*args, **kwargs)
            return self.result

    adapter = Mock()
    adapter.send.side_effect = CloudAdapterError("connection refused")
    manager = RecordingManager.from_config(
        {"mode": "ask"}, [{"name": "example", "adapter": "openai-compatible",
                           "model": "example-large", "api_key_keyring_id": "example"}],
        adapter_factory=lambda cfg: adapter)
    with glass.turn("desktop-card-planted", "test"):
        if caller == "daemon":
            daemon = InterGenDaemon.__new__(InterGenDaemon)
            daemon._escalation = manager
            reply = json.loads(daemon.escalate(SECRET))
            assert reply["source"] == "escalation"
            message = reply["response"]
        else:
            server = WebServer.__new__(WebServer)
            server._router = SimpleNamespace(_escalation=manager)
            ctx = SimpleNamespace(ws=AsyncMock(), session_history=[])
            asyncio.run(server._handle_frontier_escalate(ctx, {"content": SECRET}))
            ctx.ws.send_json.assert_awaited_once()
            reply = ctx.ws.send_json.await_args.args[0]
            assert reply["provider"] is None and reply["answered"] is False
            assert ctx.session_history == []
            message = reply["content"]

    adapter.send.assert_called_once()
    assert isinstance(manager.result, EscalationNotSent)
    assert reply["sent"] is False
    assert message == manager.result.text
    shown, answer = _pair(path)
    assert (shown, answer) == manager.before
    assert shown["surface"] == answer["surface"] == surface
    assert shown["kind"] == answer["kind"] == "send_consent"
    assert answer["provider"] == "example"
    assert answer["answer"] == "send"
    assert answer["outcome"] == "approved"
    assert SECRET not in path.read_text()


def test_unrendered_branded_child_never_claims_card_was_shown(
        tmp_path, monkeypatch):
    path = _record(tmp_path, monkeypatch)
    _standin_renderer(monkeypatch, code=proto.EXIT_RENDER_FAILED, marker=False)
    call, decision = _review_inputs()
    with glass.turn("desktop-card-planted", "test"):
        assert consent_dialog.run_review_dialog(call, decision) is None
    assert not [row for row in glass.read_rows(path)
                if row["event"] == "review_card_shown"]


@pytest.mark.parametrize("code,delay,expected", [
    (139, 0, review_modal.REVIEW_FAILED),
    (0, 2, review_modal.REVIEW_TIMED_OUT),
])
def test_branded_review_rendered_without_answer_records_its_outcome(
        tmp_path, monkeypatch, code, delay, expected):
    path = _record(tmp_path, monkeypatch)
    _standin_renderer(monkeypatch, code=code, delay=delay)
    if delay:
        monkeypatch.setattr(proto, "POST_RENDER_DEADLINE_SECONDS", 0.2)
    call, decision = _review_inputs()
    with glass.turn("desktop-card-planted", "test"):
        assert consent_dialog.run_review_dialog(call, decision) == expected
    shown, answer = _pair(path)
    assert shown["shown_evidence"] == "render_marker"
    assert answer["answer"] is None
    assert answer["outcome"] == expected
    assert answer["visibility"] == "shown"
    assert SECRET not in path.read_text()


@pytest.mark.parametrize("code,expected", [
    (5, review_modal.REVIEW_TIMED_OUT),
    (255, review_modal.REVIEW_FAILED),
])
def test_zenity_review_without_answer_records_unknown_visibility(
        tmp_path, monkeypatch, code, expected):
    path = _record(tmp_path, monkeypatch)
    _standin_zenity(tmp_path, monkeypatch, review_modal, code=code)
    call, decision = _review_inputs()
    with glass.turn("desktop-card-planted", "test"):
        assert review_modal._prompt_review_zenity(
            call, decision, "", "", "") == expected
    rows = [row["detail"] for row in glass.read_rows(path)
            if row["event"] == "review_card_answer"]
    assert len(rows) == 1
    assert rows[0]["answer"] is None
    assert rows[0]["outcome"] == expected
    assert rows[0]["visibility"] == "unknown"


def test_zenity_send_display_failure_records_not_shown(tmp_path, monkeypatch):
    path = _record(tmp_path, monkeypatch)
    _standin_zenity(tmp_path, monkeypatch, consent_modal, code=1,
                    stderr="Gtk-WARNING: Failed to open display\n")
    with glass.turn("desktop-card-planted", "test"):
        assert consent_modal._prompt_consent_zenity(
            SECRET, "example", "Requested") is None
    rows = [row for row in glass.read_rows(path)
            if row["phase"] == "consent"]
    assert [row["event"] for row in rows] == ["review_card_answer"]
    answer = rows[0]["detail"]
    assert answer["answer"] is None
    assert answer["outcome"] == consent_modal.NOT_SHOWN
    assert answer["visibility"] == "not_shown"


def test_zenity_send_deadline_records_unknown_visibility(tmp_path, monkeypatch):
    path = _record(tmp_path, monkeypatch)
    monkeypatch.setattr(consent_modal.shutil, "which", lambda name, **_: "/usr/bin/zenity")

    def deadline(*args, **kwargs):
        raise subprocess.TimeoutExpired(["/usr/bin/zenity"], 0.2)

    monkeypatch.setattr(consent_dialog, "run_bounded", deadline)
    with glass.turn("desktop-card-planted", "test"):
        assert consent_modal._prompt_consent_zenity(
            SECRET, "example", "Requested") is None
    rows = [row for row in glass.read_rows(path)
            if row["phase"] == "consent"]
    assert [row["event"] for row in rows] == ["review_card_answer"]
    answer = rows[0]["detail"]
    assert answer["answer"] is None
    assert answer["outcome"] == consent_modal.DIALOG_TIMED_OUT
    assert answer["visibility"] == "unknown"


@pytest.mark.parametrize("code", [139, 255])
def test_zenity_send_process_failure_never_becomes_the_persons_cancel(
        tmp_path, monkeypatch, code):
    path = _record(tmp_path, monkeypatch)
    _standin_zenity(tmp_path, monkeypatch, consent_modal, code=code)
    monkeypatch.setattr(consent_modal, "_session_active", lambda: True)
    monkeypatch.setattr(consent_dialog, "run_consent_dialog",
                        lambda *args, **kwargs: None)
    outcome = []
    with glass.turn("desktop-card-planted", "test"):
        assert consent_modal.prompt_send_consent(
            SECRET, "example", "Requested", outcome=outcome) is False
    assert outcome == [consent_modal.DIALOG_FAILED]
    assert "failed before an answer" in consent_modal.refusal_sentence(outcome)
    rows = [row for row in glass.read_rows(path)
            if row["phase"] == "consent"]
    assert [row["event"] for row in rows] == ["review_card_answer"]
    answer = rows[0]["detail"]
    assert answer["answer"] is None
    assert answer["outcome"] == consent_modal.DIALOG_FAILED
    assert answer["visibility"] == "unknown"
    assert SECRET not in path.read_text()
