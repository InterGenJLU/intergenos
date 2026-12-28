# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every read of an owner or a group in the daemon's own code is enumerated.

Inside the daemon's user namespace every owner and group but the account's own
reads as 65534 (intergen/tool_process.py, AN OWNER READ INSIDE IS THE
NAMESPACE'S). These cells read the daemon's code, not its tests, for every
comparison of a file's owner or group, every place an owner's id is written
into words, every account lookup and every Path.owner(), and hold each against
the list below: a comparison is made with root's id or the account's own, so
that 65534 can only refuse; an owner named in words where the daemon reads it
says it may be unseen; a new read fails these cells until it is placed here.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

_TREE = Path(__file__).resolve().parents[2]


def _production_modules():
    package = _TREE / "intergen"
    for path in sorted(package.rglob("*.py")):
        if "tests" not in path.relative_to(package).parts:
            yield path.relative_to(package).as_posix(), path


def _functions_and_nodes(tree: ast.AST):
    """(the enclosing function's dotted name, node) for every node."""
    def walk(node, name):
        for child in ast.iter_child_nodes(node):
            inner = (f"{name}.{child.name}" if name else child.name) \
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else name
            yield inner, child
            yield from walk(child, inner)
    yield from walk(tree, "")


def _owner_reads():
    comparisons, renderings, lookups, owner_calls, sources = set(), set(), set(), set(), {}
    for relative, path in _production_modules():
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for function, node in _functions_and_nodes(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                sources[(relative, function)] = ast.unparse(node)
            if isinstance(node, ast.Compare):
                operands = [node.left, *node.comparators]
                for i, operand in enumerate(operands):
                    if isinstance(operand, ast.Attribute) and operand.attr in ("st_uid", "st_gid"):
                        other = operands[1 - i] if len(operands) == 2 else None
                        comparisons.add((relative, function, ast.unparse(operand),
                                         type(node.ops[0]).__name__,
                                         ast.unparse(other) if other is not None else ""))
            if (isinstance(node, ast.FormattedValue) and isinstance(node.value, ast.Attribute)
                    and node.value.attr in ("st_uid", "st_gid")):
                renderings.add((relative, function))
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name) and node.func.value.id in ("pwd", "grp")):
                lookups.add((relative, function, f"{node.func.value.id}.{node.func.attr}"))
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "owner" and not node.args):
                owner_calls.add((relative, function))
    return comparisons, renderings, lookups, owner_calls, sources


#: Every comparison of a file's owner or group in the daemon's code, with what
#: it is compared against: root's id (0), the account's own (by whatever name
#: the caller gives it), or the overflow id, which only chooses the words of a
#: refusal; and where it runs. A new comparison fails this list until it is read
#: and placed here.
_COMPARISONS = {
    ("capability_registry.py", "other_account_homes_fact", "st.st_uid", "NotEq", "_person_uid()"):
        "the account's own; in the daemon: another account's home reads as the overflow id and is still not the person's",
    ("tools/write_file.py", "_mode_allows", "st.st_uid", "Eq", "uid"):
        "the account's own; in the daemon: a file another account owns reads as the overflow id and takes everyone's bits — fails closed to the privileged path",
    ("tools/write_file.py", "_mode_allows", "st.st_gid", "In", "groups"):
        "the account's own groups; in the daemon: another group reads as the overflow id and takes everyone's bits — fails closed to the privileged path",
    ("tools/write_file.py", "_replace_refusal", "st.st_uid", "NotEq", "os.geteuid()"):
        "the process's own id, and only when it is not root; in the daemon: a file another account owns, root's included, reads as the overflow id and its replacement is refused; never made under the privileged runner",
    ("dispatch_token.py", "resolved_for_a_write", "found.st_uid", "NotEq", "0"):
        "root's id; under the privileged runner only, outside any user namespace",
    ("dispatch_token.py", "_walk_making", "st.st_uid", "Eq", "os.geteuid()"):
        "the process's own id; under the privileged runner only",
    ("class_routes/files.py", "FileTransfer.destination", "info.st_uid", "NotEq", "os.getuid()"):
        "the account's own; in the daemon, where another owner reads as nobody and is refused alike",
    ("file_review.py", "version", "info.st_uid", "NotEq", "os.getuid()"):
        "the account's own; in the daemon, where another owner reads as nobody and is refused alike",
    ("model_setup_dispatch.py", "_open_artifact.owned", "info.st_uid", "NotEq", "owner_uid"):
        "the calling account's; under the privileged runner only",
    ("privileged_request.py", "_ensure_request_dir", "info.st_uid", "NotEq", "os.getuid()"):
        "the account's own; in the daemon, so its refusal names an unseen owner",
    ("privileged_request.py", "resolve_request", "info.st_uid", "NotEq", "expected_uid"):
        "the calling account's; under the privileged runner only",
    ("privileged_request.py", "force_state", "info.st_uid", "Eq", "expected_uid"):
        "the owner of a Force stop's mark, which counts only as the calling user's",
    ("privileged_request.py", "read_request", "info.st_uid", "NotEq", "expected_uid"):
        "the calling account's; under the privileged runner only",
    ("setup.py", "_chown_user", "st.st_uid", "NotEq", "uid"):
        "the account's own; intergen setup, outside the daemon; a mismatch hands it over",
    ("setup.py", "_chown_user", "st.st_gid", "NotEq", "gid"):
        "the account's own group; the same",
    ("tool_process.py", "_not_root_alone.judge", "st.st_uid", "NotEq", "0"):
        "root's id; in the daemon: 65534 is never taken for root's",
    ("tool_process.py", "_not_root_alone.judge", "st.st_uid", "NotEq", "uid"):
        "the account's own; chooses the words only, both ways refuse",
    ("tool_process.py", "_not_root_alone.judge", "st.st_uid", "Eq", "OVERFLOW_ID"):
        "the overflow id; chooses the words only, both ways refuse",
    ("tool_process.py", "_not_root_alone.judge", "st.st_uid", "Eq", "uid"):
        "the account's own; chooses the words only",
}

#: Every place an owner's id is written into words, and whether it can be read in
#: the daemon, where the namespace may hide it.
_RENDERINGS = {
    ("dispatch_token.py", "_walk_making"): "privileged runner",
    ("model_setup_dispatch.py", "_open_artifact.owned"): "privileged runner",
    ("privileged_request.py", "_ensure_request_dir"): "daemon",
    ("privileged_request.py", "resolve_request"): "privileged runner",
    ("privileged_request.py", "read_request"): "privileged runner",
    ("tool_process.py", "_not_root_alone.judge"): "daemon",
    ("tools/write_file.py", "_replace_refusal"): "daemon",
}

#: Every account lookup: the account's own entry or one the runner names; an
#: owner or a group read from a file is looked up only to name it in a
#: refusal's words, never to decide anything.
_LOOKUPS = {
    ("safety.py", "_persons_home", "pwd.getpwuid"),
    ("safety.py", "_names_another_account", "pwd.getpwnam"),
    ("tools/write_file.py", "_the_owners_ids", "pwd.getpwuid"),
    # The owner a replacement's refusal names; the refusal is the comparison's.
    ("tools/write_file.py", "_replace_refusal", "pwd.getpwuid"),
    # The groups a replacement's refusal names; the refusal is the ids'.
    ("tools/write_file.py", "_group_name", "grp.getgrgid"),
    ("dispatch_token.py", "_owning_home", "pwd.getpwuid"),
    ("dispatch_token.py", "_requesting_owner", "pwd.getpwuid"),
    ("dispatch_token.py", "dispatch_key_path_for_user", "pwd.getpwnam"),
    ("router.py", "ConversationRouter._own_privilege_reading", "pwd.getpwuid"),
    ("router.py", "_own_account_command", "pwd.getpwuid"),
    # The group a question names: whether it exists is all that is read, and no
    # right follows from it for anybody.
    ("router.py", "_a_group_of_this_machine", "grp.getgrnam"),
    # Whose login among those of the record is the person's own: it names it "you".
    ("class_routes/this_system.py", "_logins", "pwd.getpwuid"),
    ("setup.py", "_invoking_user", "pwd.getpwuid"),
    ("setup.py", "_invoking_user", "pwd.getpwnam"),
    ("tool_process.py", "tool_environment", "pwd.getpwuid"),
}

_ROOT_OR_THE_ACCOUNT = {"0", "os.getuid()", "os.geteuid()", "uid", "gid", "owner_uid",
                        "_person_uid()", "groups",
                        "expected_uid", "OVERFLOW_ID"}


class EveryOwnerReadIsEnumerated(unittest.TestCase):
    """The daemon's own reads of an owner or a group, each placed, and each
    comparison made with root's id or the account's own, so 65534 can only refuse."""

    @classmethod
    def setUpClass(cls) -> None:
        (cls.comparisons, cls.renderings, cls.lookups, cls.owner_calls,
         cls.sources) = _owner_reads()

    def test_every_comparison_is_placed(self) -> None:
        self.assertEqual(self.comparisons, set(_COMPARISONS))

    def test_each_compares_with_roots_id_or_the_accounts_own(self) -> None:
        for site in self.comparisons:
            with self.subTest(site=site):
                self.assertIn(site[4], _ROOT_OR_THE_ACCOUNT)

    def test_the_overflow_id_is_never_compared_to_accept(self) -> None:
        # A comparison with the overflow id chooses words inside a branch that
        # has already refused (st_uid != 0); it is never a test for root.
        source = self.sources[("tool_process.py", "_not_root_alone.judge")]
        before, _, after = source.partition("if st.st_uid != 0:")
        self.assertIn("OVERFLOW_ID", after)
        self.assertNotIn("OVERFLOW_ID", before)

    def test_every_rendering_is_placed(self) -> None:
        self.assertEqual(self.renderings, set(_RENDERINGS))

    def test_a_rendering_in_the_daemon_names_an_unseen_owner(self) -> None:
        for site, where in sorted(_RENDERINGS.items()):
            if where != "daemon":
                continue
            with self.subTest(site=site):
                source = self.sources[site]
                self.assertTrue("unseen_owner_note" in source or "_UnseenOwner" in source,
                                f"{site} names an owner's id without saying it may be unseen")

    def test_every_lookup_is_placed(self) -> None:
        self.assertEqual(self.lookups, _LOOKUPS)

    def test_no_path_owner_is_read(self) -> None:
        self.assertEqual(self.owner_calls, set())


if __name__ == "__main__":
    unittest.main()
