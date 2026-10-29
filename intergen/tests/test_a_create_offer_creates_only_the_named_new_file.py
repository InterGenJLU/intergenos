# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A create offer creates exactly the named new file, or refuses.

The defect: detect_file_lifecycle_intent's explicit-path branch took the first
absolute path of a "create/write/save/make a file ... in <path>" ask as the file
to create, before the by-name branch ran. "create a file called notes.txt in
/tmp" staged "Create file /tmp"; "save a file in /etc/hosts" staged a create at
the existing /etc/hosts with empty content, and write_file's open emptied it on
approval. The card said "replacing its content if it exists" even where the
tool could know that it did.

THE TEST THAT FINDS THE CLASS: a generated placement set (a directory, an
existing file, a named file in a directory, a home-relative path, a new path, a
sentence's full stop) over the four verbs, the imperative frames and the four
question frames. Every case asserts that the staged target is the named new
file or that no offer is staged, and an imperative ask at a path that cannot be
a new file is refused in the code's own words. write_file's create-only open
refuses an existing path even when the check before it misses one. The card
and the console prompt state each act as the tool knows it.
"""

from __future__ import annotations

import hashlib
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest import mock

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter, detect_file_lifecycle_intent
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import (ToolRegistry, card_action_description,
                                    describe_call)
from intergen.tools import write_file
from intergen.tools.write_file import WriteFileTool

VERBS = ("create", "write", "save", "make")
IMPERATIVE_FRAMES = ("{verb} ", "please {verb} ", "{Verb} ")
QUESTION_FRAMES = ("can you {verb} ", "are you able to {verb} ",
                   "do you {verb} ", "is it possible to {verb} ")
KEPT = "keep these bytes\n"


def _digest(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


class _Tree:
    """A real tree on disk: a directory, files already there, and a home."""

    def __init__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = self._tmp.name
        self.dir = os.path.join(root, "existing_dir")
        self.file = os.path.join(root, "existing.txt")
        self.kept = os.path.join(self.dir, "kept.txt")
        self.home = os.path.join(root, "home")
        self.home_file = os.path.join(self.home, "present.md")
        for d in (self.dir, self.home, os.path.join(self.home, "Documents")):
            os.makedirs(d)
        for f in (self.file, self.kept, self.home_file):
            with open(f, "w") as handle:
                handle.write(KEPT)

    def placements(self) -> list[tuple[str, str, str | None]]:
        """(placement, "new" | "refuse", the named new file)."""
        d, f, home = self.dir, self.file, self.home
        new = os.path.join(d, "new.txt")
        return [
            (f"a file in {d}", "refuse", None),
            (f"a file at {d}/", "refuse", None),
            (f"a file in {f}", "refuse", None),
            (f"a file at {f}", "refuse", None),
            (f"a file to {f}", "refuse", None),
            (f"a file called new.txt in {d}", "new", new),
            (f"a new.txt file in {d}", "new", new),
            (f"a file named new.txt at {d}", "new", new),
            (f"a file called new.txt at {new}", "new", new),
            (f"a file called kept.txt in {d}", "refuse", None),
            (f"a file called new.txt in {f}", "refuse", None),
            (f"a file at {d}/fresh.txt", "new", os.path.join(d, "fresh.txt")),
            (f"a file at {d}/fresh.txt.", "new", os.path.join(d, "fresh.txt")),
            ("a file at ~/new.txt", "new", os.path.join(home, "new.txt")),
            ("a file called new.txt in ~/Documents", "new",
             os.path.join(home, "Documents", "new.txt")),
            ("a file in ~/Documents", "refuse", None),
            ("a file at ~/present.md", "refuse", None),
            ("a file called present.md", "refuse", None),
        ]

    def untouched(self) -> bool:
        return all(_digest(p) == hashlib.sha256(KEPT.encode()).hexdigest()
                   for p in (self.file, self.kept, self.home_file))

    def close(self) -> None:
        self._tmp.cleanup()


def _asks(frames, tree):
    for frame in frames:
        for verb in VERBS:
            lead = frame.format(verb=verb, Verb=verb.capitalize())
            for placement, kind, expected in tree.placements():
                yield lead + placement, kind, expected


def _is_refusal(spec) -> bool:
    return bool(spec) and bool(spec.get("refusal")) and not spec.get("tool")


class ThePlacementSet(unittest.TestCase):

    def setUp(self):
        self.tree = _Tree()
        self.addCleanup(self.tree.close)

    def _check_offer(self, ask, spec, expected):
        self.assertIsNotNone(spec, ask)
        self.assertEqual(spec.get("tool"), "write_file", ask)
        self.assertEqual(spec["args"]["path"], expected, ask)
        self.assertIs(spec["args"].get("create_only"), True, ask)
        self.assertEqual(spec["args"]["content"], "", ask)
        self.assertFalse(os.path.lexists(spec["args"]["path"]), ask)

    def test_an_imperative_ask_offers_the_named_new_file_or_refuses(self):
        checked = 0
        for ask, kind, expected in _asks(IMPERATIVE_FRAMES, self.tree):
            spec = detect_file_lifecycle_intent(ask, home=self.tree.home)
            if kind == "new":
                self._check_offer(ask, spec, expected)
            else:
                self.assertTrue(_is_refusal(spec), f"{ask!r} -> {spec!r}")
            checked += 1
        self.assertEqual(checked, len(IMPERATIVE_FRAMES) * len(VERBS)
                         * len(self.tree.placements()))
        self.assertTrue(self.tree.untouched())

    def test_a_question_frame_never_offers_any_other_path(self):
        for ask, kind, expected in _asks(QUESTION_FRAMES, self.tree):
            ask += "?"
            spec = detect_file_lifecycle_intent(ask, home=self.tree.home)
            if spec is None or _is_refusal(spec):
                continue
            self.assertEqual(kind, "new", f"{ask!r} -> {spec!r}")
            self._check_offer(ask, spec, expected)

    def test_the_reported_asks(self):
        # The system's own directories and files, on the real filesystem.
        for ask, path in (("save a file in /etc/hosts", "/etc/hosts"),
                          ("write a file in /etc/fstab", "/etc/fstab"),
                          ("save my notes in a file in /etc/hosts", "/etc/hosts"),
                          ("create a file in /etc", "/etc"),
                          ("create a file in /boot", "/boot"),
                          ("make a file in /tmp", "/tmp")):
            if not os.path.lexists(path):
                continue
            spec = detect_file_lifecycle_intent(ask)
            self.assertTrue(_is_refusal(spec), f"{ask!r} -> {spec!r}")
            self.assertIn(path, spec["refusal"])
        spec = detect_file_lifecycle_intent(
            "create a file called notes.txt in /tmp")
        if os.path.lexists("/tmp/notes.txt"):
            self.assertTrue(_is_refusal(spec), spec)
        else:
            self._check_offer("create a file called notes.txt in /tmp", spec,
                              "/tmp/notes.txt")


class TheDetectorsOtherBranches(unittest.TestCase):
    """The same class in the detector's directory and draft-save branches: a
    folder's named location is kept, and a directory is no file to save to."""

    def setUp(self):
        self.tree = _Tree()
        self.addCleanup(self.tree.close)

    def test_a_named_folder_goes_where_the_ask_places_it(self):
        spec = detect_file_lifecycle_intent(
            f"create a folder called work in {self.tree.dir}",
            home=self.tree.home)
        self.assertEqual(spec["tool"], "run_command")
        self.assertEqual(spec["display"],
                         f"mkdir -p {os.path.join(self.tree.dir, 'work')}")

    def test_a_named_folder_without_a_location_stays_at_home(self):
        spec = detect_file_lifecycle_intent("create a folder called work",
                                            home=self.tree.home)
        self.assertEqual(spec["display"],
                         f"mkdir -p {os.path.join(self.tree.home, 'work')}")

    def test_a_folder_inside_a_file_is_refused(self):
        spec = detect_file_lifecycle_intent(
            f"create a folder called work in {self.tree.file}",
            home=self.tree.home)
        self.assertTrue(_is_refusal(spec), spec)

    def test_a_draft_is_not_saved_as_a_directory(self):
        spec = detect_file_lifecycle_intent(
            f"save this to a file in {self.tree.dir}", prior_draft="THE TEXT",
            home=self.tree.home)
        self.assertTrue(_is_refusal(spec), spec)
        self.assertIn(self.tree.dir, spec["refusal"])

    def test_a_draft_saved_to_a_named_file_still_carries_its_content(self):
        target = os.path.join(self.tree.dir, "draft.md")
        spec = detect_file_lifecycle_intent(
            f"save this to {target}", prior_draft="THE TEXT",
            home=self.tree.home)
        self.assertEqual(spec["args"], {"path": target, "content": "THE TEXT"})


def _native_router():
    reg = ToolRegistry()
    reg.discover_tools()
    return ConversationRouter(
        tool_registry=reg, semantic_matcher=SemanticMatcher(embedder=None),
        llm=LLMRouter(config=None), lock_dispatch=False)


class TheRoute(unittest.TestCase):

    def setUp(self):
        self.tree = _Tree()
        self.addCleanup(self.tree.close)

    def test_a_create_at_an_existing_file_is_refused_and_nothing_is_staged(self):
        r = _native_router()
        res = r._try_file_lifecycle(f"save a file in {self.tree.file}", 0.0)
        self.assertIsNotNone(res)
        self.assertEqual(res.source, "file_lifecycle_refusal")
        self.assertIn(self.tree.file, res.text)
        self.assertIsNone(r._pending_action_offer)
        self.assertTrue(self.tree.untouched())

    def test_a_create_in_a_directory_stages_the_named_file(self):
        r = _native_router()
        res = r._try_file_lifecycle(
            f"create a file called notes.txt in {self.tree.dir}", 0.0)
        self.assertEqual(res.source, "file_lifecycle_offer")
        _cmd, tool, _orig, args = r._pending_action_offer
        self.assertEqual(tool, "write_file")
        self.assertEqual(args["path"], os.path.join(self.tree.dir, "notes.txt"))
        self.assertIs(args["create_only"], True)


class TheCreateOnlyOpen(unittest.TestCase):

    def setUp(self):
        self.tree = _Tree()
        self.addCleanup(self.tree.close)
        self.tool = WriteFileTool()

    def _create(self, path, content="hello\n"):
        return self.tool.execute({"path": path, "content": content,
                                  "create_only": True})

    def test_a_new_file_is_created(self):
        path = os.path.join(self.tree.dir, "made.txt")
        result = self._create(path)
        self.assertTrue(result.success, result.content)
        with open(path) as handle:
            self.assertEqual(handle.read(), "hello\n")

    def test_an_existing_file_is_refused_and_left_whole(self):
        result = self._create(self.tree.file, content="")
        self.assertFalse(result.success)
        self.assertFalse(result.executed)
        self.assertEqual(result.outcome, "path_refused")
        self.assertIn("already exists", result.refusal)
        self.assertTrue(self.tree.untouched())

    def test_a_directory_is_refused(self):
        result = self._create(self.tree.dir)
        self.assertFalse(result.success)
        self.assertEqual(result.outcome, "path_refused")
        self.assertIn("directory", result.refusal)

    def test_the_open_itself_is_exclusive(self):
        # The check before the open misses the file (a file that appeared in
        # between): the exclusive open still refuses it and empties nothing.
        with mock.patch.object(write_file, "_already_there", return_value=None):
            result = self._create(self.tree.file, content="")
        self.assertFalse(result.success)
        self.assertEqual(result.outcome, "path_refused")
        self.assertIn("already exists", result.refusal)
        self.assertTrue(self.tree.untouched())

    def test_a_write_without_the_flag_still_replaces_content(self):
        result = self.tool.execute({"path": self.tree.file, "content": "new\n"})
        self.assertTrue(result.success, result.content)
        with open(self.tree.file) as handle:
            self.assertEqual(handle.read(), "new\n")

    def test_the_registry_refuses_a_create_at_an_existing_path_before_any_card(self):
        # The card, if one were shown, is denied: nothing here can reach the
        # privileged runner whatever the tree under test does.
        reg = ToolRegistry()
        reg.discover_tools()
        cards = []
        result = reg.execute(
            ToolCall(name="write_file",
                     arguments={"path": self.tree.file, "content": "",
                                "create_only": True},
                     source_of_request=Provenance.USER_DIRECT),
            review_callback=lambda call, dc: cards.append(call) or "deny")
        self.assertFalse(result.executed)
        self.assertEqual(cards, [])
        self.assertTrue(self.tree.untouched())


def _call(**arguments):
    return ToolCall(name="write_file", arguments=arguments,
                    source_of_request=Provenance.USER_DIRECT)


def _console_gate_text(what: str) -> str:
    """The console's gate prompt for a card whose sentence is `what`, rendered
    by the console's own frame handler."""
    import asyncio
    from intergen.console import shell as console_shell
    from intergen.model_manager import ModelManager
    with mock.patch.object(ModelManager, "list_downloaded", return_value=[]), \
            redirect_stderr(io.StringIO()):
        sh = console_shell.ConsoleShell()
    asyncio.run(sh._process_server_message({
        "type": "gate_prompt", "tool_name": "write_file", "blocked_by": "",
        "tool_call_id": "c1", "card": {"what": what, "command": ""}}))
    return "\n".join(m.get("content", "") for m in sh._messages
                     if m.get("role") == "system")


class TheCardStatesTheAct(unittest.TestCase):

    def setUp(self):
        self.tree = _Tree()
        self.addCleanup(self.tree.close)

    def test_a_create_says_create_and_never_if_it_exists(self):
        path = os.path.join(self.tree.dir, "new.txt")
        act = describe_call(_call(path=path, content="", create_only=True))
        self.assertFalse(act.refusal)
        self.assertIn(f"Create the new file {path}", act.what)
        self.assertNotIn("if it exists", act.what)

    def test_a_create_at_an_existing_path_is_refused_before_any_card(self):
        act = describe_call(_call(path=self.tree.file, content="",
                                  create_only=True))
        self.assertEqual(act.what, "")
        self.assertIn("already exists", act.refusal)

    def test_an_existing_file_written_empty_says_it_will_be_emptied(self):
        act = describe_call(_call(path=self.tree.file, content=""))
        self.assertIn("this file exists and will be emptied", act.what)
        self.assertNotIn("if it exists", act.what)

    def test_an_existing_file_written_with_content_says_it_is_replaced(self):
        act = describe_call(_call(path=self.tree.file, content="x"))
        self.assertIn("this file exists and its content will be replaced",
                      act.what)
        self.assertNotIn("if it exists", act.what)

    def test_an_absent_path_says_it_is_a_new_file(self):
        path = os.path.join(self.tree.dir, "absent.txt")
        act = describe_call(_call(path=path, content="x"))
        self.assertIn("a new file", act.what)
        self.assertNotIn("if it exists", act.what)

    def test_the_card_and_the_console_prompt_state_the_same_act(self):
        path = os.path.join(self.tree.dir, "new.txt")
        what, _command = card_action_description(
            _call(path=path, content="", create_only=True))
        self.assertIn(f"Create the new file {path}", what)
        self.assertIn(what, _console_gate_text(what))
        what, _command = card_action_description(
            _call(path=self.tree.file, content=""))
        self.assertIn("this file exists and will be emptied", what)
        self.assertIn(what, _console_gate_text(what))


if __name__ == "__main__":
    unittest.main()
