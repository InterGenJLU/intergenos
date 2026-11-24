"""A yes with another ask never stores the offered preference.

With the offer to remember "vim" standing after "i prefer vim", the person's
"yes, but i prefer emacs" stored vim and told them so: any reply that opened
with a yes was the acceptance of the staged value.

These tests hold, on both floors: a yes that carries more than the
acceptance never writes the staged value; a bare yes and "sure" still do.
"""
from __future__ import annotations

from unittest import mock

import pytest

from intergen.memory import MemoryManager
from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import (
    _router, capture)


@pytest.fixture(params=["locked_floor", "native"])
def router(request, tmp_path):
    router = _router(locked=request.param == "locked_floor")
    router._memory = MemoryManager(str(tmp_path / "memory.db"))
    return router


def stage_vim(router):
    router._conv.pending_memory_offer = ("preference", "preference", "vim",
                                         "i prefer vim")
    store = mock.Mock(wraps=router._memory.store)
    router._memory.store = store
    return store


def stored_values(store):
    return [call.args[1] if len(call.args) > 1 else call.kwargs.get("value")
            for call in store.call_args_list]


@pytest.mark.parametrize("reply", [
    "yes, but i prefer emacs", "yes, i actually prefer emacs",
    "sure, remember that i prefer nano",
])
def test_a_yes_with_another_ask_does_not_store_the_staged_value(router, reply):
    capture(router)
    store = stage_vim(router)
    result = router.route(reply, decide_only=True)
    assert "vim" not in stored_values(store), (reply, result.text)


@pytest.mark.parametrize("reply", ["yes", "yes please"])
def test_a_yes_to_the_offer_still_stores_it(router, reply):
    capture(router)
    store = stage_vim(router)
    result = router.route(reply, decide_only=True)
    assert stored_values(store) == ["vim"], (reply, result.text)
