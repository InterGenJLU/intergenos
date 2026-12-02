# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every place a sentence names is read as a place: a leading phrase that is
not a discourse lead, a demonstrative with an adjective or a possessive that
names another machine, an address with a user or a port, an action's leading
place or remote means. This machine's own parts and the words that stay inside
a local request are not another place."""
import pytest
from intergen import intents
from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere

LEADS = ("on web1", "on web1.example.com", "on db-01", "on my nas", "on the raspberry pi",
         "on the droplet", "at 203.0.113.5", "on 198.51.100.2", "at my mom's house", "at my friend's",
         "at grandma's", "in the usa", "on that one", "at the library", "in the lab", "at the shop")
QUESTIONS = ("what's my kernel?", "what time is it?", "what groups am I in?", "how much memory do I have?")


@pytest.mark.parametrize('lead', LEADS)
@pytest.mark.parametrize('question', QUESTIONS)
def test_a_leading_phrase_is_the_questions_place(lead, question):
    for text in (f"{lead}, {question}", f"{lead} {question}"):
        assert intents.another_place_named(text) == lead, text


DISCOURSE = ("on second thought", "in that case", "in the meantime", "at last", "in short", "in fact",
             "at least", "on the other hand", "in general", "in any case", "at any rate", "in other words",
             "at first", "on a side note", "in the end", "on balance", "in addition", "in the first place",
             "at this point", "in my opinion", "at the moment", "at present", "at any time", "at the same time",
             "in the morning", "at night", "on the whole", "in this case", "on that note", "in hindsight")


@pytest.mark.parametrize('lead', DISCOURSE)
def test_a_discourse_lead_names_no_place(lead):
    for text in (f"{lead}, what's my kernel?", f"{lead} what time is it?"):
        assert intents.another_place_named(text) is None, text


def test_every_closed_discourse_lead_names_no_place():
    leads = intents._DISCOURSE_LEADS
    assert set(DISCOURSE) <= leads
    for lead in sorted(leads):
        for text in (f"{lead}, what's my kernel?", f"{lead} what time is it?"):
            assert intents.another_place_named(text) is None, text


OTHER = ("third", "fourth", "secondary", "alternate", "another", "friend's", "neighbor's",
         "coworker's", "mom's", "external", "foreign", "distant", "offsite", "faraway", "separate")


@pytest.mark.parametrize('adjective', OTHER)
@pytest.mark.parametrize('machine', ('machine', 'server', 'laptop'))
def test_a_demonstrative_with_another_adjective_names_another_machine(adjective, machine):
    place = f"on this {adjective} {machine}"
    assert intents.another_place_named(f"what's my kernel {place}?") == place
    assert intents.another_place_named(f"am I an admin {place}?") == place
    assert intents.own_account_arm(f"am I an admin {place}?") is None


@pytest.mark.parametrize('adjective', ("own", "local", "current", "present", "very", "same", "exact",
                                       "particular", "specific"))
def test_a_local_adjective_keeps_this_machine(adjective):
    for text in (f"what's my kernel on this {adjective} machine?",
                 f"am I an admin on this {adjective} laptop?"):
        assert intents.another_place_named(text) is None, text
    assert intents.own_account_arm(f"am I an admin on this {adjective} laptop?") is not None


@pytest.mark.parametrize('text', ("what's my hostname on this machine here?",
                                  "what's my ip on this box right here?",
                                  "how much space is on this machine's disk?",
                                  "what's my kernel on 127.0.0.1?"))
def test_this_machine_and_its_loopback_are_here(text):
    assert intents.another_place_named(text) is None


# What follows the machine word says when or how, never which machine; a
# demonstrative that names no machine names no other place.
@pytest.mark.parametrize('text', ("is nginx running on this machine yet?",
                                  "what's my hostname on this machine directly?",
                                  "can you install packages on this computer yourself?",
                                  "No printer is set up on this machine yet.",
                                  "did not answer on this machine (127.0.0.1:8089)",
                                  "exec is blocked in this hermetic case",
                                  "if a service is not in this list, say",
                                  "what's my kernel in this turn?",
                                  "how much is one of these worth these days"))
def test_words_after_this_machine_or_no_machine_name_no_other_place(text):
    assert intents.another_place_named(text) is None, text


@pytest.mark.parametrize('text', ("is the panel answering on 127.0.0.1:8089?",
                                  "panel unreachable on this machine at 127.0.0.1:8089",
                                  "what's listening on localhost:8089?"))
def test_the_loopback_with_a_port_is_this_machine(text):
    assert intents.another_place_named(text) is None, text


@pytest.mark.parametrize('text,place', (
    ("what's my kernel on this other one?", "on this other one"),
    ("what's my uid on 203.0.113.5:8089?", "on 203.0.113.5 8089"),
    ("what's my kernel on this remote?", "on this remote"),
    ("what's my ip on this third machine yet?", "on this third machine yet"),
    ("what's my kernel on this friend's server today?", "on this friend's server")))
def test_another_machine_stays_another_with_words_after_it(text, place):
    assert intents.another_place_named(text) == place, text


@pytest.mark.parametrize('text', ("is nginx running on this machine yet?",
                                  "what's my hostname on this machine directly?"))
def test_a_question_about_this_machine_with_a_word_after_it_is_answered_here(text):
    case = _Elsewhere()
    result = case._turn(case._router(), text)
    assert "I only act on and read this machine" not in result.text, (text, result.text)
    assert "I didn't look anywhere else" not in result.text, (text, result.text)


@pytest.mark.parametrize('adjective', ("other", "remote", "second", "different", "neighbouring",
                                       "neighboring", "next", "spare", "backup", "work"))
@pytest.mark.parametrize('part', ('disk', 'drive', 'partition', 'folder', 'gpu', 'screen', 'monitor'))
def test_this_machines_own_parts_are_here(adjective, part):
    for text in (f"how much space is on my {adjective} {part}?",
                 f"create a file called a.txt in my {adjective} {part}",
                 f"what's the time on my {adjective} {part}?"):
        assert intents.another_place_named(text) is None, text


@pytest.mark.parametrize('address', ('203.0.113.5', '198.51.100.2', 'root@203.0.113.5', 'root@web1'))
@pytest.mark.parametrize('preposition', ('on', 'at'))
def test_an_address_is_a_place(address, preposition):
    assert intents.another_place_named(f"what's my kernel {preposition} {address}?") == f"{preposition} {address}"


def test_an_address_with_a_port_is_a_place():
    assert intents.another_place_named("what's my uid on 203.0.113.5:22?") is not None


ACTIONS = ("install nginx", "restart nginx", "open firefox", "run uptime", "take a screenshot",
           "create a file called a.txt")


@pytest.mark.parametrize('form', ("on that server, {v}", "on web1, {v}", "there, {v}", "over there, {v}",
                                  "onto that server, {v}", "on my other laptop {v}", "remotely {v}",
                                  "ssh into that server and {v}", "connect to that server and {v}",
                                  "log into that server and {v}", "{v} using ssh", "{v} with ssh",
                                  "{v} by ssh", "{v} using ansible", "{v} on root@203.0.113.5",
                                  "{v} on 203.0.113.5:22"))
@pytest.mark.parametrize('action', ACTIONS)
def test_an_action_with_another_place_is_not_done_here(form, action):
    case = _Elsewhere()
    router = case._router()
    result = case._turn(router, form.format(v=action))
    assert not case.dispatched, (form, case.dispatched, result.text)
    assert router._pending_action_offer is None


@pytest.mark.parametrize('request_', ("install nginx if it's not there", "remove firefox if it is still there",
                                      "open firefox if it's there", "kill firefox if it's still there",
                                      "find notes.txt in there", "create a file called a.txt in there",
                                      "run ls in there", "install remote", "install gnome-remote", "run remote",
                                      "restart remote", "run git remote", "execute git remote",
                                      "install nginx on 127.0.0.1", "install nginx on ::1",
                                      "restart nginx on 127.0.0.1", "run uptime on 127.0.0.1",
                                      "on second thought, install nginx", "find the square root of pi"))
def test_words_that_stay_inside_a_local_request_name_no_other_place(request_):
    case = _Elsewhere()
    result = case._asked_once(request_)
    assert 'I only act on and read this machine' not in result.text, result.text


@pytest.mark.parametrize('request_', ("run uptime remote", "run uptime there", "install nginx there",
                                      "open firefox on it", "run ls there", "find notes.txt elsewhere"))
def test_a_bare_destination_after_the_object_stays_declined(request_):
    case = _Elsewhere()
    router = case._router()
    case._turn(router, request_)
    assert not case.dispatched, request_
