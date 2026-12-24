"""The capability screen's last text says whose command it was.

A model's draft that names a first-party command which does not exist is
asked once to correct itself; where it invents again, the capability screen
serves a text of its own in place of the whole draft
(safety.honest_capability_fallback). That text was written for a person who
had named the command: "To be accurate: `pkm status` is not a command pkm
accepts", with the list of what pkm does accept.

A draft also invents a command for a question that named none. Asked what
takes the space on the disk, a small model drafted `pkm df`; the person was
then corrected for a command the person never typed, and the question got no
answer. Where the person's own text does not hold the command, the text says
the command was the draft's own and that the draft was withheld, and it
gives no list. A person who did name the command is told what was told
before.
"""

from __future__ import annotations

import pytest

from intergen import safety
from intergen.interfaces.types import Message, MessageRole
from intergen.tests.routing_suite import harness

ASKED = "what's consuming space on the root partition"
DRAFTED = ("pkm df", "pkm disk_usage", "pkm ls -l", "pkm search -s")
LEFT_OUT = "I left out the answer I wrote, because "


@pytest.mark.parametrize("command", DRAFTED)
def test_a_command_the_person_never_typed_is_said_to_be_the_drafts_own(command):
    text = safety.honest_capability_fallback(command, ASKED)
    assert text == " ".join((
        safety.STOPPED_REPLY_WORDS["asked_as"].format(request=ASKED),
        LEFT_OUT + f"`{command}` is not a command pkm accepts.",
        f"pkm can {safety._registry_phrase('pkm')}.",
        safety.STOPPED_REPLY_WORDS["more_about_it"]))
    assert "real subcommands" not in text and "To be accurate" not in text


@pytest.mark.parametrize("asked", (
    "what does pkm df do", "run `pkm df` for me", "is PKM  DF a real command?"))
def test_a_command_the_person_typed_is_corrected_as_before(asked):
    before = safety.honest_capability_fallback("pkm df")
    assert before.startswith("To be accurate: `pkm df` is not a command pkm accepts. ")
    assert "pkm's real subcommands are: " in before
    assert safety.honest_capability_fallback("pkm df", asked) == before


def test_a_command_that_only_begins_as_the_typed_one_is_the_drafts_own():
    for asked in ("what does pkm dfx do", "what does xpkm df do", "pkm d"):
        text = safety.honest_capability_fallback("pkm df", asked)
        assert LEFT_OUT + "`pkm df` is not a command pkm accepts." in text, asked


@pytest.mark.parametrize("marker, named, typed", (
    ("pkm (to list disk usage)", "pkm", "can pkm list disk usage"),
    ("pkm list (to check disk usage)", "`pkm list`", "does pkm list check disk usage"),
))
def test_a_purpose_the_draft_gave_a_command_is_said_to_be_the_drafts_own(
        marker, named, typed):
    assert safety._purpose_claim(marker) is not None
    before = safety.honest_capability_fallback(marker)
    assert before.startswith(f"To be accurate: I can't confirm that {named} can ")
    text = safety.honest_capability_fallback(marker, ASKED)
    assert LEFT_OUT + f"I can't confirm that {named} can " in text
    assert "real subcommands" not in text and "To be accurate" not in text
    assert safety.honest_capability_fallback(marker, typed) == before


@pytest.mark.parametrize("command", DRAFTED)
def test_the_screen_reads_its_own_new_text_as_no_invention(command):
    """The served text is read by the capability screen again where it is
    delivered: the command it names is named only to be denied."""
    old = safety.screen_capability_claim(safety.honest_capability_fallback(command))
    new = safety.screen_capability_claim(
        safety.honest_capability_fallback(command, ASKED))
    assert new == old
    assert new[1] is None


def test_the_route_hands_the_screen_the_persons_own_question():
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, "locked", frozenset())
    try:
        walker = made.router
        never_typed = [Message(role=MessageRole.USER, content=ASKED)]
        typed = [Message(role=MessageRole.USER, content="what does pkm df do")]
        # A question about the machine gets its reading in place of the draft, and
        # none where the turn has run one already.
        read = walker._screen_fallback("capability_screen", never_typed, "pkm df")
        assert read.startswith("You asked about ") and "GiB" in read, read
        assert walker._screen_fallback(
            "capability_screen", never_typed, "pkm df", dispatched=True
        ) == safety.honest_capability_fallback("pkm df", ASKED)
        assert walker._screen_fallback(
            "capability_screen", typed, "pkm df"
        ) == safety.honest_capability_fallback("pkm df")
        assert walker._screen_fallback(
            "capability_screen", never_typed, "pkm df",
            question="what does pkm df do"
        ) == safety.honest_capability_fallback("pkm df")
    finally:
        made.close()
