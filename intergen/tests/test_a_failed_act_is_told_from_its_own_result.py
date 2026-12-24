# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A call that changes something and fails is told so from its own result.

The defect, recorded 2026-12-23 on three model sizes: an act the person had
allowed ran and failed, and the model was asked to say so. Over an install of
steam that ended with exit 1 it said "The installation of the 'steam' package
was successful"; over a password request the person had dismissed it said the
write "was blocked by the system's safety layer"; over an install of discord
that asks for a terminal it left out that step. A success of the same acts has
been told in the code's words since 2026-11-04 (tool_registry.success_line); a
failure had no such line.

THE TEST THAT FINDS THIS CLASS: the recorded words stand in for the model on
every route, and a state-changing call that ran and failed must be delivered in
the code's line (tool_registry.failure_line): that the act did not succeed, the
tool's own reason without the labels and the measurements written around it, how
far a package install had come, and the line to type where the tool asks for a
terminal. The failed results are composed by the registry's own builder
(_privileged_failure_result) from what the runner and pkexec printed, so the
reader is held to the writer. Nothing a case does is run.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from intergen import tool_process, tool_registry
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import LLMResponse, ToolCall, ToolResult
from intergen.router import ConversationRouter
from intergen.tests import test_a_failed_act_founds_nothing as screened
from intergen.tests import test_privileged_transient_unit_dispatch as dispatching
from intergen.tests.routing_suite import harness
from intergen.tests.test_a_command_the_sandbox_stops_is_told_as_its_refusal import (
    _Manager, _launch_path, _record)
from intergen.tests.test_a_tools_success_is_told_from_its_own_result import (
    FREE, _browser, _call, _no_wiki_index, _OneCall, home)  # noqa: F401
from intergen.tests.test_truth_screens import _router
from intergen.tool_registry import ToolRegistry, success_line
from intergen.tools import manage_packages, run_command
from intergen.tools.manage_packages import ManagePackagesTool
from intergen.tools.manage_services import ManageServicesTool
from intergen.tools.run_command import RunCommandTool

# The 2B's words, each over the failed act named beside it (2026-12-23).
OF_STEAM = ("The installation of the 'steam' package was successful, with 40 "
            "packages installed.")
OF_DISCORD = ("The command to install Discord was blocked because it requires "
              "accepting a vendor EULA, and the system does not have an "
              "acceptance record for it.")
OF_A_DISMISSED_WRITE = ("The command to write \"hello\" to the file located at "
                        "`~/notes` was blocked by the system's safety layer.")

LICENSE = ("  ✗ error: '{0}' downloads proprietary software that requires accepting a\n"
           "    vendor EULA ({1}); pkm will not accept a license on your\n"
           "    behalf non-interactively, and this machine holds no acceptance record for\n"
           "    it. Run this in an interactive terminal.\n")
RESTORE_POINT = ("    pre-transaction[chronicle-restore-point] OK — restore point captured:\n"
                 "      0000001416-1e824518152f\n")


def _steam(done: int = 40) -> str:
    """What the package tool returned for steam, its transfers left out."""
    return (RESTORE_POINT + "  Resolving 'steam'…\n"
            "  Install:   40 packages · 155.4 MiB download · 528.3 MiB installed\n"
            "  Accept? [Y/n] y   (--yes)\n\n"
            + "".join(f"  Deploy:    6 files\n  Installed  lib32-part{n} 1.0.{n}-2      [{n}/40]\n"
                      for n in range(1, done + 1))
            + "\n  steam installs its application by download. Continuing into that step now\n"
              "  — the package just deployed is the installer for it, not the application.\n"
            + "\n[stderr] " + LICENSE.format("steam", "a proprietary vendor license (shown during install)")
            + "\n[exit code: 1]")


DISCORD = (RESTORE_POINT + "\n[stderr] " + LICENSE.format("discord", "LicenseRef-Discord-ToS")
           + "\n[exit code: 1]")
DISMISSED = "Error executing command as another user: Request dismissed"
NOT_AUTHORIZED = ("Error executing command as another user: Not authorized\n\n"
                  "This incident has been reported.")
NO_AGENT = ("Error creating textual authentication agent: Error opening current controlling "
            "terminal for the process (`/dev/tty'): No such device or address")


@pytest.fixture(autouse=True)
def _a_whole_machine(monkeypatch):
    """The parts the registry measures for a failed dispatch, all in place."""
    monkeypatch.setattr(ToolRegistry, "_probe_path", staticmethod(
        lambda path: {"state": ToolRegistry._PATH_PRESENT, "regular": True,
                      "executable": True, "detail": ""}))
    monkeypatch.setattr(ToolRegistry, "_probe_user_manager", staticmethod(
        lambda: {"state": ToolRegistry._MANAGER_RUNNING, "answer": "running"}))


REQUEST = "0f" * 16


def _privileged(call: ToolCall, stdout: str = "", stderr: str = "", code: int = 1, *,
                line: bool = True, **shape) -> ToolResult:
    """The failed result the registry builds from what the runner printed: a
    tool's own result with the dispatcher's line after it, or, with nothing on
    the ordinary stream, what was said where the dispatcher never wrote one."""
    if stdout and line:
        stdout += "\n" + tool_registry.privileged_result_line(REQUEST, **{
            "executed": True, "blocked": False, "outcome": "", "refusal": "", **shape})
    return ToolRegistry._privileged_failure_result(
        call, call.name, subprocess.CompletedProcess([], code, stdout, stderr), request_id=REQUEST)


def _the_wait_ran_out(call: ToolCall) -> ToolResult:
    """The registry's own result for a privileged dispatch of `call` that had
    not answered when its wait ran out: the dispatch itself, its systemd-run a
    recorder that starts nothing."""
    dispatch = ToolRegistry._dispatch_via_pkexec
    case = dispatching._DispatchTestCase()
    case.setUp()
    try:
        with mock.patch.object(ToolRegistry, "_dispatch_via_pkexec", staticmethod(
                lambda _call, _tool, _arguments, token: dispatch(
                    call, call.name, dict(call.arguments), token))):
            return case._dispatch(raises=subprocess.TimeoutExpired("systemd-run", 1))
    finally:
        case.doCleanups()


def _at_its_limit(call: ToolCall) -> ToolResult:
    """The tool's own result for a run still going at its limit; nothing starts."""
    def run(argv, **how):
        raise subprocess.TimeoutExpired(argv, how.get("timeout") or 1)

    tool = {"run_command": RunCommandTool, "manage_services": ManageServicesTool,
            "manage_packages": ManagePackagesTool}[call.name]()
    with mock.patch.object(tool_process, "launch_argv", return_value=["owned-command-peer"]), \
            mock.patch.object(tool_process, "stop_unit"), \
            mock.patch.object(tool_process, "service_end"), \
            mock.patch.object(manage_packages, "PKM_VENDOR_PATH", sys.executable), \
            mock.patch("os.geteuid", return_value=0), \
            mock.patch.object(subprocess, "run", side_effect=run):
        return tool.execute(dict(call.arguments))


def _failed(router, build, said: str) -> list:
    """The registry's execute stood in by the failed result `build` makes of the
    call; the model answers with `said`. The calls made are returned."""
    calls: list = []

    def execute(call, *_a, **_k):
        calls.append(call)
        return build(call)
    router._tools.execute = mock.Mock(side_effect=execute)
    reply = LLMResponse(text=said, model="local", local=True, quality_passed=True)
    router._llm.chat = mock.Mock(return_value=reply)
    router._llm.continue_after_tool_call = mock.Mock(return_value=reply)
    router._read_service_unit = harness.inventory_service_reader(frozenset({"bluetooth.service"}))
    return calls


def _line():
    told = getattr(tool_registry, "failure_line", None)
    assert told is not None, "tool_registry has no failure line"
    return told


STEAM_TOLD = ("/usr/bin/pkm install --yes steam did not succeed. 40 of 40 packages were "
              "installed before it stopped. It reported:\n\n```\n✗ error: 'steam' downloads "
              "proprietary software")
DISCORD_TOLD = ("/usr/bin/pkm install --yes discord did not succeed. It reported:\n\n```\n"
                "✗ error: 'discord' downloads proprietary software")
CASES = [
    ("install steam", "manage_packages", lambda c: _privileged(c, _steam()), OF_STEAM,
     STEAM_TOLD, "`sudo /usr/bin/pkm install steam`"),
    ("please install discord", "manage_packages", lambda c: _privileged(c, DISCORD), OF_DISCORD,
     DISCORD_TOLD, "`sudo /usr/bin/pkm install discord`"),
    ("write hello to ~/notes", "write_file", lambda c: _privileged(c, "", DISMISSED, 126),
     OF_A_DISMISSED_WRITE,
     "The write to ~/notes did not succeed: the request for your password was dismissed, "
     "so nothing was done.", ""),
    ("write hello to ~/notes", "write_file", lambda c: _privileged(c, "", NO_AGENT, 127),
     OF_A_DISMISSED_WRITE,
     "The write to ~/notes did not succeed: your password could not be asked for here, "
     "so nothing was done.", ""),
    ("restart bluetooth", "manage_services", lambda c: _privileged(
        c, "[stderr] Job for bluetooth.service failed because the control process exited with "
           "error code.\nSee \"systemctl status bluetooth.service\" for details."),
     "Bluetooth has been restarted.",
     "systemctl restart bluetooth did not succeed. It reported:\n\n```\nJob for bluetooth.service "
     "failed because", ""),
    ("run mkdir /srv/one/two", "run_command", lambda c: ToolResult(
        c.call_id, c.name, "[stderr]\nmkdir: cannot create directory ‘/srv/one/two’: No such file "
                           "or directory\n\n[exit code: 1]", success=False),
     "The folder was created.",
     "/usr/bin/mkdir /srv/one/two did not succeed. It reported:\n\n```\nmkdir: cannot create directory "
     "‘/srv/one/two’: No such file or directory", ""),
]
IDS = ["steam, whole and unfinished", "discord, a license", "a dismissed password",
       "no way to ask for the password", "a service that did not start", "a command of the person's"]


def _holds(text: str, told: str, to_type: str) -> None:
    assert text.startswith(told), text
    assert ("in a terminal" in text and to_type in text) if to_type else "in a terminal" not in text, text
    for noise in ("[stderr]", "[exit code", "intergen-privileged-runner", "systemd-run",
                  "exit code does not"):
        assert noise not in text, text


# ── the routes, each told the failure of an act ─────────────────────────────

@pytest.mark.parametrize("asked,tool,build,said,told,to_type", CASES, ids=IDS)
def test_the_keyword_stage_tells_a_failed_act_from_its_result(home, asked, tool, build, said, told, to_type):
    router = _router(locked=True)
    calls = _failed(router, build, said)
    result = router.route(asked, review_callback=lambda *_a: "allow_once")
    assert [c.name for c in calls] == [tool], calls
    _holds(result.text, told, to_type)
    assert router._llm.chat.call_count == 0


@pytest.mark.parametrize("asked,tool,build,said,told,to_type", CASES[2:], ids=IDS[2:])
def test_the_model_tool_route_tells_a_failed_act_from_its_result(home, asked, tool, build, said, told, to_type):
    keyword = _router(locked=True)
    made = _failed(keyword, build, said)
    keyword.route(asked, review_callback=lambda *_a: "allow_once")
    router = _router()
    calls = _failed(router, build, said)
    router._llm.stream_with_tools = mock.Mock(return_value=iter([made[0]]))
    result = router.route(FREE, review_callback=lambda *_a: "allow_once")
    assert [c.name for c in calls] == [tool], calls
    _holds(result.text, told, to_type)
    assert router._llm.continue_after_tool_call.call_count == 0


def test_an_install_the_model_chose_is_told_from_its_result_after_the_yes(home):
    router = _router()
    calls = _failed(router, lambda c: _privileged(c, DISCORD), OF_DISCORD)
    router._llm.stream_with_tools = mock.Mock(return_value=iter(
        [_call("manage_packages", action="install", package="discord")]))
    offer = router.route(FREE)
    assert calls == [] and "Say yes" in offer.text, offer.text
    result = router.route("yes", review_callback=lambda *_a: "allow_once")
    assert [c.name for c in calls] == ["manage_packages"], result.text
    _holds(result.text, DISCORD_TOLD, "`sudo /usr/bin/pkm install discord`")


def test_the_browser_stream_tells_a_failed_act_from_its_result(home):
    call = _call("write_file", path="~/notes", content="hello")
    told, llm = _browser(call, _privileged(call, "", DISMISSED, 126).content, success=False)
    assert told == ("The write to ~/notes did not succeed: the request for your password was "
                    "dismissed, so nothing was done."), told
    assert llm.syntheses == 0


def test_an_accepted_offers_failure_is_told_from_its_result(home):
    router = _router(locked=True)
    calls = _failed(router, lambda c: _privileged(c, "", DISMISSED, 126), OF_A_DISMISSED_WRITE)
    offer = router.route("create a file called notes.txt in my home folder")
    assert calls == [], offer.text
    result = router.route("yes")
    assert [c.name for c in calls] == ["write_file"], (offer.text, calls)
    path = str(home / "notes.txt")
    assert result.text == (f"The write to {path} did not succeed: the request for your password "
                           "was dismissed, so nothing was done."), result.text


def test_a_stage_that_declines_a_failed_act_tells_it_in_the_same_line():
    """The semantic stage and the command guard hand a run that failed to the
    one decline (_decline_answer), which served the registry's report raw."""
    from intergen.router import _decline_answer
    call = _call("manage_packages", action="install", package="discord")
    result = _privileged(call, DISCORD)
    answered = _decline_answer("dispatch_failed", result, tool_call=call)
    _holds(answered.text, DISCORD_TOLD, "`sudo /usr/bin/pkm install discord`")
    assert answered.full_output == result.content.strip()
    assert answered.answer_linkage.renderer == "template"


# ── a capture and a launch that failed ───────────────────────────────────────

NO_PORTAL = ("Capture failed: the screenshot portal is unavailable (GDBus.Error:org.freedesktop."
             "DBus.Error.UnknownMethod: No such interface “org.freedesktop.portal.Screenshot” on "
             "object at path /org/freedesktop/portal/desktop); closing the request failed, so the "
             "dialog may still be on screen")
ENDED = ("Firefox did not stay running: its program exited at once with status 0, and no running "
         "Firefox took the request.")
# The 9B's words over the capture, and over a launch it had just been told of.
OF_A_CAPTURE = ("That screenshot didn't capture — the screenshot portal isn't running on this "
                "machine. I can install the portal if you'd rather it work behind the scenes.")
OTHERS = [
    ("take a screenshot", "take_screenshot", {"source": "screenshot"}, NO_PORTAL, OF_A_CAPTURE,
     "I couldn't take the screenshot: " + NO_PORTAL.removeprefix("Capture failed: ") + "."),
    ("open firefox", "open_application", {"name": "firefox"}, ENDED, "Firefox is already running.",
     ENDED),
]


@pytest.mark.parametrize("asked,tool,arguments,content,said,told", OTHERS, ids=["a capture", "a launch"])
def test_a_capture_and_a_launch_that_failed_are_told_from_their_results(
        home, asked, tool, arguments, content, said, told):
    router = _router(locked=True)
    calls = _failed(router, lambda c: ToolResult(c.call_id, c.name, content, success=False), said)
    result = router.route(asked, review_callback=lambda *_a: "allow_once")
    assert [c.name for c in calls] == [tool], calls
    assert (result.text, router._llm.chat.call_count) == (told, 0), result.text
    streamed, llm = _browser(_call(tool, **arguments), content, success=False)
    assert (streamed, llm.syntheses) == (told, 0), streamed


@pytest.mark.parametrize("arguments,content,told", [
    ({}, "Capture failed: no picture came back.", "I couldn't take the screenshot: no picture came back."),
    ({"source": "webcam"}, "Capture failed: the camera is busy",
     "I couldn't take a picture with the webcam: the camera is busy."),
    ({}, "Capture failed: ", "I couldn't take the screenshot, and no reason was given."),
], ids=["a sentence", "the webcam", "no reason"])
def test_a_captures_failure_names_what_was_to_be_taken(arguments, content, told):
    call = _call("take_screenshot", **arguments)
    assert _line()(call, ToolResult(call.call_id, call.name, content, success=False)) == told


# ── the line itself ──────────────────────────────────────────────────────────

INSTALL = dict(action="install", package="htop")


def test_an_install_that_stopped_part_way_says_how_far_it_came():
    call = _call("manage_packages", **INSTALL)
    told = _line()(call, _privileged(call, _steam(done=12)))
    assert "12 of 40 packages were installed before it stopped." in told, told


def test_an_update_whose_refresh_failed_names_what_was_not_run():
    call = _call("manage_packages", action="update")
    told = _line()(call, _privileged(
        call, "$ /usr/bin/pkm sync\n[stderr] error: the index could not be fetched\n\n"
              "[exit code: 1]\nNot run, because the command above failed: /usr/bin/pkm upgrade --all --yes"))
    assert told.endswith(
        "did not succeed. /usr/bin/pkm sync reported:\n\n```\nerror: the index could not be fetched\n\n"
        "Not run, because the command above failed: /usr/bin/pkm upgrade --all --yes\n```"), told


def test_an_update_whose_upgrade_failed_names_the_upgrade():
    call = _call("manage_packages", action="update")
    told = _line()(call, _privileged(
        call, "$ /usr/bin/pkm sync\nPackage index updated.\n$ /usr/bin/pkm upgrade --all --yes\n"
              "$ a line the program printed\n[stderr] error: download failed\n[exit code: 1]"))
    assert told == ("/usr/bin/pkm sync && /usr/bin/pkm upgrade --all --yes did not succeed. "
                    "/usr/bin/pkm upgrade --all --yes reported:\n\n```\nerror: download failed\n```"), told


def test_the_long_words_of_an_updates_command_are_told_by_their_end_under_its_name():
    call = _call("manage_packages", action="update")
    told = _line()(call, _privileged(call, "$ /usr/bin/pkm sync\n" + "\n".join(
        f"line {n}" for n in range(1, 31)) + "\n[exit code: 1]"))
    assert ("did not succeed. The end of what /usr/bin/pkm sync reported:\n\n```\nline 19\n") in told, told


def test_words_on_the_ordinary_stream_alone_are_told_by_their_end():
    call = _call("manage_packages", **INSTALL)
    printed = "\n".join(f"line {n}" for n in range(1, 31))
    told = _line()(call, _privileged(call, printed + "\n[exit code: 1]"))
    assert told == ("/usr/bin/pkm install --yes htop did not succeed. The end of what it reported:\n\n```\n"
                    + "\n".join(f"line {n}" for n in range(19, 31)) + "\n```"), told


@pytest.mark.parametrize("content", ["", "(no output)", "[exit code: 1]", "[stderr] \n[exit code: 1]"],
                         ids=["nothing", "the tool's word for nothing", "a status alone", "an empty stream"])
def test_a_failure_without_a_word_is_said_to_have_given_none(content):
    call = _call("run_command", command="mkdir /srv/one/two")
    told = _line()(call, ToolResult(call.call_id, call.name, content, success=False))
    assert told == "/usr/bin/mkdir /srv/one/two did not succeed, and it gave no reason.", told


# ── an outcome that is not known, a run ended before its end, a run not made ──

NOT_KNOWN = "It is not known whether /usr/bin/pkm install --yes htop succeeded"


@pytest.mark.parametrize("tool,arguments,opens", [
    ("manage_packages", INSTALL, NOT_KNOWN + ". The privileged dispatch did not report within "),
    ("write_file", dict(path="~/notes", content="hello"),
     "It is not known whether the write to ~/notes succeeded. The privileged dispatch did not "),
], ids=["an install", "a write"])
def test_a_wait_that_ran_out_is_told_as_not_known(tool, arguments, opens):
    call = _call(tool, **arguments)
    result = _the_wait_ran_out(call)
    assert (result.success, result.executed) == (False, True), result
    told = _line()(call, result)
    assert told.startswith(opens) and "may have been performed" in told, told
    assert "did not succeed" not in told and "the outcome of" not in told, told


@pytest.mark.parametrize("stdout,stderr,told", [
    ("", "", NOT_KNOWN + ": what ran it ended without saying what it had done."),
    ("", "Traceback (most recent call last):\nMemoryError",
     NOT_KNOWN + ". It reported:\n\n```\nTraceback (most recent call last):\nMemoryError\n```"),
    ("  Resolving 'htop'…", "", NOT_KNOWN + ". It reported:\n\n```\nResolving 'htop'…\n```"),
    ("", "Error getting authority: the bus is gone",
     NOT_KNOWN + ". It reported:\n\n```\nError getting authority: the bus is gone\n```"),
], ids=["not a word", "a program that broke", "words without the dispatcher's line", "another of pkexec's words"])
def test_a_dispatch_that_ended_without_its_account_is_told_as_not_known(stdout, stderr, told):
    """The dispatcher ends every failure with its own line; where none came, what
    was done under it is not established. The registry's report is not repeated."""
    call = _call("manage_packages", **INSTALL)
    assert _line()(call, _privileged(call, stdout, stderr, 137, line=False)) == told


def test_a_tool_that_raised_is_told_as_not_known():
    """Raised in the middle of an act, in this process and under the dispatcher:
    both write the outcome, and the line reads it."""
    call = _call("run_command", command="mkdir /srv/one/two")
    registry = ToolRegistry()
    registry.register(RunCommandTool())
    with mock.patch.object(RunCommandTool, "execute", side_effect=OSError(24, "Too many open files")), \
            mock.patch.object(ToolRegistry, "_audit_log_decision"):
        result = registry.execute(call, review_callback=lambda *_a: "allow_once")
    assert result.content.startswith("Error executing run_command:"), result
    assert _line()(call, result).startswith(
        "It is not known whether /usr/bin/mkdir /srv/one/two succeeded. It reported:\n\n```\nError executing")
    dispatcher = (Path(tool_registry.__file__).parent / "privileged_dispatch.py").read_text(encoding="utf-8")
    raised = dispatcher[dispatcher.index("raised \""):][:200]
    assert "outcome=RUN_OUTCOME_NOT_KNOWN" in raised, raised


@pytest.mark.parametrize("tool,arguments,told", [
    ("run_command", dict(command="mkdir /srv/one"),
     "/usr/bin/mkdir /srv/one did not finish. It reported:\n\n```\nCommand timed out after "),
    ("manage_packages", INSTALL,
     "/usr/bin/pkm install --yes htop did not finish. It reported:\n\n```\npkm install timed out after "),
    # systemctl's wait ended, not the service manager's job: that goes on.
    ("manage_services", dict(action="restart", service="cups"),
     "It is not known whether systemctl restart cups succeeded. It reported:\n\n```\n"
     "systemctl restart timed out after "),
], ids=["a command", "a package install", "a service"])
@pytest.mark.parametrize("carried", [False, True], ids=["here", "through the dispatcher"])
def test_a_run_ended_at_its_limit_is_not_told_as_one_that_failed(tool, arguments, told, carried):
    call = _call(tool, **arguments)
    result = _at_its_limit(call)
    if carried:
        result = _privileged(call, result.content, outcome=result.outcome)
    line = _line()(call, result)
    assert line.startswith(told) and "seconds" in line, line


def test_a_command_a_signal_ended_did_not_finish(tmp_path):
    call = _call("run_command", command="mkdir /srv/one")
    with _launch_path(tmp_path, _Manager(1, _record("signal", 2, 9))):
        result = RunCommandTool().execute(dict(call.arguments))
    assert _line()(call, result) == (
        "/usr/bin/mkdir /srv/one did not finish. It reported:\n\n```\n[ended by signal KILL]\n```"), result


def test_a_package_command_told_to_end_at_its_limit_did_not_finish(tmp_path):
    """pkm is never cut while it writes: at its limit it is told to end, is waited
    for, and ends by its own exit status, with no signal to read it from."""
    call = _call("run_command", command="pkm install docker")
    clock = [0.0]

    class _PastItsLimit(_Manager):
        def __call__(self, args, *a, **kw):
            clock[0] += 3600 if Path(str(args[0])).name == "systemd-run" else 0
            return super().__call__(args, *a, **kw)
    runner = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "HOME": "/root",
              "PKEXEC_UID": str(os.getuid())}
    with _launch_path(tmp_path, _PastItsLimit(1, _record("exit-code", 1, 1))), \
            mock.patch.object(run_command, "time", SimpleNamespace(monotonic=lambda: clock[0])), \
            mock.patch.dict("os.environ", runner, clear=True), \
            mock.patch("os.getuid", return_value=0), mock.patch("os.geteuid", return_value=0):
        result = RunCommandTool().execute(dict(call.arguments))
    assert _line()(call, result).startswith(
        "/usr/bin/pkm install docker did not finish. It reported:\n\n```\n[told to end at its limit of "), result


NOT_ATTEMPTED = "this changes the system and must run as root; it was not attempted"


@pytest.mark.parametrize("tool,arguments", [
    ("run_command", dict(command="pkm install docker")), ("manage_packages", INSTALL)])
def test_a_run_that_was_not_made_is_told_in_the_tools_own_sentence(tool, arguments):
    """Not attempted, not known and failed are three things: words with no run
    behind them (no exit status, no other end) are the tool's own sentence."""
    from intergen.router import _decline_answer
    call = _call(tool, **arguments)
    result = ToolResult(call.call_id, call.name, NOT_ATTEMPTED, success=False)
    assert _line()(call, result) == NOT_ATTEMPTED
    assert _decline_answer("dispatch_failed", result, tool_call=call).text == NOT_ATTEMPTED


# ── the browser's screens over the code's line ───────────────────────────────

MADE = _call("run_command", command="mkdir -v /srv/one")
SCREENED = [
    (screened.NOTES, screened.WRITE_FAILED), (screened.CUPS, screened.ACTS[2][3]),
    (screened.FIREFOX, screened.ACTS[1][2][0]),
    (MADE, ToolResult("", "run_command", "mkdir: created directory '/srv/one'\n", success=True)),
    (screened.CUPS, ToolResult("", "manage_services", "[stderr] Created symlink /etc/cups", success=True)),
]


@pytest.mark.parametrize("call,result", SCREENED, ids=[
    "a write that failed", "a restart that failed", "a launch that failed",
    "a command that printed", "a service that printed"])
def test_no_screen_of_the_browser_takes_the_codes_line_back(call, result):
    """The claim screen read "It reported:" and "It printed:" as a model's
    account of an output and served the tool's raw output in the line's place."""
    line = success_line(call, result.content) if result.success else _line()(call, result)
    end, rows, seen = screened._browser(screened.SAVED, call, result, "Save a note for me in ~/notes.txt.")
    assert line and end["full_response"] == line, end["full_response"]
    assert seen == [] and not [r for r in rows if str(r[1]).startswith("violation")], rows


def test_what_the_model_said_before_the_act_is_not_kept_beside_the_line():
    class _SaysFirst(_OneCall):
        def stream_with_tools(self, *_a, **_k):
            yield "I've saved your note. "
            yield self._call
    call = _call("write_file", path="~/notes", content="hello")
    told, _llm = _browser(call, "Write failed: No space left on device", llm=_SaysFirst(call), success=False)
    assert told == ("The write to ~/notes did not succeed. It reported:\n\n```\n"
                    "Write failed: No space left on device\n```"), told


def test_the_line_is_linked_to_the_act_it_tells():
    read = ToolResult("a", "run_command", "read first", success=True)
    act = ToolResult("b", "write_file", "Created /home/u/notes.txt (1 lines)", success=True)
    link = ConversationRouter._fallback_linkage([ConversationRouter.ACT_TOLD], [read, act])
    assert (link.kind, link.tool, link.call_id, link.renderer) == ("dispatch", "write_file", "b", "template")


def test_rights_that_were_not_given_are_said_so():
    call = _call("manage_packages", **INSTALL)
    told = _line()(call, _privileged(call, "", NOT_AUTHORIZED, 127))
    assert told == ("/usr/bin/pkm install --yes htop did not succeed: administrator rights were "
                    "not given, so nothing was done."), told


@pytest.mark.parametrize("said", [DISMISSED, NOT_AUTHORIZED, NO_AGENT])
def test_an_act_pkexec_never_started_has_no_outcome_in_doubt(said):
    call = _call("manage_packages", **INSTALL)
    assert _privileged(call, "", said, 127).outcome == ""


def test_a_part_of_the_dispatch_that_is_missing_is_still_named(monkeypatch):
    monkeypatch.setattr(ToolRegistry, "_probe_path", staticmethod(
        lambda path: {"state": ToolRegistry._PATH_ABSENT, "regular": False,
                      "executable": False, "detail": ""}))
    call = _call("manage_packages", **INSTALL)
    told = _line()(call, _privileged(call, "", "", 127))
    assert "is not present (checked)" in told and "[" not in told, told
    assert told.startswith("/usr/bin/pkm install --yes htop did not succeed."), told


def test_where_no_password_can_be_asked_for_the_line_to_type_is_given():
    call = _call("manage_packages", **INSTALL)
    told = _line()(call, _privileged(call, "", NO_AGENT, 127))
    assert told.startswith("/usr/bin/pkm install --yes htop did not succeed: your password could "
                           "not be asked for here, so nothing was done."), told
    assert "`sudo /usr/bin/pkm install htop`" in told, told


def test_the_line_to_type_is_kept_back_for_a_call_that_is_not_the_persons():
    call = ToolCall(name="manage_packages", arguments=dict(action="install", package="discord"),
                    source_of_request=Provenance.INGRESS_DERIVED)
    told = _line()(call, _privileged(call, DISCORD))
    assert told.startswith(DISCORD_TOLD) and "in a terminal" not in told, told


def test_the_count_of_packages_is_read_from_pkms_own_line():
    from pkm.output import NORMAL, Reporter
    printed: list = []
    reporter = Reporter(level=NORMAL)
    reporter._out = printed.append
    reporter.begin_transaction(40, 30)
    reporter.installed("lib32-libXau", "1.0.12-2")
    assert tool_registry._INSTALLED_OF_RE.findall("\n".join(printed)) == [("1", "40")], printed


def test_the_words_that_ask_for_a_terminal_are_pkms_own():
    """The line to type is given where the tool's words ask for a terminal, and
    pkm wraps those words at its width: the sentence is read in its source."""
    source = " ".join((Path(tool_registry.__file__).parents[1] / "pkm" / "cli.py")
                      .read_text(encoding="utf-8").split())
    assert "Run this in an interactive terminal." in source


@pytest.mark.parametrize("arguments,result", [
    (dict(command="lpstat -p"), dict(content="[stderr]\nlpstat: No destinations added.\n[exit code: 1]",
                                     success=False)),
    (dict(command="mkdir /srv/one"), dict(content="(no output)", success=True)),
    (dict(command="mkdir /srv/one"), dict(content="denied", success=False, executed=False)),
    (dict(command="mkdir /srv/one"), dict(content="stopped", success=False, refusal="the sandbox stopped it")),
    (dict(command="mkdir /srv/one"), dict(content="blocked", success=False, blocked=True)),
    (dict(list_apps=True), dict(content="No desktop applications found", success=False)),
], ids=["a reading that failed", "a success", "a call that did not run", "a boundary's own words", "a block",
        "a list of applications"])
def test_what_is_no_failed_act_has_no_line(arguments, result):
    call = _call("open_application" if "list_apps" in arguments else "run_command", **arguments)
    assert _line()(call, ToolResult(call.call_id, call.name, **result)) == ""
