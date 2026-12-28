# SPDX-License-Identifier: GPL-3.0-or-later
"""A new user's questions should reach the right guide and leave other subjects alone."""
from pathlib import Path

import pytest

from intergen.howto import HowtoCorpus


@pytest.fixture(scope="module")
def corpus():
    return HowtoCorpus(data_dir=Path(__file__).resolve().parents[1] / "data/howto", embedder=None)


def _entry(corpus, question):
    entry, _ = corpus.retrieve(question)
    return entry.id if entry else None


def _check(corpus, key, expected, questions, others):
    entries = {item.id: item for item in corpus._entries}
    assert key in entries
    entry = entries[key]
    for word in expected:
        assert word.casefold() in entry.answer.casefold(), (key, word)
    for text in questions:
        assert text.casefold() not in {t.casefold() for t in entry.triggers}
    missed = [(q, _entry(corpus, q)) for q in questions if _entry(corpus, q) != key]
    taken = [q for q in others if _entry(corpus, q) == key]
    assert not (missed or taken), (key, missed, taken)


ACCOUNTS_OTHERS = (
    "reset my wireless password",
    "which password did i use last time",
    "are there any security updates",
    "is ssh running right now",
    "how do i change the login screen picture",
    "i want to remove a local user",
    "please generate a strong password for me",
    "delete my email account",
    "tell me the root of 81",
    "what is a standard keyboard layout",
)


@pytest.mark.parametrize("key, expected, questions", [
    ("users-groups-password", ("passwd", "Settings",), (
        "how do I change my own account password",
        "how can I reset my own login password",
        "how do I change my password here",
    )),
    ("user-how-do-i-change-the-root-password", ("sudo passwd root", "SSH",), (
        "how can I change the root password",
        "how do I reset the root password here",
        "how do I set the root password on this computer",
    )),
    ("users-admin-account", ("Administrator", "wheel",), (
        "what's the difference between a standard user and an administrator",
        "what does an administrator account mean",
        "how is an admin user different from a regular user",
    )),
    ("user-what-is-sudo", ("sudo", "password",), (
        "what does sudo mean when installing software",
        "what is sudo for when I install an app",
        "what is sudo on this computer",
    )),
    ("users-password-manager", ("Firefox", "password",), (
        "does Firefox save my passwords",
        "does my web browser save passwords",
        "where are passwords saved in Firefox",
    )),
    ("terminal-sudo-no-update", ("sudo --no-update", "cached",), (
        "what does the --no-update option do in sudo",
        "what does sudo --no-update mean",
        "what is the sudo no-update option",
    )),
])
def test_accounts_guidance(corpus, key, expected, questions):
    _check(corpus, key, expected, questions, ACCOUNTS_OTHERS)


def test_account_password_cannot_become_a_root_password(corpus):
    for who in ("my own account", "my login", "my personal account"):
        assert _entry(corpus, "reset the password on " + who) != "user-how-do-i-change-the-root-password"
    assert _entry(corpus, "how do I change my password") == "users-groups-password"
    assert _entry(corpus, "how do I change the root password") == "user-how-do-i-change-the-root-password"


PACKAGES_OTHERS = (
    "open the firefox browser",
    "is gimp installed",
    "uninstall firefox for me",
    "can i install a new font in my profile",
    "is my account a member of wheel",
    "will my old photos be deleted",
    "how do i clear my browser cache",
    "how do i list my folders",
    "how do i turn off the automatic update check",
    "i need to recover a file from the trash",
)


@pytest.mark.parametrize("key, expected, questions", [
    ("pkm-search", ("pkm search", "pkm info",), (
        "how can I search for an app by what it does",
        "how do I search for a PDF editor to install",
        "how do I find the package name for an app",
    )),
    ("pkm-info-list", ("pkm list", "pkm files", "pkm info",), (
        "what does pkm list do",
        "what is the pkm list command for",
        "how can I list installed packages",
    )),
    ("pkm-install", ("sudo pkm install", "helper packages",), (
        "how can I install an application with pkm",
        "how do I install a package with pkm",
        "what's the command to install a package here",
    )),
    ("pkm-why-administrator-rights", ("sudo", "administrator",), (
        "can I install an app without sudo",
        "how can I install htop without using sudo",
        "why is sudo needed to install a package",
    )),
    ("pkm-where-s-the-app-store", ("pkm", "app store",), (
        "where do I get new apps",
        "is there an app store on this computer",
        "where can I download more apps",
    )),
    ("pkm-install-firefox", ("Firefox", "sudo pkm install firefox",), (
        "how do I install the Firefox browser on this machine",
        "how do I get Firefox installed here",
        "how can I install Firefox on this thing",
    )),
    ("pkm-refresh-index", ("sudo pkm sync", "sudo pkm upgrade",), (
        "should I sync the package index before installing",
        "do I need to refresh my package list before installing software",
        "what's the difference between updating a program and refreshing the list",
    )),
    ("pkm-waiting-updates", ("sudo pkm sync", "sudo pkm upgrade --all",), (
        "how do I put on the updates that are waiting",
        "how can I apply pending updates here",
        "how do I see and apply pending software updates",
    )),
    ("pkm-cache-keep", ("sudo pkm cache clean --keep 2", "modification",), (
        "how do I clear the pkm cache but keep two copies",
        "how can I clean the package cache and keep two versions",
        "how do I keep the last two packages in the cache",
    )),
    ("pkm-package-size", ("pkm info", "uncompressed_size",), (
        "how much disk space do my installed programs take up",
        "how can I check the size of an installed package",
        "how do I see how much room my packages use",
    )),
    ("pkm-update-then-clean", ("sudo pkm sync && sudo pkm upgrade --all && sudo pkm cache clean",), (
        "how can I upgrade packages and clean the cache afterwards",
        "how do I update the system and clean the package cache",
        "what one-liner updates all my packages and cleans the cache",
    )),
    ("pkm-removal-options", ("sudo pkm remove", "pkm autoremove --dry-run",), (
        "what pkm commands should I avoid when removing programs",
        "which pkm command should I use to avoid removing other packages",
        "how do I avoid uninstalling too much with pkm",
    )),
])
def test_packages_guidance(corpus, key, expected, questions):
    _check(corpus, key, expected, questions, PACKAGES_OTHERS)


MAIL_OTHERS = (
    "send an email to my brother",
    "help me write a reply to the mail i got",
    "can you look at my inbox",
    "what is a proxy server",
    "how do i reset a local user password",
    "how do i change my internet provider",
    "how do i set up my printer",
    "can you set up my calendar",
    "open thunderbird",
    "how do i archive old messages",
)


@pytest.mark.parametrize("key, expected, questions", [
    ("everyday-set-up-email", ("Thunderbird", "Configure manually", "IMAP", "SMTP",), (
        "how do I enter my email provider manually in Thunderbird",
        "what if Thunderbird can't detect my mail provider automatically",
        "how can I set up my email account manually",
    )),
    ("everyday-mail-servers", ("IMAP", "POP3", "SMTP", "outgoing",), (
        "what is the incoming mail server for Thunderbird",
        "do I use SMTP to send or receive mail",
        "what is IMAP used for in my email settings",
    )),
])
def test_mail_guidance(corpus, key, expected, questions):
    _check(corpus, key, expected, questions, MAIL_OTHERS)


DESKTOP_OTHERS = (
    "open my downloads folder",
    "switch the keyboard to french",
    "turn the display off now",
    "show me my login name",
    "how do i sign a pdf document",
    "how do i close a frozen game",
    "what is a tab in a terminal",
    "how do i import bookmarks from chrome",
    "change the desktop accent colour",
    "what happens if i delete an account",
)


@pytest.mark.parametrize("key, expected, questions", [
    ("everyday-reopen-tab", ("History", "Recently Closed Tabs",), (
        "how do I get a closed browser tab back",
        "how do I reopen the tab I just closed",
        "where are my recently closed tabs in Firefox",
    )),
    ("desktop-switch-users", ("Switch User",), (
        "how can I switch accounts without logging out",
        "how do I swap between users without signing out",
        "how do I change users without closing my apps",
    )),
    ("desktop-compose-accents", ("Compose Key", "é",), (
        "how can I type French accents with my keyboard",
        "how do I type accents with the compose key",
        "how can I type an e with an acute accent",
    )),
    ("switch-steam-proton", ("Steam", "Proton",), (
        "how do I play Windows games using Steam",
        "what is Steam Proton for",
        "how can I run Windows games on this computer",
    )),
])
def test_desktop_guidance(corpus, key, expected, questions):
    _check(corpus, key, expected, questions, DESKTOP_OTHERS)


ORIENTATION_OTHERS = (
    "do you have access to my email",
    "what files are in my documents",
    "can you help me write a poem",
    "how do i connect my laptop to a monitor",
    "does my computer need a restart",
    "turn off secure boot",
    "what is the difference between a folder and a file",
    "what is the weather in montreal",
    "why is firefox slow",
    "show me my network connections",
)


@pytest.mark.parametrize("key, expected, questions", [
    ("igos-forge-install", ("Forge", "installer",), (
        "what is Forge used for here",
        "what's the Forge installer for",
        "what is Forge on this computer",
    )),
    ("igos-welcomer-purpose", ("Welcomer", "intergen-welcome --force",), (
        "what's the Welcomer for",
        "how can I get the welcome screen back",
        "what is the InterGenOS welcome app for",
    )),
    ("igos-chronicle-purpose", ("Chronicle", "chronicle status", "external",), (
        "what kinds of files can Chronicle bring back",
        "what can Chronicle recover from a backup",
        "what is Chronicle for on this computer",
    )),
    ("igos-help-getting-started", ("Settings", "InterGenOS Welcomer", "approval",), (
        "what can you help me set up on my first day",
        "what can I ask you after installation",
        "what should I set up on my first day with this system",
    )),
    ("svc-remote-login-setup", ("Welcomer", "SSH", "root",), (
        "how do I enable remote login on this computer",
        "how can I turn on the SSH server for remote login",
        "how do I enable remote access from my laptop",
    )),
    ("igos-firewall-purpose", ("firewall", "incoming",), (
        "what is a firewall for at home",
        "why do I need the firewall at home",
        "what should I allow through my firewall",
    )),
])
def test_orientation_guidance(corpus, key, expected, questions):
    _check(corpus, key, expected, questions, ORIENTATION_OTHERS)


def test_a_reset_without_an_account_cannot_choose_a_login(corpus):
    for question in ("how do I reset a password", "reset my wireless password"):
        assert _entry(corpus, question) not in (
            "users-groups-password", "user-how-do-i-change-the-root-password")


def test_firewall_state_is_not_an_explanation_of_its_purpose(corpus):
    assert _entry(corpus, "is the firewall protecting me now") != "igos-firewall-purpose"


@pytest.mark.parametrize("key, words", [
    ("desktop-alert-sound", "Text tab"),
    ("desktop-dock", "Pin to Dock"),
    ("desktop-open-a-program", "Pin to Dock"),
    ("desktop-special-characters", "Ctrl+;"),
    ("desktop-switch-windows", "press the same keys again"),
    ("desktop-touchpad", "Tab and Space"),
    ("everyday-import-bookmarks", "when the source browser provides them"),
    ("everyday-sign-a-pdf", "Download"),
    ("igos-assistant-mail", ".eml"),
])
def test_instructions_name_the_available_controls(corpus, key, words):
    text = next(item.answer for item in corpus._entries if item.id == key)
    assert words in text
    if key == "igos-assistant-mail":
        assert "cannot send mail" in text and "its path" in text
