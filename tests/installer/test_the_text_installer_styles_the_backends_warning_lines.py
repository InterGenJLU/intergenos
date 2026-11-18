# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The text installer styles every progress line the backend writes as a
warning as a warning.

run_install writes a non-fatal problem to the progress stream as
"warning: <text>". The text installer used to style a phase line as a warning
only when it held "WARN" or "failed", and the backend writes neither form, so
most of those lines printed as an ordinary step or a ✓.

This case reads every progress line installer/backend/install.py can write
that begins "warning: ", by its syntax tree (each interpolated value as {}),
sends each through the real run_declarative's progress callback, and asserts
each prints once as a warning, with its phase, in the backend's own words.
"""

import ast
import io
import unittest
from pathlib import Path
from unittest import mock

from installer.backend import disks, secureboot
from installer.backend import install as backend_install
from installer.backend.install import InstallResult
from installer.frontend import tui

PREFIX = "warning: "
#: Every progress line install.py writes that begins with PREFIX, counted on
#: this tree: fourteen beside an appended warning, and the checksum
#: reconcile's note.
WARNING_LINES = 15
CFG = {"locale": "en_US.UTF-8", "timezone": "UTC", "hostname": "testbox",
       "package_groups": ["core"]}


def _parents(tree):
    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node
    return parents


def _assignments(name, scope):
    return [
        n.value for n in ast.walk(scope)
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == name.id for t in n.targets)
        and n.lineno < name.lineno
    ]


def _templates(node, scope):
    """Every text a string expression can take, each interpolated value as
    {}; a name gives every text assigned to it earlier in its function."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.JoinedStr):
        parts = [["{}"] if isinstance(p, ast.FormattedValue) else [p.value]
                 for p in node.values]
        if (len(node.values) == 2
                and isinstance(node.values[0], ast.Constant)
                and isinstance(node.values[1], ast.FormattedValue)
                and isinstance(node.values[1].value, ast.Name)):
            # f"warning: {msg}": the text is what msg was last given
            name = node.values[1].value
            given = [n for n in ast.walk(scope)
                     if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == name.id
                             for t in n.targets)
                     and n.lineno < name.lineno]
            if given:
                last = max(given, key=lambda n: n.lineno)
                return [node.values[0].value + t
                        for t in _templates(last.value, scope)]
        return ["".join(p[0] for p in parts)]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = (_templates(node.left, scope)
                if isinstance(node.left, (ast.Constant, ast.JoinedStr, ast.BinOp))
                else ["{}"])
        right = (_templates(node.right, scope)
                 if isinstance(node.right, (ast.Constant, ast.JoinedStr, ast.BinOp))
                 else ["{}"])
        return [a + b for a in left for b in right]
    if isinstance(node, ast.Name):
        return [t for value in _assignments(node, scope)
                for t in _templates(value, scope)]
    return []


def warning_lines():
    """(phase, idx, message) for every _emit(...) in install.py whose message
    can begin with PREFIX."""
    tree = ast.parse(Path(backend_install.__file__).read_text(encoding="utf-8"))
    parents = _parents(tree)
    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "_emit" and len(node.args) == 3):
            continue
        scope = node
        while not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
            scope = parents[scope]
        for text in _templates(node.args[2], scope):
            if text.startswith(PREFIX):
                # a warning line's phase is a module constant and its index
                # a literal; anything else fails here, by its line
                phase = getattr(backend_install, node.args[0].id)
                found.append((phase, node.args[1].value, text))
    return found


def printed(progress_lines):
    stream = io.StringIO()
    reporter = tui._ForgeReporter(out=stream, err=stream)

    def run_install(*_args, progress_callback=None, **_kwargs):
        for phase, idx, message in progress_lines:
            progress_callback(phase, idx, len(backend_install.PHASE_ORDER),
                              message)
        return InstallResult(success=True, phase_completed="cleanup")

    with mock.patch.object(tui, "_reporter", reporter), \
         mock.patch.object(tui, "_load_yaml", return_value=CFG), \
         mock.patch.object(tui, "_build_verify_config_if_present",
                           return_value=None), \
         mock.patch.object(backend_install, "run_install", run_install), \
         mock.patch.object(disks, "live_media_kind", return_value=None), \
         mock.patch.object(secureboot, "allows_mok_enrollment",
                           return_value=False):
        tui.run_declarative("/nonexistent/install.yaml", {"disk": "/dev/vdz"},
                            None, None, False)
    return [line.split("] ", 1)[1] for line in stream.getvalue().splitlines()]


class TestEveryWarningLineIsStyledAsAWarning(unittest.TestCase):

    def test_the_reader_finds_every_warning_line(self):
        found = warning_lines()
        self.assertEqual(
            len(found), WARNING_LINES,
            "a warning line was added to or removed from install.py: count "
            "it here\n" + "\n".join(m for _p, _i, m in found),
        )

    def test_each_prints_once_as_a_warning_in_the_backends_words(self):
        found = warning_lines()
        lines = printed(found)
        unstyled = [
            message for phase, _idx, message in found
            if lines.count(f"⚠ warning: {phase}: {message[len(PREFIX):]}") != 1
        ]
        self.assertEqual(unstyled, [], "\n".join(lines))

    def test_an_ordinary_phase_line_is_not_styled_as_a_warning(self):
        phase = backend_install.PHASE_SERVICES
        idx = backend_install.PHASE_ORDER.index(phase)
        lines = printed([(phase, idx, "enabling services")])
        self.assertIn(f"{phase}:".ljust(tui._LABEL_WIDTH) + " enabling services",
                      lines)
        self.assertNotIn(f"⚠ warning: {phase}: enabling services", lines)


if __name__ == "__main__":
    unittest.main()
