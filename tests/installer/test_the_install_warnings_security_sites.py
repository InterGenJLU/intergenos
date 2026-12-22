# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The one classifier both final screens read finds exactly the six
security-relevant warnings the install can record.

run_install records a non-fatal problem as a plain string on
InstallResult.warnings; the strings carry no category. Six of them leave the
installed system less safe than the person chose, and each needs the person to
act: an SSH public key refused, SSH password authentication left on where a key
was given, earlier Machine Owner Keys still trusted, a MOK enrollment not
queued, a test account left on the target, and a failed scrub of those
accounts. installer/frontend/install_warnings.py recognises the six by the words
each begins with, and the graphical Done page and the text installer's summary
both list them first.

This case reads every place installer/backend/install.py appends a warning, by
its syntax tree, renders each one's text with every interpolated value as {},
and fails unless exactly the six classify as security-relevant. A site that is
added or removed fails the count, so a new warning is classified when it is
written, never by default.
"""

import ast
import unittest
from pathlib import Path

from installer.backend import install
from installer.frontend import install_warnings

#: The six security-relevant sites, as their text reads with each
#: interpolated value as {}.
SECURITY_SITES = {
    "SSH public key not installed — {}",
    "no usable SSH public key was installed, so password authentication is "
    "still enabled for SSH",
    "retiring earlier Machine Owner Keys did not happen ({}: {}); nothing was "
    "removed and the machine still trusts them",
    "MOK enrollment queueing failed ({}: {}); the installed system starts only "
    "while Secure Boot is off — start it that way and enroll the key with: "
    "sudo mokutil --import {}",
    "LFS test account(s) {} could not be removed from the target",
    "test-account scrub failed ({}: {})",
}

#: Every place install.py appends a warning, counted on this tree (the checksum
#: reconcile's is one of them, and not one of the six above).
APPEND_SITES = 20


def _parents(tree):
    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node
    return parents


def _enclosing_function(node, parents):
    while node in parents:
        node = parents[node]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return node
    raise AssertionError(f"line {node.lineno}: no enclosing function")


def _last_assignment(name, scope):
    """The nearest assignment to name before its use, in the same function."""
    found = [
        n for n in ast.walk(scope)
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == name.id for t in n.targets)
        and n.lineno < name.lineno
    ]
    if not found:
        raise AssertionError(f"line {name.lineno}: {name.id} is never assigned")
    return max(found, key=lambda n: n.lineno).value


def template(node, scope):
    """The text of a string expression, each interpolated value as {}."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(
            "{}" if isinstance(part, ast.FormattedValue) else part.value
            for part in node.values
        )
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return "".join(
            template(side, scope)
            if isinstance(side, (ast.Constant, ast.JoinedStr, ast.BinOp))
            else "{}"
            for side in (node.left, node.right)
        )
    if isinstance(node, ast.Name):
        return template(_last_assignment(node, scope), scope)
    raise AssertionError(
        f"line {node.lineno}: a warning this reader cannot render: "
        f"{ast.dump(node)[:200]}")


def append_sites():
    """(line, text) for every <result>.warnings.append(<text>) in install.py."""
    tree = ast.parse(Path(install.__file__).read_text(encoding="utf-8"))
    parents = _parents(tree)
    sites = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "append"
                and isinstance(node.func.value, ast.Attribute)
                and node.func.value.attr == "warnings"):
            assert len(node.args) == 1, node.lineno
            scope = _enclosing_function(node, parents)
            sites.append((node.lineno, template(node.args[0], scope)))
    return sorted(sites)


class TestTheSixSecuritySites(unittest.TestCase):

    def test_the_reader_finds_every_append_site(self):
        sites = append_sites()
        self.assertEqual(
            len(sites), APPEND_SITES,
            "a warning was added to or removed from install.py: classify it "
            "in installer/frontend/install_warnings.py and count it here\n"
            + "\n".join(f"{line}: {text}" for line, text in sites),
        )

    def test_exactly_the_six_security_sites_classify_as_security(self):
        sites = append_sites()
        classified = {
            text for _line, text in sites
            if install_warnings.is_security_relevant(text)
        }
        self.assertEqual(
            classified, SECURITY_SITES,
            "\n".join(
                f"{line}: {install_warnings.is_security_relevant(text)}: {text}"
                for line, text in sites),
        )

    def test_the_six_are_first_and_keep_their_recorded_order(self):
        texts = [text for _line, text in append_sites()]
        security, other = install_warnings.security_first(texts)
        self.assertEqual(set(security), SECURITY_SITES)
        self.assertEqual(security, [t for t in texts if t in SECURITY_SITES])
        self.assertEqual(other, [t for t in texts if t not in SECURITY_SITES])

    def test_the_groups_are_headed_security_first(self):
        texts = [text for _line, text in append_sites()]
        security, other = install_warnings.security_first(texts)
        self.assertEqual(install_warnings.headed_groups(texts), [
            (install_warnings.SECURITY_HEADING, security),
            (install_warnings.OTHER_HEADING, other),
        ])
        self.assertEqual(install_warnings.headed_groups(other),
                         [(install_warnings.WARNINGS_HEADING, other)])
        self.assertEqual(install_warnings.headed_groups([]), [])


if __name__ == "__main__":
    unittest.main()
