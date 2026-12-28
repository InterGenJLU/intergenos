# SPDX-License-Identifier: GPL-3.0-or-later
"""A default belongs to the distribution, a current setting to the machine."""
import pytest

from intergen.howto import HowtoCorpus
from intergen.tests.howto_content_helpers import DATA
from intergen.tests.test_requested_changes import machine  # noqa: F401


@pytest.fixture(scope="module")
def manual():
    return HowtoCorpus(data_dir=DATA, embedder=None)


@pytest.mark.parametrize("question, fact", [
    ("what init system is this distribution using", "systemd"),
    ("what desktop does this distribution ship with", "Wayland"),
    ("is a firewall enabled out of the box on InterGenOS", "nftables"),
    ("what firewall is included with this operating system", "nftables"),
    ("which file system does this distro install on", "ext4"),
])
def test_the_model_receives_defaults_instead_of_live_values(machine, monkeypatch, manual, question, fact):
    machine._fresh("")
    router = machine.router
    monkeypatch.setattr(router, "_howto", manual)
    model = router._llm
    clients = (model.chat, model.stream, model.stream_with_tools)
    for client in clients:
        client.reset_mock()
    result = router.route(question)
    prompts = [call.args[0] if call.args else call.kwargs["messages"]
               for client in clients for call in client.call_args_list]
    assert prompts, (result.source, result.text)
    for messages in prompts:
        assert any(fact in m.content and "Linux From Scratch 13.0" in m.content for m in messages)
    assert not machine.calls and not router._conv.pending_action_offer


@pytest.mark.parametrize("question", [
    "How much RAM does this system have?", "Which processor is in this system?",
    "Is the firewall active on this machine?", "Is my disk encrypted?",
])
def test_a_question_about_current_state_keeps_its_reader(machine, manual, monkeypatch, question):
    machine._fresh("")
    monkeypatch.setattr(machine.router, "_howto", manual)
    result = machine.router.route(question)
    assert result.source in {"direct_answer", "keyword", "subject_reading", "system_map",
                             "state_question_guard", "semantic"} or machine.calls, result.source
    assert "Linux From Scratch 13.0" not in result.text
