# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The installers' final screens carry their state's colour on the state's mark alone.

docs/VISUAL_LANGUAGE.md (State colors) reserves Error for a failure and
Warning for a warning. On the graphical Done page the icon alone carries it:
the theme's error style on a failure's icon, its warning style on the icon of
a success with warnings; a plain success and a cancel keep the icon as it is;
the title, the description and the page itself carry no state colour. In the
text installer the state's mark and its one state word carry it (✗ error: in
red, ⚠ warning: in yellow) and nothing else on its final screen does, the
listed warnings included; with colour off the same words state the outcome.

The page cases build the real Done page on the real toolkit with the
installer's own stylesheet, under a private headless display (the GTK
broadway backend, its socket inside this run's own runtime directory), in a
subprocess, and read what each widget's style resolves to. A machine without
gtk4-broadwayd skips them and says so.
"""

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

import pytest

from installer.backend import disks, secureboot
from installer.backend import install as backend_install
from installer.backend.install import InstallResult
from installer.backend.integrity import ReleaseMediaIntegrityError
from installer.frontend import tui

ROOT = Path(__file__).resolve().parents[2]

SSH = ("no usable SSH public key was installed, so password authentication "
       "is still enabled for SSH")
PANEL = ("could not enable the AI panel extension: glib-compile-schemas rc=1: "
         "no schema files found")
UNMOUNT = ("target /mnt/forge not unmounted (OSError: [Errno 16] Device or "
           "resource busy)")

STATE_CLASSES = {"error", "warning", "success"}


# --------------------------------------------------------------------------
# The graphical Done page, on the real toolkit
# --------------------------------------------------------------------------

_PAGES = r'''
import json, sys, time
from unittest import mock
sys.path.insert(0, sys.argv[1])
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk
Adw.init()
from installer.frontend.gui import style
from installer.frontend.gui.screens import done
from installer.frontend.gui.state import InstallerState
style.apply_intergenos_style()

def settle(win):
    ctx = GLib.MainContext.default()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not (win.get_mapped() and win.get_width() > 0):
        ctx.iteration(False)
        time.sleep(0.01)
    end = time.monotonic() + 0.3
    while time.monotonic() < end:
        ctx.iteration(False)
        time.sleep(0.005)

def colour(widget):
    c = widget.get_color()
    return [round(c.red, 4), round(c.green, 4), round(c.blue, 4), round(c.alpha, 4)]

def under(widget):
    child = widget.get_first_child()
    while child is not None:
        yield child
        yield from under(child)
        child = child.get_next_sibling()

def state(kind):
    s = InstallerState()
    if kind == "success":
        s.install_completed = True
    elif kind == "warnings":
        s.install_completed, s.install_warnings = True, ["no usable SSH public key was installed"]
    elif kind == "failure":
        s.install_failed, s.install_error_message = True, "RuntimeError: the archive"
        s.install_warnings = ["target /mnt/forge not unmounted"]
    elif kind == "cancelled":
        s.install_cancelled, s.install_error_message = True, "cancelled at the packages phase"
    return s

def page_for(kinds):
    with mock.patch.object(done, "allows_mok_enrollment", return_value=False), \
         mock.patch.object(done, "live_media_kind", return_value="usb"):
        page = done.DonePage(window=None)
        for kind in kinds:
            page.on_load(state(kind))
    nav = Adw.NavigationView()
    nav.add(page)
    win = Adw.Window(default_width=960, default_height=720, content=Adw.ToastOverlay(child=nav))
    win.present()
    settle(win)
    status = page._status
    icons = [w for w in under(status) if isinstance(w, Gtk.Image) and w.has_css_class("icon")]
    titles = [w for w in under(status) if isinstance(w, Gtk.Label) and w.has_css_class("title")]
    bodies = [w for w in under(status) if isinstance(w, Gtk.Label) and w.has_css_class("description")]
    styled = sorted({c for w in under(status) for c in w.get_css_classes()
                     if c in ("error", "warning", "success") and not (icons and w is icons[0])})
    row = {"kinds": kinds, "icon_name": status.get_icon_name(), "title": status.get_title(),
           "icons": len(icons), "titles": len(titles), "bodies": len(bodies),
           "page_classes": status.get_css_classes(), "styled_besides_the_icon": styled,
           "markup": status.get_description()}
    if icons:
        row["icon_classes"], row["icon_colour"] = icons[0].get_css_classes(), colour(icons[0])
    if titles:
        row["title_classes"], row["title_colour"] = titles[0].get_css_classes(), colour(titles[0])
    if bodies:
        row["body_classes"], row["body_colour"] = bodies[0].get_css_classes(), colour(bodies[0])
    win.destroy()
    return row

def theme():
    win = Gtk.Window()
    box = Gtk.Box()
    found = {}
    for cls in ("error", "warning"):
        label = Gtk.Label(label=cls)
        label.add_css_class(cls)
        box.append(label)
        found[cls] = label
    win.set_child(box)
    win.present()
    settle(win)
    got = {cls: colour(label) for cls, label in found.items()}
    win.destroy()
    return got

manager = Adw.StyleManager.get_default()
report = {}
for name, scheme in (("light", Adw.ColorScheme.FORCE_LIGHT), ("dark", Adw.ColorScheme.FORCE_DARK)):
    manager.set_color_scheme(scheme)
    report[name] = {
        "dark": manager.get_dark(),
        "theme": theme(),
        "pages": {kind: page_for([kind]) for kind in ("success", "warnings", "failure", "cancelled")},
        "reloaded": {"failure-then-success": page_for(["failure", "success"]),
                     "warnings-then-cancelled": page_for(["warnings", "cancelled"])},
    }
print("REPORT " + json.dumps(report), flush=True)
'''


class _Broadway:
    """gtk4-broadwayd on a display of this run's own, its socket in a fresh
    runtime directory; never a display the person may be logged into."""

    def __init__(self):
        self.proc = None
        self._runtime = None

    def __enter__(self):
        exe = shutil.which("gtk4-broadwayd")
        if exe is None:
            pytest.skip("gtk4-broadwayd is not installed here, so the Done "
                        "page cannot be built headlessly on this machine")
        self._runtime = tempfile.mkdtemp(prefix="igos-bw-")
        os.chmod(self._runtime, 0o700)
        self.proc = subprocess.Popen(
            [exe, "--unixsocket", os.path.join(self._runtime, "http.sock"), ":60"],
            env={**os.environ, "XDG_RUNTIME_DIR": self._runtime},
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        socket = Path(self._runtime) / "broadway61.socket"
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and self.proc.poll() is None:
            if socket.is_socket():
                return self
            time.sleep(0.05)
        self.__exit__()
        raise RuntimeError("gtk4-broadwayd did not start on :60")

    def __exit__(self, *exc):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        if self._runtime is not None:
            shutil.rmtree(self._runtime, ignore_errors=True)
            self._runtime = None

    def env(self):
        env = dict(os.environ)
        env.update({"GDK_BACKEND": "broadway", "BROADWAY_DISPLAY": ":60",
                    "XDG_RUNTIME_DIR": self._runtime, "GSK_RENDERER": "cairo"})
        env.pop("WAYLAND_DISPLAY", None)
        env.pop("DISPLAY", None)
        return env


@pytest.fixture(scope="module")
def pages():
    with _Broadway() as bw:
        run = subprocess.run([sys.executable, "-I", "-B", "-c", _PAGES, str(ROOT)],
                             env=bw.env(), capture_output=True, text=True, timeout=120)
    lines = [line for line in run.stdout.splitlines() if line.startswith("REPORT ")]
    assert run.returncode == 0 and len(lines) == 1, (
        f"the page harness did not report (rc {run.returncode}):\n{run.stdout}\n{run.stderr}")
    return json.loads(lines[0][len("REPORT "):])


SCHEMES = ("light", "dark")


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_page_finds_one_icon_one_title_and_one_description(pages, scheme):
    for kind, row in pages[scheme]["pages"].items():
        assert (row["icons"], row["titles"], row["bodies"]) == (1, 1, 1), (kind, row)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_failure_takes_the_error_style_on_its_icon(pages, scheme):
    row = pages[scheme]["pages"]["failure"]
    assert "error" in row["icon_classes"] and "warning" not in row["icon_classes"], row
    assert row["icon_colour"] == pages[scheme]["theme"]["error"], row


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_success_with_warnings_takes_the_warning_style_on_its_icon(pages, scheme):
    row = pages[scheme]["pages"]["warnings"]
    assert "warning" in row["icon_classes"] and "error" not in row["icon_classes"], row
    assert row["icon_colour"] == pages[scheme]["theme"]["warning"], row


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("kind", ("success", "cancelled"))
def test_a_plain_success_and_a_cancel_keep_the_icon_as_it_is(pages, scheme, kind):
    row = pages[scheme]["pages"][kind]
    assert not STATE_CLASSES & set(row["icon_classes"]), row
    assert row["icon_colour"] not in pages[scheme]["theme"].values(), row


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("kind", ("success", "warnings", "failure", "cancelled"))
def test_the_title_the_description_and_the_page_carry_no_state_colour(pages, scheme, kind):
    row, plain = pages[scheme]["pages"][kind], pages[scheme]["pages"]["success"]
    assert not STATE_CLASSES & set(row["page_classes"]), row
    assert row["styled_besides_the_icon"] == [], row
    assert not STATE_CLASSES & set(row["title_classes"] + row["body_classes"]), row
    assert (row["title_colour"], row["body_colour"]) == (plain["title_colour"], plain["body_colour"]), row
    assert not re.search(r"<span|foreground|color=|background", row["markup"]), row["markup"]


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_page_loaded_again_keeps_no_earlier_state_colour(pages, scheme):
    for name, row in pages[scheme]["reloaded"].items():
        assert not STATE_CLASSES & set(row["icon_classes"]), (name, row)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_with_colour_removed_the_icon_and_the_title_state_the_outcome(pages, scheme):
    got = {kind: (row["icon_name"], row["title"]) for kind, row in pages[scheme]["pages"].items()}
    assert got == {
        "success": ("object-select-symbolic", "Install complete"),
        "warnings": ("dialog-warning-symbolic", "Install complete, with 1 warning"),
        "failure": ("dialog-error-symbolic", "Install failed"),
        "cancelled": ("process-stop-symbolic", "Install cancelled"),
    }


# --------------------------------------------------------------------------
# The text installer's final screen
# --------------------------------------------------------------------------

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
#: a coloured span: a colour code (bold may lead it) up to the next reset
_SPAN = re.compile(r"(?:\x1b\[1m)?\x1b\[(3[123])m(.*?)\x1b\[0m")
_NAMES = {"31": "red", "32": "green", "33": "yellow"}


class _Tty(io.StringIO):
    def isatty(self):
        return True


def _spans(text):
    return [(_NAMES[code], body) for code, body in _SPAN.findall(text)]


def _summary(result, stream, dry_run=False, refuse=False):
    reporter = tui._ForgeReporter(out=stream, err=stream)
    verify = (mock.patch.object(tui, "_build_verify_config_if_present",
                                side_effect=ReleaseMediaIntegrityError("no signed manifest"))
              if refuse else mock.patch.object(tui, "_build_verify_config_if_present", return_value=None))
    with mock.patch.dict(os.environ, {}, clear=False), \
         mock.patch.object(tui, "_reporter", reporter), \
         mock.patch.object(tui, "_load_yaml", return_value={
             "locale": "en_US.UTF-8", "timezone": "UTC", "hostname": "testbox",
             "package_groups": ["core"]}), \
         verify, \
         mock.patch.object(backend_install, "run_install", return_value=result), \
         mock.patch.object(disks, "live_media_kind", return_value="usb"), \
         mock.patch.object(secureboot, "allows_mok_enrollment", return_value=False):
        os.environ.pop("NO_COLOR", None)
        tui.run_declarative("/nonexistent/install.yaml", {"disk": "/dev/vdz"},
                            None, None, dry_run)
    return stream.getvalue()


def _ending(raised, stream):
    reporter = tui._ForgeReporter(out=stream, err=stream)
    with mock.patch.dict(os.environ, {}, clear=False), \
         mock.patch.object(tui, "_reporter", reporter), \
         mock.patch.object(tui, "walking", side_effect=raised), \
         mock.patch.object(tui, "_write_debug_log", return_value=False):
        os.environ.pop("NO_COLOR", None)
        tui.run_installer("/nonexistent/archives", None, False)
    return stream.getvalue()


def _screen(state, stream):
    if state == "success":
        return _summary(InstallResult(success=True, phase_completed="cleanup"), stream)
    if state == "success-with-warnings":
        result = InstallResult(success=True, phase_completed="cleanup", warnings=[SSH, PANEL])
        result.integrity_overrides_granted = 1
        return _summary(result, stream)
    if state == "dry-run-with-warnings":
        result = InstallResult(success=True, phase_completed="validate", warnings=[PANEL])
        result.dry_run_complete = True
        return _summary(result, stream, dry_run=True)
    if state == "failure":
        return _summary(InstallResult(success=False, phase_completed="packages",
                                      error_message="RuntimeError: the archive",
                                      warnings=[UNMOUNT]), stream)
    if state == "integrity-abort":
        result = InstallResult(success=False, phase_completed="validate",
                               error_message="the archive's digest differs", warnings=[UNMOUNT])
        result.integrity_aborted_at = "core-package"
        return _summary(result, stream)
    if state == "refused":
        return _summary(InstallResult(success=True), stream, refuse=True)
    if state == "internal-error":
        return _ending(RuntimeError("the walk"), stream)
    if state == "cancelled":
        return _ending(KeyboardInterrupt, stream)
    raise AssertionError(state)


#: the one coloured span each final screen carries, and the line it leads
ONE_SPAN = {
    "success": (("green", "✓ Install complete."), "✓ Install complete."),
    "success-with-warnings": (("yellow", "⚠ warning:"), "⚠ warning: Install complete, with 2 warnings:"),
    "dry-run-with-warnings": (("yellow", "⚠ warning:"), "⚠ warning: Dry run complete"),
    "failure": (("red", "✗ error:"), "✗ error: Install failed at phase packages."),
    "integrity-abort": (("red", "✗ error:"), "✗ error: Install aborted during integrity verification at core-package."),
    "refused": (("red", "✗ error:"), "✗ error: Refusing to install"),
    "internal-error": (("red", "✗ error:"), "✗ error: Internal error: RuntimeError: the walk"),
}


@pytest.mark.parametrize("state", sorted(ONE_SPAN))
def test_the_text_final_screen_colours_the_states_mark_alone(state):
    text = _screen(state, _Tty())
    span, _line = ONE_SPAN[state]
    assert _spans(text) == [span], text


def test_the_text_cancel_carries_no_state_colour():
    text = _screen("cancelled", _Tty())
    assert _spans(text) == [], text
    assert "Cancelled by user." in _ANSI.sub("", text), text


@pytest.mark.parametrize("state", sorted(ONE_SPAN) + ["cancelled"])
def test_with_colour_off_the_text_final_screen_states_the_outcome(state):
    plain, coloured = _screen(state, io.StringIO()), _screen(state, _Tty())
    assert not _ANSI.search(plain), plain
    strip = lambda text: re.sub(r"^\[[0-9: -]+\] ", "", text, flags=re.M)  # noqa: E731
    assert strip(plain) == strip(_ANSI.sub("", coloured))
    if state in ONE_SPAN:
        assert any(line.startswith(ONE_SPAN[state][1]) for line in strip(plain).splitlines()), plain


def test_the_listed_warnings_are_in_the_normal_colour():
    text = _screen("success-with-warnings", _Tty())
    listed = [line for line in text.splitlines() if SSH in line or PANEL in line]
    assert len(listed) == 2, text
    assert all(not _SPAN.search(line) for line in listed), listed
