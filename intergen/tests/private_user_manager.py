# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A systemd user manager of a test's own, for what only a real manager can show:
which processes of a service a stop reaches, what a time limit does, what a
service can and cannot write.

run() starts the installed systemd in namespaces of its own (user, mount, process,
network, control group), under a runtime directory made there, with units written
there and a bus that can start nothing. The person's manager, bus and display are
not reachable from inside: /run/user, /run/systemd, /run/dbus and /tmp are empty
directories of the run's own, and there is no network. When the program ends, every
process in there ends with it.

It needs a control group this process may divide (a service or scope started with
Delegate=yes); where there is none, or no namespace may be made, unavailable() says
so and a test that needs a manager is skipped with those words.
"""

from __future__ import annotations

import functools
import subprocess
import sys

_AS_ROOT_THERE = r"""
set -u
for d in /run/user /run/systemd /run/dbus /tmp; do mount -t tmpfs -o mode=755 tmpfs "$d" || exit 90; done
mkdir -p /run/systemd/system /run/systemd/mount-rootfs /run/systemd/incoming /run/systemd/propagate
mkdir -p /run/user/units && mkdir -m 700 /run/user/1000 /run/user/1000/home && chmod 1777 /tmp || exit 91
mount -t cgroup2 cgroup2 /sys/fs/cgroup || exit 92
cd /run/user/units
for u in basic sockets shutdown exit; do cp "/usr/lib/systemd/user/$u.target" . || exit 93; done
cp /usr/lib/systemd/user/systemd-exit.service . || exit 93
printf '[Unit]\nDescription=own\nWants=dbus.socket\n' > default.target
printf '[Unit]\nDescription=own bus\n[Socket]\nListenStream=%%t/bus\n' > dbus.socket
printf '[Unit]\nDescription=own bus\nRequires=dbus.socket\n[Service]\nExecStart=/usr/bin/dbus-daemon --config-file=/run/user/units/bus.conf --address=systemd: --nofork --nopidfile\n' > dbus.service
cat > bus.conf <<'CONF'
<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN" "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig><type>session</type><listen>systemd:</listen><auth>EXTERNAL</auth>
<policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>
CONF
cd /
exec unshare --user --map-user=1000 --map-group=1000 env -i PATH=/usr/sbin:/usr/bin LANG=C.UTF-8 \
  HOME=/run/user/1000/home XDG_RUNTIME_DIR=/run/user/1000 SYSTEMD_UNIT_PATH=/run/user/units \
  /bin/bash -c '
/usr/lib/systemd/systemd --user --log-target=null &
for i in $(seq 1 600); do [ -S "$XDG_RUNTIME_DIR/systemd/private" ] && break; sleep 0.05; done
timeout 20 systemctl --user is-system-running --wait > /dev/null || exit 94
"$@"; code=$?
timeout 10 systemctl --user exit > /dev/null 2>&1
exit $code' own-manager "$@"
"""


def run(argv: list[str], *, timeout: float) -> subprocess.CompletedProcess:
    """Run `argv` beside a manager of its own; its exit status and its output."""
    return subprocess.run(
        ["unshare", "--user", "--map-root-user", "--mount", "--pid", "--fork",
         "--mount-proc", "--net", "--cgroup", "--kill-child=SIGKILL",
         "/bin/bash", "-c", _AS_ROOT_THERE, "own-manager", *argv],
        capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)


@functools.lru_cache(maxsize=1)
def unavailable() -> str | None:
    """Why no manager of its own can be had here, or None: one is started, and a
    service of it is run."""
    try:
        done = run(["systemd-run", "--user", "--wait", "--pipe", "--quiet",
                    "-p", "ProtectSystem=strict", "--", "/usr/bin/echo", "served"], timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"no user manager of the test's own: {exc}"
    if done.returncode == 0 and done.stdout == "served\n":
        return None
    return (f"no user manager of the test's own (exit {done.returncode}: "
            f"{(done.stderr or done.stdout).strip()[-300:]})")


def python(program: str, *arguments: str, timeout: float) -> subprocess.CompletedProcess:
    return run([sys.executable, "-B", program, *arguments], timeout=timeout)
