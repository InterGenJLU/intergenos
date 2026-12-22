# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The installer hands the boot-image signer the passphrase, and the signer takes it.

The signer reads the key's passphrase from standard input only while it has no
terminal; with one, it ignores what it was handed and asks there. The graphical
installer's service has no terminal. The text installer's service has one, the
screen a person looks at, so an installation from it stopped at a bare
"Enter PEM pass phrase:" for the boot loader and again for the kernel image,
and waited there for ever. Seen on 2026-12-22 on an installation of R001.4.

These cases run the installer's own calls in a process whose controlling
terminal is a real one (a pty), as the text installer's service has it. Only
`chroot`, which needs root, is replaced: by a program that runs the command
where it is.
"""
import fcntl
import os
import pty
import select
import shutil
import signal
import subprocess
import sys
import termios
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PASSPHRASE = "owner-passphrase-1"
IMAGES = sorted(Path("/usr/lib/systemd/boot/efi").glob("linux*.efi.stub"))
MISSING = [t for t in ("sbsign", "sbverify", "openssl") if not shutil.which(t)] + ([] if IMAGES else ["an EFI program to sign"])


def at_a_terminal(tmp_path, code, seconds):
    """Run Python code with a fresh pty as its controlling terminal.

    Returns (status, what stood on the terminal); the status is None when the
    code asked for a passphrase there, or was still going after the given time,
    and was ended."""
    stand_in = tmp_path / "bin" / "chroot"
    stand_in.parent.mkdir()
    stand_in.write_text('#!/bin/sh\nshift\nexec "$@"\n')
    stand_in.chmod(0o755)
    env = {**os.environ, "PATH": f"{stand_in.parent}:{os.environ['PATH']}", "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"}
    master, slave = pty.openpty()
    pid = os.fork()
    if pid == 0:  # pragma: no cover - child
        os.setsid()
        fcntl.ioctl(slave, termios.TIOCSCTTY, 0)
        for fd in (0, 1, 2):
            os.dup2(slave, fd)
        os.close(master)
        os.execve(sys.executable, [sys.executable, "-c", code], env)
    os.close(slave)
    seen, status, end = b"", None, time.monotonic() + seconds
    while True:
        done, how = os.waitpid(pid, os.WNOHANG) if status is None else (0, 0)
        if done:
            status = os.waitstatus_to_exitcode(how)
        if select.select([master], [], [], 0.1)[0]:
            try:
                seen += os.read(master, 65536)
                if b"pass phrase" not in seen:
                    continue
            except OSError:
                pass
        if status is not None:
            break
        if b"pass phrase" in seen or time.monotonic() > end:
            os.killpg(pid, signal.SIGKILL)
            os.waitpid(pid, 0)
            break
    os.close(master)
    return status, seen.decode("utf-8", "replace")


def test_a_command_that_is_handed_its_answer_has_no_terminal_to_ask_instead(tmp_path):
    status, screen = at_a_terminal(tmp_path, (
        "from installer.backend.hooks import run_chroot_stdin\n"
        "open('/dev/tty').close()\n"
        "print('this process has a terminal')\n"
        "rc, out, _ = run_chroot_stdin('/', 'if : < /dev/tty; then echo it asks the terminal; else cat; fi', 'what it was handed\\n')\n"
        "print('the command:', rc, out.strip())\n"), 20)
    assert status == 0, screen
    assert "this process has a terminal" in screen
    assert "the command: 0 what it was handed" in screen


@pytest.mark.skipif(bool(MISSING), reason=f"not on this machine: {', '.join(MISSING)}")
def test_the_signer_signs_with_the_passphrase_it_was_handed(tmp_path):
    key, cert, signed = (tmp_path / n for n in ("mok.key", "mok.crt", "signed.efi"))
    subprocess.run(["openssl", "req", "-new", "-x509", "-newkey", "rsa:2048", "-subj", "/CN=test owner/", "-days", "2",
                    "-passout", f"pass:{PASSPHRASE}", "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)
    assert "ENCRYPTED" in key.read_text()
    status, screen = at_a_terminal(tmp_path, (
        "from installer.backend.mok import sign_efi_binary\n"
        f"print('signed', sign_efi_binary('/', {str(IMAGES[0])!r}, {str(key)!r}, {str(cert)!r}, {str(signed)!r}, passphrase={PASSPHRASE!r}))\n"), 20)
    assert "pass phrase" not in screen, f"the signer asks on the screen: {screen!r}"
    assert status == 0, screen
    subprocess.run(["sbverify", "--cert", str(cert), str(signed)], check=True, capture_output=True)
