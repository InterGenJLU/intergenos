# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""`pkm upgrade` installs the list it showed before its question, nothing else.

WHAT A PERSON MET. The plan named the dependencies a new release asks for
itself. What those need in turn was worked out after the answer, and installed
as well: a person who said yes to three packages got five.

When pkm was in the queue it replaced itself first, and the new release worked
the queue out anew from the whole index: `pkm upgrade pkm curl --all` went on
with every other package that had a newer build. A database or a staging
directory named on the command line was left behind on the way.

An install that someone else asked about, the assistant with its card, came
with a --yes and no list: the card named one package, and pkm installed what
it needed as well, however many that were. The list they were shown is handed
over now, and pkm installs that list or nothing.

The database, the resolver and the installer are the real ones here, on
archives in a scratch root.
"""

import io
import json
import os
import sys
import tarfile
from types import SimpleNamespace

import pytest

from pkm import cli
from pkm.database import PackageDB
from pkm.repo import RepoManager

ASKED = [["--security-only"], ["--all", "--security-only"], ["--all"],
         ["welcome"], ["welcome", "--security-only"]]


class Machine:
    """Packages at 1.0 on a scratch root, and an index that offers 2.0."""

    def __init__(self, tmp_path, monkeypatch, capsys):
        self.folder, self.patch, self.capsys = tmp_path, monkeypatch, capsys
        root = tmp_path / "root"
        root.mkdir()
        before = cli.install_root()
        monkeypatch.setattr(cli, "refresh_available_updates_after_transaction", lambda db: None)
        self.restore = lambda: cli.set_install_root(before)
        cli.set_install_root(root)
        self.open()
        self.offered = {}
        self.at_the_question = lambda: None
        self.repo = SimpleNamespace(
            has_synced_index=lambda: True, get_package=self.offered.get,
            download_package=lambda name, reporter=None: (True, str(self.archive(name))))
        self.repo.resolve_dependencies = (
            lambda name, db: RepoManager.resolve_dependencies(self.repo, name, db))
        monkeypatch.setattr(cli, "repo_manager", lambda: self.repo)

    def open(self):
        self.db = PackageDB(self.folder / "pkm.db", root=str(self.folder / "root"))

    def archive(self, name):
        path = self.folder / f"{name}-2.0-1.igos.tar.gz"
        body = f"pkgname = {name}\npkgver = 2.0\npkgrel = 1\n".encode()
        with tarfile.open(path, "w:gz") as tar:
            info = tarfile.TarInfo(".PKGINFO")
            info.size = len(body)
            tar.addfile(info, io.BytesIO(body))
        return path

    def offer(self, name, *needs, installed=True, version="2.0", **more):
        self.offered[name] = {"name": name, "version": version, "release": 1,
                              "security": True, "depends": list(needs), "size": 1 << 20, **more}
        if installed:
            self.db.add_installed(name, "1.0", release=1, tier="core")

    def now(self):
        return {p["name"]: p["version"] for p in self.db.list_installed()}

    def upgrade(self, *words, env=None, typed="y", terminal=True):
        """Type `pkm WORDS` and answer the question: the status, the words
        before the question, and those after it."""
        asked = []

        def answer(prompt=""):
            asked.append(self.said())
            self.at_the_question()
            return typed

        for name in ("PKM_CONTINUED_AFTER_SELF_UPGRADE", "PKM_APPROVED_REST"):
            self.patch.delenv(name, raising=False)
        for name, value in (env or {}).items():
            self.patch.setenv(name, value)
        self.patch.setattr("builtins.input", answer)
        self.patch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: terminal))
        self.said()
        try:
            code = cli.cmd_upgrade(self.db, cli.build_parser().parse_args(list(words))) or 0
        except SystemExit as stopped:
            code = stopped.code or 0
        after = self.said()
        return code, (asked[0] if asked else after), (after if asked else "")

    def install(self, name, approved=None):
        """`pkm install --yes NAME`, as the assistant starts it with the list
        its card showed: the status and the words."""
        self.patch.delenv("PKM_APPROVED_INSTALL", raising=False)
        if approved is not None:
            self.patch.setenv("PKM_APPROVED_INSTALL",
                              approved if isinstance(approved, str) else json.dumps(approved))
        self.patch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: False))
        self.said()
        try:
            code = cli.cmd_install(self.db, cli.build_parser().parse_args(["install", "--yes", name])) or 0
        except SystemExit as stopped:
            code = stopped.code or 0
        return code, self.said()

    def said(self):
        both = self.capsys.readouterr()
        return " ".join((both.out + both.err).split())


@pytest.fixture
def machine(tmp_path, monkeypatch, capsys):
    made = Machine(tmp_path, monkeypatch, capsys)
    yield made
    made.db.close()
    made.restore()


def chain(machine, top="welcome"):
    """TOP's new release needs `middle`, and that needs `leaf`: both new here."""
    machine.offer("leaf", installed=False)
    machine.offer("middle", "leaf", installed=False)
    machine.offer(top, "middle")


def unnamed(changed, shown):
    return sorted(name for name in changed if f" {name}" not in shown.replace(",", " "))


@pytest.mark.parametrize("words", ASKED, ids=" ".join)
def test_the_question_names_every_package_the_answer_installs(machine, words):
    chain(machine)
    code, preview, _ = machine.upgrade("upgrade", *words, "--dry-run")
    assert code == 0 and unnamed(["welcome", "middle", "leaf"], preview) == []
    assert machine.now() == {"welcome": "1.0"}
    code, shown, after = machine.upgrade("upgrade", *words)
    assert code == 0, after
    assert machine.now() == {"welcome": "2.0", "middle": "2.0", "leaf": "2.0"}
    assert unnamed(machine.now(), shown) == []
    assert "Download size: ~3.0 MiB" in shown


def test_the_list_is_not_worked_out_again_after_the_answer(machine):
    chain(machine)
    machine.offer("late", installed=False)
    machine.at_the_question = lambda: machine.offered["leaf"]["depends"].append("late")
    code, _, after = machine.upgrade("upgrade", "--all")
    assert code == 0, after
    assert "late" not in machine.now()


def test_a_package_two_upgrades_need_is_named_and_installed_once(machine):
    chain(machine)
    machine.offer("curl", "leaf")
    code, shown, after = machine.upgrade("upgrade", "--all")
    assert code == 0, after
    assert set(machine.now().values()) == {"2.0"} and len(machine.now()) == 4
    assert shown.count("leaf") == 1 and after.count("Installed new dep for") == 2


def test_an_upgrade_that_cannot_be_planned_is_told_before_the_question(machine):
    machine.offer("welcome", "gone")
    machine.offer("curl")
    code, shown, after = machine.upgrade("upgrade", "--all")
    assert "Upgrade plan: 1 package(s)" in shown and "gone" in shown
    assert machine.now() == {"welcome": "1.0", "curl": "2.0"}
    assert code == 1 and "did not upgrade: welcome" in after


def restart(machine, *words, before=(), **typed):
    """Stage one, up to the moment pkm would run its new release; what it
    showed, and the command and the environment it hands over."""
    handed = {}

    def execve(path, argv, env):
        handed.update(argv=argv[argv.index("pkm") + 1:], env=env)
        raise SystemExit(0)  # a real one never returns

    machine.patch.setattr(os, "execve", execve)
    _, shown, after = machine.upgrade(*before, "upgrade", *words, **typed)
    assert handed, shown + after
    machine.open()  # the replaced pkm closed it, and the new one opens it again
    assert machine.now()["pkm"] == "2.0"
    return shown, handed["argv"], {k: v for k, v in handed["env"].items() if k.startswith("PKM_")}


@pytest.mark.parametrize("words, left", [
    (["pkm", "curl", "--all"], ["zlib"]), (["--all"], []), (["--security-only"], ["zlib"])],
    ids=["named", "all", "security"])
def test_after_the_restart_only_the_approved_rest_goes_on(machine, words, left):
    machine.offer("pkm")
    chain(machine, "curl")
    machine.offer("zlib", security=False)
    shown, argv, env = restart(machine, *words)
    machine.offer("newcomer", security=True)  # offered since the question
    code, said, _ = machine.upgrade(*argv, env=env)
    assert code == 0, said
    assert "Upgrade plan" in shown and "Upgrade plan" not in said, "the approved list is shown once"
    assert sorted(n for n, v in machine.now().items() if v == "1.0") == sorted(["newcomer", *left])
    assert unnamed([n for n, v in machine.now().items() if v == "2.0"], shown) == []


def test_the_restart_keeps_where_pkm_works_and_how_it_waits(machine):
    machine.offer("pkm")
    machine.offer("curl")
    _, argv, _ = restart(machine, "--all", before=[
        "--db", "/x/pkm.db", "--staging-dir", "/x/room", "--no-wait", "--wait-timeout", "30"])
    typed = cli.build_parser().parse_args(argv)
    assert (typed.db, typed.staging_dir) == ("/x/pkm.db", "/x/room")
    assert (typed.wait, typed.wait_timeout) == (False, 30)


@pytest.mark.parametrize("moved", [
    lambda m: m.offer("curl", installed=False, version="2.1"),
    lambda m: m.offer("curl", "leaf", installed=False),
    lambda m: m.offered.pop("curl")], ids=["another build", "a new need", "no longer offered"])
def test_a_rest_that_is_no_longer_what_was_approved_stops_before_a_write(machine, moved):
    machine.offer("pkm")
    machine.offer("curl")
    machine.offer("zlib")
    machine.offer("leaf", installed=False)
    _, argv, env = restart(machine, "--all")
    moved(machine)
    code, said, _ = machine.upgrade(*argv, env=env)
    assert code == 1 and "no longer what you approved" in said
    assert machine.now() == {"pkm": "2.0", "curl": "1.0", "zlib": "1.0"}


def test_an_upgrade_left_out_before_the_restart_still_counts_at_the_end(machine):
    machine.offer("pkm")
    machine.offer("curl")
    machine.offer("welcome", "gone")
    _, argv, env = restart(machine, "--all")
    code, said, _ = machine.upgrade(*argv, env=env)
    assert code == 1 and "did not upgrade: welcome" in said
    assert machine.now() == {"pkm": "2.0", "curl": "2.0", "welcome": "1.0"}


def test_after_an_older_pkm_a_person_is_asked_again_with_the_whole_list(machine):
    chain(machine, "curl")
    older = {"PKM_CONTINUED_AFTER_SELF_UPGRADE": "0.2.0-121 -> 0.2.0-122"}
    code, shown, after = machine.upgrade("upgrade", "--all", "--yes", env=older, typed="n")
    assert code == 0 and unnamed(["curl", "middle", "leaf"], shown) == []
    assert "Aborted" in after and machine.now() == {"curl": "1.0"}
    code, said, asked = machine.upgrade("upgrade", "--all", "--yes", env=older, terminal=False)
    assert code == 0 and asked == ""
    assert machine.now() == {"curl": "2.0", "middle": "2.0", "leaf": "2.0"}


def test_what_is_held_is_named_when_the_kernel_is_all_that_is_left(machine):
    machine.offer("linux-kernel")
    machine.offer("curl")
    machine.db.set_held("curl")
    code, said, _ = machine.upgrade("upgrade", "--security-only", "--dry-run")
    assert code == 0 and "Excluded (held): curl" in said
    assert "only candidate" not in said


def test_a_flagged_build_that_is_current_is_not_said_to_be_missing_from_the_index(machine):
    machine.offer("curl")
    machine.db.remove_installed("curl")
    machine.db.add_installed("curl", "2.0", release=1, tier="core")
    _, said, _ = machine.upgrade("upgrade", "--security-only", "--dry-run")
    assert "No newer security-flagged build was selected." in said
    assert "no entries" not in said


SHOWN = {"leaf": "2.0-1", "middle": "2.0-1", "game": "2.0-1"}


@pytest.fixture
def game(machine, monkeypatch):
    """`game` needs `middle`, and that needs `leaf`; none is installed. The
    restore points an install takes are counted."""
    from pkm import pretxn
    machine.restore_points = []
    monkeypatch.setattr(pretxn, "run_pre_transaction_hook",
                        lambda *a, **k: machine.restore_points.append(a[2]))
    machine.offer("leaf", installed=False)
    machine.offer("middle", "leaf", installed=False)
    machine.offer("game", "middle", installed=False)
    return machine


def test_an_install_brings_the_list_that_was_approved(game):
    code, said = game.install("game", SHOWN)
    assert code == 0, said
    assert game.now() == {"leaf": "2.0", "middle": "2.0", "game": "2.0"}


@pytest.mark.parametrize("change, named", [
    (lambda m: m.offer("late", installed=False) or m.offer("middle", "leaf", "late", installed=False),
     "late: you approved nothing, it is now 2.0-1"),
    (lambda m: m.offer("leaf", installed=False, version="3.0"),
     "leaf: you approved 2.0-1, it is now 3.0-1"),
    (lambda m: m.db.add_installed("leaf", "2.0", release=1, tier="core"),
     "leaf: you approved 2.0-1, it is now nothing"),
    (lambda m: m.offered.pop("game"), "game: you approved 2.0-1, it is now nothing"),
], ids=["one more", "another build", "one fewer", "gone from the index"])
def test_an_install_that_is_no_longer_what_was_approved_installs_nothing(game, change, named):
    change(game)
    before = game.now()
    code, said = game.install("game", SHOWN)
    assert code == cli.EXIT_NOT_AS_APPROVED == 4 and named in said and "so nothing was installed" in said
    assert game.now() == before and game.restore_points == []


def test_an_approval_of_one_package_does_not_cover_what_it_needs(game):
    code, said = game.install("game", {"game": None})
    assert code == 4 and "leaf: you approved nothing" in said and "middle: you approved nothing" in said
    assert "game: you approved" not in said and game.now() == {}
    code, said = game.install("leaf", {"leaf": None})
    assert code == 0 and game.now() == {"leaf": "2.0"}


def test_a_list_that_cannot_be_read_installs_nothing(game):
    for handed in ("{", "3", '["game"]'):
        code, said = game.install("game", handed)
        assert code == 4 and "cannot be read" in said and game.now() == {}, handed


def test_a_person_at_a_terminal_hands_no_list_over(game):
    code, said = game.install("game")
    assert code == 0 and len(game.now()) == 3


def test_the_list_does_not_reach_what_pkm_starts(game):
    game.install("game", SHOWN)
    assert "PKM_APPROVED_INSTALL" not in os.environ


_BACKUP = "intergenos-backup"


@pytest.mark.parametrize("front,continued,groups", [
    (["pkm", _BACKUP], False, [["pkm"], [_BACKUP], ["app", "zip"]]),
    (["pkm"], False, [["pkm"], ["app", "zip"]]),
    ([_BACKUP], False, [[_BACKUP], ["app", "zip"]]),
    ([], False, [["app", "zip"]]),
    ([_BACKUP], True, [[_BACKUP], ["app", "zip"]]),
])
def test_the_tools_go_first_with_a_small_restore_point_each(
        machine, front, continued, groups):
    from pkm import pretxn
    seen, answered, handed = [], [], []
    for name in [*front, "app", "zip"]:
        machine.offer(name)
    machine.at_the_question = lambda: answered.append(True)

    def capture(db, verb, names, **kwargs):
        seen.append(list(names))

    def again(path, argv, env):
        handed.append((argv[argv.index("pkm") + 1:],
                       {k: v for k, v in env.items() if k.startswith("PKM_")}))
        raise SystemExit(0)

    machine.patch.setattr(pretxn, "run_pre_transaction_hook", capture)
    machine.patch.setattr(os, "execve", again)
    words, env = ["upgrade", "--all"], {}
    if continued:
        words.append("--yes")
        env = {cli._SELF_UPGRADE_CONTINUATION_ENV: "1-1 -> 1-2",
               cli._APPROVED_REST_ENV: json.dumps({
                   "upgrade": cli._builds(machine.offered.values()),
                   "new": {}, "refused": {}})}
    for turn in range(3):
        code, shown, after = machine.upgrade(*words, env=env)
        assert code == 0, shown + after
        if not handed:
            break
        words, env = handed.pop()
        machine.open()
        assert "--yes" in words
        assert set(json.loads(env[cli._APPROVED_REST_ENV])["upgrade"]) == {
            n for n, v in machine.now().items() if v == "1.0"}
    else:
        pytest.fail("the queue did not finish")
    assert seen == groups
    assert len(answered) == (0 if continued else 1)
    assert set(machine.now().values()) == {"2.0"}


def test_a_tool_that_did_not_upgrade_stops_the_remaining_writes(machine):
    machine.offer(_BACKUP)
    machine.offer("app")
    machine.patch.setattr(machine.repo, "download_package",
                          lambda name: (False, "offline") if name == _BACKUP
                          else (True, str(machine.archive(name))))
    code, _, said = machine.upgrade("upgrade", "--all")
    assert code == 1
    assert machine.now() == {_BACKUP: "1.0", "app": "1.0"}
    assert "waiting" in said
    assert f"1 of 1 package(s) did not upgrade: {_BACKUP}." in " ".join(said.split())


def test_a_repeated_backup_offer_after_its_own_restart_cannot_loop(machine):
    machine.offer(_BACKUP)
    machine.offer("app")
    code, said, _ = machine.upgrade("upgrade", "--all", "--yes", env={
        cli._SELF_UPGRADE_CONTINUATION_ENV: f"{_BACKUP} 1-1 -> 2-1",
        cli._APPROVED_REST_ENV: json.dumps({
            "upgrade": {"app": "2.0-1"}, "new": {}, "refused": {}})})
    assert code == 1 and "refusing to loop" in said
    assert machine.now() == {_BACKUP: "1.0", "app": "1.0"}


def test_each_upgrade_and_dependency_reports_work_but_never_over_a_question(machine):
    import time
    from pkm import progress
    machine.offer("editor", "libextra")
    machine.offer("libextra", installed=False)
    machine.offer("viewer", "libextra")
    machine.patch.setattr(progress, "HEARTBEAT_AFTER", .03)
    machine.patch.setattr(progress, "HEARTBEAT_EVERY", .03)
    download = machine.repo.download_package

    def slow_download(name, **kwargs):
        print(f"start-download-{name}")
        time.sleep(.14)
        print(f"end-download-{name}")
        return download(name, **kwargs)

    def ask(self, name, version):
        print(f"question-{name}")
        time.sleep(.14)
        print(f"answer-{name}")
        return 0

    machine.patch.setattr(machine.repo, "download_package", slow_download)
    machine.patch.setattr(cli.PackageInstaller, "_run_post_install_hook", ask)
    code, _, text = machine.upgrade("upgrade", "--all")
    assert code == 0, text
    for index, name in enumerate(("libextra", "editor", "viewer"), 1):
        action = "Installing" if index == 1 else "Upgrading"
        joiner = " to " if action == "Upgrading" else " "
        title = f"{action} {name}{joiner}2.0-1 ({index} of 3)"
        assert text.index(title) < text.index(f"start-download-{name}")
        assert "still working" in text.split(f"start-download-{name}")[1].split(
            f"end-download-{name}")[0]
        assert f"question-{name} answer-{name}" in text
    assert text.count("Installing libextra 2.0-1 (1 of 3)") == 1
    assert text.count("Upgraded editor to 2.0-1") == 1


def test_package_activity_stops_on_exception_and_at_a_nested_question(monkeypatch):
    import io
    import time
    from pkm import progress

    class Terminal(io.StringIO):
        def isatty(self):
            return True

    screen = Terminal()
    monkeypatch.setattr(progress, "HEARTBEAT_AFTER", .03)
    monkeypatch.setattr(progress, "HEARTBEAT_EVERY", .03)
    monkeypatch.setattr(sys, "stdout", screen)
    with pytest.raises(KeyboardInterrupt), progress.package_work():
        progress.begin_package("editor", "Upgrading editor to 2.0-1 (1 of 1)")
        time.sleep(.14)
        with progress.package_question():
            print("input", end="")
            with progress.package_question():
                time.sleep(.1)
            time.sleep(.1)
            print("end")
        time.sleep(.14)
        raise KeyboardInterrupt
    closed = screen.getvalue()
    time.sleep(.12)
    assert screen.getvalue() == closed
    before, after = closed.split("inputend")
    assert "still working" in before and "still working" in after
    assert "\r" in before and "\r" in after


def test_the_signing_notice_does_not_repeat_after_an_approved_restart(machine):
    machine.offer("pkm")
    machine.offer("linux-kernel")
    shown, argv, env = restart(machine, "--all", "--allow-kernel-replace")
    assert shown.count("signing key passphrase") == 1
    code, rest, after = machine.upgrade(*argv, env=env)
    assert code == 0 and "signing key passphrase" not in rest + after
    assert machine.now()["linux-kernel"] == "2.0"


def test_a_kernel_download_that_breaks_leaves_the_old_build_retryable(machine):
    machine.offer("linux-kernel")
    download = machine.repo.download_package
    machine.patch.setattr(machine.repo, "download_package", lambda name: (False, "offline"))
    words = ["upgrade", "linux-kernel", "--allow-kernel-replace"]
    code, _, said = machine.upgrade(*words)
    assert code == 1 and "offline" in said
    assert "run the same upgrade command again" in said
    assert "old boot image" in said and machine.now()["linux-kernel"] == "1.0"
    machine.patch.setattr(machine.repo, "download_package", download)
    assert machine.upgrade(*words)[0] == 0
    assert machine.now()["linux-kernel"] == "2.0"
