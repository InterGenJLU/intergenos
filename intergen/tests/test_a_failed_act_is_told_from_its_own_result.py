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

import subprocess
from pathlib import Path
from unittest import mock

import pytest

from intergen import tool_registry
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import LLMResponse, ToolCall, ToolResult
from intergen.tests.routing_suite import harness
from intergen.tests.test_a_tools_success_is_told_from_its_own_result import (
    FREE, _browser, _call, _no_wiki_index, home)  # noqa: F401
from intergen.tests.test_truth_screens import _router
from intergen.tool_registry import ToolRegistry

# The 2B's words, each over the failed act named beside it (2026-12-23).
OF_STEAM = ("The installation of the 'steam' package was successful, with 40 "
            "packages installed.")
OF_DISCORD = ("The command to install Discord was blocked because it requires "
              "accepting a vendor EULA, and the system does not have an "
              "acceptance record for it.")
OF_A_DISMISSED_WRITE = ("The command to write \"hello\" to the file located at "
                        "`~/notes` was blocked by the system's safety layer.")

LICENCE = ("  ✗ error: '{0}' downloads proprietary software that requires accepting a\n"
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
            + "\n[stderr] " + LICENCE.format("steam", "a proprietary vendor license (shown during install)")
            + "\n[exit code: 1]")


DISCORD = (RESTORE_POINT + "\n[stderr] " + LICENCE.format("discord", "LicenseRef-Discord-ToS")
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


def _privileged(call: ToolCall, stdout: str = "", stderr: str = "", code: int = 1) -> ToolResult:
    """The failed result the registry builds from what the runner printed."""
    return ToolRegistry._privileged_failure_result(
        call, call.name, subprocess.CompletedProcess([], code, stdout, stderr))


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
              "installed before it stopped. It reported:\n✗ error: 'steam' downloads "
              "proprietary software")
DISCORD_TOLD = ("/usr/bin/pkm install --yes discord did not succeed. It reported:\n"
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
     "systemctl restart bluetooth did not succeed. It reported:\nJob for bluetooth.service "
     "failed because", ""),
    ("run mkdir /srv/one/two", "run_command", lambda c: ToolResult(
        c.call_id, c.name, "[stderr]\nmkdir: cannot create directory ‘/srv/one/two’: No such file "
                           "or directory\n\n[exit code: 1]", success=False),
     "The folder was created.",
     "/usr/bin/mkdir /srv/one/two did not succeed. It reported:\nmkdir: cannot create directory "
     "‘/srv/one/two’: No such file or directory", ""),
]
IDS = ["steam, whole and unfinished", "discord, a licence", "a dismissed password",
       "no way to ask for the password", "a service that did not start", "a command of the person's"]


def _holds(text: str, told: str, to_type: str) -> None:
    assert text.startswith(told), text
    assert ("in a terminal" in text and to_type in text) if to_type else "`" not in text, text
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
        "did not succeed. It reported:\nerror: the index could not be fetched\n\n"
        "Not run, because the command above failed: /usr/bin/pkm upgrade --all --yes"), told


def test_words_on_the_ordinary_stream_alone_are_told_by_their_end():
    call = _call("manage_packages", **INSTALL)
    printed = "\n".join(f"line {n}" for n in range(1, 31))
    told = _line()(call, _privileged(call, printed + "\n[exit code: 1]"))
    assert told == ("/usr/bin/pkm install --yes htop did not succeed. The end of what it reported:\n"
                    + "\n".join(f"line {n}" for n in range(19, 31))), told


@pytest.mark.parametrize("content", ["", "(no output)", "[exit code: 1]", "[stderr] \n[exit code: 1]"],
                         ids=["nothing", "the tool's word for nothing", "a status alone", "an empty stream"])
def test_a_failure_without_a_word_is_said_to_have_given_none(content):
    call = _call("run_command", command="mkdir /srv/one/two")
    told = _line()(call, ToolResult(call.call_id, call.name, content, success=False))
    assert told == "/usr/bin/mkdir /srv/one/two did not succeed, and it gave no reason.", told


def test_a_dispatch_nothing_is_known_about_does_not_repeat_the_registrys_report():
    call = _call("manage_packages", **INSTALL)
    told = _line()(call, _privileged(call, "", "", 126))
    assert told == "/usr/bin/pkm install --yes htop did not succeed, and it gave no reason.", told


def test_what_the_password_program_said_otherwise_is_told_in_its_words():
    call = _call("manage_packages", **INSTALL)
    told = _line()(call, _privileged(call, "", "Error getting authority: the bus is gone", 127))
    assert told == ("/usr/bin/pkm install --yes htop did not succeed. It reported:\n"
                    "Error getting authority: the bus is gone"), told


def test_rights_that_were_not_given_are_said_so():
    call = _call("manage_packages", **INSTALL)
    told = _line()(call, _privileged(call, "", NOT_AUTHORIZED, 127))
    assert told == ("/usr/bin/pkm install --yes htop did not succeed: administrator rights were "
                    "not given, so nothing was done."), told


def test_a_part_of_the_dispatch_that_is_missing_is_still_named(monkeypatch):
    monkeypatch.setattr(ToolRegistry, "_probe_path", staticmethod(
        lambda path: {"state": ToolRegistry._PATH_ABSENT, "regular": False,
                      "executable": False, "detail": ""}))
    call = _call("manage_packages", **INSTALL)
    told = _line()(call, _privileged(call, "", "", 127))
    assert "is not present (checked)" in told and "[" not in told, told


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
    assert told.startswith(DISCORD_TOLD) and "`" not in told, told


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
