"""Exercise the whole question and the local evidence behind each answer."""

from datetime import datetime
from types import SimpleNamespace

import pytest

from intergen.class_routes import earlier_run, machine_state


class _Router:
    def _direct_answer_result(self, _typed, text, *_names, **_fields):
        return text


def _tell(route, question):
    return route.answer(_Router(), SimpleNamespace(user_input=question, t0=0.0), question)


@pytest.mark.parametrize("question", (
    "when did i last restart", "when did i last reboot my pc", "when was my last reboot",
    "when did this laptop last boot", "when was this machine last restarted",
    "what time did i restart this laptop", "when was the last time this pc booted",
))
def test_machine_start(tmp_path, monkeypatch, question):
    # The record of the runs before this one cannot be read here; where it can, it tells more.
    monkeypatch.setattr(earlier_run, "answer", lambda *_turn: None)
    monkeypatch.setattr(machine_state, "_ROOT", tmp_path, raising=False)
    (tmp_path / "proc").mkdir()
    (tmp_path / "proc/stat").write_text("cpu 1 2 3\nbtime 1700000000\nintr 5\n")
    answer = _tell(machine_state, question)
    assert answer and datetime.fromtimestamp(1700000000).strftime("%Y-%m-%d") in answer
    assert "you restarted" not in answer.lower()


@pytest.mark.parametrize("value", ("", "btime -1", "btime bad", "btime 1\nbtime 2", "btime 9999999999999"))
def test_no_time_is_invented(tmp_path, monkeypatch, value):
    monkeypatch.setattr(machine_state, "_ROOT", tmp_path, raising=False)
    (tmp_path / "proc").mkdir()
    (tmp_path / "proc/stat").write_text(value)
    assert "uptime -s" in _tell(machine_state, "when did i last restart")


@pytest.mark.parametrize("question", (
    "when did i last restart firefox", "when do i have to reboot", "how do i restart",
    "restart my laptop", "when was the server last restarted", "why did my laptop restart",
))
def test_machine_start_is_not_an_action_or_service_query(question):
    assert _tell(machine_state, question) is None
