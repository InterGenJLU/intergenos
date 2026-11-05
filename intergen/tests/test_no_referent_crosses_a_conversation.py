# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A referent one conversation named is not the object of another
conversation's "it": a router serving several conversations binds each turn
to its own conversation, and nothing one conversation said is read by the
next."""
import pytest
from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere


@pytest.mark.parametrize('primer', ("install nginx", "what is nginx?", "tell me about the nginx package"))
@pytest.mark.parametrize('request_', ("install it", "install that package", "uninstall this software"))
def test_no_referent_crosses_bind_conversation(primer, request_):
    case = _Elsewhere()
    router = case._router()
    first, second = router.new_conversation(), router.new_conversation()
    with router.bind_conversation(first):
        case._turn(router, primer)
    case.dispatched.clear()
    with router.bind_conversation(second):
        result = case._turn(router, request_)
    assert not any("nginx" in str(arguments) for _name, arguments in case.dispatched), case.dispatched
    assert "nginx" not in result.text.lower(), result.text
    assert router._pending_action_offer is None or "nginx" not in str(router._pending_action_offer)


def test_the_same_conversation_reads_its_own_referent():
    # The instrument's positive control: inside one conversation the referent
    # is read, so a referent that crossed would be seen by the cell above.
    case = _Elsewhere()
    router = case._router()
    first = router.new_conversation()
    with router.bind_conversation(first):
        case._turn(router, "install nginx")
        case.dispatched.clear()
        result = case._turn(router, "uninstall it")
    seen = str(case.dispatched) + result.text + str(router._pending_action_offer)
    assert "nginx" in seen.lower(), seen
