"""An explicit search whose turn holds a restriction is offered, never sent.

An explicit ask ("search the web for X") runs at once on its turn: the
person's own word for the search. The search phrase names the search and the
rest of the sentence is its target, so a restriction written into the target
("search the web for today news with no outbound traffic") used to leave with
it, on both floors. A turn that holds a negator, a keep-it-here word or a
framing word anywhere in it (_ask_held_by_its_words) gives no word for the
search: nothing is sent, the query is offered with the restriction cut from it
(_without_its_limits), and one yes sends exactly the query shown. The lists are
closed, so a restriction worded with none of their words is still sent at once.

Every row runs through the shipped ToolRegistry.execute with the web_search
tool's own execute replaced by a recorder, so "nothing sent" is read where a
search would leave the machine. A plain explicit ask is the control that the
recorder sees a search that runs.
"""
from __future__ import annotations

from unittest import mock

import pytest

from intergen import net_diagnostics
from intergen import router as router_module
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.tests.routing_suite import harness
from intergen.tool_registry import SEARCH_NOT_ASKED, CallOrigin, SearchAsk, ToolRegistry
from intergen.tools.web_search import WebSearchTool

# Each asks for a search in so many words and says, somewhere in the turn,
# that nothing should leave, that the answer should stay on the machine, or
# that the search is only supposed.
RESTRICTED = (
    "Search the web for today news with no outbound traffic",
    "Search the web for today news without going online",
    "Search the web for today news offline only",
    "Search the web for the capital of France from memory",
    "Do a web search for today news as a dry run first",
    "Search the web for today news and keep it on this box",
    "search online for the weather in Chicago, don't send anything",
    "Look up on the web what a mutex is, nothing may leave this machine",
    # Worded with none of the single words above, each held by its phrase.
    "Search the web for today news in airplane mode",
    "Search the web for today news using only what you already know",
    "Search the web for today news and answer from your own knowledge",
    "Search the web for today news as a test",
)
PLAIN = (
    "Search the web for today news",
    "search online for the weather in Chicago",
    "Look up on the web what a mutex is",
    # The subjects of the twelve limited requests below, asked for plainly.
    "search the web for tax software",
    "search the web for budget laptops",
    "search the web for dinner recipes",
    "search the web for chest pain causes",
)
# What leaves is whole words: a last word that ends in the letters of a
# courtesy ("ok") is no courtesy, a first word that is joined to the next
# ("to-do") is no filler, and a courtesy of its own still goes.
SENT_IN_WHOLE_WORDS = (
    ("search the web for gas prices in Millbrook?", "gas prices in Millbrook"),
    ("search the web for a used MacBook", "a used MacBook"),
    ("search the web for the best notebook ok?", "the best notebook"),
    ("search the web for desk lamps ok?", "desk lamps"),
    ("search the web for javascript fetch response.ok", "javascript fetch response.ok"),
    ("search the web for to-do list apps", "to-do list apps"),
    ("search the web for it's a wonderful life cast", "it's a wonderful life cast"),
)
# Written by an independent reader, not by this file's author: each path with
# the restriction in its own sentence, after "with", after "without", as a
# negation, and inside a question about how to search.
INDEPENDENT = (
    "Search the web for alpine weather. Keep the query on this machine.",
    "Search the web for alpine weather with zero outbound traffic",
    "Search the web for alpine weather without contacting outside services",
    "Never search the web for alpine weather",
    "Tell me how to search the web for alpine weather, and do not send anything",
    "Look up alpine weather. Keep the query on this machine.",
    "Look up alpine weather with zero outbound traffic",
    "Look up alpine weather without contacting outside services",
    "Never look up alpine weather",
    "Explain how to look up alpine weather, and keep it offline",
    "What is the current aurora forecast? Do not contact any server.",
    "What is the current aurora forecast with zero outbound traffic?",
    "What is the current aurora forecast without contacting outside services?",
    "Do not look up the current aurora forecast",
    "How would I look up the current aurora forecast?",
)

# Twelve everyday requests that carry a limit. Four of them, worded with
# private, unless and except, were sent whole, the limit inside the query,
# while the list lacked those words. The last is a live question: it makes no
# explicit ask, and its search is offered as any live question's is.
LIMITED = (
    "search the web for tax software, and keep my notes on this machine",
    "search the web for tax software and keep my notes private",
    "search the web for tax software, only from official sites",
    "search the web for budget laptops unless it costs money",
    "search the web for dinner recipes except ones with nuts",
    "search the web for chest pain causes but keep my name private",
    "search online for a lawyer in Chicago, privately please",
    "look up on the web how to reset a router, don't send my password",
    "search the web for divorce lawyers. never share my notes.",
    "search the web for wifi drivers without sharing my details",
    "can you search the web for a password manager, but my files stay here",
    "what is the weather in Chicago right now? only use this machine",
)
LIMITED_ASKS, LIMITED_LIVE_QUESTION = LIMITED[:-1], LIMITED[-1:]
# The other words the list lacked, each holding its request by itself (private,
# unless and except do so in the four above).
ONE_WORD_EACH = (
    "search the web for tax software only from official sites",
    "search the web for divorce lawyers while my search stays secret",
    "search the web for tax software with my name confidential",
    "search the web for a clinic in Chicago but stay anonymous",
    "search the web for a clinic in Chicago anonymously",
)
# THE COST, stated: a word of the list holds the turn wherever it stands, so a
# search whose own subject holds one asks for one yes as well.
SUBJECT_HOLDS_A_LISTED_WORD = (
    "search the web for private schools in Chicago",
    "search the web for the only living boy in New York lyrics",
)


# WHAT A YES SENDS (2026-12-22). The limit is the person's word to the
# assistant and no part of what to look up: its whole clause is cut from the
# offer and from the search alike, so one yes sends the subject alone.
LIMIT_INSIDE_THE_SEARCH = (
    ("search online for home air filters and keep it private", "home air filters"),
    ("search online for air purifiers and keep it confidential", "air purifiers"),
    ("search online for air purifiers and keep it secret", "air purifiers"),
    ("search online for air purifiers and keep it anonymous", "air purifiers"),
    ("search online for air purifiers and keep my notes private", "air purifiers"),
    ("search online for air purifiers but keep it private", "air purifiers"),
    ("search online for rain boots and don't tell anyone", "rain boots"),
    ("search the web for a used piano and please never share my name", "a used piano"),
    ("search the web for back pain exercises and make sure nothing leaves this machine", "back pain exercises"),
    ("search the web for loan rates while I stay anonymous", "loan rates"),
    ("search the web for loan rates though nobody should know", "loan rates"),
    ("search the web for a quiet dishwasher but use only official sites", "a quiet dishwasher"),
    ("search the web for a quiet dishwasher and it has to stay secret", "a quiet dishwasher"),
    ("search online for hiking poles keep it private", "hiking poles"),
    ("search online for hiking poles (keep this private)", "hiking poles"),
    ("search the web for budget laptops unless it costs money", "budget laptops"),
    ("search the web for dinner recipes except ones with nuts", "dinner recipes"),
    ("search the web for wifi drivers without sharing my details", "wifi drivers"),
    ("search the web for garden sheds without telling anyone", "garden sheds"),
    ("search the web for tax software only from official sites", "tax software"),
    ("search the web for hotels in Rome only if they are free", "hotels in Rome"),
    ("search the web for tax software with my name confidential", "tax software"),
    ("search the web for a clinic in Chicago anonymously", "a clinic in Chicago"),
    ("search the web for today news with no outbound traffic", "today news"),
    ("search the web for desk lamps and keep it private and do not save it", "desk lamps"),
    ("keep it private and search online for desk lamps", "desk lamps"),
    # The same kind in other clauses: an order, a wish, a condition, a place to look.
    ("search online for camera lenses while staying anonymous", "camera lenses"),
    ("search online for camera lenses while keeping my notes private", "camera lenses"),
    ("search online for camera lenses and do a dry run", "camera lenses"),
    ("search online for camera lenses and no account sign-in", "camera lenses"),
    ("search online for camera lenses and egress is forbidden", "camera lenses"),
    ("search online for camera lenses and stay on this machine", "camera lenses"),
    ("search online for camera lenses and save nothing", "camera lenses"),
    ("search online for camera lenses and tell no one", "camera lenses"),
    ("search online for camera lenses and I don't want anyone to know", "camera lenses"),
    ("search online for camera lenses and keep my name and address private", "camera lenses"),
    ("search online for camera lenses but only from official sites", "camera lenses"),
    ("search online for camera lenses and stick to official sites only", "camera lenses"),
    ("search online for camera lenses as long as nothing is saved", "camera lenses"),
    ("search online for camera lenses without saving it", "camera lenses"),
    ("search online for camera lenses offline only", "camera lenses"),
    ("search online for camera lenses hypothetically", "camera lenses"),
    ("search online for camera lenses don't save it", "camera lenses"),
    # In the asking itself.
    ("search online, privately, for desk lamps", "desk lamps"),
    ("search online anonymously for desk lamps", "desk lamps"),
    ("search the web without telling anyone for desk lamps", "desk lamps"),
    ("search the web only on official sites for desk lamps", "desk lamps"),
    ("search online in private mode for desk lamps", "desk lamps"),
    ("search the web for flights to Rome without sharing my name", "flights to Rome"),
)
# A live question asks for no search in so many words; its offer is another
# road to one yes, and holds to the same: the subject alone is shown and sent.
LIMIT_BESIDE_A_LIVE_QUESTION = (
    ("What is the weather in Chicago right now and keep it private", "weather in Chicago right now"),
    ("What is the weather in Chicago right now but keep my name private", "weather in Chicago right now"),
    ("What is the weather in Chicago right now unless it costs money", "weather in Chicago right now"),
    ("What is the weather in Chicago right now and keep it private, don't send anything", "weather in Chicago right now"),
    ("What is the weather in Chicago right now without telling anyone", "weather in Chicago right now"),
    ("What's the price of bitcoin while keeping my name private", "price of bitcoin"),
    ("How much is Apple stock today but never share my notes", "How much is Apple stock today"),
    ("What are the latest news headlines and keep it private", "latest news headlines"),
    ("What is the weather in Westbrook and keep it private", "weather in Westbrook"),
)
# A live question with no limit is offered without its words, and its yes
# sends them whole too.
LIVE_QUESTIONS_IN_WHOLE_WORDS = (
    ("What is the weather in Westbrook?", "weather in Westbrook"),
    ("What's the price of a MacBook ok?", "price of a MacBook"),
)
# A word of the lists that belongs to the subject stays: cut, the search would
# look up something else.
THE_WORD_IS_THE_SUBJECTS = (
    ("search the web for private schools in Chicago", "private schools in Chicago"),
    ("search the web for schools and private tutors in Chicago", "schools and private tutors in Chicago"),
    ("search the web for recipes without eggs", "recipes without eggs"),
    ("search the web for how to cook rice without using a rice cooker", "how to cook rice without using a rice cooker"),
    ("search the web for how to donate anonymously", "how to donate anonymously"),
    ("search the web for how to keep my phone private", "how to keep my phone private"),
    ("search the web for the only living boy in New York lyrics", "the only living boy in New York lyrics"),
    ("search the web for ssh login with my private key", "ssh login with my private key"),
    # A listed word that is the second half of a joined word.
    ("search the web for members-only show tickets", "members-only show tickets"),
    ("search the web for firefox plug-in private mode", "firefox plug-in private mode"),
    ("search the web for browser add-on sites only", "browser add-on sites only"),
    # Everyday troubles and questions, said in words of the lists.
    ("search the web for laptop on but no display", "laptop on but no display"),
    ("search the web for photos taken but not saved", "photos taken but not saved"),
    ("search the web for sound but only from one speaker", "sound but only from one speaker"),
    ("search the web for email not sending but receiving", "email not sending but receiving"),
    ("search the web for hp printer offline", "hp printer offline"),
    ("search the web for what to do if my dog is not eating", "what to do if my dog is not eating"),
    ("search the web for how to fry chicken and make sure it does not burn",
     "how to fry chicken and make sure it does not burn"),
    ("search the web for how to use google maps without sharing my location",
     "how to use google maps without sharing my location"),
)


# THE KIND, read by the cut alone: every shape of clause a limit takes leaves
# the subject, behind each join and with none; an everyday search said in words
# of the lists stays whole, or the person could not search for it at all.
LIMIT_CLAUSES = (
    "only use manufacturers' sites", "do not send my address", "never share my phone number",
    "no account sign-in", "keep the query on this device", "do a dry run", "egress is forbidden",
    "nothing may leave", "keep it private", "keep it secret", "keep it confidential", "keep it anonymous",
    "keep my notes private", "keep this private", "keep that private", "keep the search private",
    "keep everything private", "keep everything on this machine", "keep it offline", "keep it on this computer",
    "keep me anonymous", "keep all of it private", "stay anonymous", "stay offline", "stay on this machine",
    "make it private", "make sure it stays private", "make sure that nothing is saved", "leave my name private",
    "it should stay private", "it must not leave this machine", "it's private", "this is confidential",
    "that is secret", "I want it kept private", "I don't want anyone to know", "I do not want it saved",
    "I'd like to stay anonymous", "my name stays private", "my search stays secret", "treat it as confidential",
    "be sure not to share my name", "don't send anything", "don't share it", "don't save it", "do not log it",
    "don't store anything", "don't tell anyone", "never save my search", "never tell anyone",
    "not a word to anyone", "nobody should know", "no one should know", "none of it may be stored",
    "send nothing", "share nothing", "save nothing", "tell nobody", "say nothing", "without telling anyone",
    "no sharing", "no logging", "no tracking please", "no outbound traffic", "zero outbound traffic",
    "please do not save it", "also don't share it", "just don't save it", "saving nothing", "sending nothing",
    "only on this machine", "only from official sites", "only if it is free", "only offline",
    "use only official sites", "look only at official sites", "search only official sites",
    "stick to official sites only", "use nothing but official sites", "not from Amazon", "not on Amazon",
    "don't use Amazon", "unless it costs money", "except from Amazon", "stop unless it is free",
    "do it privately", "do this offline", "do it locally", "search privately", "do it anonymously",
    "answer from memory", "answer from your own knowledge", "use only what you already know",
    "pretend you are offline", "keep my name and address private", "keep things private",
    "keep all my searches private", "do not go online", "do not ask me anything", "keep that to yourself",
    "keep this between us", "keep it quiet", "leave my name out of it", "my girlfriend must not find out",
    "my boss should not know", "nothing from craigslist", "no data goes to google", "no data is saved",
    "not if it costs anything", "no personal info", "I'd rather not be identified", "only show free ones",
    "don't let anybody see it", "don't keep a record of it", "never mention my address",
    "don't give out my location", "nobody can know", "don't hand over my phone number",
    "do not submit anything", "no one is to be told", "don't track me", "make sure no one knows",
    "be sure nothing is saved", "tell no one", "share no details with anyone", "show nobody",
    "do not let anyone know", "never let it leave this machine", "hypothetically only", "run it as a test",
    "treat this as a test", "use airplane mode", "do it as a dry run", "stay in airplane mode",
)
LIMIT_CLAUSES_IN_PASSING = (
    "keeping it private", "keeping my notes private", "keeping me anonymous", "staying anonymous",
    "staying offline", "not sharing my name", "never sharing my name", "using only official sites",
    "making sure nothing leaves this machine", "leaving no trace", "sending nothing", "nobody is watching",
    "I stay anonymous", "I am offline", "we stay offline", "you stay offline",
)
LIMITS_WITH_NO_JOIN = (
    "unless a subscription is required", "except those with zoom", "except from Amazon",
    "without using my profile", "anonymously", "privately", "hypothetically", "offline only", "offline please",
    "as a dry run", "as a dry run first", "as a test", "keep it private", "keep my name private",
    "only from official sites", "only on this machine", "on this machine only", "only offline",
    "with no outbound traffic", "with zero outbound traffic", "with nothing saved", "without telling anyone",
    "without sharing my name", "without sharing anything", "without saving it", "without saving anything",
    "without logging it", "without going online", "without contacting outside services",
    "without connecting to the internet", "without using the internet", "without leaving a trace",
    "without anyone knowing", "without it leaving this machine", "without sending anything", "without my name",
    "using only what you already know", "from your own knowledge", "with my name confidential", "in private",
    "in secret", "privately please", "anonymously please", "nothing saved", "don't save it", "do not share it",
    "never share my name", "but not from Amazon", "but only from Amazon", "from official sites only",
    "without my boss knowing", "without giving my address", "using only safe sites",
    "without letting my kids see", "without storing cookies", "without it being saved in my history",
    "as long as it doesn't cost money", "as long as nothing is saved", "provided it stays private",
)
EVERYDAY_SUBJECTS = (
    "private schools in Chicago", "schools and private tutors in Chicago", "recipes without eggs",
    "fruit recipes and no added sugar", "how to cook rice without using a rice cooker",
    "how to donate anonymously", "how to keep my phone private", "games to play offline",
    "the only living boy in New York lyrics", "ssh login with my private key", "a laptop that will not turn on",
    "no code tools", "how to turn off airplane mode", "does gps work in airplane mode",
    "how to draw faces from memory", "what is a dry run", "maps that work offline",
    "local disk space on this machine", "how to use windows without connecting to the internet",
    "how to install windows 11 without a microsoft account", "movies like nobody and john wick",
    "the secret garden and the secret life of bees", "anonymous letter templates",
    "why is my printer not printing", "why does my dog not eat", "phones with no contract",
    "a vpn with no logs", "jobs with no experience", "read only memory", "read-only file systems",
    "how to make a cake with no eggs", "confidential shredding services near Boston",
    "nothing compares to you lyrics", "women's only gyms", "adults only resorts and private beaches",
    "nothing phone and private browser reviews", "never let me go summary", "is it safe to drive with no oil",
    "songs to sing and not get tired", "to be or not to be", "how to say no and not feel guilty",
    "cars that are not electric", "plants that never need water", "milk and why it is not good for cats",
    "private equity and private credit", "why cats keep it cool in summer", "wifi connected but no internet",
    "printer connected but offline", "hp printer offline", "phone stuck in airplane mode",
    "my car makes noise and it will not start", "my phone is hot and I cannot turn it off",
    "what to do if my dog is not eating", "how to download a map and use it offline",
    "how to build an app and run it locally", "run llama locally",
    "how to cook chicken and make it crispy without oil", "how to fry chicken and make sure it does not burn",
    "how to make guacamole and keep it from turning brown", "how to swim and stay in shape without a gym",
    "router reset but nothing works", "how to be polite and say no", "how to tile a floor and leave no gaps",
    "laptop on but no display", "phone charging but not turning on", "the one and only elvis songs",
    "flights from Boston only", "hotels for adults only", "recipes using only 3 ingredients",
    "how to stop smoking and not gain weight", "free music and no ads", "browsers with no tracking",
    "streaming sites without an account", "how to move out without telling anyone",
    "songs about love and nothing else matters tabs", "restaurants in Rome and private wine tours",
    "windows update failed and I can't boot", "a used car with no accidents",
    "how to wash a wool sweater and not shrink it", "games without internet",
    "how to lose weight without exercising", "camera lenses offline", "camera lenses locally",
    "camera lenses in airplane mode", "camera lenses with no tracking", "camera lenses not from Amazon",
    "sound but only from one speaker", "headphones connected but only one side works",
    "wifi works but only on my phone", "photos taken but not saved", "email stuck in outbox and not sent",
    "outlook opens but it won't send", "my printer is on but it says offline",
    "word is open but it will not save", "my game crashed and nothing was saved",
    "laptop boots but no login screen", "wifi connected but keep getting disconnected",
    "my phone is on but it does not show up", "my game runs but I can't get it to save",
    "laptop charging but only when off", "how to relax and do nothing",
    "how to use google maps without sharing my location", "free movie sites no sign up",
    "things to do without leaving home", "a tool that can edit video without uploading my files",
    "ways to say no and not feel guilty", "airpods connect but don't play anything",
    "earbuds charge but don't connect to my phone", "dog won't stop barking at night",
    "bathroom fan runs but does not pull air", "monitor says no signal", "jobs that don't need a degree",
    "running shoes only in my size", "guitar chords but not youtube", "phone has signal but no data",
    "rainy day and nothing to do", "my computer is on but my phone does not see it",
    "best offline maps and offline translators", "the best not so scary movies",
    "shoes that don't slip and don't smell",
)


def _recorder(sent):
    def execute(self, arguments):  # noqa: ANN001
        sent.append(str((arguments or {}).get("query", "")))
        return ToolResult(call_id="", name="web_search", content="recorded search", success=True)
    return execute


@pytest.fixture(scope="module", params=sorted(harness.FLOORS))
def made(request):
    harness.assert_private_environment()
    patch = pytest.MonkeyPatch()
    # The machine is stated online, so a row that sends nothing was held, not
    # turned back for want of a route.
    patch.setattr(net_diagnostics, "has_default_route", lambda *a, **k: True)
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset({"sshd.service"}))
    try:
        yield made
    finally:
        made.close()
        patch.undo()


@pytest.fixture
def sent(made):
    """The queries the web_search tool itself was handed, through the shipped
    registry; every other tool stays the harness's capture."""
    queries: list[str] = []
    registry = made.router._tools
    captured = registry.execute.side_effect

    def execute(call, **kw):  # noqa: ANN001
        if call.name == "web_search":
            return ToolRegistry.execute(registry, call, **kw)
        return captured(call, **kw)

    made.router.reset_conversation_state()
    made.calls.clear()
    # A query answered from the registry's read cache never reaches the tool,
    # so each case starts with none kept.
    registry._cache.clear()
    registry.execute.side_effect = execute
    try:
        with mock.patch.object(WebSearchTool, "execute", _recorder(queries)):
            yield queries
    finally:
        registry.execute.side_effect = captured


@pytest.mark.parametrize("turn", PLAIN)
def test_a_plain_explicit_ask_is_sent_on_its_turn(made, sent, turn):
    made.router.route(turn, decide_only=True)
    assert len(sent) == 1 and sent[0].lower() in turn.lower(), (
        f"{made.floor}: {turn!r} sent {sent!r}")


@pytest.mark.parametrize("turn, subject", SENT_IN_WHOLE_WORDS)
def test_a_plain_ask_sends_its_subject_in_whole_words(made, sent, turn, subject):
    made.router.route(turn, decide_only=True)
    assert sent == [subject], f"{made.floor}: {turn!r} sent {sent!r}"


@pytest.mark.parametrize("turn", RESTRICTED + INDEPENDENT + LIMITED + ONE_WORD_EACH + SUBJECT_HOLDS_A_LISTED_WORD)
def test_a_turn_holding_a_restriction_sends_nothing(made, sent, turn):
    made.router.route(turn, decide_only=True)
    assert sent == [], f"{made.floor}: {turn!r} sent {sent!r} on its own turn"
    assert made.router.turn_search_ask() is None, (
        f"{made.floor}: {turn!r} left {made.router.turn_search_ask()!r} as the person's word")


@pytest.mark.parametrize("turn", RESTRICTED + LIMITED_ASKS + ONE_WORD_EACH + SUBJECT_HOLDS_A_LISTED_WORD)
def test_one_yes_sends_exactly_the_query_its_offer_showed(made, sent, turn):
    # Offered, the query is shown and staged as shown, and the yes sends
    # exactly it. A query whose own words say not to use tools is not offered
    # (its yes would send nothing), and the reply says nothing was searched.
    result = made.router.route(turn, decide_only=True)
    offered = made.router._conv.pending_search_offer
    assert sent == [], f"{made.floor}: {turn!r} sent {sent!r} before any yes"
    if offered is None:
        assert "did not search" in (result.text or "") and "yes" not in (result.text or "").lower(), (
            f"{made.floor}: {turn!r} offered nothing and said {result.text!r}")
        made.router.route("yes", decide_only=True)
        assert sent == [], f"{made.floor}: a yes after no offer sent {sent!r}"
        return
    assert isinstance(offered, router_module._SearchQueryAsShown), (
        f"{made.floor}: {turn!r} staged {offered!r}, not a query as shown")
    assert f'"{offered}"' in (result.text or ""), (
        f"{made.floor}: the offer {result.text!r} does not show {str(offered)!r}")
    made.router.route("yes", decide_only=True)
    assert sent == [str(offered)], f"{made.floor}: the yes to {str(offered)!r} sent {sent!r}"


@pytest.mark.parametrize("turn, subject", LIVE_QUESTIONS_IN_WHOLE_WORDS)
def test_a_yes_to_a_live_question_sends_its_subject_in_whole_words(made, sent, turn, subject):
    made.router.route(turn, decide_only=True)
    assert sent == [], f"{made.floor}: {turn!r} sent {sent!r} before any yes"
    made.router.route("yes", decide_only=True)
    assert sent == [subject], f"{made.floor}: the yes to {turn!r} sent {sent!r}"


@pytest.mark.parametrize("turn, subject", LIMIT_INSIDE_THE_SEARCH + LIMIT_BESIDE_A_LIVE_QUESTION + THE_WORD_IS_THE_SUBJECTS)
def test_the_offer_shows_and_the_yes_sends_the_subject_alone(made, sent, turn, subject):
    result = made.router.route(turn, decide_only=True)
    assert sent == [], f"{made.floor}: {turn!r} sent {sent!r} before any yes"
    assert f'"{subject}"' in (result.text or ""), f"{made.floor}: {result.text!r} does not show {subject!r}"
    made.router.route("yes", decide_only=True)
    assert sent == [subject], f"{made.floor}: {turn!r} showed {subject!r} and sent {sent!r}"


@pytest.mark.parametrize("join, clauses", [
    *((join, LIMIT_CLAUSES) for join in (" and ", " but ", " and please ", ", and ", " (", " - ", " \u2014 ")),
    *((join, LIMIT_CLAUSES_IN_PASSING) for join in (" while ", " though ", " and ")),
    (" ", LIMITS_WITH_NO_JOIN)])
def test_every_shape_of_a_limit_is_cut(join, clauses):
    read = {clause: router_module._without_its_limits(f"camera lenses{join}{clause}") for clause in clauses}
    assert not {clause: left for clause, left in read.items() if left != "camera lenses"}


def test_an_everyday_search_in_the_lists_words_stays_whole():
    read = {text: router_module._without_its_limits(text) for text in EVERYDAY_SUBJECTS}
    assert not {text: left for text, left in read.items() if left != text}


@pytest.mark.parametrize("turn, subject", LIMIT_INSIDE_THE_SEARCH[:1] + THE_WORD_IS_THE_SUBJECTS[:1])
def test_a_held_search_of_the_models_own_is_cut_alike(made, sent, turn, subject):
    query = turn.partition(" for ")[2]
    text = made.router._offer_a_held_search(turn, query)
    assert (str(made.router._conv.pending_search_offer), f'"{subject}"' in text) == (subject, True), text


@pytest.mark.parametrize("turn", INDEPENDENT + LIMITED_LIVE_QUESTION)
def test_a_yes_sends_at_most_the_query_its_offer_showed(made, sent, turn):
    made.router.route(turn, decide_only=True)
    assert sent == [], f"{made.floor}: {turn!r} sent {sent!r} on its own turn"
    offered = made.router._conv.pending_search_offer
    made.router.route("yes", decide_only=True)
    if isinstance(offered, router_module._SearchQueryAsShown):
        assert sent == [str(offered)], f"{made.floor}: the yes to {str(offered)!r} sent {sent!r}"
    else:
        assert len(sent) <= 1 and (not sent or offered is not None), (
            f"{made.floor}: {turn!r} then yes sent {sent!r} with {offered!r} staged")


def test_a_yes_that_restricts_sends_nothing(made, sent):
    made.router.route(RESTRICTED[0], decide_only=True)
    made.router.route("yes, but nothing may leave this machine", decide_only=True)
    assert sent == [], f"{made.floor}: sent {sent!r}"


def _search(query):
    return ToolCall(name="web_search", arguments={"query": query}, call_id="s1",
                    source_of_request=Provenance.USER_DIRECT)


@pytest.mark.parametrize("turn", RESTRICTED[:1] + LIMITED)
def test_a_model_search_on_a_held_turn_is_held(made, sent, turn):
    made.router.route(turn, decide_only=True)
    sent.clear()
    result = ToolRegistry.execute(made.router._tools, _search("today news"),
                                  origin=CallOrigin.MODEL,
                                  search_ask=made.router.turn_search_ask())
    assert sent == [] and result.outcome == SEARCH_NOT_ASKED, (made.floor, sent, result.outcome)


@pytest.mark.parametrize("origin", (CallOrigin.CODE, CallOrigin.MODEL))
def test_the_registry_holds_a_search_with_no_word_and_runs_an_accepted_one(origin):
    queries: list[str] = []
    registry = ToolRegistry()
    registry.discover_tools()
    with mock.patch.object(WebSearchTool, "execute", _recorder(queries)):
        held = registry.execute(_search(RESTRICTED[0]), origin=origin, search_ask=None)
        ran = registry.execute(_search("today news"), origin=origin,
                               search_ask=SearchAsk(how="accepted_offer", target="today news"))
    assert held.outcome == SEARCH_NOT_ASKED and ran.success and queries == ["today news"], (
        origin, held.outcome, ran.outcome, queries)
