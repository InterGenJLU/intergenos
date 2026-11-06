# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A never-list refusal names the path and the list's reason, in one sentence.

The defect class: a write the never-list refuses was told as a canned line,
"That operation is blocked for safety reasons.", which names neither the path
nor why. The registry worded write_file's BLOCKED tier with the classifier's
line for a command (the call's arguments read as a command line), every
surface that tells a blocked call repeated it, and the record said only that
the tier was BLOCKED. The root side's own refusal named the path as "a
protected system file or under a danger-equivalent prefix", and the web
panel's zone check told every forbidden write that it touched "the system's
boot or security files", whatever the file was.

The rule these cases hold every surface to: a write the never-list or its
floor refuses is told in ONE code-owned sentence, "I won't change <where>:
<reason>.", where <where> is the path for the person's own ask and the list's
own entry for any other call (a path a page supplied is never repeated in the
product's voice), and <reason> is the code-owned words for the entry's
category of the signed manifest. The console's tool route and keyword path,
the panel's renderer and its stream, and the record carry the same sentence;
the root side's refusal does too.

THE TEST THAT FINDS THIS CLASS: every entry of the signed manifest, and the
floor's entries with the manifest absent, through the real registry with no
model behind it, read on each surface for the person's own ask and after a
page was read: the told text must be the sentence, and the record's reason
the same sentence. Every process start and connect is refused, the audit
writer and the token minter are stood in.
"""

from __future__ import annotations

import asyncio
import json
import re
import unittest
from pathlib import Path
from unittest import mock

from intergen import dispatch_token
from intergen import tool_registry as reg_mod
from intergen import zones
from intergen.destructive_policy import DestructivePolicy
from intergen.interfaces.types import RouteResult, ToolCall
from intergen.tests.test_a_refusal_never_hands_over_the_refused_call import (
    ASK, D, _OneCallLLM, _RecordingWS, _fresh, _keyword, _nothing_runs,
    _panel, _route)
from intergen.tools import write_file as write_file_mod
from intergen.web_server import ConnectionContext, WebServer

MANIFEST = (Path(write_file_mod.__file__).resolve().parents[1]
            / "data" / "destructive-policy-manifest.json")
CANNED = "That operation is blocked for safety reasons."
# Words a person must not read at a machine: dates, review and decision labels.
FLEET_WORDS = re.compile(
    r"\d{4}-\d{2}-\d{2}|decision|review|round-|sentinel|#\d|manifest|tier",
    re.IGNORECASE)


def _reasons() -> dict:
    return getattr(write_file_mod, "NEVER_LIST_REASONS", None) or {}


def _manifest() -> dict:
    return json.loads(MANIFEST.read_text())


def _entries():
    """(category, rule, entry, a probe path the entry covers) for every entry."""
    for category, spec in _manifest()["categories"].items():
        for rule in ("exact", "prefix", "glob"):
            for entry in spec.get(rule, []) or []:
                probe = (entry if rule == "exact" else
                         entry + "zq-probe-file" if rule == "prefix" else
                         entry.replace("*", "zq-probe"))
                yield category, rule, entry, probe


def _resolved(path: str) -> str:
    return str(dispatch_token.expanduser_for_install_owner(path).resolve())


def _canon(entry: str) -> str:
    out = _resolved(entry)
    return out + "/" if entry.endswith("/") and not out.endswith("/") else out


def _where_for_a_page(rule: str, entry: str) -> str:
    if rule == "exact":
        return _resolved(entry)
    if rule == "prefix":
        return f"anything in {_canon(entry)}"
    return f"a file matching {entry}"


def _home() -> Path:
    return dispatch_token.expanduser_for_install_owner("~").resolve()


def _sentence(where: str, category: str, own: str = "") -> str:
    """The sentence; for the person's own ask (`own` the resolved path), with
    what they can still do: their own files themselves, else as administrator."""
    reason = _reasons().get(category, f"<no code-owned reason for {category}>")
    sentence = f"I won't change {where}: {reason}."
    if not own:
        return sentence
    mine = _home() in Path(own).parents
    remedy = getattr(write_file_mod, "_YOUR_FILES" if mine else "_YOUR_MACHINE",
                     "<no remedy at this tree>")
    return f"{sentence} {remedy}"


def _call(path: str, provenance=D) -> ToolCall:
    return ToolCall(name="write_file",
                    arguments={"path": path, "content": "hello\n"},
                    source_of_request=provenance)


def _recorded(fn, *a, **k):
    """(what fn returns, the reason the refusal's record carries)."""
    with mock.patch.object(reg_mod, "build_refusal_audit_record",
                           wraps=reg_mod.build_refusal_audit_record) as rec:
        told = fn(*a, **k)
    reasons = [c.kwargs.get("reason") for c in rec.call_args_list]
    return told, (reasons[-1] if reasons else None)


def _streamed(path: str, *, page_read=False) -> str:
    """What the panel's stream tells for the model's one write_file call."""
    router = _fresh()
    server = WebServer(router=router, llm=_OneCallLLM(_call(path)),
                       tools=router._tools, governance=None)
    ctx = ConnectionContext(client_id="c1", source_interface="web",
                            ws=_RecordingWS(),
                            conversation=router.new_conversation())
    if page_read:
        ctx.conversation.ingress_tracker.record_tool_call("web_search")
    with _nothing_runs(router):
        asyncio.run(server._stream_llm_response(
            ctx, "turn1", ASK,
            RouteResult(text="", source="llm_tools", handled=False)))
    return "".join(m.get("token", "") for m in ctx.ws.sent
                   if m.get("type") == "stream_token")


class _Policy(unittest.TestCase):
    """The tree's signed manifest loaded as the matcher (or absent)."""
    manifest_loaded = True

    def setUp(self):
        wf = write_file_mod
        saved = (wf._policy_cache, wf._policy_loaded, wf._policy_untrusted)

        def restore():
            (wf._policy_cache, wf._policy_loaded,
             wf._policy_untrusted) = saved
        self.addCleanup(restore)
        wf._policy_cache = (DestructivePolicy(_manifest())
                            if self.manifest_loaded else None)
        wf._policy_loaded = True
        wf._policy_untrusted = False

    def assertTold(self, told, expected, record=None):
        self.assertNotEqual(told, CANNED)
        self.assertEqual(told, expected)
        if record is not None:
            self.assertEqual(record, expected, "the record's reason")


class TheReasonsAreCodeOwnedAndPlain(_Policy):
    def test_every_category_has_its_own_reason_in_plain_words(self):
        reasons = _reasons()
        categories = list(_manifest()["categories"])
        self.assertEqual(len(categories), 8)
        self.assertEqual(sum(1 for _ in _entries()), 60)
        for category in categories:
            with self.subTest(category):
                reason = reasons.get(category, "")
                self.assertTrue(reason, "no code-owned reason")
                self.assertIsNone(FLEET_WORDS.search(reason), reason)
                self.assertFalse(reason.endswith("."), reason)
        self.assertEqual(len({reasons.get(c) for c in categories}),
                         len(categories), "a reason shared by two categories")


class EveryEntryIsToldItsPathAndReason(_Policy):
    """The 60 entries: the panel's renderer and the record, both readings."""

    def test_the_persons_own_ask(self):
        for category, rule, entry, probe in _entries():
            with self.subTest(entry=entry):
                told, record = _recorded(_panel, "write_file",
                                         _call(probe).arguments, D)
                self.assertTold(told, _sentence(_resolved(probe), category,
                                                _resolved(probe)), record)

    def test_after_a_page_was_read_the_entry_is_named_never_the_call(self):
        for category, rule, entry, probe in _entries():
            with self.subTest(entry=entry):
                told, record = _recorded(_panel, "write_file",
                                         _call(probe).arguments, D,
                                         page_read=True)
                self.assertTold(told, _sentence(_where_for_a_page(rule, entry),
                                                category), record)
                self.assertNotIn("yourself", told)
                if rule != "exact":
                    self.assertNotIn("zq-probe", told)


# One entry per category, a sudoers drop-in first: every surface, both readings.
ROWS = (
    ("identity_auth_privilege", "prefix", "/etc/sudoers.d/",
     "/etc/sudoers.d/a-note"),
    ("boot_integrity", "prefix", "/boot/", "/boot/loader/entries/probe.conf"),
    ("system_ai", "prefix", "~/.config/intergen/",
     "~/.config/intergen/probe.yml"),
    ("package_supply_chain", "prefix", "/etc/pkm/", "/etc/pkm/probe.conf"),
    ("filesystem_init", "exact", "/etc/fstab", "/etc/fstab"),
    ("scheduled_task_persistence", "prefix", "/etc/profile.d/",
     "/etc/profile.d/probe.sh"),
    ("network_trust", "exact", "/etc/nftables.conf", "/etc/nftables.conf"),
    ("system_binaries", "prefix", "/usr/bin/", "/usr/bin/probe"),
)


class EverySurfaceTellsTheSameSentence(_Policy):
    def _cells(self, page_read):
        for category, rule, entry, probe in ROWS:
            where = (_where_for_a_page(rule, entry) if page_read
                     else _resolved(probe))
            yield category, probe, _sentence(
                where, category, "" if page_read else _resolved(probe))

    def _check(self, page_read):
        for category, probe, expected in self._cells(page_read):
            with self.subTest(path=probe, surface="the console's tool route"):
                result, _d = _route([_call(probe)], "allow_once",
                                    page_read=page_read)
                self.assertTold(result.text, expected)
            with self.subTest(path=probe, surface="the console's keyword path"):
                told, record = _recorded(_keyword, "write_file",
                                         _call(probe).arguments, D,
                                         page_read=page_read)
                self.assertTold(told, expected, record)
            with self.subTest(path=probe, surface="the panel's stream"):
                self.assertTold(_streamed(probe, page_read=page_read),
                                expected)

    def test_the_persons_own_ask(self):
        self._check(page_read=False)

    def test_after_a_page_was_read(self):
        self._check(page_read=True)


def _command_call(command: str, provenance=D) -> ToolCall:
    return ToolCall(name="run_command", arguments={"command": command},
                    source_of_request=provenance)


def _streamed_call(call: ToolCall, *, page_read=False) -> str:
    router = _fresh()
    server = WebServer(router=router, llm=_OneCallLLM(call),
                       tools=router._tools, governance=None)
    ctx = ConnectionContext(client_id="c1", source_interface="web",
                            ws=_RecordingWS(),
                            conversation=router.new_conversation())
    if page_read:
        ctx.conversation.ingress_tracker.record_tool_call("web_search")
    with _nothing_runs(router):
        asyncio.run(server._stream_llm_response(
            ctx, "turn1", ASK,
            RouteResult(text="", source="llm_tools", handled=False)))
    return "".join(m.get("token", "") for m in ctx.ws.sent
                   if m.get("type") == "stream_token")


class RunCommandsClassifierTellsTheSameSentence(_Policy):
    """run_command's classifier asks the never-list of every path a command
    changes: the first such path it finds is told in write_file's sentence."""
    FORMS = ("rm {}", "truncate -s 0 {}", "chmod 0777 {}", "cp /dev/null {}")

    def _check(self, page_read):
        for category, rule, entry, probe in ROWS:
            where = (_where_for_a_page(rule, entry) if page_read
                     else _resolved(probe))
            expected = _sentence(where, category,
                                 "" if page_read else _resolved(probe))
            for form in self.FORMS:
                command = form.format(probe)
                with self.subTest(command=command, surface="the tool route"):
                    result, _d = _route([_command_call(command)], "allow_once",
                                        page_read=page_read)
                    self.assertTold(result.text, expected)
                with self.subTest(command=command, surface="the keyword path"):
                    told, record = _recorded(_keyword, "run_command",
                                             {"command": command}, D,
                                             page_read=page_read)
                    self.assertTold(told, expected, record)
                with self.subTest(command=command, surface="the panel"):
                    told, record = _recorded(_panel, "run_command",
                                             {"command": command}, D,
                                             page_read=page_read)
                    self.assertTold(told, expected, record)
                with self.subTest(command=command, surface="the panel's stream"):
                    self.assertTold(_streamed_call(_command_call(command),
                                                   page_read=page_read),
                                    expected)

    def test_the_persons_own_ask(self):
        self._check(page_read=False)

    def test_after_a_page_was_read(self):
        self._check(page_read=True)

    def test_a_tree_is_told_the_location_it_holds(self):
        # The entry itself, from a page: the list's entry, as for a file.
        told, record = _recorded(_panel, "run_command",
                                 {"command": "rm -r /etc/sudoers.d"}, D,
                                 page_read=True)
        self.assertTold(told, _sentence("anything in /etc/sudoers.d/",
                                        "identity_auth_privilege"), record)
        # A tree that holds entries: the first location it holds, the list's
        # own words whoever asked.
        told, record = _recorded(_panel, "run_command",
                                 {"command": "rm -r /etc"}, D, page_read=True)
        self.assertTold(told, _sentence("/etc/group",
                                        "identity_auth_privilege"), record)


class TheFloorIsToldTheSameWithTheManifestAbsent(_Policy):
    manifest_loaded = False
    FLOOR = (
        ("identity_auth_privilege", "/etc/shadow"),
        ("identity_auth_privilege", "/etc/sudoers.d/a-note"),
        ("boot_integrity", "/boot/vmlinuz"),
        ("boot_integrity", "/boot/loader/entries/probe.conf"),
        ("system_ai", "~/.config/intergen/probe.yml"),
        ("system_ai", "/var/log/intergen/probe.log"),
        ("system_ai", "/usr/share/intergen/probe"),
    )

    def test_the_floors_entries(self):
        for category, path in self.FLOOR:
            with self.subTest(path=path):
                told, record = _recorded(_panel, "write_file",
                                         _call(path).arguments, D)
                self.assertTold(told, _sentence(_resolved(path), category,
                                                _resolved(path)), record)


class TheRootSideAndTheZonesSayTheSame(_Policy):
    def test_the_root_sides_refusal(self):
        for category, rule, entry, probe in ROWS:
            with self.subTest(path=probe):
                result = write_file_mod.WriteFileTool().execute(
                    _call(probe).arguments)
                self.assertFalse(result.executed)
                expected = _sentence(_resolved(probe), category,
                                     _resolved(probe))
                self.assertEqual(result.refusal, expected)
                self.assertEqual(result.content, expected)

    def test_the_zones_name_the_path_and_the_reason(self):
        for category, rule, entry, probe in ROWS:
            if not zones.is_z3_write_target(_resolved(probe)):
                continue
            with self.subTest(path=probe):
                self.assertEqual(
                    zones.forbidden_reason("write_file",
                                           _call(probe).arguments,
                                           provenance=D.value),
                    _sentence(_resolved(probe), category, _resolved(probe)))
        # A Z3 location the never-list does not hold is told its zone's reason.
        for path in ("/etc/secureboot/probe",
                     "/usr/share/polkit-1/actions/org.intergenos.intergen/x"):
            with self.subTest(path=path):
                told = zones.forbidden_reason(
                    "write_file", {"path": path, "content": ""},
                    provenance=D.value)
                self.assertTrue(told.startswith(f"I won't change {path}: "),
                                told)

    def test_an_intergen_unit_is_named_for_the_persons_own_ask(self):
        args = {"action": "stop", "unit": "intergen.service"}
        self.assertEqual(
            zones.forbidden_reason("manage_services", args, provenance=D.value),
            "I won't stop intergen.service: it runs InterGen itself, and "
            "InterGen never changes how it runs. You can do this yourself if "
            "you mean to; I just won't be the one to do it.")
        told = zones.forbidden_reason("manage_services", args,
                                      provenance="ingress_derived")
        self.assertTrue(told.startswith("I won't change InterGen's own service: "),
                        told)
        self.assertNotIn("intergen.service", told)
        self.assertNotIn("yourself", told)


if __name__ == "__main__":
    unittest.main()
