# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A machine fixed for a whole exchange, in place of the live one.

The read-only map's readers (intergen/readings, each named by a row of the
map's readers list) and the subject reader's names of the machine
(intergen.subject_kinds.read_subject_names) read a root this module builds in a
temporary directory, never the live /: a suite that reads the fans, the
battery, bluetooth or the wifi answers the same on every machine it runs on.
DESKTOP is what every machine here holds: a desktop's units and programs, an
account and a mount. The parts add a device; each part's absence is the machine
without it.
"""
from __future__ import annotations

import importlib
import json
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from intergen import subject_kinds

_MAP = Path(__file__).resolve().parents[1] / "data" / "readonly-state-map.json"
READERS = tuple(row["reader"] for row in json.loads(_MAP.read_text(encoding="utf-8"))["readers"])

DESKTOP = {
    "etc/passwd": "root:x:0:0:root:/root:/bin/bash\nperson:x:1000:1000::/home/person:/bin/bash\n",
    "proc/1/mounts": "/dev/sda2 / ext4 rw 0 0\n",
    "sys/class/hwmon": None, "sys/class/power_supply": None, "sys/class/rfkill": None,
    **{f"usr/lib/systemd/system/{unit}.service": "[Unit]\n"
       for unit in ("bluetooth", "cups", "NetworkManager", "upower", "sshd")},
    **{f"usr/bin/{program}": "#!/bin/sh\n"
       for program in ("bash", "sensors", "upower", "bluetoothctl", "nmcli", "lpstat")},
}
FAN = {"sys/class/hwmon/hwmon0/name": "nct6798\n", "sys/class/hwmon/hwmon0/fan1_input": "1180\n"}
BATTERY = {"sys/class/power_supply/BAT0/type": "Battery\n", "sys/class/power_supply/BAT0/present": "1\n",
           "sys/class/power_supply/BAT0/capacity": "76\n", "sys/class/power_supply/BAT0/status": "Charging\n"}
# A battery whose charge cannot be read: a directory stands where its capacity file is.
BATTERY_UNREADABLE = {"sys/class/power_supply/BAT0/type": "Battery\n",
                      "sys/class/power_supply/BAT0/present": "1\n",
                      "sys/class/power_supply/BAT0/capacity": None}
BLUETOOTH = {"sys/class/bluetooth/hci0": None, "sys/class/rfkill/rfkill0/type": "bluetooth\n",
             "sys/class/rfkill/rfkill0/soft": "0\n", "sys/class/rfkill/rfkill0/hard": "0\n",
             "sys/class/rfkill/rfkill0/name": "hci0\n"}
WIFI = {"sys/class/net/wlan0/operstate": "up\n", "sys/class/net/wlan0/wireless": None,
        "sys/class/rfkill/rfkill1/type": "wlan\n", "sys/class/rfkill/rfkill1/soft": "0\n",
        "sys/class/rfkill/rfkill1/hard": "0\n", "sys/class/rfkill/rfkill1/name": "phy0\n"}
NGINX = {"usr/sbin/nginx": "#!/bin/sh\n"}


class FixedMachine:
    """Within it, the map's readers and the machine's names read a root built
    from DESKTOP and ``parts``. With ``names=False`` the machine's names are
    left as they are read, for a suite whose rows the readers alone reach."""

    def __init__(self, *parts: dict, names: bool = True):
        self._files = dict(DESKTOP)
        for part in parts:
            self._files.update(part)
        self._names = names
        self.root: "Path | None" = None
        self._patches: list = []

    def __enter__(self) -> "FixedMachine":
        self.root = Path(tempfile.mkdtemp(prefix="fixed-machine-")).resolve()
        for rel, content in self._files.items():
            path = self.root / rel
            if content is None:
                path.mkdir(parents=True, exist_ok=True)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            if rel.startswith(("usr/bin/", "usr/sbin/")):
                path.chmod(0o755)
        root = self.root
        for name in READERS:
            module = importlib.import_module(f"intergen.readings.{name}")
            read = module.read
            self._patches.append(mock.patch.object(
                module, "read", lambda _root="/", _read=read: _read(root)))
        if self._names:
            names = subject_kinds.read_subject_names
            self._patches.append(mock.patch.object(
                subject_kinds, "read_subject_names", lambda _root="/": names(root)))
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *exc) -> None:
        for p in reversed(self._patches):
            p.stop()
        self._patches = []
        if self.root is not None:
            shutil.rmtree(self.root, ignore_errors=True)
