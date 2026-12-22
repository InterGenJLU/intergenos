# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""No line a person reads says "this turn".

"This turn" is the program's own word for one exchange, from its records and
its notes to the model; a person reading an answer has no use for it ("I
haven't read that from this machine on this turn", "This turn has stopped.").
The lines a person reads say it as a person would: from this machine, nothing
has run yet, this request. Every string literal of the package's own modules
is read, docstrings left out; a literal that says "this turn" stands only in a
logging call or under one of the names below, each a text no person is served.
"""
from __future__ import annotations

import ast
from pathlib import Path
import unittest

PACKAGE = Path(__file__).resolve().parent.parent
_LOGGING_CALLS = frozenset({"debug", "info", "warning", "warn", "error",
                            "exception", "critical", "log"})

# The notes to the model: corrective and grounding text the model is handed.
NOTES_TO_THE_MODEL = frozenset({
    ("llm.py", "_TOOLLESS_MODIFIER_RULES"),
    ("persona.py", "LOCAL_STATE_CORRECTION"),
    ("persona.py", "LOCAL_STATE_CORRECTION_WITH_TOOLS"),
    ("router.py", "_PREVENTIVE_GROUNDING_NOTE"),
    ("router.py", "_screen_and_correct_request_fit"),
    ("router.py", "_regenerate_without_claim"),
    ("safety.py", "model_offer_correction_note"),
    ("safety.py", "claimed_reach_correction_note"),
    ("safety.py", "local_state_correction_note"),
})
# The records: the audit record of a held call, the command that prints the
# audit record, and the reason a routing claim gives in the trace.
RECORDS = frozenset({
    ("tool_registry.py", "SEARCH_NOT_ASKED_SUMMARY"),
    ("cli.py", "cmd_tool_log"),
    ("router.py", "_claim_state_cache"),
})


def literals_saying_this_turn(source: str, filename: str):
    """(file, name, line, text) for each string literal of `source` that says
    "this turn" outside a docstring and a logging call; the name is the
    function it stands in, else the name an assignment binds it to."""
    tree = ast.parse(source)
    parent = {child: node for node in ast.walk(tree)
              for child in ast.iter_child_nodes(node)}

    def is_docstring(node):
        holder = parent.get(node)
        owner = parent.get(holder)
        return (isinstance(holder, ast.Expr)
                and isinstance(owner, (ast.Module, ast.FunctionDef,
                                       ast.AsyncFunctionDef, ast.ClassDef))
                and owner.body[0] is holder)

    def name_and_logged(node):
        bound, logged = None, False
        while node in parent:
            node = parent[node]
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in _LOGGING_CALLS):
                logged = True
            if bound is None and isinstance(node, (ast.Assign, ast.AnnAssign)):
                target = node.targets[0] if isinstance(node, ast.Assign) else node.target
                bound = getattr(target, "id", None) or getattr(target, "attr", None)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return node.name, logged
        return bound, logged

    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            text = "".join(v.value if isinstance(v, ast.Constant) else "{}"
                           for v in node.values)
        elif (isinstance(node, ast.Constant) and isinstance(node.value, str)
              and not isinstance(parent.get(node), ast.JoinedStr)
              and not is_docstring(node)):
            text = node.value
        else:
            continue
        if "this turn" in text.lower():
            name, logged = name_and_logged(node)
            if not logged:
                found.append((filename, name, node.lineno, text))
    return found


def _package_literals():
    out = []
    for path in sorted(PACKAGE.rglob("*.py")):
        if "tests" in path.relative_to(PACKAGE).parts:
            continue
        out.extend(literals_saying_this_turn(path.read_text(encoding="utf-8"),
                                             path.name))
    return out


class NoLineAPersonReadsSaysThisTurn(unittest.TestCase):

    def test_the_reader_finds_a_line_that_says_it(self):
        planted = ('def stopped():\n    """This turn is the docstring\'s."""\n'
                   '    logger.info("this turn is a log line\'s")\n'
                   '    return "This turn has stopped."\n')
        self.assertEqual(literals_saying_this_turn(planted, "planted.py"),
                         [("planted.py", "stopped", 4, "This turn has stopped.")])

    def test_only_a_note_to_the_model_or_a_record_says_it(self):
        allowed = NOTES_TO_THE_MODEL | RECORDS
        found = _package_literals()
        served = [row for row in found if (row[0], row[1]) not in allowed]
        self.assertEqual(served, [])
        # Every name excused still holds such a literal: a name whose text no
        # longer says it is taken off the list rather than left to excuse a
        # later one.
        self.assertEqual({(row[0], row[1]) for row in found} & allowed, allowed)

    def test_the_pages_own_controls_do_not_say_it(self):
        page = (PACKAGE / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="btn-stop"', page)
        self.assertNotIn("this turn", page.lower())


if __name__ == "__main__":
    unittest.main()
