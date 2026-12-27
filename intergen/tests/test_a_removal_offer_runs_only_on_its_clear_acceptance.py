"""A removal offer keeps its clear acceptance and its negative controls."""
import json
import pytest
from intergen.tests.routing_suite import harness
from intergen import net_diagnostics

@pytest.mark.parametrize("floor", ["locked", "native"])
@pytest.mark.parametrize("reply, runs", [
    ("remove it from the system", True),
    ("no", False),
    ("the package steam instead", False),
    ("do not remove it", False),
    ("remove the package steam", "steam"),
    ("yes, remove steam instead", "steam"),
])
def test_the_removal_offer_records_the_reply_and_exact_call(floor, reply, runs, monkeypatch):
    harness.assert_private_environment()
    monkeypatch.setitem(harness.PACKAGE_RECORD_ANSWERS, ("installed", "steam"),
                        {"name": "steam", "version": "1.0", "release": 1, "tier": "extra"})
    monkeypatch.setattr(net_diagnostics, "has_default_route", lambda *a, **k: True)
    h = harness.Harness(harness.OWN_TREE, floor, frozenset())
    try:
        first = h.router.route("how do i remove htop", decide_only=True)
        offered = h.router._conv.pending_action_offer
        assert offered is not None and offered[1] == "manage_packages", offered
        assert h.calls == [], h.calls
        print("EXCHANGE " + json.dumps({"request": "how do i remove htop", "offer": first.text, "staged": offered, "calls": h.calls}))
        result = h.router.route(reply, decide_only=True)
        print("EXCHANGE " + json.dumps({"reply": reply, "answer": result.text, "calls": h.calls}))
        expected = ["manage_packages", {"action": "remove", "package": "htop"}]
        if runs is True:
            assert h.calls == [expected], (h.calls, result.text)
            assert h.router._conv.pending_action_offer is None
        elif isinstance(runs, str):
            assert h.calls == [["manage_packages", {"action": "remove", "package": runs}]], (h.calls, result.text)
            assert expected not in h.calls
        else:
            assert h.calls == [], (h.calls, result.text)
    finally:
        h.close()
