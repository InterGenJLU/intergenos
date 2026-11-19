# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""D-Bus client for the Forge installer backend service.

Architecture B (2026-05-25): the GUI runs as an unprivileged user and
calls into the root-privileged install backend over the system bus.
This module wraps that with a small client class so screens don't have
to deal with Gio.DBusConnection / GLib.Variant directly.

Signal callbacks fire on the GLib main loop, so widget updates inside
them are safe (no GLib.idle_add re-marshaling needed).
"""

from typing import Any, Callable, Dict, Optional

from gi.repository import Gio, GLib


BUS_NAME = "org.intergenos.ForgeInstaller1"
OBJECT_PATH = "/org/intergenos/ForgeInstaller1"
INTERFACE = "org.intergenos.ForgeInstaller1"


def _install_io_dict_of_variants(install_io: Dict[str, Any]) -> Dict[str, GLib.Variant]:
    """Build the dict-of-variants payload for a D-Bus a{sv} signature.

    Returns a Python `dict` whose VALUES are GLib.Variants (not native
    types). This is the shape the outer `Variant("(...a{sv}...)", ...)`
    constructor expects when composing a tuple containing an a{sv}
    field: the dict is treated as an a{sv} sub-payload and each
    value-variant carries its own type tag.
    """
    out: Dict[str, GLib.Variant] = {}
    for k, v in install_io.items():
        if isinstance(v, bool):
            out[k] = GLib.Variant("b", v)
        elif isinstance(v, int):
            out[k] = GLib.Variant("i", v)
        elif isinstance(v, str):
            out[k] = GLib.Variant("s", v)
        elif v is None:
            out[k] = GLib.Variant("s", "")
        else:
            # Best-effort string coercion for unexpected types so the
            # call doesn't reject; backend will see the stringified form.
            out[k] = GLib.Variant("s", str(v))
    return out


def _install_io_to_variant(install_io: Dict[str, Any]) -> GLib.Variant:
    """Standalone-Variant convenience wrapper around
    `_install_io_dict_of_variants` for callers that want the wrapped
    `a{sv}` form (vs. the dict-of-variants shape needed when composing
    into a larger tuple signature). The StartInstall caller uses the
    dict-shape helper directly because the outer tuple constructor
    wraps the a{sv} field itself."""
    return GLib.Variant("a{sv}", _install_io_dict_of_variants(install_io))


def _result_dict_from_variant(variant: GLib.Variant) -> Dict[str, Any]:
    """Inverse of _emit_complete_dict — turn the a{sv} payload back into
    a Python dict with native types."""
    raw = variant.unpack()
    return {
        "success": bool(raw.get("success", False)),
        "cancelled": bool(raw.get("cancelled", False)),
        "error_message": str(raw.get("error_message", "") or ""),
        "phase_completed": str(raw.get("phase_completed", "") or ""),
        "package_success_count": int(raw.get("package_success_count", 0) or 0),
        "package_fail_count": int(raw.get("package_fail_count", 0) or 0),
        "integrity_overrides_granted": int(
            raw.get("integrity_overrides_granted", 0) or 0,
        ),
        "integrity_aborted_at": str(raw.get("integrity_aborted_at", "") or ""),
        "integrity_manifest_entry_count": int(
            raw.get("integrity_manifest_entry_count", 0) or 0,
        ),
        "integrity_archives_checked": int(
            raw.get("integrity_archives_checked", 0) or 0,
        ),
        "integrity_missing_archives": [
            str(n) for n in raw.get("integrity_missing_archives", []) or []
        ],
        "failed_packages": list(raw.get("failed_packages", []) or []),
        # Every warning the install recorded; the Done page lists them.
        "warnings": [str(w) for w in raw.get("warnings", []) or []],
        # The disk's recovery key, when one was generated; the Done page
        # shows it once. An older service that does not send it reads as
        # none, never as an error.
        "luks_recovery_key": str(raw.get("luks_recovery_key", "") or ""),
    }


class ForgeInstallerClient:
    """Thin wrapper around Gio.DBusConnection to the install backend."""

    def __init__(self):
        self._bus: Optional[Gio.DBusConnection] = None
        self._progress_cb: Optional[Callable[[str, str, int, int, str], None]] = None
        self._integrity_cb: Optional[Callable[[str, str, str, str], None]] = None
        self._complete_cb: Optional[Callable[[str, Dict[str, Any]], None]] = None
        self._subscription_ids: list[int] = []
        self._watch_id = 0

    def connect(self) -> None:
        if self._bus is None:
            self._bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)

    # ------------------------------------------------------------------
    # Signal subscriptions
    # ------------------------------------------------------------------
    def subscribe(
        self,
        on_progress: Optional[Callable[[str, str, int, int, str], None]] = None,
        on_integrity_warning: Optional[Callable[[str, str, str, str], None]] = None,
        on_complete: Optional[Callable[[str, Dict[str, Any]], None]] = None,
    ) -> None:
        self.connect()
        self._progress_cb = on_progress
        self._integrity_cb = on_integrity_warning
        self._complete_cb = on_complete

        for sig in self._subscription_ids:
            self._bus.signal_unsubscribe(sig)
        self._subscription_ids.clear()

        # Each subscription names the backend's bus name as its sender: the
        # bus routes only that name's owner's signals here, and GDBus drops
        # any other connection's, broadcast or sent to this client alone.
        if on_progress is not None:
            sid = self._bus.signal_subscribe(
                BUS_NAME, INTERFACE, "Progress", OBJECT_PATH, None,
                Gio.DBusSignalFlags.NONE, self._dispatch_progress,
            )
            self._subscription_ids.append(sid)

        if on_integrity_warning is not None:
            sid = self._bus.signal_subscribe(
                BUS_NAME, INTERFACE, "IntegrityWarning", OBJECT_PATH, None,
                Gio.DBusSignalFlags.NONE, self._dispatch_integrity,
            )
            self._subscription_ids.append(sid)

        if on_complete is not None:
            sid = self._bus.signal_subscribe(
                BUS_NAME, INTERFACE, "Complete", OBJECT_PATH, None,
                Gio.DBusSignalFlags.NONE, self._dispatch_complete,
            )
            self._subscription_ids.append(sid)

    def _dispatch_progress(self, _conn, _sender, _path, _iface, _signal, params):
        if self._progress_cb is None:
            return
        install_id, phase, current, total, message = params.unpack()
        self._progress_cb(install_id, phase, int(current), int(total), message)

    def _dispatch_integrity(self, _conn, _sender, _path, _iface, _signal, params):
        if self._integrity_cb is None:
            return
        install_id, package, expected, actual = params.unpack()
        self._integrity_cb(install_id, package, expected, actual)

    def _dispatch_complete(self, _conn, _sender, _path, _iface, _signal, params):
        if self._complete_cb is None:
            return
        install_id = params.get_child_value(0).unpack()
        # The a{sv} payload goes to the canonicalizer as the variant it
        # arrived as, so every value keeps the type the service gave it. A
        # payload rebuilt from guessed types turned every list into a(ss),
        # which a list of strings (the install's warnings) cannot be.
        self._complete_cb(
            install_id, _result_dict_from_variant(params.get_child_value(1)),
        )

    # ------------------------------------------------------------------
    # Method calls
    # ------------------------------------------------------------------
    def watch_backend(self, on_lost: Callable[[], None]) -> None:
        """Call on_lost once when the backend's bus name has no owner.

        Started once StartInstall has returned, when the backend owns the
        name: a backend already gone then reports at once. The bus routes
        the backend's own messages before it reports the backend's exit, so
        a Complete arrives before a loss that follows it.
        """
        self.connect()
        self.unwatch_backend()

        def vanished(_conn, _name):
            self.unwatch_backend()
            on_lost()

        self._watch_id = Gio.bus_watch_name_on_connection(
            self._bus, BUS_NAME, Gio.BusNameWatcherFlags.NONE, None, vanished)

    def unwatch_backend(self) -> None:
        if self._watch_id:
            Gio.bus_unwatch_name(self._watch_id)
            self._watch_id = 0

    def start_install(
        self,
        yaml_content: str,
        install_io: Dict[str, Any],
        dry_run: bool = False,
    ) -> str:
        """Synchronous StartInstall — returns the backend's install_id.

        The actual install runs asynchronously in the backend; subscribe
        to Progress and Complete signals beforehand to observe it.

        dry_run is the method's own argument, and the service refuses every
        call that sets it (DryRunRefused) before it acts: the service runs
        no dry run. The GUI never sets it; only the TUI previews an install,
        its disk phase only, without the service.
        """
        self.connect()
        # The outer Variant("(sa{sv}b)", ...) constructor wraps the
        # a{sv} sub-field itself, so we pass the dict-of-variants
        # SHAPE (not a pre-wrapped Variant nor a .unpack()-ed dict-of-
        # native-types). Earlier code wrapped + unpacked which fed
        # native-typed values to the constructor — that's what produced
        # "TypeError: argument value: Expected GLib.Variant, got str"
        # at runtime on install (2026-05-26 install attempt).
        result = self._bus.call_sync(
            BUS_NAME, OBJECT_PATH, INTERFACE, "StartInstall",
            GLib.Variant("(sa{sv}b)", (
                yaml_content,
                _install_io_dict_of_variants(install_io),
                bool(dry_run),
            )),
            GLib.VariantType.new("(s)"),
            Gio.DBusCallFlags.NONE,
            -1,
            None,
        )
        return result.unpack()[0]

    def cancel_install(self, install_id: str) -> None:
        self.connect()
        self._bus.call_sync(
            BUS_NAME, OBJECT_PATH, INTERFACE, "CancelInstall",
            GLib.Variant("(s)", (install_id,)),
            None, Gio.DBusCallFlags.NONE, -1, None,
        )

    def ack_integrity_override(
        self, install_id: str, package: str, override_phrase: str,
    ) -> bool:
        self.connect()
        result = self._bus.call_sync(
            BUS_NAME, OBJECT_PATH, INTERFACE, "AckIntegrityOverride",
            GLib.Variant("(sss)", (install_id, package, override_phrase)),
            GLib.VariantType.new("(b)"),
            Gio.DBusCallFlags.NONE,
            -1,
            None,
        )
        return result.unpack()[0]

    def get_status(self) -> tuple[str, bool]:
        self.connect()
        result = self._bus.call_sync(
            BUS_NAME, OBJECT_PATH, INTERFACE, "GetStatus",
            None,
            GLib.VariantType.new("(sb)"),
            Gio.DBusCallFlags.NONE,
            -1,
            None,
        )
        install_id, busy = result.unpack()
        return install_id, bool(busy)
