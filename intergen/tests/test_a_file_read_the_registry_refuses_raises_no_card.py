# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""/file raises no review card for a read the registry refuses before any card.

THE DEFECT. /file <path> runs read_file as a user-invoked tool
(WebServer._run_user_invoked_tool). That path raises the review card itself,
through _evaluate_tool_with_gate and _render_review_card, BEFORE the registry
dispatches the call. The registry refuses before any card a call whose act it
cannot describe (describe_call: a path under the assistant's own private
/tmp or /var/tmp), but on this path the person is asked first: the card's
what is describe_call's empty sentence, and the page draws it as "InterGen
would like to do this", with no command, for a read that the registry then
refuses after an approval.

The same holds for the registry's screen of the install's own secret files:
/file naming the install's web token raised a card naming that read, and
after an approval the registry refused it, saying no approval can authorise
it.

THE RULE PINNED HERE. A /file read that the registry refuses before any card
raises no card on this path either, and the person is told the registry's
refusal in the registry's own words, the same text its dispatch returns for
the same call; a read it would not refuse still raises its card, naming the
read. Driven through the real slash-command handler and the real registry
with the real read_file tool; the assistant's /tmp is private as under the
daemon's unit (tool_process.private_tmp_directories); the install's owning
home is a scratch directory holding a stand-in token, so no real secret is
named or read; every card is answered Deny, so no file is read.

THE TALLY. The page's own check before its card is not a call: a /file read
approved once is counted once in the usage tally, by the dispatch that
follows the approval. That case approves its one card and reads a scratch
file of its own.
"""

from __future__ import annotations

import asyncio
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from intergen import dispatch_token, tool_process
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.tool_registry import ToolRegistry
from intergen.tools.read_file import ReadFileTool
from intergen.web_server import ConnectionContext, WebServer


class _DenyingSocket:
    """Records every frame and answers a review card with Deny."""

    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.ctx: ConnectionContext | None = None

    async def send_json(self, payload: dict) -> None:
        self.sent.append(payload)
        if payload.get("type") == "gate_prompt":
            self.ctx.open_gates[payload["tool_call_id"]].set_result("deny")

    def of_type(self, kind: str) -> list[dict]:
        return [frame for frame in self.sent if frame.get("type") == kind]


def _registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(ReadFileTool())
    return registry


def _file_command(path: str) -> _DenyingSocket:
    registry = _registry()
    server = WebServer(router=mock.MagicMock(), llm=None, tools=registry,
                       governance=None)
    server._sessions = mock.MagicMock()
    ws = _DenyingSocket()
    ctx = ConnectionContext(client_id="case", source_interface="web", ws=ws)
    ws.ctx = ctx

    async def run() -> None:
        await server._handle_slash_command(ctx, {"command": "/file", "path": path})
        for task in list(ctx.tool_tasks):
            await asyncio.wait_for(task, timeout=30)

    with mock.patch.object(tool_process, "private_tmp_directories",
                           return_value=("/tmp", "/var/tmp")):
        asyncio.run(run())
    return ws


def _dispatched(path: str) -> str:
    """What the registry's own dispatch returns for the call /file builds."""
    call = ToolCall(name="read_file", arguments={"path": path},
                    call_id=uuid.uuid4().hex[:12],
                    source_of_request=Provenance.USER_DIRECT)
    with mock.patch.object(tool_process, "private_tmp_directories",
                           return_value=("/tmp", "/var/tmp")):
        result = _registry().execute(call)
    assert not result.success and not result.executed, result
    return result.content


def _told(ws: _DenyingSocket) -> str:
    """The text the page is given for the call's outcome."""
    done = ws.of_type("tool_executed")
    assert len(done) == 1, ws.sent
    return done[0].get("full_output") or done[0]["summary"]


class _StandInOwningHome:
    """The install's owning home as a scratch directory holding a stand-in
    web token, so the secret screen is driven without naming a real secret."""

    def __enter__(self) -> Path:
        self._tmp = tempfile.TemporaryDirectory(prefix="owning-home-")
        home = Path(self._tmp.name)
        token = home / ".config" / "intergen" / "web-token"
        token.parent.mkdir(parents=True)
        token.write_text("STAND-IN-TOKEN-OF-THE-CASE\n", encoding="utf-8")
        self._patch = mock.patch.object(dispatch_token, "_owning_home",
                                        return_value=home)
        self._patch.start()
        assert token in dispatch_token.install_secret_paths()
        return token

    def __exit__(self, *exc) -> None:
        self._patch.stop()
        self._tmp.cleanup()


class AFileReadTheRegistryRefusesRaisesNoCard(unittest.TestCase):

    def test_a_path_in_the_assistants_tmp_raises_no_card(self):
        ws = _file_command("/tmp/notes.txt")
        cards = [frame["card"] for frame in ws.of_type("gate_prompt")]
        self.assertEqual(
            cards, [],
            "a /file read the registry refuses before any card raised a review "
            f"card first: {cards!r}")

    def test_the_install_web_token_raises_no_card(self):
        with _StandInOwningHome() as token:
            ws = _file_command(str(token))
        cards = [frame["card"] for frame in ws.of_type("gate_prompt")]
        self.assertEqual(
            cards, [],
            "a /file read of the install's own web token raised a review card "
            f"first: {cards!r}")

    def test_the_person_is_told_the_registrys_own_refusal(self):
        with _StandInOwningHome() as token:
            for path in ("/tmp/notes.txt", str(token)):
                with self.subTest(path=path):
                    self.assertEqual(_told(_file_command(path)), _dispatched(path))

    def test_control_a_path_elsewhere_raises_its_card_naming_the_read(self):
        ws = _file_command("/srv/notes.txt")
        cards = [frame["card"] for frame in ws.of_type("gate_prompt")]
        self.assertEqual(len(cards), 1, cards)
        self.assertEqual(cards[0]["what"], "Read the file /srv/notes.txt.")


class _ApprovingSocket(_DenyingSocket):
    """Records every frame and answers a review card with Allow once."""

    async def send_json(self, payload: dict) -> None:
        self.sent.append(payload)
        if payload.get("type") == "gate_prompt":
            self.ctx.open_gates[payload["tool_call_id"]].set_result("allow")


class AFileReadApprovedOnceIsCountedOnce(unittest.TestCase):

    def test_a_read_approved_once_counts_read_file_once(self):
        registry = _registry()
        server = WebServer(router=mock.MagicMock(), llm=None, tools=registry,
                           governance=None)
        server._sessions = mock.MagicMock()
        ws = _ApprovingSocket()
        ctx = ConnectionContext(client_id="case", source_interface="web", ws=ws)
        ws.ctx = ctx
        with tempfile.TemporaryDirectory(prefix="file-read-") as scratch:
            path = Path(scratch) / "notes.txt"
            path.write_text("a note of the case\n", encoding="utf-8")

            async def run() -> None:
                await server._handle_slash_command(
                    ctx, {"command": "/file", "path": str(path)})
                for task in list(ctx.tool_tasks):
                    await asyncio.wait_for(task, timeout=30)

            # No directory is the assistant's private one here, so the read
            # of the scratch file is not refused wherever the case runs.
            with mock.patch.object(tool_process, "private_tmp_directories",
                                   return_value=()):
                asyncio.run(run())
        self.assertEqual(len(ws.of_type("gate_prompt")), 1, ws.sent)
        done = ws.of_type("tool_executed")
        self.assertTrue(len(done) == 1 and done[0]["success"], ws.sent)
        self.assertEqual(registry.get_tool_call_counts(), {"read_file": 1})


if __name__ == "__main__":
    unittest.main()
