# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A tool result rebuilt from another states whether the act ran and why not.

tool_limits.compress_tool_result rebuilt a result for a deep call chain from
four of its fields (the call id, the name, the shortened content and success),
so a blocked or refused result would have come back as one that ran: the
decision fields (blocked, executed, denied_by_user, outcome, refusal) were
left at their defaults. Nothing called it, and a path that would hide a
refusal is removed rather than left to be wired in.

What is pinned here: the compressor is gone, and every ToolResult the tree
builds from another result's or call's fields names its decision fields
itself; the reading finds the compressor's own shape.
"""

from __future__ import annotations

import ast
import pathlib
import unittest

from intergen import tool_limits

DECISION_FIELDS = {"blocked", "executed", "denied_by_user", "outcome", "refusal"}
ROOT = pathlib.Path(tool_limits.__file__).resolve().parent

# The removed compressor's own construction, for the reading's true positive.
COMPRESSOR = '''
def compress_tool_result(result, call_depth):
    return ToolResult(
        call_id=result.call_id,
        name=result.name,
        content=compressed,
        success=result.success,
    )
'''


# The fields a result has and a call does not: copying one of them from the
# object whose call id the new result takes shows it rebuilds that result.
RESULT_ONLY_FIELDS = {"content", "success", "model_summary", "image_data",
                      "effective_provenance"} | DECISION_FIELDS


def _rebuilds(source):
    """(line, keywords) of every ToolResult(...) that takes another result's
    call id and copies one of that result's own fields."""
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if getattr(func, "id", getattr(func, "attr", None)) != "ToolResult":
            continue
        kws = {k.arg: k.value for k in node.keywords if k.arg}
        cid = kws.get("call_id")
        if not (isinstance(cid, ast.Attribute) and cid.attr == "call_id"
                and isinstance(cid.value, ast.Name)):
            continue
        owner = cid.value.id
        if any(isinstance(v, ast.Attribute) and v.attr in RESULT_ONLY_FIELDS
               and isinstance(v.value, ast.Name) and v.value.id == owner
               for v in ast.walk(node)):
            yield node.lineno, set(kws)


class TheDeadCompressorIsGoneTests(unittest.TestCase):

    def test_tool_limits_has_no_compressor(self):
        self.assertFalse(hasattr(tool_limits, "compress_tool_result"))
        self.assertFalse(hasattr(tool_limits, "MAX_TOOL_RESULT_CHARS_DEEP_CHAIN"))

    def test_the_reading_finds_the_compressors_shape(self):
        found = list(_rebuilds(COMPRESSOR))
        self.assertEqual(len(found), 1)
        self.assertFalse(found[0][1] & DECISION_FIELDS)

    def test_every_rebuild_names_its_decision(self):
        read = 0
        for path in sorted(ROOT.rglob("*.py")):
            rel = path.relative_to(ROOT)
            if "tests" in rel.parts:
                continue
            read += 1
            for line, keywords in _rebuilds(path.read_text(encoding="utf-8")):
                with self.subTest(f"{rel}:{line}"):
                    self.assertTrue(keywords & DECISION_FIELDS, sorted(keywords))
        self.assertGreater(read, 100)  # the tree's modules, not an empty glob


if __name__ == "__main__":
    unittest.main()
