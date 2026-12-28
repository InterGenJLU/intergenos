"""A complete local question can still be answered without a confident classification."""

from types import SimpleNamespace

import pytest

from intergen.router import _LadderTurn
from intergen.tests.test_security_posture_answers import _router


@pytest.mark.parametrize(("question", "expected"), (
    ("how old is the latest backup", "Chronicle"),
    ("when was the last restore point made", "restore point"),
    ("who uses this computer", "local"),
    ("is there a mic on this laptop", "Sound"),
    ("when did i last restart", "computer"),
    ("what is the system locale", "language"),
    ("is vlc on here", "vlc"),
    ("when did i install firefox", "2025-11-10"),
    ("when did i remove firefox", "no successful"),
    ("when was firefox updated", "no successful"),
))
def test_direct_local_answer_before_an_action(monkeypatch, tmp_path, question, expected):
    from intergen.class_routes import account, attached_devices, machine_state, this_system
    for module in (account, attached_devices, machine_state, this_system):
        monkeypatch.setattr(module, "_ROOT", tmp_path, raising=False)
    (tmp_path / "proc").mkdir()
    (tmp_path / "proc/stat").write_text("btime 1700000000\n")
    router = _router()
    router._pkm_record = SimpleNamespace(
        installed=lambda name: {"name": name, "version": "1", "install_date": "2025-11-10T12:00:00+00:00"},
        history=lambda name: [])
    turn = _LadderTurn(question, decide_only=False, review_callback=None)
    turn.offer_stood = turn.refused_offer = False
    turn.t0 = 0.0
    router._turn_forbids_tools = False
    router._turn_text = ""
    result = router._try_direct_answer(question, question, 0.0, turn=turn)
    assert result and result.source == "direct_answer" and expected in result.text
    assert not result.tool_calls
