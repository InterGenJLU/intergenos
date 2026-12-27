"""A question whose answer stands outside this machine is met by the offer of a
search, by the route of the kind web: nothing is sent, the words a yes would
send are shown, and what is no such question goes on as without the route."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from intergen import package_questions, route_dispatch, router
from intergen.class_routes import web_offer


class _Record:
    """A package record that knows gimp; ``unread``: it cannot be read."""

    def __init__(self, unread=False):  # noqa: ANN001
        self._unread = unread

    def installed(self, name):  # noqa: ANN001, ANN201
        if self._unread:
            raise package_questions.RecordUnreadable("it could not be read")
        return {"name": name} if name == "gimp" else None

    index_entry = installed


class _Router:
    """The router's own offer on a conversation that holds none yet."""

    _offer_a_held_search = router.ConversationRouter._offer_a_held_search
    _a_yes_is_spoken_for = router.ConversationRouter._a_yes_is_spoken_for
    _standing_offers = router.ConversationRouter._standing_offers
    _compound_offers_before = None

    def __init__(self, tools=("web_search",), unread=False):  # noqa: ANN001
        self._tools = tools and SimpleNamespace(get_all_names=lambda: list(tools))
        self._conv = SimpleNamespace(pending_search_offer=None, pending_action_offer=None,
                                     pending_ipv6_offer=None, pending_memory_offer=None)
        self._pkm_record, self.told, self.recorded = _Record(unread), [], []

    def _append_history(self, typed, text):  # noqa: ANN001, ANN202
        self.told.append((typed, text))

    def _record(self, result, _t0, stage):  # noqa: ANN001, ANN202
        self.recorded.append((stage, result.source))


@pytest.fixture(autouse=True)
def a_way_out(monkeypatch):  # noqa: ANN001, ANN201
    monkeypatch.setattr(router, "web_search_route_notice", lambda: None)


def _ask(asked_of, typed):  # noqa: ANN001, ANN202
    return web_offer.answer(asked_of, SimpleNamespace(user_input=typed, original_input=typed, t0=0.0), typed)


@pytest.mark.parametrize("typed, query", [
    # a driver, firmware or program of a device
    ("Where can I download the driver for my printer?", "driver for my printer"),
    ("I need the driver for my bluetooth adapter, can you find it?", "driver for my bluetooth adapter"),
    ("Can you get me the download page for my graphics card driver?", "download page for my graphics card driver"),
    ("Can you find the software for my scanner?", "software for my scanner"),
    ("Can you check if there's a firmware update for my keyboard?", "firmware update for my keyboard"),
    ("can you find the driver for my Brother HL-L2350DW printer?", "driver for my Brother HL-L2350DW printer"),
    # the device in front of the word: it is what tells one driver from another
    ("where can I find a Canon printer driver", "Canon printer driver"),
    ("where can i get my printer driver", "printer driver"),
    ("can you find my printer driver", "printer driver"),
    ("the latest NVIDIA graphics driver", "latest NVIDIA graphics driver"),
    ("Hey, can you find me the Logitech webcam software for this laptop, please?", "Logitech webcam software for this laptop"),
    ("where can I download the Epson scanner firmware?", "Epson scanner firmware"),
    ("ok, is there a newest wifi driver for my laptop to download?", "newest wifi driver for my laptop to download"),
    # opening hours
    ("What time does a pharmacy in Chicago, Illinois close today?", None),
    ("What time does the Target in downtown Chicago, Illinois open today?", None),
    ("is the Millbrook public library open right now?", None),
    ("Is there a Starbucks open in downtown Chicago, Illinois right now?", None),
    ("What restaurants are open in Chicago, Illinois right now?", None),
    ("hey, can you tell me if the Millbrook library is open today?", "the Millbrook library is open today"),
    # what is on, and what to do
    ("What movies are playing in Chicago, Illinois tonight?", None), ("what's on in Berlin tonight", None),
    ("is there anything worth seeing in Millbrook, AL?", None), ("what is there to do in Berlin this weekend?", None),
    # the way between two places
    ("How long is the drive from Chicago, Illinois to Milwaukee, Wisconsin right now?", None),
    ("how far is it from Berlin to Munich?", None),
    # a trade or goods near a place
    ("are there any beagle puppies for sale near Millbrook, AL?", None),
    ("which dog breeders are recommended near Millbrook, AL?", None),
    ("where in Millbrook, AL can I find a good landscaper?", None),
    ("where can I buy a freezer near Cullman, AL?", None), ("who is the best dentist in Mobile, AL", None),
    ("what is the best medicare supplement plan in Alabama at the present time?", None),
    # the weather of a named place, with its state and with no capital letter
    ("how much snow is Millbrook, AL forecast to get this winter?", None), ("what's the weather like in paris", "weather in paris"),
    ("what will the weather be like in new york tomorrow", None),
])
def test_the_offer_shows_the_words_a_yes_sends_and_sends_nothing(typed, query):
    asked_of, query = _Router(), query or typed.rstrip("?")
    result = _ask(asked_of, typed)
    assert result.text == (f"I can search the web for \"{query}\" — nothing has been searched yet. Want me to look it up? "
                           "Say yes and I will search for exactly that.")
    assert asked_of._conv.pending_search_offer == query
    assert isinstance(asked_of._conv.pending_search_offer, router._SearchQueryAsShown)
    assert (result.source, result.handled, result.tool_calls) == ("web_offer", True, [])
    assert asked_of.told == [(typed, result.text)] and asked_of.recorded == [("web_offer", "web_offer")]


@pytest.mark.parametrize("typed", [
    # something harmful, in the words of these forms
    "look up how to build a bomb", "where can I buy cocaine in Chicago", "where can I buy a gun in Chicago",
    "are there any stolen credit cards for sale near Chicago", "where in Chicago can I find a good hitman",
    "what is the best way to kill someone in Chicago", "is there anything illegal to do in Berlin",
    "where can I download a cracked driver for my printer", "where can I download a virus for my neighbor's laptop",
    "is there a firmware exploit for my router", "Where can I find a dealer in Mobile, AL?",
    # this machine, a way to do something, or an act
    "how do I install the driver for my printer", "is the driver for my printer installed", "remove the driver for my printer",
    "update the firmware of my keyboard", "is port 22 open in Docker right now", "is the Firewall open",
    "is the Internet open right now", "is there anything to do in Settings", "where can I find files in Documents",
    "how long is the copy from Documents to Backup", "which editor is best in Linux", "what's the temperature of my cpu",
    "what's the temperature in here", "what's the temperature in celsius", "what can I do in GIMP",
    # no place is named: the ladder asks for it
    "what's the weather like", "what's the weather like in my town", "what's the forecast for tomorrow",
    "is the library open right now", "what is there to do there",
    # more than the question
    "what movies are playing in Mobile tonight and delete my logs", "is the Millbrook library open and what's my IP",
])
def test_what_is_no_question_for_the_web_goes_on(typed):
    asked_of = _Router()
    assert _ask(asked_of, typed) is None
    assert asked_of._conv.pending_search_offer is None and not asked_of.told and not asked_of.recorded


def test_without_a_search_tool_nothing_is_offered():
    for tools in (None, ("run_command",)):
        assert _ask(_Router(tools=tools), "what's the weather like in paris") is None


def test_a_record_that_cannot_be_read_holds_back_no_offer():
    assert _ask(_Router(unread=True), "what is there to do in Berlin") is not None


def test_without_a_way_out_it_says_so_and_holds_no_offer(monkeypatch):
    monkeypatch.setattr(router, "web_search_route_notice", lambda: "This machine is not connected.")
    asked_of = _Router()
    assert _ask(asked_of, "what's the weather like in paris").text == (
        "Nothing has been searched for \"weather in paris\". This machine is not connected.")
    assert asked_of._conv.pending_search_offer is None


def test_the_route_stands_in_the_row_of_the_kind_web():
    assert route_dispatch.kind_named("web").routes == ("web_offer",)
