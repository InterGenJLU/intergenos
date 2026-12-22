# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A message stopped while it waits behind another request leaves the queue at once,
on the page and on the desktop bus; the other request is left as it is, and the next
message takes its turn after it."""

import asyncio
import json
import threading
import time
from types import SimpleNamespace

import pytest

from intergen import turn_work, web_server
from intergen.dbus_daemon import InterGenDaemon
from intergen.llm import TurnStop, TurnStopped, bind_turn_stop, unbind_turn_stop


WORDS = ("Stopped at your request. It was waiting behind another request, so nothing had "
         "begun.")


def test_the_pages_queued_turn_ends_when_it_is_stopped_and_not_when_the_other_does():
    async def scenario():
        server = web_server.WebServer()
        server._route_lock = asyncio.Lock()
        await server._route_lock.acquire()
        ctx = web_server.ConnectionContext(client_id="queued", source_interface="web",
                                           ws=SimpleNamespace(send_json=None))
        ctx.turn_stop, ctx.turn_work = TurnStop(), turn_work.TurnWork()
        queued = asyncio.create_task(server._acquire_route_lock_within_deadline(ctx, "queued"))
        await asyncio.sleep(0.2)
        assert not queued.done()
        pressed = time.monotonic()
        ctx.turn_stop.cancel("stopped-by-user")
        with pytest.raises(TurnStopped):
            await asyncio.wait_for(queued, 5)
        assert time.monotonic() - pressed < 0.5
        assert ctx.turn_work.wait_text == WORDS
        assert server._route_lock.locked(), "the other request's turn was taken from it"
        server._route_lock.release()
        await asyncio.wait_for(server._route_lock.acquire(), 1)

    asyncio.run(scenario())


def test_the_bus_turn_waiting_behind_another_answers_the_stop_and_routes_nothing():
    routed = []
    router = SimpleNamespace(_turn_lock=threading.Lock(),
                             route=lambda *args, **kwargs: routed.append(args))
    daemon = InterGenDaemon()
    daemon._router = router
    daemon._review_callback_override = lambda *args, **kwargs: "deny"
    router._turn_lock.acquire()
    stop, replies = TurnStop(), []

    def ask():
        token = bind_turn_stop(stop)
        try:
            replies.append(json.loads(daemon.ask("how much memory is free")))
        finally:
            unbind_turn_stop(token)

    asking = threading.Thread(target=ask, daemon=True)
    asking.start()
    asking.join(0.3)
    assert asking.is_alive() and not routed
    pressed = time.monotonic()
    stop.cancel("stopped-by-user")
    asking.join(5)
    took = time.monotonic() - pressed
    router._turn_lock.release()
    assert replies == [{"response": WORDS, "source": "stopped-by-user",
                        "handled": True}]
    assert took < 0.5 and not routed
