# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the actual upgrade loop through the first package download."""

from types import SimpleNamespace

import pytest

from pkm import cli, pretxn
from pkm.database import PackageDB


def queue(tmp_path, monkeypatch, names):
    db = PackageDB(tmp_path / "pkm.db", root=str(tmp_path / "root"))
    for name in names:
        db.add_installed(name, "1", release=1, tier="core")
    args = SimpleNamespace(
        packages=[], upgrade_all=True, upgrade_dry_run=False, upgrade_yes=True,
        upgrade_allow_kernel_replace=True, ignore_holds=False, allow_downgrade=False,
        upgrade_security_only=False, verbose=False, quiet=False,
    )
    repo = SimpleNamespace(
        get_package=lambda name: dict(name=name, version="2", release=1, depends=[]),
        has_synced_index=lambda: True,
        resolve_dependencies=lambda name, db: (True, [name]),
    )
    monkeypatch.setattr(cli, "repo_manager", lambda: repo)
    monkeypatch.setattr(cli, "_confirm_upgrade", lambda args: True)
    monkeypatch.setattr(cli, "refresh_available_updates_after_transaction",
                        lambda *a, **kw: None)
    return db, args, repo


@pytest.mark.parametrize("points,kept", [((), 0), ((), 1), ((), 3), (("7-ab",), 0)])
def test_protection_is_known_before_the_first_download(tmp_path, monkeypatch, capsys,
                                                      points, kept):
    names = ["aaa", "bbb", "ccc"]
    db, args, repo = queue(tmp_path, monkeypatch, names)
    capture = pretxn.PreTxnResult(True, ["backup"], [], [], points)
    monkeypatch.setattr(pretxn, "run_pre_transaction_hook", lambda *a, **k: capture)
    monkeypatch.setattr(cli, "_cached_old_archive", lambda *a: tmp_path / "cached")
    saved = []

    def save(name, version, release):
        saved.append(name)
        return (tmp_path / name, "digest") if name in names[:kept] else None

    def download(name):
        print("download", name)
        return False, "offline"

    monkeypatch.setattr(cli, "_save_rollback_archive", save)
    repo.download_package = download
    with db:
        cli.cmd_upgrade(db, args)
    text = " ".join(capsys.readouterr().out.split())
    before, after = text.split("download aaa", 1)
    assert sorted(saved) == names
    assert "restore point captured" not in text.lower()
    assert "relies on" not in text and "rollback" not in after
    if not points:
        if kept == len(names):
            assert "Kept rollback copies" in before
        else:
            assert f"{3 - kept} of 3" in before
            assert "rollback copy" in before
    else:
        assert "rollback copy" not in before
