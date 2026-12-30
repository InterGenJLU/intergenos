# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""What ``scripts/publish-repo.sh`` uploads is readable for every client.

The whole script runs, on a list signed with a throw-away key (--skip-sign).
Only ``ssh`` is stood in, by a program that runs the remote command on this
machine: rsync is the real one at both ends.  The result is asked for through
the stand-in mirror, which refuses what the real mirror's account cannot read.
"""

import gzip
import hashlib
import importlib.util
import json
import os
import subprocess
import tarfile
from io import BytesIO
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "mirror_stand_in", Path(__file__).with_name("mirror_stand_in.py"))
mirror_stand_in = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(mirror_stand_in)

SSH = """#!/bin/bash
while [ $# -gt 0 ]; do
    case "$1" in -p|-o|-l) shift 2 ;; -*) shift ;; *) break ;; esac
done
shift
export PATH=/usr/bin:/bin
umask "$MIRROR_UMASK"
exec /bin/sh -c "$*"
"""


@pytest.fixture(scope="module")
def signer(tmp_path_factory):
    home = tmp_path_factory.mktemp("publish-key")
    home.chmod(0o700)
    env = os.environ | {"GNUPGHOME": str(home)}
    try:
        subprocess.run(
            ["gpg", "--batch", "--pinentry-mode", "loopback", "--passphrase", "",
             "--quick-gen-key", "test-publish-upload", "default", "default", "never"],
            env=env, check=True, capture_output=True)
        yield env
    finally:
        subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"], check=True)
        subprocess.run(["gpgconf", "--homedir", str(home), "--remove-socketdir"], check=True)


class Publish:
    """One live set on the mirror and one stage, two of whose files changed."""

    def __init__(self, tmp_path, signer, closed):
        self.tmp, self.signer = tmp_path, signer
        self.umask = 0o077 if closed else 0o022
        self.stage, self.sources = tmp_path / "stage", tmp_path / "sources"
        self.site = tmp_path / "site"
        self.remote = self.site / "x86_64"
        self.old = self.remote / "_staging-20261201T000000Z"
        bin_folder = tmp_path / "bin"
        for folder in (self.stage, self.sources, self.old / "sources", bin_folder):
            folder.mkdir(parents=True)
        (bin_folder / "ssh").write_text(SSH)
        (bin_folder / "ssh").chmod(0o755)
        self.bin = bin_folder
        packages = {}
        for name, changed in (("same", False), ("moved", True)):
            archive, source = f"{name}-1.igos.tar.gz", f"{name}-1-1.igos.src.tar.gz"
            for folder, old, file in ((self.stage, self.old, archive),
                                      (self.sources, self.old / "sources", source)):
                self.write_archive(folder / file, name, b"as published now")
                self.write_archive(old / file, name, b"older" if changed
                                   else b"as published now")
                os.utime(old / file, (1.7e9, 1.7e9))
            packages[name] = {
                "version": "1", "release": 1, "filename": archive,
                "sha256": hashlib.sha256((self.stage / archive).read_bytes()).hexdigest(),
                "size": (self.stage / archive).stat().st_size, "source_archive": source,
                "source_sha256": hashlib.sha256((self.sources / source).read_bytes()).hexdigest()}
        self.write_list(self.stage / "InterGenOS.db", packages)
        self.write_list(self.old / "InterGenOS.db", {})
        (self.remote / "current").symlink_to(self.old.name)
        for path in self.site.rglob("*"):
            if not path.is_symlink():
                path.chmod(0o755 if path.is_dir() else 0o644)
        for folder in (self.stage, self.sources):
            for file in folder.iterdir():
                file.chmod(0o600 if closed else 0o644)
            folder.chmod(0o700 if closed else 0o755)

    @staticmethod
    def write_archive(path, name, payload):
        info = f"pkgname = {name}\npkgver = 1\npkgrel = 1\npkgdesc = x\ntier = extra\nlicense = MIT\n"
        with tarfile.open(path, "w:gz") as archive:
            for member, data in (("./.PKGINFO", info.encode()), ("./payload", payload * 4000)):
                entry = tarfile.TarInfo(member)
                entry.size = len(data)
                archive.addfile(entry, BytesIO(data))

    def write_list(self, path, packages):
        with gzip.open(path, "wt") as handle:
            json.dump({"version": 1, "arch": "x86_64", "package_count": len(packages),
                       "packages": packages}, handle)
        subprocess.run(["gpg", "--batch", "--local-user", "test-publish-upload",
                        "--detach-sign", "--armor", "-o", str(path) + ".sig", str(path)],
                       env=self.signer, check=True, capture_output=True)

    def run(self, **env):
        return subprocess.run(
            ["/usr/bin/bash", str(ROOT / "scripts/publish-repo.sh"),
             "--archive-dir", str(self.stage), "--skip-sign", "--skip-transparency"],
            cwd=ROOT, text=True, capture_output=True, stdin=subprocess.DEVNULL,
            umask=self.umask, env=self.signer | {
                "PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.tmp),
                "PUBLISH_REMOTE_HOST": "mirror.invalid",
                "PUBLISH_REMOTE_PATH": str(self.remote),
                "PUBLISH_SOURCES_DIR": str(self.sources),
                "PUBLISH_MIN_FREE_PCT": "0",
                "MIRROR_UMASK": "%03o" % self.umask} | env)

    @property
    def live(self):
        return (self.remote / "current").resolve()

    def answers(self):
        """What a client gets for every file of the live set."""
        return {str(p.relative_to(self.live)):
                mirror_stand_in.decide(self.site, f"/x86_64/current/{p.relative_to(self.live)}")[0]
                for p in self.live.rglob("*") if p.is_file()}


@pytest.mark.parametrize("closed", [True, False], ids=["closed-stage", "open-stage"])
def test_every_file_sent_is_served(tmp_path, signer, closed):
    publish = Publish(tmp_path, signer, closed)
    done = publish.run()
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    assert publish.live != publish.old
    answers = publish.answers()
    assert len(answers) == 7                # 2 packages, 2 sources, list, signature, key
    assert set(answers.values()) == {200}, answers


@pytest.mark.parametrize("closed", [True, False], ids=["closed-stage", "open-stage"])
def test_an_unchanged_file_is_linked_and_only_a_changed_one_is_sent(tmp_path, signer, closed):
    publish = Publish(tmp_path, signer, closed)
    before = {p: p.stat().st_mtime for p in publish.old.rglob("*") if p.is_file()}
    old = {str(p.relative_to(publish.old)): p.stat().st_ino for p in before}
    done = publish.run()
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    linked = sorted(name for name, inode in old.items()
                    if (publish.live / name).stat().st_ino == inode)
    assert linked == ["same-1.igos.tar.gz", "sources/same-1-1.igos.src.tar.gz"]
