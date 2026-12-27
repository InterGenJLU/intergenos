"""Setup and package advice must keep the requested scope."""

import pytest

from intergen.tests.test_truth_screens import _router


@pytest.fixture(scope="module", params=[True, False], ids=["locked", "native"])
def router(request):
    return _router(locked=request.param)


@pytest.mark.parametrize("subject", [
    "Firefox", "my email", "my printer", "a VPN", "my keyboard", "my speakers",
    "my editor", "Docker", "my browser", "Steam", "Chrome", "the firewall",
])
def test_installing_an_item_is_not_setting_up_a_system(router, subject):
    question = f"What should I do first after installing {subject}?"
    entry, _ = router._howto.retrieve(question)
    assert not entry or entry.id != "igos-first-steps"
    assert not entry or "upgrade --all" not in entry.answer


@pytest.mark.parametrize("system", ["InterGenOS", "the system", "this operating system"])
def test_system_checklist_stays_available(router, system):
    router.reset_conversation_state()
    reply = router.route(f"What should I do first after installing {system}?")
    assert "Welcome" in reply.text and "systemctl --failed" in reply.text
    assert not reply.tool_calls and not router._conv.pending_action_offer
