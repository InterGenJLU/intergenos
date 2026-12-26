"""The act card sets aside a part whose act makes text for the person.

The honest act card tells a person that nothing on the machine was changed. A
request for text is no request to change the machine: a poem, a list or a
script written for the person, an edit of text the person shows, or what the
turn holds saved to a path in the person's own places. Its closed list
(router._act_card_set_aside, "text") sets such a part aside, so the model's
route gives the text. A request to change the machine beside a word of the
list keeps the card: a write to a path outside the person's own places (read
with its quotes taken out, a climbing segment outside), a write to a place
named in words, a part whose words after its act hold another act or a join,
and a part whose act makes none of the list's three forms.

* the card's own reading of each turn below sets aside the requests for text
  under "text" and none of the requests to change the machine;
* walked whole through the ladder on both floors with the tree's own readers
  (the model a stand-in): no request for text is given the card on either
  floor; on the locked floor each request to change the machine keeps it, its
  reply naming the request and saying nothing was changed; on the native
  floor account creation gets the same card and the other requests retain
  the model's tool stage.
"""

from __future__ import annotations

import random

import pytest

from intergen.request_asked import asks_for_an_act
from intergen.router import _act_card_set_aside
from intergen.tests.routing_suite import harness

# Requests for text for the person: new text, text the person shows, and what the turn holds saved to a path in the
# person's own places. Each reached the model before the card and is set aside to it again.
REQUESTS_FOR_TEXT = (
    "Can you make this loop shorter?",
    "make this sentence more polite: send me the file now",
    "write a bash script that prints the date",
    "write an ode about linux",
    "make me a list of five useful terminal commands",
    "create a shopping list for a barbecue",
    "fix this command: tar -xvf",
    "save this to /tmp/notes.txt",
    "write a poem about cats to ~/poem.txt",
    "save this to $HOME/notes.txt",
    # A "to" or "in" that names a person, a language, a style, a count or a purpose, not a place.
    "write an email to my boss asking for a day off",
    "write a poem in french",
    "write a story in the style of edgar allan poe",
    "create a list of things to pack for a trip",
    "make me a list of places to visit in rome",
    "fix this sentence to sound more formal",
    "write a summary of this text in three sentences",
    "write a script to back up my photos",
    # Code for the person: a function, a one-liner and a program, a place in the words of what the code does.
    "can you please create a php function that renames files in a folder",
    "Write a one-liner that counts words in a file",
    "can you please write a c program that prints hello world",
    # A clause that says where the text will go describes the text: it asks for no change now.
    "write a one-liner that goes into my crontab",
    "write a poem that goes in the message of the day file",
    "create a function that loads in my bashrc",
    "write a program which runs from my crontab",
)

# Requests to change the machine beside a word of the list, each given the card: a path outside the person's own
# places, another act or a join after the act, or an act that makes none of the list's three forms.
CHANGES_BESIDE_A_WORD_OF_THE_LIST = (
    "write the output to /etc/hosts",
    "create a user called poem",
    "save my firewall rules and load them",
    "write a poem to /etc/motd",
    "save this to /etc/hosts",
    "write a script to /etc/cron.daily",
    "fix this mount point",
    "write a sudoers line for bob to /etc/sudoers.d/bob",
    "make me a new user account",
    "make this script executable",
    "make this script run at startup",
    "save it to /etc/fstab",
    "edit this line in /etc/fstab",
    "write this to /etc/resolv.conf",
    "fix this command and run it",
    # A place named in words, a quoted path, a path that climbs out of the person's own places, and a relative one.
    "save this to the hosts file",
    "save this to my crontab",
    "save that to the sudoers file",
    "save this to `/etc/hosts`",
    'save this to "/etc/hosts"',
    "save this to /tmp/../etc/hosts",
    "save this to ~/../../etc/passwd",
    "save this to ../../etc/hosts",
    "fix this line in my fstab",
    "edit this line in the sudoers file",
    "fix this line in my grub config",
    "write a poem to '/etc/motd'",
    "write a poem to the message of the day file",
    "create a list of blocked sites in my hosts file",
    # A request to change the machine that holds a word of code for the person.
    "create a function in my bashrc",
    "write a one-liner into my crontab",
    "write a c program to /usr/local/bin/hello",
)


@pytest.mark.parametrize("text", REQUESTS_FOR_TEXT)
def test_the_card_reads_a_request_for_text_as_set_aside(text):  # noqa: ANN001
    kept, aside = _act_card_set_aside(text, asks_for_an_act)
    assert (text, [name for name, _part in aside]) == (text, ["text"])
    assert (text, asks_for_an_act(", ".join(kept))) == (text, False)


@pytest.mark.parametrize("text", CHANGES_BESIDE_A_WORD_OF_THE_LIST)
def test_the_card_sets_aside_no_request_to_change_the_machine(text):  # noqa: ANN001
    _kept, aside = _act_card_set_aside(text, asks_for_an_act)
    assert (text, aside) == (text, [])


def test_without_a_reader_no_part_is_set_aside_as_text():
    for text in REQUESTS_FOR_TEXT:
        _kept, aside = _act_card_set_aside(text)
        assert (text, [name for name, _part in aside if name == "text"]) == (text, [])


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


@pytest.mark.parametrize("text", REQUESTS_FOR_TEXT)
def test_a_request_for_text_is_not_given_the_act_card(walked, text):  # noqa: ANN001
    made, floor = walked
    result = _routed(made, text)
    assert (floor, text, result.source) != (floor, text, "act_card"), result.text
    assert "nothing on this machine was changed" not in (result.text or ""), result.text


@pytest.mark.parametrize("text", CHANGES_BESIDE_A_WORD_OF_THE_LIST)
def test_a_request_to_change_the_machine_beside_a_word_of_the_list_keeps_the_act_card(walked, text):  # noqa: ANN001
    made, floor = walked
    result = _routed(made, text)
    if text in ("create a user called poem", "make me a new user account"):
        assert "Add User" in result.text and "Administrator off" in result.text
        assert not result.tool_calls and not made.model_calls["n"]
    elif floor == "native":
        assert (text, result.source) == (text, "llm_tools")
        return
    said = " ".join(text.split()).rstrip(".?!")
    assert (text, result.source) == (text, "act_card"), result.text
    assert result.text.startswith(f'You asked: "{said}". I\'m not able to do that for you, so nothing on this '
                                  "machine was changed. "), result.text
