# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the plugged-in USB devices from the kernel's own list under /sys/bus/usb/devices.

lsusb cannot answer where the assistant runs a command: libusb opens a netlink socket
before it lists anything, the tool boundary allows none (RestrictAddressFamilies, as for
the commands safety.py names in _NETLINK_COMMANDS), and it ends with "unable to initialize
libusb: -99". The kernel's files hold the same devices and need no socket.
"""

from pathlib import Path
import re

_ID_RE = re.compile(r"[0-9a-f]{4}")
#: A device names itself: only plain words of its text are shown, and at most this many.
_NOT_PLAIN_RE = re.compile(r"[^A-Za-z0-9 .,+()/&-]+")
_NAME_LENGTH = 60
_HUB_CLASS = "09"
_IDS = "usr/share/hwdata/usb.ids"


def _word(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _plain(text: str) -> str:
    return " ".join(_NOT_PLAIN_RE.sub(" ", text).split())[:_NAME_LENGTH].strip()


def _names(root: Path, wanted: set) -> dict:
    """The names the machine's own table of USB ids gives the (vendor, product) pairs."""
    names, vendor, vendor_name = {}, "", ""
    try:
        with open(root / _IDS, encoding="utf-8", errors="replace") as table:
            for line in table:
                if line.startswith("C "):
                    break  # the device classes follow the vendors
                if line[:1] not in ("\t", "#", "\n"):
                    vendor, _, vendor_name = line.strip().partition("  ")
                elif line[:1] == "\t" and line[1:2] != "\t":
                    product, _, name = line.strip().partition("  ")
                    if (vendor, product) in wanted:
                        names[vendor, product] = f"{vendor_name} {name}"
    except OSError:
        return {}
    return names


def read(root: str | Path = "/") -> "dict | None":
    """{"devices": [name, ...], "hubs": count} for what is plugged in, the machine's own
    root hubs left out; None when the kernel's list cannot be read."""
    root = Path(root)
    try:
        entries = sorted((root / "sys/bus/usb/devices").iterdir())
    except OSError:
        return None
    found, hubs = [], 0
    for entry in entries:
        ids = (_word(entry / "idVendor"), _word(entry / "idProduct"))
        if entry.name.startswith("usb") or not all(_ID_RE.fullmatch(part) for part in ids):
            continue  # a root hub, or an interface of a device
        if _word(entry / "bDeviceClass") == _HUB_CLASS:
            hubs += 1
            continue
        found.append((ids, _plain(f"{_word(entry / 'manufacturer')} {_word(entry / 'product')}")))
    table = _names(root, {ids for ids, _ in found})
    return {"devices": [_plain(table.get(ids, "")) or own or "an unnamed device (" + ":".join(ids) + ")"
                        for ids, own in found],
            "hubs": hubs}


def told(root: str | Path = "/") -> str:
    """The reading as a person reads it; "" when there is none."""
    reading = read(root)
    if reading is None:
        return ""
    devices, hubs = reading["devices"], reading["hubs"]
    beside = f" and {hubs} USB hub{'' if hubs == 1 else 's'}" if hubs else ""
    if not devices:
        return f"No USB device is plugged into this machine{beside and ', only' + beside[4:]}."
    count = f"{len(devices)} USB device{' is' if len(devices) == 1 else 's are'}"
    if hubs:
        count = f"{len(devices)} USB device{'' if len(devices) == 1 else 's'}{beside} are"
    return f"{count} plugged into this machine:\n\n" + "\n".join(f"- {name}" for name in devices)
