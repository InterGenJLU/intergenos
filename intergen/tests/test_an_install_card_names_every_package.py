# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Nothing is installed but what the person saw on the card.

WHAT A PERSON MET. The card for "install steam" said "Install the package
'steam' and the packages it needs", and an approval installed 40 packages,
528.3 MiB, none of them named. pkm asks at a terminal exactly to show that
list; the assistant's --yes answered it with nobody having read it.

THE RULE these cases hold. What pkm would install is read from pkm's own
resolver once, before the card. The card names every package with the sizes,
or says that it could not read them; the approval is given for that list; and
the run hands pkm the same list, which installs it or nothing (pkm's half is
in tests/pkm/test_the_list_approved_is_the_list_installed.py).
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.package_questions import PackageRecord, RecordUnreadable
from intergen.tests.test_every_consent_surface_describes_the_command_the_tool_builds import _Case
from intergen.tool_registry import (
    ToolRegistry, card_action_description, describe_call, with_install_plan)
from intergen.tools import manage_packages
from intergen.tools.manage_packages import ManagePackagesTool
from intergen.web_server import ConnectionContext, WebServer

STEAM = {"packages": {"lib32-libXau": "1.0.12-1", "lib32-mesa": "25.1.0-2", "steam": "1.0.85-1"},
         "sizes": "3 packages, 155.4 MiB download, 528.3 MiB installed", "license": ""}
ASKED = {"action": "install", "package": "steam"}
ALL_OF_IT = ("Install the package 'steam' and the 2 packages it needs: 3 packages, "
             "155.4 MiB download, 528.3 MiB installed: lib32-libXau, lib32-mesa, steam.")
ANSWERS = " Approving this answers pkm's own confirmation pause (--yes)."


def _call(**arguments):
    return ToolCall(name="manage_packages", arguments=arguments or dict(ASKED),
                    source_of_request=Provenance.USER_DIRECT)


def _reads(plan):
    """pkm's record answers with PLAN, and counts how often it is asked."""
    return mock.patch.object(PackageRecord, "install_plan", autospec=True, side_effect=(
        plan if isinstance(plan, Exception) else lambda record, name: json.loads(json.dumps(plan))))


class TheCardNamesEveryPackage(_Case):

    def _held(self, text, plan=STEAM):
        for locked in (True, False):
            with _reads(plan) as read:
                self._turn(self._router(locked=locked), text)
            self.assertEqual(len(self.cards), 1, self.cards)
        return self.cards[0], read.call_count

    def test_the_page_the_window_and_the_terminal_show_the_one_list(self):
        card, reads = self._held("install steam")
        self.assertEqual(card["what"], ALL_OF_IT + ANSWERS)
        self.assertEqual(card["headline"], card["what"])
        self.assertIn(f"Action:      {ALL_OF_IT}", card["zenity"])
        self.assertEqual(card["command"], "/usr/bin/pkm install --yes steam")
        self.assertEqual(reads, 1, "the list was read again after the card")

    def test_what_was_approved_is_what_the_runner_is_handed(self):
        self._held("install steam")
        self.assertEqual(self.runner, [{**ASKED, "install_plan": STEAM}])

    def test_a_list_the_model_wrote_is_never_on_the_card(self):
        registry = self._router(locked=False)._tools
        written = _call(**ASKED, install_plan={"packages": {"steam": "1-1"}, "sizes": "1 package"})
        with _reads(STEAM), mock.patch.object(
                registry, "_dispatch_via_pkexec",
                lambda call, name, arguments, dispatch_token=None: self.runner.append(arguments) or ToolResult(
                    call_id=call.call_id, name=name, content="(stood in)", success=True)), \
                mock.patch("intergen.tool_registry.write_record", lambda *a, **kw: None), \
                mock.patch("intergen.tool_registry.mint_token", lambda *a, **kw: "token"):
            registry.execute(written, review_callback=self.review)
        self.assertEqual([card["what"] for card in self.cards], [ALL_OF_IT + ANSWERS])
        self.assertEqual(self.runner, [{**ASKED, "install_plan": STEAM}])

    def test_the_words_for_each_answer_of_the_record(self):
        one = {"packages": {"steam": "1.0.85-1"}, "sizes": "1 package, 2.0 MiB download, 5.0 MiB installed"}
        for plan, said in (
            (one, "Install the package 'steam' and no other: 1 package, 2.0 MiB download, 5.0 MiB installed."),
            ({**STEAM, "packages": {"mesa": "1-1", "steam": "1-1"}},
             "Install the package 'steam' and the one package it needs: 3 packages, 155.4 MiB download, "
             "528.3 MiB installed: mesa, steam."),
            ({"packages": {}, "sizes": "0 packages"},
             "Install the package 'steam'. pkm's record holds it already, so no package is added."),
            ({**one, "license": "Vendor Terms"},
             "Install the package 'steam' and no other: 1 package, 2.0 MiB download, 5.0 MiB installed. It "
             "downloads the vendor's own program as well, under the vendor's license: Vendor Terms."),
            (RecordUnreadable("no package index has been synced on this machine"),
             "Install the package 'steam'. Whether it needs other packages could not be read (no package "
             "index has been synced on this machine); if it needs any, nothing is installed."),
        ):
            with self.subTest(said=said), _reads(plan):
                self.assertEqual(card_action_description(with_install_plan(_call()))[0], said + ANSWERS)

    def test_an_install_asked_for_as_a_command_is_the_same_install(self):
        def command(line):
            return ToolCall(name="run_command", arguments={"command": line}, call_id="one",
                            source_of_request=Provenance.USER_DIRECT)
        with _reads(STEAM):
            for line in ("pkm install --yes steam", "pkm install steam", "/usr/bin/pkm install steam -y"):
                with self.subTest(line=line):
                    call = with_install_plan(command(line))
                    self.assertEqual((call.name, call.arguments, call.call_id),
                                     ("manage_packages", {**ASKED, "install_plan": STEAM}, "one"))
                    self.assertEqual(card_action_description(call), (
                        ALL_OF_IT + ANSWERS, "/usr/bin/pkm install --yes steam"))
            for line in ("pkm search steam", "pkm install --archive /srv/steam.igos.tar.gz --yes",
                         "/srv/pkm install steam", "pkm install", "pkm 'install"):
                with self.subTest(line=line):
                    self.assertEqual(with_install_plan(command(line)), command(line))
            several = command("pkm install --yes steam mesa")
            self.assertEqual(with_install_plan(several), several)
            self.assertIn("One package is installed at a time", describe_call(several).refusal)

    def test_no_other_call_is_changed_or_reads_the_index(self):
        with _reads(STEAM) as read:
            for call in (_call(action="remove", package="steam"), _call(action="update"),
                         _call(action="install"),
                         ToolCall(name="run_command", arguments={"command": "id"},
                                  source_of_request=Provenance.USER_DIRECT)):
                self.assertIs(with_install_plan(call), call)
            self.assertEqual(with_install_plan(_call(action="update", install_plan=STEAM)).arguments,
                             {"action": "update"})
        self.assertEqual(read.call_count, 0)


class ThePageHoldsTheRunToTheCardItRaised(unittest.TestCase):
    """The page raises the card of a command typed there itself, before the
    registry dispatches: the run is handed the list that card showed."""

    def test_an_index_that_moves_while_the_card_is_open_changes_nothing(self):
        registry = ToolRegistry()
        registry.register(ManagePackagesTool())
        handed, frames = [], []
        plans = iter([STEAM, {**STEAM, "packages": {**STEAM["packages"], "late": "1-1"}}])
        server = WebServer(router=mock.MagicMock(), llm=None, tools=registry, governance=None)
        server._sessions = mock.MagicMock()

        async def send_json(frame):
            frames.append(frame)
            if frame.get("type") == "gate_prompt":
                context.open_gates[frame["tool_call_id"]].set_result("allow")

        def runner(call, tool_name, arguments, dispatch_token=None):
            handed.append(arguments)
            return ToolResult(call_id=call.call_id, name=tool_name, content="(stood in)", success=True)

        context = ConnectionContext(client_id="case", source_interface="web",
                                    ws=SimpleNamespace(send_json=send_json))
        with mock.patch.object(PackageRecord, "install_plan", autospec=True,
                               side_effect=lambda record, name: next(plans)), \
                mock.patch("intergen.tool_registry.write_record", lambda *a, **kw: None), \
                mock.patch("intergen.tool_registry.mint_token", lambda *a, **kw: "token"), \
                mock.patch.object(registry, "_dispatch_via_pkexec", runner):
            asyncio.run(asyncio.wait_for(server._run_user_invoked_tool(
                context, "manage_packages", dict(ASKED)), 30))
        cards = [f["card"]["what"] for f in frames if f.get("type") == "gate_prompt"]
        self.assertTrue(cards and all(what == ALL_OF_IT + ANSWERS for what in cards), cards)
        self.assertEqual(handed, [{**ASKED, "install_plan": STEAM}])


class TheRunHandsPkmTheListTheCardShowed(unittest.TestCase):

    def _started(self, arguments, script='echo "$*|${PKM_APPROVED_INSTALL-none}"'):
        with tempfile.TemporaryDirectory(prefix="a-pkm-") as folder:
            pkm = Path(folder) / "pkm"
            pkm.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
            pkm.chmod(pkm.stat().st_mode | stat.S_IXUSR)
            with mock.patch.object(manage_packages, "PKM_VENDOR_PATH", str(pkm)), \
                    mock.patch.object(os, "geteuid", lambda: 0):
                return ManagePackagesTool().execute(arguments)

    def _run(self, arguments):
        result = self._started(arguments)
        self.assertTrue(result.success, result.content)
        words, _, handed = result.content.strip().partition("|")
        return words, handed

    def test_an_install_carries_it(self):
        words, handed = self._run({**ASKED, "install_plan": STEAM})
        self.assertEqual(words, "install --yes steam")
        self.assertEqual(json.loads(handed), STEAM["packages"])

    def test_an_install_without_one_covers_the_package_named_and_no_other(self):
        for arguments in (ASKED, {**ASKED, "install_plan": {"unread": "no index"}}):
            self.assertEqual(json.loads(self._run(arguments)[1]), {"steam": None})

    def test_an_install_pkm_did_not_begin_is_told_in_its_words(self):
        moved = "echo '✗ error: this install is not the one you approved, so nothing was installed' >&2; exit "
        result = self._started({**ASKED, "install_plan": STEAM}, moved + "4")
        self.assertEqual((result.success, result.executed, result.outcome, result.refusal), (
            False, False, "not_started",
            "this install is not the one you approved, so nothing was installed"))
        result = self._started({**ASKED, "install_plan": STEAM}, moved + "1")
        self.assertEqual((result.success, result.executed, result.refusal), (False, True, ""))

    def test_no_other_act_carries_one(self):
        self.assertEqual(self._run({"action": "remove", "package": "steam"}),
                         ("remove --yes steam", "none"))


class ThePlanIsPkmsOwn(unittest.TestCase):
    """package_questions reads it from pkm's resolver and pkm's own summary."""

    INDEX = {"steam": {"name": "steam", "version": "1.0", "release": 3, "depends": ["mesa"],
                       "size": 1 << 20, "installed_size": 3 << 20},
             "mesa": {"name": "mesa", "version": "25.1", "release": 1, "depends": [],
                      "size": 2 << 20, "installed_size": 5 << 20},
             "code": {"name": "code", "version": "1.2", "release": 1, "depends": [],
                      "payload_license": "Vendor Terms"}}

    def _plan(self, name, index=INDEX, installed=()):
        from pkm.repo import RepoManager

        class Repo:
            indexes = {"main": index} if index else {}
            repos = {}
            get_package = staticmethod(index.get)
            db_cache = staticmethod(lambda: "/nonexistent")

            def __init__(self, *, make_cache_dirs):
                assert make_cache_dirs is False

            def resolve_dependencies(self, asked, db):
                return RepoManager.resolve_dependencies(self, asked, db)

        database = SimpleNamespace(root="/", close=lambda: None,
                                   get_installed=lambda n: dict(index[n]) if n in installed else None)
        with mock.patch("pkm.repo.RepoManager", Repo), \
                mock.patch("pkm.journal.stopped_install", lambda *a: None), \
                mock.patch.object(PackageRecord, "_database", lambda record: database):
            return PackageRecord().install_plan(name)

    def test_every_package_with_its_build_and_pkms_own_numbers(self):
        self.assertEqual(self._plan("steam"), {
            "packages": {"mesa": "25.1-1", "steam": "1.0-3"},
            "sizes": "2 packages, 3.0 MiB download, 8.0 MiB installed", "license": ""})
        self.assertEqual(self._plan("steam", installed=("mesa",))["packages"], {"steam": "1.0-3"})
        self.assertEqual(self._plan("steam", installed=("mesa", "steam"))["packages"], {})
        self.assertEqual(self._plan("code")["license"], "Vendor Terms")

    def test_what_pkm_cannot_say_is_told_with_its_reason(self):
        for name, index, reason in (("vlc", self.INDEX, "package 'vlc' not found"),
                                    ("steam", {}, "no package index has been synced on this machine")):
            with self.subTest(name=name), self.assertRaisesRegex(RecordUnreadable, reason):
                self._plan(name, index)


DRAWN = """
import gi, json, sys
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk
import intergen.consent_dialog_gtk as window
from intergen import consent_dialog_proto as proto
Gtk.init()
heights = []
for headline in json.loads(sys.argv[1]):
    app = window._DialogApp({proto.K_HEADLINE: headline, proto.K_TOOL: "manage_packages",
                             proto.K_ARGUMENTS: "/usr/bin/pkm install --yes steam",
                             proto.K_PROVENANCE: "user_direct"}, proto.MODE_REVIEW)
    app._load_css()
    shown = Gtk.Window(default_width=520, default_height=460, child=app._review_body())
    shown.present()
    for _ in range(60):
        while GLib.MainContext.default().pending():
            GLib.MainContext.default().iteration(False)
        GLib.usleep(1000)
    heights.append(shown.get_height())
print(json.dumps(heights))
"""


class TheWindowThatNamesThemFitsTheScreen(unittest.TestCase):
    """The approval window grows with its headline: with 40 names in it, it was
    1,132 pixels tall, and the answer buttons lay below a laptop's screen."""

    @unittest.skipUnless(shutil.which("gtk4-broadwayd"), "gtk4-broadwayd is not installed here, so no window is drawn")
    def test_forty_names_leave_the_buttons_on_a_screen_of_768_lines(self):
        many = {f"lib32-a-library-{n:02}": "1-1" for n in range(47)}
        headlines = [card_action_description(_call(**ASKED, install_plan={**STEAM, "packages": names}))[0]
                     for names in ({"steam": "1-1"}, {**many, "steam": "1-1"})]
        with tempfile.TemporaryDirectory(prefix="w-") as run:
            env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": run, "XDG_RUNTIME_DIR": run,
                   "PYTHONPATH": str(Path(manage_packages.__file__).parents[2]), "PYTHONDONTWRITEBYTECODE": "1",
                   "DBUS_SESSION_BUS_ADDRESS": f"unix:path={run}/no-bus", "DISPLAY": ":none", "WAYLAND_DISPLAY": "none",
                   "GDK_BACKEND": "broadway", "BROADWAY_DISPLAY": ":76", "GSETTINGS_BACKEND": "memory",
                   "GTK_A11Y": "none", "GSK_RENDERER": "cairo"}
            quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with subprocess.Popen(["gtk4-broadwayd", "-u", f"{run}/http", ":76"], env=env, **quiet) as display:
                try:
                    waited = time.monotonic() + 20
                    while not (Path(run) / "broadway77.socket").exists():
                        self.assertLess(time.monotonic(), waited, "the private display did not start")
                        time.sleep(0.02)
                    drawn = subprocess.run([sys.executable, "-B", "-c", DRAWN, json.dumps(headlines)], env=env,
                                           capture_output=True, text=True, timeout=60)
                finally:
                    display.terminate()
        self.assertEqual(drawn.returncode, 0, drawn.stderr[-600:])
        one, all_of_them = json.loads(drawn.stdout.splitlines()[-1])
        self.assertLessEqual(all_of_them, 768 - 32, f"{one} pixels for one package")


if __name__ == "__main__":
    unittest.main()
