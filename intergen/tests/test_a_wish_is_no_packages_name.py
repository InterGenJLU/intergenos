"""What follows install, search or remove is a name only where a package has it.

"install the drivers for my printer" was answered that no package is named
drivers, "install a web server" that none is named web, "remove the file
manager" offered to remove the package file, and a search for a pdf editor ended
at "there's no package named 'pdf editor'". These cases ask for a kind of
program, a job or a driver, on both floors, over an index, application entries
and a record of installed packages of their own: what fits the words by its own
description is told, one package that alone fits is offered by its name, and a
package asked for by its name is met as before.
"""

import unittest
from unittest import mock

from intergen import package_wishes
from intergen import router as router_module
from intergen.tests.test_truth_screens import _route_recorded, _router

ConversationRouter = router_module.ConversationRouter

DESCRIBED = {
    "bc": "Arbitrary precision calculator language",
    "brave": "Helper to download and install Brave Browser",
    "caddy": "Modern ACME-aware HTTP/2/3 single-binary web server",
    "elfutils": "ELF object file utilities",
    "file": "File type identification utility",
    "firefox": "Mozilla Firefox ESR web browser -- telemetry-OFF posture",
    "git": "Distributed version control system",
    "gtksourceview5": "Source code editing widget for GTK4",
    "handbrake": "Video transcoder with a GTK front-end and a command-line interface",
    "ipp-usb": "Daemon that makes an IPP-over-USB printer or scanner reachable",
    "libqpdf": "PDF transformation library",
    "nano": "Small, friendly text editor with syntax highlighting",
    "nautilus": "GNOME file manager",
    "nginx": "High performance HTTP daemon",
    "rhythmbox": "GNOME music player and library manager (GTK3 + GStreamer)",
    "steam": "Helper to download and install Steam",
    "vim": "Vi IMproved text editor",
    "vscode": "Helper to download and install Microsoft Visual Studio Code",
    "vte": "Virtual Terminal Emulator widget",
}
APPLICATIONS = [
    {"Type": "Application", "Name": "File Roller", "GenericName": "Archive Manager",
     "Comment": "Create and modify an archive", "Keywords": "zip;tar;"},
    {"Type": "Application", "Name": "GNU Image Manipulation Program", "GenericName": "Image Editor",
     "Comment": "Create images and edit photographs", "Keywords": "GIMP;graphic;"},
    {"Type": "Application", "Name": "LibreOffice Draw", "GenericName": "Drawing Program",
     "Comment": "Create and edit drawings, flow charts and logos.", "Keywords": "Vector;PDF;"},
    {"Type": "Application", "Name": "Manage Printing", "Comment": "CUPS Web Interface", "Keywords": "printer;"},
]
HERE = {"file": "core", "firefox": "extra", "nano": "base", "nautilus": "desktop", "vim": "base"}
NOTHING_DONE = "Nothing has been done yet: no command has run for this request."


class _Record:
    """pkm's record of the machine: the packages of HERE are installed."""

    def installed(self, name):
        return {"version": "1", "release": 1, "tier": HERE[name]} if name in HERE else None


class _Machine:
    def __enter__(self):
        names = frozenset(DESCRIBED)
        self._patches = [
            mock.patch("intergen.safety._indexed_packages", return_value=names),
            mock.patch("intergen.router._indexed_packages", return_value=names),
            mock.patch.object(ConversationRouter, "_package_in_index", lambda _self, name: name in names),
            mock.patch.object(ConversationRouter, "_pkm_record", _Record()),
            mock.patch("intergen.package_questions.PackageRecord.install_plan", lambda _, name: {
                "packages": {name: "1.0-1"}, "sizes": "1 package, 1.0 MiB download, 2.0 MiB installed",
                "license": ""}),
            mock.patch("intergen.package_wishes.descriptions", return_value=DESCRIBED),
            mock.patch("intergen.package_wishes.applications", return_value=APPLICATIONS)]
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patches):
            p.stop()


def _said(typed: str) -> "dict[str, str]":
    with _Machine():
        return {floor: _route_recorded("Here is the answer.", "Here is the answer.", typed,
                                       locked=floor == "locked")[0].text for floor in ("locked", "native")}


def _call(typed: str) -> "dict | None":
    with _Machine():
        return _router()._extract_arguments("manage_packages", typed)


class AnInstallsWish(unittest.TestCase):
    def _each(self, typed, asked, *held, no=()):
        for floor, text in _said(typed).items():
            with self.subTest(typed=typed, floor=floor):
                self.assertTrue(text.startswith(f"You asked to have {asked} installed. {NOTHING_DONE} "), text)
                for part in held:
                    self.assertIn(part, text)
                for part in ("holds no package named", *no):
                    self.assertNotIn(part, text)

    def test_the_one_package_described_so_is_offered_by_its_name(self):
        self._each("install a web server", "a web server",
                   "describes caddy (Modern ACME-aware HTTP/2/3 single-binary web server) as one.", "pkm install",
                   no=("nginx",))

    def test_a_program_on_this_machine_is_told_first(self):
        for typed in ("install a pdf editor", "search for and install a pdf editor"):
            self._each(typed, "a pdf editor",
                       "LibreOffice Draw (Create and edit drawings, flow charts and logos) is on this machine "
                       "already, and its own description covers that.", no=("libqpdf", "pkm install"))
        self._each("install something to edit photos", "something to edit photos",
                   "GNU Image Manipulation Program (Create images and edit photographs) is on this machine already",
                   no=("pkm install",))

    def test_a_package_here_that_is_described_so_needs_no_install(self):
        self._each("install a text editor", "a text editor",
                   "nano (Small, friendly text editor with syntax highlighting) and vim (Vi IMproved text editor), on "
                   "this machine already, are described as one, so nothing has to be installed.", no=("pkm install",))
        self._each("install a browser", "a browser", "firefox (Mozilla Firefox ESR web browser), on this machine",
                   "the index also describes brave", no=("pkm install",))

    def test_a_driver_asks_for_the_device(self):
        self._each("Install the drivers for my printer.", "the drivers for your printer",
                   "Which printer do you have, by maker and model?", "Settings under Printers", no=("ipp-usb",))
        self._each("install the drivers for my graphics card", "the drivers for your graphics card",
                   "Which graphics card do you have, by maker and model?", no=("Printers",))

    def test_where_nothing_fits_that_is_said_with_the_nearest(self):
        self._each("install a video editor", "a video editor",
                   "No package in this machine's index is described as one.", "The nearest to it: handbrake (Video "
                   "transcoder", "`pkm search video`", no=("nano", "vim"))

    def test_a_named_package_is_met_as_before(self):
        for typed, name in (("install nginx", "nginx"), ("install the steam package", "steam"),
                            ("install the latest firefox", "firefox"), ("install the steam app", "steam"),
                            ("install the file utility", "file"), ("install firefox browser", "firefox"),
                            ("install nginx for the web server", "nginx")):
            for floor, text in _said(typed).items():
                with self.subTest(typed=typed, floor=floor):
                    self.assertTrue(text.startswith(f"Install the package '{name}' and the packages it needs."), text)
        for text in _said("install photoshop").values():
            self.assertIn("holds no package named `photoshop`", text)


class ASearchesWish(unittest.TestCase):
    def test_the_search_is_for_the_kind_of_program(self):
        for typed, query in (("search for a pdf editor", "pdf editor"),
                             ("search for a video editor I could install", "video editor"),
                             ("find me a video editor that I can install", "video editor"),
                             ("search for a video editor to install", "video editor"),
                             ("get me a good code editor", "code editor"),
                             ("search for a good free code editor", "code editor")):
            with self.subTest(typed=typed):
                self.assertEqual(_call(typed), {"action": "search", "query": query})

    def test_a_search_that_matched_nothing_says_what_fits(self):
        def told(query):
            with _Machine():
                return ConversationRouter._template_synthesis(
                    f"search for a {query}", f"No packages matching '{query}'", "manage_packages")
        self.assertEqual(
            told("pdf editor"), "There's no package named 'pdf editor' in the package index. LibreOffice Draw (Create "
            "and edit drawings, flow charts and logos) is on this machine already, and its own description covers that.")
        self.assertIn("The nearest to it: handbrake (Video transcoder", told("video editor"))
        self.assertIn("The nearest to it: vscode (Helper to download and install Microsoft Visual Studio Code)",
                      told("code editor"))
        self.assertEqual(told("zebracalc"), "There's no package named 'zebracalc' in the package index.")


class ARemovalsWish(unittest.TestCase):
    def test_the_installed_package_described_so_is_the_one(self):
        self.assertEqual(_call("remove the file manager"), {"action": "remove", "package": "nautilus"})
        for floor, text in _said("remove the file manager").items():
            with self.subTest(floor=floor):
                self.assertIn("nautilus", text)
                self.assertNotIn("Removing file", text)

    def test_several_are_asked_about(self):
        for floor, text in _said("remove the text editor").items():
            with self.subTest(floor=floor):
                self.assertTrue(text.startswith(f"You asked to have the text editor removed. {NOTHING_DONE} "), text)
                self.assertTrue(text.endswith("vim (Vi IMproved text editor) are described as one. Which one would "
                                              "you like removed?"), text)

    def test_a_named_package_is_removed_by_its_name(self):
        for typed, name in (("remove the file package", "file"), ("remove the file utility", "file"),
                            ("remove steam", "steam"), ("remove the printer", "printer"),
                            ("remove the music player", "music")):
            with self.subTest(typed=typed):
                self.assertEqual(_call(typed), {"action": "remove", "package": name})


class WhatIsReadAsAWish(unittest.TestCase):
    def test_the_words_of_a_wish(self):
        with _Machine():
            for phrase, words in (
                    ("a web server and start it", ("web", "server")), ("an open source text editor", ("open", "source",
                     "text", "editor")), ("a program for editing pdfs", ("editing", "pdfs")),
                    ("visual studio code", ("visual", "studio", "code")), ("a terminal emulator", ("terminal", "emulator")),
                    ("firefox", None), ("the app called zoom", None), ("the app store", None), ("the package list", None),
                    ("my old files", None), ("it", None), ("", None), ("the package manager synaptic", None),
                    ("nginx for the web server", None), ("the printer", None), ("a git repository", None)):
                with self.subTest(phrase=phrase):
                    asked = package_wishes.wish(phrase, frozenset(DESCRIBED))
                    self.assertEqual(asked and asked.words, words)

    def test_a_description_says_what_its_package_is(self):
        with _Machine():
            for words, names in ((("web", "server"), ["caddy"]), (("terminal", "emulator"), []), (("printer",), []),
                                 (("code", "editor"), []), (("browser",), ["brave", "firefox"]),
                                 (("music", "players"), ["rhythmbox"]), (("library", "manager"), ["rhythmbox"])):
                with self.subTest(words=words):
                    self.assertEqual([f.name for f in package_wishes.packages_for(words)], names)
            self.assertEqual(package_wishes.applications_for(("file", "manager")), [])
            self.assertEqual([f.name for f in package_wishes.applications_for(("photo", "editor"))],
                             ["GNU Image Manipulation Program"])


if __name__ == "__main__":
    unittest.main()
