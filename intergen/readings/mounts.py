# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the mounted filesystems in a process's mount table without probing targets."""
import os
from pathlib import Path
import re


def _unescape(value):
    def replace(match):
        token = match[0][1:]
        if len(token) != 3 or any(byte not in b"01234567" for byte in token):
            raise ValueError("unrecognized mount-table escape")
        number = int(token, 8)
        if number > 255:
            raise ValueError("mount-table escape is not a byte")
        return bytes((number,))

    return os.fsdecode(re.sub(rb"\\(?:[0-7]{3}|.|$)", replace, os.fsencode(value)))

def read(root: str | Path = "/") -> dict:
    """Return source-labelled table records, named absence or explicit failures."""
    root = Path(root).resolve()
    source = "proc/self/mounts"
    readings, errors = [], []
    try:
        path = (root / source).resolve()
        if not path.is_relative_to(root):
            raise ValueError("path is outside the supplied root")
        data = os.fsdecode(path.read_bytes())
    except FileNotFoundError:
        data = ""
    except (OSError, ValueError) as error:
        return {"status": "unavailable", "readings": [],
                "errors": [{"path": source, "error": str(error)}]}
    for number, line in enumerate(data.split("\n"), 1):
        if not line:
            continue
        try:
            fields = line.split(" ")
            if len(fields) != 6 or not all(fields):
                raise ValueError("expected six mount-table fields")
            device, target, filesystem = map(_unescape, fields[:3])
            if not target.startswith("/") or not all(field.isdecimal() for field in fields[4:]):
                raise ValueError("invalid mount target or numeric field")
            options = [_unescape(option) for option in fields[3].split(",")]
            if ("ro" in options) == ("rw" in options) or not all(options):
                raise ValueError("missing or conflicting mount access mode")
            readings.append({"path": source, "label": "Mounted filesystem visible to this process",
                             "device": device, "mount_point": target,
                             "filesystem": filesystem, "options": options,
                             "read_only": "ro" in options})
        except ValueError as error:
            errors.append({"path": source, "line": number, "error": str(error)})
    present = bool(readings)
    if not present and not errors:
        readings.append({"path": source, "label": "Mounts visible to this process", "status": "not present"})
    status = "unavailable" if errors else "ok" if present else "not present"
    return {"status": status, "readings": readings, "errors": errors}


def root_luks(root: Path) -> bool | None:
    """Whether LUKS backs the root mount, if the kernel identifies its device.

    /proc/self/mounts is the target of /proc/mounts. A mapping elsewhere
    says nothing about this mount. A volume with mixed backing is unknown.
    """
    root = root.resolve()
    block = root / "sys/block"

    def inside(path: Path) -> Path:
        path = path.resolve(strict=True)
        if not path.is_relative_to(root):
            raise ValueError("path outside root")
        return path

    def mapped(name: str, seen: frozenset[str]) -> bool | None:
        if name in seen or not re.fullmatch(r"dm-\d+", name) or len(seen) >= 16:
            return None
        uuid = inside(block / name / "dm/uuid").read_text(encoding="ascii").strip()
        if re.fullmatch(r"CRYPT-LUKS[12]-.+", uuid):
            return True
        if uuid.startswith("LVM-"):
            devices = list(inside(block / name / "slaves").iterdir())
            if devices and all(mapped(d.name, seen | {name}) for d in devices):
                return True
        return None

    try:
        table = read(root)
        if table["status"] != "ok":
            return None
        mount, = (m for m in table["readings"] if m["mount_point"] == "/")
        if mount["filesystem"] not in ("ext2", "ext3", "ext4", "xfs", "f2fs"):
            return None
        device = mount["device"]
        if device.startswith("/dev/mapper/"):
            alias = device.removeprefix("/dev/mapper/")
            if not alias or "/" in alias:
                return None
            name, = (d.name for d in inside(block).iterdir() if re.fullmatch(r"dm-\d+", d.name)
                     and inside(d / "dm/name").read_text(encoding="utf-8").strip() == alias)
            return mapped(name, frozenset())
        if not device.startswith("/dev/"):
            return None
        name = device.removeprefix("/dev/")
        if re.fullmatch(r"dm-\d+", name):
            return mapped(name, frozenset())
        # Only an identified ordinary disk or partition can give a negative.
        part = re.fullmatch(r"(?:(sd[a-z]+)|(nvme\d+n\d+|mmcblk\d+)p)([1-9]\d*)", name)
        if part:
            number = inside(block / (part[1] or part[2]) / name / "partition")
            if number.read_text(encoding="ascii").strip() == part[3]:
                return False
        elif re.fullmatch(r"sd[a-z]+|nvme\d+n\d+|mmcblk\d+", name):
            if inside(block / name / "device").is_dir():
                return False
    except (OSError, ValueError, RuntimeError):
        return None
    return None
