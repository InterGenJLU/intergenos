# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Code-owned web offers report the route before offering a search."""

import asyncio
import time
import unittest
from unittest import mock

from intergen import net_diagnostics
from intergen.interfaces.types import RouteResult
from intergen.tests.test_a_search_the_person_did_not_ask_for_is_offered_not_run import (
    CONVERSATIONAL, _StreamingModel, _WS, _model_search, _router,
)


def browser_offer(with_router):
    """Read the text sent by the browser's real tool-result consumer, the
    offer staged, and the failure a stream with no router fails closed with
    (None with a router, whose failure is raised)."""
    from intergen.web_server import ConnectionContext, WebServer

    router, search, _ = _router(False)
    model = _StreamingModel([_model_search()])
    server = WebServer(router=router if with_router else None,
                       llm=model, tools=router._tools, governance=None)
    ctx = ConnectionContext(client_id="route-test", source_interface="web",
                            ws=_WS(), conversation=router.new_conversation())

    async def consume():
        queue = asyncio.Queue()
        sentinel = object()
        await queue.put(_model_search())
        await queue.put(sentinel)
        return await server._process_llm_stream(
            ctx, "route-test", queue, sentinel, [], [], [], [], [],
            turn_text=CONVERSATIONAL)

    failed = None
    try:
        asyncio.run(consume())
    except Exception as exc:  # noqa: BLE001 — a stream with no router fails closed
        if with_router:
            raise
        failed = exc
    assert not search.ran, "an unrequested search left the machine"
    sent = "".join(m.get("token", "") for m in ctx.ws.sent
                   if m.get("type") == "stream_token")
    return sent, ctx.conversation.pending_search_offer, failed


def offer_cells():
    """Each code-owned offer and its real browser consumer, named once."""
    for name, question, method in (
        ("capability", "can you search the web?", "_try_capability_question"),
        ("current_data", "what is the dow trading at right now?",
         "_try_current_data_offer"),
        ("held_search", CONVERSATIONAL, "_offer_a_held_search"),
        ("local_weather", "what is the weather outside?", "_try_direct_external"),
        ("self_capabilities", "what can you do", "_try_self_awareness"),
        ("self_limitations", "what are your limitations", "_try_self_awareness"),
    ):
        router, search, _ = _router(True)
        if method == "_try_direct_external":
            result = getattr(router, method)(question, question, time.monotonic())
        elif method in ("_offer_a_held_search", "_try_self_awareness"):
            result = getattr(router, method)(question)
        else:
            result = getattr(router, method)(question, time.monotonic())
        assert result is not None, name
        assert not search.ran, name
        yield name, (result.text if isinstance(result, RouteResult) else result), \
            router._conv.pending_search_offer
    # The browser's consumer offers through the router; a stream with no
    # router has no as-typed gate to ask and offers nothing
    # (test_a_panel_stream_without_a_router_fails_closed).
    text, pending, _failed = browser_offer(True)
    yield "browser_bound", text, pending


class WebOffersReadTheRouteTests(unittest.TestCase):
    def test_each_offer_states_the_missing_route_and_stages_no_search(self):
        with mock.patch.object(net_diagnostics, "has_default_route", return_value=False):
            for name, text, pending in offer_cells():
                with self.subTest(offer=name):
                    self.assertIn("no default network route", text.lower())
                    self.assertNotIn("want me to look it up", text.lower())
                    self.assertIsNone(pending)
                    if name == "self_capabilities":
                        self.assertIn("manage packages and services", text)
                    if name == "self_limitations":
                        self.assertIn("system administration", text)

    def test_each_offer_is_available_when_a_route_exists(self):
        with mock.patch.object(net_diagnostics, "has_default_route", return_value=True):
            for name, text, pending in offer_cells():
                with self.subTest(offer=name):
                    self.assertNotIn("no default network route", text.lower())
                    self.assertIn("search", text.lower())
                    if name in ("current_data", "held_search", "browser_bound"):
                        self.assertTrue(pending)

    def test_a_panel_stream_without_a_router_fails_closed(self):
        # The panel asks the router's as-typed gate directly, so a stream
        # with no router fails the turn closed before the registry: nothing
        # is searched, held or offered, with a route or without one. A chat
        # turn never gets here without a router: the chat entry refuses it.
        for route in (True, False):
            with self.subTest(route=route), mock.patch.object(
                    net_diagnostics, "has_default_route", return_value=route):
                text, pending, failed = browser_offer(False)
                self.assertIsInstance(failed, AttributeError)
                self.assertEqual(text, "")
                self.assertIsNone(pending)

    def test_a_route_change_is_read_for_each_offer(self):
        router, _, _ = _router(True)
        with mock.patch.object(net_diagnostics, "has_default_route",
                               side_effect=[True, False, True]) as route:
            texts = [router._offer_a_held_search(CONVERSATIONAL) for _ in range(3)]
        self.assertIn("Want me to look it up?", texts[0])
        self.assertIn("no default network route", texts[1])
        self.assertIn("Want me to look it up?", texts[2])
        self.assertEqual(route.call_count, 3)

    def test_a_missing_tool_does_not_become_available_with_a_route(self):
        router, _, _ = _router(True)
        router._tools.get_all_names = lambda: []
        with mock.patch.object(net_diagnostics, "has_default_route", return_value=True):
            capability = router._try_capability_question("can you search the web?", 0)
            current = router._try_current_data_offer("what is the dow trading at right now?", 0)
        self.assertIn("isn't available", capability.text)
        self.assertIn("isn't available", current.text)
        self.assertIsNone(router._conv.pending_search_offer)


if __name__ == "__main__":
    unittest.main()
