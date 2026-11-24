"""Gate tier that runs against an INSTALLED InterGenOS system, not the source tree.

WHY THIS TIER EXISTS. Every P0/P1 in the R001.1 recovery scope is a COMPOSITION
property: a permission that depends on the real umask under a real HOME, a privilege
boundary that depends on the real hardened unit, a routing decision that depends on
the real embedding corpus and the real embedding server. None of them can fail in a
source-tree unit test, and none of them did — the release shipped with unit tests
passing. This tier is the layer that was missing.

TWO THINGS THIS FILE HAS TO DEFEND AGAINST, both measured rather than assumed.

1. THE PROJECT ROOT CONFTEST DELIBERATELY ISOLATES THE THINGS THIS TIER MUST READ.
   ``conftest.py`` at the repository root points XDG_STATE_HOME, XDG_DATA_HOME,
   XDG_CACHE_HOME and XDG_CONFIG_HOME at a throwaway directory before any test
   imports, so an ordinary test run can never touch production state. That is
   correct and must not be weakened. It also means a gate here that resolved
   ``~/.local/share/intergen`` through the XDG variables would inspect an empty
   temporary directory and PASS while the real installed system was defective —
   the exact silent-green this tier exists to prevent. Every path in this tier is
   therefore resolved from the real account's home directory, read from the
   password database, never from the environment.

2. A TIER THAT CANNOT MEASURE MUST NOT LOOK GREEN. These gates are collected only
   when INTERGENOS_INSTALLED_GATES=1 is set, because they are invoked from the
   post-install evaluation checklist and the promotion checklist rather than from
   an ordinary developer's ``pytest``. When the variable is absent the tier SKIPS
   with a reason that says, in words, that nothing was verified. When the variable
   is set but the machine is not an installed InterGenOS system, the tier FAILS —
   it does not skip. "I could not check" is never allowed to read as "I checked".

THE ROOT TIER. Most gates measure the account a person uses — its home, its
session bus, its own state — and read root's instead when run as root. A gate that
can only measure as root carries the marker ``root_tier``, registered below.
scripts/run-installed-gates.py, launched through sudo, runs those gates as root and
every other gate as the account that invoked it, in one record. Launched without
root it runs them as that account, where they say NOT VERIFIED and skip, and the
release gate refuses the record.
"""

from __future__ import annotations

import atexit
import importlib
import os
import pwd
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

GATE_ENV = "INTERGENOS_INSTALLED_GATES"

# The marker a gate carries when it can only measure as root. The record runner
# selects on this exact name, so it is registered here rather than left to a
# warning: a misspelt marker would put a root gate in the user tier unseen.
ROOT_TIER_MARK = "root_tier"

# An installed package lives under the system library tree. Anything else is
# source, and this tier has no business reporting on source.
_INSTALLED_PREFIXES = ("/usr/lib/", "/usr/lib64/", "/usr/local/lib/")

# The packages a gate imports to measure what is installed. The repository-root
# conftest imports both from the checkout (pkm.repo before any test runs), so
# both are taken back off sys.path and out of sys.modules below.
_CHECKOUT_PACKAGES = ("intergen", "pkm")


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        f"{ROOT_TIER_MARK}: the gate can only measure as root. "
        "scripts/run-installed-gates.py, launched through sudo, runs it as root "
        "and every other gate as the account that invoked it.")


def _looks_installed(path: str) -> bool:
    return path.startswith(_INSTALLED_PREFIXES) and "/site-packages/" in path


def _repair_import_path() -> list[str]:
    """Take the source checkout back off sys.path before anything imports.

    MEASURED 2026-08-24, and the reason this function exists: the tier was
    importing the SOURCE TREE, not the installed package, in every invocation —
    from inside the checkout and from outside it alike. The repository-root
    conftest inserts the project root at sys.path[0] so that ordinary tests can
    import the project, which is right for every other tier and fatal for this
    one: `import intergen` then resolves to the checkout ahead of
    site-packages, and gates written to measure the shipped system measured the
    source instead. That is the exact silent-green this tier exists to end,
    sitting inside the instrument. pkm is repaired the same way: the
    repository-root conftest imports pkm.repo from the checkout before any
    test runs, so a gate that imports pkm read the checkout's package manager.

    Repairing the path is not enough on its own and is not trusted on its own —
    :func:`require_installed_intergenos` below ASSERTS the outcome afterwards.
    This function removes the cause; that assertion is what refuses to report if
    the cause is still there.

    Returns the entries removed, so the failure message can name them.
    """
    removed: list[str] = []
    for entry in list(sys.path):
        if not entry:
            continue
        for package in _CHECKOUT_PACKAGES:
            try:
                shadows = (Path(entry) / package / "__init__.py").is_file()
            except OSError:
                shadows = False
            if shadows and not _looks_installed(str(Path(entry) / package)):
                sys.path.remove(entry)
                removed.append(entry)
                break
    if removed:
        # Anything already imported from the checkout has to go too, or the
        # repaired path changes nothing for a module that is already resident.
        for name in [m for m in sys.modules
                     if any(m == package or m.startswith(package + ".")
                            for package in _CHECKOUT_PACKAGES)]:
            del sys.modules[name]
    return removed


_REMOVED_FROM_PATH: list[str] = (
    _repair_import_path() if os.environ.get(GATE_ENV) == "1" else [])

# Keep the installed parent resident while pytest imports the policy leg from
# the source test package. Otherwise collection can reload that package's
# source parent even with importlib mode and undo the repaired search path.
if os.environ.get(GATE_ENV) == "1":
    _installed_parent = importlib.import_module("intergen")
    if not _looks_installed(str(_installed_parent.__file__ or "")):
        raise pytest.UsageError("the installed tier resolved intergen outside site-packages")

# Keep this tier off the machine's own pre-transaction handlers. The repository-
# root conftest points pkm.pretxn.PRETXN_HANDLER_DIR at an empty throwaway
# directory so that no test run executes the handlers in
# /usr/lib/pkm/pre-transaction.d, where an installed machine keeps the backup
# engine's restore-point handler. That assignment binds the CHECKOUT's
# pkm.pretxn, which the repair above takes out of sys.modules: measured
# 2026-11-18, a module in this tier then imported the installed pkm.pretxn with
# its handler directory at the live path. Both of the installed package's seams
# are set here. The environment override is what handler_directory() reads
# first (R001.3 and later), and only it also reaches a command given an install
# root, a fresh import and a child process; the module default is all that an
# R001.2 or earlier pkm reads. A gate that must exercise a handler passes its
# own handler_dir.
if os.environ.get(GATE_ENV) == "1":
    _PRETXN_EMPTY = tempfile.mkdtemp(prefix="igos-installed-pretxn-")
    atexit.register(lambda: shutil.rmtree(_PRETXN_EMPTY, ignore_errors=True))
    os.environ["PKM_PRETXN_HANDLER_DIR"] = _PRETXN_EMPTY
    try:
        _installed_pretxn = importlib.import_module("pkm.pretxn")
    except ImportError:
        # require_installed_intergenos and the gates that import pkm report a
        # missing package; this block only isolates one that is present.
        pass
    else:
        _installed_pretxn.PRETXN_HANDLER_DIR = Path(_PRETXN_EMPTY)

_SKIP_REASON = (
    f"NOT VERIFIED: the installed-system gate tier did not run because {GATE_ENV}=1 "
    "was not set. This is a SKIP, not a pass: none of the composition properties "
    "this tier covers have been checked. It is invoked from the post-install "
    "evaluation checklist and the promotion checklist."
)


def _is_installed_policy_leg(item):
    """The policy-only class reads the installed system and may join this tier."""
    policy = (Path(__file__).resolve().parents[2] / "intergen" / "tests" /
              "test_privileged_boundary_gate.py")
    return (Path(str(item.fspath)).resolve() == policy and
            getattr(getattr(item, "cls", None), "__name__", None) ==
            "Leg2RealPolicyKitPathTests")


def pytest_collection_modifyitems(config, items):
    """Deselect the whole tier unless it was asked for, with a loud reason.

    When the tier IS asked for, only it and the installed PolicyKit leg may run.
    The runner selects that class explicitly, without its source-only siblings.
    This tier takes the source checkout off sys.path so it can import the installed
    package (see :func:`_repair_import_path`); every other tier in this
    repository imports the project FROM that checkout and would break. Refusing
    a mixed session is how that repair stays safe to make.
    """
    if os.environ.get(GATE_ENV) != "1":
        skip = pytest.mark.skip(reason=_SKIP_REASON)
        here = Path(__file__).resolve().parent
        for item in items:
            try:
                in_tier = here in Path(str(item.fspath)).resolve().parents
            except OSError:
                in_tier = False
            if in_tier:
                item.add_marker(skip)
        return

    here = Path(__file__).resolve().parent
    outsiders = []
    for item in items:
        try:
            in_tier = here in Path(str(item.fspath)).resolve().parents
        except OSError:
            in_tier = False
        if not in_tier and not _is_installed_policy_leg(item):
            outsiders.append(str(item.nodeid))
    if outsiders:
        raise pytest.UsageError(
            f"{GATE_ENV}=1 selects the installed-system gate tier, which must "
            f"run ALONE: it removes the source checkout from sys.path so it can "
            f"import the INSTALLED package, and the rest of this repository's "
            f"tests import the project from that checkout. "
            f"{len(outsiders)} test(s) outside the tier were collected, "
            f"starting with {outsiders[0]}. Run the tier by itself "
            f"(scripts/run-installed-gates.py does).")
    return


def _real_home() -> Path:
    """The invoking account's REAL home directory.

    Read from the password database rather than $HOME, because the project-root
    conftest rewrites the XDG variables and a future change could rewrite HOME the
    same way. The password database is the one source that a test-harness
    convenience cannot move.
    """
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


@pytest.fixture(scope="session")
def real_home() -> Path:
    return _real_home()


@pytest.fixture(scope="session")
def os_release() -> dict[str, str]:
    """/etc/os-release parsed. Absent or unparseable is a FAILURE, never a skip."""
    path = Path("/etc/os-release")
    if not path.is_file():
        pytest.fail(
            "/etc/os-release is absent. This tier only has meaning on an installed "
            "InterGenOS system; refusing to report anything about a machine it "
            "cannot identify."
        )
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        out[key.strip()] = value.strip().strip('"').strip("'")
    return out


@pytest.fixture(scope="session", autouse=True)
def require_installed_intergenos(os_release):
    """Refuse to run against anything that is not an installed InterGenOS system.

    THREE CHECKS, and the third is the one that was missing. Presence of the
    installed directory says the shipped package EXISTS; it says nothing about
    which package the gates are importing. Until 2026-08-24 this fixture stopped
    at presence, and the tier imported the source checkout in every invocation
    while reporting as though it had measured the installed system. Asking where
    ``intergen`` actually resolved is the only check that could have caught that,
    so it is now asked, and it is asked of the imported module rather than of the
    filesystem.
    """
    if os_release.get("ID") != "intergenos":
        pytest.fail(
            "This machine does not identify as InterGenOS "
            f"(ID={os_release.get('ID')!r}). The installed-system gates measure "
            "properties of a real InterGenOS install; running them elsewhere would "
            "produce a verdict about nothing."
        )
    site = Path("/usr/lib") / f"python3.{sys.version_info.minor}" / "site-packages" / "intergen"
    if not site.is_dir():
        pytest.fail(
            f"The installed assistant package is not present at {site}. This tier "
            "reads the SHIPPED modules, not the source tree, so it cannot run here."
        )

    import intergen
    resolved = intergen.__file__ or ""
    if not _looks_installed(resolved):
        pytest.fail(
            "THIS TIER IS MEASURING THE WRONG SOFTWARE.\n"
            f"  `import intergen` resolved to: {resolved}\n"
            f"  the installed package is at:   {site}\n"
            "Every gate below reads the imported package, so a verdict from here "
            "would describe the source tree and would then be quoted as evidence "
            "about a release nobody installed.\n"
            f"  entries removed from sys.path before import: "
            f"{_REMOVED_FROM_PATH or 'none'}\n"
            f"  sys.path[0:4] now: {sys.path[0:4]}\n"
            "Run this tier by itself, from outside any checkout "
            "(scripts/run-installed-gates.py does exactly that)."
        )


@pytest.fixture(scope="session")
def installed_intergen_dir() -> Path:
    """The SHIPPED assistant package directory — the thing that actually runs."""
    import sys
    return Path("/usr/lib") / f"python3.{sys.version_info.minor}" / "site-packages" / "intergen"


@pytest.fixture(scope="session", autouse=True)
def refuse_to_measure_a_source_tree(installed_intergen_dir):
    """The `intergen` these gates import MUST be the installed one.

    Some gates in this tier read shipped files by path; others read the compiled
    code objects of `intergen.web_server` and `intergen.router`, which resolve
    through sys.path. Run from a checkout, those imports bind to the CHECKOUT,
    so the gate reports on the tree the author is editing while every message it
    prints says "the shipped modules". A checkout that already carries the fix
    then reads as an installed system that carries the fix — the exact
    silent-green this tier exists to prevent, and it is silent because a pass
    looks the same either way.

    Refusing here is a FAILURE, not a skip: "I measured the wrong thing" must
    never read as "I checked".
    """
    import intergen
    imported = Path(intergen.__file__).resolve().parent
    if imported != installed_intergen_dir.resolve():
        pytest.fail(
            "This tier imported the assistant package from\n"
            f"  {imported}\n"
            "but the installed package is at\n"
            f"  {installed_intergen_dir}\n"
            "so the gates that read compiled code objects would report on that "
            "directory instead of on what this machine actually runs. Run the "
            "tier from a directory where `import intergen` resolves to the "
            "installed package (a checkout on sys.path shadows it)."
        )


@pytest.fixture(scope="module", autouse=True)
def router_gates_write_their_trace_rows_somewhere_else(request):
    """The router gates route sentences IN THIS PROCESS, through the installed
    ConversationRouter, and every routed sentence writes trace rows — route
    decided, prompt assembled, memory enqueue — exactly as a served turn does.
    Nothing binds a turn around those calls, so the rows land in the USER'S live
    trace file (the same home, the same XDG state directory) with the placeholder
    turn identifier.

    The trace-integrity gate reads that live file and, by design, refuses any
    row it cannot join to a turn. It runs before the router gates in collection
    order, so the FIRST run on a machine passes and EVERY LATER RUN on the same
    machine fails on the previous run's rows. Measured 2026-09-11 on the
    validation laptop: run 1 green; run 2 refused with 126 orphaned rows, all
    router events, all written during run 1's router gates. That also means a
    validation run was leaving unjoinable rows in a user's record.

    For the router gate modules only, the trace goes to a temporary directory
    and the process-wide logger is reset around the module, the same way the
    unit tests isolate it. Every other module keeps the real path: the
    trace-integrity gate must read what the daemon actually wrote.
    """
    if not request.module.__name__.rsplit(".", 1)[-1].startswith("test_router_"):
        yield
        return
    import tempfile
    from intergen import glass
    with tempfile.TemporaryDirectory(prefix="installed-gate-trace-") as tmp:
        previous_env = os.environ.get("XDG_STATE_HOME")
        os.environ["XDG_STATE_HOME"] = tmp
        previous_logger = glass._glass
        glass._glass = None          # the next emit builds a logger under tmp
        try:
            yield
        finally:
            glass._glass = previous_logger
            if previous_env is None:
                os.environ.pop("XDG_STATE_HOME", None)
            else:
                os.environ["XDG_STATE_HOME"] = previous_env
