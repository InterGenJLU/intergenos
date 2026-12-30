# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""What ``scripts/publish-repo.sh`` uploads reaches a client, or is not published.

The whole script runs, on a list signed with a throw-away key (--skip-sign).
Only ``ssh`` is stood in, by a program that runs the remote command on this
machine: rsync is the real one at both ends.  The result is asked for through
the stand-in mirror, which refuses what the real mirror's account cannot read;
the script's own curl asks it too, before clients are switched.
"""

import gzip
import hashlib
import importlib.util
import json
import os
import shlex
import shutil
import socket
import subprocess
import tarfile
import time
from io import BytesIO
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/publish-repo.sh"
_SPEC = importlib.util.spec_from_file_location(
    "mirror_stand_in", Path(__file__).with_name("mirror_stand_in.py"))
mirror_stand_in = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(mirror_stand_in)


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
    """One live set on the mirror and one stage.

    Clients have ``same`` already.  ``moved`` and the larger ``more`` changed,
    unless ``changed`` is False.
    """

    def __init__(self, tmp_path, signer, closed=False, changed=True):
        self.tmp, self.signer = tmp_path, signer
        self.umask = 0o077 if closed else 0o022
        self.stage, self.sources = tmp_path / "stage", tmp_path / "sources"
        self.site = tmp_path / "site"
        self.remote = self.site / "x86_64"
        self.old = self.remote / "_staging-20261201T000000Z"
        self.asked, self.live_when_asked = [], set()
        bin_folder = tmp_path / "bin"
        for folder in (self.stage, self.sources, self.old / "sources", bin_folder):
            folder.mkdir(parents=True)
        (bin_folder / "ssh").write_text(mirror_stand_in.SSH)
        (bin_folder / "ssh").chmod(0o755)
        self.bin = bin_folder
        self.packages = packages = {}
        for name, size in (("same", 1), ("moved", 2), ("more", 3)):
            archive, source = f"{name}-1.igos.tar.gz", f"{name}-1-1.igos.src.tar.gz"
            for folder, old, file in ((self.stage, self.old, archive),
                                      (self.sources, self.old / "sources", source)):
                self.write_archive(folder / file, name, b"as published now", size)
                if changed and name != "same":
                    self.write_archive(old / file, name, b"older", size)
                else:                       # written once: gzip notes the second
                    shutil.copyfile(folder / file, old / file)
                os.utime(old / file, (1.7e9, 1.7e9))
            packages[name] = {
                "version": "1", "release": 1, "filename": archive,
                "sha256": hashlib.sha256((self.stage / archive).read_bytes()).hexdigest(),
                "size": (self.stage / archive).stat().st_size, "source_filename": source,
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
    def write_archive(path, name, payload, size):
        info = f"pkgname = {name}\npkgver = 1\npkgrel = 1\npkgdesc = x\ntier = extra\nlicense = MIT\n"
        with tarfile.open(path, "w:gz") as archive:
            for member, data in (("./.PKGINFO", info.encode()), ("./payload", payload * 40000 * size)):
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

    def sign_again(self):
        (self.stage / "InterGenOS.db.sig").unlink()
        self.write_list(self.stage / "InterGenOS.db", self.packages)

    def wait_for_a_new_name(self):
        """A snapshot is named by the second; the next run shall not meet the last one's."""
        while (self.remote / time.strftime("_staging-%Y%m%dT%H%M%SZ", time.gmtime())).exists():
            time.sleep(0.05)

    def command(self, *more):
        return ["/usr/bin/bash", str(SCRIPT), "--archive-dir", str(self.stage),
                "--skip-sign", "--skip-transparency", *more]

    def mirror(self, fault=lambda target: None):
        def noting(target):
            self.live_when_asked.add(os.readlink(self.remote / "current"))
            return fault(target)
        return mirror_stand_in.MirrorStandIn(self.site, self.tmp, fault=noting)

    def environment(self, mirror, **env):
        return self.signer | {
            "PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.tmp),
            "PUBLISH_REMOTE_HOST": "mirror.invalid",
            "PUBLISH_REMOTE_PATH": str(self.remote),
            "PUBLISH_PUBLIC_URL": f"{mirror.url}/x86_64" if mirror else "https://mirror.invalid",
            "PUBLISH_PUBLIC_WAIT": "20",
            "CURL_CA_BUNDLE": str(mirror.certificate) if mirror else "",
            "PUBLISH_SOURCES_DIR": str(self.sources),
            "PUBLISH_MIN_FREE_PCT": "0",
            "MIRROR_UMASK": "%03o" % self.umask} | env

    def run(self, command=None, fault=lambda target: None, **env):
        with self.mirror(fault) as mirror:
            done = subprocess.run(
                command or self.command(), cwd=ROOT, text=True, capture_output=True,
                stdin=subprocess.DEVNULL, umask=self.umask, timeout=60,
                env=self.environment(mirror, **env))
        self.asked = mirror.asked
        return done

    @property
    def live(self):
        return (self.remote / "current").resolve()

    def answers(self):
        """What a client gets for every file of the live set."""
        return {str(p.relative_to(self.live)):
                mirror_stand_in.decide(self.site, f"/x86_64/current/{p.relative_to(self.live)}")[0]
                for p in self.live.rglob("*") if p.is_file()}


def said(done):
    return done.stdout[-3000:] + done.stderr[-3000:]


def way_on(done):
    """The command the script prints, as a shell reads it."""
    line, = [row for row in done.stderr.splitlines() if row.startswith("  Resume command:")]
    return shlex.split(line.split(":", 1)[1])


def assert_refused(done, publish, reason):
    assert done.returncode == 1, said(done)
    assert reason in done.stderr, said(done)
    assert "Not switched: clients keep the snapshot they had." in done.stderr
    assert publish.live == publish.old
    assert not os.path.lexists(publish.remote / "current.new"), said(done)
    assert set(publish.answers().values()) == {200}
    assert "symlink swapped" not in done.stdout


@pytest.mark.parametrize("closed", [True, False], ids=["closed-stage", "open-stage"])
def test_every_file_sent_is_served(tmp_path, signer, closed):
    publish = Publish(tmp_path, signer, closed)
    done = publish.run()
    assert done.returncode == 0, said(done)
    assert publish.live != publish.old
    answers = publish.answers()
    assert len(answers) == 9                # 3 packages, 3 sources, list, signature, key
    assert set(answers.values()) == {200}, answers


@pytest.mark.parametrize("closed", [True, False], ids=["closed-stage", "open-stage"])
def test_an_unchanged_file_is_linked_and_only_a_changed_one_is_sent(tmp_path, signer, closed):
    publish = Publish(tmp_path, signer, closed)
    before = {p: p.stat().st_mtime for p in publish.old.rglob("*") if p.is_file()}
    old = {str(p.relative_to(publish.old)): p.stat().st_ino for p in before}
    done = publish.run()
    assert done.returncode == 0, said(done)
    linked = sorted(name for name, inode in old.items()
                    if (publish.live / name).stat().st_ino == inode)
    assert linked == ["same-1.igos.tar.gz", "sources/same-1-1.igos.src.tar.gz"]


@pytest.mark.parametrize("changed, sample", [(True, "moved"), (False, "same")])
def test_five_files_are_fetched_from_the_new_set_before_the_switch(
        tmp_path, signer, changed, sample):
    """A changed package goes before a smaller one that clients have already."""
    publish = Publish(tmp_path, signer, changed=changed)
    done = publish.run()
    assert done.returncode == 0, said(done)
    assert publish.asked == [
        ("GET", f"/x86_64/current.new/{name}", 200) for name in (
            "InterGenOS.db", "InterGenOS.db.sig", "intergenos-release-key.asc",
            f"{sample}-1.igos.tar.gz", f"sources/{sample}-1-1.igos.src.tar.gz")]
    assert publish.live_when_asked == {publish.old.name}
    assert publish.live != publish.old
    assert not os.path.lexists(publish.remote / "current.new")


def test_without_sources_the_other_four_files_are_fetched(tmp_path, signer):
    publish = Publish(tmp_path, signer)
    done = publish.run(publish.command("--skip-sources"))
    assert done.returncode == 0, said(done)
    assert [target.rsplit("/", 1)[1] for _, target, _ in publish.asked] == [
        "InterGenOS.db", "InterGenOS.db.sig", "intergenos-release-key.asc", "moved-1.igos.tar.gz"]


@pytest.mark.parametrize("spoil, reason", [
    # `more` changed and is not among the fetched samples
    ("chmod 600 more-1.igos.tar.gz", "/more-1.igos.tar.gz"),
    ("chmod 640 sources/more-1-1.igos.src.tar.gz", "/sources/more-1-1.igos.src.tar.gz"),
    ("rm -f more-1.igos.tar.gz; ln -s absent more-1.igos.tar.gz", "/more-1.igos.tar.gz"),
    ("chmod 700 .", "/_staging-"),
    ("chmod 711 sources", "/sources"),
], ids=["file", "file-for-a-group", "link", "folder", "folder-without-reading"])
def test_a_closed_file_or_folder_stops_before_the_switch(tmp_path, signer, spoil, reason):
    publish = Publish(tmp_path, signer)
    done = publish.run(MIRROR_SPOIL=spoil)
    assert_refused(done, publish, "ERROR: 1 file(s) or folder(s) on the mirror are closed to clients")
    named = done.stderr.split("among them:\n", 1)[1].splitlines()[0]
    assert reason in named
    assert publish.asked == []


# `more` is never among the fetched samples: what is wrong with it only the
# comparison with the signed index can tell.
NOT_ALL = "does not hold every file that the signed index names, with its checksum"
LACKING = "rm -f {}"
CHANGED = "printf X | dd of={} conv=notrunc,nocreat status=none"


@pytest.mark.parametrize("spoil, told", [(LACKING, "FAILED open or read"), (CHANGED, "FAILED\n")],
                         ids=["lacking", "changed"])
@pytest.mark.parametrize("name", ["more-1.igos.tar.gz", "sources/more-1-1.igos.src.tar.gz"],
                         ids=["package", "source"])
def test_a_file_of_the_index_that_is_lacking_or_changed_stops_before_the_switch(
        tmp_path, signer, name, spoil, told):
    publish = Publish(tmp_path, signer)
    done = publish.run(MIRROR_SPOIL=spoil.format(name))
    assert_refused(done, publish, NOT_ALL)
    assert f"  {name}: {told}" in done.stderr
    assert publish.asked == []


def test_going_on_from_a_folder_that_lost_a_package_stops_before_the_switch(tmp_path, signer):
    """The signature is used again, so the index still names what is gone."""
    publish = Publish(tmp_path, signer, closed=True)
    first = publish.run(MIRROR_SPOIL="chmod 600 more-1.igos.tar.gz")
    assert_refused(first, publish, "closed to clients")
    package = publish.stage / "more-1.igos.tar.gz"
    package.rename(tmp_path / "held-back")
    publish.wait_for_a_new_name()
    second = publish.run(way_on(first))
    assert_refused(second, publish, NOT_ALL)
    (tmp_path / "held-back").rename(package)
    publish.wait_for_a_new_name()
    third = publish.run(way_on(second))
    assert third.returncode == 0, said(third)
    for name, entry in publish.packages.items():
        served = (publish.live / entry["filename"]).read_bytes()
        assert hashlib.sha256(served).hexdigest() == entry["sha256"], name


def test_a_set_that_holds_every_file_of_the_index_is_switched(tmp_path, signer):
    publish = Publish(tmp_path, signer)
    done = publish.run()
    assert done.returncode == 0, said(done)
    assert "comparing 6 files on the mirror with the signed index" in done.stdout
    assert "every package and source archive of the signed index is there" in done.stdout
    assert publish.live != publish.old


def promised_files(publish):
    """What the script's own function makes of the stage's index."""
    publish.sign_again()
    text = SCRIPT.read_text()
    start = text.index("promised_files() {")
    return subprocess.run(
        ["bash", "-c", text[start:text.index("\n}\n", start) + 3] + "promised_files"],
        capture_output=True, text=True, env={
            "PATH": "/usr/bin:/bin", "INDEX_PATH": str(publish.stage / "InterGenOS.db"),
            "SKIP_SOURCES": "false"})


def test_a_package_without_a_source_archive_owes_none(tmp_path, signer):
    publish = Publish(tmp_path, signer)
    del publish.packages["more"]["source_filename"], publish.packages["more"]["source_sha256"]
    done = promised_files(publish)
    assert done.returncode == 0, done.stderr
    assert [line.split("  ")[1] for line in done.stdout.splitlines()] == [
        "same-1.igos.tar.gz", "moved-1.igos.tar.gz", "more-1.igos.tar.gz",
        "sources/same-1-1.igos.src.tar.gz", "sources/moved-1-1.igos.src.tar.gz"]


def test_source_archives_that_were_left_out_are_not_compared_and_that_is_said(tmp_path, signer):
    publish = Publish(tmp_path, signer)
    done = publish.run(publish.command("--skip-sources"))
    assert done.returncode == 0, said(done)
    assert "comparing 3 files on the mirror with the signed index" in done.stdout
    assert "SKIP — the source archives it names were left out (--skip-sources)" in done.stdout
    assert "every package and source archive" not in done.stdout


@pytest.mark.parametrize("entry, reason", [
    ({"filename": "sources/../more-1.igos.tar.gz"}, "names a file that cannot be compared"),
    ({"filename": "-"}, "names a file that cannot be compared"),
    ({"filename": "more-1.igos.tar.gz\n"}, "names a file that cannot be compared"),
    ({"sha256": ""}, "names a file that cannot be compared"),
    ({"filename": "moved-1.igos.tar.gz"}, "names no package, or one file for two"),
], ids=["folder", "standard-input", "line-break", "no-checksum", "one-file-for-two"])
def test_an_index_that_cannot_be_compared_stops_before_the_switch(tmp_path, signer, entry, reason):
    publish = Publish(tmp_path, signer)
    publish.packages["more"].update(entry)
    publish.sign_again()
    done = publish.run()
    assert_refused(done, publish, "the signed index does not say which files clients will ask for")
    assert reason in done.stderr


def test_an_index_without_a_package_promises_nothing(tmp_path, signer):
    """An earlier gate refuses such an index too, so the function is asked alone."""
    publish = Publish(tmp_path, signer)
    publish.packages.clear()
    done = promised_files(publish)
    assert done.returncode != 0
    assert "names no package, or one file for two" in done.stderr


SAMPLES = ["InterGenOS.db", "InterGenOS.db.sig", "intergenos-release-key.asc",
           "moved-1.igos.tar.gz", "sources/moved-1-1.igos.src.tar.gz"]


@pytest.mark.parametrize("name", SAMPLES[:3])
def test_other_bytes_than_were_sent_stop_before_the_switch(tmp_path, signer, name):
    publish = Publish(tmp_path, signer)
    done = publish.run(MIRROR_SPOIL=CHANGED.format(name))
    assert_refused(done, publish, f"/current.new/{name} arrived with other bytes than were sent")


@pytest.mark.parametrize("name", SAMPLES[3:])
def test_an_archive_that_changes_on_the_way_to_a_client_stops_before_the_switch(
        tmp_path, signer, name):
    publish = Publish(tmp_path, signer)
    done = publish.run(fault=lambda target: "changed" if target.endswith("/" + name) else None)
    assert_refused(done, publish, f"/current.new/{name} arrived with other bytes than were sent")


@pytest.mark.parametrize("name", SAMPLES[:3])
def test_a_missing_file_stops_before_the_switch(tmp_path, signer, name):
    publish = Publish(tmp_path, signer)
    done = publish.run(MIRROR_SPOIL=f"rm -f {name}")
    assert_refused(done, publish, f"/current.new/{name} was answered with status 404, not 200")


def test_a_redirect_is_not_followed_even_to_the_right_bytes(tmp_path, signer):
    publish = Publish(tmp_path, signer)
    (tmp_path / ".curlrc").write_text("location\n")
    done = publish.run(fault=lambda target: "redirect")
    assert_refused(done, publish, "/current.new/InterGenOS.db was answered with status 302, not 200")


def test_a_request_without_an_answer_stops_before_the_switch(tmp_path, signer):
    publish = Publish(tmp_path, signer)
    done = publish.run(fault=lambda target: "silent" if ".tar.gz" in target else None,
                       PUBLISH_PUBLIC_WAIT="2")
    assert_refused(done, publish, "/current.new/moved-1.igos.tar.gz could not be fetched: curl: (28)")


def test_a_server_that_never_completes_the_connection_stops_before_the_switch(tmp_path, signer):
    publish = Publish(tmp_path, signer)
    with socket.create_server(("127.0.0.1", 0)) as mute:
        done = publish.run(PUBLISH_PUBLIC_URL="https://127.0.0.1:%d" % mute.getsockname()[1],
                           PUBLISH_PUBLIC_WAIT="2")
    assert_refused(done, publish, "/current.new/InterGenOS.db could not be fetched: curl: (28)")


def test_a_script_stopped_during_the_check_leaves_no_second_link(tmp_path, signer):
    publish = Publish(tmp_path, signer)
    with publish.mirror(lambda target: "silent") as mirror:
        run = subprocess.Popen(
            publish.command(), cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, env=publish.environment(mirror, PUBLISH_PUBLIC_WAIT="50"))
        try:
            limit = time.monotonic() + 40
            while not mirror.asked and run.poll() is None and time.monotonic() < limit:
                time.sleep(0.05)
            assert mirror.asked, "the check never asked"
            assert os.path.lexists(publish.remote / "current.new")
            run.terminate()
            assert run.wait(timeout=20) != 0
        finally:
            run.kill()
            run.wait()
    assert publish.live == publish.old
    assert not os.path.lexists(publish.remote / "current.new")


def test_a_link_taken_by_another_publish_is_neither_switched_nor_removed(tmp_path, signer):
    publish = Publish(tmp_path, signer)
    done = publish.run(MIRROR_BEFORE_SWITCH="ln -sfn _staging-of-another-run current.new")
    assert done.returncode == 1, said(done)
    assert "current.new no longer points at _staging-" in done.stderr
    assert publish.live == publish.old
    assert os.readlink(publish.remote / "current.new") == "_staging-of-another-run"


def test_the_printed_way_on_publishes_once_the_cause_is_cured(tmp_path, signer):
    publish = Publish(tmp_path, signer)
    done = publish.run(MIRROR_SPOIL="chmod 600 more-1.igos.tar.gz")
    assert_refused(done, publish, "closed to clients")
    assert f"start from {ROOT}." in done.stderr
    resume = way_on(done)
    assert resume == publish.command()[1:]
    signature = (publish.stage / "InterGenOS.db.sig").read_bytes()
    again = publish.run(resume)
    assert again.returncode == 0, said(again)
    assert publish.live != publish.old
    assert set(publish.answers().values()) == {200}
    assert (publish.live / "InterGenOS.db.sig").read_bytes() == signature
    # Clients do not have the changed package yet, though the mirror does.
    assert publish.asked[3][1].endswith("/moved-1.igos.tar.gz")


@pytest.mark.parametrize("skip_sign, record, added", [
    ("false", "", ["--skip-sign"]), ("true", "", []), ("false", "/record.json", [])])
def test_the_way_on_adds_what_the_script_accepts(skip_sign, record, added):
    """--skip-sign once, and never beside a corrective record: that pair is refused."""
    text = SCRIPT.read_text()
    functions = [text[text.index(name):text.index("\n}\n", text.index(name)) + 3]
                 for name in ("print_resume_command() {", "look_failed() {")]
    done = subprocess.run(
        ["bash", "-c", "ORIGINAL_ARGS=(--archive-dir 'a b')\n" + "".join(functions)
         + "look_failed planted"], capture_output=True, text=True,
        env={"PATH": "/usr/bin:/bin", "SCRIPT_PATH": "/publish", "SKIP_SIGN": skip_sign,
             "CORRECTIVE_RECORD": record})
    assert done.returncode == 1
    assert way_on(done) == ["/publish", "--archive-dir", "a b", *added]
    assert ("without a new signature" in done.stderr) == (not record)


@pytest.mark.parametrize("env, reason", [
    ({"PUBLISH_PUBLIC_URL": "http://mirror.invalid/x86_64"}, "must be an https address"),
    ({"PUBLISH_PUBLIC_WAIT": "0"}, "positive whole number of seconds"),
    ({"PUBLISH_PUBLIC_WAIT": "2s"}, "positive whole number of seconds"),
    ({"PATH": "bin"}, "curl is missing"),
], ids=["not-https", "no-wait", "not-a-number", "no-curl"])
def test_what_the_check_needs_is_known_before_anything_is_sent(tmp_path, signer, env, reason):
    publish = Publish(tmp_path, signer)
    if "PATH" in env:                       # a machine with everything but curl
        for program in ("readlink", "dirname"):
            (publish.bin / program).symlink_to(f"/usr/bin/{program}")
        env = {"PATH": str(publish.bin)}
    done = subprocess.run(publish.command(), cwd=ROOT, text=True, capture_output=True,
                          timeout=60, env=publish.environment(None) | env)
    assert done.returncode == 1, said(done)
    assert reason in done.stderr
    assert "[preflight]" not in done.stdout
