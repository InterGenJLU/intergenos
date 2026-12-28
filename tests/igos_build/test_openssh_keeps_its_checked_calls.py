# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""OpenSSH is built with the checked memory and string calls (_FORTIFY_SOURCE).

Upstream's configure asked for them by itself until October 2026. When it
stopped, sshd, ssh and scp lost them in a version move, and nothing said so: no
answer of configure changed and no test failed. The recipe asks for them now and
reads the finished programs before it packages them.
"""
import os
import subprocess
from pathlib import Path

import pytest

RECIPE = Path(__file__).resolve().parents[2] / "packages/core/openssh/build.sh"
PROGRAMS = ("usr/sbin/sshd", "usr/libexec/sshd-session", "usr/libexec/sshd-auth", "usr/bin/ssh")


def _run(tmp_path: Path, script: str, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", "-c", f'source "{RECIPE}"; {script}'], cwd=tmp_path, capture_output=True, text=True,
        env={"PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "HOME": str(tmp_path), **env})


def _stub(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/bash\n" + body)
    path.chmod(0o755)


@pytest.mark.parametrize("given, wanted", [
    ({}, "-D_FORTIFY_SOURCE=2"),
    ({"CPPFLAGS": "-DOTHER"}, "-DOTHER -D_FORTIFY_SOURCE=2"),
])
def test_configure_is_asked_for_checked_calls(tmp_path, given, wanted):
    _stub(tmp_path / "configure", 'printf "%s" "$CPPFLAGS" > flags\n')
    done = _run(tmp_path, "configure", **given)
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "flags").read_text() == wanted


@pytest.mark.parametrize("without", [None, *PROGRAMS])
def test_a_program_without_checked_calls_is_not_packaged(tmp_path, without):
    _stub(tmp_path / "bin/make", "exit 0\n")
    # What readelf says of a program: a checked call, or only a plain one.
    _stub(tmp_path / "bin/readelf",
          f'case "${{@: -1}}" in */{without or "none"}) echo "read@GLIBC_2.2.5";; *) echo "__read_chk@GLIBC_2.4";; esac\n')
    done = _run(tmp_path, 'refuse_programs_without_checked_calls "$PWD/root"')
    if without is None:
        assert done.returncode == 0, done.stderr
    else:
        assert done.returncode == 1
        assert f"FATAL: /{without} carries no checked calls" in done.stderr


def test_the_programs_are_read_right_after_they_are_laid_out(tmp_path):
    """The install step itself stops there, before anything else is done."""
    _stub(tmp_path / "bin/make", "exit 0\n")
    _stub(tmp_path / "bin/readelf", 'echo "read@GLIBC_2.2.5"\n')
    done = _run(tmp_path, "do_install", DESTDIR=str(tmp_path / "root"))
    assert done.returncode != 0
    assert "carries no checked calls" in done.stderr
