# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A warning the install recorded reaches the graphical installer's Done page.

Each case takes the path a real install's result takes: the backend service
turns the InstallResult into the Complete signal's dictionary, the client reads
it back, the Progress page's completion handler carries it into the installer's
state, and the Done page renders that state. The modules are the real ones;
only the widgets are stand-ins (a StatusPage that records what it is given), so
no display is needed.

libadwaita parses a StatusPage description as Pango markup, so every case reads
the description back through Pango itself: the text asserted is the text the
page shows, and a description Pango refuses fails the case, since the page
would show none of it.
"""

import sys
import types
import unittest
from unittest import mock

import gi

gi.require_version("Pango", "1.0")
from gi.repository import Pango  # noqa: E402

from installer import backend_service  # noqa: E402
from installer.backend.install import InstallResult  # noqa: E402
from installer.frontend.gui import dbus_client  # noqa: E402
from installer.frontend.gui.state import InstallerState  # noqa: E402

SSH = ("no usable SSH public key was installed, so password authentication "
       "is still enabled for SSH")
MOK = ("retiring earlier Machine Owner Keys did not happen (RuntimeError: "
       "mokutil --delete failed: no such key); nothing was removed and the "
       "machine still trusts them")
AUDIT = ("audit log not copied to target (OSError: <boom> & co); review "
         "/var/log/igos-integrity-override.log on the install media manually "
         "before retiring it")
PANEL = ("could not enable the AI panel extension: glib-compile-schemas rc=1: "
         "no schema files found")
RESTORE = ("no restore point of the installed system was taken: the backup "
           "utility is not installed")
#: Five, recorded with the two security-relevant ones second and last.
FIVE = [AUDIT, SSH, PANEL, RESTORE, MOK]
SECURITY_FIRST = [SSH, MOK, AUDIT, PANEL, RESTORE]
UNMOUNT = ("target /mnt/forge not unmounted (OSError: [Errno 16] Device or "
           "resource busy)")
KEY = "ABCDE-FGHJK-MNPQR-STUVW-XYZ23-45678-9ABCD-EFGHJ"


class _BusThatRecords:
    def __init__(self):
        self.emitted = []

    def emit_signal(self, destination, path, interface, name, params):
        self.emitted.append((destination, path, interface, name, params))


class _RecordingStatusPage:
    """Stands in for Adw.StatusPage; records the last value of each setter."""

    def __init__(self):
        self.icon_name = None
        self.title = None
        self.description = None

    def get_first_child(self):
        """It holds no child widgets: the Done page finds no icon here to style."""
        return None

    def set_icon_name(self, value):
        self.icon_name = value

    def set_title(self, value):
        self.title = value

    def set_description(self, value):
        self.description = value


class _FakeForgePage:
    def __init__(self, window):
        self._window = window
        self.back_button = mock.Mock()
        self.next_button = mock.Mock()


def _tolerant_gi_module(name, **fixed):
    module = types.ModuleType(name)
    for attr, value in fixed.items():
        setattr(module, attr, value)
    module.__getattr__ = lambda attr: mock.MagicMock(name=f"{name}.{attr}")
    return module


def _import_screens():
    """screens.progress and screens.done, imported fresh with gi and the page
    base stubbed, and dropped from the module cache again afterwards."""
    gi_stub = types.ModuleType("gi")
    repository = types.ModuleType("gi.repository")
    repository.Adw = _tolerant_gi_module(
        "Adw", StatusPage=_RecordingStatusPage,
        NavigationPage=type("NavigationPage", (), {}),
    )
    repository.Gtk = _tolerant_gi_module(
        "Gtk", Widget=type("Widget", (), {}),
        DrawingArea=type("DrawingArea", (), {}), Box=type("Box", (), {}),
    )
    repository.GLib = _tolerant_gi_module("GLib")
    repository.Gio = _tolerant_gi_module("Gio")
    gi_stub.repository = repository
    base = types.ModuleType("installer.frontend.gui.screens._base")
    base._ForgePage = _FakeForgePage
    base._toast = lambda *a, **k: None
    stubs = {"gi": gi_stub, "gi.repository": repository,
             "installer.frontend.gui.screens._base": base}
    for name in [m for m in sys.modules
                 if m.startswith("installer.frontend.gui.screens")]:
        sys.modules.pop(name, None)
    with mock.patch.dict(sys.modules, stubs):
        import installer.frontend.gui.screens.done as done_module
        import installer.frontend.gui.screens.progress as progress_module
        for name in [m for m in sys.modules
                     if m.startswith("installer.frontend.gui.screens")]:
            sys.modules.pop(name, None)
    return progress_module, done_module


def _after_the_install(result):
    """Drive result through the service, the client, the Progress page and the
    Done page; return (done page, progress page)."""
    service = backend_service.ForgeInstallerService()
    service._bus = _BusThatRecords()
    service._emit_complete_dict("id-1", service._result_to_dict(result))
    (params,) = [e[4] for e in service._bus.emitted if e[3] == "Complete"]

    progress_module, done_module = _import_screens()
    state = InstallerState()
    progress = progress_module.ProgressPage.__new__(progress_module.ProgressPage)
    progress._cancel_button = mock.Mock()
    progress._progress_bar = mock.Mock()
    progress._status_label = mock.Mock()
    progress.next_button = mock.Mock()
    progress._stop_backend_log_tail = lambda: None
    progress._install_id = "id-1"
    progress._current_state = state

    client = dbus_client.ForgeInstallerClient()
    progress._client = client  # the page's own client, as start_install leaves it
    client._complete_cb = progress._on_bus_complete
    client._dispatch_complete(None, None, None, None, None, params)

    done = done_module.DonePage(window=mock.Mock())
    done._build_body()
    with mock.patch.object(done_module, "allows_mok_enrollment",
                           return_value=False), \
         mock.patch.object(done_module, "live_media_kind", return_value=None):
        done.on_load(state)
    return done, progress


def _shown(markup):
    """The text a label shows for this markup; Pango's refusal fails the case."""
    _ok, _attrs, text, _accel = Pango.parse_markup(markup, -1, "\0")
    return text


def _positions(text, items):
    missing = [item for item in items if item not in text]
    assert not missing, f"not on the page: {missing}"
    return [text.index(item) for item in items]


class TestTheDonePageListsWhatTheInstallRecorded(unittest.TestCase):

    def test_five_warnings_are_listed_security_first(self):
        done, _progress = _after_the_install(
            InstallResult(success=True, phase_completed="cleanup", warnings=FIVE))
        shown = _shown(done._status.description)
        self.assertEqual(_positions(shown, SECURITY_FIRST),
                         sorted(_positions(shown, SECURITY_FIRST)))

    def test_the_title_is_not_a_plain_success_beside_a_warning(self):
        done, _progress = _after_the_install(
            InstallResult(success=True, phase_completed="cleanup", warnings=FIVE))
        self.assertNotEqual(done._status.title, "Install complete")
        self.assertIn("5 warnings", done._status.title)
        self.assertNotEqual(done._status.icon_name, "object-select-symbolic")

    def test_one_warning_is_counted_as_one(self):
        done, _progress = _after_the_install(
            InstallResult(success=True, phase_completed="cleanup", warnings=[SSH]))
        self.assertIn("1 warning", done._status.title)
        self.assertNotIn("1 warnings", done._status.title)
        self.assertIn(SSH, _shown(done._status.description))

    def test_no_warning_keeps_the_plain_success(self):
        done, _progress = _after_the_install(
            InstallResult(success=True, phase_completed="cleanup"))
        self.assertEqual(done._status.title, "Install complete")
        self.assertEqual(done._status.icon_name, "object-select-symbolic")
        self.assertNotIn("warning", _shown(done._status.description).lower())

    def test_the_recovery_key_is_still_shown_beside_the_warnings(self):
        done, _progress = _after_the_install(InstallResult(
            success=True, phase_completed="cleanup", warnings=[AUDIT],
            luks_recovery_key=KEY))
        shown = _shown(done._status.description)
        self.assertIn(KEY, shown)
        self.assertIn(AUDIT, shown)

    def test_a_failed_install_shows_its_error_and_its_warnings(self):
        done, _progress = _after_the_install(InstallResult(
            success=False, phase_completed="packages",
            error_message="RuntimeError: <stdin> & the archive", warnings=[UNMOUNT]))
        self.assertEqual(done._status.title, "Install failed")
        shown = _shown(done._status.description)
        self.assertIn("RuntimeError: <stdin> & the archive", shown)
        self.assertIn(UNMOUNT, shown)

    def test_a_cancelled_install_shows_its_warnings(self):
        done, _progress = _after_the_install(InstallResult(
            success=False, cancelled=True, phase_completed="partition",
            error_message="cancelled at the format boundary", warnings=[UNMOUNT]))
        self.assertEqual(done._status.title, "Install cancelled")
        self.assertIn(UNMOUNT, _shown(done._status.description))


class TestTheProgressPageDoesNotReportAPlainSuccess(unittest.TestCase):

    def test_its_status_names_the_warnings(self):
        _done, progress = _after_the_install(
            InstallResult(success=True, phase_completed="cleanup", warnings=FIVE))
        (label,), _kwargs = progress._status_label.set_label.call_args
        self.assertFalse(label.startswith("Install complete."), label)
        self.assertIn("5 warnings", label)


if __name__ == "__main__":
    unittest.main()
