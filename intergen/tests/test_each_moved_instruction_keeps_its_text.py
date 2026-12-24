# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Each instruction moved ahead of the person's message keeps its text.

The two guards, the no-dispatch note and the six screens' correctives were
moved from after the person's message to directly ahead of it
(test_the_persons_message_is_the_last_message_of_every_model_request.py).
The move changes where each one stands and nothing it says: the pins below
are the sha256 of each text as the tree built it before the move, and each
text as a request carries it now must hash the same. A corrective is pinned
as its regeneration sends it, for the fixed inputs of the order unit. The
capability guard is pinned as it reads since it states that sudo is
installed beside the assistant's own path and now names the password defaults
(test_the_privilege_grounding_states_both_truths.py), a change of what it
says made after the move.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from intergen import persona
from intergen.router import ConversationRouter
from intergen.tests import test_the_persons_message_is_the_last_message_of_every_model_request as order
from intergen.tests import test_trust_wave

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

PINS = {
    "FREEFORM_STATE_GUARD":
        "7106b1443bc64cd472be1c73ae1642a9920c693057474455dd5bbdf6be054c55",  # sha256 of the carried instruction text
    "SYSTEM_CAPABILITY_GUARD":
        "d27e1f97918ba04568bb237c867a7dd68ebcb1131a1779c2cfdafc2d96a05eed",  # sha256 of the carried instruction text
    "_PREVENTIVE_GROUNDING_NOTE":
        "b9a3201e4806dbb04c57d7a6fb90bf22ba5b75c823f9f04872ccd1158326d888",  # sha256 of the carried instruction text
    "_regenerate_without_claim":
        "d7498898406e566f5488b20b16bf5fc629ba34a8b514c08fff900abacf60e217",  # sha256 of the carried instruction text
    "_regenerate_without_state_claim":
        "a9c20d7b4cc55df0c81700fe446d5e6309b532e30d2c57274f9520310b75df89",  # sha256 of the carried instruction text
    "_regenerate_without_selfoffer":
        "a6189c6cdabd6dcda2210dfa9e8798e31002398506729a2b431fa8a76748e034",  # sha256 of the carried instruction text
    # This corrective states the capability surface (intergen/data/capability-surface.json), so it is
    # pinned as it reads since the surface gained pkm's --staging-dir option, a change made after the move.
    "_regenerate_with_capability_grounding":
        "0a38f11708c6f4169ce92056a7dc8c10da70d26b1987d2598445ba5696e5ed15",  # sha256 of the carried instruction text
    "_regenerate_without_denial":
        "d78cfc95c487ff726682202a964452acb856abffe5ef11c31449fbe751351616",  # sha256 of the carried instruction text
    # Pinned as it reads since 2026-12-23, when the note stopped calling the request harmless.
    "_regenerate_without_refusal":
        "5d0e460198306603a381977c8dcd69fb7738d08f27577fc48e5f80cc06cde135",  # sha256 of the carried instruction text
}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_the_guards_in_the_request_are_the_guards_as_written(tmp_path: Path):
    """Each guard the assembly carries is the persona's text, byte for byte."""
    _router, messages, _sent = order.guarded_router(tmp_path)
    carried = {name: [m.content for m in messages
                      if m.content == getattr(persona, name)]
               for name in order.GUARDS}
    for name in order.GUARDS:
        assert len(carried[name]) == 1, (name, len(carried[name]))
        assert sha(carried[name][0]) == PINS[name], name


def test_the_no_dispatch_note_in_the_request_is_the_note_as_written():
    r = test_trust_wave.M3iiPreventiveGrounding()._router(True)
    messages = r._build_messages("did the pkm upgrade finish?", with_tools=False)
    note = ConversationRouter._PREVENTIVE_GROUNDING_NOTE
    assert sha(note) == PINS["_PREVENTIVE_GROUNDING_NOTE"]
    assert [m.content for m in messages].count(note) == 1


@pytest.mark.parametrize("position,method,kwargs", order.REGENERATIONS,
                         ids=[r[1] for r in order.REGENERATIONS])
def test_each_corrective_is_sent_as_written(position, method, kwargs,
                                            tmp_path: Path):
    """The one message each regeneration adds to the turn's request hashes as
    that corrective did before the move."""
    router, messages, sent = order.guarded_router(tmp_path)
    getattr(router, method)(messages, **kwargs)
    added = [m for m in sent[0] if all(m is not x for x in messages)]
    assert len(added) == 1, (position, len(added))
    assert sha(added[0].content) == PINS[method], (position, method)
