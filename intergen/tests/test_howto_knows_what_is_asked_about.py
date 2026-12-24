# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A how-to is answered by a text that knows the thing it asks about.

One shared word was enough: "how do I clear my browser's cache and cookies"
shares "clear" and "cache" with the package cache and was taught to empty
that, and "how do I recover a file I accidentally deleted" shares "recover"
with the installer and was taught to install the system. Each question here
lies as near to the trigger named beside it as the shipped embedding model
puts it, so the real retrieval, its floors and its filters decide.
"""
import math
from unittest import mock

import pytest

from intergen.howto import HowtoCorpus
from intergen.router import _how_to_thing, _request_fit_words
from intergen.tests.howto_content_helpers import DATA
from intergen.tests.test_truth_screens import _router


class Nearness:
    """Stands in for the embedding model: every trigger is a direction of its
    own, and the question lies at the given cosine to one of them."""

    def __init__(self, triggers):
        self.at = {trigger: i for i, trigger in enumerate(triggers)}
        self.near = None

    def __call__(self, texts):
        rows = []
        for text in texts:
            row = [0.0] * (len(self.at) + 1)
            if text in self.at:
                row[self.at[text]] = 1.0
            else:
                trigger, score = self.near
                row[self.at[trigger]] = score
                row[-1] = math.sqrt(1.0 - score * score)
            rows.append(row)
        return rows


@pytest.fixture(scope="module")
def served():
    router = _router()
    nearness = Nearness([t for e in HowtoCorpus(data_dir=DATA)._entries
                         for t in e.triggers])
    router._howto = HowtoCorpus(nearness, data_dir=DATA)
    assert router._howto._embeddings is not None

    def ask(question, trigger, score):
        nearness.near = (trigger, score)
        _prior, _records, _notes, answer = router._explain_reading(question)
        return answer[1].id if answer is not None and answer[0] == "entry" else None
    return ask


@pytest.mark.parametrize(("question", "nearest", "score"), [
    # the questions as they were asked, then other wordings of each
    ("how do I clear my browser's cache and cookies", "how do I clear the package cache", .755),
    ("how do I clear the browser cache", "how do I clear the package cache", .799),
    ("how do I recover a file I accidentally deleted", "how do I reinstall or recover", .785),
    ("how do I recover a deleted photo", "how do I reinstall or recover", .726),
    ("how do I check my disk's health", "how can I see how full my disk is", .786),
    ("how do I check the health of my hard drive", "how do I check my battery health", .776),
    # the screen, the monitor and the keyboard light are not the computer
    ("how do I turn off the screen", "how do I turn off my computer", .822),
    ("how do I turn off the monitor", "how do I turn off my computer", .841),
    ("how do I turn off the keyboard light", "how do I turn off my computer", .741),
    ("how do I encrypt a USB flash drive", "how do I encrypt my disk", .814),
    ("how do I encrypt a folder", "how do I encrypt my disk", .845),
    ("how do I see how much disk my packages use, with sudo?",
     "how do I see how much disk space I have", .769),
    ("how do I see how much space my installed packages take",
     "how do I see how much disk space I have", .779),
    ("how do I change the default web browser", "how do I change my default shell", .731),
    ("how do I delete an email account", "how do I delete a user", .751),
    ("how do I update my bios", "how do I update my system", .827),
    ("What command lists all installed Python packages with pip?",
     "how do I list installed packages", .735),
    ("How do I set up a new email account in Thunderbird?", "how do I create a new account", .734),
])
def test_a_text_on_another_thing_is_not_the_answer(served, question, nearest, score):
    assert served(question, nearest, score) is None


@pytest.mark.parametrize(("question", "nearest", "score", "entry"), [
    # which one, how many, when, where and for whom are not the thing itself
    ("how do I set up a second monitor?", "how do I set up dual monitors", .896,
     "disp-how-do-i-set-up-dual-monitors"),
    ("how do I update the whole system right after install?", "how do I update my system",
     .843, "pkm-update-system"),
    ("how do I add a second user account for someone in my house?", "how do I add a user",
     .788, "users-add"),
    ("how do I create a user account for the first time?", "how do I create a new account",
     .817, "users-add"),
    ("Is there a way to search for available software from the terminal?",
     "how to look for software", .811, "pkm-search"),
    ("How do I check whether a package is already installed?",
     "how do I check if a package is installed", .948, "pkm-info-list"),
    ("How do I list failed system units before looking through their logs?",
     "how do I see what services failed", .756, "svc-failed-logs"),
    ("how do I turn on night light so the screen is warmer in the evening?",
     "how do I turn on night light", .881, "disp-how-do-i-turn-on-night-light"),
    ("how do I connect to wi-fi?", "how do I connect to wifi", .95, "net-wifi-connect"),
    ("How do I list all running processes in Linux?", "what command lists running processes",
     .808, "system-processes"),
    ("how do I delete a file permanently", "how do I delete a file", .85,
     "files-copy-move-delete"),
    # a text whose command takes a name answers for any one of its kind
    ("how to restart the apache service", "how do I restart a service", .842,
     "svc-start-stop-restart"),
    ("How do I enable a hypothetical systemd service?", "how do I enable a service", .85,
     "svc-enable-disable"),
    # another everyday name for the thing the text is on
    ("How do I mount a USB stick in the terminal?", "how do I mount a usb drive", .891,
     "net-how-do-i-mount-a-usb-drive"),
    ("whats the way to kill a frozen window", "how do I kill a frozen program", .806,
     "svc-how-do-i-kill-a-frozen-program"),
    ("how do I pair a bluetooth keyboard", "how do I pair a bluetooth mouse", .861,
     "hw-how-do-i-pair-a-bluetooth-mouse"),
    ("How do I change the video resolution in the settings menu?",
     "how do I change my screen resolution", .818, "disp-how-do-i-change-my-screen-resolution"),
    ("how do I connect a bluetooth device like headphones?",
     "how do I connect my bluetooth headphones", .927,
     "hw-how-do-i-connect-my-bluetooth-headphones"),
])
def test_a_circumstance_or_a_number_does_not_lose_the_text(served, question, nearest, score,
                                                           entry):
    assert served(question, nearest, score) == entry


@pytest.mark.parametrize(("question", "nearest", "score", "entry"), [
    ("how do I add my HP printer", "how do I add a printer", .893, "net-how-do-i-add-a-printer"),
    ("how do I add my Canon printer", "how do I add a printer", .871, "net-how-do-i-add-a-printer"),
    ("how do I connect to my home network", "how do I connect to wifi", .75, "net-wifi-connect"),
    ("how do I join my home wifi", "how do I join a wireless network", .829, "net-wifi-connect"),
    ("how do I close a frozen app", "an app is not responding how do I close it", .804,
     "svc-an-app-is-not-responding-how-do-i-close-it"),
    ("how do I use two monitors", "how do I set up dual monitors", .894,
     "disp-how-do-i-set-up-dual-monitors"),
    ("how do I set up two monitors", "how do I set up dual monitors", .971,
     "disp-how-do-i-set-up-dual-monitors"),
    ("how do I connect my phone by bluetooth", "how do I connect my bluetooth headphones", .866,
     "hw-how-do-i-connect-my-bluetooth-headphones"),
    ("how do I see how much space is left", "how do I see how much disk space I have", .80,
     "system-disk-space"),
    ("how do I find a lost file", "how do I find a file", .853, "files-find-search"),
    ("how do I get back an older version of a document",
     "how do I recover an earlier version of a file", .854, "system-restore-documents"),
    ("how do I restore my pictures from a backup", "restore my documents from a backup", .818,
     "system-restore-documents"),
    ("how do I back up my photos", "how do I back up my files", .882, "system-backups"),
    ("how do I back up my pictures to a USB stick", "how do I back up my files", .793,
     "system-backups"),
    ("how do I turn on dark mode", "how do I enable dark mode", .95,
     "media-how-do-i-enable-dark-mode"),
])
def test_a_word_beside_the_thing_does_not_lose_the_text(served, question, nearest, score, entry):
    # A maker's name, a home, a photo: the text is on the thing they stand beside.
    assert served(question, nearest, score) == entry


@pytest.mark.parametrize("question", [
    "What do I type to upgrade all my packages at once?",
    "what do I type to update all packages", "what do I enter to upgrade my packages",
])
def test_what_do_i_type_to_asks_how(served, question):
    # .80 is under the floor a question without a how-to opening has to reach.
    assert served(question, "update all my packages", .80) == "pkm-update-system"


@pytest.mark.parametrize(("question", "entry"), [
    ("how do I set the date and time", "media-how-do-i-change-the-timezone"),
    ("there is no sound on my computer", "hw-why-is-there-no-sound"),
    ("how do I change the power settings", "hw-how-do-i-check-my-battery-health"),
    ("how do I back up my documents", "system-backups"),
    ("how do I make a backup", "system-backups"),
    ("how do I turn on the SSH service", "svc-start-stop-restart"),
    ("how do I enable remote login", "svc-start-stop-restart"),
    ("how do I remove unused packages", "pkm-remove"),
    ("how do I turn off my computer", "desktop-power-off"),
    ("how do I shut down my computer", "desktop-power-off"),
    ("how do I restart my computer", "desktop-power-off"),
    ("how do I reboot", "desktop-power-off"),
    ("how do I reboot my computer", "desktop-power-off"),
    ("how do I turn off my laptop", "desktop-power-off"),
    ("how do I shut down my pc", "desktop-power-off"),
    ("how do I restart this machine", "desktop-power-off"),
    ("how do I log out", "desktop-power-off"),
    ("how do I sign out", "desktop-power-off"),
    ("shut down", "desktop-power-off"),
    ("power off", "desktop-power-off"),
    ("log me out", "desktop-power-off"),
])
def test_an_everyday_way_to_ask_reaches_its_own_text(question, entry):
    found, _score = HowtoCorpus(data_dir=DATA).retrieve(question)
    assert found is not None and found.id == entry


def test_the_text_on_turning_the_computer_off_says_who_does_it():
    # "turn off my computer" lies as near to its questions as they do to each
    # other, so the text must not read as the act done.
    (text,) = [e.answer for e in HowtoCorpus(data_dir=DATA)._entries if e.id == "desktop-power-off"]
    assert text.startswith("You do this yourself, so save your work first:")
    assert "**Power Off…**" in text and "`systemctl poweroff`" in text and "`systemctl reboot`" in text
    assert "**Log Out…**" in text and "`gnome-session-quit`" in text


def test_a_farther_text_that_knows_the_thing_is_served_instead(served):
    # The installer's trigger is the nearer one by a hair; it does not know a
    # file, and the text on getting files back does.
    router = _router()
    entries = HowtoCorpus(data_dir=DATA)._entries
    nearness = Nearness([t for e in entries for t in e.triggers])
    router._howto = HowtoCorpus(nearness, data_dir=DATA)
    near, far = "how do I reinstall or recover", "how do I recover an earlier version of a file"

    def both(texts):
        row = [0.0] * (len(nearness.at) + 1)
        row[nearness.at[near]], row[nearness.at[far]] = .7071, .7070
        return [row for _text in texts]
    router._howto._embedder = both
    # Two directions of their own cannot both lie nearer than .7071, so the
    # floor is set below them; the choice between the two is the product's.
    with mock.patch("intergen.howto.DEFAULT_THRESHOLD", .70):
        _prior, _records, _notes, answer = router._explain_reading(
            "how do I recover a file I accidentally deleted")
    assert answer is not None and answer[1].id == "system-restore-documents"


def test_every_question_a_text_is_listed_under_is_one_it_knows():
    for entry in HowtoCorpus(data_dir=DATA)._entries:
        words = _request_fit_words(entry.answer + " " + " ".join(entry.triggers))
        for trigger in entry.triggers:
            for word in _how_to_thing(trigger):
                assert any(spelling <= words for spelling in word), (entry.id, trigger, word)
