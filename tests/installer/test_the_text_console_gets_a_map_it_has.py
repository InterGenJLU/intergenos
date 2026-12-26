# SPDX-License-Identifier: GPL-3.0-or-later
"""The installer offers the desktop's layout names, and the text console keeps
its maps under names of its own. A name the console does not know ends its setup
with an error at every start and leaves the keys on US English: "gb" did, and so
did 72 more of the 99 layouts offered."""

import shutil
import subprocess
from pathlib import Path

import pytest

from installer.backend import config
from installer.frontend.gui import locale_data

HOST_MAPS = Path("/usr/share/keymaps")


@pytest.fixture
def target(tmp_path):
    (tmp_path / "etc").mkdir()
    (tmp_path / "usr/share").mkdir(parents=True)
    return tmp_path


def written(target, layout):
    config.generate_vconsole(target, layout)
    lines = (target / "etc/vconsole.conf").read_text(encoding="utf-8").splitlines()
    [name] = [line.partition("=")[2] for line in lines if line.startswith("KEYMAP=")]
    return name


def give(target, *names):
    folder = target / "usr/share/keymaps/i386/qwerty"
    folder.mkdir(parents=True)
    for name in names:
        (folder / f"{name}.map.gz").touch()


def test_english_uk_is_written_by_the_console_s_own_name(target):
    give(target, "us", "uk")
    assert written(target, "gb") == "uk"


def test_a_layout_the_console_has_under_the_same_name_keeps_it(target):
    give(target, "us", "it")
    assert written(target, "it") == "it"


def test_a_layout_with_no_console_map_types_us_english_and_that_is_said(target, caplog):
    give(target, "us", "uk")
    assert written(target, "jp") == "us"
    assert "'jp'" in caplog.text and "US English" in caplog.text


def test_a_known_pair_whose_map_is_not_on_the_target_is_not_written(target, caplog):
    give(target, "us")
    assert written(target, "gb") == "us"
    assert "'uk'" in caplog.text


def test_us_english_is_written_without_a_word(target, caplog):
    give(target, "us")
    assert written(target, "us") == "us"
    assert not caplog.text


@pytest.mark.skipif(not HOST_MAPS.is_dir() or not shutil.which("loadkeys"),
                    reason="this machine has no text console maps")
def test_the_console_s_own_program_reads_the_map_of_every_layout_offered(target):
    (target / "usr/share/keymaps").symlink_to(HOST_MAPS)
    layouts = [code for code, _ in locale_data.list_keyboard_layouts()]
    assert len(layouts) > 50, "the list of layouts was not read"
    names = {layout: written(target, layout) for layout in layouts}
    refused = {}
    for name in sorted(set(names.values())):
        ran = subprocess.run(["loadkeys", "--bkeymap", "--unicode", name],
                             capture_output=True, timeout=30, check=False)
        if ran.returncode or not ran.stdout.startswith(b"bkeymap"):
            refused[name] = ran.stderr.decode(errors="replace")[-200:]
    assert not refused
    # Every pair of the table that the list offers is one the console has.
    assert not [layout for layout, name in config._CONSOLE_MAPS.items()
                if layout in names and names[layout] != name]
