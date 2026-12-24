# SPDX-License-Identifier: GPL-3.0-or-later
"""Read what is connected to this machine from sysfs, without privilege."""

from pathlib import Path
import re


def read(root: str | Path = "/") -> dict:
    """Report monitors, USB devices, drives, cameras, sound cards, a dock and
    the input devices that speak over Bluetooth, each a row with its ``kind``.

    A class the kernel does not list holds nothing. A place that is there and
    cannot be read is an error, never an absence. No device file is opened and
    no program is run, so a wired headphone plug and a paired device that is
    not connected are outside this reading.
    """
    root = Path(root).resolve()
    readings, errors = [], []

    def checked(path):
        if not path.resolve().is_relative_to(root):
            raise ValueError("path is outside the supplied root")
        return path

    def text(path, fallback=""):
        try:
            return checked(path).read_text(encoding="utf-8", errors="replace").strip()
        except FileNotFoundError:
            return fallback

    def entries(relative):
        try:
            return sorted(checked(root / relative).iterdir())
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as error:
            errors.append({"path": relative, "error": str(error)})
            return []

    def each(relative, row):
        for path in entries(relative):
            try:
                found = row(path)
            except (OSError, ValueError) as error:
                errors.append({"path": path.relative_to(root).as_posix(),
                               "error": str(error)})
                continue
            if found:
                readings.append(found)

    def monitor(path):
        name = re.fullmatch(r"card[0-9]+-(.+)", path.name)
        if (name is None or name.group(1).startswith("Writeback")
                or text(path / "status") != "connected"):
            return None
        return {"kind": "monitor", "name": name.group(1),
                "built_in": name.group(1).startswith(("eDP", "LVDS", "DSI"))}

    def usb(path):
        if not re.fullmatch(r"[0-9]+-[0-9.]+", path.name):
            return None
        if text(path / "bDeviceClass") == "09":  # a hub is no device of the person's
            return None
        product, maker = text(path / "product"), text(path / "manufacturer")
        if maker and not product.lower().startswith(maker.lower()):
            product = f"{maker} {product}".strip()
        return {"kind": "usb",
                "name": product or f"a device that gives no name ({text(path / 'idVendor')}:"
                                   f"{text(path / 'idProduct')})",
                "interfaces": sorted({text(one / "bInterfaceClass")
                                      for one in checked(path).glob("*:*")} - {""})}

    def drive(path):
        if re.match(r"(?:loop|ram|zram|dm-|md|sr|fd|nbd)", path.name):
            return None
        if re.search(r"boot[0-9]|rpmb", path.name):
            return None
        size = int(text(path / "size", "0")) * 512
        return {"kind": "drive", "name": path.name, "size_bytes": size,
                "model": text(path / "device/model") or text(path / "device/name"),
                "by_usb": "/usb" in checked(path).resolve().as_posix(),
                "removable": text(path / "removable") == "1",
                "card": text(path / "device/type") == "SD"}

    def camera(path):
        # One camera gives several entries; index 0 is the one that films.
        if text(path / "index", "0") != "0":
            return None
        return {"kind": "camera",
                "name": text(path / "name").split(":")[0] or path.name}

    def sound(path):
        if not re.fullmatch(r"card[0-9]+", path.name):
            return None
        named = re.search(rf"^\s*{path.name[4:]} \[.*?\]: .*? - (.+)$",
                          text(root / "proc/asound/cards"), re.MULTILINE)
        return {"kind": "sound card",
                "name": named.group(1) if named else text(path / "id") or path.name}

    def over_bluetooth(path):
        if not path.name.startswith("input") or text(path / "id/bustype") != "0005":
            return None
        return {"kind": "bluetooth device", "name": text(path / "name") or path.name}

    def dock(path):
        if not path.name.startswith("dock.") or text(path / "type") != "dock_station":
            return None
        return {"kind": "dock", "name": path.name, "docked": text(path / "docked") == "1"}

    each("sys/class/drm", monitor)
    each("sys/bus/usb/devices", usb)
    each("sys/block", drive)
    each("sys/class/video4linux", camera)
    each("sys/class/sound", sound)
    each("sys/class/input", over_bluetooth)
    each("sys/devices/platform", dock)
    status = "unavailable" if errors else "ok" if readings else "not present"
    return {"status": status, "readings": readings, "errors": errors}
