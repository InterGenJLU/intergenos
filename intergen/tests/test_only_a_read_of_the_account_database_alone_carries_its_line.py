# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Only a read of the account database, and of nothing beside it, carries the
database's line.

THE DEFECT, read on the tree. tool_process.reads_the_account_database said a
command read the account database when any of its operands was /etc/passwd or
/etc/group, so a command that printed another file beside them was told as the
database's record, the namespace's view of that file included: cat /etc/passwd
/proc/self/status (a status whose 65534 is the namespace's), grep /etc/passwd
/var/log/app.log (whose first operand is grep's pattern, not a file), grep -f
/etc/passwd /var/log/app.log (whose -f names the file of patterns). And read_file
and analyze_file never asked: /etc/group read through either carried the
namespace's line (tool_process.NAMESPACE_FACT), which is false of the
database's own record, where nogroup is the group of that name.

THE RULE these cells hold: cat, grep, head and tail read the database when every
file they print is /etc/passwd or /etc/group, read from their arguments as the
tools read them (an option's value is never a file; grep's first operand is its
pattern unless -e or -f gives one); id and groups given a name and getent's
passwd, group and initgroups databases read it as before; read_file and
analyze_file reading either file carry ACCOUNT_DATABASE_FACT
(tool_process.fact_for_a_file_read), and any other file the namespace's line
where it applies.

The commands' results are built through run_command with its service stood in,
as the account database's own unit builds them
(test_a_question_about_the_persons_own_account_reads_the_account_database); the
files are this machine's own /etc/passwd and /etc/group, read with the daemon's
namespace stood in for.
"""
from __future__ import annotations

import unittest
from unittest import mock

from intergen import tool_process
from intergen.tests.test_a_question_about_the_persons_own_account_reads_the_account_database import (  # noqa: E501
    _ran)
from intergen.tools.analyze_file import AnalyzeFileTool
from intergen.tools.read_file import ReadFileTool


# ── the cells: red before the correction ────────────────────────────────────

class OnlyARecordOfTheDatabaseCarriesItsLine(unittest.TestCase):

    def test_a_command_that_reads_more_than_the_database_keeps_the_namespace_line(self) -> None:
        status = "Name:\tcat\nUid:\t1000\t1000\t1000\t1000\nGid:\t65534\t65534\t65534\t65534\n"
        for command in ("cat /etc/passwd /proc/self/status",
                        "grep /etc/passwd /var/log/app.log",
                        "grep -f /etc/passwd /var/log/app.log",
                        "cat /etc/group notes.txt",
                        "grep -r nogroup /etc"):
            with self.subTest(command=command):
                self.assertFalse(tool_process.reads_the_account_database(command))
                result = _ran(command, status)
                self.assertTrue(result.executed, result.content)
                content = result.content
                self.assertTrue(content.endswith(tool_process.NAMESPACE_FACT), content)
                self.assertNotIn(tool_process.ACCOUNT_DATABASE_FACT, content)

    def test_a_read_of_the_database_alone_carries_its_line(self) -> None:
        for command in ("cat /etc/passwd", "cat /etc/passwd /etc/group",
                        "grep ^person: /etc/passwd", "grep -A2 wheel /etc/group",
                        "grep -e person -e wheel /etc/passwd /etc/group",
                        "head -n 5 /etc/group", "tail -n +3 /etc/group", "head -5 /etc/passwd",
                        "id person", "groups person", "getent group wheel"):
            with self.subTest(command=command):
                self.assertTrue(tool_process.reads_the_account_database(command))
                result = _ran(command, "nogroup:x:65534:\n")
                self.assertTrue(result.executed, result.content)
                content = result.content
                self.assertTrue(content.endswith(tool_process.ACCOUNT_DATABASE_FACT), content)
                self.assertNotIn(tool_process.NAMESPACE_FACT, content)

    def test_read_file_of_either_file_carries_the_databases_line(self) -> None:
        with mock.patch.object(tool_process, "hides_other_owners", return_value=True):
            for path in tool_process.ACCOUNT_DATABASE_FILES:
                with self.subTest(path=path):
                    result = ReadFileTool().execute({"path": path})
                    self.assertTrue(result.success, result.content)
                    self.assertTrue(
                        result.content.endswith(tool_process.ACCOUNT_DATABASE_FACT),
                        result.content[-300:])
                    self.assertNotIn(tool_process.NAMESPACE_FACT, result.content)
                    # The model reads the content whole, or a summary that
                    # keeps the line after it.
                    self.assertTrue(
                        result.model_summary is None
                        or result.model_summary.endswith(
                            tool_process.ACCOUNT_DATABASE_FACT))

    def test_analyze_file_of_either_file_hands_the_model_the_databases_line(self) -> None:
        prompts: list[str] = []
        tool = AnalyzeFileTool()
        with mock.patch.object(tool_process, "hides_other_owners", return_value=True), \
                mock.patch.object(tool, "_call_llm",
                                  side_effect=lambda prompt, **kwargs: prompts.append(prompt) or "ok"):
            for path in tool_process.ACCOUNT_DATABASE_FILES:
                with self.subTest(path=path):
                    prompts.clear()
                    tool.execute({"path": path, "question": "who is in wheel?"})
                    self.assertEqual(len(prompts), 1)
                    self.assertIn(tool_process.ACCOUNT_DATABASE_FACT, prompts[0])
                    self.assertNotIn(tool_process.NAMESPACE_FACT, prompts[0])


# ── the controls: green at both ends ────────────────────────────────────────

class WhatIsNotTheDatabasesStaysAsItWas(unittest.TestCase):

    def test_a_status_read_keeps_the_namespace_line(self) -> None:
        status = "Name:\tcat\nGid:\t65534\t65534\t65534\t65534\n"
        result = _ran("cat /proc/self/status", status)
        self.assertTrue(result.executed, result.content)
        content = result.content
        self.assertTrue(content.endswith(tool_process.NAMESPACE_FACT), content)

    def test_a_bare_id_keeps_the_namespace_line(self) -> None:
        self.assertFalse(tool_process.reads_the_account_database("id -Gn"))
        result = _ran("id -Gn", "person nogroup\n")
        self.assertTrue(result.executed, result.content)
        content = result.content
        self.assertTrue(content.endswith(tool_process.NAMESPACE_FACT), content)


if __name__ == "__main__":
    unittest.main()
