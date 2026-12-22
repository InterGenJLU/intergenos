# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The text installer asks its questions on the console, and the service manager
writes its "Starting" and "Finished" lines to that same console.

The medium's start line set `rd.systemd.show_status=auto`, which the early image
reads and the running system does not, so the running system kept its default
and wrote two lines over the open question each time an hourly job ran: the
clock passing the hour is enough. The word that settles it is
`systemd.show_status=error`: a job that works writes nothing, and a unit that
fails still says so on the screen.
"""
from pathlib import Path

INIT = Path(__file__).resolve().parents[2] / "installer" / "init"


def words(mode):
    return (INIT / f"cmdline.{mode}.txt").read_text().split()


def test_the_running_system_writes_only_failures_over_the_text_installer():
    asked = [w for w in words("install-tui") if w.startswith("systemd.show_status")]
    assert asked == ["systemd.show_status=error"], (
        f"the text installer's start line asks for {asked or 'nothing'}; without "
        "systemd.show_status=error every hourly job writes over the open question"
    )


def test_the_start_line_is_still_the_text_installers_own():
    """The file read above is the one the medium's text entry is built from."""
    assert "igos.mode=install-tui" in words("install-tui")
