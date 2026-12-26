# SPDX-License-Identifier: GPL-3.0-or-later
"""Check both consent surfaces with recording tools. No command is executed."""

from pathlib import Path
from unittest.mock import patch

import pytest

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import SafetyTier, ToolCall
from intergen.safety import classify_command
from intergen.tests.test_one_more_try_after_a_refused_command import on_the_bus, on_the_panel, run
from intergen.tests.test_the_tool_route_reads_the_text_as_typed import _Turns
from intergen.tool_registry import describe_call


@pytest.fixture(autouse=True)
def home(monkeypatch):
    monkeypatch.setenv("HOME", "/home/person")


@pytest.mark.parametrize("surface", [on_the_bus, on_the_panel])
@pytest.mark.parametrize("decision", ["allow_once", "deny"])
def test_the_plain_proposal_alone_reaches_review(surface, decision):
    turn, _ = surface("Delete my ~/src/node_modules folder", [run("rm -rf ~/src/node_modules")], answer=decision)
    command = "rm -r -- /home/person/src/node_modules"
    assert turn.reviews == [{"command": command}]
    assert turn.runs == ([command] if decision == "allow_once" else [])


@pytest.fixture
def router():
    return _Turns(False).router


def call(command, source=Provenance.USER_DIRECT):
    return ToolCall(name="run_command", arguments={"command": command},
                    call_id="proposal", source_of_request=source)


@pytest.mark.parametrize("flags", ["-rf", "-fr", "-r -f", "--recursive --force", "--force -R", "-Rf --"])
@pytest.mark.parametrize("path", ["/home/person/project", "/home/person/old work", "/home/person/project/"])
def test_one_folder(router, flags, path):
    before = call(f"rm {flags} '{path}'")
    after = router.ground_model_call(before, f"Delete the '{path}' folder")
    assert classify_command(before.arguments["command"]) is SafetyTier.BLOCKED
    assert classify_command(after.arguments["command"]) is SafetyTier.CONFIRM
    [(program, recursive, end, operand)] = describe_call(after).commands
    assert (Path(program).name, recursive, end, operand) == ("rm", "-r", "--", path)
    assert after.call_id == before.call_id and after.source_of_request == before.source_of_request


@pytest.mark.parametrize("command", [
    "rm -rf ~/a ~/b", "rm -rf ~/*", "rm -rf ~/a*", "rm -rf $HOME/a", "rm -rf ~/a/../b",
    "rm -rf ~/a && echo done", "env rm -rf ~/a", "rm -rfv ~/a", "rm -rf -i ~/a",
    "rm -rf ~", "rm -rf /home/person", "rm -rf /home/person/", "rm -rf /home/other/a",
    "rm -rf $HOME", "rm -rf .", "rm -rf /usr", "rm -rf /etc/cache", "rm -rf /",
    "rm -rf /tmp/a", "rm -rf ~/unrelated", "rm -rf ~/a/.", "rm -rf ~/a; true",
    "rm -r ~/a", "rm -f ~/a", "rmdir ~/a", "rm -rf ~/a | echo ok",
])
def test_other_proposals_are_untouched(router, command):
    proposal = call(command)
    assert router.ground_model_call(proposal, "Delete my ~/a folder") is proposal


@pytest.mark.parametrize("target", ["~", "~/*", "~/a/../b", "/home/person", "/home/other/a", "/etc/cache",
                                     "/tmp/a", "$HOME", ".", "~/a*", "~/a/.", "~/a/../../etc"])
def test_not_one_own_folder_even_when_named(router, target):
    proposal = call("rm -rf " + target)
    assert router.ground_model_call(proposal, f"Delete the {target} folder") is proposal


def test_outside_content_and_missing_consent(router):
    text = "Delete the ~/a folder"
    for source in (Provenance.INGRESS_DERIVED, Provenance.USER_IMPLIED):
        proposal = call("rm -rf ~/a", source)
        assert router.ground_model_call(proposal, text) is proposal
    proposal = call("rm -rf ~/a")
    assert router.ground_model_call(proposal, text, typed="") is proposal
    assert router.ground_model_call(proposal, text, typed="Delete the ~/A folder") is proposal
    for other in ("How do I delete ~/a?", "Do not delete ~/a", "run rm -rf ~/a", "Delete ~/a and ~/b"):
        assert router.ground_model_call(proposal, other) is proposal
    router._conv.ingress_tracker.record_tool_call("read_file")
    assert router.ground_model_call(proposal, text) is proposal


def test_link_out(router, tmp_path, monkeypatch):
    root = tmp_path / "person"
    root.mkdir()
    (root / "link").symlink_to(tmp_path)
    monkeypatch.setenv("HOME", str(root))
    proposal = call("rm -rf ~/link/project")
    assert router.ground_model_call(proposal, "Delete my ~/link/project folder") is proposal


def test_the_gate_still_decides(router):
    proposal = call("rm -rf ~/a")
    with patch("intergen.router.classify_command", return_value=SafetyTier.BLOCKED):
        assert router.ground_model_call(proposal, "Delete my ~/a folder") is proposal


@pytest.mark.parametrize("locked", [False, True])
@pytest.mark.parametrize("reply", ["~/Documents/backups", "it's in my Documents folder", "it's in my Documents",
                                  "delete /home/person/Documents/backups"])
def test_the_answer_to_the_location_question(locked, reply):
    session = _Turns(locked)
    first = session.route("Remove the folder named backups")
    assert "full path" in first.text and not session.calls
    second = session.route(reply)
    command = "rm -r -- /home/person/Documents/backups"
    if locked:
        assert command in second.text and "can't" in second.text
        assert not session.calls and not session.reviews
    else:
        assert session.reviews == [("run_command", {"command": command})]
        assert session.runs == [command]


@pytest.mark.parametrize("reply", ["~/Documents/other", "~/Documents/backups && echo bad", "~", "yes", "cancel"])
def test_no_other_answer_approves_a_removal(reply):
    session = _Turns(False)
    session.route("Remove the folder named backups")
    session.route(reply)
    assert not session.reviews and not session.runs


@pytest.mark.parametrize("prior", ["outside", "another turn", "decline"])
def test_only_the_next_direct_reply_can_reach_review(prior):
    session = _Turns(False)
    session.route("Remove the folder named backups")
    if prior == "outside":
        session.router._conv.ingress_tracker.record_tool_call("read_file")
    elif prior == "another turn":
        session.route("What time is it?")
        assert len(session.runs) == 1 and session.runs[0].startswith("date ")
    previous = session.calls.copy()
    session._review = lambda item, decision: session.reviews.append(item.arguments) or "deny"
    session.route("~/Documents/backups")
    assert bool(session.reviews) == (prior == "decline")
    assert session.calls == previous


@pytest.mark.parametrize("text, path", [
    ("Delete my ~/src/node_modules folder", "src/node_modules"),
    ("Delete the folder at ~/Projects/demo", "Projects/demo"),
    ("Remove my build folder in Downloads", "Downloads/build"),
])
def test_located_folder_on_both_floors(text, path):
    session = _Turns(True)
    result = session.route(text)
    command = f"rm -r -- /home/person/{path}"
    assert command in result.text and "can't" in result.text
    assert not session.calls and not session.reviews
    turn, _ = on_the_bus(text, [run(f"rm -fr ~/{path}")], answer="deny")
    assert turn.reviews == [{"command": command}]
    assert not turn.runs
