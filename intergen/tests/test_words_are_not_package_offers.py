# SPDX-License-Identifier: GPL-3.0-or-later
"""A package proposal needs a real object and a request to change it."""

import pytest

from intergen.tests.routing_suite import harness
from intergen.tests.test_requested_changes import machine


@pytest.fixture(autouse=True, params=[None, frozenset({"gimp", "vlc"})], ids=["before-sync", "synced"])
def package_state(monkeypatch, request):
    monkeypatch.setattr("intergen.router._indexed_packages", lambda: request.param)
    for name in ("vlc", "gimp", "commas", "duplicates", "word", "rude", "nothing", "just", "absentapp"):
        row = {"name": name, "version": "1.0", "release": 1, "tier": "extra", "payload_version": None}
        monkeypatch.setitem(harness.PACKAGE_INDEX_ANSWERS, name, name in ("gimp", "vlc"))
        monkeypatch.setitem(harness.PACKAGE_RECORD_ANSWERS, ("installed", name), row if name == "vlc" else None)
        monkeypatch.setitem(harness.PACKAGE_RECORD_ANSWERS, ("index_entry", name), row if name in ("gimp", "vlc") else None)


@pytest.mark.parametrize("text", [
    "Remove the commas from this list: red, green, blue, red",
    "Remove the duplicates from this list: red, green, blue, red",
    "Remove the word green from this list: red, green, blue, red",
    "Remove the rude part from this email? 'Send me the report now.'",
    "Install nothing, just sort this list: red, green, blue, red",
    "Remove vlc from this list: music, vlc, video", "Remove vlc from this list",
    "Remove 'vlc' from this sentence: open vlc now",
    "Remove 'vlc'", 'Install "gimp"', "Install “gimp”",
    "Install `gimp`", "Explain this: `pkm install gimp`",
    "Remove the word: vlc", "Try this: install gimp",
    "Uninstall gimp", "Remove absentapp",
])
def test_no_offer_for_a_word_or_an_absent_package(machine, text):
    _no_offer(machine, text)


def _no_offer(machine, text):
    machine._fresh("")
    reply = machine.router.route(text)
    machine._stop_where_an_ask_was_not_stated()
    assert not any(c.name == "manage_packages" for c in reply.tool_calls or [])
    assert not machine.calls
    assert "pkm remove --yes" not in reply.text and "pkm install --yes" not in reply.text


@pytest.mark.parametrize("text,action,name", [
    ("remove vlc", "remove", "vlc"),
    ("install gimp", "install", "gimp"),
    ("install gimp, then open it", "install", "gimp"),
])
def test_real_package_requests_keep_their_object(machine, text, action, name):
    machine._fresh("")
    reply = machine.router.route(text)
    machine._stop_where_an_ask_was_not_stated()
    assert reply.tool_calls[0].name == "manage_packages"
    assert reply.tool_calls[0].arguments == {"action": action, "package": name}


def test_an_absent_install_target_needs_a_synced_index_to_rule_it_out(machine, monkeypatch):
    monkeypatch.setattr("intergen.router._indexed_packages", lambda: frozenset())
    _no_offer(machine, "Install absentapp")
    _no_offer(machine, "Install absentapp, then open it")
