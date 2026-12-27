"""First login, release notes and current machine readings are different requests."""

import pytest

from intergen.class_routes import this_system
from intergen.howto import named_outright
from intergen.interfaces.types import HardwareTierLevel
from intergen.tests.test_truth_screens import _router


@pytest.fixture(scope="module", params=[True, False], ids=["locked", "native"])
def desktop(request):
    tier = HardwareTierLevel.TIER_1 if request.param else HardwareTierLevel.TIER_2
    return _router(locked=request.param, tier=tier)


@pytest.fixture
def router(desktop):
    desktop.reset_conversation_state()
    return desktop


def guide(router, query):
    reply = router.route(query)
    assert reply.source == "explain"
    assert not reply.tool_calls
    assert not router._conv.pending_action_offer
    assert not router._conv.pending_search_offer
    return reply.text


@pytest.mark.parametrize("query", [
    "I just installed the system, what now?",
    "what should I do after installing?",
    "what should I do first on this computer?",
    "I'm new here, where do I start?",
    "I just installed InterGenOS, what now?",
    "I just installed this OS, what now?",
    "It's my first time here. Where should I begin?",
    "I just installed, what now?",
    "First time using this system. How can I get started?",
    "I've just finished installing. What's next?",
    "I am new to InterGenOS, what now?",
    "What do I do first after installing?",
])
def test_first_login(router, query):
    text = guide(router, query)
    for step in ("Welcome", "sudo pkm sync", "sudo pkm upgrade --all",
                 "sudo pkm verify --all", "systemctl --failed", "Chronicle"):
        assert step in text
    assert "Forge" not in text and "Reboot" not in text


@pytest.mark.parametrize(("query", "expected"), [
    ("what can I do with this system?", "Firefox"),
    ("where can I read about this system?", "index.html"),
    ("how do I learn to use this?", "Welcome"),
])
def test_getting_oriented(router, query, expected):
    assert expected in guide(router, query)


@pytest.mark.parametrize("query", [
    "I just installed gimp, what now?",
    "I'm new to Firefox, where do I start?",
    "It's my first time using this printer, what now?",
    "I'm new here, where do I start with Python?",
    "I just installed this OS, how do I set up email?",
    "What should I do first on this computer to install a printer?",
    "Is there a newer version of this system monitor?",
    "What is new in this release of Firefox?",
    "How do I learn to use this keyboard?",
    "I just installed the system, what now and how do I install gimp?",
    "How do I learn to use this printer?",
    "What can I do with this system service?",
])
def test_named_subjects_keep_their_own_answer(query):
    assert named_outright(query) not in {
        "igos-first-steps", "igos-desktop-tour", "igos-learn", "igos-release-notes", "igos-newer-release",
    }


def release(root, monkeypatch, version):
    monkeypatch.setattr(this_system, "_ROOT", root)
    (root / "etc").mkdir(exist_ok=True)
    (root / "etc/os-release").write_text(f'PRETTY_NAME="InterGenOS {version}"\n')


@pytest.mark.parametrize("query", [
    "is there a newer version of this system?",
    "Is there a newer InterGenOS release?",
    "Is this the latest release of InterGenOS?",
])
def test_newer_release_is_not_a_package_upgrade(router, tmp_path, monkeypatch, query):
    release(tmp_path, monkeypatch, "R777.3")
    answer = guide(router, query)
    assert "R777.3" in answer and "repo.intergenos.org/iso/" in answer
    assert "haven't checked" in answer
    assert "pkm" not in answer


@pytest.mark.parametrize(("version", "feature"), [
    ("R001.4 (Revival)", "certificate"),
    ("R001.5", "dock"),
    ("R777.3", "CHANGELOG"),
])
def test_changes_match_the_installed_release(router, tmp_path, monkeypatch, version, feature):
    release(tmp_path, monkeypatch, version)
    answer = guide(router, "what is new in this release?")
    assert version in answer and feature in answer
    assert "Release Notes" in answer and "pkm" not in answer
    if version == "R777.3":
        assert "dock" not in answer and "certificate" not in answer


def test_no_version_is_invented(router, tmp_path, monkeypatch):
    monkeypatch.setattr(this_system, "_ROOT", tmp_path)
    answer = guide(router, "is there a newer version of this system?")
    assert "/etc/os-release" in answer and "couldn't read" in answer
    assert "repo.intergenos.org/iso/" in answer


def test_the_version_is_still_read_from_the_machine(router, tmp_path, monkeypatch):
    release(tmp_path, monkeypatch, "R777.3")
    assert "R777.3" in router.route("which version am I running?").text


def test_new_question_after_setup(router):
    guide(router, "I'm new here, where do I start?")
    assert "Release Notes" in guide(router, "what is new in this release?")


@pytest.mark.parametrize("query", [
    "Is there a newer version?",
    "What is new in this release of GNOME?",
    "Is there a newer version of this computer game?",
])
def test_no_system_comparison_for_an_unnamed_or_other_product(query):
    assert named_outright(query) not in {"igos-newer-release", "igos-release-notes"}
