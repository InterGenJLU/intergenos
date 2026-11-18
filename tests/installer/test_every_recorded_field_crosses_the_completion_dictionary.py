# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Every field the install records crosses the completion dictionary.

The graphical installer runs unprivileged; the install runs as root behind the
system bus, and its InstallResult reaches the graphical side once, as the
dictionary of the Complete signal. installer/backend_service.py builds it
(_result_to_dict for a result run_install returned, _emit_complete for a run
that raised) and wraps it (_emit_complete_dict); installer/frontend/gui/
dbus_client.py reads it back (_result_dict_from_variant). A field missing from
any one of the four stops there, and nothing after it can tell an absent field
from an empty one: the install's warnings, the archives the person chose to
install without, the two integrity counts and the package success count were
missing from all four.

The field list is read from the InstallResult dataclass itself, so a field
added later fails here until it crosses or is named below with its reason.
"""

import dataclasses
import unittest

from installer import backend_service
from installer.backend.install import InstallResult
from installer.frontend.gui import dbus_client

#: Fields that do not cross, each with its reason.
NOT_CROSSING = {
    # The graphical installer runs no dry run: the Progress page refuses one
    # before anything is sent to the service.
    "dry_run_complete",
}

#: A value for every crossing field that is not its default, so a field
#: dropped anywhere on the path reads back as the default and fails.
RECORDED = {
    "success": True,
    "phase_completed": "cleanup",
    "error_message": "RuntimeError: recorded",
    "failed_packages": [("alpha", "post_install exited 1")],
    "package_success_count": 41,
    "package_fail_count": 1,
    "integrity_overrides_granted": 2,
    "integrity_aborted_at": "beta",
    "integrity_manifest_entry_count": 1200,
    "integrity_archives_checked": 1197,
    "integrity_missing_archives": ["gamma", "delta", "epsilon"],
    "luks_recovery_key": "ABCDE-FGHJK-MNPQR-STUVW-XYZ23-45678-9ABCD-EFGHJ",
    "warnings": [
        "no usable SSH public key was installed, so password authentication "
        "is still enabled for SSH",
        "audit log not copied to target (OSError: <boom> & co); review "
        "/var/log/igos-integrity-override.log on the install media manually "
        "before retiring it",
    ],
    "cancelled": True,
}

#: The wire type of each field that is a list or a count.
WIRE_TYPES = {
    "warnings": "as",
    "integrity_missing_archives": "as",
    "integrity_manifest_entry_count": "i",
    "integrity_archives_checked": "i",
    "package_success_count": "i",
    "failed_packages": "a(ss)",
}


class _BusThatRecords:
    """Stands in for the Gio.DBusConnection: keeps every emitted signal."""

    def __init__(self):
        self.emitted = []

    def emit_signal(self, destination, path, interface, name, params):
        self.emitted.append((destination, path, interface, name, params))


def _service():
    service = backend_service.ForgeInstallerService()
    service._bus = _BusThatRecords()
    return service


def _complete_params(service):
    completes = [e for e in service._bus.emitted if e[3] == "Complete"]
    assert len(completes) == 1, completes
    return completes[0][4]


def _what_the_gui_receives(params):
    """Hand the emitted (sa{sv}) variant to the client's completion dispatcher
    as Gio does, and return what the GUI's callback is given."""
    received = {}
    client = dbus_client.ForgeInstallerClient()
    client._complete_cb = lambda install_id, result: received.update(
        install_id=install_id, result=result,
    )
    client._dispatch_complete(None, None, None, None, None, params)
    return received


def _comparable(value):
    if isinstance(value, list):
        return [tuple(v) if isinstance(v, (list, tuple)) else v for v in value]
    return value


class TestEveryRecordedFieldCrosses(unittest.TestCase):

    def test_the_field_list_is_the_dataclass_s_own(self):
        names = {f.name for f in dataclasses.fields(InstallResult)}
        self.assertEqual(
            set(RECORDED) | NOT_CROSSING, names,
            "a field was added to or removed from InstallResult: give it a "
            "value here, or name it as not crossing with its reason",
        )

    def test_every_field_reaches_the_gui_with_its_value(self):
        service = _service()
        service._emit_complete_dict(
            "id-1", service._result_to_dict(InstallResult(**RECORDED)),
        )
        received = _what_the_gui_receives(_complete_params(service))
        self.assertEqual(received["install_id"], "id-1")
        result = received["result"]
        dropped = sorted(name for name in RECORDED if name not in result)
        self.assertEqual(dropped, [], "fields that did not reach the GUI")
        differ = sorted(
            name for name, value in RECORDED.items()
            if _comparable(result[name]) != _comparable(value)
        )
        self.assertEqual(differ, [], "fields that reached the GUI changed")

    def test_lists_and_counts_keep_their_wire_types(self):
        service = _service()
        service._emit_complete_dict(
            "id-2", service._result_to_dict(InstallResult(**RECORDED)),
        )
        payload = _complete_params(service).get_child_value(1)
        for name, type_string in WIRE_TYPES.items():
            value = payload.lookup_value(name, None)
            self.assertIsNotNone(value, f"{name} is not in the signal")
            self.assertEqual(value.get_type_string(), type_string, name)

    def test_a_run_that_raised_sends_every_key_a_returned_result_sends(self):
        returned = _service()
        returned._emit_complete_dict(
            "id-3", returned._result_to_dict(InstallResult(success=True)),
        )
        raised = _service()
        raised._emit_complete("id-4", success=False, cancelled=False,
                              error="RuntimeError: the run raised")
        self.assertEqual(
            set(_complete_params(raised).unpack()[1]),
            set(_complete_params(returned).unpack()[1]),
        )
        received = _what_the_gui_receives(_complete_params(raised))["result"]
        self.assertEqual(received.get("warnings"), [])
        self.assertEqual(received.get("integrity_missing_archives"), [])

    def test_the_client_keeps_every_key_the_service_sends(self):
        service = _service()
        service._emit_complete_dict(
            "id-5", service._result_to_dict(InstallResult(**RECORDED)),
        )
        params = _complete_params(service)
        sent = set(params.unpack()[1])
        self.assertEqual(set(_what_the_gui_receives(params)["result"]), sent)


if __name__ == "__main__":
    unittest.main()
