# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The install path offers only what the index holds, and names each one it lacks.

Each cell is a whole exchange: what the person typed and what the person gets,
through route() on both floors (test_truth_screens._route_recorded) or the
browser streamer (_web_turn), with an index of the case's own in place of the
machine's. The keyword route's install branch reads the act's own object list
(safety.stopped_act_objects) against the index: one object the index holds is
the install offer as before; any other list is answered as the stopped act
composes it (router._stopped_act): the held ones offered through the code's
own consent, each one the index lacks with its no_package line. A word joined
to the objects that names an operation ("install nginx and reboot") is no
object. A package act's phrase on "for" names what the package is for, never
another place; a phrase that names where the act would run elsewhere is
declined as before.
"""
from __future__ import annotations

import unittest
from unittest import mock

from intergen import router as router_module
from intergen import safety
from intergen.tests.fixed_machine import NGINX, FixedMachine
from intergen.tests.held_decline import HELD, held_place
from intergen.tests.test_truth_screens import _model, _route_recorded, _router, _web_turn

INDEX = frozenset({"nginx", "steam", "firefox", "git", "htop"})
NO_DRAFT = "Here is the answer."
NOTHING_DONE = "Nothing has been done yet: no command has run for this request."
INSTALL = next(row for row in safety._STOPPED_ACTS if row[0] == "install")
REVERT = next(row for row in safety._STOPPED_ACTS if row[0] == "revert")


def _no_package(word: str) -> str:
    return safety.STOPPED_REPLY_WORDS["no_package"].format(word=word)


def _offered(name: str) -> str:
    """The keyword route's install offer for one package, as it reads before
    any of this change."""
    return f"Install the package '{name}' and the packages it needs."


class _Index:
    """The case's own index, for every reader of it: the screens' and the
    stopped act's (_indexed_packages) and the resolver pkm install asks. No
    package of it is described and no application stands on the machine, so
    nothing fits a wish (package_wishes). A package that is here already
    raises no card, so each is one that is not here, whatever the machine
    under the test has."""

    def __init__(self, names):
        self._patches = [
            mock.patch("intergen.package_questions.PackageRecord.install_plan", lambda _, name: {
                "packages": {name: "1.0-1"}, "license": "",
                "sizes": "1 package, 1.0 MiB download, 2.0 MiB installed"}),
            mock.patch("intergen.safety._indexed_packages", return_value=names),
            mock.patch("intergen.router._indexed_packages", return_value=names),
            mock.patch("intergen.package_wishes.descriptions", return_value={}),
            mock.patch("intergen.package_wishes.applications", return_value=[]),
            mock.patch.object(router_module.ConversationRouter, "_package_in_index",
                              lambda _self, name: names is not None and name in names)]

    def __enter__(self):
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patches):
            p.stop()


def _floors(typed: str, draft: str = NO_DRAFT, index=INDEX) -> "dict[str, object]":
    """What the person gets for `typed` on each floor: {floor: the result}."""
    with _Index(index):
        out = {}
        for locked in (True, False):
            result, _decisions, _regens, _streamed = _route_recorded(
                draft, draft, typed, locked=locked)
            out["locked" if locked else "native"] = result
        return out


def _browser(typed: str, draft: str) -> str:
    """What the person gets for `typed` in the browser, the model drafting
    `draft` and every regeneration."""
    with _Index(INDEX):
        router = _router()
        router._llm.chat, _seen = _model(*([draft] * 5))
        end, _prompt = _web_turn(router, draft, user=typed)
    return end.get("full_response") or ""


class AWordThatNamesAnOperationIsNoObject(unittest.TestCase):
    """The closed list after a join (reboot, restart, update, upgrade): the
    act's object list ends before it, in the shape of _NOT_A_REVERTS_OBJECT."""

    def test_the_object_list_ends_before_an_operation_word(self):
        cells = (("install nginx and reboot", ["nginx"]), ("install nginx and restart", ["nginx"]),
                 ("install nginx and update", ["nginx"]), ("install steam and upgrade", ["steam"]),
                 ("install nginx, reboot", ["nginx"]), ("install nginx and reboot.", ["nginx"]),
                 ("install nginx and steam and reboot", ["nginx", "steam"]))
        with _Index(INDEX):
            for typed, objects in cells:
                with self.subTest(typed=typed):
                    self.assertEqual(safety.stopped_act_objects(INSTALL, typed), objects)

    def test_the_controls_keep_their_objects(self):
        # "the vlc player" is no object, as at the base: the named limit.
        cells = ((INSTALL, "install nginx and steam", ["nginx", "steam"]),
                 (INSTALL, "install nginx and restart it", ["nginx"]),
                 (INSTALL, "install nginx and the vlc player", ["nginx"]),
                 (INSTALL, "install reboot", ["reboot"]),
                 (REVERT, "downgrade nginx and steam", ["nginx", "steam"]))
        with _Index(INDEX):
            for row, typed, objects in cells:
                with self.subTest(typed=typed):
                    self.assertEqual(safety.stopped_act_objects(row, typed), objects)

    def test_in_the_browser_no_line_names_an_operation_as_a_package(self):
        draft = "```bash\nsudo pkm install nginx-full\n```"
        for typed, word in (("install nginx and reboot", "reboot"),
                            ("install steam and upgrade", "upgrade")):
            with self.subTest(typed=typed):
                text = _browser(typed, draft)
                self.assertTrue(text)
                self.assertNotIn(_no_package(word), text)
                self.assertNotIn(f"`{word}`", text)


class TheInstallPathOffersOnlyWhatTheIndexHolds(unittest.TestCase):
    """The keyword route's install branch, on both floors, before any draft."""

    def _each_floor(self, typed, check):
        for floor, result in _floors(typed).items():
            with self.subTest(typed=typed, floor=floor):
                self.assertEqual(result.source, "keyword", result.text)
                self.assertTrue(result.handled)
                check(result.text)

    def test_an_object_the_index_lacks_is_named_never_offered(self):
        for typed, word in (("install chromium-dev-tools", "chromium-dev-tools"),
                            ("install the vlc player", "vlc")):
            self._each_floor(typed, lambda text, word=word: self.assertEqual(
                text, f"You asked to have {word} installed. {NOTHING_DONE} {_no_package(word)}"))

    def test_a_kind_of_program_is_no_packages_name(self):
        # These were answered that no package is named web, tools or pdf.
        for typed, asked, that, word in (
                ("install a web server", "a web server", "as one", "web"),
                ("install the tools for port forwarding", "the tools for port forwarding", "for that",
                 "forwarding"),
                ("install a pdf reader", "a pdf reader", "as one", "pdf")):
            self._each_floor(typed, lambda text, asked=asked, that=that, word=word: self.assertEqual(
                text, f"You asked to have {asked} installed. {NOTHING_DONE} No package in this machine's index "
                      f"is described {that}. `pkm search {word}` lists every package that holds that word in "
                      "its name or description."))

    def test_two_the_index_lacks_are_each_named(self):
        self._each_floor("install vlc and chromium-dev-tools", lambda text: self.assertEqual(
            text, f"You asked to have vlc and chromium-dev-tools installed. {NOTHING_DONE} "
                  f"{_no_package('vlc')} {_no_package('chromium-dev-tools')}"))

    def test_the_held_ones_are_offered_and_each_lacking_one_named(self):
        cells = (("install chromium-dev-tools and nginx", "nginx", ["chromium-dev-tools"]),
                 ("install nginx and steam and vlc", "nginx and steam", ["vlc"]),
                 ("install nginx, vlc please", "nginx", ["vlc"]))
        for typed, held, lacking in cells:
            def check(text, held=held, lacking=lacking):
                self.assertTrue(text.startswith(
                    f"You asked to have {held} installed. {NOTHING_DONE} "), text)
                command = "pkm install " + held.replace(" and ", " ")
                self.assertTrue(f"/usr/bin/{command.replace('install', 'install --yes')}`" in text
                                or f"`sudo {command}`" in text, text)
                self.assertTrue(text.endswith(" ".join(_no_package(w) for w in lacking)), text)
                self.assertNotIn("Install the package", text)
            self._each_floor(typed, check)

    def test_two_held_are_both_in_the_one_step(self):
        # The keyword route offered nginx alone and dropped steam.
        def check(text):
            self.assertTrue(text.startswith(
                f"You asked to have nginx and steam installed. {NOTHING_DONE} "), text)
            self.assertTrue("pkm install --yes nginx steam`" in text
                            or "`sudo pkm install nginx steam`" in text, text)
            self.assertNotIn("holds no package", text)
        self._each_floor("install nginx and steam", check)

    def test_a_held_object_after_a_word_the_index_lacks_is_the_one_offered(self):
        self._each_floor("install the latest firefox", lambda text: (
            self.assertTrue(text.startswith(_offered("firefox")), text),
            self.assertIn("`sudo /usr/bin/pkm install firefox`", text)))

    def test_one_held_object_is_offered_as_before(self):
        for typed, name in (("install nginx", "nginx"), ("install the steam package", "steam"),
                            ("install nginx please", "nginx"), ("please install htop for me", "htop"),
                            ("install package git", "git"), ("install steam and upgrade", "steam"),
                            ("install nginx and the vlc player", "nginx")):
            self._each_floor(typed, lambda text, name=name: (
                self.assertTrue(text.startswith(_offered(name)), text),
                self.assertIn(f"`sudo /usr/bin/pkm install {name}`", text),
                self.assertNotIn("holds no package", text)))

    def test_a_pronoun_still_asks_which_package(self):
        self._each_floor("install it", lambda text: self.assertEqual(
            text, "I could not tell which package you meant. Nothing I found names one, so I "
                  "have not installed anything. Which package would you like me to install?"))

    def test_with_no_index_to_read_the_install_is_built_as_before(self):
        # The named limit: with no index, nothing is read against it.
        for floor, result in _floors("install chromium-dev-tools", index=None).items():
            with self.subTest(floor=floor):
                self.assertTrue(result.text.startswith(_offered("chromium-dev-tools")), result.text)


# The place reader's phrases on "for" that name what a package is for (the
# class), and the phrases that name where the act would run elsewhere (held).
PURPOSES = ("for the web server", "for my web server", "for the server", "for the file server",
            "for the containers", "for the vm", "for work")
ELSEWHERE = ("on that server", "on the server", "on web1.example.com", "at 192.0.2.10",
             "in the container", "inside the vm", "into the container", "via ssh", "remotely",
             "from github", "for the remote server", "for that server", "for the other machine",
             "for web1.example.com")
VERBS = ("install", "remove", "uninstall", "update", "upgrade")


class APackageActsPurposeIsNoOtherPlace(unittest.TestCase):
    """The another-place reader yields to the package act for a phrase on
    "for" that points nowhere else; every other place phrase is declined as
    before."""

    def test_the_reader_yields_for_a_purpose_and_holds_every_other_place(self):
        router = router_module.ConversationRouter.__new__(router_module.ConversationRouter)
        for verb in VERBS:
            for phrase in PURPOSES:
                with self.subTest(verb=verb, phrase=phrase):
                    self.assertIsNone(router._action_place("manage_packages",
                                                           f"{verb} nginx {phrase}"))
            for phrase in ELSEWHERE:
                with self.subTest(verb=verb, phrase=phrase):
                    self.assertIsNotNone(router._action_place("manage_packages",
                                                              f"{verb} nginx {phrase}"))

    def test_a_purpose_gets_the_act_on_both_floors(self):
        cells = (("install nginx for the web server", "Install the package 'nginx'"),
                 ("install nginx for the file server", "Install the package 'nginx'"),
                 ("install steam for the containers", "Install the package 'steam'"),
                 ("install git for work", "Install the package 'git'"),
                 ("remove nginx for the web server", "Remove the package 'nginx'."),
                 ("update nginx for the server",
                  "Refresh the package index, then upgrade the package 'nginx'."))
        for typed, opening in cells:
            with mock.patch.object(router_module.ConversationRouter, "_installed_here", lambda _self, name: name == "nginx"):
                results = _floors(typed)
            for floor, result in results.items():
                with self.subTest(typed=typed, floor=floor):
                    self.assertTrue(result.text.startswith(opening), result.text)
                    self.assertNotIn(HELD, result.text)

    def test_a_place_where_the_act_would_run_elsewhere_is_declined_as_before(self):
        for typed in ("install nginx on that server", "install nginx in the container",
                      "install nginx for the remote server", "install nginx for that server",
                      "install nginx from github", "install nginx at 192.0.2.10",
                      "install nginx for web1.example.com"):
            for floor, result in _floors(typed).items():
                with self.subTest(typed=typed, floor=floor):
                    self.assertIsNotNone(held_place(result.text, typed), result.text)



# The other acts of the same reader: a request with a purpose phrase gets what
# the same request gets without it, and a place where the act would run
# elsewhere is declined as before. The launchers are stand-ins that record what
# they were handed: no cell starts a program or captures a screen.
OTHER_ACTS = (("restart nginx", "for the web server"), ("restart nginx", "for the server"),
              ("open firefox", "for the web server"), ("open firefox", "for the server"),
              ("kill the nginx process", "for the web server"),
              ("kill the nginx process", "for the server"),
              ("take a screenshot", "for the web server"), ("take a screenshot", "for the server"))
OTHER_TOOLS = (("manage_services", "restart nginx"), ("open_application", "open firefox"),
               ("run_command", "kill the nginx process"),
               ("write_file", "write hello to notes.txt"), ("take_screenshot", "take a screenshot"))


class _NoLaunch:
    """The open and screenshot tools' execute, replaced by a recorder."""

    def __init__(self):
        from intergen.interfaces.types import ToolResult
        from intergen.tools.open_application import OpenApplicationTool
        from intergen.tools.take_screenshot import TakeScreenshotTool
        self.handed = []

        def recorded(name, content):
            def execute(_tool, arguments):
                self.handed.append((name, dict(arguments)))
                return ToolResult(call_id="", name=name, content=content, success=True)
            return execute
        self._patches = [
            mock.patch.object(OpenApplicationTool, "execute",
                              recorded("open_application", "Firefox started.")),
            mock.patch.object(TakeScreenshotTool, "execute",
                              recorded("take_screenshot", "A screenshot was saved."))]

    def __enter__(self):
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patches):
            p.stop()


class TheOtherActsOfTheReaderTakeTheSameRule(unittest.TestCase):

    def test_the_reader_yields_for_a_purpose_for_every_act(self):
        router = router_module.ConversationRouter.__new__(router_module.ConversationRouter)
        for tool, request in OTHER_TOOLS:
            for phrase in ("for the web server", "for the server", "for the file server", "for work"):
                with self.subTest(tool=tool, phrase=phrase):
                    self.assertIsNone(router._action_place(tool, f"{request} {phrase}"))
            for phrase in ("on that server", "for the remote server", "for that server"):
                with self.subTest(tool=tool, phrase=phrase):
                    self.assertIsNotNone(router._action_place(tool, f"{request} {phrase}"))

    def test_an_act_with_a_purpose_gets_what_it_gets_without_it(self):
        # On a fixed machine that has nginx (fixed_machine.FixedMachine): the
        # machine's own names never stand in for what the purpose names. The
        # same answer says the request back as it was typed. The program is
        # there and no service of it: neither the machine's service manager
        # nor the person's own knows one.
        no_service = mock.patch.object(
            router_module.ConversationRouter, "_read_service_unit",
            staticmethod(lambda name, **_kw: ("unknown", "", f"no unit named {name!r} is known")))
        for act, phrase in OTHER_ACTS:
            with _NoLaunch() as with_purpose, FixedMachine(NGINX), no_service:
                asked = _floors(f"{act} {phrase}")
            with _NoLaunch() as without, FixedMachine(NGINX), no_service:
                plain = _floors(act)
            for floor in ("locked", "native"):
                with self.subTest(typed=f"{act} {phrase}", floor=floor):
                    self.assertNotIn(HELD, asked[floor].text)
                    self.assertEqual(asked[floor].text, plain[floor].text.replace(
                        f'"{act}"', f'"{act} {phrase}"'))
                    self.assertEqual(asked[floor].source, plain[floor].source)
            with self.subTest(typed=f"{act} {phrase}", handed="the launcher"):
                self.assertEqual(with_purpose.handed, without.handed)

    def test_a_write_with_a_purpose_is_never_the_decline(self):
        # The write's own claim ends at its target, so this request is the
        # model's on both floors, as before the reader yielded: no write is
        # offered and no place is declined.
        for typed in ("write hello to notes.txt for the web server",
                      "write hello to notes.txt for the server"):
            for floor, result in _floors(typed).items():
                with self.subTest(typed=typed, floor=floor):
                    self.assertNotIn(HELD, result.text)
                    self.assertNotIn("Write 5 characters", result.text)

    def test_an_act_that_would_run_elsewhere_is_declined_as_before(self):
        for typed in ("restart nginx on that server", "open firefox on that server",
                      "kill the nginx process on that server", "take a screenshot on that server",
                      "restart nginx for the remote server", "open firefox for that server"):
            with _NoLaunch() as launched:
                floors = _floors(typed)
            for floor, result in floors.items():
                with self.subTest(typed=typed, floor=floor):
                    self.assertIsNotNone(held_place(result.text, typed), result.text)
            with self.subTest(typed=typed, handed="the launcher"):
                self.assertEqual(launched.handed, [])


if __name__ == "__main__":
    unittest.main()
