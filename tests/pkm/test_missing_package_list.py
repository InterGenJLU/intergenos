# SPDX-License-Identifier: GPL-3.0-or-later
"""Commands with a real empty cache must explain what they cannot know."""

import json

import pytest

from pkm import cli
from pkm.database import PackageDB
from pkm.repo import RepoManager


@pytest.fixture
def machine(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    before = cli.install_root()
    cli.set_install_root(root)
    repo = RepoManager(root=root)
    monkeypatch.setattr(cli, "repo_manager", lambda: repo)
    monkeypatch.delenv(cli._SELF_UPGRADE_CONTINUATION_ENV, raising=False)
    monkeypatch.delenv(cli._APPROVED_REST_ENV, raising=False)
    try:
        with PackageDB(root / "var/lib/igos/pkm.db", root=str(root)) as db:
            db.add_installed("editor", "1", release=1, tier="core")
            yield db, repo
    finally:
        cli.set_install_root(before)


def _run(db, words, capsys):
    command, *args = words.split()
    method = "update" if command == "sync" else command.replace("-", "_")
    parsed = cli.build_parser().parse_args([command, *args])
    capsys.readouterr()
    try:
        code = getattr(cli, "cmd_" + method)(db, parsed) or 0
    except SystemExit as exc:
        code = exc.code
    out, err = capsys.readouterr()
    print(words, code, out, err)
    text = " ".join((out + " " + err).split())
    assert text.count("no list of available packages") == 1
    assert text.count("sudo pkm sync") == 1
    assert "up to date" not in text.lower()
    assert "not found" not in text.lower()
    return code, text


@pytest.mark.parametrize("words", [
    "upgrade --all", "upgrade --security-only", "upgrade --all --dry-run",
    "upgrade editor", "list upgradable", "list upgradeable",
])
@pytest.mark.parametrize("unreadable", [False, True])
def test_no_comparison_without_an_index(machine, capsys, monkeypatch, words, unreadable):
    db, repo = machine
    if unreadable:
        def fail():
            raise PermissionError("unreadable cache")
        monkeypatch.setattr(repo, "_ensure_synced", fail)
    code, _ = _run(db, words, capsys)
    assert code == 1


def test_a_continuation_counts_the_approved_upgrades_still_waiting(
        machine, capsys, monkeypatch):
    db, repo = machine
    monkeypatch.setenv(cli._SELF_UPGRADE_CONTINUATION_ENV, "1-1 -> 1-2")
    monkeypatch.setenv(cli._APPROVED_REST_ENV, json.dumps({
        "upgrade": {"editor": "2-1", "viewer": "2-1"}, "new": {}, "refused": {}}))
    code, text = _run(db, "upgrade --all --yes", capsys)
    assert code == 1 and "2 packages" in text and "still" in text


def test_no_index_is_unknown_even_without_installed_packages(machine, capsys, monkeypatch):
    db, repo = machine
    monkeypatch.setattr(db, "list_installed", lambda: [])
    assert _run(db, "upgrade --all", capsys)[0] == 1


@pytest.mark.parametrize("words,expected", [
    ("install cowsay", 1), ("install cowsay editor", 1), ("reinstall editor", 1),
    ("search editor", 0), ("search cowsay", 0), ("info cowsay", 1),
    ("list available", 0), ("check-updates", 1), ("sync", 1),
])
def test_every_other_index_reader_names_the_missing_list(
        machine, capsys, words, expected, monkeypatch):
    db, repo = machine
    repo.repos.clear()  # no remote, even for an explicit sync
    monkeypatch.setattr(cli, "helper_is_present", lambda name: False)
    code, text = _run(db, words, capsys)
    assert code == expected
    if words == "search editor":
        assert "editor" in text and "installed" in text.lower()
    assert db.get_installed("editor")["version"] == "1"
