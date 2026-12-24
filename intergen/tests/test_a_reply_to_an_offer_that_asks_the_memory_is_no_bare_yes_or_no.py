# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A reply to a standing offer that holds a request to remember or to forget is not taken for its yes or its no alone.

"Want me to remember that?" was answered "no, remember my car is a saab", and the reply said "No problem — I won't."
and kept nothing; "don't forget that my bike is red" was the same no, by its first word. The offer of a web search read
both so too, and "no, forget my name" beside them. A fact behind a yes was not kept: it was offered in its turn.

What stands behind the yes or the no is done or said. A yes that carries more than itself does not take the offer, as
it did not before. A staged act runs on no reply that holds a forget. A bare yes, a bare no and "no, forget it" are
read as they were.
"""
from __future__ import annotations

import pytest

from intergen.tests.test_a_request_to_forget_is_done_or_said_not_done import _asked, h  # noqa: F401

NAME = (("name", "ann"),)
CAR, WIFI, GAME, DISK, IP = ("my car is a volvo", "my wifi is slow", "who won the game last night",
                             "how do i check disk space", "what's my ip")
OFFERS = {CAR: "pending_memory_offer", WIFI: "pending_memory_offer", GAME: "pending_search_offer",
          DISK: "pending_action_offer", IP: "pending_ipv6_offer"}


def _reply(h, monkeypatch, tmp_path, offered, text):
    """The reply to `text` after the turn that made the offer, and what the store holds then beside the name."""
    staged = []
    real_route = h.router.route

    def route(*args, **kwargs):  # noqa: ANN002, ANN003
        staged.append(getattr(h.router._conv, OFFERS[offered]))
        return real_route(*args, **kwargs)

    monkeypatch.setattr(h.router, "route", route)
    _removed, result, store = _asked(h, monkeypatch, tmp_path, text, before=(offered,), facts=NAME)
    assert staged[-1], f"control: {offered!r} staged no offer"
    return result, {fact.key: fact.value for fact in store.list_all()}


@pytest.mark.parametrize("offered, text, held", (
    (CAR, "yes and remember my bike is red", {"bike": "red"}),
    (CAR, "yes, remember that my bike is red", {"bike": "red"}),
    (CAR, "no, remember my car is a saab", {"car": "a saab"}),
    (CAR, "don't forget that my bike is red", {"bike": "red"}),
    (CAR, "no, don't forget that my bike is red", {"bike": "red"}),
    (WIFI, "yes and remember my bike is red", {"bike": "red"}),
    (WIFI, "no, remember my bike is red", {"bike": "red"}),
    (GAME, "no, remember my car is a saab", {"car": "a saab"}),
    (GAME, "don't forget that my bike is red", {"bike": "red"}),
    (DISK, "yes and remember my bike is red", {"bike": "red"}),
    (DISK, "don't forget that my bike is red", {"bike": "red"}),
    (IP, "no, remember my car is a saab", {"car": "a saab"})))
def test_a_remember_behind_a_yes_or_a_no_is_kept(h, monkeypatch, tmp_path, offered, text, held):  # noqa: F811
    result, now = _reply(h, monkeypatch, tmp_path, offered, text)
    assert now == {"name": "ann", **held}, (now, result.source, result.text)
    for value in held.values():
        assert value in result.text, result.text


@pytest.mark.parametrize("offered", (CAR, WIFI, GAME, DISK, IP))
@pytest.mark.parametrize("text", ("yes and forget my name", "sure, and also forget my name", "no, forget my name"))
def test_a_forget_behind_a_yes_or_a_no_is_done_or_said_not_done_and_runs_nothing(  # noqa: F811
        h, monkeypatch, tmp_path, offered, text):
    result, now = _reply(h, monkeypatch, tmp_path, offered, text)
    assert result.source == "memory", (result.source, result.text)
    assert result.text.startswith("Done. I've forgotten 1 thing about 'my name': name." if "name" not in now
                                  else "I haven't forgotten \"my name\""), (now, result.text)


@pytest.mark.parametrize("offered, text, reply, held", (
    (CAR, "yes", "Done — I'll remember that your car is a volvo.", {"car": "a volvo"}),
    (CAR, "no", "No problem — I won't.", {}), (CAR, "no, don't", "No problem — I won't.", {}),
    (GAME, "no thanks", "All right — I won't look it up.", {}),
    (GAME, "no, forget it", "All right — I won't look it up.", {})))
def test_a_bare_yes_or_no_is_read_as_it_was(h, monkeypatch, tmp_path, offered, text, reply, held):  # noqa: F811
    result, now = _reply(h, monkeypatch, tmp_path, offered, text)
    assert (result.text, now) == (reply, {"name": "ann", **held}), (result.source, result.text)
