"""Exercise the whole question and the local evidence behind each answer."""

import pytest

from intergen.class_routes import disks


def _root(tmp_path, monkeypatch, device, fs="ext4"):
    monkeypatch.setattr(disks, "_ROOT", tmp_path, raising=False)
    (tmp_path / "proc/self").mkdir(parents=True)
    (tmp_path / "proc/self/mounts").write_text(f"{device} / {fs} rw 0 0\n")
    (tmp_path / "proc/mounts").symlink_to("self/mounts")
    block = tmp_path / "sys/block"
    block.mkdir(parents=True)
    return block


def _mapping(block, number, name, uuid):
    place = block / f"dm-{number}/dm"
    place.mkdir(parents=True)
    (place / "name").write_text(name + "\n")
    (place / "uuid").write_text(uuid + "\n")


@pytest.mark.parametrize("question", (
    "is my disk encrypted", "is my laptop encrypted", "is this computer encrypted", "is the root filesystem encrypted",
    "is my hard drive encrypted", "is disk encryption on", "do i have disk encryption",
))
@pytest.mark.parametrize("device", ("/dev/dm-1", "/dev/mapper/system"))
def test_only_the_root_mapping_answers(tmp_path, monkeypatch, question, device):
    block = _root(tmp_path, monkeypatch, device)
    _mapping(block, 0, "other", "LVM-other")
    _mapping(block, 1, "system", "CRYPT-LUKS2-example")
    answer = disks.encryption(question)
    assert "LUKS" in answer and "root" in answer and "other" in answer


@pytest.mark.parametrize("device", ("sda2", "nvme0n1p2", "mmcblk0p1"))
def test_unmapped_partition_is_distinct_from_another_encrypted_volume(tmp_path, monkeypatch, device):
    block = _root(tmp_path, monkeypatch, "/dev/" + device)
    _mapping(block, 0, "other", "CRYPT-LUKS1-other")
    parent = {"sda2": "sda", "nvme0n1p2": "nvme0n1", "mmcblk0p1": "mmcblk0"}[device]
    partition = block / parent / device
    partition.mkdir(parents=True)
    (partition / "partition").write_text(device[-1])
    assert "no LUKS" in disks.encryption("is my disk encrypted")


@pytest.mark.parametrize("device", ("overlay", "/dev/root", "/dev/mapper/missing",
                                    "/dev/dm-0", "/dev/loop0", "/dev/sda1"))
def test_ambiguous_or_unreadable_is_not_plaintext(tmp_path, monkeypatch, device):
    block = _root(tmp_path, monkeypatch, device)
    _mapping(block, 0, "unknown", "LVM-other")
    answer = disks.encryption("is my disk encrypted")
    assert "couldn't" in answer and "lsblk" in answer


def test_stacked_volume_requires_evidence_on_every_path(tmp_path, monkeypatch):
    block = _root(tmp_path, monkeypatch, "/dev/mapper/system")
    _mapping(block, 1, "system", "LVM-system")
    _mapping(block, 0, "files", "CRYPT-LUKS2-files")
    slaves = block / "dm-1/slaves"
    slaves.mkdir()
    (slaves / "dm-0").symlink_to(block / "dm-0")
    assert "uses LUKS" in disks.encryption("is my disk encrypted")
    (slaves / "sda3").mkdir()
    assert "couldn't" in disks.encryption("is my disk encrypted")


@pytest.mark.parametrize("question", (
    "how do i encrypt my disk", "is my usb disk encrypted", "are my files encrypted",
    "is my disk encrypted on my other pc", "is my disk encrypted and is secure boot on",
))
def test_disk_reading_is_limited_to_the_system_root(question):
    assert disks.encryption(question) is None
