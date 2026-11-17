# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The system manager on the suite's own system bus: a stand-in for systemd.

THE DEFECT THIS CLOSES. Measured 2026-11-17 by a logging pass-through of the
system bus, case by case: 57 cases ask the system bus questions, through
systemctl (the service tool's LoadState read of sshd and cups and its
is-active of NetworkManager, list-units, the welcomer's is-enabled, pkm's
NeedDaemonReload) and nmcli, every one a read, and on a desktop the machine's
own manager answered them. The floor (private_session_bus.py) now hands the run
a system bus of its own, which can activate nothing; this program answers on
it as org.freedesktop.systemd1, for the units of the table below, the way
systemd answers: a unit it does not know reads as not-found and inactive, a
template name is refused, a unit file it does not know is "No such file or
directory". Every argument and every answer is checked against the interface
descriptions the installed systemd ships (/usr/share/dbus-1/interfaces), so a
call whose arguments the real manager would refuse is refused here too.

READS ONLY. A method that would change the machine's state (start, stop,
enable and the rest) is refused by name: nothing a case asks of the stand-in
can be mistaken for a change made. NetworkManager is not stood in for:
measured, the nmcli cases pass with nobody owning its name, as on a machine
without it.

Run as: python3 -I system_manager_double.py ADDRESS
It prints "READY <its unique name>" once it owns org.freedesktop.systemd1 on
the bus at ADDRESS, answers until that bus closes or it is terminated, and
writes nothing else but a refusal's reason to standard error.
"""

from __future__ import annotations

import fnmatch
from pathlib import Path
import re
import sys

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

NAME = "org.freedesktop.systemd1"
MANAGER_PATH = "/org/freedesktop/systemd1"
UNIT_PREFIX = "/org/freedesktop/systemd1/unit"
MANAGER = "org.freedesktop.systemd1.Manager"
UNIT = "org.freedesktop.systemd1.Unit"
PROPERTIES = "org.freedesktop.DBus.Properties"
INTERFACE_DIR = Path("/usr/share/dbus-1/interfaces")
_TIMEOUT_MS = 10000

# The machine the stand-in describes: the units the suite's cases ask about,
# in the states this machine's own manager gave them when measured.
# name: (Description, LoadState, ActiveState, SubState, UnitFileState)
UNITS = {
    "sshd.service": ("OpenSSH Daemon", "loaded", "active", "running", "enabled"),
    "cups.service": ("CUPS Scheduler", "loaded", "active", "running", "enabled"),
    "cups.socket": ("CUPS Scheduler", "loaded", "active", "listening", "enabled"),
    "avahi-daemon.service": ("Avahi mDNS/DNS-SD Stack", "loaded", "active", "running", "enabled"),
    "NetworkManager.service": ("Network Manager", "loaded", "active", "running", "enabled"),
    "apparmor.service": ("Load AppArmor profiles", "loaded", "active", "exited", "enabled"),
    "systemd-journald.service": ("Journal Service", "loaded", "active", "running", "static"),
}
# The manager's own properties a client may read.
MANAGER_PROPERTIES = {"Version": "intergen suite stand-in", "SystemState": "running"}
# The methods answered, each a read; any other is refused by name.
MANAGER_METHODS = ("ListUnitsByPatterns", "ListUnitFilesByPatterns", "GetUnitFileState",
                   "GetUnit", "LoadUnit")
_TYPES = ("service", "socket", "target", "device", "mount", "automount", "swap",
          "timer", "path", "slice", "scope")
_NAME = re.compile(r"[A-Za-z0-9:_.\\-]+(@[A-Za-z0-9:_.\\-]*)?\.(" + "|".join(_TYPES) + r")")


class Refused(Exception):
    """An error answer, as systemd gives it: its D-Bus name and its words."""

    def __init__(self, name: str, text: str) -> None:
        super().__init__(text)
        self.name = name


def unit_path(name: str) -> str:
    """The object path systemd gives a unit: each byte that is not a letter, or
    a digit after the first, written as _XX."""
    label = "".join(ch if ch.isascii() and (ch.isalpha() or (ch.isdigit() and i))
                    else "".join(f"_{byte:02x}" for byte in ch.encode())
                    for i, ch in enumerate(name))
    return f"{UNIT_PREFIX}/{label or '_'}"


def unit_name(path: str) -> str:
    """The unit name an object path under UNIT_PREFIX stands for."""
    label = path[len(UNIT_PREFIX) + 1:]
    raw = re.sub(rb"_([0-9a-f]{2})", lambda m: bytes([int(m.group(1), 16)]), label.encode())
    return raw.decode(errors="replace")


def _check_name(name: str) -> None:
    """Refuse a name systemd would not load: not a unit name, or a template."""
    match = _NAME.fullmatch(name)
    if match is None or len(name) > 255 or match.group(1) == "@":
        raise Refused("org.freedesktop.DBus.Error.InvalidArgs",
                      f"Unit name {name} is neither a valid invocation ID nor unit name.")


def unit_properties(name: str) -> dict[str, object]:
    """What the stand-in says of a unit: the table's row, or not-found."""
    _check_name(name)
    description, load, active, sub, file_state = UNITS.get(
        name, (name, "not-found", "inactive", "dead", ""))
    return {"Id": name, "Names": [name], "Description": description, "LoadState": load,
            "ActiveState": active, "SubState": sub, "UnitFileState": file_state,
            "FragmentPath": f"/usr/lib/systemd/system/{name}" if name in UNITS else "",
            "NeedDaemonReload": False}


def _interface(file: str, name: str) -> Gio.DBusInterfaceInfo:
    xml = INTERFACE_DIR / file
    info = Gio.DBusNodeInfo.new_for_xml(xml.read_text()).lookup_interface(name)
    if info is None:
        raise RuntimeError(f"{xml} does not describe {name}")
    return info


def _signature(args) -> str:
    return "".join(arg.signature for arg in args)


class Manager:
    """The answers, checked against the installed interface descriptions."""

    def __init__(self) -> None:
        manager = _interface("org.freedesktop.systemd1.Manager.xml", MANAGER)
        unit = _interface("org.freedesktop.systemd1.Unit.xml", UNIT)
        self.methods = {}
        for method in MANAGER_METHODS:
            info = manager.lookup_method(method)
            if info is None:
                raise RuntimeError(f"the installed {MANAGER} has no method {method}")
            self.methods[method] = (_signature(info.in_args), _signature(info.out_args))
        self.unit_types = {}
        for prop in unit_properties("sshd.service"):
            info = unit.lookup_property(prop)
            if info is None:
                raise RuntimeError(f"the installed {UNIT} has no property {prop}")
            self.unit_types[prop] = info.signature
        self.manager_types = {}
        for prop in MANAGER_PROPERTIES:
            info = manager.lookup_property(prop)
            if info is None:
                raise RuntimeError(f"the installed {MANAGER} has no property {prop}")
            self.manager_types[prop] = info.signature

    def answer(self, path: str, interface: str, member: str, signature: str, args: tuple):
        """The reply body for one call, or Refused."""
        if interface == PROPERTIES and member in ("Get", "GetAll"):
            if path == MANAGER_PATH:
                values, types, own = MANAGER_PROPERTIES, self.manager_types, MANAGER
            elif path.startswith(UNIT_PREFIX + "/"):
                values, types, own = unit_properties(unit_name(path)), self.unit_types, UNIT
            else:
                raise Refused("org.freedesktop.DBus.Error.UnknownObject", f"Unknown object '{path}'.")
            if member == "GetAll":
                self._expect(signature, "s", member)
                if args[0] not in ("", own):
                    return GLib.Variant("(a{sv})", ({},))
                return GLib.Variant("(a{sv})", ({key: GLib.Variant(types[key], value)
                                                 for key, value in values.items()},))
            self._expect(signature, "ss", member)
            if args[1] not in values or args[0] not in ("", own):
                raise Refused("org.freedesktop.DBus.Error.UnknownProperty",
                              f"Unknown interface {args[0]} or property {args[1]}.")
            return GLib.Variant("(v)", (GLib.Variant(types[args[1]], values[args[1]]),))
        if path != MANAGER_PATH or interface != MANAGER or member not in self.methods:
            raise Refused("org.freedesktop.DBus.Error.NotSupported",
                          f"the suite's system manager stand-in answers reads only: {interface}.{member} "
                          f"on {path} is not stood in for (intergen/tests/system_manager_double.py)")
        in_signature, out_signature = self.methods[member]
        self._expect(signature, in_signature, member)
        if member == "ListUnitsByPatterns":
            states, patterns = args
            rows = [(name, row[0], row[1], row[2], row[3], "", unit_path(name), 0, "", "/")
                    for name, row in sorted(UNITS.items())
                    if (not states or set(states) & set(row[1:4]))
                    and (not patterns or any(fnmatch.fnmatchcase(name, p) for p in patterns))]
            return GLib.Variant(f"({out_signature})", (rows,))
        if member == "ListUnitFilesByPatterns":
            states, patterns = args
            rows = [(f"/usr/lib/systemd/system/{name}", row[4]) for name, row in sorted(UNITS.items())
                    if (not states or row[4] in states)
                    and (not patterns or any(fnmatch.fnmatchcase(name, p) for p in patterns))]
            return GLib.Variant(f"({out_signature})", (rows,))
        name = args[0]
        if member == "GetUnitFileState":
            if name not in UNITS:
                raise Refused("org.freedesktop.DBus.Error.FileNotFound", "No such file or directory")
            return GLib.Variant(f"({out_signature})", (UNITS[name][4],))
        _check_name(name)
        if member == "GetUnit" and name not in UNITS:
            raise Refused("org.freedesktop.systemd1.NoSuchUnit", f"Unit {name} not loaded.")
        return GLib.Variant(f"({out_signature})", (unit_path(name),))

    @staticmethod
    def _expect(signature: str, expected: str, member: str) -> None:
        if signature != expected:
            raise Refused("org.freedesktop.DBus.Error.InvalidArgs",
                          f"{member} takes ({expected}), not ({signature})")


def _serve(address: str) -> int:
    manager = Manager()
    loop = GLib.MainLoop()
    conn = Gio.DBusConnection.new_for_address_sync(
        address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
        | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)

    def reply(message) -> bool:
        body = message.get_body()
        try:
            out = Gio.DBusMessage.new_method_reply(message)
            out.set_body(manager.answer(message.get_path() or "", message.get_interface() or "",
                                        message.get_member() or "", message.get_signature() or "",
                                        body.unpack() if body is not None else ()))
        except Refused as exc:
            out = Gio.DBusMessage.new_method_error_literal(message, exc.name, str(exc))
        conn.send_message(out, Gio.DBusSendMessageFlags.NONE)
        return False

    def calls_to_the_manager(_conn, message, incoming):
        # Runs on the connection's worker thread: a call for the manager's
        # objects is answered on the main loop and taken out of the stream.
        path = message.get_path() or ""
        if (incoming and message.get_message_type() == Gio.DBusMessageType.METHOD_CALL
                and message.get_destination() in (NAME, conn.get_unique_name())
                and (path == MANAGER_PATH or path.startswith(UNIT_PREFIX + "/"))
                and message.get_interface() not in ("org.freedesktop.DBus.Peer",
                                                     "org.freedesktop.DBus.Introspectable")):
            GLib.idle_add(reply, message)
            return None
        return message

    conn.add_filter(calls_to_the_manager)
    owned = conn.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                           "RequestName", GLib.Variant("(su)", (NAME, 4)), GLib.VariantType("(u)"),
                           Gio.DBusCallFlags.NONE, _TIMEOUT_MS, None).unpack()[0]
    if owned != 1:
        print(f"system_manager_double: {NAME} was not granted on {address} (RequestName answered {owned})",
              file=sys.stderr)
        return 1
    # It ends with its bus, or on SIGTERM's default action: it holds nothing
    # that needs putting away.
    conn.connect("closed", lambda *_args: loop.quit())
    print(f"READY {conn.get_unique_name()}", flush=True)
    loop.run()
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: system_manager_double.py ADDRESS")
    sys.exit(_serve(sys.argv[1]))
