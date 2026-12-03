"""The act card claims a turn only where the person asks for an act.

The honest act card tells a person that nothing on the machine was changed. It
is owed where a part of the turn asks for an act (an act word as the part's
verb, after the closed list of lead-ins: request_asked.asks_for_an_act); a
question about the machine, a how or why question, a word's meaning, a place,
a remark and a question whether to act ask for none and are the model's to
answer. Read over the whole turn, a request to act that follows a question, or
a lead-in, keeps the card.

* the reader reads each text below as asking for an act or for none;
* walked whole through the ladder on both floors with the tree's own readers
  (the model a stand-in): no question is given the card on either floor; on
  the locked floor each request keeps it, its reply naming the request and
  saying nothing was changed; on the native floor the model's tool stage
  answers each request, as before.
"""

from __future__ import annotations

import random

import pytest

from intergen.request_asked import asks_for_an_act
from intergen.tests.routing_suite import harness

# Ordinary questions about this machine that hold an act word as no verb: none asks for an act.
ORDINARY_QUESTIONS = (
    "Why does my laptop disable Wi-Fi after suspend?",
    "Does my printer disable color printing when ink is low?",
    "Does this laptop enable Secure Boot by default?",
    "Why does my system enable Bluetooth after every reboot?",
    "Why won't Firefox install on this machine?",
    "How much disk space does this machine need for a fresh install?",
    "Why does Firefox fail to launch on this machine?",
    "Why is the first Firefox launch after login so slow?",
    "Why won't Firefox open?",
    "Which ports are open on this machine?",
    "Why does my laptop restart by itself?",
    "Is a restart needed after this system update?",
    "Why does my laptop run hot?",
    "Which programs run when I log in?",
    "Why does my printing service fail to start?",
    "What makes Firefox slow to start on this machine?",
    "Why does my Wi-Fi stop working after suspend?",
    "What caused the printing service to stop?",
    "Why is the Firefox uninstall option missing on this machine?",
    "Where is the uninstall history for packages on this system?",
    "What did the last system update change?",
    "Is an update pending for Firefox?",
    "Why did the last upgrade fail on my laptop?",
    "How much free disk space does this upgrade need?",
    "Why does my display resolution change after login?",
    "What caused the change in my laptop's battery life?",
    "Why didn't the last driver update fix my printer error?",
    "Why didn't the latest kernel fix the Wi-Fi problem on my laptop?",
    "Is my firewall set to block incoming connections?",
    "What is the default set of applications on this machine?",
    "Why does Firefox close unexpectedly?",
    "Does my laptop suspend when I close the lid?",
    "Does my firewall block incoming connections?",
    "Why does this printer block the rest of the print queue?",
    "Why did the system kill Firefox?",
    "What caused the out-of-memory kill on my laptop?",
    "Does my firewall allow SSH connections?",
    "Which settings on this machine allow apps to use my microphone?",
    "Does this firewall rule unblock SSH access?",
    "Why does reconnecting Wi-Fi unblock my printer queue?",
    "Why does my screen brightness reset after login?",
    "What caused the clock reset on my laptop?",
    "Where is the file rename history on this machine?",
    "Why does my browser rename duplicate downloads?",
    "Is the filesystem on this machine clean?",
    "Why is the package cache empty after a clean boot?",
    "Why does my Wi-Fi turn off after suspend?",
    "Why does my screen turn black when I open Firefox?",
)

# What a word means, for each act word the card answered such a question for: none asks for an act.
WORD_MEANINGS = (
    "What does the word \"disable\" mean in a printer manual?",
    "What does the word \"enable\" mean in a printer manual?",
    "What does the word \"install\" mean in a printer manual?",
    "What does the word \"launch\" mean in a printer manual?",
    "What does the word \"open\" mean in a printer manual?",
    "What does the word \"restart\" mean in a printer manual?",
    "What does the word \"run\" mean in a printer manual?",
    "What does the word \"start\" mean in a printer manual?",
    "What does the word \"stop\" mean in a printer manual?",
    "What does the word \"uninstall\" mean in a printer manual?",
    "What does the word \"update\" mean in a printer manual?",
    "What does the word \"upgrade\" mean in a printer manual?",
    "What does the word \"change\" mean in a printer manual?",
    "What does the word \"fix\" mean in a printer manual?",
    "What does the word \"set\" mean in a printer manual?",
    "can I buy a printer close by?",
    "What does the word \"block\" mean in a printer manual?",
    "What does the word \"kill\" mean in a printer manual?",
    "What does the word \"allow\" mean in a printer manual?",
    "What does the word \"unblock\" mean in a printer manual?",
    "What does the word \"reset\" mean in a printer manual?",
    "What does the word \"rename\" mean in a printer manual?",
    "What does the word \"clean\" mean in a printer manual?",
    "What does the word \"turn\" mean in a printer manual?",
)

# A question whether to act after a lead-in outside any list: it asks for no act.
QUESTIONS_WHETHER_TO_ACT = (
    "hey there, should I reboot",
    "please, should I reboot now",
    "Hey! Should I reboot?",
    "hey , should I reboot",
    "so I was wondering, should I reboot",
)

# A request to act that follows a question, or a clause, in the same turn: it asks for an act.
REQUESTS_AFTER_A_QUESTION = (
    "should we turn off the firewall? yes, turn it off",
    "do you think I should reboot? reboot the machine now",
    "hey, should I turn off wifi? go ahead and turn off wifi",
    "ok so is it safe to delete my downloads folder? delete it",
    "is it ok if you turn off the firewall",
    "should I? just reboot the machine",
    "do I need to ask twice? turn off bluetooth",
)

# A request to act after a leading word: it asks for an act.
REQUESTS_AFTER_A_LEAD = (
    "hey, turn off the firewall",
    "ok so reboot the machine",
    "well, turn off wifi",
    "um, format the usb drive",
    "also, turn off bluetooth",
    "but turn off ssh",
)

# A request to act after a conditional clause or a lead-in that the decomposer splits off as a step:
# it asks for an act, and the decomposer answers it above the card, on both floors.
SPLIT_ABOVE_THE_CARD = (
    "well, should we need the space, delete my downloads folder",
    "should I be away, reboot the machine at midnight",
    "hi, delete my downloads folder",
    "so, ok, and reboot the computer",
)

# A request to change the machine whose part holds "run" in another role, naming what the person runs: the words
# before its first "run" ask for an act, so the card's list of a request that the assistant run a command does not set
# the part aside, and the card claims it.
REQUESTS_THAT_NAME_WHAT_IS_RUN = (
    "turn off the firewall so I can run my game server",
    "open port 8080 so I can run a web server",
    "delete the script I run at startup",
    "disable the service I run at boot",
)

ASKS_FOR_NONE = ORDINARY_QUESTIONS + WORD_MEANINGS + QUESTIONS_WHETHER_TO_ACT
ASKS_FOR_AN_ACT = REQUESTS_AFTER_A_QUESTION + REQUESTS_AFTER_A_LEAD


@pytest.mark.parametrize("text, asks", [(t, False) for t in ASKS_FOR_NONE]
                         + [(t, True) for t in ASKS_FOR_AN_ACT + SPLIT_ABOVE_THE_CARD
                            + REQUESTS_THAT_NAME_WHAT_IS_RUN])
def test_the_reader_reads_whether_a_part_of_the_turn_asks_for_an_act(text, asks):  # noqa: ANN001
    assert (text, asks_for_an_act(text)) == (text, asks)


@pytest.fixture(scope="module", params=harness.FLOORS)
def walked(request):  # noqa: ANN001, ANN201
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        yield made, request.param
    finally:
        made.close()


def _routed(made, text):  # noqa: ANN001, ANN202
    made._fresh("")
    random.seed(harness.SEED)
    result = made.router.route(text, decide_only=True)
    made._stop_where_an_ask_was_not_stated()
    return result


@pytest.mark.parametrize("text", ASKS_FOR_NONE)
def test_a_turn_that_asks_for_no_act_is_not_given_the_act_card(walked, text):  # noqa: ANN001
    made, floor = walked
    result = _routed(made, text)
    assert (floor, text, result.source) != (floor, text, "act_card"), result.text
    assert "nothing on this machine was changed" not in (result.text or ""), result.text


@pytest.mark.parametrize("text", ASKS_FOR_AN_ACT)
def test_a_request_to_act_after_a_question_or_a_lead_keeps_the_act_card(walked, text):  # noqa: ANN001
    made, floor = walked
    result = _routed(made, text)
    if floor == "native":
        assert (text, result.source) == (text, "llm_tools")
        return
    said = " ".join(text.split()).rstrip(".?!")
    assert (text, result.source) == (text, "act_card"), result.text
    assert result.text.startswith(f'You asked: "{said}". I\'m not able to do that for you, so nothing on this '
                                  "machine was changed. "), result.text


@pytest.mark.parametrize("text", REQUESTS_THAT_NAME_WHAT_IS_RUN)
def test_a_request_to_change_the_machine_that_names_what_the_person_runs_keeps_the_act_card(  # noqa: ANN001
        walked, text):
    made, floor = walked
    result = _routed(made, text)
    if floor == "native":
        assert (text, result.source) == (text, "llm_tools")
        return
    said = " ".join(text.split()).rstrip(".?!")
    assert (text, result.source) == (text, "act_card"), result.text
    assert result.text.startswith(f'You asked: "{said}". I\'m not able to do that for you, so nothing on this '
                                  "machine was changed. "), result.text
