"""The network notice the Welcomer shows above the printing switches.

Directly above the Print Services and Network Discovery switches, the
services page says what turning them on does on a network, in words a person
new to Linux reads in ten seconds. These cases hold the notice to four rules:

  1. it is above both switches: in the page as drawn, its bottom edge is above
     the top of the Print Services row and of the Network Discovery row;
  2. its text is the approved wording, byte for byte;
  3. it is shown in every state of the switches: in each of the eight states
     the three switches can start in, and after each switch is turned on and
     off again;
  4. a screen reader is handed a note whose one text is that wording: the box
     carries the note role, its icon the presentation role, and the label is
     the only child of the note a screen reader presents.

The page is built for real, in a subprocess, on a display this run starts for
itself with no network listener (the private display of
test_welcomer_after_the_driver_leg.py). The switch states and the privileged
helper are stubbed: nothing on the machine running the tests is read or
changed.
"""

import hashlib
import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
SCRIPT = REPO / "assets" / "intergen-welcome" / "intergen-welcome.py"

_spec = importlib.util.spec_from_file_location("welcome_notice", SCRIPT)
welcome = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(welcome)

_dspec = importlib.util.spec_from_file_location(
    "welcome_private_display", HERE / "test_welcomer_after_the_driver_leg.py")
_display = importlib.util.module_from_spec(_dspec)
_dspec.loader.exec_module(_display)

# The approved wording, byte for byte, and the sha256 of its UTF-8 bytes, so
# that an edit to the wording here is caught as surely as one in the page.
APPROVED = (
    "Print Services and Network Discovery let this computer and the devices "
    "on your network find each other. Use them only on a network you trust, "
    "not on public Wi-Fi. They stay on wherever you connect, until you turn "
    "them off here.")
APPROVED_SHA256 = "47c0e4b8de74fecff82ec138e832d402fa4542cee7cd05fa0302e9e8f42a10c4"

PRINT = "Enable Print Services"
DISCOVERY = "Enable Network Discovery"
SSH = "Enable SSH Server"

# Builds the services page in every start state of its three switches, then
# turns each switch on and off again in one page, and prints what it found as
# one JSON line. The page's own handlers run; only the helper they call and
# the reading of the units' states are stand-ins.
_PROBE = r'''
import importlib.util, itertools, json, os, sys, time
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, Gdk, GLib
spec = importlib.util.spec_from_file_location("w", os.environ["IGOS_WELCOMER_SRC"])
w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
ON = set()
w._service_enabled = lambda unit: unit in ON
w._apply_service = lambda key, want_on: w.PrivilegedResult(True, 0)
Adw.init()
css = Gtk.CssProvider()
css.load_from_string(w.CUSTOM_CSS)
Gtk.StyleContext.add_provider_for_display(
    Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def walk(widget):
    yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from walk(child)
        child = child.get_next_sibling()


def settle(until, seconds=10):
    context = GLib.MainContext.default()
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        while context.pending():
            context.iteration(False)
        if until():
            return True
        time.sleep(0.02)
    return until()


def bounds(widget, win):
    ok, rect = widget.compute_bounds(win)
    return [rect.origin.x, rect.origin.y, rect.size.width, rect.size.height] if ok else None


def presented(acc):
    out = []
    child = acc.get_first_accessible_child()
    while child is not None:
        out.append([child.get_accessible_role().value_nick, type(child).__name__,
                    child.get_label() if isinstance(child, Gtk.Label) else None])
        child = child.get_next_accessible_sibling()
    return out


def reading(state, win, page):
    notice = next((x for x in walk(page) if x.has_css_class("services-network-notice")), None)
    rows = {x.get_title(): x for x in walk(page) if isinstance(x, Adw.SwitchRow)}
    label = next((x for x in walk(notice) if isinstance(x, Gtk.Label)), None) if notice else None
    return {
        "state": state,
        "found": notice is not None,
        "mapped": bool(notice and notice.get_mapped()),
        "visible": bool(notice and notice.is_visible()),
        "drawable": bool(notice and notice.is_drawable()),
        "opacity": notice.get_opacity() if notice else None,
        "bounds": bounds(notice, win) if notice else None,
        "rows": {t: {"bounds": bounds(r, win), "active": r.get_active()} for t, r in rows.items()},
        "text": label.get_label() if label else None,
        "role": notice.get_accessible_role().value_nick if notice else None,
        "children": presented(notice) if notice else None,
    }


def build(on):
    ON.clear()
    ON.update(w._SERVICE_UNITS[k] for k in on)
    win = Gtk.Window()
    win.set_default_size(760, 720)
    page = w.build_services_page()
    win.set_child(page)
    win.present()
    settle(lambda: win.get_mapped() and all(
        x.get_mapped() for x in walk(page) if isinstance(x, Adw.SwitchRow)))
    return win, page


out = {"start": [], "turned": []}
for bits in itertools.product((False, True), repeat=3):
    on = [k for k, b in zip(("printing", "discovery", "ssh"), bits) if b]
    win, page = build(on)
    out["start"].append(reading(on, win, page))
    win.destroy()

win, page = build([])
rows = {x.get_title(): x for x in walk(page) if isinstance(x, Adw.SwitchRow)}
for title in ("Enable Print Services", "Enable Network Discovery", "Enable SSH Server"):
    for want in (True, False):
        rows[title].set_active(want)
        settle(lambda: rows[title].get_sensitive() and rows[title].get_active() == want)
        out["turned"].append(reading([title, want], win, page))
print("REPORT " + json.dumps(out), flush=True)
win.destroy()
'''


class TheNetworkNotice(unittest.TestCase):
    report = None

    @classmethod
    def setUpClass(cls):
        with _display._Broadway() as display:
            cls.probe = subprocess.run([sys.executable, "-c", _PROBE], env=display.env(),
                                     capture_output=True, text=True, timeout=120)
            cls.listeners = _display._tcp_listeners(display.proc.pid)
        line = next((l for l in cls.probe.stdout.splitlines() if l.startswith("REPORT ")), None)
        cls.report = json.loads(line[len("REPORT "):]) if line else None

    def _readings(self):
        self.assertEqual(self.probe.returncode, 0, self.probe.stderr)
        self.assertIsNotNone(self.report, self.probe.stdout + self.probe.stderr)
        readings = self.report["start"] + self.report["turned"]
        self.assertEqual((len(self.report["start"]), len(self.report["turned"])), (8, 6))
        return readings

    def test_the_page_was_drawn_on_a_display_with_no_network_listener(self):
        self._readings()
        self.assertEqual(self.listeners, [])

    def test_1_the_notice_is_above_both_printing_switches(self):
        for r in self._readings():
            with self.subTest(state=r["state"]):
                self.assertTrue(r["found"], "no notice on the page")
                top_of = {t: r["rows"][t]["bounds"][1] for t in (PRINT, DISCOVERY)}
                bottom = r["bounds"][1] + r["bounds"][3]
                for title, top in top_of.items():
                    self.assertLessEqual(bottom, top, f"the notice is not above {title}")

    def test_2_its_text_is_the_approved_wording_byte_for_byte(self):
        self.assertEqual(hashlib.sha256(APPROVED.encode("utf-8")).hexdigest(), APPROVED_SHA256)
        self.assertEqual(welcome.SERVICES_NETWORK_NOTICE, APPROVED)
        for r in self._readings():
            with self.subTest(state=r["state"]):
                self.assertEqual(r["text"], APPROVED)

    def test_3_it_is_shown_in_every_state_of_the_switches(self):
        readings = self._readings()
        for r in readings:
            with self.subTest(state=r["state"]):
                self.assertTrue(r["found"], "no notice on the page")
                self.assertTrue(r["mapped"] and r["visible"] and r["drawable"], r)
                self.assertGreater(r["opacity"], 0)
                self.assertGreater(r["bounds"][2], 0)
                self.assertGreater(r["bounds"][3], 0)
        # The states were the ones asked for: each start state and each turn
        # is read back from the switches as drawn.
        for r in self.report["start"]:
            self.assertEqual(
                {t: r["rows"][t]["active"] for t in (PRINT, DISCOVERY, SSH)},
                {PRINT: "printing" in r["state"], DISCOVERY: "discovery" in r["state"],
                 SSH: "ssh" in r["state"]})
        for r in self.report["turned"]:
            title, want = r["state"]
            self.assertEqual(r["rows"][title]["active"], want)

    def test_4_a_screen_reader_is_handed_a_note_whose_one_text_is_the_wording(self):
        for r in self._readings():
            with self.subTest(state=r["state"]):
                self.assertEqual(r["role"], "note")
                spoken = [c for c in r["children"] if c[0] not in ("presentation", "none")]
                self.assertEqual(spoken, [["label", "Label", APPROVED]])
                self.assertIn(["presentation", "Image", None], r["children"])


if __name__ == "__main__":
    unittest.main()
