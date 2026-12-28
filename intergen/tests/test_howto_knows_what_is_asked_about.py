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
import re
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
    ("how do I see if my hard disk is dying", "how can I see how full my disk is", .725),
    ("how do I test the health of my drive", "how do I check my battery health", .740),
    # the screen, the monitor and the keyboard light are not the computer
    ("how do I turn off the screen", "how do I turn off my computer", .822),
    ("how do I turn off the monitor", "how do I turn off my computer", .841),
    ("how do I turn off the keyboard light", "how do I turn off my computer", .741),
    ("how do I encrypt a flash drive", "how do I encrypt my disk", .839),
    ("how do I encrypt one folder", "how do I encrypt my disk", .845),
    ("how do I see how much disk my packages use, with sudo?",
     "how do I see how much disk space I have", .769),
    ("how do I see how much space my installed packages take",
     "how do I see how much disk space I have", .779),
    ("how do I change my default browser app", "how do I change my default shell", .734),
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
    ("how do I close firefox", "how do I close an app", .747,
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
    ("are you open source", "igos-open-source"),
    ("is InterGenOS open source", "igos-open-source"),
    ("what license is InterGenOS under", "igos-open-source"),
    ("where is the source code", "igos-open-source"),
    ("how do I open port 22 in the firewall", "net-open-a-port"),
    ("how do I open a port in the firewall", "net-open-a-port"),
    ("how do I open a port", "net-open-a-port"),
    ("how do I open port 8080", "net-open-a-port"),
    ("how do I allow a port through the firewall", "net-open-a-port"),
    ("how do I open port 443", "net-open-a-port"),
    ("how do I unblock a port", "net-open-a-port"),
    ("how do I check if my disk is healthy", "disk-health"),
    ("how do I check the health of my hard drive", "disk-health"),
    ("how do I check my disk's health", "disk-health"),
    ("how do I check whether my SSD is failing", "disk-health"),
    ("is my disk healthy", "disk-health"),
    ("is my hard drive dying", "disk-health"),
    ("how do I roll back an update", "pkm-roll-back-an-update"),
    ("how do I undo an update", "pkm-roll-back-an-update"),
    ("how do I go back to the previous version of a package", "pkm-roll-back-an-update"),
    ("how do I downgrade a package", "pkm-roll-back-an-update"),
    ("how can I revert an update", "pkm-roll-back-an-update"),
    ("how do I set up a vpn", "net-vpn"),
    ("how do I connect to a vpn", "net-vpn"),
    ("how do I use wireguard", "net-vpn"),
    ("how do I set up openvpn", "net-vpn"),
    ("how do I encrypt a usb stick", "disk-encrypt-a-usb-stick"),
    ("how do I encrypt a USB flash drive", "disk-encrypt-a-usb-stick"),
    ("how do I put a password on a usb stick", "disk-encrypt-a-usb-stick"),
    ("how do I encrypt an external hard drive", "disk-encrypt-a-usb-stick"),
    ("how do I change the volume", "desktop-volume"),
    ("how do I turn the volume down", "desktop-volume"),
    ("how do I turn up the volume", "desktop-volume"),
    ("how do I mute the sound", "desktop-volume"),
    ("how do I adjust the volume", "desktop-volume"),
    ("how do I lock the screen", "desktop-lock-the-screen"),
    ("how do I lock my computer", "desktop-lock-the-screen"),
    ("how do I lock my pc", "desktop-lock-the-screen"),
    ("how do I change the default browser", "desktop-default-browser"),
    ("how do I change the default web browser", "desktop-default-browser"),
    ("how do I make chrome the default browser", "desktop-default-browser"),
    ("how do I copy and paste in the terminal", "terminal-copy-and-paste"),
    ("how do I paste in the terminal", "terminal-copy-and-paste"),
    ("how do I copy text from the terminal", "terminal-copy-and-paste"),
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


@pytest.fixture(scope="module")
def both_floors():
    made = [_router(locked=locked) for locked in (False, True)]
    for router in made:
        router._howto = HowtoCorpus(data_dir=DATA)
    return made


@pytest.mark.parametrize("asked, entry, first", [
    ("are you open source", "igos-open-source", "InterGenOS is open source, and I, its assistant, am part of it: anyone may read the code"),
    ("how do I open port 22 in the firewall", "net-open-a-port", "Other computers can't open a new connection to this one until a rule lets them in."),
    ("how do I check if my disk is healthy", "disk-health", "A drive keeps a record of its own faults"),
    ("how do I roll back an update", "pkm-roll-back-an-update", "There is no command that undoes a whole update."),
    ("how do I go back to an older version of firefox", "pkm-roll-back-an-update", "There is no command that undoes a whole update."),
    ("how do I set up a vpn", "net-vpn", "A VPN sends this computer's traffic through another network"),
    ("how do I encrypt a usb stick", "disk-encrypt-a-usb-stick", "**This erases everything on the stick.**"),
    ("how do I turn the volume down", "desktop-volume", "Use the volume keys on the keyboard"),
    # Three real models said "Yes, the OS uses X11 by default", "compatible with a 32-bit PC" and "Disk encryption is standard".
    ("is this OS using X11 by default", "igos-desktop-session", "InterGenOS uses **GNOME 49** with **Wayland** by default."),
    ("is InterGenOS compatible with a 32 bit PC", "igos-processors", "This release is for PCs with an **x86-64-v2** or newer"),
    ("is disk encryption standard on this distro", "igos-fde-luks", "Full-disk encryption uses **LUKS**. It is your choice and not the default"),
    ("is there long term support for this distro", "igos-release-support", "InterGenOS supports only the latest release."),
    ("is the code of InterGenOS proprietary", "igos-open-source", "InterGenOS is open source"),
    ("can this computer hear me", "desktop-is-anything-listening", "Nothing that comes with InterGenOS waits for your voice"),
    ("can my laptop hear me", "desktop-is-anything-listening", "Nothing that comes with InterGenOS waits for your voice"),
    ("is something using my mic", "desktop-is-anything-listening", "Nothing that comes with InterGenOS waits for your voice"),
    ("how do I turn off my microphone", "desktop-mute-microphone", "Open **Settings → Sound**. Under **Input**"),
    ("why can nobody hear me on my video call", "hw-my-microphone-isn-t-working", "Open **Settings → Sound** and select your microphone"),
    ("how do I lock the screen", "desktop-lock-the-screen", "Press **Super+L**"),
    ("how do I change the default browser", "desktop-default-browser", "Open **Settings → Apps → Default Apps**"),
    ("how do I copy and paste in the terminal", "terminal-copy-and-paste", "Select the text with the mouse"),
])
def test_an_everyday_task_is_told_from_its_own_text_on_every_floor(both_floors, asked, entry, first):
    # What no text knew went to the model, which made the steps up.
    for router in both_floors:
        router.reset_conversation_state()
        result = router.route(asked)
        assert (result.source, result.text.startswith(first)) == ("explain", True), (asked, result.source, result.text[:200])
        assert not result.tool_calls


@pytest.mark.parametrize("asked, taught", [
    ("turn the volume down", "Use the volume keys on the keyboard"), ("mute the sound", "Use the volume keys on the keyboard"),
    ("lock the screen", "Press **Super+L**"), ("lock my computer", "Press **Super+L**"),
    ("make firefox my default browser", "Open **Settings → Apps → Default Apps**"),
])
def test_a_request_the_tools_carry_out_keeps_its_act(both_floors, asked, taught):
    # With tools the model proposes the command and the person approves it: the
    # text would take that away. Where nothing acts, the act card teaches it.
    with_tools, without = both_floors
    with_tools.reset_conversation_state()
    with pytest.raises(AssertionError, match="unexpected model call"):
        with_tools.route(asked)
    without.reset_conversation_state()
    result = without.route(asked)
    assert result.source == "act_card" and taught in result.text, (asked, result.source, result.text[:300])


@pytest.mark.parametrize("asked, first", [
    ("how do I make the screen brighter", "Use the brightness slider"), ("make the screen brighter", "Use the brightness slider"),
    ("turn up the brightness", "Use the brightness slider"), ("the screen is too dark", "Use the brightness slider"),
    ("how do I close a program", "Try to close the frozen app's window first"),
    ("the text on my screen is too small", "Open GNOME Settings → Displays"), ("how do I increase the font size", "Open GNOME Settings → Displays"),
    ("does this support nvidia", "The NVIDIA driver is an optional package"), ("does InterGenOS support nvidia", "The NVIDIA driver is an optional package"),
    ("does my nvidia card work here", "The NVIDIA driver is an optional package"),
])
def test_a_text_that_stood_and_was_not_reached_is_reached(both_floors, asked, first):
    # No package of this system sets the brightness by a command, so the text takes no act away; "nvidia" was offered a search for its share.
    for router in both_floors:
        router.reset_conversation_state()
        result = router.route(asked)
        assert (result.source, result.text.startswith(first)) == ("explain", True), (asked, result.source, result.text[:200])


@pytest.mark.parametrize("asked", ["close firefox", "make the text bigger", "increase the font size"])
def test_these_requests_keep_their_act_where_there_are_tools(both_floors, asked):
    with_tools, _without = both_floors
    with_tools.reset_conversation_state()
    with pytest.raises(AssertionError, match="unexpected model call"):
        with_tools.route(asked)


@pytest.mark.parametrize("asked", ["whats nvidia trading at", "how is nvidia doing today", "what is the nvidia stock price"])
def test_the_share_of_the_maker_is_still_offered_a_search(both_floors, asked):
    for router in both_floors:
        router.reset_conversation_state()
        assert router.route(asked).source == "current_data_offer", asked


def _said(entry):
    (text,) = [e.answer for e in HowtoCorpus(data_dir=DATA)._entries if e.id == entry]
    return text


@pytest.mark.parametrize("asked", ["go for it", "my sound doesn't work", "how do I close this file", "how do I mute my microphone",
                                    "how do I encrypt a file", "how do I lock a file", "how do I change the default email app"])
def test_a_word_of_its_questions_alone_draws_no_text_of_these(both_floors, asked):
    # Without the vectors a question is matched by its words: "go for it" had one, and it stood in a question on going back.
    for router in both_floors:
        _prior, _records, _notes, answer = router._explain_reading(asked)
        assert answer is None or answer[1].id not in {
            "igos-open-source", "net-open-a-port", "net-vpn", "disk-health", "disk-encrypt-a-usb-stick", "pkm-roll-back-an-update",
            "desktop-volume", "desktop-lock-the-screen", "desktop-default-browser", "terminal-copy-and-paste"}, answer


@pytest.mark.parametrize("asked", [
    "how do I open an encrypted usb stick", "how do I change the password of my usb stick", "how do I see the partitions of my usb stick?",
    "how do I check a usb stick for errors", "how do I see what is on my usb stick", "how do I partition a usb stick",
    "how do I unlock my encrypted usb stick", "how do I read an encrypted external drive", "how do I repair a usb stick"])
def test_a_text_whose_steps_erase_is_told_to_nobody_who_asked_for_something_else(both_floors, asked):
    # "open", "check" and "partition" stand in its steps, and whoever wants to open a stick would have been told to format it.
    for router in both_floors:
        _prior, _records, _notes, answer = router._explain_reading(asked)
        assert answer is None or answer[1].id != "disk-encrypt-a-usb-stick", answer


@pytest.mark.parametrize("asked", ["how do I format a usb stick", "how do I erase a usb stick", "how do I encrypt an sd card",
                                    "how do I encrypt an external hard drive", "how do I encrypt an external drive"])
def test_whoever_asks_to_format_or_encrypt_one_still_gets_it(both_floors, asked):
    for router in both_floors:
        _prior, _records, _notes, answer = router._explain_reading(asked)
        assert answer is not None and answer[1].id == "disk-encrypt-a-usb-stick", answer


@pytest.mark.parametrize("asked", ["what desktop is this", "which desktop is this", "what desktop am I using"])
def test_a_question_of_one_word_is_not_covered_by_a_trigger_that_ends_in_it(both_floors, asked):
    # Where only words are compared, "... the font size of the desktop" held the whole of it, and the question on the desktop's name got the text on bigger letters.
    for router in both_floors:
        _prior, _records, _notes, answer = router._explain_reading(asked)
        assert answer is None, answer


def test_what_a_step_costs_or_cannot_do_stands_before_the_step():
    stick = _said("disk-encrypt-a-usb-stick")
    assert stick.startswith("**This erases everything on the stick.**") and stick.index("erases") < stick.index("**Disks**")
    vpn = _said("net-vpn")
    assert vpn.index("sudo pkm install NetworkManager-openvpn") < vpn.index("Then import the file the same way")
    # NetworkManager takes the interface's name from the file's, and refuses one it can't have.
    assert vpn.index("at most 15 characters before `.conf` and no space") < vpn.index("nmcli connection import type wireguard file")
    back = _said("pkm-roll-back-an-update")
    assert back.index("no command that undoes a whole update") < back.index("--allow-downgrade")
    # pkm's own check knows the newest build alone, so an older copy needs the word that passes it by.
    assert "--allow-downgrade --archive-trust loose <name>" in back
    disk = _said("disk-health")
    assert "is no promise" in disk and "SATA" in disk   # the Disks app reads no NVMe drive


def test_the_rule_for_a_port_is_the_one_the_firewall_page_gives():
    port, page = _said("net-open-a-port"), _said("net-firewall")
    rule = port[port.index("table inet filter"):port.index("```", port.index("table inet filter"))]
    assert "tcp dport 8080 accept" in rule and rule in page
    for step in ("sudo nft -c -f /etc/nftables.conf", "sudo systemctl reload nftables.service"):
        assert step in port and step in page
    # Port 22 has a switch of its own, which starts the server as well.
    assert "**Enable SSH Server**" in port and "**Enable Services**" in port


def test_the_text_on_port_22_says_which_login_the_server_takes():
    # The packaged settings take a password, and the switch turns passwords off only where the account has a key. A text
    # that says "a key, not a password" leaves a weak one open to everybody who reaches the port.
    tree = DATA.parents[2]
    helper = (tree / "assets/intergen-welcome/intergen-welcome-privhelper").read_text(encoding="utf-8")
    switch = helper[helper.index("    enable-ssh)"):helper.index("    disable-ssh)")]
    settings = "".join(f.read_text(encoding="utf-8")
                       for f in sorted((tree / "packages/core/openssh/files/etc/ssh/sshd_config.d").glob("*.conf")))
    assert "PermitRootLogin no" in settings and "PasswordAuthentication" not in re.sub(r"(?m)^#.*$", "", settings)
    assert "&& has_usable_ssh_key; then" in switch and "ssh_keys_only_text" in switch
    port = _said("net-open-a-port")
    assert "has an SSH key when you turn it on, only keys log in" in port
    assert "If it has none, your password does, so have a strong one" in port


# Twelve texts for what people ask on an ordinary day: each asked in three ways and more, on both floors.
MORE = {
    "disp-how-do-i-set-up-dual-monitors": ("Connect the monitor and switch it on", (
        "how do I add a second monitor", "how do I connect a second monitor", "how do I use an external monitor",
        "how do I connect my laptop to a tv", "how do I mirror my screen", "add a second monitor")),
    "net-wifi-password": ("Open **Settings → Wi-Fi** and click the small QR code", (
        "what's my wifi password", "what is my wifi password", "how do I find my wifi password", "show me my wifi password",
        "how do I see the password of my wifi", "I forgot my wifi password", "how do I share my wifi password")),
    "svc-which-programs-start-by-themselves": ("Programs that start when you log in are listed in the **Tweaks** app", (
        "which programs start automatically", "how do I stop a program from starting at boot", "what starts at boot",
        "what programs run at startup", "how do I see startup programs", "how do I disable startup programs",
        "how do I stop discord from starting automatically")),
    "svc-how-do-i-make-a-program-start-automatically-when": ("Open the **Tweaks** app, go to **Startup Applications**", (
        "how do I make a program start automatically", "how do I add a program to startup", "how do I start a program at login")),
    "trbl-my-computer-is-running-really-slow": ("First see what takes the time", (
        "how do I speed up my computer", "how do I make my computer faster", "why is my computer so slow", "my computer is slow",
        "speed up my computer")),
    "user-what-does-chmod-777-mean": ("The three digits are for the file's owner, its group and everyone else", (
        "what does chmod 755 mean", "what does chmod 644 mean", "what do the numbers in chmod mean", "what does chmod 777 mean",
        "what is chmod 755", "what does chmod 700 do")),
    "igos-antivirus": ("There is no virus scanner on this system and none in its package index", (
        "scan for viruses", "do I need an antivirus", "how do I scan for viruses", "how do I check for viruses", "do I have a virus",
        "is there an antivirus for InterGenOS", "scan my computer for malware")),
    "media-play-a-dvd": ("Put the disc into the drive", (
        "how do I play a dvd", "how do I watch a dvd", "can I play dvds", "play a dvd")),
    "users-is-my-password-strong": ("A strong password is long: four words or more", (
        "is my password strong", "is my password strong enough", "how do I make a strong password", "what makes a password strong",
        "how do I check if my password is strong", "what is a good password", "how do I make a secure password")),
    "igos-assistant-open": ("Press **Super**, the key with the Windows logo on most keyboards, type **InterGen**", (
        "how do I open the assistant", "how do I open InterGen", "where in the desktop menus do I open the local assistant",
        "where do I find the assistant", "which icon do I click to talk to you", "how do I open you",
        "is there a keyboard shortcut to open the assistant", "how do I use the assistant from a terminal", "how do I enable InterGen")),
    "disk-how-do-i-free-up-disk-space": ("Empty the **Trash** in **Files** first", (
        "how do I free up disk space", "how do I free up disk space on a new install", "how do I free up disk space on my laptop",
        "what can I delete to get more room", "how do I get more disk space")),
    "desktop-open-a-program": ("Press **Super**, the key with the Windows logo on most keyboards, type the first letters", (
        "how do I open a program", "how do I start a program", "where are my programs", "where is the calculator")),
    "desktop-switch-windows": ("Hold **Alt** and press **Tab**", ("how do I switch between windows", "how do I show the desktop")),
    "desktop-window-size": ("The **X** at the top right of a window closes it", ("how do I close a window", "how do I maximize a window")),
    "desktop-side-by-side": ("Press **Super+Left**", ("how do I put two windows side by side", "how do I split the screen")),
    "desktop-dock": ("Press **Super+A** to see all your programs, right-click", ("how do I add a program to the dock", "how do I hide the dock")),
    "desktop-mouse-speed": ("Open **Settings → Mouse & Touchpad**. **Pointer Speed**", ("how do I make the mouse faster", "my mouse is too slow")),
    "desktop-touchpad": ("Open **Settings → Mouse & Touchpad** and choose **Touchpad**", ("how do I turn off the touchpad", "how do I turn on tap to click")),
    "desktop-language": ("Open **Settings → System → Region & Language**", ("how do I change the language", "how do I add a language")),
    "desktop-special-characters": ("Open **Characters** from your apps", ("how do I type an emoji", "how do I type special characters")),
    "desktop-print": ("Open it in its program and press **Ctrl+P**", ("how do I print a page", "how do I print a document")),
    "desktop-mute-microphone": ("Open **Settings → Sound**. Under **Input**", ("how do I mute the microphone", "how do I mute myself")),
    "files-open": ("Open **Files**, go to the folder and double-click it", (
        "how do I open a file", "how do I open a folder", "how do I open a pdf", "how do I open a word document")),
    "media-play-music-and-videos": ("Double-click the file in **Files**: songs and videos", ("how do I play music", "how do I watch a movie")),
    "net-wifi-connect": ("Open the menu at the top right of the screen, click the arrow beside **Wi-Fi**", (
        "how do I connect to wifi", "how do I connect to the internet")),
    "net-hidden-wifi": ("Open **Settings → Wi-Fi** and choose **Connect to Hidden Network…**", ("how do I connect to a hidden wifi",)),
    "net-internet-not-working": ("First see whether another device gets online", ("my internet isn't working", "websites don't open")),
    "hw-keyboard-or-mouse-not-working": ("If it is wireless, switch it off and on", ("my keyboard isn't working", "my mouse isn't working")),
    "disk-make-a-bootable-usb-stick": ("**This erases everything on the stick.**", (
        "how do I make a bootable usb stick", "how do I write an iso to a usb stick")),
    "media-how-do-i-change-my-wallpaper": ("Right-click the desktop and choose \"Change Background\"", (
        "how do I change my wallpaper", "how do I change the desktop background", "how do I set a picture as my background")),
    "switch-what-s-the-task-manager-on-linux": ("Use **System Monitor**", ("is there a task manager", "how do I open the task manager")),
    "pkm-where-s-the-app-store": ("InterGenOS has no graphical app store", ("is there an app store", "where can I download apps")),
    "igos-based-on": ("InterGenOS is based on **Linux From Scratch 13.0** and **Beyond Linux From Scratch 13.0**", (
        "what is InterGenOS based on", "what distro is InterGenOS based on", "is InterGenOS based on debian",
        "is InterGenOS based on ubuntu", "what is this system based on", "what is this distro based on",
        "what linux is this based on")),
    "igos-who-makes-it": ("InterGenOS is made by a small team led by a single developer, **InterGenJLU**", (
        "who makes InterGenOS", "who made InterGenOS", "who develops InterGenOS", "who created InterGenOS", "who is behind InterGenOS")),
    "igos-is-it-safe": ("Judge it by what is on after the installation", (
        "is InterGenOS safe", "is InterGenOS secure", "can I trust InterGenOS", "how safe is InterGenOS", "is InterGenOS safe to use")),
}


@pytest.mark.parametrize("asked, first", [(asked, first) for first, all_asked in MORE.values() for asked in all_asked])
def test_what_people_ask_on_an_ordinary_day_is_told_from_its_own_text_on_every_floor(both_floors, asked, first):
    # The models named a Task Manager and "pkm list start", sent for xrandr, which Wayland doesn't have, and told people to
    # switch off the assistant's own service; the three questions about InterGenOS itself got one text and none its answer.
    for router in both_floors:
        router.reset_conversation_state()
        result = router.route(asked)
        assert (result.source, result.text.startswith(first)) == ("explain", True), (asked, result.source, result.text[:200])
        assert not result.tool_calls


@pytest.mark.parametrize("asked, entry", [
    ("how do I change my wifi password", "net-wifi-password"), ("how do I set a password on my wifi", "net-wifi-password"),
    ("what's my password", "net-wifi-password"), ("how do I change my password", "net-wifi-password"),
    ("how do I turn off my second monitor", "disp-how-do-i-set-up-dual-monitors"),
    ("how do I monitor my cpu", "disp-how-do-i-set-up-dual-monitors"),
    ("how do I connect a second keyboard", "disp-how-do-i-set-up-dual-monitors"),
    ("how do I stop a program", "svc-which-programs-start-by-themselves"), ("which programs are running", "svc-which-programs-start-by-themselves"),
    ("which programs are installed", "svc-which-programs-start-by-themselves"),
    ("how do I make a program start automatically", "svc-which-programs-start-by-themselves"),
    ("how do I change the boot order", "svc-which-programs-start-by-themselves"),
    ("how do I speed up a video", "trbl-my-computer-is-running-really-slow"), ("how do I speed up my mouse", "trbl-my-computer-is-running-really-slow"),
    ("why is my internet so slow", "trbl-my-computer-is-running-really-slow"), ("my internet is slow", "trbl-my-computer-is-running-really-slow"),
    ("how do I stop a program from using the internet", "svc-which-programs-start-by-themselves"),
    ("how do I start a program", "svc-which-programs-start-by-themselves"), ("how do I start a program", "svc-how-do-i-make-a-program-start-automatically-when"),
    ("how do I see which wifi I am on", "net-wifi-password"), ("how do I change the resolution of my second monitor", "disp-how-do-i-set-up-dual-monitors"),
    ("what desktop is this", "disp-how-do-i-set-up-dual-monitors"), ("who made you", "igos-who-makes-it"), ("who built you", "igos-who-makes-it"),
    ("can I trust you", "igos-is-it-safe"),
    ("is that enough", "users-is-my-password-strong"), ("generate a strong password for me", "users-is-my-password-strong"),
    ("how do I close a window", "svc-how-do-i-kill-a-frozen-program"), ("how do I open a folder", "everyday-share-folder"),
    ("how do I change the language", "media-how-do-i-change-the-keyboard-layout"), ("how do I add a program to the dock", "pkm-install"),
    ("how do I add a keyboard", "hw-how-do-i-pair-a-bluetooth-mouse"), ("how do I add a keyboard", "media-how-do-i-set-a-custom-keyboard-shortcut"),
    ("how do I install a program", "desktop-open-a-program"), ("how do I stop a program from starting", "desktop-open-a-program"),
    ("how do I install windows", "desktop-window-size"), ("how do I add a printer", "desktop-print"), ("how do I test my microphone", "desktop-mute-microphone"),
    ("how do I open a zip file", "files-open"), ("how do I encrypt a usb stick", "disk-make-a-bootable-usb-stick"),
    ("how do I connect it to my laptop", "net-wifi-connect"), ("do I need sudo for this", "user-what-is-sudo"),
    ("how do I open the terminal", "igos-assistant-open"), ("how do I open the assistant's settings", "igos-assistant-open"),
    ("how do I update the assistant", "igos-assistant-open"), ("how do I turn off the assistant", "igos-assistant-open"),
    ("how do I open InterGenOS", "igos-assistant-open"), ("how do I get you to remember something", "igos-assistant-open"),
    ("how do I use the assistant to open a file", "igos-assistant-open"), ("how do I start a program", "igos-assistant-open"),
    ("forget the wifi password i told you before", "net-wifi-password"), ("how do I stop a service from starting at boot?", "svc-which-programs-start-by-themselves"),
    ("why should I use InterGenOS instead of ubuntu", "igos-based-on"),
    ("what does error 404 mean", "user-what-does-chmod-777-mean"), ("what does ls mean", "user-what-does-chmod-777-mean"),
    ("how do I scan a document", "igos-antivirus"), ("how do I use my scanner", "igos-antivirus"), ("how do I scan a qr code", "igos-antivirus"),
    ("do I need a firewall", "igos-antivirus"), ("do I need a swap file", "igos-antivirus"),
    ("how do I burn a dvd", "media-play-a-dvd"), ("how do I copy a dvd", "media-play-a-dvd"), ("how do I play a cd", "media-play-a-dvd"),
    ("how do I play music", "media-play-a-dvd"), ("how do I play a video", "media-play-a-dvd"),
    ("how do I change my password", "users-is-my-password-strong"), ("how do I store passwords", "users-is-my-password-strong"),
    ("is my wifi signal strong", "users-is-my-password-strong"), ("what is my password", "users-is-my-password-strong"),
    ("what is ubuntu based on", "igos-based-on"), ("what is gnome based on", "igos-based-on"), ("what are you based on", "igos-based-on"),
    ("who makes firefox", "igos-who-makes-it"), ("who made linux", "igos-who-makes-it"), ("who is logged in", "igos-who-makes-it"),
    ("who owns this file", "igos-who-makes-it"),
    ("is firefox safe", "igos-is-it-safe"), ("is it safe to update", "igos-is-it-safe"), ("is this website safe", "igos-is-it-safe"),
    ("is it safe to delete this file", "igos-is-it-safe"), ("is my system secure", "igos-is-it-safe"),
])
def test_what_only_sounds_like_one_of_these_does_not_get_its_text(both_floors, asked, entry):
    for router in both_floors:
        _prior, _records, _notes, answer = router._explain_reading(asked)
        assert answer is None or answer[0] != "entry" or answer[1].id != entry, answer


def test_what_these_texts_say_of_the_system_is_so():
    tree = DATA.parents[2]
    named = {p.name.lower() for p in (tree / "packages").glob("*/*")}
    assert len(named) > 1000   # the packages were read
    # no scanner is packaged: on the day one is, this text has to say so
    assert not named & {"clamav", "clamtk", "rkhunter", "chkrootkit", "maldet", "yara", "sophos"}
    assert "none in its package index" in _said("igos-antivirus")
    # the player opens a DVD by itself, and the library for an encrypted one is not packaged
    dvd = _said("media-play-a-dvd")
    assert "-Ddvdnav=enabled" in (tree / "packages/extra/mpv/build.sh").read_text(encoding="utf-8") and "mpv dvd://" in dvd
    assert "libdvdcss" not in named and "libdvdcss, is neither installed nor in the package index" in dvd
    for package in ("desktop/gnome-tweaks", "core/libpwquality", "desktop/power-profiles-daemon", "core/mokutil"):
        assert (tree / "packages" / package / "package.yml").is_file(), package


def test_a_service_kept_from_starting_is_told_how_a_service_is(both_floors):
    for router in both_floors:
        router.reset_conversation_state()
        assert "sudo systemctl disable <name>" in router.route("how do I stop the ssh service from starting at boot").text


def test_the_digits_of_chmod_are_explained_before_the_numbers_people_ask_for():
    text = _said("user-what-does-chmod-777-mean")
    for part in ("4 to read, 2 to write and 1 to run", "`755`", "`644`", "`700`", "`600`"):
        assert text.index(part) < text.index("`777`"), part
    assert text.index("1 to run") < text.index("`755`")


def test_no_text_sends_anybody_to_a_button_or_a_service_that_is_not_meant():
    everything = {e.id: e.answer for e in HowtoCorpus(data_dir=DATA)._entries}
    assert not [i for i, a in everything.items() if "Detect Displays" in a]   # Settings 49 has no such button
    starts = everything["svc-which-programs-start-by-themselves"]
    assert "intergen" not in starts.lower()
    assert starts.index("**Startup Applications**") < starts.index("systemctl") and "sudo systemctl enable <name>" in starts
    password = everything["users-is-my-password-strong"]
    assert "read -rsp" in password and "pwscore" in password   # typed there, hidden, and never here
    safe = everything["igos-is-it-safe"]
    assert "whoever knows your password can log in over the network" in safe   # with no key, SSH takes the password


OFF = "igos-assistant-off"
POWER = "desktop-power-off"


@pytest.mark.parametrize("asked, entry", [
    # the assistant itself, which was sent to the computer's power, to any package or to a user's account
    ("how do I turn you off", OFF), ("how do I uninstall you", OFF), ("how do I delete you", OFF),
    ("how do I disable InterGen", OFF), ("how do I get rid of the assistant", OFF), ("how can I stop the AI assistant", OFF),
    ("how do I stop the assistant from starting", OFF), ("turn yourself off", OFF), ("please shut yourself down", OFF),
    ("can I use this system without you", OFF), ("what happens if I remove you?", OFF), ("I don't want an AI assistant", OFF),
    ("how do I disable the intergen service", OFF), ("how do I restart you", OFF), ("stop the intergen service", OFF),
    # the whole computer, said as a request
    ("restart the computer", POWER), ("reboot my pc", POWER), ("restart", POWER), ("can you restart my laptop now?", POWER),
    ("turn the computer off please", POWER), ("shut down", POWER), ("reboot", POWER),
])
def test_what_a_turn_names_outright_has_its_own_text(both_floors, asked, entry):
    # The words are read before any likeness, and on every floor before a tool is
    # reached for: with tools the model called "sudo reboot" for "restart the computer".
    corpus = HowtoCorpus(data_dir=DATA)
    (text,) = [e.answer for e in corpus._entries if e.id == entry]
    for strong in (False, True):
        found, score = corpus.retrieve(asked, strong=strong)
        assert found is not None and (found.id, score) == (entry, 1.0), asked
    for router in both_floors:
        router.reset_conversation_state()
        result = router.route(asked)
        assert (result.source, result.text.startswith(text[:60])) == ("explain", True), (asked, result.source, result.text[:200])
        assert not result.tool_calls


@pytest.mark.parametrize("asked", [
    "how do I stop you from searching the web", "how do I delete the assistant's logs", "did someone disable you",
    "is there a way to turn off the assistant's voice", "how do I uninstall InterGenOS",
    "how do I turn off the screen", "turn it off", "how do I uninstall steam", "remove the user bob",
    "restart it", "restart the network", "restart the one that's stopped", "how do I restart a service",
    "turn yourself off and tell me the time",
    "do I need to restart the computer?", "restart my computer's bluetooth", "why did my computer restart",
])
def test_a_turn_on_something_beside_them_is_not_taken(asked):
    from intergen.howto import named_outright
    assert named_outright(asked) == "", asked


@pytest.mark.parametrize("asked", ["how do I turn that off", "how do I turn it off", "how do I stop it", "turn it off"])
def test_a_question_that_only_points_gets_neither_text(asked, monkeypatch):
    corpus = HowtoCorpus(data_dir=DATA)
    from intergen.howto import NAMED_ONLY
    assert OFF in NAMED_ONLY and NAMED_ONLY.isdisjoint(corpus._entries[owner].id for owner in corpus._trigger_owner)
    # The nearest text by likeness is the computer's power, as it is with the shipped vectors.
    (power,) = [entry for entry in corpus._entries if entry.id == POWER]
    monkeypatch.setattr(corpus, "_retrieve_keyword", lambda *_a, **_k: (power, 1.0))
    assert corpus.retrieve(asked)[0] is None
    assert corpus.retrieve("how do I turn this computer off at night")[0] is power


TIMER = "igos-timer"
CALENDAR = "igos-calendar-entry"


@pytest.mark.parametrize("asked, entry", [
    ("remind me to call mom at 5", TIMER), ("set a timer for 10 minutes", TIMER), ("start a 5 minute timer", TIMER),
    ("can you remind me to take my pills at 8", TIMER), ("set an alarm for 6.30", TIMER), ("wake me up at 7", TIMER),
    ("create a reminder to water the plants", TIMER), ("set a reminder for tomorrow morning", TIMER), ("can you set timers?", TIMER),
    ("remind me about the milk and the eggs", TIMER),
    ("add a meeting to my calendar for friday at 3", CALENDAR), ("put dentist on my calendar for monday", CALENDAR),
    ("schedule an appointment with the bank", CALENDAR),
])
def test_what_an_app_does_is_told_as_not_done_with_the_app_that_does_it(both_floors, asked, entry):
    app = {TIMER: "**Clocks** app on this machine", CALENDAR: "**Calendar** app on this machine"}[entry]
    for router in both_floors:
        router.reset_conversation_state()
        result = router.route(asked)
        assert result.source == "explain" and result.text.startswith("I can't ") and app in result.text, (asked, result.source, result.text[:200])
        assert ("so none is set" in result.text) != ("so nothing is added" in result.text) and not result.tool_calls


def test_the_app_is_named_only_where_it_is_installed():
    from types import SimpleNamespace
    for asked, package in (("remind me to call mom at 5", "gnome-clocks"), ("schedule a meeting", "gnome-calendar")):
        bare = HowtoCorpus(data_dir=DATA, reference=SimpleNamespace(is_installed=lambda _name: False))
        found, score = bare.retrieve(asked)
        assert score == 1.0 and found.answer.startswith("I can't ") and "on this machine does it" not in found.answer
        assert "isn't installed here" in found.answer and f'say "install {package}"' in found.answer


@pytest.mark.parametrize("asked", [
    "remind me what my dog is called", "remind me how to mount a disk", "remind me to buy milk and tell me the time in yarlbury",
    "look at the fan speed and remind me to buy milk for the party", "set up a timer that runs my backup every night",
    "start the backup timer", "enable the fstrim timer", "how do I write a systemd timer", "set a timer to run the backup at 3",
    "what is the name of the daily timer that checks for upgrades", "set the time", "what's on my calendar", "schedule a reboot for tonight",
    "help me find the instruction sheet for the home alarm system", "what does wake me up mean",
])
def test_a_timer_of_the_system_and_a_question_are_none_of_these(asked):
    from intergen.howto import named_outright
    assert named_outright(asked) == "", asked


@pytest.mark.parametrize("asked", [
    # A file, a folder or a note that has one of them in its name or its content.
    "create a file called meeting.txt", "make a folder for meeting notes", "create a meeting notes file in my documents",
    "add the meeting notes to todo.txt", "make a file named appointment.md with the text hello", "make a meeting agenda for monday",
    "save the file in my calendar folder", "make a meeting template", "write a meeting summary", "add a line about the meeting to my notes",
    "put the notes in my calendar", "make a table for the appointment", "add a reminder to todo.txt", "add a reminder to my notes",
    "add a reminder to the readme file", "create a note called reminder", "make a list of meetings", "add a calendar event to ~/plans.md",
    # Code, and what a program of the desktop shows.
    "create a timer in python", "make a countdown in javascript", "add an alarm to waybar", "set up an alarm for low battery",
    "create a timer unit", "make a stopwatch app", "create a countdown page in html", "create a reminder script", "add a reminder to waybar",
    "create a timer called backup", "set a timer for the backup", "set an alarm for a high cpu temperature", "make a calendar event parser",
    "add a timer to my script", "set up a timer for shutdown", "make an alarm sound",
    # A question.
    "remind me the command for listing files", "remind me the password", "remind me again how to list files", "remind me in one word what a kernel is",
    "remind me in python how to open a file", "remind me on linux where the logs are", "remind me of the command", "remind me at what time it starts",
    "hey, tell me the time and set a timer for 5 minutes",
    "wake me up when the build is done", "make my appointment earlier", "set up the meeting room",
])
def test_the_timer_or_the_meeting_must_be_the_thing_asked_for(asked):
    from intergen.howto import named_outright
    assert named_outright(asked) == "", asked


@pytest.mark.parametrize("asked", [
    "can you write a script to stop the assistant", "can you make a file that says how to uninstall the assistant",
    "I want a line in my notes on how to disable the assistant",
])
def test_a_file_or_code_about_the_assistant_is_asked_for_itself(asked):
    from intergen.howto import named_outright
    assert named_outright(asked) == "", asked


@pytest.mark.parametrize("asked, entry", [
    ("set a timer", TIMER), ("set an alarm", TIMER), ("start a timer for 1 hour and 30 minutes", TIMER), ("set a 10 minute timer for the pasta", TIMER),
    ("set a timer for 10 minutes for the pasta please", TIMER), ("start a countdown of 30 seconds", TIMER), ("set an alarm for 7", TIMER),
    ("set an alarm for 7am tomorrow", TIMER), ("set an alarm at 6:30 to wake me up", TIMER), ("set a 7 am alarm", TIMER),
    ("set an alarm for every weekday at 6.45", TIMER), ("set an alarm for half past six", TIMER), ("set an alarm for 9 a.m.", TIMER),
    ("wake me up tomorrow at 6", TIMER), ("wake me in 20 minutes", TIMER), ("wake me up", TIMER), ("remind me tomorrow", TIMER),
    ("remind me in 20 minutes to check the oven", TIMER), ("remind me on friday about the rent", TIMER), ("remind me at noon", TIMER),
    ("remind me that the car is in the shop", TIMER), ("remind me again in an hour", TIMER), ("remind me to back up my files", TIMER),
    ("hey, set a timer for five minutes", TIMER), ("please remind me later today to call the bank", TIMER),
    ("remind me every day at 9 to take my pills", TIMER), ("set a reminder for the dentist", TIMER), ("add a reminder to buy milk", TIMER),
    ("give me a reminder in 5 minutes", TIMER), ("set a reminder for tomorrow at 9 to call the bank", TIMER), ("make a reminder about the milk", TIMER),
    ("schedule a meeting", CALENDAR), ("schedule a meeting with Bob on friday at 3", CALENDAR), ("set up a meeting for tomorrow at 10", CALENDAR),
    ("make a doctor's appointment for tuesday", CALENDAR), ("book an appointment for a haircut", CALENDAR),
    ("add lunch with anna to my calendar for monday at noon", CALENDAR), ("schedule a meeting called standup every monday", CALENDAR),
    ("create a calendar event for my birthday", CALENDAR), ("add a meeting to my calendar", CALENDAR), ("put it on my calendar", CALENDAR),
    ("schedule a team meeting to discuss the budget", CALENDAR), ("make an appointment with the dentist for the 5th of may", CALENDAR),
])
def test_an_everyday_way_to_ask_for_one_is_read(asked, entry):
    from intergen.howto import named_outright
    assert named_outright(asked) == entry, asked


def test_the_text_on_the_assistant_gives_the_steps_that_hold():
    (text,) = [e.answer for e in HowtoCorpus(data_dir=DATA)._entries if e.id == OFF]
    # The unit is enabled for every account, so a "disable" in one does not hold; a mask does.
    assert "`systemctl --user mask --now intergen.service`" in text and "disable" not in text
    # The switch's own package needs the assistant's: pkm refuses to remove the one without the other.
    assert "`sudo pkm remove intergen intergen-toggle`" in text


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
