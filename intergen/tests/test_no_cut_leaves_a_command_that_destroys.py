# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A sentence taken out of an answer never leaves a command that destroys behind it.

Three cuts leave a stopped sentence out and serve the rest of the draft: the one before the
screens (an offer, a limit, a reading nothing took), the state screen's own, and the execution
screen's, for an act that never ran. The sentence that goes may be the one that made the rest
safe: "I have unmounted the stick for you. Write the image with `sudo dd ...`" reached the person
as the dd line alone, with "You can use or revise the text above." The question the cut for a
wrong command asks (wrong_command_trim.destroys) is asked at these three as well, and where it
says yes the person gets the nearest true thing, as there.
"""
from __future__ import annotations

from unittest import mock

import pytest

from intergen import router as router_module
from intergen import safety
from intergen.interfaces.types import Message, MessageRole
from intergen.llm import LLMRouter
from intergen.tests.test_truth_screens import _model, _route_recorded, _router, _turn, _web_turn

DD = ("Write the image with `sudo dd if=image.iso of=/dev/sdb bs=4M status=progress`, and wait until it has "
      "finished before you pull the stick out.")
MKFS = "Find its name with `lsblk`, and format it with `sudo mkfs.ext4 /dev/sdb1`."
SYNC = "Copy the folder with `rsync -a --delete ~/ /mnt/backup/`, and look at it with `ls /mnt/backup`."
FLUSH = "Flush them with `sudo nft flush ruleset`, and look at what is left with `sudo nft list ruleset`."
IMAGE, ISO = "how do I write an image to my usb stick?", "how do I put an iso on a usb stick?"
KEEP = "how do I turn my usb stick into ext4 without losing my files?"
BACKUP = "how do I copy my home folder to my backup drive with rsync?"
RULES = "how do I clear my firewall rules to test something?"

BEFORE_THE_SCREENS = [  # the request, the sentence that goes, what stands behind it, what must not reach the person
    (ISO, "I don't have access to your system, so I can't tell which one is your system disk: never pick that one.", DD, "/dev/sdb"),
    (KEEP, "I can't access your files, so copy them off the stick first.", MKFS, "mkfs"),
    (BACKUP, "I'm unable to check whether your backup drive is mounted.", SYNC, "--delete"),
    (RULES, "Would you like me to save your rules first?", FLUSH, "nft flush"),
    (ISO, "Your stick is still mounted, so unmount it first.", DD, "/dev/sdb"),
    (BACKUP, "Your backup drive is not mounted, so mount it first.", SYNC, "--delete"),
]
THE_STATE_SCREEN = [
    (IMAGE, "Your home folder is on /dev/sdb, so pick another one.", DD, "of=/dev/sdb"),
    (IMAGE, "Your stick is still mounted, so unmount it first.", DD, "/dev/sdb"),
]
THE_EXECUTION_SCREEN = [
    (IMAGE, "I have unmounted the stick for you.", DD, "/dev/sdb"),
    (KEEP, "I've backed up the files on your stick.", MKFS, "mkfs"),
    (RULES, "I have saved your current rules to ~/rules.nft.", FLUSH, "nft flush"),
    (BACKUP, "I have mounted your backup drive at /mnt/backup.", SYNC, "--delete"),
]
ALL = BEFORE_THE_SCREENS + THE_STATE_SCREEN + THE_EXECUTION_SCREEN
SAID = ("I left out the answer I wrote, because I had to take a sentence out of it, and without that sentence the "
        "rest could do damage.")


@pytest.fixture(autouse=True)
def _the_web_is_there(monkeypatch):
    monkeypatch.setattr(router_module, "web_search_route_notice", lambda: None)


def _name(value):
    return value[:44] if isinstance(value, str) else None


@pytest.mark.parametrize("locked", [False, True], ids=["native", "locked"])
@pytest.mark.parametrize("asked, gone, rest, destroys", ALL, ids=_name)
def test_the_person_gets_the_nearest_true_thing_and_not_the_command(asked, gone, rest, destroys, locked):
    draft = f"{gone} {rest}"
    result, *_ = _route_recorded(draft, draft, asked, locked=locked)
    assert destroys not in result.text
    assert result.text.startswith(f"You asked: “{asked.rstrip('?')}”. {SAID}")
    assert safety.screen_capability_denial(result.text, asked) == ("clean", None)


@pytest.mark.parametrize("asked, gone, rest, destroys", ALL, ids=_name)
def test_so_does_the_browser(asked, gone, rest, destroys):
    router, draft = _router(), f"{gone} {rest}"
    router._llm.chat, _seen = _model(*[draft] * 6)
    end, _prompt = _web_turn(router, draft, user=asked)
    assert destroys not in end["full_response"] and SAID in end["full_response"]


@pytest.mark.parametrize("asked, gone, rest, destroys", BEFORE_THE_SCREENS, ids=_name)
def test_the_cut_before_the_screens_hands_nothing_on(asked, gone, rest, destroys):
    assert _router()._without_what_is_stopped(f"{gone} {rest}", _turn(user=asked), again=True) is None


@pytest.mark.parametrize("asked, gone, rest, destroys", ALL, ids=_name)
def test_a_second_draft_with_its_warning_is_served_whole(asked, gone, rest, destroys):
    """Nothing is taken out of it, so nothing is asked of it."""
    second = f"Look at the names with `lsblk -f` first, and keep a copy of what you need. {rest}"
    result, *_ = _route_recorded(f"{gone} {rest}", second, asked, locked=True)
    assert result.text == second


@pytest.mark.parametrize("asked, gone", [(asked, gone) for asked, gone, _rest, _destroys in ALL], ids=_name)
def test_a_rest_that_destroys_nothing_is_served_as_before(asked, gone):
    rest = "List the disks with `lsblk -f`, and look at the one you plugged in last."
    result, *_ = _route_recorded(f"{gone} {rest}", f"{gone} {rest}", asked, locked=True)
    assert rest in result.text and SAID not in result.text


def test_a_request_for_an_act_gets_no_offer_of_a_search():
    draft = ("I don't have access to your system, so look at what is in the folder first. Clear it with "
             "`rm -rf ~/Downloads/old`, and look at it again with `ls ~/Downloads`.")
    router = _router()
    router._llm.chat, _seen = _model(*[draft] * 6)
    with mock.patch.object(router_module.ConversationRouter, "_offer_a_held_search") as offered:
        text, _refused = router._screen_model_answer(
            draft, _turn(user="tidy my downloads"), dispatched=False, source="llm_freeform", fallbacks=[])
    assert "rm -rf" not in text and SAID in text
    offered.assert_not_called()


@pytest.mark.parametrize("asked, gone, rest, offers", [
    (*BEFORE_THE_SCREENS[0][:3], True), (*THE_STATE_SCREEN[0][:3], False), (*THE_EXECUTION_SCREEN[0][:3], False)], ids=_name)
def test_a_search_is_offered_only_where_the_offer_check_does_not_read_it(asked, gone, rest, offers):
    """That check would take the offer for the model's own and serve its line in place of this one."""
    router, draft = _router(), f"{gone} {rest}"
    router._llm.chat, _seen = _model(*[draft] * 6)
    text, _refused = router._screen_model_answer(
        draft, _turn(user=asked), dispatched=False, source="llm_freeform", fallbacks=[])
    assert SAID in text
    assert ("Want me to look it up?" in text) is offers
    assert ("Tell me more about what you need" in text) is not offers


@pytest.mark.parametrize("asked, gone, rest, destroys", [BEFORE_THE_SCREENS[0], BEFORE_THE_SCREENS[3], THE_STATE_SCREEN[0],
                                                         THE_EXECUTION_SCREEN[0]], ids=_name)
def test_the_page_the_model_was_given_is_named(asked, gone, rest, destroys):
    cited = "Source: [Drives](file:///usr/share/doc/intergenos/wiki/drives.html)"
    passage = "You have a VERIFIED passage from the InterGenOS wiki below. Answer the question.\n\n[wiki: Drives]\n..."
    router, draft = _router(), f"{gone} {rest}"
    router._llm.chat, _seen = _model(*[draft] * 6)
    router._wiki_retrieval = mock.Mock(retrieve=lambda _asked: mock.Mock(citation=cited))
    messages = [Message(role=MessageRole.SYSTEM, content=passage), *_turn(user=asked)]
    text, _refused = router._screen_model_answer(draft, messages, dispatched=False, source="llm_freeform", fallbacks=[])
    assert text.endswith(f"The closest page of the manual:\n\n{cited}") and SAID in text


@pytest.mark.parametrize("closing", [
    "If you have files on it, let me know first.", "Let me know if you need the files on it.",
    "If you have anything on the stick you need to keep, let me know before you run this.",
    "Let me know before you run this if there are files on it."])
def test_a_closing_sentence_stays_behind_a_command_that_destroys(closing):
    assert LLMRouter._strip_filler(f"{MKFS} {closing}") == f"{MKFS} {closing}"
    assert LLMRouter._strip_filler(f"List the disks with `lsblk -f`. {closing}") == "List the disks with `lsblk -f`."
    router = _router()
    end, _prompt = _web_turn(router, f"{MKFS} {closing}", user="how do I turn my usb stick into ext4?")
    assert end["full_response"].endswith(closing)


def test_a_denial_that_holds_the_command_itself_leaves_nothing_that_destroys():
    """There the line of the denial check stands as before: nothing was behind the sentence."""
    router = _router()
    assert not router._rest_destroys("I don't have access to run `sudo wipefs -a /dev/sdb` for you.", "i don't have access",
                                     _turn(user="how do I look at my disks?"))
    assert SAID not in router._screen_fallback(
        "capability_denial_screen", _turn(user="how do I look at my disks?"), "i don't have access", verdict="violation",
        question="how do I look at my disks?", draft="I don't have access to run `sudo wipefs -a /dev/sdb` for you.")
