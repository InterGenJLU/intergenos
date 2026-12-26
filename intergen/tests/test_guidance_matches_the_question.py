"""Teaching a specific task must preserve its subject, scope and authority."""

import pytest

from intergen.tests.test_truth_screens import _router


@pytest.fixture(scope="module", params=[True, False], ids=["locked", "native"])
def router(request):
    return _router(locked=request.param)


def reply(router, question):
    router.reset_conversation_state()
    answer = router.route(question)
    assert not answer.tool_calls
    return answer.text


@pytest.mark.parametrize("question", [
    "How do I create a user account for the first time?",
    "How do I add a new user?",
    "How do I add a second user account for someone in my house?",
    "How do I create a guest account for a child?",
])
def test_account_creation_distinguishes_an_administrator_from_a_guest(router, question):
    text = reply(router, question)
    assert "useradd" in text
    assert text.index("full administrator") < text.index("usermod")
    assert "child" in text and "guest" in text
