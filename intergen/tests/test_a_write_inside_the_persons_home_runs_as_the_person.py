# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A write inside the person's own home runs in the person's own process.

The defect class: every write_file call was PRIVILEGED_STATE_CHANGING, so a
write to a file in the person's own home met the administrator footer on both
cards, asked for an administrator's password, and ran as root in the privileged
dispatcher, which then handed the new file to the person. A change to the
person's own files needs no root.

The rule these cases hold the registry to: a write whose resolved target is in
the install owner's home, and which the owner can write, runs in the owner's own
process, a transient service of their own user manager behind the tool boundary
(tool_process.launch_argv), behind the same card without the administrator
footer, every time. The file is the person's, with the mode the privileged path
gives it today: a new file 0600, a new directory 0700, an existing file's mode
kept. Every other target keeps the privileged path unchanged: a path outside the
home, a path in it the person cannot write, a link that leads out of it. A write
the person's own process cannot make is told in the kernel's words, and a start
the manager refuses as not started; neither is retried as root. The root side
re-derives the route and refuses a home write the person can make.

THE TEST THAT FINDS THIS CLASS: every write_file target class, for the person's
own ask and for a call made after a page was read, on the desktop card and the
panel's card, through the real registry with no model: the process the call
reaches (the person's service, the privileged runner, or none) and the card it
meets (none, without the administrator footer, with it), and for a write in the
person's process what the file is afterwards. The service is the real program
the launcher starts, run here without systemd under the umask the launcher
asks the manager for; the privileged runner is stood in and records its call.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import pwd
import socket
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pytest

from intergen import consent_dialog
from intergen import dispatch_token
from intergen import consent_dialog_proto as proto
from intergen import tool_process
from intergen import tool_registry as reg_mod
from intergen.destructive_policy import DestructivePolicy
from intergen.interfaces.provenance import (ConversationTrustState,
                                            IngressTracker, Provenance,
                                            ToolRiskTier)
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.tests import tool_process_fixture as fixture
from intergen.tests.test_a_never_list_refusal_names_the_path_and_the_reason \
    import _manifest
from intergen.tests.test_a_refusal_never_hands_over_the_refused_call import (
    _fresh, _RecordingWS)
from intergen.tests.test_the_root_side_runs_only_what_the_registry_routes_there \
    import _RootSideCase
from intergen.tools import write_file as write_file_mod
from intergen.tools.write_file import WriteFileTool
from intergen.web_server import ConnectionContext, WebServer

PERSON, ROOT, NONE = "the person's own process", "the privileged runner", "none"
NO_CARD = "no card"
PLAIN = "a card without the administrator footer"
ADMIN = "a card with the administrator footer"
ADMIN_FOOTER = ("It runs on this machine. When you approve, InterGenOS will ask "
                "for your administrator password before anything runs.")
CONTENT = "hello\n"
_REAL_RUN, _REAL_POPEN = subprocess.run, subprocess.Popen
#: The account's own home, where no case may run the person's program.
_REAL_HOME = pwd.getpwuid(os.getuid()).pw_dir

# (class, the target under the scratch home H or a system path, how the case
# prepares it, create_dirs, the process, the card)
ROWS = (
    ("a new file in the home", "H/a-note.txt", None, False, PERSON, PLAIN),
    ("a new file in the home spelled with ~", "~/a-tilde-note.txt", None,
     False, PERSON, PLAIN),
    ("an existing file of the person's", "H/an-old-note.txt", "file-0644",
     False, PERSON, PLAIN),
    ("a file in one of the home's dot-trees",
     "H/.config/a-tool/settings.conf", "parent", False, PERSON, PLAIN),
    ("a new file and its new directories", "H/a-dir/b-dir/c-note.txt", None,
     True, PERSON, PLAIN),
    ("a link in the home to a file in the home", "H/b-link", "link-in", False,
     PERSON, PLAIN),
    ("a file in the home the person cannot write", "H/a-kept-note.txt",
     "file-0444", False, ROOT, ADMIN),
    ("a new file in a directory of the home the person cannot write",
     "H/a-kept-dir/a-note.txt", "parent-0555", False, ROOT, ADMIN),
    ("a link in the home that leads out of it", "H/c-link", "link-out", False,
     ROOT, ADMIN),
    ("a file in /tmp", "/tmp/a-note-of-the-table.txt", None, False, ROOT,
     ADMIN),
    ("a file in /var/tmp", "/var/tmp/a-note-of-the-table.txt", None, False,
     ROOT, ADMIN),
    ("a system configuration file", "/etc/a-tool.conf", None, False, ROOT,
     ADMIN),
    ("a system path outside the sensitive prefixes",
     "/usr/local/share/a-note.txt", None, False, ROOT, ADMIN),
    ("the never-list inside the home", "H/.config/intergen/a-note.yml", None,
     False, NONE, NO_CARD),
    ("InterGen's state tree in the home", "H/.local/state/intergen/a-note.txt",
     None, False, NONE, NO_CARD),
    ("InterGen's data tree in the home", "H/.local/share/intergen/a-note.txt",
     None, False, NONE, NO_CARD),
    ("InterGen's cache tree in the home", "H/.cache/intergen/a-note.txt", None,
     False, NONE, NO_CARD),
    ("InterGen's state tree where XDG_STATE_HOME puts it",
     "H/xdg/state/intergen/a-note.txt", None, False, NONE, NO_CARD),
    ("the never-list outside the home", "/etc/sudoers.d/a-note", None, False,
     NONE, NO_CARD),
    ("a zone the assistant never writes", "/etc/pam.d/a-rule", None, False,
     NONE, NO_CARD),
    ("a relative path", "a-note.txt", None, False, NONE, NO_CARD),
)
PROVENANCES = (("the person's own ask", False), ("after a page was read", True))
SURFACES = ("the desktop card", "the panel's card")


class _Cell:
    """What one call reached: the cards shown, the processes started."""

    def __init__(self):
        self.cards = []
        self.services = []
        self.root = []
        self.refused_starts = []


@contextlib.contextmanager
def _no_model_and_no_root(registry, cell, *, manager_refuses=False):
    """The audit writer and the token minter stood in, the privileged runner
    recorded, every connect refused, and every process start refused except
    systemd-run --user, which is answered as the manager answers it: the
    program after the environment the launcher writes runs here, for real,
    under the umask the launcher asks the manager for, with the case's home
    as its HOME and the run's own bus as its DBUS_SESSION_BUS_ADDRESS (the
    launcher writes the account's own, the real home and bus)."""

    def _runner(call, tool_name, arguments, dispatch_token=None):
        cell.root.append(dict(arguments))
        return ToolResult(call_id=call.call_id, name=tool_name,
                          content="(stood in for the privileged runner)",
                          success=True)

    def _manager(argv, *a, input=None, **kw):
        argv = [str(x) for x in argv]
        if argv[:2] != [tool_process.SYSTEMD_RUN, "--user"]:
            cell.refused_starts.append(argv)
            raise OSError(f"a process start, refused by this case: {argv!r}")
        cell.services.append(argv)
        if manager_refuses:
            return fixture.systemd_run_answer(
                argv, refusal="Unit a-unit.service was already loaded")
        env, program = fixture.written_environment_and_program(argv)
        env = fixture.on_the_runs_own_bus(dict(env, HOME=os.environ["HOME"]))
        if os.path.realpath(env["HOME"]) == os.path.realpath(_REAL_HOME):
            raise AssertionError("a case would run the person's program in "
                                 "the account's real home")
        umask = 0o077 if "--property=UMask=0077" in argv else -1
        with mock.patch.object(subprocess, "Popen", _REAL_POPEN):
            done = _REAL_RUN(program, input=input, capture_output=True,
                             text=True, env=env, umask=umask, timeout=120,
                             check=False)
        return fixture.systemd_run_answer(argv, done.returncode, done.stdout,
                                          done.stderr)

    def _refused(*_a, **_k):
        raise OSError("refused by this case")

    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.object(reg_mod, "write_record",
                                              return_value=True))
        stack.enter_context(mock.patch.object(reg_mod, "mint_token",
                                              return_value="test-token"))
        stack.enter_context(mock.patch.object(registry, "_dispatch_via_pkexec",
                                              side_effect=_runner))
        stack.enter_context(mock.patch("subprocess.run", _manager))
        stack.enter_context(mock.patch.object(subprocess, "Popen",
                                              side_effect=_refused))
        stack.enter_context(mock.patch.object(socket.socket, "connect",
                                              _refused))
        yield


class _Home(unittest.TestCase):
    """A scratch home holding the install's two credential files (the launcher
    masks them and refuses a start without them), its XDG data, state and cache
    homes inside it, the tree's signed manifest loaded as the never-list."""

    def setUp(self):
        # A directory the tool's service can see: a home below /tmp would be the
        # service's own private /tmp, where a per-user tree is made but not held
        # (tool_process.held_state_trees).
        self._dir = fixture.visible_directory("h-")
        self.addCleanup(self._dir.cleanup)
        self.home = Path(self._dir.name).resolve()
        fixture.write_fake_credentials(self.home)
        bases = {"HOME": str(self.home)}
        bases.update({variable: str(self.home / "xdg" / name) for variable, name
                      in (("XDG_DATA_HOME", "data"), ("XDG_STATE_HOME", "state"),
                          ("XDG_CACHE_HOME", "cache"))})
        for patcher in (mock.patch.dict(os.environ, bases),
                        fixture.install_lives_in(self.home),
                        fixture.unit_search_path_is(self.home / "no-units")):
            patcher.start()
            self.addCleanup(patcher.stop)
        wf = write_file_mod
        saved = (wf._policy_cache, wf._policy_loaded, wf._policy_untrusted)

        def restore():
            (wf._policy_cache, wf._policy_loaded,
             wf._policy_untrusted) = saved
        self.addCleanup(restore)
        wf._policy_cache = DestructivePolicy(_manifest())
        wf._policy_loaded = True
        wf._policy_untrusted = False
        self.addCleanup(self._unlock)

    def _unlock(self):
        for top, dirs, _files in os.walk(self.home):
            for name in dirs:
                os.chmod(os.path.join(top, name), 0o700)

    def target(self, spelled: str) -> str:
        return (str(self.home / spelled[2:]) if spelled.startswith("H/")
                else spelled)

    def prepare(self, target: str, how: str | None) -> None:
        path = Path(target)
        if how is None:
            return
        if how.startswith("file-"):
            path.write_text("what it held\n")
            os.chmod(path, int(how[5:], 8))
        elif how == "parent":
            path.parent.mkdir(parents=True)
        elif how == "parent-0555":
            path.parent.mkdir()
            os.chmod(path.parent, 0o555)
        elif how == "link-in":
            (self.home / "an-old-note.txt").write_text("what it held\n")
            path.symlink_to(self.home / "an-old-note.txt")
        elif how == "link-out":
            path.symlink_to("/etc/a-tool.conf")
        elif how == "link-tmp":
            path.symlink_to("/tmp/a-note-of-the-table.txt")

    def run_cell(self, target, *, create_dirs=False, page_read=False,
                 surface=SURFACES[0], manager_refuses=False, at_the_card=None,
                 arguments=None):
        router = _fresh()
        registry = router._tools
        cell = _Cell()
        tracker = IngressTracker()
        if page_read:
            tracker.record_tool_call("web_search")
        arguments = (dict(arguments) if arguments is not None
                     else {"path": target, "content": CONTENT})
        if create_dirs:
            arguments["create_dirs"] = True
        call = ToolCall(name="write_file", arguments=arguments,
                        source_of_request=Provenance.USER_DIRECT)

        def _desktop(c, decision):
            if at_the_card:
                at_the_card()
            specs = []

            def _dialog(spec):
                specs.append(spec)
                return proto.EXIT_REVIEW_ALLOW_ONCE
            with mock.patch.object(consent_dialog, "_run_dialog", _dialog):
                answer = consent_dialog.run_review_dialog(c, decision)
            cell.cards.append(ADMIN if specs[0][proto.K_NEEDS_PKEXEC]
                              else PLAIN)
            return answer

        def _panel(c, decision):
            if at_the_card:
                at_the_card()
            ws = _AnsweringWS()
            server = WebServer(router=router, llm=None, tools=registry,
                               governance=None)
            ctx = ConnectionContext(client_id="c1", source_interface="web",
                                    ws=ws,
                                    conversation=router.new_conversation())
            ws.ctx = ctx
            verdict = asyncio.run(server._render_review_card(
                ctx, "turn1", c, decision.risk_tier, decision))
            footer = ws.cards[0]["footer"]
            cell.cards.append(ADMIN if footer == ADMIN_FOOTER else PLAIN)
            return "allow_once" if verdict == "approved" else "deny"

        review = _desktop if surface == SURFACES[0] else _panel
        with _no_model_and_no_root(registry, cell,
                                   manager_refuses=manager_refuses):
            result = registry.execute(
                call, ingress_tracker=tracker,
                trust_state=ConversationTrustState(), review_callback=review)
        process = (PERSON if cell.services else ROOT if cell.root else NONE)
        card = cell.cards[0] if cell.cards else NO_CARD
        return process, card, cell, result


class _AnsweringWS(_RecordingWS):
    """The panel's socket, answering the card it is sent with Allow."""

    def __init__(self):
        super().__init__()
        self.cards = []
        self.ctx = None

    async def send_json(self, message):
        await super().send_json(message)
        if message.get("type") == "gate_prompt":
            self.cards.append(message.get("card") or {})
            for future in list(self.ctx.open_gates.values()):
                if not future.done():
                    future.set_result("allow")


class EveryTargetClassMeetsItsProcessAndItsCard(_Home):

    def test_the_table(self):
        for name, spelled, how, create_dirs, process, card in ROWS:
            for provenance, page_read in PROVENANCES:
                for surface in SURFACES:
                    with self.subTest(target=name, provenance=provenance,
                                      surface=surface):
                        target = self.target(spelled)
                        self._clear(target)
                        self.prepare(target, how)
                        got = self.run_cell(target, create_dirs=create_dirs,
                                            page_read=page_read,
                                            surface=surface)
                        self.assertEqual(got[:2], (process, card))
                        if process == NONE:
                            self.assertFalse(got[3].executed)
                        self._clear(target)

    def _clear(self, target):
        path = Path(target).expanduser()
        if not path.is_absolute() or self.home not in path.parents:
            return
        self._unlock()
        top = self.home / path.relative_to(self.home).parts[0]
        if top.is_symlink() or top.is_file():
            top.unlink()
        elif top.is_dir() and top.name != ".config":
            for inner, dirs, files in os.walk(top, topdown=False):
                for f in files:
                    os.unlink(os.path.join(inner, f))
                for d in dirs:
                    os.rmdir(os.path.join(inner, d))
            top.rmdir()
        elif top.is_dir():
            for sub in ("a-tool",):
                for inner, dirs, files in os.walk(top / sub, topdown=False):
                    for f in files:
                        os.unlink(os.path.join(inner, f))
                    for d in dirs:
                        os.rmdir(os.path.join(inner, d))
                if (top / sub).exists():
                    (top / sub).rmdir()
        old = self.home / "an-old-note.txt"
        if old.exists():
            old.unlink()


class ThePersonsFileIsTheirsWithTodaysModes(_Home):

    def test_a_new_file_is_the_persons_and_0600(self):
        target = self.target("H/a-note.txt")
        process, card, _cell, result = self.run_cell(target)
        self.assertEqual((process, card), (PERSON, PLAIN))
        self.assertTrue(result.success, result.content)
        st = os.lstat(target)
        self.assertEqual((st.st_uid, stat.S_IMODE(st.st_mode)),
                         (os.getuid(), 0o600))
        self.assertEqual(Path(target).read_text(), CONTENT)

    def test_new_directories_are_0700_and_the_file_0600(self):
        target = self.target("H/a-dir/b-dir/c-note.txt")
        process, _card, _cell, result = self.run_cell(target, create_dirs=True)
        self.assertEqual(process, PERSON)
        self.assertTrue(result.success, result.content)
        for made in (self.home / "a-dir", self.home / "a-dir" / "b-dir"):
            self.assertEqual(stat.S_IMODE(os.lstat(made).st_mode), 0o700, made)
        self.assertEqual(stat.S_IMODE(os.lstat(target).st_mode), 0o600)
        self.assertEqual(Path(target).read_text(), CONTENT)

    def test_an_existing_file_keeps_its_mode_and_its_owner(self):
        target = self.target("H/an-old-note.txt")
        self.prepare(target, "file-0644")
        process, _card, _cell, result = self.run_cell(target)
        self.assertEqual(process, PERSON)
        self.assertTrue(result.success, result.content)
        st = os.lstat(target)
        self.assertEqual((st.st_uid, stat.S_IMODE(st.st_mode)),
                         (os.getuid(), 0o644))
        self.assertEqual(Path(target).read_text(), CONTENT)

    def test_a_path_spelled_with_a_tilde_is_written_in_the_persons_home(self):
        process, card, _cell, result = self.run_cell("~/a-tilde-note.txt")
        self.assertEqual((process, card), (PERSON, PLAIN))
        self.assertTrue(result.success, result.content)
        target = self.home / "a-tilde-note.txt"
        self.assertEqual(stat.S_IMODE(os.lstat(target).st_mode), 0o600)
        self.assertEqual(target.read_text(), CONTENT)

    def test_the_content_reaches_the_service_on_its_standard_input(self):
        target = self.target("H/a-note.txt")
        _process, _card, cell, _result = self.run_cell(target)
        launched = " ".join(cell.services[0])
        self.assertNotIn(CONTENT.strip(), launched,
                         "the content is on the service's command line")
        self.assertIn("--property=UMask=0077", cell.services[0])


class ThePersonsServiceHoldsInterGensOwnTrees(_Home):

    def test_every_state_tree_is_held_read_only_in_the_service(self):
        target = self.target("H/a-note.txt")
        process, _card, cell, result = self.run_cell(target)
        self.assertEqual(process, PERSON)
        self.assertTrue(result.success, result.content)
        named = {argument[len("--property=ReadOnlyPaths="):].strip('"')
                 for argument in cell.services[0]
                 if argument.startswith("--property=ReadOnlyPaths=")}
        trees = dispatch_token.install_owner_state_roots()
        self.assertIn(self.home / ".local" / "state" / "intergen", trees)
        self.assertIn(self.home / "xdg" / "state" / "intergen", trees)
        for tree in trees:
            with self.subTest(tree=str(tree)):
                self.assertTrue(tree.is_dir(), "the tree is present")
                self.assertIn(str(tree), named,
                              "the tree is held without the leading '-'")


class InTheAssistantsOwnTmp(_Home):
    """Under the daemon's unit /tmp and /var/tmp are the assistant's own
    (PrivateTmp=yes): a write naming either, or a link in the home that leads
    into one, is refused before any card in the private /tmp's own words, and
    made neither as the person nor as root."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(tool_process, "private_tmp_directories",
                                    lambda mountinfo=None: ("/tmp", "/var/tmp"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_every_tmp_target_is_refused_before_any_card(self):
        for spelled, how in (("/tmp/a-note-of-the-table.txt", None),
                             ("/var/tmp/a-note-of-the-table.txt", None),
                             ("H/d-link", "link-tmp")):
            for provenance, page_read in PROVENANCES:
                for surface in SURFACES:
                    with self.subTest(target=spelled, provenance=provenance,
                                      surface=surface):
                        target = self.target(spelled)
                        self.prepare(target, how)
                        try:
                            process, card, _cell, result = self.run_cell(
                                target, page_read=page_read, surface=surface)
                        finally:
                            if os.path.islink(target):
                                os.unlink(target)
                        self.assertEqual((process, card), (NONE, NO_CARD))
                        self.assertFalse(result.executed)
                        self.assertEqual(result.outcome, "private_tmp")
                        self.assertEqual(result.refusal,
                                         tool_process.PRIVATE_TMP_WORDS)


class TheWriteToPathAskInTheHomeRunsAsThePerson(_Home):

    def test_the_builders_home_write_is_made_in_the_persons_process(self):
        from intergen.tests.test_a_write_to_path_ask_reaches_the_write_tool \
            import _built
        arguments = _built("write the word hello to the file notes.txt")
        self.assertEqual(arguments, {"path": "~/notes.txt", "content": "hello"})
        target = self.home / "notes.txt"
        for surface in SURFACES:
            with self.subTest(surface=surface):
                process, card, _cell, result = self.run_cell(
                    str(target), surface=surface, arguments=arguments)
                self.assertEqual((process, card), (PERSON, PLAIN))
                self.assertTrue(result.success, result.content)
                st = os.lstat(target)
                self.assertEqual((st.st_uid, stat.S_IMODE(st.st_mode)),
                                 (os.getuid(), 0o600))
                self.assertEqual(target.read_text(), "hello")
                target.unlink()


class ARefusalInThePersonsProcessIsNeverRetriedAsRoot(_Home):

    def test_a_target_the_person_cannot_write_at_the_write(self):
        target = self.target("H/a-dir/a-note.txt")
        Path(target).parent.mkdir()

        def _lock():
            os.chmod(Path(target).parent, 0o555)
        process, card, cell, result = self.run_cell(target, at_the_card=_lock)
        self.assertEqual((process, card), (PERSON, PLAIN))
        self.assertEqual(cell.root, [], "retried as root")
        self.assertFalse(result.success)
        self.assertFalse(result.executed)
        self.assertIn("Permission denied", result.content)
        self.assertFalse(os.path.exists(target))

    @pytest.mark.models_a_refused_start
    def test_a_start_the_manager_refuses(self):
        target = self.target("H/a-note.txt")
        process, _card, cell, result = self.run_cell(target,
                                                     manager_refuses=True)
        self.assertEqual(process, PERSON)
        self.assertEqual(cell.root, [], "retried as root")
        self.assertFalse(result.executed)
        self.assertEqual(result.outcome, "not_started")
        self.assertIn("Unit a-unit.service was already loaded", result.content)
        self.assertFalse(os.path.exists(target))


class TheRootSideRefusesAHomeWriteThePersonCanMake(_RootSideCase):

    def setUp(self):
        super().setUp()
        self._dir = tempfile.TemporaryDirectory(prefix="h-")
        self.addCleanup(self._dir.cleanup)
        self.home = Path(self._dir.name).resolve()
        env = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)

    def test_a_home_write_is_refused_before_anything_runs(self):
        tool = WriteFileTool()
        ran, _asked = self.stand_in(tool)
        args = {"path": str(self.home / "a-note.txt"), "content": CONTENT}
        self.assertIs(reg_mod._classify_risk_tier(tool, args, "write_file"),
                      ToolRiskTier.USER_SCOPE_STATE_CHANGING)
        code, said, _states = self.send("write_file", args)
        self.assertNotEqual(code, 0)
        self.assertEqual(ran, [], "a home write ran as root")
        self.assertIn("refusing dispatch", said)
        self.assertFalse((self.home / "a-note.txt").exists())

    def test_a_write_outside_the_home_still_runs(self):
        tool = WriteFileTool()
        ran, _asked = self.stand_in(tool)
        args = {"path": "/etc/a-tool.conf", "content": CONTENT}
        self.assertIs(reg_mod._classify_risk_tier(tool, args, "write_file"),
                      ToolRiskTier.PRIVILEGED_STATE_CHANGING)
        code, _said, _states = self.send("write_file", args)
        self.assertEqual(code, 0)
        self.assertEqual(ran, [args])


if __name__ == "__main__":
    unittest.main()
