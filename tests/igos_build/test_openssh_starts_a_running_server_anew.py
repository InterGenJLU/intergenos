# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An upgrade of OpenSSH starts a running server anew.

The listening sshd starts sshd-session for every login, and the two understand
each other only when they come from one build. Without a restart the old
listener refused every new login after the upgrade: a lockout on a machine that
is reached over the network.
"""
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RECIPE = ROOT / "packages/core/openssh/build.sh"


def _finish(tmp_path: Path, state: str, settings_are_good: bool = True, restart: int = 0,
            root: "str | None" = None, answers: bool = True, stays: bool = True):
    """Run the package's own last step with stand-ins for every program it
    calls, and return its result with the calls it made, in their order."""
    log = tmp_path / "calls"
    script = f"""
        source "{RECIPE}"
        install() {{ echo "install $*" >> "{log}"; }}
        systemctl() {{
            echo "systemctl $*" >> "{log}"
            case "$1" in
            show) printf '%s' "{state}"; return {0 if answers else 1};;
            is-active) return {0 if stays else 3};;
            *) return {restart};;
            esac
        }}
        sleep() {{ :; }}
        /usr/sbin/sshd() {{ echo "sshd $*" >> "{log}"; {"" if settings_are_good else 'echo "line 7: Bad configuration option"; return 1;'} }}
        post_install
    """
    done = subprocess.run(["bash", "-c", script], cwd=tmp_path, capture_output=True, text=True,
                          env={"PATH": os.environ["PATH"], "HOME": str(tmp_path),
                               **({} if root is None else {"PKM_PACKAGE_ROOT": root})})
    return done, log.read_text().splitlines() if log.exists() else []


@pytest.mark.parametrize("root", [None, "/"])
def test_a_running_server_is_checked_and_then_started_anew(tmp_path, root):
    done, calls = _finish(tmp_path, "active\n", root=root)
    assert done.returncode == 0, done.stderr
    assert calls[0].endswith(" /var/lib/sshd")
    assert calls[2:] == ["sshd -t", "systemctl try-restart sshd.service",
                         "systemctl is-active --quiet sshd.service"]


@pytest.mark.parametrize("root", ["/mnt/target", "/mnt/target/"])
def test_installing_another_system_leaves_this_machine_alone(tmp_path, root):
    """The installer, and pkm with a root, run this step on the machine they run
    on. Its server runs, and it is not the one that was just replaced."""
    done, calls = _finish(tmp_path, "active\n", root=root)
    assert done.returncode == 0, done.stderr
    assert len(calls) == 1 and calls[0].endswith(" /mnt/target/var/lib/sshd")


@pytest.mark.parametrize("state", ["inactive\n", "failed\n", ""])
def test_a_server_that_does_not_run_is_left_alone(tmp_path, state):
    """The empty answer is the one systemctl gives inside a chroot, which is
    where an installation runs this step, before the machine has host keys."""
    done, calls = _finish(tmp_path, state, settings_are_good=False)
    assert done.returncode == 0, done.stderr
    assert len(calls) == 2 and calls[1].startswith("systemctl show")


def test_settings_the_new_release_does_not_take_leave_the_old_server_running(tmp_path):
    done, calls = _finish(tmp_path, "active\n", settings_are_good=False)
    assert done.returncode != 0
    assert not any("restart" in call for call in calls)
    # pkm shows the first 200 characters: the command has to be among them.
    assert "sudo systemctl restart sshd" in done.stderr[:200]
    assert "refuses new SSH logins" in done.stderr[:200]
    assert "line 7: Bad configuration option" in done.stderr


@pytest.mark.parametrize("restart", [1, 2])
def test_a_restart_that_fails_is_a_failure(tmp_path, restart):
    """2 is pkm's word for "warn and go on"; systemctl means something else."""
    done, _calls = _finish(tmp_path, "active\n", restart=restart)
    assert done.returncode == 1
    assert "systemctl status sshd" in done.stderr[:200]


def test_a_server_that_ends_right_after_its_start_is_a_failure(tmp_path):
    done, _calls = _finish(tmp_path, "active\n", stays=False)
    assert done.returncode == 1
    assert "systemctl status sshd" in done.stderr[:200]


def test_a_service_manager_that_does_not_answer_is_said_and_stops_nothing(tmp_path):
    done, calls = _finish(tmp_path, "", answers=False)
    assert done.returncode == 2
    assert "sudo systemctl restart sshd" in done.stderr[:200]
    assert not any("restart" in call for call in calls)


def test_open_sessions_survive_the_restart():
    unit = (ROOT / "config/systemd/sshd.service").read_text(encoding="utf-8")
    assert "\nKillMode=process\n" in unit
