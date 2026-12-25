# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A command that names the home folder by ~ reads the home folder.

The run tool splits a command into words and starts it without a shell, and
nothing put the home folder in the place of ~. "run cat ~/notes.txt" handed cat
the characters ~/notes.txt, and the person was told that a file they have does
not exist; an approved "rm ~/old.txt" removed nothing. The file tools
(read_file, analyze_file, write_file) read the same path as the home folder's.

A word that is ~ or begins with ~/, and is not quoted, is now the home folder
from the moment the registry is handed the call: the classifier, the card, the
record and the run read one path (tool_registry.with_home_folder). ~name, a
quoted ~ and a ~ inside a word stay as typed.
"""
import os
import shlex
import subprocess
import unittest
from unittest import mock

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import SafetyTier, ToolCall, ToolResult
from intergen.safety import classify_command
from intergen.tests.test_a_model_run_on_the_panel_meets_the_routers_gate import _Panel
from intergen.tests.test_the_tool_route_reads_the_text_as_typed import _Turns
from intergen.tool_registry import ToolRegistry, describe_call

HOME = "/home/someone"


def _call(command):
    return ToolCall(name="run_command", arguments={"command": command},
                    call_id="t-1", source_of_request=Provenance.USER_DIRECT)


class _Registry:
    """The real registry with the run tool's process a recorder: the words each
    run hands to it, and the cards shown before."""

    def __init__(self):
        self.ran, self.cards = [], []
        self.registry = ToolRegistry()
        self.registry.discover_tools()

        def execute(arguments):
            self.ran.append(shlex.split(arguments["command"]))
            return ToolResult(call_id="", name="run_command", content="(ran)", success=True)
        self.registry.get_tool("run_command").execute = execute

    def run(self, command):
        def card(call, _decision, *_a, **_k):
            self.cards.append(describe_call(call).command_line)
            return "allow_once"
        return self.registry.execute(_call(command), review_callback=card)


class AHomePathInARunIsThePersonsHome(unittest.TestCase):
    def setUp(self):
        for patcher in (mock.patch.dict(os.environ, {"HOME": HOME}),
                        mock.patch("intergen.wiki_retrieval.WikiRetrieval", lambda *a, **k: None),
                        mock.patch("subprocess.Popen", side_effect=OSError("no child process here"))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_program_is_handed_the_path_in_the_home_folder(self):
        for command, words, cards in (
                ("cat ~/notes.txt", ["cat", f"{HOME}/notes.txt"], []),
                ("ls -1 ~/judge-output-fixture", ["ls", "-1", f"{HOME}/judge-output-fixture"], []),
                ("wc -w ~/Documents/Draft.txt", ["wc", "-w", f"{HOME}/Documents/Draft.txt"], []),
                ("ls -lt ~", ["ls", "-lt", HOME], []),
                ("du -sh ~/", ["du", "-sh", f"{HOME}/"], []),
                # A word that is quoted in part is outside the one grammar that goes
                # without a card (safety._fits): it asks, and shows the path it starts with.
                ('cat ~/"My Files"/a ~/b', ["cat", f"{HOME}/My Files/a", f"{HOME}/b"],
                 [f"/usr/bin/cat '{HOME}/My Files/a' {HOME}/b"])):
            with self.subTest(command=command):
                here = _Registry()
                self.assertTrue(here.run(command).success)
                self.assertEqual((here.ran, here.cards), ([words], cards))

    def test_every_other_tilde_stays_as_typed(self):
        for command in ("ls ~someone", "ls '~/a'", 'ls "~/a"', "ls \\~/a", "ls a~/b", "ls ~*",
                        "echo a~", "ls --directory=~/a", 'ls ~"/a"'):
            with self.subTest(command=command):
                here = _Registry()
                here.run(command)
                self.assertEqual(here.ran, [shlex.split(command)])

    def test_the_card_names_the_path_that_is_acted_on(self):
        for command, act in (("rm ~/old.txt", f"rm {HOME}/old.txt"),
                             ("mkdir ~/new", f"mkdir {HOME}/new"),
                             ("mv ~/a ~/b", f"mv {HOME}/a {HOME}/b")):
            with self.subTest(command=command):
                here = _Registry()
                here.run(command)
                self.assertEqual(here.ran, [shlex.split(act)])
                self.assertEqual(len(here.cards), 1)
                self.assertTrue(here.cards[0].endswith("/" + act), here.cards)

    def test_the_whole_home_and_the_protected_paths_stay_refused(self):
        for command in ("rm -rf ~", "rm -rf ~/", "rm -rf ~/*", "rm -r ~", "find ~ -delete", "mv ~ x",
                        "chmod -R 777 ~", "cp a ~/.config/intergen/web-token", "sudo rm -rf ~"):
            with self.subTest(command=command):
                here = _Registry()
                result = here.run(command)
                self.assertEqual((here.ran, here.cards), ([], []))
                self.assertFalse(result.executed)
                self.assertTrue(result.blocked or result.outcome == "secret_refused", result)

    def test_a_command_gets_one_verdict_in_both_spellings(self):
        for command in ("rm -rf {}", "rm {}/x", "cat {}/x", "chmod 777 {}/x", "ln -s {}/a {}/b", "tee {}/x",
                        "shred {}/x", "dd if=/dev/zero of={}/x", "rsync -a x {}/y", "tar xf {}/a.tar -C {}"):
            with self.subTest(command=command):
                self.assertIs(classify_command(command.replace("{}", "~")),
                              classify_command(command.replace("{}", HOME)))

    def test_on_the_bus_and_on_the_panel(self):
        for command in ("cat ~/notes.txt", "head -3 ~/list.txt", "ls ~"):
            turn, ran = f"what is the output of {command}", command.replace("~", HOME)
            bus = _Turns(locked=False, command=command)
            bus.route(turn)
            with self.subTest(command=command):
                self.assertEqual(bus.runs, [ran])
                self.assertEqual(_Panel(turn, _call(command)).runs, [ran])
        typed = _Turns(locked=True)
        typed.route("run cat ~/notes.txt")
        self.assertEqual(typed.runs, [f"cat {HOME}/notes.txt"])


if __name__ == "__main__":
    unittest.main()
