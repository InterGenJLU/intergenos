# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A held command runs as root only when its act needs root.

run_command holds a command for the person's consent (a card) when it can start
a program its options or configuration name, or when it changes something.
Being held is not a reason to run as root: run as root, a read of the person's
repository or a change to the person's own files acts with root's authority on
the person's things, after an administrator prompt the act never needed.

held_command_forms.tsv is the specification, 232 forms measured in-process: the
classifier's two held tables (each with a representative argument on a path the
person owns), every form the option guards and the git modules name, and the
unknown-command default. Per form: the act its program performs and whether
that act needs root.

* held (187): the act needs no root. Carded in all six cells, never through
  the privileged runner; approved, it runs in the person's own process. The 74
  whose representative path is under /tmp are refused before any card instead,
  since the /tmp a command sees is the assistant's own
  (test_a_path_in_the_assistants_tmp_is_refused_before_any_card); the card
  readings here are of the 113 that name no such path.
* root (21): the act is root's own. It keeps the privileged runner and its
  administrator prompt in all six cells.
* conditional (9): root only for a target that is the system's or another
  account's. Each takes the path its target needs.
* refused-or-free (15): refused before any card, or not held at all.

Every card says what the form does: its command line as it runs, and that it
runs as the person and why it asks, or that it needs administrator approval —
the web card, the desktop card and the fallback modal alike.
Nothing is executed: every tool's execute is a recorder, the privileged dispatch
a recorder, the token a stand-in, the review answers through a recorder, and
the desktop card's program is a recorder of the request it would be handed.
"""

from __future__ import annotations

import csv
import os
import re
import shlex
import shutil
import sys
from pathlib import Path

import pytest

from intergen import (
    consent_dialog, consent_dialog_proto as proto, review_modal, safety,
    tool_process, tool_registry)
from intergen.consent_dialog_sanitize import review_risk_copy, tier_effect_sentence
from intergen.interfaces.provenance import (
    ConversationTrustState, IngressTracker, Provenance, ToolRiskTier)
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.package_questions import PackageRecord
from intergen.provenance import verify_tool_call
from intergen.scanner.policy import ScannerPolicy
from intergen.tool_registry import (
    ToolRegistry, _classify_risk_tier, classification_sentence, describe_call,
    tier_needs_admin)
from intergen.tools.run_command import RunCommandTool

FORMS_TSV = Path(__file__).with_name("held_command_forms.tsv")
with FORMS_TSV.open(encoding="utf-8", newline="") as _f:
    ROWS = list(csv.DictReader(_f, delimiter="\t"))
BY_CLASS = {c: [r for r in ROWS if r["class"] == c]
            for c in ("held", "root", "conditional", "refused-or-free")}
#: The held forms a card is drawn for: those that name no path under /tmp, which
#: is the assistant's own and refused before any card.
HELD_CARDED = [r for r in BY_CLASS["held"] if "/tmp/" not in r["form"]]
HELD_COMMAND_SENTENCE = getattr(tool_registry, "HELD_COMMAND_SENTENCE", None)
ADMIN_SENTENCE = ("This changes system software or settings and needs "
                  "administrator approval.")

#: The six cells: (ingress on the conversation, declared provenance).
CELLS = [(False, Provenance.USER_DIRECT), (False, Provenance.USER_IMPLIED),
         (False, Provenance.INGRESS_DERIVED), (True, Provenance.USER_DIRECT),
         (True, Provenance.USER_IMPLIED), (True, Provenance.INGRESS_DERIVED)]
USER = ToolRiskTier.USER_SCOPE_STATE_CHANGING
ROOT = ToolRiskTier.PRIVILEGED_STATE_CHANGING


def _ids(rows):
    return [r["form"] for r in rows]


def _tracker(ingress: bool) -> IngressTracker:
    tracker = IngressTracker()
    if ingress:
        tracker.record_tool_call("web_search")
    return tracker


@pytest.fixture(autouse=True)
def _state_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


@pytest.fixture
def targets(monkeypatch, tmp_path):
    """The targets a conditional form reads, made the person's own or another
    account's: the processes it names, the machine's ptrace policy and the
    person's own site-packages."""
    home = tmp_path / "home"
    home.mkdir()
    state = {"owner": "person", "scope": 0}

    def uids(pid):
        uid = os.getuid() if state["owner"] == "person" else os.getuid() + 1
        return uid, uid, uid

    monkeypatch.setattr(safety, "_process_uids", uids)
    monkeypatch.setattr(safety, "_matching_pids", lambda *a, **k: [4242])
    monkeypatch.setattr(safety, "_ptrace_scope", lambda: state["scope"])
    monkeypatch.setattr(safety, "_persons_home", lambda: str(home))
    state["home"] = home
    return state


class _Recorders:
    """A registry whose every tool's execute, and the privileged dispatch, are
    recorders, and a review that records the card and answers as told."""

    def __init__(self, monkeypatch, answer: str):
        self.ran, self.privileged, self.cards = [], [], []
        self.answer = answer
        self.registry = ToolRegistry(scanner_policy=ScannerPolicy())
        self.registry.discover_tools()
        for name, tool in self.registry._tools.items():
            def record(arguments, _name=name):
                self.ran.append(_name)
                return ToolResult(call_id="c", name=_name, content="(recorded)", success=True)
            tool.execute = record

        def dispatch(_self, call, tool_name, arguments, token):
            self.privileged.append(tool_name)
            return ToolResult(call_id=call.call_id, name=tool_name, content="(root)", success=True)

        monkeypatch.setattr(ToolRegistry, "_dispatch_via_pkexec", dispatch)
        monkeypatch.setattr(tool_registry, "mint_token", lambda *a, **k: "stand-in-token")
        # A package that is here already raises no card, so the package is one that is not here,
        # whatever the machine under the test has.
        monkeypatch.setattr(PackageRecord, "install_plan", lambda _, name: {
            "packages": {name: "1.0-1"}, "sizes": "1 package, 1.0 MiB download, 2.0 MiB installed",
            "license": ""})

    def run(self, command: str, ingress: bool, declared: Provenance):
        call = ToolCall(name="run_command", arguments={"command": command}, call_id="c",
                        source_of_request=declared)

        def review(c, decision):
            self.cards.append(decision)
            return self.answer

        return self.registry.execute(call, ingress_tracker=_tracker(ingress),
                                     trust_state=ConversationTrustState(),
                                     review_callback=review)


def test_the_table_is_the_measured_class():
    assert len(ROWS) == 232
    assert len({r["form"] for r in ROWS}) == 232
    assert {c: len(v) for c, v in BY_CLASS.items()} == {
        "held": 187, "root": 21, "conditional": 9, "refused-or-free": 15}
    assert {r["root_needed"] for r in BY_CLASS["held"]} == {"no"}
    assert {r["root_needed"] for r in BY_CLASS["root"]} == {"yes"}
    assert {r["root_needed"] for r in BY_CLASS["conditional"]} == {"by-target"}


@pytest.mark.parametrize("row", HELD_CARDED, ids=_ids(HELD_CARDED))
def test_a_held_form_is_carded_in_every_cell_and_never_reaches_the_runner(row, monkeypatch):
    tool = RunCommandTool()
    command = row["form"]
    assert safety.classify_command(command).value == "confirm"
    tier = _classify_risk_tier(tool, {"command": command}, "run_command")
    assert tier is USER
    assert not safety.command_needs_root(command)
    rec = _Recorders(monkeypatch, "deny")
    for ingress, declared in CELLS:
        call = ToolCall(name="run_command", arguments={"command": command},
                        source_of_request=declared)
        assert not verify_tool_call(call, _tracker(ingress), ConversationTrustState(),
                                    tier).needs_pkexec
        result = rec.run(command, ingress, declared)
        assert result.executed is False
    assert len(rec.cards) == 6, "a card in every cell"
    assert rec.ran == [] and rec.privileged == []


@pytest.mark.parametrize("row", HELD_CARDED, ids=_ids(HELD_CARDED))
def test_an_approved_held_form_runs_in_the_persons_own_process(row, monkeypatch):
    rec = _Recorders(monkeypatch, "allow_once")
    for ingress, declared in CELLS:
        rec.run(row["form"], ingress, declared)
    assert rec.ran == ["run_command"] * 6
    assert rec.privileged == []


@pytest.mark.parametrize("row", BY_CLASS["root"], ids=_ids(BY_CLASS["root"]))
def test_a_root_form_keeps_the_runner_and_its_prompt_in_every_cell(row, monkeypatch):
    tool = RunCommandTool()
    command = row["form"]
    tier = _classify_risk_tier(tool, {"command": command}, "run_command")
    assert tier is ROOT
    assert safety.command_needs_root(command)
    for ingress, declared in CELLS:
        call = ToolCall(name="run_command", arguments={"command": command},
                        source_of_request=declared)
        assert verify_tool_call(call, _tracker(ingress), ConversationTrustState(),
                                tier).needs_pkexec
    rec = _Recorders(monkeypatch, "allow_once")
    for ingress, declared in CELLS:
        rec.run(command, ingress, declared)
    assert len(rec.cards) == 6
    # An install asked for as a command is the package tool's install: the same
    # line, as root, with the list of what it brings (with_install_plan).
    door = "manage_packages" if command.startswith("pkm install ") else "run_command"
    assert rec.privileged == [door] * 6 and rec.ran == []


@pytest.mark.parametrize("row", BY_CLASS["conditional"], ids=_ids(BY_CLASS["conditional"]))
def test_a_conditional_form_takes_the_path_its_target_needs(row, targets, monkeypatch):
    tool = RunCommandTool()
    command = row["form"]
    family = row["family"]
    if family in ("kill", "killall", "pkill", "ionice"):
        readings = [("person", 0, USER), ("another", 0, ROOT)]
    elif family == "strace":
        # Attaching to a process the tracer did not start: the owner's rule
        # under kernel.yama.ptrace_scope 0, root's under 1 and above.
        readings = [("person", 0, USER), ("another", 0, ROOT), ("person", 1, ROOT)]
    else:
        readings = [("person", 0, None)]
    for owner, scope, want in readings:
        targets["owner"], targets["scope"] = owner, scope
        if want is None:            # pip: the system's site-packages, unless the person's own
            want = ROOT
        assert _classify_risk_tier(tool, {"command": command}, "run_command") is want, (
            owner, scope)
        rec = _Recorders(monkeypatch, "allow_once")
        rec.run(command, False, Provenance.USER_DIRECT)
        assert len(rec.cards) == 1
        assert (rec.privileged, rec.ran) == ((["run_command"], []) if want is ROOT
                                             else ([], ["run_command"]))


def test_pip_acts_for_the_person_only_on_the_persons_own_site(targets):
    tool = RunCommandTool()

    def tier(command):
        return _classify_risk_tier(tool, {"command": command}, "run_command")

    assert tier("pip install requests") is ROOT
    assert tier("pip install --user requests") is USER
    assert tier(f"pip install --target {targets['home']}/lib requests") is USER
    assert tier("pip install --target /usr/lib/x requests") is ROOT
    assert tier("pip uninstall requests") is ROOT
    site = Path(targets["home"], ".local", "lib", f"python{sys.version_info.major}."
                f"{sys.version_info.minor}", "site-packages", "requests-2.0.dist-info")
    site.mkdir(parents=True)
    assert tier("pip uninstall requests") is USER
    assert tier("pip uninstall -y requests six") is ROOT


def test_the_root_reading_sees_through_a_wrapper():
    # The act is the wrapped command's: the classifier's own parse is read.
    assert safety.command_needs_root("env LANG=C systemctl restart sshd")
    assert safety.command_needs_root("timeout 5 pkm install htop")
    assert not safety.command_needs_root("nohup make")
    assert not safety.command_needs_root("systemctl --user restart pipewire")
    assert not safety.command_needs_root("git status")
    assert not safety.command_needs_root("ls")          # not held at all


@pytest.mark.parametrize("row", BY_CLASS["refused-or-free"], ids=_ids(BY_CLASS["refused-or-free"]))
def test_a_form_refused_before_any_card_or_free_is_unchanged(row, monkeypatch):
    command = row["form"]
    tier = safety.classify_command(command).value
    act = describe_call(ToolCall(name="run_command", arguments={"command": command},
                                 source_of_request=Provenance.USER_DIRECT), RunCommandTool())
    assert tier == "auto" or tier == "blocked" or act.refusal, (tier, act)
    rec = _Recorders(monkeypatch, "allow_once")
    rec.run(command, False, Provenance.USER_DIRECT)
    assert rec.privileged == []
    assert rec.cards == [] or tier == "auto"


@pytest.mark.parametrize("row", HELD_CARDED + BY_CLASS["root"],
                         ids=_ids(HELD_CARDED + BY_CLASS["root"]))
def test_the_card_says_what_the_form_does_and_where_it_runs(row):
    command = row["form"]
    tool = RunCommandTool()
    call = ToolCall(name="run_command", arguments={"command": command},
                    source_of_request=Provenance.USER_DIRECT)
    act = describe_call(call, tool)
    words = shlex.split(command)
    program = (os.path.abspath(words[0]) if "/" in words[0]
               else shutil.which(words[0], path=tool_process.TOOL_PATH) or words[0])
    sends = safety.what_a_command_sends(shlex.join(words))      # what leaves the machine, where something does
    assert act.what == f"Run {shlex.join((program, *words[1:]))} as its own short-lived process." + (sends and f" {sends}")
    assert ("https://" in sends) == (words[0] == "pip" and "https://" in shlex.join(words))
    tier = _classify_risk_tier(tool, {"command": command}, "run_command")
    sentence = classification_sentence(tier, "run_command")
    if row["class"] == "held":
        assert act.root is False
        assert sentence == HELD_COMMAND_SENTENCE
        assert "without administrator rights" in sentence
        assert "administrator approval" not in sentence
        assert not tier_needs_admin(tier)
    else:
        assert act.root is True
        assert sentence == ADMIN_SENTENCE
        assert tier_needs_admin(tier)


@pytest.mark.parametrize("row", HELD_CARDED + BY_CLASS["root"],
                         ids=_ids(HELD_CARDED + BY_CLASS["root"]))
def test_the_desktop_card_and_the_modal_say_where_the_form_runs(row, monkeypatch):
    # The decision the gate produced for the form, the request the daemon hands
    # the desktop card's program for it, and the copy the card and the fallback
    # modal show from them.
    rec = _Recorders(monkeypatch, "deny")
    rec.run(row["form"], False, Provenance.USER_DIRECT)
    (decision,) = rec.cards
    call = ToolCall(name="run_command", arguments={"command": row["form"]},
                    source_of_request=Provenance.USER_DIRECT)
    specs = []
    monkeypatch.setattr(consent_dialog, "_run_dialog",
                        lambda spec, *a, **k: specs.append(spec))
    consent_dialog.run_review_dialog(call, decision)
    (spec,) = specs
    assert spec[proto.K_HEADLINE] == describe_call(call).what
    _severity, _headline, detail = review_risk_copy(
        spec[proto.K_PROVENANCE], spec[proto.K_RISK_TIER] or None,
        spec[proto.K_TOOL])
    header = review_modal.review_header(decision, call.name)
    if row["class"] == "held":
        assert spec[proto.K_NEEDS_PKEXEC] is False
        assert detail.endswith(HELD_COMMAND_SENTENCE)
        assert header.endswith(HELD_COMMAND_SENTENCE)
        assert "administrator approval" not in detail + header
    else:
        assert spec[proto.K_NEEDS_PKEXEC] is True
        effect = tier_effect_sentence(ROOT.value)
        assert detail.endswith(effect) and header.endswith(effect)


def test_the_desktop_card_hands_its_risk_copy_the_tool_it_names():
    # The card's program renders only on a display; its one call of the copy
    # is read from its source.
    source = Path(consent_dialog.__file__).with_name(
        "consent_dialog_gtk.py").read_text(encoding="utf-8")
    assert re.search(r"review_risk_copy\(\s*prov,\s*s\.get\(proto\.K_RISK_TIER\)"
                     r" or None,\s*s\.get\(proto\.K_TOOL\)", source)
