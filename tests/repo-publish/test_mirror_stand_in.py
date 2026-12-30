# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The stand-in mirror refuses and serves by the real mirror's four rules."""

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "mirror_stand_in", Path(__file__).with_name("mirror_stand_in.py"))
mirror_stand_in = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(mirror_stand_in)


@pytest.fixture
def site(tmp_path):
    """A site as the publisher leaves it: a live set, a new one, two links."""
    root = tmp_path / "site"
    for name in ("live", "new"):
        folder = root / "x86_64" / name / "sources"
        folder.mkdir(parents=True)
        (folder.parent / "list").write_bytes(name.encode())
        (folder / "source").write_bytes(b"source of " + name.encode())
    (root / "x86_64" / "current").symlink_to("live")
    (root / "x86_64" / "current.new").symlink_to("new")
    for path in (root, *root.rglob("*")):
        if not path.is_symlink():
            path.chmod(0o755 if path.is_dir() else 0o644)
    root.chmod(0o750)                       # the server's group enters the root
    return root


def ask(root, target, **kwargs):
    return mirror_stand_in.decide(root, target, **kwargs)[0]


def test_an_open_set_is_served_under_both_links(site):
    assert ask(site, "/x86_64/current/list") == 200
    assert ask(site, "/x86_64/current.new/list") == 200
    assert ask(site, "/x86_64/current.new/sources/source") == 200


@pytest.mark.parametrize("closed, mode, target", [
    ("x86_64/new/list", 0o600, "/x86_64/current.new/list"),
    ("x86_64/new/list", 0o640, "/x86_64/current.new/list"),
    ("x86_64/new", 0o700, "/x86_64/current.new/list"),
    ("x86_64/new", 0o750, "/x86_64/new/list"),
    ("x86_64/new/sources", 0o700, "/x86_64/current.new/sources/source"),
    ("x86_64", 0o700, "/x86_64/current.new/list"),
])
def test_a_closed_file_or_folder_is_refused(site, closed, mode, target):
    assert ask(site, target) == 200
    (site / closed).chmod(mode)
    assert ask(site, target) == 403


def test_a_name_inside_a_closed_folder_is_refused_even_when_missing(site):
    assert ask(site, "/x86_64/new/absent") == 404
    (site / "x86_64/new").chmod(0o700)
    assert ask(site, "/x86_64/new/absent") == 403


def test_links_follow_the_owner_rule(site):
    link = os.lstat(site / "x86_64/current.new").st_ino

    def other_owner(state):
        return 99 if state.st_ino == link else state.st_uid

    assert ask(site, "/x86_64/current.new/list", owner=other_owner) == 403
    assert ask(site, "/x86_64/current/list", owner=other_owner) == 200


def test_links_to_nothing_and_out_of_the_site_are_refused(site, tmp_path):
    (tmp_path / "outside").write_bytes(b"x")
    (site / "nothing").symlink_to("absent")
    (site / "outside").symlink_to(tmp_path / "outside")
    assert ask(site, "/nothing") == 403
    assert ask(site, "/outside") == 403


def test_what_it_does_not_copy_is_never_a_success(site):
    assert ask(site, "/x86_64/") == 501
    assert ask(site, "/x86_64/../x86_64/current/list") == 400
    assert ask(site, "/x86_64/%2e%2e/x86_64/current/list") == 400


def test_curl_reads_it_over_https_with_its_certificate(site, tmp_path):
    with mirror_stand_in.MirrorStandIn(site, tmp_path) as mirror:
        def curl(target, **env):
            return subprocess.run(
                ["curl", "-sS", "-o", "-", "-w", " %{http_code}", mirror.url + target],
                env=os.environ | env, capture_output=True, text=True)

        trusted = {"CURL_CA_BUNDLE": str(mirror.certificate)}
        assert curl("/x86_64/current.new/list", **trusted).stdout == "new 200"
        (site / "x86_64/new/list").chmod(0o600)
        assert curl("/x86_64/current.new/list", **trusted).stdout == " 403"
        assert curl("/x86_64/current/list").returncode == 60   # not trusted
        assert mirror.asked == [("GET", "/x86_64/current.new/list", 200),
                                ("GET", "/x86_64/current.new/list", 403)]
