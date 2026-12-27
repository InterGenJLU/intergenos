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
