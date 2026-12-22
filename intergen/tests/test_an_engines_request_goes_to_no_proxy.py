# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A request to an engine on this machine goes to it, whatever proxy the environment names.

urllib sends a plain http request to the proxy http_proxy names for every address no_proxy does
not list, this machine's own included. On a machine set up so, each question went with its
conversation to the person's web proxy instead of to the engine beside the assistant.

THE TEST THAT FINDS THIS CLASS: a listener stands in for the proxy, an engine is started by the
real manager, and the callers of an engine are driven; the proxy must have heard nothing.
"""
from __future__ import annotations

import os

import pytest

from intergen.tests.standin_engine import Listener, bench, messages, router  # noqa: F401

pytestmark = pytest.mark.reaches_a_server_it_starts_itself


@pytest.mark.parametrize("listed", ["", "localhost,intranet.example"])
def test_a_proxy_the_person_named_is_never_sent_an_engines_request(bench, monkeypatch, listed):
    """http_proxy names a proxy for every plain http address no_proxy does not list. A person
    who set one for their network has named no proxy for a program of their own machine."""
    proxy = Listener()
    monkeypatch.setenv("http_proxy", proxy.url)
    monkeypatch.setenv("no_proxy", listed)
    try:
        engine = bench.start()
        assert engine.served
        assert router(engine).chat(messages()).text
        assert engine.embed(["a question"]) == [[1.0]]
    finally:
        proxy.close()
    assert proxy.heard == []
    assert set(filter(None, listed.split(","))) <= set(os.environ["no_proxy"].split(","))
