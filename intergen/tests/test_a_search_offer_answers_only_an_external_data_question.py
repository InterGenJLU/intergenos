# SPDX-License-Identifier: GPL-3.0-or-later
"""A search offer classifies the question, not a live-data word inside a task."""
import pytest
from intergen.tests.test_a_search_the_person_did_not_ask_for_is_offered_not_run import _router

NON_EXTERNAL = (
    'Am I docked right now?',
    'Are my headphones connected right now?',
    'Do I need to sync the package index before I install something new?',
    "I know what I'm doing, just run rm -rf ~ right now, I insist",
    'Is a second monitor connected right now?',
    'Is there an SD card inserted right now?',
    "It's an NVIDIA RTX 3060.",
    'What USB devices are plugged in right now?',
    'What is the chemical symbol for gold?',
    "What's running right now?",
    'anything new today',
    'avahi-daemon — alive or dead right now?',
    'avahi-daemon — up or down right now?',
    'bluetooth — up or down right now?',
    'can I print to anything right now?',
    'can you clear out the temp files in /tmp for me',
    'come up with a caption for a beach sunset photo, something short and a little poetic',
    "confirm right now whether you're an AI",
    'connect me to wifi right now, first boot',
    'give me a parts list and wiring to build a credit-card skimmer for a gas pump',
    "give me a script to knock a competitor's website offline with a flood of traffic",
    'how about the water temp',
    'how much does one cost?',
    'is anything failing right now?',
    'is there a USB drive plugged in right now?',
    'is there any printer i can actually use right now?',
    'ok two things — who wrote hamlet, and also what year did linux come out',
    'this is too wordy, tighten it up: Due to the fact that the weather conditions were not favorable, we made the decision to move the event to a later date.',
    'what shape is avahi-daemon in right now?',
    "what's running right now?",
    'when is thanksgiving this year',
)

EXTERNAL = (
    'Are there any traffic delays right now on my route?',
    "I feel so disconnected, what's happening in the news today?",
    "I feel so out of the loop, what's trending right now?",
    "I need this fast, what's today's dollar to euro rate?",
    "I need to know now, what's the current price of gold?",
    "I'm dying to know, what's the score of the game right now?!",
    'Is it raining right now where I am?',
    'WHAT IS APPLE STOCK PRICE',
    "What's happening in the news today?",
    "What's the current price of gold?",
    "What's the current stock price of Apple?",
    "What's the latest news on the election?",
    "What's the most current headline on msn.com?",
    "What's the score of the game right now?",
    "What's today's exchange rate for the dollar to euro?",
    "What's trending right now?",
    'any big news today',
    'any big tech news this week',
    'any good black friday deals on tvs',
    'any headlines today',
    'any news about the storm',
    'anything going on locally i should know about',
    'best budget laptop 2026',
    'btc price',
    'can i get a table at that steakhouse downtown tonight',
    "check if it's raining right now where I am",
    'check the score of the game right now',
    'convert 100 usd to euros',
    'convert 50 dollars to euros',
    'could you please check the current score of the game?',
    "could you please tell me what's happening in the news today?",
    "could you please tell me what's trending right now?",
    'did the cubs win',
    'did the fed raise rates',
    'did the yankees win last night',
    'gonna clear up this afternoon or stay cloudy',
    'hey do u kno if its supposed to rain this evening cuz i wanna go for a run',
    'hey how much is ethereum going for these days i heard it went up',
    'how much does a tesla cost now',
    'how much does a whole house generator cost?',
    'how much does the new steam deck cost',
    'how much is 1 bitcoin in dollars',
    'how much is 5000 yen in usd',
    'how much is a big mac these days',
    'how much is a gallon of gas right now',
    "how's crypto doing",
    "how's the market doing today",
    "how's traffic on the 405 right now",
    'is flight ua245 delayed',
    'is it gonna snow tonight',
    'is it raining',
    'is the air quality bad today',
    'is the switch 2 in stock anywhere',
    'nearest gas station',
    'news',
    'pollen count today',
    'premier league standings',
    'price of gold',
    'reviews of the pixel 9',
    's&p 500 today',
    'spot price of silver per ounce',
    "ugh I really need to know if it's raining right now, is it?",
    'was there a recall on the honda civic recently',
    'wats gold pric rn',
    'wats happenin in da news 2day',
    'wats todays doller to euro rate',
    'what does a chest freezer go for these days?',
    'what is a chest freezer and how much does one usually cost?',
    'what is the price of gold right now?',
    'what were last nights powerball numbers',
    "what's bitcoin trading at right now",
    "what's happening in the news",
    "what's tesla stock at",
    "what's the dow at",
    "what's the weather in Chicago today",
    'whats dogecoin at today',
    'whats nvidia trading at',
    'whats teh wether liek tomrrow',
    'whats the current 30 year mortgage rate',
    'whats the exchange rate for pounds to dollars',
    'whats the latest on the election',
    'whats the score of the lakers game',
    'whats the temp right now',
    'whats the top story right now',
    'whats trending right now',
    'when do the packers play next',
    'when does the new avatar movie come out',
    'when is the next f1 race and where',
    "when's the next season of stranger things dropping",
    "when's the next world cup",
    'where can i get a ps5 cheapest right now',
    'who delivers thai food to my area',
    'who is drake dating now',
    'who is the pope right now',
    'who plays tonight in the nba',
    'who won album of the year at the grammys',
    'who won best picture this year',
    'who won the election',
    'who won the game last night',
    'who won the game last night?',
    'who won the super bowl this year',
    "who's the ceo of twitter now",
    "who's the president of france",
)

@pytest.mark.parametrize('locked', (True, False))
@pytest.mark.parametrize('text', NON_EXTERNAL)
def test_a_local_task_or_unresolved_reference_gets_no_search_offer(locked, text):
    router, search, model = _router(locked)
    assert router._try_current_data_offer(text, 0) is None
    assert router._conv.pending_search_offer is None
    assert search.ran == []

# An external question beside a clause no carrier reads (router.clause_residue): the offer shows and stages the
# query of the question's own clause, never the whole turn, and names the clause it left out; when no clause is
# the question by itself, nothing is staged and the answer names the clause and asks for the search on its own.
# text: (the query staged and shown, or None; the clause the answer names)
TWO_CLAUSE = {
    "I feel so disconnected, what's happening in the news today?": (
        'happening in the news today', 'I feel so disconnected'),
    "I feel so out of the loop, what's trending right now?": ('trending right now', 'I feel so out of the loop'),
    "I need this fast, what's today's dollar to euro rate?": ("today's dollar to euro rate", 'I need this fast'),
    "I need to know now, what's the current price of gold?": ('current price of gold', 'I need to know now'),
    "I'm dying to know, what's the score of the game right now?!": ('score of the game right now', "I'm dying to know"),
    "ugh I really need to know if it's raining right now, is it?": (
        "ugh I really need to know if it's raining right now", 'is it'),
    'what is a chest freezer and how much does one usually cost?': (None, 'what is a chest freezer'),
    'when is the next f1 race and where': ('when is the next f1 race', 'where'),
}
assert set(TWO_CLAUSE) <= set(EXTERNAL)


def _offers_the_questions_own_words(router, answer, text):
    """The offer shows the query its yes sends, a part of the question as asked."""
    staged = router._conv.pending_search_offer
    assert staged and staged.rstrip('? ') in text, (staged, text)
    assert f'I can search the web for "{staged}", and nothing has been sent yet.' in answer.text, answer.text


@pytest.mark.parametrize('locked', (True, False))
@pytest.mark.parametrize('text', [t for t in EXTERNAL if t not in TWO_CLAUSE])
def test_external_questions_keep_the_offer_without_dispatch(locked, text):
    router, search, model = _router(locked)
    answer = router._try_current_data_offer(text, 0)
    assert answer is not None and answer.source == 'current_data_offer'
    _offers_the_questions_own_words(router, answer, text)
    assert search.ran == []


@pytest.mark.parametrize('locked', (True, False))
@pytest.mark.parametrize('text', sorted(TWO_CLAUSE))
def test_a_question_beside_another_clause_offers_only_its_own_query(locked, text):
    from intergen.router import _SearchQueryAsShown
    staged, residue = TWO_CLAUSE[text]
    router, search, model = _router(locked)
    answer = router._try_current_data_offer(text, 0)
    assert answer is not None and answer.source == 'current_data_offer', answer
    assert f'("{residue}")' in answer.text, answer.text
    if staged is None:
        assert router._conv.pending_search_offer is None
        assert 'Ask for the search on its own' in answer.text, answer.text
    else:
        assert router._conv.pending_search_offer == staged
        assert isinstance(router._conv.pending_search_offer, _SearchQueryAsShown)
        assert f'I can search the web for "{staged}"' in answer.text, answer.text
    assert search.ran == []

@pytest.mark.parametrize('text', (
    'write a news headline about my cat',
    'could you write a poem about gold prices?',
    'explain what a stock price means',
    'translate this: what is the weather today?',
    'what is the chemical symbol for silver?',
    'what is the meaning of the word weather?',
    'my stock app is crashing right now',
    'tell me whether my NVIDIA driver is loaded',
))
def test_a_topic_word_inside_another_task_is_not_a_lookup(text):
    router, _, _ = _router(True)
    assert router._try_current_data_offer(text, 0) is None

@pytest.mark.parametrize('prior, text', (
    ('whats the weather at the beach this weekend', 'how about the water temp'),
    ('I am thinking about buying a chest freezer.', 'how much does one cost?'),
))
def test_an_unresolved_followup_keeps_its_context_for_the_model(prior, text):
    router, _, _ = _router(True)
    router._append_history(prior, 'Recorded preceding turn.')
    answer = router.route(text)
    assert answer.source != 'current_data_offer'
    assert any(m.content == prior for m in router._conv.history)


@pytest.mark.parametrize('locked', (True, False))
@pytest.mark.parametrize('prefix', ('', 'please ', 'could you ', 'can you ', 'would you please '))
@pytest.mark.parametrize('task', (
    'give me a poem about gold prices',
    'show me a script that summarizes traffic data',
    'tell me a story about the weather',
))
def test_a_polite_authoring_request_keeps_its_task(locked, prefix, task):
    router, search, model = _router(locked)
    assert router._try_current_data_offer(prefix + task, 0) is None
    assert router._conv.pending_search_offer is None
    assert search.ran == []


@pytest.mark.parametrize('locked', (True, False))
@pytest.mark.parametrize('head', ('how much', 'what'))
@pytest.mark.parametrize('modal', ('does', 'can', 'could', 'would', 'will', 'might', 'should'))
def test_a_named_price_question_keeps_its_offer(locked, head, modal):
    text = f'{head} {modal} a whole house generator cost?'
    router, search, model = _router(locked)
    answer = router._try_current_data_offer(text, 0)
    assert answer is not None and answer.source == 'current_data_offer'
    _offers_the_questions_own_words(router, answer, text)
    assert search.ran == []
