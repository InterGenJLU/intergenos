# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A question naming one package action is never answered with, nor stages,
another action's entry.

Every package a how-to entry's action names, and two packages no entry names,
are asked "how do i <verb> <package>" with every verb the router reads as a
package verb (_PKG_VERB_TO_PKM: install, add, get, remove, uninstall, delete,
update, upgrade), the phrase the removal page answers (get rid of) and
reinstall, on both floors. Three rules, each its own assertion:

1. the answer does not carry the page of an entry whose action is another
   class for the same package (the install page answering a removal);
2. an action staged for the reply is the verb's own class, on the package
   asked about or the one its own page offers in its place;
3. with nothing staged, a pkm line the answer teaches is the verb's own class.

"purge" is not read as a package verb: nothing is staged and no pkm line is
taught for it, so it has no row here.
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
    "get rid of": "remove",
    "update": "update", "upgrade": "update",
    "reinstall": "reinstall",
}
PKM_CLASS = {"install": "install", "remove": "remove", "uninstall": "remove",
             "update": "update", "upgrade": "update", "reinstall": "reinstall"}
PKM_LINE = re.compile(
    r"\bpkm\s+(?:--?\w[\w-]*\s+)*(install|remove|uninstall|update|upgrade|reinstall)\b")
CONTROLS = ("htop", "gimp")


# The package follows its subcommand on the same line: "pkm update" closing one
# line and "sudo pkm upgrade" opening the next names no package "sudo".
PKM_PACKAGE = re.compile(
    r"\bpkm\s+(?:--?\w[\w-]*\s+)*(install|remove|uninstall|update|upgrade|reinstall)[ \t]+([a-z0-9][\w.+-]*)")


def _entries_by_package():
    """{package: {entry id: action class}} for every package a how-to entry
    names: the package its action acts on (manage_packages with a package, or
    a pkm line in its command), the subject its install trigger names ("how do
    I install vlc"), and each package a pkm line in its answer names."""
    found = {}
    acts_on = {}

    def add(package, entry_id, cls):
        found.setdefault(package, {}).setdefault(entry_id, cls)

    for path in sorted(CORPUS.glob("*.json")):
        for entry in json.loads(path.read_text(encoding="utf-8")):
            action = entry.get("action") or {}
            args = action.get("arguments") or {}
            if action.get("tool") == "manage_packages" and args.get("package"):
                cls = PKM_CLASS.get(args.get("action") or "install", args.get("action"))
                add(args["package"], entry["id"], cls)
                acts_on[entry["id"]] = args["package"]
                if cls == "install":
                    for trigger in entry.get("triggers", []):
                        m = re.search(r"\binstall\s+(.+?)(?:\s+on\s+linux)?\s*$", trigger, re.I)
                        if m:
                            add(m.group(1).split()[-1].lower(), entry["id"], cls)
            else:
                m = PKM_PACKAGE.search(str(action.get("command") or ""))
                if m:
                    add(m.group(2), entry["id"], PKM_CLASS[m.group(1)])
            for m in PKM_PACKAGE.finditer(entry.get("answer") or ""):
                add(m.group(2), entry["id"], PKM_CLASS[m.group(1)])
    return found, acts_on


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


class APackageQuestionStagesItsOwnActionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries, cls.acts_on = _entries_by_package()
        cls.packages = sorted(cls.entries) + [p for p in CONTROLS if p not in cls.entries]
        cls.routers = {}
        for floor, locked in (("locked", True), ("native", False)):
            router = _router(locked=locked)
            # A row the how-to path does not answer reaches the model; it gets a
            # fixed text, so what the code staged is what is read.
            router._llm.chat = mock.Mock(return_value=LLMResponse(text="stub answer", model="stub"))
            router._llm.stream = mock.Mock(side_effect=lambda *a, **k: iter(["stub answer"]))
            router._llm.stream_with_tools = mock.Mock(side_effect=lambda *a, **k: iter(["stub answer"]))
            cls.routers[floor] = router
        cls.pages = {}
        for path in sorted(CORPUS.glob("*.json")):
            for entry in json.loads(path.read_text(encoding="utf-8")):
                cls.pages[entry["id"]] = entry["answer"]

    def _ask(self, floor, question):
        router = self.routers[floor]
        router.reset_conversation_state()
        with mock.patch.object(router, "_cite_source", return_value=""):
            result = router.route(question)
        return " ".join((result.text or "").split()), _staged(router)

    def test_the_corpus_names_the_packages_these_rows_ask_about(self):
        # The rows below are derived from the corpus; an empty derivation would
        # pass every rule while asking nothing.
        self.assertGreaterEqual(len(self.entries), 7, self.entries)
        for package in ("chrome", "discord", "spotify", "steam", "vscode", "zoom"):
            self.assertIn(package, self.entries)

    def test_each_question_is_answered_and_staged_as_its_own_verb(self):
        asked = 0
        for floor in ("locked", "native"):
            for package in self.packages:
                for verb, want in VERB_CLASS.items():
                    question = f"how do i {verb} {package}"
                    text, staged = self._ask(floor, question)
                    asked += 1
                    with self.subTest(floor=floor, question=question):
                        # 1. never another action's page for this package
                        for entry_id, cls in self.entries.get(package, {}).items():
                            if cls != want:
                                page = " ".join(self.pages[entry_id].split())
                                self.assertNotIn(page, text, f"{entry_id} ({cls}) answered {question!r}")
                        # 2. a staged action is the verb's own, on this package or
                        # on the one its own page offers in its place ("InterGenOS
                        # doesn't ship VLC ... mpv")
                        if staged is not None:
                            self.assertEqual(staged[0], want, text[:200])
                            offered = {package} | {self.acts_on[e] for e in self.entries.get(package, {})
                                                   if e in self.acts_on}
                            self.assertIn(staged[1], offered, text[:200])
                        # 3. with nothing staged, a taught pkm line is the verb's own
                        else:
                            taught = {PKM_CLASS[m] for m in PKM_LINE.findall(text)}
                            if taught:
                                self.assertIn(want, taught, text[:200])
        self.assertEqual(asked, 2 * len(self.packages) * len(VERB_CLASS))


if __name__ == "__main__":
    unittest.main()
