# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A command line is read whatever shape its arguments take.

A line of a fenced block, or a line of its own, was read as a command only
when every argument on it was command-shaped and there were at most six. One
quoted file name, a ~ path, a $ variable, a glob, a trailing comma, a
parenthesis or a seventh word, and the line was never read: an invented
subcommand or option behind it was served as checked (a small model's
`pkm open -t text "menu.txt"` in a fenced block, where pkm has no open). The
same rule hid lines from the request-fit readers, of the served reply and of
the person's question. Every argument is now one opaque word, only the
subcommand and option positions are judged, and a longer line is read for its
first words.

The matrix is the enumeration's: every tool of the surface, each way a reply
presents a command, each argument shape, and every row beside its control,
the same text with a plain word in the shaped argument's place. A row whose
control is read is read with its shape, to the same verdict. A line whose
words are prose stays prose.
"""
from __future__ import annotations

import unittest

from intergen import router, safety

SHAPES = {"double-quoted": '"menu.txt"', "single-quoted": "'menu.txt'",
          "home path": "~/Downloads", "variable": "$HOME/notes",
          "braced variable": "${HOME}/notes", "glob star": "*.txt",
          "glob question": "file?.txt", "glob class": "file[12].txt",
          "trailing comma": "notes.txt,", "parenthesis": "(notes)",
          "backslash": "my\\ notes", "quoted option value": '--title="my notes"',
          "url": "https://example.org/x", "command substitution": "$(date)",
          "percent": "50%", "unicode": "café", "apostrophe": "it's",
          "seven words": "a b c d e f g", "redirect": "2>/dev/null"}
WRAPS = {"fenced": "Use this:\n\n```bash\n{c}\n```",
         "fenced untagged": "Use this:\n\n```\n{c}\n```",
         "own line": "Use this:\n\n{c}",
         "inline span": "You can run `{c}` for that.",
         "lead": "Run {c} for that.",
         "fenced pipe": "Use this:\n\n```bash\n{c} | sort\n```",
         "inline pipe": "You can run `{c} | sort` for that.",
         "fenced and-chain": "Use this:\n\n```bash\n{c} && echo done\n```"}
# The enumeration's second set: fewer shapes, the three wraps a line is read in.
SHAPES_B = ('"menu.txt"', "'menu.txt'", "~/Downloads", "$HOME/notes", "*.txt",
            "notes.txt,", "(notes)", "a b c d e f g", "2>/dev/null")
WRAPS_B = {name: WRAPS[name] for name in ("fenced", "own line", "inline span")}

# Served on the 2B at the pin, clean there: neither open nor new is a pkm
# subcommand.
SERVED = ("You can cook a delicious stir-fry with your editor set to vim. For "
          "example, you might use the following commands to open a new file:\n\n"
          "```bash\npkm open -t text \"menu.txt\"\n```\n\nOr if you want to "
          "create a new file:\n\n```bash\npkm new -t text \"menu.txt\"\n```")
# Served on the 9B: prose that opens with the tool's name, which a reader that
# took any word as an argument read as the subcommand "—".
PROSE = "pkm — it installs, removes, queries, and verifies every installed package."


def _screen(text):
    return safety.screen_capability_claim(text)


class EveryShapeIsReadAsItsControl(unittest.TestCase):

    def _rows(self, template, shapes, wraps, read):
        """Each (wrap, shape) of `template` whose control `read` reads."""
        checked = 0
        for wrap_name, wrap in wraps.items():
            control = _screen(wrap.format(c=template.format(a="notes")))
            if not read(control):
                continue
            for shape in shapes:
                with self.subTest(template=template, wrap=wrap_name, shape=shape):
                    shaped = _screen(wrap.format(c=template.format(a=shape)))
                    if control[0] == "violation":
                        self.assertEqual(shaped, control)
                    else:
                        self.assertEqual(shaped[0], control[0], shaped)
                checked += 1
        return checked

    def test_an_invented_subcommand_behind_any_shape(self):
        read = lambda v: v[0] == "violation"  # noqa: E731
        checked = sum(self._rows(tool + " frobnicate {a}", SHAPES.values(), WRAPS, read)
                      for tool in sorted(safety._tool_surface()))
        self.assertGreater(checked, 0)

    def test_an_unverifiable_tool_behind_any_shape(self):
        read = lambda v: v[0] == "unverifiable"  # noqa: E731
        tools = [t for t in sorted(safety._tool_surface()) if t.startswith("igos-install-")]
        self.assertTrue(tools)
        for tool in tools:
            self.assertTrue(self._rows(tool + " frobnicate {a}", SHAPES_B, WRAPS_B, read), tool)

    def test_an_invented_option_behind_any_shape(self):
        read = lambda v: v[0] == "violation"  # noqa: E731
        for template in ("pkm --frobnicate {a}", "forge --frobnicate {a}",
                         "intergen --frobnicate {a}",
                         "igos-game-window-density --frobnicate {a}",
                         "pkm install --frobnicate {a}", "pkm search --frobnicate {a}"):
            self.assertTrue(self._rows(template, SHAPES_B, WRAPS_B, read), template)

    def test_the_served_reply_is_stopped(self):
        self.assertEqual(_screen(SERVED), ("violation", "pkm open"))

    def test_prose_that_opens_with_a_tool_stays_prose(self):
        for text in (PROSE, "Here is what it is for:\n\n" + PROSE,
                     "pkm is a package manager, not a file tool.",
                     "pkm and forge are the tools here."):
            with self.subTest(text=text):
                self.assertEqual(_screen(text), ("clean", None))


class TheRequestFitReadersReadEveryShape(unittest.TestCase):

    def test_the_served_replys_commands(self):
        for template in ("pkm remove {a}", "du -sh {a}"):
            tool = template.split()[0]
            for wrap_name, wrap in WRAPS_B.items():
                found = lambda a: [c for c in router._request_fit_commands(  # noqa: E731
                    wrap.format(c=template.format(a=a))) if c[0] == tool]
                self.assertTrue(found("notes"), (template, wrap_name))
                for shape in SHAPES_B:
                    with self.subTest(template=template, wrap=wrap_name, shape=shape):
                        self.assertTrue(found(shape))

    def test_the_persons_question(self):
        for question in ("pkm install {a}", "please run `pkm install {a}`",
                         "pkm install {a} please"):
            control = router._request_fit_parts_from_readers(question.format(a="notes"))
            self.assertIsNotNone(control, question)
            for shape in SHAPES_B:
                with self.subTest(question=question, shape=shape):
                    parts = router._request_fit_parts_from_readers(question.format(a=shape))
                    self.assertIsNotNone(parts)
                    self.assertEqual(parts[1], control[1])


if __name__ == "__main__":
    unittest.main()
