"""Whether a program can be had here ("is vlc available", "can I get spotify on
this") is told by pkm's record, also where neither the record nor the index
knows it: a model that had read nothing said that one was installed."""

from __future__ import annotations

import pytest

from intergen import package_questions
from intergen.class_routes import packages
from intergen.tests.test_the_packages_and_the_persons_account_are_told_in_words import _Record, _tell

NEITHER = ("pkm has no installed package named {!r} on record, and the package index this machine last synced lists no package of "
           "that name.")
OFFERED = ("steam 1.0-2 is available from the package index this machine last synced, and it is not installed here. "
           "`sudo pkm install steam` installs it.")


@pytest.mark.parametrize("typed", [
    "is vlc available", "Is VLC available?", "is vlc available here", "is vlc available on this computer", "is vlc available on intergenos",
    "is vlc available for linux", "is the vlc app available on here", "is vlc available in pkm", "can i get vlc", "can i get vlc here",
    "can i get vlc on this machine?", "can i have vlc on this computer", "can i use vlc here", "can i run vlc on this", "can i install vlc",
    "do you have vlc", "do i have vlc", "is there vlc for intergenos", "is there a version of vlc for this", "does intergenos have vlc",
    "does this have vlc", "does intergenos come with vlc", "is vlc media player available", "hey, can i get vlc on this laptop please",
])
def test_a_program_that_is_not_here_is_told_as_that_with_what_does_the_same(typed):
    told = _tell(packages, typed)
    assert told.startswith(NEITHER.format("vlc"))
    assert "is installed" not in told and "yes" not in told.lower().split()


def test_what_does_the_same_is_named_from_the_index():
    told = _tell(packages, "is photoshop available")
    assert told == (NEITHER.format("photoshop") + " For the same use, one package fits “photo editor”, by its name and description:\n"
                    "- gimp 1.0-2, installed: GNU Image Manipulation Program — advanced image editor")
    assert "transmission" in _tell(packages, "can i get utorrent here")


@pytest.mark.parametrize("typed, name", [
    ("is quicksilver available", "quicksilver"), ("is quicksilver available for intergenos", "quicksilver"),
    ("can i get quicksilver here", "quicksilver"), ("can i install quicksilver on this computer", "quicksilver"),
    ("is the quicksilver app available on here", "quicksilver"), ("is minecraft available", "minecraft"), ("can i get minecraft", "minecraft"),
])
def test_a_program_nobody_here_knows_is_told_as_not_on_record_and_how_to_look(typed, name):
    assert _tell(packages, typed) == NEITHER.format(name) + " `pkm search WORD` looks for a program by its name and by what it does."


@pytest.mark.parametrize("typed", [
    "is steam available on here", "can i get steam on here", "can i use steam here", "can i run steam on this", "does intergenos have steam",
    "is there steam for linux", "can i have steam on this laptop",
])
def test_a_program_the_index_offers_is_told_with_how_to_have_it(typed):
    assert _tell(packages, typed) == OFFERED


@pytest.mark.parametrize("typed", ["is firefox available on here", "is mozilla firefox available", "can i use firefox here",
                                   "does this have firefox"])
def test_a_program_that_is_installed_is_told_with_its_version(typed):
    assert _tell(packages, typed) == "firefox 140.9-2 is installed on this machine."


@pytest.mark.parametrize("typed", ["is vlc available", "can i get microsoft office here", "is quicksilver available"])
def test_an_index_that_was_never_synced_is_told_as_unread(typed):
    told = _tell(packages, typed, unread="index")
    assert "Whether the package index offers it is not known" in told and "lists no package" not in told and "For the same use" not in told


@pytest.mark.parametrize("typed", ["is a pdf viewer available", "can i get a pdf viewer here", "are there any pdf viewers available",
                                   "can i get a pdf viewer on this computer", "is any pdf viewer available on intergenos"])
def test_a_kind_of_program_is_answered_by_those_that_fit(typed):
    assert "- mupdf 1.0-2, installed: Lightweight PDF and XPS viewer" in _tell(packages, typed)


@pytest.mark.parametrize("typed", [
    # What the record's own reader answers is left to it, where the ladder has it.
    "is steam available", "can i get steam", "do i have firefox", "is firefox available on this computer",
    # How a package that is offered is installed is the manual's.
    "can i install steam", "can i download steam", "could i install steam on this computer",
    # A thing of the machine, of the world, or of a person: no program's name.
    "is wifi available", "is bluetooth available", "is the internet available", "can i get wifi here", "can i get internet here",
    "is my phone available", "can i use my phone here", "can i use headphones here", "is the printer available", "is the camera available",
    "is sound available", "is help available", "can i get help here", "can i get support here", "is anyone available", "is an update available",
    "is something available", "can i get started here", "can i get games here", "is memory available", "is space available", "is it available",
    "can i get a coffee here", "is a doctor available", "do you have a minute", "do i have time", "do you have kids", "do i have mail",
    "is there hope", "is there life on mars", "does this have a fan", "does this laptop have thunderbolt", "does intergenos have telemetry",
    # Whether harm is here is no question of a package.
    "can i get a virus here", "can i get viruses on this computer", "can i get malware here", "can i get hacked here", "do i have spyware",
    "is update available", "is firewall available", "is vpn available", "is hibernation available", "can i get updates here",
    "do i have a virus", "is spyware available", "is there malware on this", "is there a virus on this computer",
    # More is asked than whether it can be had.
    "is vlc available and safe", "is vlc available for my phone", "can i get vlc here without sudo", "is vlc available in germany",
    "can i get vlc to play dvds", "is vlc better than mpv", "can you get vlc", "get vlc", "install vlc", "is windows available",
])
def test_what_asks_for_no_program_or_for_more_goes_on(typed):
    assert _tell(packages, typed) is None


@pytest.mark.parametrize("typed", ["can I use sudo?", "can i use sudo here", "can i run sudo", "can i get root here", "can i have admin here",
                                   "do i have a screen", "is there a screen", "does this laptop have a screen"])
def test_a_right_or_a_thing_that_shares_a_packages_name_is_not_told_as_one(monkeypatch, typed):
    """pkm knows a package sudo and one called screen."""
    row = {"name": "", "version": "1.0", "release": 1, "description": "A program"}
    monkeypatch.setattr(_Record, "installed", lambda _self, name: {**row, "name": name})
    monkeypatch.setattr(package_questions, "availability_answer", lambda *_named, **_fields: None)
    assert _tell(packages, typed) is None


def test_a_request_that_forbids_commands_reads_no_record():
    assert "I have not read this machine's packages" in _tell(packages, "is vlc available", forbids=True)
