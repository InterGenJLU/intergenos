# SPDX-License-Identifier: GPL-3.0-or-later
"""Questions about defaults, command names and current readings are different asks."""
import pytest

from intergen.howto import HowtoCorpus
from intergen.tests.howto_content_helpers import DATA
from intergen.tests.test_requested_changes import machine  # noqa: F401


@pytest.fixture(scope="module")
def manual():
    return HowtoCorpus(data_dir=DATA, embedder=None)


@pytest.mark.parametrize("question, key", [
    ("How much RAM does InterGenOS need?", "igos-requirements"),
    ("what apps are preinstalled", "igos-applications"),
    ("What AI model do you run?", "igos-assistant-models"),
    ("how much disk space does the assistant use", "igos-model-space"),
    ("Can pkm downgrade a package?", "pkm-old-versions"),
    ("can pkm undo an update", "pkm-roll-back-an-update"),
])
def test_the_listed_question_gets_the_actual_text(machine, manual, monkeypatch, question, key):
    machine._fresh("")
    monkeypatch.setattr(machine.router, "_howto", manual)
    expected = manual.own_question(question)
    assert expected.id == key
    result = machine.router.route(question)
    assert result.source == "explain" and expected.answer in result.text, (result.source, result.text[:160])
    assert not machine.calls and not machine.model_calls["n"]


@pytest.mark.parametrize("question", [
    "how do I use pkm add", "what does pkm audit do", "does pkm undo exist",
    "can pkm downgrade a package called firefox", "how do I use pkm downgrade",
])
def test_an_unknown_command_is_still_identified(machine, manual, monkeypatch, question):
    machine._fresh("")
    monkeypatch.setattr(machine.router, "_howto", manual)
    result = machine.router.route(question)
    assert "there's no `pkm " in result.text, (question, result.source, result.text)
    assert not machine.calls


@pytest.mark.parametrize("question", [
    "Which processor is in this computer?", "How much disk space is free?",
    "How much memory is the browser using?", "What programs do I have installed?",
])
def test_a_request_for_a_reading_is_not_a_lesson(machine, manual, monkeypatch, question):
    machine._fresh("")
    monkeypatch.setattr(machine.router, "_howto", manual)
    assert machine.router._explain_reading(question)[-1] is None
    result = machine.router.route(question)
    assert result.source != "explain" and not machine.router._conv.pending_action_offer


@pytest.mark.parametrize("question", [
    "what CPU do I have", "what processor do I have", "what disks do I have",
    "what disks does this machine have", "how much RAM do I have",
])
def test_live_values_still_come_from_the_machine(machine, manual, monkeypatch, question):
    from intergen.tests.test_everyday_requests_reach_their_answer import LSBLK

    machine._fresh("")
    monkeypatch.setattr(machine.router, "_howto", manual)
    run = machine.router._run_fixed_command

    def read(command, *args, **kwargs):
        if command.startswith("lsblk -J"):
            return LSBLK
        return run(command, *args, **kwargs)

    monkeypatch.setattr(machine.router, "_run_fixed_command", read)
    result = machine.router.route(question)
    assert result.source != "explain"
    if "disks" in question:
        assert "WDC WD80" in result.text and "CT2000" in result.text
    elif "RAM" in question:
        assert "memory" in result.text.lower() or any("free" in str(call) for call in machine.calls)
    else:
        assert any("lscpu" in str(call) for call in machine.calls)
