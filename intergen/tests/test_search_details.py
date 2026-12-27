# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An answer giving a detail can complete a search offer, never consent to it."""
import pytest

from intergen.tests.routing_suite import harness
from intergen.tests.test_a_re_entry_never_asks_the_model import _conversation


@pytest.fixture(scope="module", params=("locked", "native"))
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset({"sshd.service"}))
    try:
        yield made
    finally:
        made.close()


DEVICES = (
    ("Where can I download the driver for my printer?", "It's a Brother HL-L2350DW.",
     "driver for Brother HL-L2350DW printer"),
    ("Can you find the app for my webcam?", "It's a Logitech C920.",
     "app for Logitech C920 webcam"),
    ("I need the driver for my bluetooth adapter, can you find it?", "It's a TP-Link UB500.",
     "driver for TP-Link UB500 bluetooth adapter"),
    ("Can you get me the download page for my graphics card driver?", "It's an NVIDIA RTX 3060.",
     "download page for NVIDIA RTX 3060 graphics card driver"),
    ("Where do I get drivers for my sound card?", "It's a Realtek ALC1220.",
     "drivers for Realtek ALC1220 sound card"),
    ("Can you find the software for my scanner?", "It's a Canon CanoScan LiDE 400.",
     "software for Canon CanoScan LiDE 400 scanner"),
)


def assert_offer(h, first, detail, query, yes):
    _conversation(h, first)
    answer = h.router.route(detail, decide_only=False)
    assert not h.calls and h.router._conv.pending_search_offer == query, (answer.source, answer.text)
    assert f'"{query}"' in answer.text
    assert "left out" not in answer.text.lower()
    assert "nothing has been searched" in answer.text or "Nothing has been sent." in answer.text
    h._write_back(detail, answer)
    h.router.route("yes" if yes else "no", decide_only=False)
    assert h.calls == ([["web_search", {"query": query}]] if yes else [])
    assert h.router._conv.pending_search_offer is None


@pytest.mark.parametrize("first, detail, query", DEVICES)
@pytest.mark.parametrize("yes", (True, False))
def test_the_model_number_completes_the_request(h, first, detail, query, yes):
    assert_offer(h, first, detail, query, yes)


@pytest.mark.parametrize("first, detail", (
    ("What is a webcam?", "It's a Logitech C920."),
    ("Can you find the app for my webcam?", "It's a Logitech C920. Do not search."),
    ("Can you find the app for my webcam?", "It's a Logitech C920?"),
    ("Can you find the app for my webcam?", "It's a secret."),
    ("Can you find the app for my webcam?", "It's a file /tmp/Logitech-C920."),
    ("Can you find the app for my webcam?", "No, it's a Logitech C920."),
    ("How do I install a driver for my webcam?", "It's a Logitech C920."),
))
def test_a_detail_has_to_answer_just_the_previous_request(h, first, detail):
    _conversation(h, first)
    h.router.route(detail, decide_only=False)
    assert not h.calls and h.router._conv.pending_search_offer is None


@pytest.mark.parametrize("first, detail, query", (
    ("pizza near me", "Paris", "pizza near Paris"),
    ("restaurants near me", "New York", "restaurants near New York"),
    ("cheapest gas around here", "Reno", "cheapest gas near Reno"),
    ("weather", "London", "weather in London"),
    ("What's the weather?", "Boston", "weather in Boston"),
    ("forecast", "San Diego", "forecast in San Diego"),
))
@pytest.mark.parametrize("yes", (True, False))
def test_the_place_completes_the_request(h, first, detail, query, yes):
    assert_offer(h, first, detail, query, yes)


@pytest.mark.parametrize("detail", (
    "Yes", "No", "Never mind", "Stop", "Cancel", "Open Files", "Thanks",
    "Paris?", "Paris. Keep this private.", "My name is Paris", "/tmp/Paris",
))
def test_only_a_place_can_complete_the_request(h, detail):
    _conversation(h, "pizza near me")
    h.router.route(detail, decide_only=False)
    assert h.router._conv.pending_search_offer is None
    assert all(name != "web_search" for name, args in h.calls)


@pytest.mark.parametrize("detail", ("Maybe Austin.", "Perhaps New York", "Possibly Boston", "Austin?"))
def test_an_uncertain_place_is_asked_again(h, detail):
    _conversation(h, "pizza near me")
    asked = h.router.route(detail, decide_only=False)
    assert h.router._conv.pending_search_offer is None and not h.calls
    assert asked.text == "Which city or place should I use?"
    h._write_back(detail, asked)
    answer = h.router.route("San Antonio", decide_only=False)
    assert not h.calls and h.router._conv.pending_search_offer == "pizza near San Antonio"
    h._write_back("San Antonio", answer)
    h.router.route("yes", decide_only=False)
    assert h.calls == [["web_search", {"query": "pizza near San Antonio"}]]


@pytest.mark.parametrize("first, city, query", (
    ("forecast near me", "Denver", "forecast near Denver"),
    ("weather around here", "Salt Lake City", "weather near Salt Lake City"),
    ("pizza near me", "New York", "pizza near New York"),
))
@pytest.mark.parametrize("yes", (True, False))
def test_nearby_conditions_use_the_named_place(h, first, city, query, yes):
    assert_offer(h, first, city, query, yes)
