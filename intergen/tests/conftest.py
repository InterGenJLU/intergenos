# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""NO CODE IN THIS DIRECTORY REACHES A LIVE MODEL SERVER UNLESS IT SAYS SO.

THE DEFECT THIS CLOSES. Cases here build a real router around a real model
client and replace the model by hand, one entry point at a time. The ladder has
more than one: the free-form rung calls the client's completion method, the
native tier's tools rung calls its streaming method, and the step that turns a
tool result into a sentence calls the completion method again from a third
place. A case that replaced one of them left the others pointing at whatever
model server the machine running the suite happened to have up. Measured with
the boundary armed to record and refuse: sixteen cases and sub-cases in three
files that all believed they had stubbed the model reached it during one run of
this directory, twelve from the synthesis step after a dispatch and four from
the free-form rung, all through the completion method. A fourth file had already
been corrected by hand, and its single escaping request carried the real tool
schemas, so a live answer could have chosen a tool during a unit test.

WHY A DIRECTORY GUARD AND NOT FOUR MORE HAND STUBS. Each of those files was
written in good faith and each was wrong in the same way, which makes it a
property of the directory rather than of any author. The stubs stay — they are
what makes a case deterministic — and this is the floor under them, set once so
a case written next year cannot quietly reach a server either. It follows the
pattern the project-root conftest already uses for privileged escalation: the
local discipline still applies, and the floor catches what the discipline misses.

WHY urllib.request.urlopen AND NOTHING ELSE. Every HTTP path in the model client
goes through that one function: the streaming completion, the tool-calling
stream, the follow-up after a tool call and the embedding request all build a
request and hand it there. Arming that single name therefore states the whole
claim, and states it against the client as it is rather than against a list of
method names that a refactor would age out of.

WHY IT REFUSES WITH SOMETHING THAT IS NOT AN Exception. Every one of those call
sites wraps its request in `except Exception`, logs the failure and returns an
empty stream; the caller reads an empty stream as an unanswered rung and walks
on. A guard that raised an ordinary exception would be swallowed, the case would
carry on down the ladder, and it would PASS with the connection already made.
Measured: a first version of this guard, written that way, reported a clean run
for a case that had already opened a socket. The class below inherits from
BaseException for that reason and for that reason only.

WHAT THE BOUNDARY COVERS, AND WHY IT IS NOT A PER-CASE FIXTURE. A case is not
the only thing that runs here. A unittest `setUpClass` runs before any of its
cases' own fixtures, and module-level code runs at collection, before any case
exists at all; a boundary armed only for the duration of each case leaves both
of those reaching whatever the machine has up. Measured on the first version of
this guard, which was a function-scoped fixture: a request from `setUpClass`
was neither refused nor named, and reached the socket layer. So the boundary is
installed when THIS FILE is imported — which happens before any module in this
directory is imported — and it stays installed: what changes per case is only
whether it is armed. A request made while one of this directory's cases is
running is judged by that case's permissions; a request made outside a case by
code that lives in this directory or anywhere below it, at collection or at
import, is refused with the same refusal; a request from anywhere else in the
suite is not this directory's business and passes untouched. Which of those a
request is gets decided on the frame of the CODE THAT MADE IT, never on this
file's own frame: a first version of the rule started its walk here and so
refused every request it saw outside a case, another test directory's included
(measured 2026-09-30).

THE TWO PERMISSIONS, AND WHAT THEY ARE NOT. Both are registered markers
(pytest.ini) and both are visible, greppable, reviewable acts.

`reaches_a_server_it_starts_itself` — the case starts its OWN server and polls
it. That is not reaching for a shared model; it is talking to a process it owns
and will stop.

`reaches_the_machines_embedding_server(<VARIABLE>)` — the case is one of this
directory's own opt-in gates, which measure the SOURCE tree against a real
embedding server the installed tier does not carry. It is honoured ONLY while
that gate's own opt-in variable is set to 1, so the gate reaches the machine's
embedding server exactly when someone asks for it by name on the command line,
and is refused like anything else on every routine run. The variable belongs in
the marker, beside the class it applies to, rather than in a list here that
would age out of step with the gates.

Neither marker is a way to keep a case that wants the machine's model server for
an ordinary unit test: such a case is not a unit test, and the tier for live
surfaces is tests/installed.
"""

from __future__ import annotations

import functools
import inspect
import os
import subprocess
import sys
import tempfile
import urllib.request

import pytest

# The shared preamble is also the import-time floor when the project conftest
# is not loaded. Import it before any product module below. The per-case bases
# remain separate, and their check never silently repairs an unsafe override.
from intergen.tests import state_isolation
# And the private session bus, for the same reason: when the project conftest
# is not loaded this directory still runs on a bus that can activate nothing.
# Idempotent; see intergen/tests/private_session_bus.py.
from intergen.tests import private_session_bus

private_session_bus.establish()

PER_USER_BASES = state_isolation.PER_USER_BASES


@pytest.fixture(autouse=True)
def _per_user_bases_of_the_case(tmp_path_factory, monkeypatch):
    """Every XDG base and HOME at a fresh directory of this case's own.

    A directory beside the case's tmp_path rather than inside it, so a case
    that lists its own tmp_path finds only what it put there."""
    root = tmp_path_factory.mktemp("per-user")
    for variable, name in PER_USER_BASES:
        (root / name).mkdir()
        monkeypatch.setenv(variable, str(root / name))


@pytest.fixture(autouse=True, scope="module")
def _the_ladder_alone(request):
    """Every kind of request switched off in a file about the ladder itself (ladder_alone.py)."""
    from intergen.tests import ladder_alone
    if os.path.basename(str(request.path)) not in ladder_alone.FILES:
        yield
        return
    from intergen import route_dispatch
    with pytest.MonkeyPatch.context() as closed:
        closed.setattr(route_dispatch, "KINDS", tuple(
            kind._replace(mark=route_dispatch.NOT_DISPATCHING) for kind in route_dispatch.KINDS))
        closed.setattr(route_dispatch, "NAMER", None)
        yield


@pytest.fixture(autouse=True)
def _assert_the_cases_private_state(_per_user_bases_of_the_case, request):
    state_isolation.assert_private_state(request.node.nodeid)


# EVERY CASE READS WRITE_FILE'S NEVER-LIST AS A FRESH PROCESS DOES.
#
# write_file loads the signed never-list once per process and keeps the answer
# in three fields. Files here stand in for subprocess.run for the whole of a
# case, and the case whose call made the first load under such a stand-in
# cached the list UNTRUSTED, the floor alone, for every case after it: measured
# 2026-11-03, three cases of test_write_file_sensitive.py failed when they ran
# after test_a_boundary_refusal_is_told_in_its_own_words.py in one process. So
# every case starts with nothing loaded and the three fields are put back after
# it, and a load made outside every case (at collection, at import, in a class's
# setUpClass) reaches no case's verdict either. Only a module already imported
# is touched: importing it here would move the moment its imports fix their
# per-user paths (see the floor above).
_NEVER_LIST_FIELDS = ("_policy_cache", "_policy_loaded", "_policy_untrusted")
_NOTHING_LOADED = (None, False, False)


@pytest.fixture(autouse=True)
def _the_never_list_is_loaded_by_the_case_alone():
    """write_file's cached never-list as a fresh process holds it, for this case
    alone; the fields it held before are put back afterwards."""
    module = sys.modules.get("intergen.tools.write_file")
    saved = (tuple(getattr(module, name) for name in _NEVER_LIST_FIELDS)
             if module is not None else _NOTHING_LOADED)
    if module is not None:
        for name, value in zip(_NEVER_LIST_FIELDS, _NOTHING_LOADED):
            setattr(module, name, value)
    yield
    module = sys.modules.get("intergen.tools.write_file")
    if module is not None:
        for name, value in zip(_NEVER_LIST_FIELDS, saved):
            setattr(module, name, value)


OPT_OUT_MARKER = "reaches_a_server_it_starts_itself"
EMBEDDING_GATE_MARKER = "reaches_the_machines_embedding_server"

_THIS_DIRECTORY = os.path.dirname(os.path.abspath(__file__))
_REAL_URLOPEN = urllib.request.urlopen

# The case this directory is running, or None between cases, during collection,
# and while the rest of the suite runs.
_RUNNING = {"item": None}


class ModelServerReachedInAUnitTest(pytest.fail.Exception):
    """Deliberately not an Exception — see the module docstring. It is
    pytest's own failure outcome, so pytest names every case it stops, a
    class's setup included (state_isolation.StateIsolationError says why).

    Raised at the moment the connection is opened, naming what opened it and
    the address, so the run fails where the defect is rather than minutes later
    on a socket timeout or, worse, silently on a machine with nothing listening.
    """


def permission_for(item) -> str | None:
    """What lets this case through the boundary, named, or None if nothing does.

    Pure apart from reading the environment, so a case can assert the rule
    directly instead of inferring it from a run.
    """
    if item.get_closest_marker(OPT_OUT_MARKER) is not None:
        return f"marked {OPT_OUT_MARKER}"
    mark = item.get_closest_marker(EMBEDDING_GATE_MARKER)
    if mark is not None:
        variable = mark.args[0] if mark.args else None
        if variable and os.environ.get(variable) == "1":
            return f"marked {EMBEDDING_GATE_MARKER} with {variable}=1"
    return None


def file_is_this_directory_s(filename: str) -> bool:
    """True when ``filename`` is a file of this directory or of one below it.

    The whole subtree counts, not the top level alone: this directory carries
    Python and tests under ``demand_corpus/``, ``judge_calibration/``,
    ``scenario/`` and ``training_bank/``, and a request made while one of those
    is imported or collected is this directory's request as much as one from the
    top level. Treating only the top level as this directory's left that code
    outside the boundary (measured 2026-09-30).

    The test is on whole path components, never on the text of the path: a
    sibling directory whose name merely begins the same way is not below this
    one and stays outside the boundary, which is why the separator is part of
    the comparison.
    """
    directory = os.path.dirname(os.path.abspath(filename))
    return (directory == _THIS_DIRECTORY
            or directory.startswith(_THIS_DIRECTORY + os.sep))


def request_is_this_directory_s(frame, depth: int = 40) -> bool:
    """True when a frame of the code making this request lives in this directory.

    Used only for a request made while no case of this directory is running: at
    collection, at module import, or while another directory's tests run. The
    frame walk is what tells this directory's own code apart from the rest of
    the suite, which this boundary leaves alone; it looks through the chain
    rather than at the immediate caller alone, because module-level code here
    can reach a server through the product, several frames down.

    THE WALK STARTS AT THE FRAME IT IS HANDED, and the frame is required rather
    than defaulted for one measured reason: a default of "my own caller" made
    this function start at ``_refuse`` below, which lives in this file, so the
    first frame was always this directory's and every request the boundary saw
    outside a case was refused — including another test directory's, which this
    boundary is supposed to leave alone (measured 2026-09-30). ``_refuse`` hands
    over the frame of the code that made the request, not its own. A caller with
    no frame to name now fails loudly instead of being answered wrongly.

    The bound is stated rather than hidden: the walk gives up after ``depth``
    frames, so a request made by this directory's code deeper than that, with no
    case running, would pass. Nothing in this directory is built that way today.
    The frame is a parameter so a case can judge a known one instead of
    inferring the rule from its own stack, which always contains this directory.
    """
    seen = 0
    while frame is not None and seen < depth:
        filename = frame.f_globals.get("__file__") or ""
        if filename and file_is_this_directory_s(filename):
            return True
        frame = frame.f_back
        seen += 1
    return False


def _refuse(request, *args, **kwargs):
    item = _RUNNING["item"]
    if item is not None:
        permission = permission_for(item)
        if permission is not None:
            return _REAL_URLOPEN(request, *args, **kwargs)
        opened_by = item.nodeid
    else:
        # The frame of the code that called this boundary, never this frame:
        # see request_is_this_directory_s.
        if not request_is_this_directory_s(sys._getframe(1)):
            return _REAL_URLOPEN(request, *args, **kwargs)
        opened_by = (f"code in {_THIS_DIRECTORY} running outside any case "
                     f"(class-level setup, module import or collection)")
    address = getattr(request, "full_url", None) or repr(request)
    raise ModelServerReachedInAUnitTest(
        f"{opened_by} opened {address}. Nothing in this directory may reach a "
        f"running server: replace the model entry point the code takes — the "
        f"completion method, the streaming method, or both — or, if the case "
        f"starts the server itself, mark it {OPT_OUT_MARKER}, or, if it is one "
        f"of this directory's opt-in embedding gates, mark it "
        f"{EMBEDDING_GATE_MARKER} with its own variable. Code that runs outside "
        f"a case has no marker to carry and must not reach out at all. See "
        f"intergen/tests/conftest.py."
    )


urllib.request.urlopen = _refuse


# A LAUNCH THAT READS AS NOT STARTED IS A CASE THAT SAYS SO.
#
# tool_process.read_launch_report tells a start the manager refused from a
# command that ran by the start line systemd-run writes once the manager has
# accepted the service: a launch whose report has no such line reads as not
# started. A stand-in for systemd-run that answers without that line therefore
# makes every launch of its case read as a refused start, and the case passes or
# fails for a reason it does not state. Measured 2026-11-04 over this directory:
# nine cases read a launch as not started, and each of them models a start the
# manager refuses on purpose.
#
# So a not-started read fails its case at the moment it is made, unless the case
# is marked `models_a_refused_start` (pytest.ini): the visible act of a case that
# models the manager refusing the start. The mark is a claim the run checks as
# well: a marked case none of whose launches reads as not started fails too, so
# a mark cannot outlive the refusal it names. What is judged is the helper's own
# answer, never a match on the report's text; a case that replaces the helper is
# answered by its replacement, and a read made while no case of this directory
# runs is not this directory's to judge. Raised as a BaseException for the
# reason the model-server boundary above is: ToolRegistry.execute wraps a tool's
# execution in `except Exception` and answers with a failed result, which a case
# that expects a refusal would pass with.
REFUSED_START_MARKER = "models_a_refused_start"

# The not-started reads of the running case, counted by the hook below.
_NOT_STARTED_READS = {"count": 0}


class ALaunchReadAsNotStartedInACaseThatDoesNotSaySo(pytest.fail.Exception):
    """Deliberately not an Exception, and pytest's failure outcome — see the
    model-server boundary."""


def _judged_launch_report(shipped):
    def read_launch_report(stderr: str, unit: str) -> tuple[bool, str]:
        answer = shipped(stderr, unit)
        item = _RUNNING["item"]
        if answer[0] or item is None:
            return answer
        _NOT_STARTED_READS["count"] += 1
        if item.get_closest_marker(REFUSED_START_MARKER) is None:
            raise ALaunchReadAsNotStartedInACaseThatDoesNotSaySo(
                f"{item.nodeid} read the launch of {unit} as not started: its "
                f"report has no start line. A stand-in for systemd-run answers "
                f"a start the manager accepted with that line "
                f"(tool_process_fixture.systemd_run_answer); a case that models "
                f"the manager refusing the start is marked "
                f"{REFUSED_START_MARKER}. See intergen/tests/conftest.py.")
        return answer

    return read_launch_report


def _judge_the_launch_report() -> None:
    """The judged read in place of the shipped one, for the whole run.

    Imported here rather than at the top of this file, so the per-user floor
    above is set before any module of the product is."""
    from intergen import tool_process
    tool_process.read_launch_report = _judged_launch_report(
        tool_process.read_launch_report)


_judge_the_launch_report()


# EVERY PROGRAM A STAND-IN LAUNCHES RUNS WITH ITS HOME UNDER THE SCRATCH ROOT.
#
# A case that stands in for systemd-run can run, for real, the program the
# launcher asked the manager to start, after the environment the launcher
# wrote, whose HOME is the account's own from the password database: measured
# 2026-11-04, a case of this directory wrote a path its program spelled with ~
# into the account's real home that way. So every launch the product builds
# while a case runs is recorded (tool_process.launch_argv: the program, and the
# command after its "--"), and a process started directly as either one, a
# stand-in starting what the manager was asked to start, is judged before it
# starts by the HOME it will run with (home_a_start_runs_with). That HOME must
# lie under the run's scratch root: the temporary directory below which
# pytest's basetemp, the project-root conftest's throwaway home, the floor above
# and every temporary directory a case makes are all made. A program with no
# HOME at all is refused as well, since ~ then resolves from the password
# database. Any other start is the product's own or the case's, and is not
# judged here: a launch through systemd-run itself hands its command to the
# manager, with the environment the product writes.
SCRATCH_ROOT = os.path.realpath(tempfile.gettempdir())
# A case that needs a directory a tool's service can see makes it under the
# account's runtime directory (tool_process_fixture.visible_directory), the
# one scratch space outside the private /tmp; a home there is as throwaway.
_RUNTIME_ROOT = (os.path.realpath(os.environ["XDG_RUNTIME_DIR"])
                 if os.environ.get("XDG_RUNTIME_DIR") else None)

# The running case's launches, recorded by the hook below.
_LAUNCHED: set[tuple[str, ...]] = set()

_REAL_POPEN_INIT = subprocess.Popen.__init__
_POPEN_SIGNATURE = inspect.signature(_REAL_POPEN_INIT)


class AStandInStartedAProgramWithAHomeOutsideTheScratchRoot(pytest.fail.Exception):
    """Deliberately not an Exception, and pytest's failure outcome — see the
    model-server boundary."""


def _words(args) -> tuple[str, ...]:
    if isinstance(args, (str, bytes, os.PathLike)):
        return (os.fsdecode(args),)
    return tuple(os.fsdecode(word) for word in args)


def home_a_start_runs_with(args, env=None) -> str | None:
    """The HOME a process started as ``args`` with ``env`` runs with, or None.

    Read as the program gets it: through env, from env's own assignments over
    the environment it starts from (-i, or a lone -, empties it first; -u
    unsets a name); otherwise the environment handed to the start, or else this
    process's own. An option of env this does not read is refused rather than
    guessed past. Pure apart from reading the environment, so a case can
    assert the rule directly.
    """
    words = list(_words(args))
    environment = {os.fsdecode(name): os.fsdecode(value) for name, value in
                   (os.environ if env is None else env).items()}
    if not words or os.path.basename(words[0]) != "env":
        return environment.get("HOME")
    rest = words[1:]
    while rest and rest[0].startswith("-") and "=" not in rest[0]:
        option = rest.pop(0)
        if option in ("-i", "--ignore-environment", "-"):
            environment.clear()
        elif option in ("-u", "--unset") and rest:
            environment.pop(rest.pop(0), None)
        elif option == "--":
            break
        else:
            raise AStandInStartedAProgramWithAHomeOutsideTheScratchRoot(
                f"{words!r} starts through env with {option!r}, which "
                f"intergen/tests/conftest.py does not read, so the HOME the "
                f"program runs with is not known.")
    while rest and "=" in rest[0]:
        name, _, value = rest.pop(0).partition("=")
        environment[name] = value
    return environment.get("HOME")


def home_is_under_the_scratch_root(home: str | None) -> bool:
    """True when ``home`` is set and lies under the run's scratch root, or
    under the account's runtime directory, where a case makes the directory
    a tool's service can see."""
    if not home:
        return False
    path = os.path.realpath(home)
    return any(path == root or path.startswith(root + os.sep)
               for root in (SCRATCH_ROOT, _RUNTIME_ROOT) if root)


def _recorded_launch_argv(shipped):
    @functools.wraps(shipped)
    def launch_argv(argv, *args, **kwargs):
        command = shipped(argv, *args, **kwargs)
        if _RUNNING["item"] is not None:
            _LAUNCHED.add(_words(argv))
            _LAUNCHED.add(_words(command[command.index("--") + 1:]))
        return command

    return launch_argv


def _judged_start(self, *args, **kwargs):
    item = _RUNNING["item"]
    if item is not None and _LAUNCHED:
        bound = _POPEN_SIGNATURE.bind(self, *args, **kwargs).arguments
        if not bound.get("shell") and _words(bound["args"]) in _LAUNCHED:
            home = home_a_start_runs_with(bound["args"], bound.get("env"))
            if not home_is_under_the_scratch_root(home):
                raise AStandInStartedAProgramWithAHomeOutsideTheScratchRoot(
                    f"{item.nodeid} started {_words(bound['args'])[0]}, a "
                    f"program the launcher asked the manager to start, with "
                    f"HOME {home!r}, which is not under the run's scratch root "
                    f"{SCRATCH_ROOT}: a path the program spells with ~ would "
                    f"resolve there. A stand-in that runs the program gives it "
                    f"the case's own HOME. See intergen/tests/conftest.py.")
    _REAL_POPEN_INIT(self, *args, **kwargs)


def _judge_the_stand_ins_starts() -> None:
    """The launches recorded and every process start judged, for the whole run."""
    from intergen import tool_process
    tool_process.launch_argv = _recorded_launch_argv(tool_process.launch_argv)
    subprocess.Popen.__init__ = _judged_start


_judge_the_stand_ins_starts()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    """A case marked as modelling a refused start must read one."""
    # Other fixtures can override the autouse fixture's environment. Check the
    # final environment after all setup, before any case body can use it.
    state_isolation.assert_private_state(item.nodeid)
    result = yield
    if (item.get_closest_marker(REFUSED_START_MARKER) is not None
            and not _NOT_STARTED_READS["count"]):
        raise ALaunchReadAsNotStartedInACaseThatDoesNotSaySo(
            f"{item.nodeid} is marked {REFUSED_START_MARKER}, and none of its "
            f"launches read as not started. See intergen/tests/conftest.py.")
    return result


def pytest_runtest_setup(item):
    """Arm the boundary for this case before anything of it is set up.

    This hook runs before the item's own setup, class-level fixtures included,
    which is why a `setUpClass` request is now judged by its class's markers
    rather than escaping the way it did while this was a per-case fixture.
    """
    _RUNNING["item"] = item
    _NOT_STARTED_READS["count"] = 0
    _LAUNCHED.clear()


def pytest_runtest_logfinish(nodeid, location):
    """The case is over, teardown included: nothing of this directory is running."""
    _RUNNING["item"] = None
