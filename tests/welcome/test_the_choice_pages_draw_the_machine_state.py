"""The Welcomer's choice pages draw the state the machine is in.

A choice page draws one of its rows as chosen. Each case here holds the page to
the machine it runs on:

  1. the row drawn chosen is the one the machine is in, on a first run (the
     image's own defaults) and on a re-run after another choice, and no row is
     drawn chosen when the machine is in none of them;
  2. choosing a row the machine is not in applies it, and choosing the row
     drawn chosen writes nothing, because the machine is already in it;
  3. the Layout page draws the dock layout the image ships chosen on a first
     run and offers the stock GNOME layout beside it, and the Layout and
     Extensions pages, which change the same enabled-extensions
     list, draw that list again each time they are shown, without applying
     anything while they do;
  4. the Extensions page's Next writes only the switches the person changed,
     and nothing at all when the person changed nothing;
  5. every write of the enabled list keeps its order, with
     intergen-no-overview first as the 91 override ships it (the order the
     shell enables the list in again after an unlock; the override's comment
     says why it is not the order they start in), and the override's comment
     states the number of extensions its list holds.

The pages are built for real, in a subprocess, on a display this run starts
for itself with no network listener (the private display of
test_welcomer_after_the_driver_leg.py). The settings they read and write are
real GSettings on the in-memory backend, over schemas this run compiles with
the image's own overrides (config/gsettings/90 and 91), so a first run reads
exactly the defaults the image ships. The prompt page reads and writes a
.bashrc in a home directory this run creates. Nothing on the machine running
the tests is read or changed. That holds under the suite's runner alone: the
root conftest gives the run a private session bus that can activate nothing,
and every child of a case inherits it. So the file has no entry of its own: run
directly, its children would be handed the caller's session bus instead.

The person's choice is the check button's own activation, the path a click on
the row's check takes; the Extensions page's Next is the two calls the
Welcomer's Next handler makes (asserted against its source below).
"""

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
SCRIPT = REPO / "assets" / "intergen-welcome" / "intergen-welcome.py"
GSETTINGS = REPO / "config" / "gsettings"
OVERRIDE_91 = GSETTINGS / "91_intergenos-extensions.gschema.override"

_dspec = importlib.util.spec_from_file_location(
    "welcome_choice_display", HERE / "test_welcomer_after_the_driver_leg.py")
_display = importlib.util.module_from_spec(_dspec)
_dspec.loader.exec_module(_display)

DTP = "dash-to-panel@jderose9.github.com"
ARCMENU = "arcmenu@arcmenu.com"
DTD = "dash-to-dock@micxgx.gmail.com"
CAFFEINE = "caffeine@patapon.info"
BLUR = "blur-my-shell@aunetx"
NO_OVERVIEW = "intergen-no-overview@intergenos.org"

STOCK_ROW = "GNOME top bar"
TASKBAR_ROW = "Windows-style taskbar"
DOCK_ROW = "GNOME top bar + dock"

STARSHIP_BLOCK = ("\n\n# >>> intergen-welcome: starship >>>\n"
                  'eval "$(starship init bash)"\n'
                  "# <<< intergen-welcome: starship <<<\n")

# The keys the pages read and write, with the types of the schemas they come
# from (gsettings-desktop-schemas, gnome-shell, the user-theme extension). The
# image's overrides set the defaults; keys of theirs not declared here are
# ignored by the compiler.
_SCHEMAS = """<schemalist>
  <enum id="org.gnome.desktop.GDesktopColorScheme">
    <value nick="default" value="0"/>
    <value nick="prefer-dark" value="1"/>
    <value nick="prefer-light" value="2"/>
  </enum>
  <schema id="org.gnome.desktop.interface" path="/org/gnome/desktop/interface/">
    <key name="gtk-theme" type="s"><default>'Adwaita'</default></key>
    <key name="icon-theme" type="s"><default>'Adwaita'</default></key>
    <key name="cursor-theme" type="s"><default>'Adwaita'</default></key>
    <key name="color-scheme" enum="org.gnome.desktop.GDesktopColorScheme"><default>'default'</default></key>
  </schema>
  <schema id="org.gnome.shell" path="/org/gnome/shell/">
    <key name="enabled-extensions" type="as"><default>[]</default></key>
  </schema>
  <schema id="org.gnome.shell.extensions.user-theme" path="/org/gnome/shell/extensions/user-theme/">
    <key name="name" type="s"><default>''</default></key>
  </schema>
</schemalist>
"""


def _image_default_list():
    """The enabled-extensions list the image ships, read from the 91 override."""
    for line in OVERRIDE_91.read_text().splitlines():
        if line.startswith("enabled-extensions="):
            return re.findall(r"'([^']+)'", line.split("=", 1)[1])
    raise AssertionError("the 91 override carries no enabled-extensions line")


# Runs in the child: the helpers every scenario uses, then the scenario, which
# leaves what it found in OUT; OUT is printed as one JSON line.
_PRELUDE = r'''
import importlib.util, json, os, time
from pathlib import Path
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GLib, Gio
spec = importlib.util.spec_from_file_location("w", os.environ["IGOS_WELCOMER_SRC"])
w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
Adw.init()
SHELL = Gio.Settings.new("org.gnome.shell")
IFACE = Gio.Settings.new("org.gnome.desktop.interface")
# None when a case compiles no user-theme schema: Gio.Settings.new would end
# the process on a schema that is not installed.
UT = (Gio.Settings.new("org.gnome.shell.extensions.user-theme")
      if Gio.SettingsSchemaSource.get_default().lookup(
          "org.gnome.shell.extensions.user-theme", True) is not None else None)
WRITES = []
SHELL.connect("changed::enabled-extensions",
              lambda s, k: WRITES.append(list(s.get_strv(k))))
SHELL.get_strv("enabled-extensions")
OUT = {}


def walk(widget):
    yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from walk(child)
        child = child.get_next_sibling()


def rows(page):
    """Each choice row as drawn: its heading and its check."""
    found = []
    for wdg in walk(page):
        if isinstance(wdg, Gtk.Frame) and wdg.has_css_class("transparent-group"):
            check = next((x for x in walk(wdg) if isinstance(x, Gtk.CheckButton)), None)
            head = next((x for x in walk(wdg) if isinstance(x, Gtk.Label)
                         and x.has_css_class("heading")), None)
            if check is not None and head is not None:
                found.append((head.get_label(), check))
    return found


def drawn(page):
    return [name for name, check in rows(page) if check.get_active()]


def choose(page, name):
    for row_name, check in rows(page):
        if row_name == name:
            check.activate()
            settle()
            return
    raise SystemExit("the page draws no row named %r: %r" % (name, [n for n, _ in rows(page)]))


def switches(page):
    return {r.get_title(): r for r in walk(page) if isinstance(r, Adw.SwitchRow)}


def press_next(page):
    """The Welcomer's Next handler on leaving this page: its write, and the
    reason it gives when the write could not be made (None when it was)."""
    reason = page._apply_changes() if hasattr(page, "_apply_changes") else None
    settle()
    return reason


def description(page, name):
    """The first caption line of the row headed name: its description, or the
    reason a choice of that row could not be applied."""
    for wdg in walk(page):
        if isinstance(wdg, Gtk.Frame) and wdg.has_css_class("transparent-group"):
            labels = [x for x in walk(wdg) if isinstance(x, Gtk.Label)]
            if any(x.has_css_class("heading") and x.get_label() == name for x in labels):
                return next(x.get_label() for x in labels if x.has_css_class("caption"))
    raise SystemExit("the page draws no row named %r" % name)


def not_applied(page):
    """Every line the page draws that says a choice was not applied."""
    return [x.get_label() for x in walk(page)
            if isinstance(x, Gtk.Label) and x.get_visible()
            and x.get_label().startswith("Not applied:")]


def enabled():
    return list(SHELL.get_strv("enabled-extensions"))


def settle(seconds=0.3):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while ctx.pending():
            ctx.iteration(False)
        time.sleep(0.01)


WIN = Gtk.Window()
NAV = Adw.NavigationView()
NAV.set_animate_transitions(False)
WIN.set_child(NAV)
WIN.set_default_size(760, 720)
WIN.present()
settle()
NAV_PAGES = {}


def show(page, title):
    """Navigate to the page, as the Welcomer's Next does."""
    if page not in NAV_PAGES:
        NAV_PAGES[page] = Adw.NavigationPage(title=title, child=page)
    NAV.push(NAV_PAGES[page])
    settle()


def back():
    NAV.pop()
    settle()
'''


class _ChoiceRun:
    """A private display, a home directory and compiled schemas for one scenario."""

    def __init__(self):
        if shutil.which("glib-compile-schemas") is None:
            raise unittest.SkipTest("glib-compile-schemas is not installed here")

    def run(self, scenario, bashrc=None, timeout=60, schemas_xml=None,
            machine_schemas=True, backend="memory", welcomer=None):
        """Run one scenario. welcomer names a copy of the Welcomer to build the
        pages from in place of the tree's (its example images are the files
        beside that copy). schemas_xml replaces the schemas compiled for it;
        machine_schemas=False hides the schemas installed on the machine
        running the tests (XDG_DATA_DIRS names an empty directory), so only the
        compiled ones are found. bashrc is text, or bytes written as given.
        backend="null" is GSettings' backend that stores nothing: every key
        reads its default and refuses every write, as a key an administrator
        has locked does."""
        with tempfile.TemporaryDirectory(prefix="igos-choice-") as tmp:
            schemas = Path(tmp) / "schemas"
            schemas.mkdir()
            (schemas / "igos-choice-test.gschema.xml").write_text(
                _SCHEMAS if schemas_xml is None else schemas_xml)
            for name in ("90_intergenos.gschema.override",
                         "91_intergenos-extensions.gschema.override"):
                shutil.copy(GSETTINGS / name, schemas / name)
            compiled = subprocess.run(["glib-compile-schemas", str(schemas)],
                                      capture_output=True, text=True)
            if compiled.returncode != 0:
                raise AssertionError("the test schemas did not compile: "
                                     + compiled.stderr)
            home = Path(tmp) / "home"
            home.mkdir()
            if isinstance(bashrc, bytes):
                (home / ".bashrc").write_bytes(bashrc)
            elif bashrc is not None:
                (home / ".bashrc").write_text(bashrc)
            code = _PRELUDE + scenario + "\nprint(json.dumps(OUT))\n"
            with _display._Broadway() as bw:
                env = bw.env()
                if welcomer is not None:
                    env["IGOS_WELCOMER_SRC"] = str(welcomer)
                env.update({"GSETTINGS_BACKEND": backend,
                            "GSETTINGS_SCHEMA_DIR": str(schemas),
                            "HOME": str(home)})
                if not machine_schemas:
                    no_data = Path(tmp) / "no-data-dirs"
                    no_data.mkdir()
                    env["XDG_DATA_DIRS"] = str(no_data)
                try:
                    r = subprocess.run([sys.executable, "-c", code], env=env,
                                       capture_output=True, text=True,
                                       timeout=timeout)
                except subprocess.TimeoutExpired as exc:
                    raise AssertionError("the scenario did not finish: %s"
                                         % (exc.stderr or b"").decode(errors="replace"))
            lines = [ln for ln in r.stdout.splitlines() if ln.startswith("{")]
            if r.returncode != 0 or not lines:
                raise AssertionError("the scenario failed (status %s):\n%s"
                                     % (r.returncode, r.stderr[-3000:]))
            out = json.loads(lines[-1])
            after = home / ".bashrc"
            raw = after.read_bytes() if after.exists() else None
            out["bashrc_after_sha256"] = (hashlib.sha256(raw).hexdigest()
                                          if raw is not None else None)
            try:
                out["bashrc_after"] = raw.decode("utf-8") if raw is not None else None
            except UnicodeDecodeError:
                out["bashrc_after"] = None
            return out


def _run(scenario, **kw):
    return _ChoiceRun().run(scenario, **kw)


# ---------------------------------------------------------------------------
# The Layout page
# ---------------------------------------------------------------------------

class TheLayoutPageDrawsTheLayoutTheMachineIsIn(unittest.TestCase):

    def test_a_first_run_draws_the_dock_layout_the_image_ships(self):
        out = _run('''
page = w.build_layout_page()
OUT["enabled"] = enabled()
OUT["drawn"] = drawn(page)
OUT["rows"] = [n for n, _ in rows(page)]
OUT["said"] = {n: description(page, n) for n, _ in rows(page)}
''')
        self.assertIn(DTD, out["enabled"], "the image's default list does not run the dock")
        for uuid in (DTP, ARCMENU):
            self.assertNotIn(uuid, out["enabled"], "the image's default list runs the taskbar")
        self.assertIn(STOCK_ROW, out["rows"], "the page offers no row for the stock layout")
        self.assertEqual(out["rows"], [DOCK_ROW, STOCK_ROW, TASKBAR_ROW],
                         "the default is first and the two GNOME layouts are side by side")
        self.assertEqual(out["drawn"], [DOCK_ROW])
        starts = [n for n, words in out["said"].items()
                  if words.startswith("The layout InterGenOS starts with")]
        self.assertEqual(starts, [DOCK_ROW], "the row marked as the layout InterGenOS starts with")

    def test_each_layout_the_machine_is_in_is_drawn_chosen(self):
        out = _run('''
base = [u for u in enabled() if u not in (w.LAYOUT_DTP, w.LAYOUT_ARCMENU, w.LAYOUT_DTD)]
for label, extra in (("stock", []),
                     ("taskbar", [w.LAYOUT_DTP, w.LAYOUT_ARCMENU]),
                     ("dock", [w.LAYOUT_DTD]),
                     ("mixed", [w.LAYOUT_DTP])):
    SHELL.set_strv("enabled-extensions", base + extra)
    OUT[label] = drawn(w.build_layout_page())
''')
        self.assertEqual(out["stock"], [STOCK_ROW])
        self.assertEqual(out["taskbar"], [TASKBAR_ROW])
        self.assertEqual(out["dock"], [DOCK_ROW])
        self.assertEqual(out["mixed"], [], "a machine in no layout has one drawn chosen")

    def test_choosing_the_taskbar_on_a_first_run_applies_it(self):
        out = _run('''
page = w.build_layout_page()
choose(page, "Windows-style taskbar")
OUT["enabled"] = enabled()
OUT["drawn"] = drawn(page)
''')
        self.assertIn(DTP, out["enabled"])
        self.assertIn(ARCMENU, out["enabled"])
        self.assertNotIn(DTD, out["enabled"])
        self.assertEqual(out["drawn"], [TASKBAR_ROW])

    def test_choosing_the_stock_layout_takes_the_taskbar_off(self):
        out = _run('''
base = [u for u in enabled() if u != w.LAYOUT_DTD]
SHELL.set_strv("enabled-extensions", base + [w.LAYOUT_DTP, w.LAYOUT_ARCMENU])
page = w.build_layout_page()
choose(page, "GNOME top bar")
OUT["enabled"] = enabled()
''')
        self.assertEqual(out["enabled"], [u for u in _image_default_list() if u != DTD])

    def test_choosing_the_stock_layout_on_a_first_run_takes_the_dock_off(self):
        out = _run('''
page = w.build_layout_page()
choose(page, "GNOME top bar")
OUT["enabled"] = enabled()
OUT["drawn"] = drawn(page)
''')
        self.assertEqual(out["enabled"], [u for u in _image_default_list() if u != DTD])
        self.assertEqual(out["drawn"], [STOCK_ROW])

    def test_the_row_drawn_chosen_chosen_again_writes_nothing(self):
        out = _run('''
SHELL.set_strv("enabled-extensions", enabled() + [w.LAYOUT_DTD])
settle()
WRITES.clear()
page = w.build_layout_page()
OUT["drawn_before"] = drawn(page)
choose(page, "GNOME top bar + dock")
OUT["writes"] = WRITES
OUT["drawn"] = drawn(page)
''')
        self.assertEqual(out["drawn_before"], [DOCK_ROW])
        self.assertEqual(out["writes"], [])
        self.assertEqual(out["drawn"], [DOCK_ROW])

    def test_shown_again_after_the_extensions_page_it_draws_the_new_layout(self):
        out = _run('''
layout = w.build_layout_page()
extensions = w.build_extensions_page()
show(layout, "Layout")
show(extensions, "Extensions")
switches(extensions)["Dash to Dock"].set_active(True)
press_next(extensions)
after_next = enabled()
WRITES.clear()
back()
OUT["drawn"] = drawn(layout)
OUT["writes_while_shown"] = WRITES
OUT["after_next"] = after_next
''')
        self.assertIn(DTD, out["after_next"])
        self.assertEqual(out["drawn"], [DOCK_ROW])
        self.assertEqual(out["writes_while_shown"], [], "showing the page applied a layout")

    def test_its_three_rows_scroll_rather_than_clip(self):
        out = _run('''
page = w.build_layout_page()
_name, check = rows(page)[-1]
anc, scrolls = check, False
while anc is not None:
    scrolls = scrolls or isinstance(anc, Gtk.ScrolledWindow)
    anc = anc.get_parent()
OUT["rows"] = len(rows(page))
OUT["scrolls"] = scrolls
''')
        self.assertEqual(out["rows"], 3)
        self.assertTrue(out["scrolls"], "the Layout page's rows are not in a scroller")

    def test_shown_again_on_a_mix_of_layouts_it_draws_none_chosen(self):
        out = _run('''
base = [u for u in enabled() if u != w.LAYOUT_DTD]
SHELL.set_strv("enabled-extensions", base + [w.LAYOUT_DTP, w.LAYOUT_ARCMENU])
layout = w.build_layout_page()
extensions = w.build_extensions_page()
show(layout, "Layout")
drawn_first = drawn(layout)
show(extensions, "Extensions")
switches(extensions)["Dash to Panel"].set_active(False)
press_next(extensions)
after_next = enabled()
WRITES.clear()
back()
OUT["drawn_first"] = drawn_first
OUT["drawn"] = drawn(layout)
OUT["writes_while_shown"] = WRITES
OUT["after_next"] = after_next
''')
        self.assertEqual(out["drawn_first"], [TASKBAR_ROW])
        self.assertNotIn(DTP, out["after_next"])
        self.assertIn(ARCMENU, out["after_next"])
        self.assertEqual(out["drawn"], [])
        self.assertEqual(out["writes_while_shown"], [], "showing the page applied a layout")


# The capture of the stock layout the image ships (the GNOME top bar), taken on
# an installed machine at 1920 by 1080 and used as given: the stock row's
# example is this file, byte for byte.
STOCK_CAPTURE_SHA256 = "3b9275ae974c4381fe200f2b99aa67e5ee4934709fdf50d9ef0b72266dff2c89"
PREVIEWS = SCRIPT.parent / "previews"

# Runs in the child after the prelude: each row's example box on a page that
# is shown, with the picture or the placeholder drawn in it, in the page's
# coordinates.
_EXAMPLES = r'''
from gi.repository import Gdk
# The Welcomer's own stylesheet, loaded as the application loads it, so the
# boxes, borders and fonts measured are the ones the person sees.
w.load_css()


def bounds(widget, page):
    ok, r = widget.compute_bounds(page)
    return [r.get_x(), r.get_y(), r.get_width(), r.get_height()] if ok else None


def laid_out(page, timeout=10.0):
    """Wait until every example box on the shown page holds a drawn example:
    a page is measured once it is laid out, never before. The box's own
    border gives it a size before it is allocated, so what is waited for is
    the size of the picture or placeholder inside it (a run that times out
    measures the zeros and fails)."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        boxes = [x for x in walk(page) if isinstance(x, Gtk.Box) and x.has_css_class("theme-preview")]
        inside = [b.get_first_child() for b in boxes]
        if boxes and all(c is not None and c.get_width() > 0 and c.get_height() > 0
                         for c in inside):
            return
        settle(0.1)


def margins(page, timeout=10.0):
    """The shown page's content against the page: the left edge of its
    leftmost child and the right edge of its rightmost one, as margins."""
    content = next(x for x in walk(page) if isinstance(x, Gtk.Label)
                   and x.has_css_class("page-title")).get_parent()
    end = time.monotonic() + timeout
    while time.monotonic() < end and (bounds(content, page) or [0, 0, 0, 0])[2] <= 0:
        settle(0.1)
    kids, child = [], content.get_first_child()
    while child is not None:
        if child.get_visible():
            kids.append(bounds(child, page))
        child = child.get_next_sibling()
    width = page.get_width()
    return {"width": width, "left": min(k[0] for k in kids),
            "right": width - max(k[0] + k[2] for k in kids)}


def set_text_scale(scale):
    Gtk.Settings.get_default().set_property("gtk-xft-dpi", int(96 * 1024 * scale))
    settle()


def examples(page):
    laid_out(page)
    found = {}
    for wdg in walk(page):
        if not (isinstance(wdg, Gtk.Frame) and wdg.has_css_class("transparent-group")):
            continue
        head = next((x for x in walk(wdg) if isinstance(x, Gtk.Label)
                     and x.has_css_class("heading")), None)
        box = next((x for x in walk(wdg) if isinstance(x, Gtk.Box)
                    and x.has_css_class("theme-preview")), None)
        if head is None or box is None:
            continue
        entry = {"box": bounds(box, page)}
        pic = next((x for x in walk(box) if isinstance(x, Gtk.Picture)), None)
        if pic is not None:
            f, paint = pic.get_file(), pic.get_paintable()
            texture = getattr(paint, "texture", paint)
            entry["picture"] = {
                "bounds": bounds(pic, page),
                "file": f.get_path() if f is not None else getattr(paint, "path", None),
                "fit": pic.get_content_fit().value_nick,
                "intrinsic": ([paint.get_intrinsic_width(), paint.get_intrinsic_height()]
                              if paint is not None else None),
                "image": ([texture.get_width(), texture.get_height()]
                          if isinstance(texture, Gdk.Texture) else None),
                # Where the image is drawn inside the picture, when the
                # paintable says (a plain texture fills it).
                "drawn": (list(paint.drawn_rect(pic.get_width(), pic.get_height()))
                          if hasattr(paint, "drawn_rect") else None),
                "size": [pic.get_width(), pic.get_height()]}
        label = next((x for x in walk(box) if isinstance(x, Gtk.Label)), None)
        if label is not None:
            entry["placeholder"] = {"label": label.get_label(), "bounds": bounds(label, page)}
        found[head.get_label()] = entry
    return found
'''


def _centre(rect):
    x, y, w, h = rect
    return (x + w / 2.0, y + h / 2.0)


class EachRowDrawsItsExampleCentredInItsBox(unittest.TestCase):
    """The example beside each choice: the stock layout's is the capture of the
    stock layout, drawn whole and centred; an example that is missing draws
    its placeholder centred, not at the box's left edge."""

    def test_the_stock_row_draws_the_capture_of_the_stock_layout(self):
        out = _run(_EXAMPLES + '''
page = w.build_layout_page()
show(page, "Layout")
settle(0.5)
OUT["examples"] = examples(page)
''')
        ex = out["examples"]
        stock = ex[STOCK_ROW]
        self.assertGreater(stock["box"][2], 100, "the page was measured before it was laid out")
        self.assertNotIn("placeholder", stock, "the stock row draws a placeholder")
        pic = stock.get("picture")
        self.assertIsNotNone(pic, "the stock row draws no picture")
        self.assertEqual(os.path.basename(pic["file"]), "layout-stock.png")
        self.assertEqual(hashlib.sha256(Path(pic["file"]).read_bytes()).hexdigest(),
                         STOCK_CAPTURE_SHA256, "the stock row's picture is not the capture as given")
        self.assertEqual(pic["image"], [1920, 1080], "the capture is not drawn from its own size")
        for axis in (0, 1):
            self.assertAlmostEqual(_centre(pic["bounds"])[axis], _centre(stock["box"])[axis],
                                   delta=1.0, msg="the stock row's picture is not centred in its box")
        # Drawn whole and centred inside the picture: the capture is wider
        # than the box, and covering the box would cut the top bar's two ends
        # off.
        self.assertIsNotNone(pic["drawn"], "the stock row's picture does not say where it draws")
        x, y, dw, dh = pic["drawn"]
        pw, ph = pic["size"]
        self.assertTrue(abs(dw - pw) <= 1.0 or abs(dh - ph) <= 1.0, "the capture is not drawn to fit")
        self.assertLessEqual(dw, pw + 1.0)
        self.assertLessEqual(dh, ph + 1.0)
        self.assertAlmostEqual(x, pw - dw - x, delta=1.0, msg="the capture is not centred across")
        self.assertAlmostEqual(y, ph - dh - y, delta=1.0, msg="the capture is not centred down")
        # The box is the other rows' box. Each row's own text takes its width
        # first, so a box can differ from another by the few pixels its row's
        # text is narrower or wider; the capture's own size (1920x1080) would
        # make it over 30 pixels wider.
        for name in (TASKBAR_ROW, DOCK_ROW):
            for axis, what in ((2, "width"), (3, "height")):
                self.assertAlmostEqual(stock["box"][axis], ex[name]["box"][axis], delta=4.0,
                                       msg="the stock row's box %s is not the %s row's" % (what, name))

    def test_a_missing_example_draws_its_placeholder_centred(self):
        with tempfile.TemporaryDirectory(prefix="igos-no-previews-") as tmp:
            # The Welcomer and the module it loads from beside itself, with no
            # previews/ beside them.
            copy = Path(tmp) / "intergen-welcome.py"
            shutil.copy(SCRIPT, copy)
            shutil.copy(REPO / "intergen" / "net_diagnostics.py", Path(tmp) / "net_diagnostics.py")
            out = _run(_EXAMPLES + '''
OUT["pages"] = {}
for title, build in (("Layout", w.build_layout_page), ("Appearance", w.build_appearance_page)):
    page = build()
    show(page, title)
    settle(0.5)
    OUT["pages"][title] = examples(page)
''', welcomer=copy)
        for title, ex in out["pages"].items():
            self.assertTrue(ex, "the %s page drew no example box" % title)
            for name, entry in ex.items():
                self.assertGreater(entry["box"][2], 100, "%s was measured before it was laid out" % title)
                self.assertNotIn("picture", entry, "%s: %s drew a picture with no file" % (title, name))
                ph = entry.get("placeholder")
                self.assertIsNotNone(ph, "%s: %s drew no placeholder" % (title, name))
                self.assertAlmostEqual(_centre(ph["bounds"])[0], _centre(entry["box"])[0], delta=1.0,
                                       msg="%s: %s's placeholder is not centred in its box" % (title, name))


# ---------------------------------------------------------------------------
# The Extensions page
# ---------------------------------------------------------------------------

class TheExtensionsPageWritesOnlyWhatThePersonChanged(unittest.TestCase):

    def test_next_keeps_the_layout_chosen_on_the_layout_page(self):
        out = _run('''
layout = w.build_layout_page()
extensions = w.build_extensions_page()
show(layout, "Layout")
choose(layout, "GNOME top bar + dock")
show(extensions, "Extensions")
press_next(extensions)
OUT["enabled"] = enabled()
''')
        self.assertIn(DTD, out["enabled"], "the Extensions page's Next undid the layout choice")

    def test_next_with_nothing_changed_writes_nothing(self):
        out = _run('''
extensions = w.build_extensions_page()
show(extensions, "Extensions")
WRITES.clear()
press_next(extensions)
OUT["writes"] = WRITES
''')
        self.assertEqual(out["writes"], [])

    def test_next_with_nothing_changed_turns_no_extension_on(self):
        # The cases above start from the image's list, which holds the
        # user-theme extension; here it is off, so a Next that turned it on
        # (or anything else) would write.
        out = _run('''
SHELL.set_strv("enabled-extensions",
               [u for u in enabled() if u != "user-theme@gnome-shell-extensions.gcampax.github.com"])
extensions = w.build_extensions_page()
show(extensions, "Extensions")
WRITES.clear()
press_next(extensions)
OUT["writes"] = WRITES
OUT["enabled"] = enabled()
''')
        self.assertEqual(out["writes"], [])
        self.assertNotIn("user-theme@gnome-shell-extensions.gcampax.github.com", out["enabled"])

    def test_next_keeps_a_change_made_elsewhere_while_the_page_was_shown(self):
        # The list changes while the page is shown (another program, or the
        # Layout page in another window): the switches the person did not
        # touch are not applied, so that change survives the Next.
        out = _run('''
extensions = w.build_extensions_page()
show(extensions, "Extensions")
OUT["caffeine_drawn"] = switches(extensions)["Caffeine"].get_active()
SHELL.set_strv("enabled-extensions", enabled() + ["caffeine@patapon.info"])
settle()
press_next(extensions)
OUT["enabled"] = enabled()
''')
        self.assertFalse(out["caffeine_drawn"], "the image's list enables Caffeine; pick another switch")
        self.assertIn("caffeine@patapon.info", out["enabled"],
                      "the Next applied a switch the person did not change")

    def test_shown_after_a_layout_choice_it_draws_the_machine(self):
        out = _run('''
layout = w.build_layout_page()
extensions = w.build_extensions_page()
show(layout, "Layout")
choose(layout, "GNOME top bar + dock")
show(extensions, "Extensions")
OUT["dock_switch"] = switches(extensions)["Dash to Dock"].get_active()
OUT["enabled"] = enabled()
''')
        self.assertIn(DTD, out["enabled"])
        self.assertTrue(out["dock_switch"], "the Dash to Dock switch is drawn off while it is on")

    def test_a_switch_changed_and_not_applied_survives_going_back(self):
        out = _run('''
layout = w.build_layout_page()
extensions = w.build_extensions_page()
show(layout, "Layout")
show(extensions, "Extensions")
switches(extensions)["Caffeine"].set_active(True)
back()
show(extensions, "Extensions")
OUT["caffeine"] = switches(extensions)["Caffeine"].get_active()
press_next(extensions)
OUT["enabled"] = enabled()
''')
        self.assertTrue(out["caffeine"])
        self.assertIn(CAFFEINE, out["enabled"])

    def test_a_switch_turned_off_is_written_off(self):
        out = _run('''
extensions = w.build_extensions_page()
show(extensions, "Extensions")
switches(extensions)["Blur my Shell"].set_active(False)
press_next(extensions)
OUT["enabled"] = enabled()
''')
        expected = [u for u in _image_default_list() if u != BLUR]
        self.assertEqual(out["enabled"], expected)

    def test_the_next_handler_makes_the_two_calls_these_cases_make(self):
        src = SCRIPT.read_text()
        body = src[src.index("def on_next(btn, idx=i):"):]
        body = body[:body.index("next_btn.connect('clicked', on_next)")]
        code = "\n".join(ln.split("#", 1)[0] for ln in body.splitlines())
        self.assertRegex(code, r"if\s+leaving_widget\._apply_changes\(\)\s+is\s+not\s+None:\s*return\b")
        self.assertLess(code.index("_apply_changes()"), code.index("nav.push("),
                        "the Next moves on before its write is answered")


# ---------------------------------------------------------------------------
# A choice that cannot be applied
# ---------------------------------------------------------------------------

class AChoiceThatCannotBeAppliedIsPutBackAndSaysWhy(unittest.TestCase):
    """Each page that applies a choice when it is made: when the write is
    refused, the row drawn before is drawn again, the machine is as it was,
    and the row the person chose says why. A locked key is GSettings' null
    backend, which refuses every write."""

    def test_the_appearance_page_puts_its_row_back_on_a_locked_look(self):
        out = _run('''
page = w.build_appearance_page()
choose(page, "Orchis Dark")
OUT["drawn"] = drawn(page)
OUT["said"] = description(page, "Orchis Dark")
OUT["gtk_theme"] = IFACE.get_string("gtk-theme")
''', backend="null")
        self.assertEqual(out["drawn"], ["InterGenOS"])
        self.assertTrue(out["said"].startswith("Not applied:"), out["said"])
        self.assertIn("locked", out["said"])
        self.assertEqual(out["gtk_theme"], "InterGenOS")

    def test_the_layout_page_puts_its_row_back_on_a_locked_list(self):
        out = _run('''
before = enabled()
page = w.build_layout_page()
choose(page, "Windows-style taskbar")
OUT["drawn"] = drawn(page)
OUT["said"] = description(page, "Windows-style taskbar")
OUT["unchanged"] = enabled() == before
''', backend="null")
        self.assertEqual(out["drawn"], [DOCK_ROW])
        self.assertTrue(out["said"].startswith("Not applied:"), out["said"])
        self.assertTrue(out["unchanged"])

    def test_the_extensions_next_keeps_the_page_and_draws_the_machine(self):
        out = _run('''
before = enabled()
page = w.build_extensions_page()
show(page, "Extensions")
switches(page)["Caffeine"].set_active(True)
OUT["reason"] = press_next(page)
OUT["caffeine_drawn"] = switches(page)["Caffeine"].get_active()
OUT["said"] = not_applied(page)
OUT["unchanged"] = enabled() == before
''', backend="null")
        self.assertIsNotNone(out["reason"], "the Next reports no refusal")
        self.assertFalse(out["caffeine_drawn"], "the switch is drawn on though nothing was written")
        self.assertEqual(out["said"], [out["reason"]])
        self.assertTrue(out["unchanged"])

    def test_the_prompt_page_puts_its_row_back_when_bashrc_cannot_be_read(self):
        unreadable = b"# the person's own lines\nexport NAME='caf\xe9'\n"
        out = _run('''
page = w.build_prompt_page()
choose(page, "Starship")
OUT["drawn"] = drawn(page)
OUT["said"] = description(page, "Starship")
''', bashrc=unreadable)
        self.assertEqual(out["drawn"], [], "a row is drawn chosen though the file was not changed")
        self.assertTrue(out["said"].startswith("Not applied:"), out["said"])
        self.assertEqual(out["bashrc_after_sha256"], hashlib.sha256(unreadable).hexdigest())

    def test_the_prompt_page_puts_its_row_back_when_bashrc_cannot_be_written(self):
        mine = "# the person's own lines\nalias ll='ls -l'\n"
        out = _run('''
# A home the account cannot write: the file and its directory read-only.
home = os.environ["HOME"]
os.chmod(os.path.join(home, ".bashrc"), 0o444)
os.chmod(home, 0o555)
try:
    page = w.build_prompt_page()
    choose(page, "Starship")
    OUT["drawn"] = drawn(page)
    OUT["said"] = description(page, "Starship")
    OUT["left_behind"] = sorted(n for n in os.listdir(home) if n != ".bashrc")
finally:
    os.chmod(home, 0o755)
    os.chmod(os.path.join(home, ".bashrc"), 0o644)
''', bashrc=mine)
        self.assertEqual(out["drawn"], ["Stock"])
        self.assertTrue(out["said"].startswith("Not applied:"), out["said"])
        self.assertEqual(out["bashrc_after"], mine)
        self.assertEqual(out["left_behind"], [])

    def test_a_choice_that_is_applied_puts_the_rows_words_back(self):
        out = _run('''
page = w.build_layout_page()
words = description(page, "Windows-style taskbar")
choose(page, "Windows-style taskbar")
OUT["kept"] = description(page, "Windows-style taskbar") == words
OUT["drawn"] = drawn(page)
''')
        self.assertTrue(out["kept"])
        self.assertEqual(out["drawn"], [TASKBAR_ROW])


# ---------------------------------------------------------------------------
# The order of the enabled list
# ---------------------------------------------------------------------------

class EveryWriteKeepsTheListsOrder(unittest.TestCase):

    def test_next_appends_a_switch_turned_on_and_keeps_the_rest_in_order(self):
        out = _run('''
extensions = w.build_extensions_page()
show(extensions, "Extensions")
switches(extensions)["Caffeine"].set_active(True)
press_next(extensions)
OUT["enabled"] = enabled()
''')
        self.assertEqual(out["enabled"], _image_default_list() + [CAFFEINE])
        self.assertEqual(out["enabled"][0], NO_OVERVIEW)

    def test_a_layout_choice_appends_its_extension_in_order(self):
        out = _run('''
SHELL.set_strv("enabled-extensions", [u for u in enabled() if u != w.LAYOUT_DTD])
page = w.build_layout_page()
choose(page, "Windows-style taskbar")
OUT["enabled"] = enabled()
''')
        self.assertEqual(out["enabled"], [u for u in _image_default_list() if u != DTD] + [DTP, ARCMENU])

    def test_a_write_puts_intergen_no_overview_first(self):
        out = _run('''
moved = [u for u in enabled() if u != "intergen-no-overview@intergenos.org"]
SHELL.set_strv("enabled-extensions", moved + ["intergen-no-overview@intergenos.org"])
extensions = w.build_extensions_page()
show(extensions, "Extensions")
switches(extensions)["Caffeine"].set_active(True)
press_next(extensions)
OUT["enabled"] = enabled()
''')
        self.assertEqual(out["enabled"][0], NO_OVERVIEW)
        self.assertEqual(out["enabled"], _image_default_list() + [CAFFEINE])


# ---------------------------------------------------------------------------
# The Appearance page
# ---------------------------------------------------------------------------

def _set_look(name):
    return '''
combo = next(c for c in w.THEME_COMBOS if c["name"] == %r)
IFACE.set_string("gtk-theme", combo["gtk_theme"])
IFACE.set_string("icon-theme", combo["icon_theme"])
IFACE.set_string("cursor-theme", combo["cursor_theme"])
IFACE.set_string("color-scheme", combo["color_scheme"])
UT.set_string("name", combo["shell_theme"])
''' % name


class TheAppearancePageDrawsTheLookTheMachineIsIn(unittest.TestCase):

    def test_a_first_run_draws_the_image_look(self):
        out = _run('''
OUT["drawn"] = drawn(w.build_appearance_page())
''')
        self.assertEqual(out["drawn"], ["InterGenOS"])

    def test_a_re_run_draws_the_look_chosen_before(self):
        out = _run(_set_look("Orchis Dark") + '''
OUT["drawn"] = drawn(w.build_appearance_page())
''')
        self.assertEqual(out["drawn"], ["Orchis Dark"])

    def test_choosing_the_image_look_on_that_re_run_applies_it(self):
        out = _run(_set_look("Orchis Dark") + '''
page = w.build_appearance_page()
choose(page, "InterGenOS")
OUT["gtk"] = IFACE.get_string("gtk-theme")
OUT["shell"] = UT.get_string("name")
''')
        self.assertEqual((out["gtk"], out["shell"]), ("InterGenOS", "InterGenOS"))

    def test_choosing_a_look_turns_the_user_theme_extension_on(self):
        out = _run('''
SHELL.set_strv("enabled-extensions",
               [u for u in enabled() if u != "user-theme@gnome-shell-extensions.gcampax.github.com"])
page = w.build_appearance_page()
choose(page, "Orchis Dark")
OUT["enabled"] = enabled()
''')
        self.assertIn("user-theme@gnome-shell-extensions.gcampax.github.com", out["enabled"])
        self.assertEqual(out["enabled"][0], NO_OVERVIEW)

    def test_a_machine_without_the_interface_schema_draws_no_look_chosen(self):
        out = _run('''
class _NoSchemas:
    def lookup(self, schema_id, recursive):
        return None
w.Gio.SettingsSchemaSource.get_default = staticmethod(lambda: _NoSchemas())
OUT["drawn"] = drawn(w.build_appearance_page())
''')
        self.assertEqual(out["drawn"], [])

    def test_a_machine_without_the_user_theme_schema_draws_its_look(self):
        # Without the user-theme extension's schema the shell theme cannot be
        # read (Gio.Settings.new would end the process), so the look is drawn
        # by the interface keys alone. The machine's own schemas are hidden:
        # one that ships the extension would otherwise supply it.
        without = re.sub(r'\s*<schema id="org\.gnome\.shell\.extensions\.user-theme".*?</schema>',
                         "", _SCHEMAS, flags=re.S)
        self.assertNotIn("user-theme", without)
        out = _run('''
OUT["user_theme_schema"] = Gio.SettingsSchemaSource.get_default().lookup(
    "org.gnome.shell.extensions.user-theme", True) is not None
OUT["drawn"] = drawn(w.build_appearance_page())
''', schemas_xml=without, machine_schemas=False)
        self.assertFalse(out["user_theme_schema"], "the user-theme schema is still installed for the run")
        self.assertEqual(out["drawn"], ["InterGenOS"])

    def test_a_look_that_is_no_row_draws_none_chosen(self):
        out = _run('''
IFACE.set_string("gtk-theme", "Adwaita")
IFACE.set_string("icon-theme", "Adwaita")
OUT["drawn"] = drawn(w.build_appearance_page())
''')
        self.assertEqual(out["drawn"], [])


# ---------------------------------------------------------------------------
# The Prompt page
# ---------------------------------------------------------------------------

PROMPT_SH = (REPO / "packages" / "core" / "intergenos-base-files" / "files"
             / "etc" / "profile.d" / "prompt.sh")


def _image_prompt(user, host, path):
    """What the image's prompt.sh draws for a person's account (its PS1 for a
    uid other than 0, which /etc/skel/.bashrc reaches through /etc/bashrc), as
    text: the non-printing colour sequences removed, the escapes filled in."""
    lines = PROMPT_SH.read_text().splitlines()
    ps1 = next(ln.strip() for ln in lines[lines.index("else"):]
               if ln.strip().startswith("PS1='"))
    text = re.sub(r"\\\[.*?\\\]", "", ps1[len("PS1='"):-1])
    text = text.replace("\\u", user).replace("\\H", host).replace("\\w", path)
    if "\\" in text:
        raise AssertionError("prompt.sh's PS1 holds an escape this case does not draw: " + text)
    return text


class ThePromptPageDrawsThePromptTheMachineHas(unittest.TestCase):

    def test_the_stock_example_is_the_prompt_the_image_draws(self):
        out = _run('''
for frame in walk(w.build_prompt_page()):
    if isinstance(frame, Gtk.Frame) and frame.has_css_class("transparent-group"):
        labels = [x for x in walk(frame) if isinstance(x, Gtk.Label)]
        if any(x.has_css_class("heading") and x.get_label() == "Stock" for x in labels):
            OUT["example"] = next(x.get_label() for x in labels
                                  if x.has_css_class("prompt-example-text"))
''')
        self.assertEqual(out["example"], _image_prompt("user", "intergenos", "~/projects"))

    def test_a_first_run_draws_stock(self):
        out = _run('''
OUT["drawn"] = drawn(w.build_prompt_page())
''')
        self.assertEqual(out["drawn"], ["Stock"])

    def test_a_bashrc_that_cannot_be_read_draws_no_prompt_chosen(self):
        # Bytes that are not UTF-8: the page cannot tell which prompt the
        # file starts, so it draws neither as chosen.
        out = _run('''
OUT["drawn"] = drawn(w.build_prompt_page())
''', bashrc=b"# the person's own lines\nexport NAME='caf\xe9'\n")
        self.assertEqual(out["drawn"], [])

    def test_a_re_run_after_starship_draws_starship(self):
        out = _run('''
OUT["drawn"] = drawn(w.build_prompt_page())
''', bashrc="# the person's own lines\nalias ll='ls -l'" + STARSHIP_BLOCK)
        self.assertEqual(out["drawn"], ["Starship"])

    def test_choosing_stock_on_that_re_run_takes_starship_out(self):
        out = _run('''
page = w.build_prompt_page()
choose(page, "Stock")
OUT["drawn"] = drawn(page)
''', bashrc="# the person's own lines\nalias ll='ls -l'" + STARSHIP_BLOCK)
        self.assertNotIn("starship", out["bashrc_after"])
        self.assertIn("alias ll='ls -l'", out["bashrc_after"])
        self.assertEqual(out["drawn"], ["Stock"])


# ---------------------------------------------------------------------------
# The override's comment
# ---------------------------------------------------------------------------

# The text sizes a page is drawn at: the default, the accessibility setting's
# Large Text, and half again.
TEXT_SCALES = (1.0, 1.25, 1.5)


class ThePromptPageDrawsEachExampleOnOneLine(unittest.TestCase):
    """The example beside each prompt is the prompt as a terminal draws it:
    one line, in a card sized to it."""

    def test_each_example_draws_on_one_line_at_each_text_size(self):
        out = _run(_EXAMPLES + '''
OUT["scales"] = {}
for scale in TEXT_SCALES:
    set_text_scale(scale)
    page = w.build_prompt_page()
    show(page, "Prompt at %s" % scale)
    margins(page)
    OUT["scales"][str(scale)] = [
        [x.get_label(), x.get_layout().get_line_count(), x.get_width(),
         x.get_layout().get_pixel_size()[0]]
        for x in walk(page)
        if isinstance(x, Gtk.Label) and x.has_css_class("prompt-example-text")]
'''.replace("TEXT_SCALES", repr(TEXT_SCALES)), timeout=120)
        for scale, drawn_examples in out["scales"].items():
            self.assertEqual(len(drawn_examples), 2, "at %s the page draws %d examples" % (scale, len(drawn_examples)))
            # The label's own width (margins and border aside) holds its line.
            for text, lines, width, line_width in drawn_examples:
                self.assertEqual(lines, 1, "at %s the example %r draws on %d lines" % (scale, text, lines))
                self.assertGreaterEqual(width, line_width, "at %s the example %r is cut" % (scale, text))


class EachChoicePageKeepsItsRightMarginEqualToItsLeft(unittest.TestCase):
    """Each choice page's content ends as far from the window's right edge as
    it starts from the left, at each text size: no line or card runs past the
    margin the page keeps on the left."""

    def test_the_right_margin_equals_the_left_at_each_text_size(self):
        out = _run(_EXAMPLES + '''
OUT["pages"] = {}
for scale in TEXT_SCALES:
    set_text_scale(scale)
    for title, build in (("Appearance", w.build_appearance_page), ("Layout", w.build_layout_page),
                         ("Extensions", w.build_extensions_page), ("Prompt", w.build_prompt_page)):
        page = build()
        show(page, "%s at %s" % (title, scale))
        OUT["pages"]["%s at %s" % (title, scale)] = margins(page)
'''.replace("TEXT_SCALES", repr(TEXT_SCALES)), timeout=180)
        self.assertEqual(len(out["pages"]), 4 * len(TEXT_SCALES))
        unequal = {name: m for name, m in out["pages"].items()
                   if abs(m["right"] - m["left"]) > 1.0}
        self.assertEqual(unequal, {}, "pages whose right margin is not their left")


# ---------------------------------------------------------------------------
# The defaults decided for the Welcomer's first run
# ---------------------------------------------------------------------------

PACKAGES = REPO / "packages"
BASE_FILES = PACKAGES / "core" / "intergenos-base-files" / "files"
DEFAULT_EXTENSIONS = {
    "blur-my-shell@aunetx": "Blur my Shell",
    "burn-my-windows@schneegans.github.com": "Burn My Windows",
    "CoverflowAltTab@palatis.blogspot.com": "Coverflow Alt-Tab",
    DTD: "Dash to Dock",
    "appindicatorsupport@rgcjonas.gmail.com": "AppIndicator Support",
    "bluetooth-quick-connect@bjarosze.gmail.com": "Bluetooth Quick Connect",
}


def _preset_verdict(unit):
    """What the image's systemd presets do with a unit at install: the verb of
    the first line that matches it, the preset files read in the order of
    their names (systemd.preset(5)); None when no line matches."""
    import fnmatch
    files = sorted(PACKAGES.glob("**/*.preset"), key=lambda f: f.name)
    for f in files:
        for line in f.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith(("#", ";")):
                continue
            verb, _, pattern = line.partition(" ")
            if fnmatch.fnmatchcase(unit, pattern.strip()):
                return verb
    return None


def _resolvectl_fixture(name):
    """A resolver state from test_dns_page.py, as resolvectl prints it, read
    from that file's own text (it is not imported, so the Welcomer is not
    loaded here)."""
    import ast
    tree = ast.parse((HERE / "test_dns_page.py").read_text())
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and getattr(node.targets[0], "id", None) == name):
            return json.dumps(ast.literal_eval(node.value.args[0]))
    raise AssertionError("test_dns_page.py holds no %s" % name)


class TheFirstRunDrawsTheDefaultsDecided(unittest.TestCase):
    """One case per default the Welcomer starts from (decided 2026-11-18),
    each read from the image's own settings and drawn by its page on a first
    run."""

    def test_look_intergenos(self):
        out = _run('''
OUT["drawn"] = drawn(w.build_appearance_page())
OUT["gtk_theme"] = IFACE.get_string("gtk-theme")
''')
        self.assertEqual(out["gtk_theme"], "InterGenOS")
        self.assertEqual(out["drawn"], ["InterGenOS"])

    def test_layout_gnome_top_bar_with_the_dock(self):
        out = _run('''
OUT["drawn"] = drawn(w.build_layout_page())
''')
        self.assertIn(DTD, _image_default_list())
        self.assertEqual(out["drawn"], [DOCK_ROW])

    def test_extensions_the_six_beside_the_images_own(self):
        listed = _image_default_list()
        self.assertEqual(listed[0], NO_OVERVIEW, "the image's list does not start with intergen-no-overview")
        for uuid in DEFAULT_EXTENSIONS:
            self.assertIn(uuid, listed)
        out = _run('''
page = w.build_extensions_page()
OUT["on"] = sorted(t for t, r in switches(page).items() if r.get_active())
''')
        self.assertEqual(out["on"], sorted(DEFAULT_EXTENSIONS.values()),
                         "the Extensions page's switches drawn on at a first run")

    def test_enable_services_none(self):
        units = {"printing": "cups.socket", "discovery": "avahi-daemon.service", "ssh": "sshd.service"}
        verdicts = {u: _preset_verdict(u) for u in units.values()}
        self.assertEqual(verdicts, {u: "disable" for u in units.values()},
                         "the image's presets enable a service the page offers")
        out = _run('''
STATES = %r
self_units = dict(w._SERVICE_UNITS)
w._service_enabled = lambda unit: STATES[unit] == "enable"
w._apply_service = lambda key, want_on: w.PrivilegedResult(True, 0)
page = w.build_services_page()
OUT["units"] = self_units
OUT["on"] = sorted(r.get_title() for r in walk(page) if isinstance(r, Adw.SwitchRow) and r.get_active())
OUT["switches"] = len([r for r in walk(page) if isinstance(r, Adw.SwitchRow)])
''' % verdicts)
        self.assertEqual(out["units"], units, "the page reads other units than the presets read here")
        self.assertGreaterEqual(out["switches"], 3)
        self.assertEqual(out["on"], [], "a service switch drawn on at a first run")

    def test_finding_websites_use_what_this_network_provides(self):
        shipped = [f for f in PACKAGES.glob("**/resolved.conf.d/*") if f.is_file()]
        self.assertNotIn("50-intergen-welcome-dns.conf", [f.name for f in shipped],
                         "the image ships the Welcomer's own name-server choice")
        for f in shipped + list(PACKAGES.glob("**/files/etc/systemd/resolved.conf")):
            self.assertNotRegex(f.read_text(), r"(?m)^\s*DNS\s*=", "%s sets name servers" % f)
        out = _run('''
import subprocess
FIXTURE = %r
_read = w._resolver_state
def _first_run_state(run=None, dropin_exists=None):
    return _read(run=lambda argv, **kw: subprocess.CompletedProcess(argv, 0, stdout=FIXTURE, stderr=""),
                 dropin_exists=lambda: False)
w._resolver_state = _first_run_state
page = w.build_dns_page()
OUT["chosen"] = [x.get_label() for x in walk(page) if isinstance(x, Gtk.CheckButton) and x.get_active()]
''' % _resolvectl_fixture("NETWORK_PROVIDED"))
        self.assertEqual(out["chosen"], ["Use what this network provides"])

    def test_prompt_stock(self):
        skel = (BASE_FILES / "etc" / "skel" / ".bashrc").read_bytes()
        out = _run('''
OUT["drawn"] = drawn(w.build_prompt_page())
''', bashrc=skel)
        self.assertEqual(out["drawn"], ["Stock"])
        self.assertEqual(out["bashrc_after_sha256"], hashlib.sha256(skel).hexdigest(),
                         "drawing the page changed the first run's .bashrc")


class TheOverrideCommentCountsItsList(unittest.TestCase):

    def test_the_comment_states_the_number_the_list_holds(self):
        text = OVERRIDE_91.read_text()
        stated = re.search(r"currently (\d+) enabled", text)
        self.assertIsNotNone(stated, "the comment no longer states a count")
        self.assertEqual(int(stated.group(1)), len(_image_default_list()))
