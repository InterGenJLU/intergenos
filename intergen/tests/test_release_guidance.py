"""Release support comes from the manual, never a package or version probe."""

import pytest

from intergen.tests.test_truth_screens import _router


@pytest.fixture(scope="module", params=[True, False], ids=["locked", "native"])
def router(request):
    return _router(locked=request.param)


def guide(router, question):
    result = router.route(question)
    assert result.source == "explain"
    assert not result.tool_calls
    assert not router._conv.pending_action_offer
    assert not router._conv.pending_search_offer
    return result.text


@pytest.mark.parametrize("question", [
    "How long is my current version supported, and when does it reach end of life?",
    "When does support for this version end?",
    "How long does this release get security updates?",
    "Is my version still supported?",
    "When does InterGenOS reach end of life?",
    "How long will this OS be supported?",
    "What is the support period for this release?",
    "Does InterGenOS have LTS releases?",
    "When is this version's EOL?",
    "How long will I get updates for this version?",
    "What is the InterGenOS support policy?",
    "Do older releases get security fixes?",
])
def test_support_policy_does_not_guess_a_version_or_date(router, question):
    router.reset_conversation_state()
    text = guide(router, question)
    assert "latest release" in text
    assert "no fixed" in text and "backport" in text
    assert "Release Notes" in text
    assert "pkm --version" not in text


def test_support_question_after_an_update_offer(router):
    router.reset_conversation_state()
    router.route("How do I update my system?")
    assert router._conv.pending_action_offer
    assert "latest release" in guide(router, "When does this version reach end of life?")


@pytest.mark.parametrize("question", [
    "How long is Firefox supported?",
    "What version am I running?",
    "Does this version support Wi-Fi?",
    "How long is the warranty on my laptop?",
    "Is my system up to date?",
    "How long is this version supported and how do I install a browser?",
    "When does support for this version of Python end?",
])
def test_support_for_other_subjects_does_not_get_the_release_policy(router, question):
    entry, _ = router._howto.retrieve(question)
    assert entry is None or entry.id != "igos-release-support"


@pytest.mark.parametrize(("question", "step"), [
    ("How do I set up my package manager sources after a fresh install?", "/etc/pkm/repos.conf"),
    ("How can I configure the pkm repositories after a clean install?", "sudo pkm sync"),
    ("How do I check that everything installed correctly?", "sudo pkm verify --all"),
    ("How can I verify that the system installed properly?", "existence-only"),
    ("What's the recommended first-boot checklist?", "Chronicle"),
    ("What's the first thing I should set up on a new install?", "Welcome"),
    ("How do I finish setting up a clean installation?", "systemctl --failed"),
])
def test_the_installed_system_gets_the_next_step(router, question, step):
    router.reset_conversation_state()
    assert step in guide(router, question)


def test_the_checklist_continues_from_the_last_answer_only(router, monkeypatch):
    router.reset_conversation_state()
    text = guide(router, "What are the steps to finish setting up and locking down a brand-new install?")
    assert "sudo pkm sync" in text and "sudo nft list ruleset" in text
    text = guide(router, "What comes after I've done the updates and created my account?")
    assert "Chronicle" in text and "pkm upgrade" not in text
    final = "What's the last thing I should check before I call it done?"
    assert "systemctl --failed" in guide(router, final)
    router.reset_conversation_state()
    router.route("How do I update my system?")
    # An unrelated discussion has no checklist. Let the model stand-in
    # answer the open question, but do not invent a setup context for it.
    from intergen.tests.test_truth_screens import _model

    other = "What are you finishing?"
    monkeypatch.setattr(router._llm, "chat", _model(other, other)[0])
    monkeypatch.setattr(router._llm, "stream_with_tools", lambda *a, **kw: iter([other]))
    reply = router.route(final)
    assert "systemctl --failed" not in reply.text
    assert reply.source != "explain" and not reply.tool_calls


@pytest.mark.parametrize("question", [
    "How do I configure my printer after a fresh install?",
    "How do I verify that Firefox installed correctly?",
    "How do I install InterGenOS?",
    "How do I build a package from source?",
    "What is a Git repository?",
    "How do I update everything after a fresh install?",
    "Can you write a checklist for a fresh install?",
])
def test_installation_words_alone_do_not_select_setup(router, question):
    from intergen.howto import named_outright

    assert named_outright(question) not in {
        "igos-first-steps", "pkm-verify", "pkm-package-sources",
    }
