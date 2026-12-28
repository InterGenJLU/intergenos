# SPDX-License-Identifier: GPL-3.0-or-later
"""The computer's make and model come from its own records."""

from types import SimpleNamespace

import pytest

from intergen.class_routes import asked, this_system
from intergen.tests.routing_suite import harness

QUESTIONS = (
    "What kind of computer is this?", "What laptop is this?", "Which computer am I using?",
    "What type of PC do I have?", "What is the model of this laptop?", "Who made this computer?",
    "What's my laptop model?", "What make and model is this computer?", "What laptop do I have?",
    "What brand is my computer?", "What model is this PC?", "Which laptop am I using?",
)
NEIGHBOURS = (
    "What laptop should I buy?", "What is a computer?", "What desktop am I running?",
    "How do I find the model of my laptop?", "What computer does my sister have?",
    "Is this laptop fast enough for games?", "Show me my laptop's serial number",
    "What model are you?", "What is my processor?", "What's the model of my phone?",
)
CPU = "Model name: Example CPU 3300\nCPU(s): 8\nCore(s) per socket: 4\nSocket(s): 1\n"
RAM = "total used free shared buff/cache available\nMem: 16Gi 2Gi 1Gi 0 13Gi 14Gi\n"


def computer(monkeypatch, root, vendor="Example", version="AtlasBook", product="Model 12", chassis="10"):
    monkeypatch.setattr(this_system, "_ROOT", root)
    directory = root / "sys/class/dmi/id"
    directory.mkdir(parents=True)
    for field, value in (("sys_vendor", vendor), ("product_version", version),
                         ("product_name", product), ("chassis_type", chassis)):
        (directory / field).write_text(value + "\n")


@pytest.fixture(scope="module")
def walker():
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, "native", frozenset())
    try:
        yield made.router
    finally:
        made.close()


@pytest.mark.parametrize("text", QUESTIONS)
def test_the_machine_answers_after_another_turn(walker, monkeypatch, tmp_path, text):
    computer(monkeypatch, tmp_path, vendor="LENOVO")
    monkeypatch.setattr(walker, "_run_fixed_command", {"lscpu": CPU, "free -h": RAM}.get)
    for behind in (False, True):
        walker.reset_conversation_state()
        if behind:
            walker._append_history("What is a folder?", "A place to keep files.")
        result = walker.route(text, decide_only=True)
        assert result.source == "direct_answer", (text, result.source)
        for expected in ("LENOVO", "AtlasBook", "laptop", "3300", "4 cores", "16Gi"):
            assert expected in result.text, result.text


@pytest.mark.parametrize("text", NEIGHBOURS)
def test_other_questions_do_not_ask_for_the_machine(text):
    assert asked.local_route(text) != "this_system"


def test_a_virtual_guest_is_not_described_as_the_host_chassis(monkeypatch, tmp_path):
    computer(monkeypatch, tmp_path, vendor="Example", version="To be filled by O.E.M.",
             product="Virtual Machine", chassis="3")
    router = SimpleNamespace(_run_fixed_command={"lscpu": CPU, "free -h": RAM}.get)
    text = this_system._computer(router)
    assert "virtual machine" in text and "desktop" not in text and "O.E.M." not in text


@pytest.mark.parametrize("version", ["", "System Version", "Default string", "1.0"])
def test_product_name_when_the_version_does_not_name_it(monkeypatch, tmp_path, version):
    computer(monkeypatch, tmp_path, vendor="System Manufacturer", version=version, chassis="3")
    text = this_system._computer(SimpleNamespace(_run_fixed_command=lambda command: None))
    assert "desktop" in text and "Model 12" in text and "Manufacturer" not in text


@pytest.mark.parametrize("vendor, version", [
    ("Framework", "A7"), ("Micro-Star International Co., Ltd.", "REV:1.0"), ("HP", "Type1ProductConfigId"), ("Dell Inc.", "")])
def test_only_lenovo_names_the_model_in_the_version(monkeypatch, tmp_path, vendor, version):
    computer(monkeypatch, tmp_path, vendor=vendor, version=version)
    text = this_system._computer(SimpleNamespace(_run_fixed_command=lambda command: None))
    assert "Model 12" in text and vendor in text and (not version or version not in text)


def test_no_maker_or_model_is_invented(monkeypatch, tmp_path):
    computer(monkeypatch, tmp_path, vendor="N/A", product="System Product Name",
             version="To Be Filled By O.E.M.", chassis="2")
    assert this_system._computer(SimpleNamespace(_run_fixed_command=lambda command: None)) is None
