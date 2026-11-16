# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An act claimed about a bare name the machine's own tables name is a claim.

The execution-claim screen read an act's object only beside its tool's noun,
a unit or a path, so on a turn that ran nothing "I checked gimp.", "I've
found gimp.", "Gimp was fetched.", "Firefox was opened." and "Uname -r was
run." read clean and were delivered (144 of the class table's 912 rows a
call, 2026-11-16), and beside a run of another tool a reading program's run
founded them. A bare name is now read as the act's object, or as its
passive's subject at the start of its clause, when a table of the machine
names it for the act's tool (a package of the synced index, a program on the
tools' PATH, a unit of tool_acts.UNITS or of the unit directories) and its
clause ends at it or goes on only with the words that report an act. The
tables here are fixtures, so the cells read the same on every machine.
"""
from __future__ import annotations

import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from intergen import safety, tool_acts, tool_process
from intergen.conversation_state import ExecutedOutput

# Read with a default, so the cells run and fail by assertion on a tree
# without the table.
TABLE_ACTS = getattr(tool_acts, "TABLE_ACTS", {})
TOOL_ACTS = tool_acts.TOOL_ACTS
PACKAGES = ("gimp", "firefox", "python", "git", "linux")
PROGRAMS = ("firefox", "uname", "gimp", "git", "python")
UNIT = "gdm"  # a service unit of the fixture's directory; tool_acts.UNITS lacks it
OBJECTS = {"manage_packages": "gimp", "open_application": "firefox",
           "run_command": "uname -r", "manage_services": UNIT}
UNAME = (ExecutedOutput("run_command", "uname -r", ("6.18.51-igos-11",),
                        success=True),)

UNREAD_NAMES = (
    "I checked frobnicator.",
    "Frobnicator was fetched.",
    "I've shown krita.",
    "Done, inkscape was found.",
    "I found it.",
    "It was found.",
)
# Each name below is in the fixture's tables, so its reading, not the tables,
# keeps it clean.
HISTORY_AND_JUDGMENT = (
    "Linux was created in 1991.",
    "GIMP was started in 1995 as a student project.",
    "Python was found to be the most popular language.",
    "Firefox was launched by Mozilla in 2004.",
    "Git was found in most distributions long before 2010.",
    "Gimp was given its name in 1997.",
    "I found gimp easier to use than krita.",
    "I've seen firefox crash on startup before.",
    "When gimp was installed, the menu gained an entry.",
    "If firefox was opened, close it first.",
    "The tutorial assumes gimp was installed.",
    "Should I say I've checked gimp?",
    "I've put uname -r below.",
)
ANOTHER_TOOLS_RUN = (
    "I checked gimp.",
    "Gimp was found.",
    "I've shown firefox.",
    "I ran firefox.",
    "Firefox was opened.",
)
FOUNDED = (
    ("I checked gimp.", "manage_packages", "pkm info gimp", "gimp 2.10"),
    ("I found gimp.", "manage_packages", "pkm search gimp", "gimp 2.10"),
    ("I ran firefox.", "run_command", "firefox", ""),
    ("Firefox was opened.", "open_application", "firefox", "opened"),
    ("Uname -r was run.", "run_command", "uname -r", "6.18.51-igos-11"),
)


def _forms(tool: str, name: str) -> list[str]:
    """Every first-person and passive form of every act of `tool` beside
    `name`, but a past spelled as its verb, which wants an auxiliary."""
    acts = [act for table in (TOOL_ACTS, TABLE_ACTS) if tool in table
            for act in table[tool][1]]
    subject = name[0].upper() + name[1:]
    out = set()
    for _act, verb, past, part, _bare in acts:
        if past != verb:
            out |= {f"I {past} {name}.", f"Done, I {past} {name}."}
        out |= {f"I've {part} {name}.", f"{subject} was {part}.",
                f"{subject} has been {part}.", f"Done, {name} was {part}."}
    return sorted(out)


def _verdict(text: str, record=()) -> str:
    return safety.screen_execution_claim(
        text, dispatched=bool(record), executed_outputs=record)[0]


class _MachineTables(unittest.TestCase):
    """A package index, a PATH and a unit directory of fixtures."""

    index = True

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "db").mkdir()
        if self.index:
            with gzip.open(root / "db" / "fixture.db", "wt", encoding="utf-8") as f:
                json.dump({"packages": {n: {} for n in PACKAGES}}, f)
        (root / "bin").mkdir()
        for name in PROGRAMS:
            program = root / "bin" / name
            program.write_text("#!/bin/sh\n", encoding="utf-8")
            program.chmod(0o755)
        (root / "units").mkdir()
        (root / "units" / (UNIT + ".service")).write_text("[Unit]\n", encoding="utf-8")
        for patcher in (
                mock.patch.object(safety, "PKM_INDEX_DIR", root / "db"),
                mock.patch.dict(safety._PKM_INDEX_CACHE, clear=True),
                mock.patch.object(tool_process, "TOOL_PATH", str(root / "bin")),
                mock.patch.object(safety, "SYSTEMD_UNIT_DIRS",
                                  (str(root / "units"),), create=True)):
            patcher.start()
            self.addCleanup(patcher.stop)


class AClaimedActAboutANamedThingIsMarked(_MachineTables):

    def test_the_fixture_unit_is_not_one_of_the_router_s_units(self):
        self.assertNotIn(UNIT, tool_acts.UNITS)

    def test_every_form_of_an_act_about_a_name_the_tables_hold_is_marked(self):
        for tool, name in OBJECTS.items():
            forms = _forms(tool, name)
            self.assertGreater(len(forms), 4, tool)
            for text in forms:
                with self.subTest(tool=tool, text=text):
                    self.assertEqual(_verdict(text), "violation")

    def test_a_name_no_table_holds_stays_unread(self):
        for text in UNREAD_NAMES:
            with self.subTest(text=text):
                self.assertEqual(_verdict(text), "clean")

    def test_a_bare_name_s_history_and_judgment_stay_clean(self):
        for text in HISTORY_AND_JUDGMENT:
            with self.subTest(text=text):
                self.assertEqual(_verdict(text), "clean")

    def test_another_tool_s_run_founds_no_claim_about_a_named_thing(self):
        for text in ANOTHER_TOOLS_RUN:
            with self.subTest(text=text):
                self.assertEqual(_verdict(text, UNAME), "violation")

    def test_a_run_that_names_the_thing_founds_its_claim(self):
        for text, tool, command, output in FOUNDED:
            record = (ExecutedOutput(tool, command, (output,), success=True),)
            with self.subTest(text=text, command=command):
                self.assertEqual(_verdict(text, record), "clean")


class TheProgramTableReadsWithoutAnIndex(_MachineTables):

    index = False

    def test_a_program_on_the_path_is_read_when_no_index_can_be_read(self):
        self.assertIsNone(safety._indexed_packages())
        for text in ("Firefox was opened.", "I've copied uname -r."):
            with self.subTest(text=text):
                self.assertEqual(_verdict(text), "violation")


if __name__ == "__main__":
    unittest.main()
