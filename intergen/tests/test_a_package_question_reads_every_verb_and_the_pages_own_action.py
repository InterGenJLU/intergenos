# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A package question is answered by its own package's page and action
however it is worded.

The how-to path admits a page for a package question ("how do i reinstall
steam?") only when the page names the package or teaches pkm's action of the
verb's class. Two wordings reached a page without that fit:

1. "show me how to reinstall steam": the request-fit reader takes the
   operation as "to", so the package clause alone decides, and it admits a
   page that names the package whatever its own action is: the steam install
   page answers a reinstall and stages pkm install steam;
2. "how do i reinstall reinstall steam": the teach parser reads only the
   first verb it matches, takes the second verb as the name, which does not
   close the object, so no package is read and a page of another subject
   (the installer's) answers by the shared word.

A third, "how do i install, install steam?", which the decomposer answers as
two questions, waits for the decomposer's own change and has no row here.

Each row is asked on both floors with the package index answering yes, so a
row does not depend on this machine's index. The checks, per row: an action
staged for the reply is the verb's own class; every page in the answer names
the package or teaches pkm's action of the verb's class; and a page that
carries an action of its own carries the verb's class.
"""
import json
import re
import unittest
from unittest import mock

from intergen.interfaces.types import LLMResponse
from intergen.tests.test_truth_screens import CORPUS, _router

VERB_CLASS = {
    "install": "install", "add": "install", "get": "install",
    "remove": "remove", "uninstall": "remove", "delete": "remove",
    "update": "update", "upgrade": "update",
    "reinstall": "reinstall",
}
PKM_CLASS = {"install": "install", "remove": "remove", "uninstall": "remove",
             "update": "update", "upgrade": "update", "reinstall": "reinstall"}
PKM_LINE = re.compile(
    r"\bpkm\s+(?:--?\w[\w-]*\s+)*(install|remove|uninstall|update|upgrade|reinstall)\b")
# The packages the corpus's own action pages act on or name in their install trigger.
PACKAGES = ("chrome", "discord", "spotify", "steam", "vscode", "zoom")


def _pages():
    """{entry id: (answer, the class of the entry's own package action or None)}"""
    pages = {}
    for path in sorted(CORPUS.glob("*.json")):
        for entry in json.loads(path.read_text(encoding="utf-8")):
            action = entry.get("action") or {}
            args = action.get("arguments") or {}
            cls = None
            if action.get("tool") == "manage_packages":
                cls = PKM_CLASS.get(args.get("action") or "install", args.get("action"))
            else:
                m = PKM_LINE.search(str(action.get("command") or ""))
                cls = PKM_CLASS[m.group(1)] if m else None
            pages[entry["id"]] = (" ".join(entry["answer"].split()), cls)
    return pages


def _staged(router):
    """(class, package) of the action offer the reply staged, or None."""
    offer = router._conv.pending_action_offer
    if offer is None:
        return None
    args = (offer[3] if len(offer) > 3 else None) or {}
    if args.get("action"):
        return PKM_CLASS.get(args["action"], args["action"]), args.get("package")
    m = PKM_LINE.search(str(offer[0]))
    return (PKM_CLASS[m.group(1)] if m else "other:" + str(offer[1]),
            str(offer[0]).split()[-1] if m else None)


class _Asking(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = _pages()
        cls.routers = {}
        for floor, locked in (("locked", True), ("native", False)):
            router = _router(locked=locked)
            router._llm.chat = mock.Mock(return_value=LLMResponse(text="stub answer", model="stub"))
            router._llm.stream = mock.Mock(side_effect=lambda *a, **k: iter(["stub answer"]))
            router._llm.stream_with_tools = mock.Mock(side_effect=lambda *a, **k: iter(["stub answer"]))
            cls.routers[floor] = router

    def _check(self, question, package, want):
        for floor, router in self.routers.items():
            router.reset_conversation_state()
            with mock.patch.object(router, "_cite_source", return_value=""), \
                    mock.patch.object(router, "_package_in_index", return_value=True):
                result = router.route(question)
            text = " ".join((result.text or "").split())
            staged = _staged(router)
            with self.subTest(floor=floor, question=question):
                if staged is not None:
                    self.assertEqual(staged[0], want, f"{question!r} staged {staged}: {text[:160]!r}")
                for entry_id, (page, cls) in self.pages.items():
                    if page and page in text:
                        about = re.search(r"(?<![\w-])" + re.escape(package) + r"(?![\w-])", page, re.I)
                        teaches = want in {PKM_CLASS[m] for m in PKM_LINE.findall(page)}
                        self.assertTrue(about or teaches,
                                        f"{entry_id}, a page of another subject, answered {question!r}")
                        if cls is not None:
                            self.assertEqual(cls, want,
                                             f"{entry_id}, whose own action is {cls}, answered {question!r}")


class TheFitAsksThePagesOwnAction(_Asking):
    """Finding (1)."""

    def test_show_me_how_to_reinstall_steam(self):
        self._check("show me how to reinstall steam", "steam", "reinstall")

    def test_show_me_how_to_each_verb_on_each_package(self):
        for package in PACKAGES:
            for verb, want in VERB_CLASS.items():
                self._check(f"show me how to {verb} {package}", package, want)


class TheTeachParserReadsEveryVerbMatch(_Asking):
    """Finding (2)."""

    def test_how_do_i_reinstall_reinstall_steam(self):
        self._check("how do i reinstall reinstall steam", "steam", "reinstall")

    def test_each_verb_said_twice(self):
        for package in ("steam", "chrome"):
            for verb, want in VERB_CLASS.items():
                self._check(f"how do i {verb} {verb} {package}", package, want)


if __name__ == "__main__":
    unittest.main()
