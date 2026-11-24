# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A transaction that replaced a unit definition says which reload is owed.

pkm's canonical systemd hook reloads the SYSTEM manager when a package
replaces a unit file under (usr/lib|etc)/systemd/system. It deliberately
claims nothing under .../systemd/user, and says so where the trigger is
defined: `systemctl daemon-reload` refreshes the system manager only and
reaches no user manager, so matching user units would run a command that
cannot do the job and report a hook that ran.

Naming the gap there was honest. Leaving the person who owns the machine to
discover it was not: measured on an installed machine across a real upgrade
that shipped user units, systemd answered NeedDaemonReload=yes on the
running user managers afterwards and nothing told anyone.

WHAT THE PROPERTY ACTUALLY IS, measured against live systemd 2026-09-22
rather than assumed, because the first shape of this advisory assumed wrong:

  - it belongs to a UNIT, not to the manager. `systemctl show
    --property=NeedDaemonReload` with no unit named returns an EMPTY value
    and exit 0 — an advisory built on that would have reported "could not
    be established" forever;
  - a unit the manager has never heard of answers "no" with exit 0, so a
    "no" does not prove the unit was seen. The advisory therefore only ever
    supports saying a reload IS owed;
  - a unit whose file exists but which the manager has not loaded also
    answers "no" — there is no in-memory state to be stale;
  - a LOADED unit whose file was merely touched answers "yes", with the
    file's contents byte-identical across the touch (sha256 equal). That is
    why the answer is read from systemd and never computed from contents;
  - a template name (`foo@.service`) is refused outright ("neither a valid
    invocation ID nor unit name") and comes back as not established. Asked
    in its own name, every template an upgrade replaced was listed as
    "systemd did not answer" whatever the machine's state (seen when an
    installed root's own pkm upgraded systemd 259.1 to 259.11), so a
    template is asked through its LOADED INSTANCES instead.

What this pins: which paths are unit definitions and which unit each one
belongs to; that the reader asks per unit and accepts only yes or no; that
the line appears only for units systemd says are stale; that an
unestablished answer is stated as unknown rather than as "nothing owed";
that a template is asked through the instances the manager lists, left out
when none is loaded, and kept on the unknown line when the listing itself
gives no answer; and that the pre-transaction ESTIMATE never carries it,
because a property read before the change describes the state before the
change.
"""
from __future__ import annotations

import os
import subprocess

import pytest

from pkm import services


# --- which paths are unit definitions, and which unit they belong to ------

@pytest.mark.parametrize("path,expected", [
    ("usr/lib/systemd/system/sshd.service", ("system", "sshd.service")),
    ("etc/systemd/system/sshd.service", ("system", "sshd.service")),
    ("usr/lib/systemd/system/pkm-check-updates.timer",
     ("system", "pkm-check-updates.timer")),
    ("usr/lib/systemd/system/docker.socket", ("system", "docker.socket")),
    ("usr/lib/systemd/system/gdm.service.d/override.conf",
     ("system", "gdm.service")),
    ("usr/lib/systemd/system/graphical.target",
     ("system", "graphical.target")),
    ("usr/lib/systemd/user/pipewire.service", ("user", "pipewire.service")),
    ("etc/systemd/user/gpg-agent.socket", ("user", "gpg-agent.socket")),
    ("usr/lib/systemd/user/app.service.d/tuning.conf",
     ("user", "app.service")),
])
def test_a_unit_definition_is_recognised_and_attributed(path, expected):
    assert services.unit_definitions([path]) == {expected}


@pytest.mark.parametrize("path", [
    "usr/bin/sshd",
    "usr/lib/systemd/system-preset/80-x.preset",
    "usr/lib/systemd/system/",
    "usr/share/doc/foo/example.service",
    "usr/lib/systemd/system/README",
    "etc/init.d/postgresql",
])
def test_a_path_that_is_not_a_unit_definition_is_not_claimed(path):
    assert services.unit_definitions([path]) == set()


def test_both_scopes_are_reported_when_a_package_ships_both():
    assert services.unit_definitions([
        "usr/lib/systemd/system/a.service",
        "usr/lib/systemd/user/b.service",
        "usr/bin/a",
    ]) == {("system", "a.service"), ("user", "b.service")}
    assert services.unit_definition_scopes([
        "usr/lib/systemd/system/a.service",
        "usr/lib/systemd/user/b.service",
    ]) == {"system", "user"}


# --- the property is read, never computed ---------------------------------

class _Run:
    """Stands in for subprocess.run, recording the argv it was given."""

    def __init__(self, stdout="", returncode=0, raises=None):
        self.stdout, self.returncode, self.raises = stdout, returncode, raises
        self.argv = None

    def __call__(self, argv, *a, **kw):
        self.argv = argv
        if self.raises:
            raise self.raises
        return subprocess.CompletedProcess(argv, self.returncode,
                                           stdout=self.stdout, stderr="")


def test_the_system_answer_comes_from_systemd_for_that_unit(monkeypatch):
    run = _Run(stdout="yes\n")
    monkeypatch.setattr(services.subprocess, "run", run)
    assert services.daemon_reload_needed("sshd.service", "system") is True
    assert services.SYSTEMCTL in run.argv
    assert "--user" not in run.argv
    assert "NeedDaemonReload" in run.argv
    assert run.argv[-1] == "sshd.service"


def test_the_user_answer_comes_from_the_user_manager(monkeypatch):
    run = _Run(stdout="yes\n")
    monkeypatch.setattr(services.subprocess, "run", run)
    assert services.daemon_reload_needed("pipewire.service", "user") is True
    assert "--user" in run.argv


def test_no_means_no(monkeypatch):
    monkeypatch.setattr(services.subprocess, "run", _Run(stdout="no\n"))
    assert services.daemon_reload_needed("sshd.service", "system") is False


@pytest.mark.parametrize("kwargs", [
    {"stdout": "", "returncode": 0},          # the manager-object shape
    {"stdout": "", "returncode": 1},
    {"stdout": "Failed to get properties\n", "returncode": 1},
    {"stdout": "maybe\n", "returncode": 0},
    {"raises": FileNotFoundError("systemctl")},
    {"raises": subprocess.TimeoutExpired(cmd="systemctl", timeout=10)},
    {"raises": OSError("no")},
])
def test_anything_that_is_not_a_clear_yes_or_no_is_not_established(
        monkeypatch, kwargs):
    monkeypatch.setattr(services.subprocess, "run", _Run(**kwargs))
    assert services.daemon_reload_needed("x.service", "system") is None


# --- against the live manager on this machine -----------------------------

def test_the_reader_returns_a_real_answer_from_the_running_manager():
    """Not a mock: the shipped command against this machine's own systemd.

    A unit the manager certainly knows answers yes or no; a template name
    is refused and comes back unestablished. Skipped where no manager is
    reachable (a chroot or a container), which is itself the None case, and
    where the run's system bus is the suite's own: its manager there is the
    stand-in in intergen/tests/system_manager_double.py, not this machine's.
    """
    from intergen.tests import private_session_bus as floor
    if floor.SYSTEM_ADDRESS and os.environ.get("DBUS_SYSTEM_BUS_ADDRESS") == floor.SYSTEM_ADDRESS:
        pytest.skip("the run's system bus is the suite's own, whose manager is the stand-in in "
                    "intergen/tests/system_manager_double.py, not this machine's")
    answer = services.daemon_reload_needed("systemd-journald.service",
                                           "system")
    if answer is None:
        pytest.skip("no reachable system manager on this host")
    assert answer in (True, False)
    assert services.daemon_reload_needed("a-template@.service",
                                         "system") is None


# --- the line a person reads ----------------------------------------------

def _classification(units, requirement="none", services_=()):
    return {"requirement": requirement, "services": list(services_),
            "reason": "t", "unit_definitions": sorted(units)}


def test_the_reload_is_named_when_systemd_says_that_unit_is_stale(monkeypatch):
    monkeypatch.setattr(services, "daemon_reload_needed",
                        lambda unit, scope: True)
    block = services.format_next_steps(
        [("openssh", _classification({("system", "sshd.service")}))])
    assert "RELOAD SYSTEMD" in block
    assert "sshd.service" in block
    assert "sudo systemctl daemon-reload" in block


def test_the_user_manager_reload_is_named_separately(monkeypatch):
    monkeypatch.setattr(services, "daemon_reload_needed",
                        lambda unit, scope: True)
    block = services.format_next_steps(
        [("pipewire", _classification({("user", "pipewire.service")}))])
    assert "systemctl --user daemon-reload" in block
    assert "sudo systemctl daemon-reload" not in block
    assert "does not reach it" in block


def test_nothing_is_said_when_systemd_says_the_unit_is_current(monkeypatch):
    monkeypatch.setattr(services, "daemon_reload_needed",
                        lambda unit, scope: False)
    block = services.format_next_steps(
        [("openssh", _classification({("system", "sshd.service")}))])
    assert block == ""


def test_an_unestablished_answer_is_stated_as_unknown(monkeypatch):
    monkeypatch.setattr(services, "daemon_reload_needed",
                        lambda unit, scope: None)
    block = services.format_next_steps(
        [("openssh", _classification({("system", "sshd.service")}))])
    assert "state unknown" in block
    assert "sudo systemctl daemon-reload" in block


def test_systemd_is_not_asked_when_no_unit_definition_was_replaced(
        monkeypatch):
    asked = []
    monkeypatch.setattr(services, "daemon_reload_needed",
                        lambda unit, scope: asked.append(unit) or True)
    block = services.format_next_steps([("nano", _classification(set()))])
    assert asked == []
    assert block == ""


def test_the_pre_transaction_estimate_never_carries_it(monkeypatch):
    asked = []
    monkeypatch.setattr(services, "daemon_reload_needed",
                        lambda unit, scope: asked.append(unit) or True)
    block = services.format_next_steps(
        [("openssh", _classification({("system", "sshd.service")}))],
        estimate=True)
    assert asked == []
    assert "daemon-reload" not in block


def test_the_classifier_records_the_units_it_saw():
    c = services.classify_restart_requirement(
        "pipewire", ["usr/lib/systemd/user/pipewire.service", "usr/bin/x"])
    assert c["unit_definitions"] == [["user", "pipewire.service"]] or \
        c["unit_definitions"] == [("user", "pipewire.service")]
    c = services.classify_restart_requirement("nano", ["usr/bin/nano"])
    assert c["unit_definitions"] == []


def test_a_reload_line_coexists_with_a_restart_line(monkeypatch):
    """The reload is its own owed action; it does not replace or hide the
    others."""
    monkeypatch.setattr(services, "daemon_reload_needed",
                        lambda unit, scope: True)
    block = services.format_next_steps([(
        "openssh",
        _classification({("system", "sshd.service")},
                        requirement="restart", services_=["sshd.service"]),
    )])
    assert "RESTART SERVICES" in block
    assert "RELOAD SYSTEMD" in block


def test_each_replaced_unit_is_asked_about_once(monkeypatch):
    asked = []
    monkeypatch.setattr(services, "daemon_reload_needed",
                        lambda unit, scope: asked.append((scope, unit)) or True)
    services.format_next_steps([
        ("a", _classification({("system", "one.service"),
                               ("system", "two.timer")})),
        ("b", _classification({("system", "one.service"),
                               ("user", "three.service")})),
    ])
    assert sorted(asked) == [("system", "one.service"),
                             ("system", "two.timer"),
                             ("user", "three.service")]


# --- a template is asked through its loaded instances ---------------------

def _as_systemd(answers, asked):
    """Stands in for daemon_reload_needed as systemd answers it: a template
    name is refused outright (None), as measured; any other name answers
    from `answers`, and a name systemd has never heard of answers no."""
    def reader(unit, scope):
        asked.append((scope, unit))
        if unit.rpartition(".")[0].endswith("@"):
            return None
        return answers.get(unit, False)
    return reader


def _listing(names, calls=None):
    """Stands in for loaded_units: the names the manager lists, or None for a
    listing that gave no answer."""
    def lister(scope="system"):
        if calls is not None:
            calls.append(scope)
        return None if names is None else set(names)
    return lister


@pytest.mark.parametrize("unit,expected", [
    ("getty@.service", True),
    ("saned@.socket", True),
    ("getty@tty1.service", False),
    ("sshd.service", False),
    ("@.service", False),
    ("getty@", False),
])
def test_a_template_name_is_told_from_an_instance(unit, expected):
    assert services.is_template_unit(unit) is expected


def test_instances_are_matched_exactly_by_prefix_and_type():
    loaded = {"getty@tty1.service", "getty@a.b.service", "getty@.service",
              "serial-getty@ttyS0.service", "agetty@x.service",
              "getty@tty1.socket", "sshd.service"}
    assert services.template_instances("getty@.service", loaded) == [
        "getty@a.b.service", "getty@tty1.service"]


def test_a_template_is_asked_through_its_loaded_instances(monkeypatch):
    asked = []
    monkeypatch.setattr(services, "daemon_reload_needed",
                        _as_systemd({"getty@tty1.service": True,
                                     "getty@tty2.service": False}, asked))
    monkeypatch.setattr(services, "loaded_units", _listing([
        "getty@tty1.service", "getty@tty2.service",
        "serial-getty@ttyS0.service", "getty@tty1.socket", "sshd.service"]),
        raising=False)
    block = services.format_next_steps(
        [("systemd", _classification({("system", "getty@.service")}))])
    assert "RELOAD SYSTEMD" in block
    assert "    - getty@tty1.service\n" in block
    assert "getty@tty2.service" not in block
    assert "did not answer" not in block
    assert asked == [("system", "getty@tty1.service"),
                     ("system", "getty@tty2.service")]


def test_a_template_with_no_loaded_instance_is_left_out(monkeypatch):
    asked = []
    monkeypatch.setattr(services, "daemon_reload_needed",
                        _as_systemd({}, asked))
    monkeypatch.setattr(services, "loaded_units",
                        _listing(["sshd.service"]), raising=False)
    block = services.format_next_steps(
        [("systemd", _classification({("system", "getty@.service")}))])
    assert block == ""
    assert asked == []


def test_a_template_drop_in_is_asked_through_the_same_instances(monkeypatch):
    drop_in = "usr/lib/systemd/system/saned@.service.d/20-hardening.conf"
    assert services.unit_definitions([drop_in]) == {
        ("system", "saned@.service")}
    asked = []
    monkeypatch.setattr(services, "daemon_reload_needed",
                        _as_systemd({"saned@0.service": True}, asked))
    monkeypatch.setattr(services, "loaded_units",
                        _listing(["saned@0.service"]), raising=False)
    block = services.format_next_steps([("sane-backends", _classification(
        services.unit_definitions([drop_in])))])
    assert "    - saned@0.service\n" in block
    assert "did not answer" not in block


def test_an_instance_that_gives_no_answer_is_listed_unknown(monkeypatch):
    def reader(unit, scope):
        return None
    monkeypatch.setattr(services, "daemon_reload_needed", reader)
    monkeypatch.setattr(services, "loaded_units",
                        _listing(["getty@tty1.service"]), raising=False)
    block = services.format_next_steps(
        [("systemd", _classification({("system", "getty@.service")}))])
    assert ("getty@tty1.service (systemd did not answer; state unknown)"
            in block)
    assert "getty@.service (systemd did not answer" not in block


def test_a_listing_that_gives_no_answer_keeps_the_template_unknown(
        monkeypatch):
    asked = []
    monkeypatch.setattr(services, "daemon_reload_needed",
                        _as_systemd({}, asked))
    monkeypatch.setattr(services, "loaded_units", _listing(None),
                        raising=False)
    block = services.format_next_steps(
        [("systemd", _classification({("system", "getty@.service")}))])
    assert ("getty@.service (systemd did not answer; state unknown)"
            in block)
    assert "sudo systemctl daemon-reload" in block
    assert asked == []  # never asked in its own name: systemd refuses it


def test_an_instance_named_beside_its_template_is_asked_once(monkeypatch):
    asked = []
    monkeypatch.setattr(services, "daemon_reload_needed",
                        _as_systemd({"getty@tty1.service": True}, asked))
    monkeypatch.setattr(services, "loaded_units",
                        _listing(["getty@tty1.service"]), raising=False)
    block = services.format_next_steps([("systemd", _classification({
        ("system", "getty@.service"), ("system", "getty@tty1.service")}))])
    assert asked == [("system", "getty@tty1.service")]
    assert block.count("getty@tty1.service") == 1


def test_the_listing_is_asked_once_per_scope(monkeypatch):
    calls = []
    monkeypatch.setattr(services, "daemon_reload_needed",
                        _as_systemd({}, []))
    monkeypatch.setattr(services, "loaded_units",
                        _listing(["a@1.service", "b@1.service"], calls),
                        raising=False)
    services.format_next_steps([
        ("a", _classification({("system", "a@.service"),
                               ("system", "b@.service")})),
        ("b", _classification({("user", "c@.service"),
                               ("system", "sshd.service")})),
    ])
    assert calls == ["system", "user"]


def test_the_listing_is_read_from_systemd(monkeypatch):
    run = _Run(stdout="getty@tty1.service loaded active running Getty on tty1\n"
                      "sshd.service       loaded active running OpenSSH\n")
    monkeypatch.setattr(services.subprocess, "run", run)
    assert services.loaded_units("system") == {"getty@tty1.service",
                                               "sshd.service"}
    for flag in ("list-units", "--all", "--plain", "--no-legend", "--full"):
        assert flag in run.argv
    assert "--user" not in run.argv
    services.loaded_units("user")
    assert "--user" in run.argv


@pytest.mark.parametrize("kwargs", [
    {"stdout": "", "returncode": 0},          # no running manager lists nothing
    {"stdout": "", "returncode": 1},
    {"stdout": "Failed to connect to bus\n", "returncode": 1},
    {"raises": FileNotFoundError("systemctl")},
    {"raises": subprocess.TimeoutExpired(cmd="systemctl", timeout=10)},
    {"raises": OSError("no")},
])
def test_a_listing_that_is_not_a_real_answer_is_not_established(
        monkeypatch, kwargs):
    monkeypatch.setattr(services.subprocess, "run", _Run(**kwargs))
    assert services.loaded_units("system") is None


def test_the_listing_comes_from_the_running_manager():
    """Not a mock: the shipped listing against this machine's own systemd.

    The root slice is always loaded, and an instance the manager lists
    answers yes or no in its own name. Skipped where no manager is reachable
    (a chroot or a container), which is itself the None case, and where the
    run's system bus is the suite's own: its manager there is the stand-in in
    intergen/tests/system_manager_double.py, which lists the units of its own
    table and not this machine's root slice.

    Where the real-manager case is proven: on an installed system whose own
    manager answers on the run's system bus. Measured 2026-11-17, before the
    suite had a system bus of its own, this case and the reader's case above
    both passed there against the machine's own manager. The suite's floor
    now gives every run its own system bus, so this case and the reader's
    case above run, through the installed pkm, in the installed tier:
    tests/installed/test_gate_pkm_manager_reads.py.
    """
    from intergen.tests import private_session_bus as floor
    if floor.SYSTEM_ADDRESS and os.environ.get("DBUS_SYSTEM_BUS_ADDRESS") == floor.SYSTEM_ADDRESS:
        pytest.skip("the run's system bus is the suite's own, whose manager is the stand-in in "
                    "intergen/tests/system_manager_double.py, not this machine's")
    loaded = services.loaded_units("system")
    if loaded is None:
        pytest.skip("no reachable system manager on this host")
    assert "-.slice" in loaded
    instances = sorted(n for n in loaded
                       if "@" in n and not services.is_template_unit(n))
    if not instances:
        pytest.skip("no template instance is loaded on this host")
    assert services.daemon_reload_needed(instances[0], "system") in (True,
                                                                     False)


# --- the restart scan asks a template through its loaded instances too ----

class _IsActive:
    """Stands in for subprocess.run under query_active_services: is-active
    answers 0 for a name in `running` and 3 otherwise; every name asked is
    recorded."""

    def __init__(self, running):
        self.running, self.asked = set(running), []

    def __call__(self, argv, *a, **kw):
        self.asked.append(argv[-1])
        return subprocess.CompletedProcess(
            argv, 0 if argv[-1] in self.running else 3)


def test_a_running_instance_of_a_template_is_named_for_restart(monkeypatch):
    run = _IsActive({"openvpn-server@a.service"})
    monkeypatch.setattr(services, "_TRACE_AVAILABLE", False)
    monkeypatch.setattr(services.subprocess, "run", run)
    monkeypatch.setattr(services, "loaded_units", _listing([
        "openvpn-server@a.service", "openvpn-server@b.service",
        "sshd.service"]), raising=False)
    assert services.query_active_services(
        ["openvpn-server@.service", "sshd.service"]) == [
        "openvpn-server@a.service"]
    assert run.asked == ["openvpn-server@a.service",
                         "openvpn-server@b.service", "sshd.service"]


def test_a_template_whose_listing_gives_no_answer_is_warned_and_skipped(
        monkeypatch, capsys):
    run = _IsActive({"sshd.service"})
    monkeypatch.setattr(services, "_TRACE_AVAILABLE", False)
    monkeypatch.setattr(services.subprocess, "run", run)
    monkeypatch.setattr(services, "loaded_units", _listing(None),
                        raising=False)
    monkeypatch.setattr(services, "_systemctl_present", lambda: True,
                        raising=False)
    assert services.query_active_services(
        ["openvpn-server@.service", "sshd.service"]) == ["sshd.service"]
    assert ("could not list the loaded instances of openvpn-server@.service"
            in capsys.readouterr().err)
    assert run.asked == ["sshd.service"]


def test_absent_systemctl_still_abandons_the_scan(monkeypatch, capsys):
    monkeypatch.setattr(services, "_TRACE_AVAILABLE", False)
    monkeypatch.setattr(services.subprocess, "run", _IsActive(set()))
    monkeypatch.setattr(services, "loaded_units", _listing(None),
                        raising=False)
    monkeypatch.setattr(services, "_systemctl_present", lambda: False,
                        raising=False)
    assert services.query_active_services(["openvpn-server@.service"]) == []
    assert "WARNING" not in capsys.readouterr().err
