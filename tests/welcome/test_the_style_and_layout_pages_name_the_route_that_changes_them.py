"""The style and layout pages name the route that changes what they set.

A style the appearance page applies writes the GTK theme, the icon theme, the
cursor theme, the colour scheme and the shell theme; a layout the layout page
applies turns three shell extensions on or off. GNOME Settings writes the
colour scheme alone of those (its Appearance panel), and none of its panels
writes the GTK, icon or cursor theme or the enabled-extensions list, so a page
that says its choice "can be changed anytime in Settings" sends the person to
a panel that cannot change it. Re-running the Welcomer, from the app-grid
entry its package installs, draws both pages again over the machine's state
and applies a new choice: that is the route the two pages name.

  1. The two pages, built for real by the choice-page cases' own harness (a
     private display, real GSettings on the in-memory backend), name
     re-running this welcomer as the way to change their choice, and no label
     on either names Settings.
  2. Every string of the Welcomer that names Settings is one the table below
     reads, and none of them is built by the style or layout page: the
     printing row (Settings' printer panel adds and manages printers) and the
     closing page (which names re-running this welcomer first, beside the
     apps the person's other choices are changed in). A new string that names
     Settings fails here until it is read and added to the table.
"""
import ast
import importlib.util
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
SCRIPT = REPO / "assets" / "intergen-welcome" / "intergen-welcome.py"

_cspec = importlib.util.spec_from_file_location(
    "welcome_choice_pages", HERE / "test_the_choice_pages_draw_the_machine_state.py")
_choice = importlib.util.module_from_spec(_cspec)
_cspec.loader.exec_module(_choice)

NAMES_SETTINGS = re.compile(r"\bSettings\b")
THE_ROUTE = "re-running this welcomer"
PAGES = {"appearance": "build_appearance_page", "layout": "build_layout_page"}

# Each string of the Welcomer that names Settings, by the function that builds
# it, with the words that make its route one Settings has.
READ = {
    "build_services_page": "manage printers in Settings",
    "build_done_page": "re-run this welcomer, or use Settings",
}


def _strings_naming_settings():
    """(function, line, text) of every string constant in the Welcomer that
    names Settings, docstrings left out; a function nested in another is read
    as part of the top-level function that holds it."""
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            first = node.body[0] if node.body else None
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)):
                docstrings.add(id(first.value))
    found = []
    for top in tree.body:
        owner = getattr(top, "name", "<module>")
        for node in ast.walk(top):
            if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and id(node) not in docstrings and NAMES_SETTINGS.search(node.value)):
                found.append((owner, node.lineno, node.value))
    return found


class TheStyleAndLayoutPagesNameTheRouteThatWorks(unittest.TestCase):

    def test_each_page_names_re_running_this_welcomer_and_never_settings(self):
        out = _choice._run('''
OUT["labels"] = {}
for name, build in %r.items():
    page = getattr(w, build)()
    OUT["labels"][name] = [x.get_label() for x in walk(page) if isinstance(x, Gtk.Label)]
''' % (PAGES,))
        for name in PAGES:
            labels = out["labels"][name]
            self.assertTrue(labels, "the %s page drew no label" % name)
            self.assertEqual([t for t in labels if NAMES_SETTINGS.search(t)], [],
                             "the %s page names Settings, which cannot change its choice" % name)
            self.assertTrue(any(THE_ROUTE in t for t in labels),
                            "the %s page does not name re-running this welcomer as the way to "
                            "change its choice: %r" % (name, labels))

    def test_every_string_that_names_settings_is_read_and_none_is_on_these_pages(self):
        found = _strings_naming_settings()
        self.assertTrue(found, "the census found no string naming Settings; it reads nothing")
        unread = [(owner, line, text) for owner, line, text in found
                  if owner not in READ or READ[owner] not in text]
        self.assertEqual(unread, [], "a Welcomer string names Settings that this file has not read")
        self.assertEqual(sorted(set(READ) & set(PAGES.values())), [],
                         "the table reads a string of the style or layout page as a route Settings has")
