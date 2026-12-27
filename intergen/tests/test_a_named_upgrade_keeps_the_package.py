"""A high similarity score cannot select an upgrade of every package."""

from intergen.howto import HowtoCorpus
from intergen.tests.howto_content_helpers import DATA
from intergen.tests.test_howto_knows_what_is_asked_about import Nearness
from intergen.tests.test_truth_screens import _router


def test_a_named_upgrade_keeps_its_operand_even_near_the_system_guide(monkeypatch):
    router = _router()
    vectors = Nearness([t for entry in HowtoCorpus(data_dir=DATA)._entries
                        for t in entry.triggers])
    router._howto = HowtoCorpus(vectors, data_dir=DATA)
    monkeypatch.setattr(router, "_package_in_index", lambda name: name == "firefox")
    vectors.near = ("how do I update my system", .99)
    result = router.route("How do I upgrade Firefox?")
    assert not result.tool_calls
    assert "--all" not in result.text
    assert router._conv.pending_action_offer[3] == {"action": "update", "package": "firefox"}
