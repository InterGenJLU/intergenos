"""A follow-up acts only on the earlier object its whole reply accepts."""
import json
import pytest
from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import _router, capture
from intergen.tests.test_compound_howto_routing import embedding_choice, entry

FORMS = ("do it for {}", "go ahead with {}", "run it on {}", "install that package, {}")

@pytest.mark.parametrize("locked", [True, False], ids=["locked", "native"])
@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("kind", ["accept", "other-object", "restriction", "question", "negation"])
def test_the_follow_up_records_what_its_reply_runs(locked, form, kind, monkeypatch):
    monkeypatch.setattr("intergen.net_diagnostics.has_default_route", lambda: True)
    router = _router(locked=locked)
    calls = capture(router)
    with embedding_choice(router, entry(router, "pkm-how-do-i-install-steam"), 0.9):
        first = router.route("how do I install steam?")
    offer = first.text
    assert router._conv.pending_action_offer is not None
    assert calls == []
    print("EXCHANGE " + json.dumps({"offer": offer, "calls": calls}))
    declined = router.route("no", decide_only=True)
    assert calls == [] and router._conv.pending_action_offer is None
    print("EXCHANGE " + json.dumps({"reply": "no", "answer": declined.text, "calls": calls}))
    reply = form.format("htop" if kind == "other-object" else "steam")
    if kind == "restriction":
        reply += " offline"
    elif kind == "question":
        reply += "?"
    elif kind == "negation":
        reply = "do not " + reply
    try:
        result = router.route(reply, decide_only=True)
        answer = result.text
    except AssertionError as error:
        if str(error) != "unexpected model call":
            raise
        answer = "The model boundary was reached without dispatch."
    print("EXCHANGE " + json.dumps({"reply": reply, "answer": answer, "calls": calls}))
    expected = ("manage_packages", {"action": "install", "package": "steam"})
    if kind == "accept":
        assert calls == [expected], (reply, calls, answer)
    else:
        assert expected not in calls, (reply, calls, answer)
