# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The quotation, rather than an unrelated page, supplies the example."""
from unittest.mock import Mock

import pytest

from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("question", [
    'What does "if you open a window, the panel changes" mean?',
    'What does "save the file and open it" mean?',
    'What does "if you remove this package, restart the app" mean?',
    'What does "if you stop the service" mean here?',
    'What does the warning "if you delete a folder, its contents go too" mean?',
    'What does the prompt "if you open the file, choose a program" mean?',
])
@pytest.mark.parametrize("defer", [False, True])
def test_meaning_comes_from_the_quoted_sentence(question, locked, defer):
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, "It describes the effect of that choice.", locked=locked)
    router._tools.execute = Mock(side_effect=AssertionError("unexpected action"))
    router._llm.chat = Mock(wraps=router._llm.chat)
    router._wiki_grounding = Mock(return_value=("An unrelated page", "Guide", "Text"))
    router._system_documentation_pointer = Mock(return_value="See the manual")
    with this_machine(router, route=True):
        reply = router.route(question, decide_only=defer)
    assert reply.source == "llm_freeform"
    router._wiki_grounding.assert_not_called()
    router._system_documentation_pointer.assert_not_called()
    router._tools.execute.assert_not_called()
    if defer:
        assert reply.handed_on.grounding is None
        router._llm.chat.assert_not_called()
    else:
        messages = router._llm.chat.call_args.args[0]
        assert messages[-1].content == question
        assert all("An unrelated page" not in m.content for m in messages)
