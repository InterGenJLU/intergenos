# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The memory of a graphics card is read from its driver, never from the main memory."""

import pytest

from intergen import graphics_memory
from intergen.tests.test_everyday_requests_reach_their_answer import machine  # noqa: F401

GIB = 2**30


def _card(root, name, vendor, total=None, used=None, busy=None):
    device = root / name / "device"
    device.mkdir(parents=True)
    (device / "vendor").write_text(vendor + "\n")
    for file, value in (("mem_info_vram_total", total), ("mem_info_vram_used", used), ("gpu_busy_percent", busy)):
        if value is not None:
            (device / file).write_text(f"{value}\n")


ASKED = ["how much vram do i have", "how much gpu memory do I have?", "how much video memory do i have", "how much graphics memory does this machine have",
         "how much memory does my graphics card have", "how much GPU memory is free", "how much VRAM is in use", "how much video memory is used",
         "is my gpu memory full", "what is my vram", "what's my vram usage right now", "how full is my vram", "can you check my gpu memory"]


@pytest.mark.parametrize("said", ASKED)
def test_one_card_is_told_with_what_is_used_and_free(tmp_path, said):
    _card(tmp_path, "card1", "0x1002", 16 * GIB, 4 * GIB, 7)
    (tmp_path / "card1-DP-1").mkdir()
    assert graphics_memory.answer(said, drm=tmp_path) == "The graphics card here has 16.0 GiB of memory, 4.0 GiB of it in use and 12.0 GiB free."


@pytest.mark.parametrize("said", ["what is my GPU load", "check GPU usage", "how busy is my gpu right now", "is my graphics card being used"])
def test_the_load_is_told(tmp_path, said):
    _card(tmp_path, "card0", "0x1002", 16 * GIB, 4 * GIB, 7)
    assert graphics_memory.answer(said, drm=tmp_path) == "The graphics card is 7 percent busy right now."


def test_every_card_is_named_and_what_a_driver_does_not_say_is_not_made_up(tmp_path):
    _card(tmp_path, "card0", "0x1002", 32 * GIB, 8 * GIB)
    _card(tmp_path, "card1", "0x1002", 2 * GIB)
    told = graphics_memory.answer("how much vram do i have", drm=tmp_path)
    assert told == ("There are 2 graphics devices here:\n- one with 32.0 GiB of memory, 8.0 GiB of it in use and 24.0 GiB free\n- one with 2.0 GiB of memory")
    assert graphics_memory.answer("what is my gpu load", drm=tmp_path) is None


def test_the_other_makers(tmp_path):
    _card(tmp_path / "a", "card0", "0x10de")
    told = graphics_memory.answer("how much vram do i have", drm=tmp_path / "a", nvidia_mb=lambda: 8192)
    assert told.startswith("The graphics card here has 8.0 GiB of memory.") and "`nvidia-smi`" in told
    assert graphics_memory.answer("how much vram do i have", drm=tmp_path / "a", nvidia_mb=lambda: None) is None
    _card(tmp_path / "b", "card0", "0x8086")
    assert "a part of the main memory" in graphics_memory.answer("how much vram do i have", drm=tmp_path / "b")
    assert graphics_memory.answer("how much vram do i have", drm=tmp_path / "none") is None


@pytest.mark.parametrize("said", [
    "how much memory do i have", "how much ram is free", "how much vram does the 9b need", "do i have enough vram for the big model",
    "how much gpu memory does firefox use", "what graphics card do i have", "is my graphics card supported", "what is vram", "how do i check my vram"])
def test_another_question_is_left_alone(tmp_path, said):
    _card(tmp_path, "card0", "0x1002", 16 * GIB, 4 * GIB, 7)
    assert graphics_memory.answer(said, drm=tmp_path) is None


@pytest.mark.parametrize("said", ["how much gpu memory do i have", "how much video memory do i have", "how much graphics memory does this machine have"])
def test_the_main_memory_is_no_answer_to_it(machine, monkeypatch, tmp_path, said):  # noqa: F811
    _card(tmp_path, "card0", "0x1002", 16 * GIB, 4 * GIB, 7)
    monkeypatch.setattr(graphics_memory, "DRM", tmp_path)
    machine._fresh("")
    result = machine.router.route(said)
    assert result.text.startswith("The graphics card here has 16.0 GiB"), (said, result.source, result.text[:200])


