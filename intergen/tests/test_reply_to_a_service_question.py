# SPDX-License-Identifier: GPL-3.0-or-later
"""Only the next name answers the last clause's own service question."""
from unittest.mock import patch

import pytest

from intergen.readings import unit
from intergen.router import ConversationRouter
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)
from intergen.tools.manage_services import ManageServicesTool


ASK = "check what services are running and restart the one that's stopped"
UNITS = {"status": "ok", "errors": [], "readings": [
    {"name": "sshd.service", "load_state": "loaded", "active_state": "active", "sub_state": "running"},
    {"name": "cups.service", "load_state": "loaded", "active_state": "inactive", "sub_state": "dead"},
]}


@pytest.fixture(params=[True, False], ids=["locked", "native"])
def exchange(request):
    locked = request.param
    router = router_without_a_model(locked=locked)
    reviews = []

    def deny(call, decision):
        reviews.append((call.name, dict(call.arguments)))
        return "deny"

    def ask(question=ASK):
        the_model_drafts(router, "An unrelated answer.", locked=locked)
        # The second turn must use the real route for a resolved name.
        with this_machine(router, route=True):
            result = router.route(question, review_callback=deny)
        assert not reviews
        return result

    def answer(text):
        the_model_drafts(router, "An unrelated answer.", locked=locked)
        with patch("intergen.router.glass.emit"):
            return router.route(text, review_callback=deny)

    def known(name, **kwargs):
        if name in ("sshd", "cups", "NetworkManager", "yes.service", "no.service"):
            return "known", name, ""
        return "unknown", "", "not in the service manager's list"

    with (patch.object(unit, "listed", return_value=UNITS),
          patch.object(ConversationRouter, "_read_service_unit", side_effect=known) as checked,
          patch.object(ManageServicesTool, "_read_service_unit", side_effect=known),
          patch.object(ManageServicesTool, "execute", side_effect=AssertionError("no change")) as run):
        yield router, ask, answer, reviews, checked
        run.assert_not_called()


def test_the_named_service_reaches_review_only(exchange):
    router, ask, answer, reviews, checked = exchange
    assert ask().text.endswith("Which service did you mean?")
    checked.reset_mock()
    result = answer("cups")
    assert reviews == [("manage_services", {"action": "restart", "service": "cups"})], result.text
    assert any(call.args[0] == "cups" for call in checked.call_args_list)
    assert "declined" in result.text and router._conv.pending_referent_gap is None


@pytest.mark.parametrize("question,reply,unit_name", [
    ("Show which services are running, then restart the inactive one.", "cups", "cups"),
    ("Check what daemons are running and restart whichever has failed.", "cups", "cups"),
    ("Tell me which services are running; restart the stopped service.", "cups", "cups"),
    ("What services are running? Restart the one that's inactive.", "cups", "cups"),
    ("Show running daemons. Restart the one that stopped.", "network", "NetworkManager"),
    (ASK, "network", "NetworkManager"),
    (ASK, "no.service", "no.service"),
    (ASK, "yes.service", "yes.service"),
])
def test_list_then_choose_one_checked_service(exchange, question, reply, unit_name):
    router, ask, answer, reviews, checked = exchange
    first = ask(question)
    assert "Running system services" in first.text
    assert first.text.endswith("Which service did you mean?")
    checked.reset_mock()
    result = answer(reply)
    assert any(call.args[0] == unit_name for call in checked.call_args_list)
    assert reviews == [("manage_services", {"action": "restart", "service": unit_name})]
    assert "declined" in result.text and router._conv.pending_referent_gap is None


@pytest.mark.parametrize("text", [
    "What services are running on another machine? Restart the stopped service.",
    "Show running services; don't restart the inactive one",
    "Show running services; explain how to restart the inactive one",
    "Which services are running? Restart cups",
    "List running services and restart all of them",
])
def test_only_a_local_list_and_an_unnamed_restart_form_a_pair(text):
    from intergen.class_routes import services
    assert not services.list_then_restart(text)


@pytest.mark.parametrize("other", [
    "no", "yes", "cancel", "never mind", "cups?", "cups and sshd", "do not restart cups",
    "thanks", "what year was Linux created?", "",
])
def test_any_other_reply_spends_the_question(exchange, other):
    router, ask, answer, reviews, checked = exchange
    assert ask().text.endswith("Which service did you mean?")
    checked.reset_mock()
    answer(other)
    assert router._conv.pending_referent_gap is None and not reviews
    if other in ("cancel", "no", "yes", "cups?", "never mind"):
        checked.assert_not_called()
    answer("cups")
    assert not reviews


@pytest.mark.parametrize("question", [
    "restart the one that's stopped and what year was Linux created",
    "check what services are running and stop it",
    "check what services are running and explain what a restart does",
])
def test_another_act_or_nonfinal_question_never_arms_restart(exchange, question):
    router, ask, answer, reviews, _ = exchange
    ask(question)
    assert router._conv.pending_referent_gap != ("restart", "service")
    answer("cups")
    assert not reviews
