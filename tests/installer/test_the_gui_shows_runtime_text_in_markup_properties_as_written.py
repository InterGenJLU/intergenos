# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Runtime text the graphical installer gives a property that GTK or
libadwaita parses as Pango markup reaches the person as written.

Pango refuses the whole text at the first stray '&' or '<', and the widget then
shows none of it: a toast reporting an error that names '<boom>', a disk whose
model string holds an ampersand, a Wi-Fi network the person named 'Cafe & Bar'.
libadwaita 1.8 parses as markup (each measured by building the widget with the
text 'a & <b' and reading its label back): a StatusPage description; the title
and subtitle of an ActionRow, ExpanderRow and SwitchRow; the title of an
EntryRow and PasswordEntryRow; a PreferencesGroup's title and description; a
Toast's title. SpinRow (an ActionRow) and PreferencesRow (the rows' base) are
read the same way, and so is a Gtk.Label's text under set_markup or use_markup.

The census reads installer/frontend/gui by its syntax tree. Every value given
such a property is a literal without '&' or '<', a value that passes
GLib.markup_escape_text (or done.py's _as_markup) on its way - the escape's own
call, or an f-string each of whose values is one - or a value RECORDED below
with the reason its text holds neither character, or holds them as intended
markup. A new runtime value fails the case until it is escaped or recorded, a
record no census row uses fails it, and so does a markup property written in a
form the census does not read.
"""

import ast
import re
import sys
import types
from pathlib import Path
from unittest import mock

import gi

gi.require_version("Pango", "1.0")
from gi.repository import GLib, Pango  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
GUI = ROOT / "installer" / "frontend" / "gui"

MARKUP = {
    "StatusPage": {"description"},
    "ActionRow": {"title", "subtitle"}, "ExpanderRow": {"title", "subtitle"},
    "SwitchRow": {"title", "subtitle"}, "SpinRow": {"title", "subtitle"},
    "EntryRow": {"title"}, "PasswordEntryRow": {"title"}, "PreferencesRow": {"title"},
    "PreferencesGroup": {"title", "description"},
    "Toast": {"title"},
}
SETTERS = {"set_title": "title", "set_subtitle": "subtitle",
           "set_description": "description", "set_markup": "markup"}
ESCAPES = {"markup_escape_text", "_as_markup"}

#: (file, property, the value's source, its first 80 characters) -> why its
#: text holds no '&' or '<', or holds them as intended markup.
RECORDED = {
    ('installer/frontend/gui/doc_viewer.py', 'markup', 'pango_markup'):
        'built from source lines each passed through GLib.markup_escape_text before its own tags are added',
    ('installer/frontend/gui/screens/confirm.py', 'title', 'title'):
        "the row helper's callers pass literal titles",
    ('installer/frontend/gui/screens/confirm.py', 'subtitle', 'subtitle'):
        "the row helper's callers pass the literal '—'; each runtime subtitle is set later, on its own row",
    ('installer/frontend/gui/screens/confirm.py', 'subtitle', "state.hostname or '—'"):
        'a hostname validate_hostname accepted (letters, digits, hyphens)',
    ('installer/frontend/gui/screens/confirm.py', 'subtitle', "state.username or '—'"):
        "a username validate_username accepted (lowercase letters, digits, '_', '-')",
    ('installer/frontend/gui/screens/confirm.py', 'subtitle', 'f"{locale_h[\'flag\']}  {locale_h[\'primary\']}   ·   {locale_h[\'raw\']}"'):
        "locale names from locale_data's tables, which hold no '&' or '<'",
    ('installer/frontend/gui/screens/confirm.py', 'subtitle', 'f"{kb_h[\'flag\']}  {kb_h[\'primary\']}   ·   {kb_h[\'raw\']}"'):
        "keyboard names from locale_data's tables, which hold no '&' or '<'",
    ('installer/frontend/gui/screens/confirm.py', 'subtitle', 'f"{tz_h[\'flag\']}  {tz_location}   ·   {offset}   ·   {local_time}   ·   {tz_h[\'r'):
        "timezone names, a clock and an offset from locale_data, which hold no '&' or '<'",
    ('installer/frontend/gui/screens/confirm.py', 'subtitle', "state.target_disk or '(not selected)'"):
        'a block-device path the disk page accepted',
    ('installer/frontend/gui/screens/confirm.py', 'subtitle', "f'Enabled (LUKS2){tail}'"):
        'fixed option words (TPM2, FIDO2, a recovery key)',
    ('installer/frontend/gui/screens/confirm.py', 'markup', '"<span weight=\'bold\'>Review a choice below:</span> another operating system was '):
        'intended markup: a literal span, no runtime text',
    ('installer/frontend/gui/screens/confirm.py', 'subtitle', "'   ·   '.join(group_labels)"):
        "_GROUP_LABELS literals, none holding '&' or '<'",
    ('installer/frontend/gui/screens/confirm.py', 'subtitle', "'   ·   '.join(services)"):
        'fixed service words and SSH key fingerprints (base64)',
    ('installer/frontend/gui/screens/disk.py', 'markup', '"<span weight=\'bold\'>⚠   All data on this disk will be ERASED</span>"'):
        'intended markup: a literal span',
    ('installer/frontend/gui/screens/disk.py', 'title', 'disk.path'):
        'a kernel block-device path from lsblk',
    ('installer/frontend/gui/screens/disk.py', 'subtitle', 'warning'):
        'fixed passphrase-strength sentences (_luks_passphrase_strength)',
    ('installer/frontend/gui/screens/keyboard_locale.py', 'markup', 'f"<span size=\'x-large\' weight=\'bold\'>{now}</span>   <span size=\'medium\' alpha=\'6'):
        "intended markup around a clock and an offset (digits, '+', ':')",
    ('installer/frontend/gui/screens/packages.py', 'markup', 'intro_markup'):
        'intended markup: a literal intro whose angle brackets are written as entities',
    ('installer/frontend/gui/screens/packages.py', 'subtitle', "spec.get('description', '')"):
        "the group descriptions in installer/backend/packages.py, none holding '&' or '<'",
    ('installer/frontend/gui/screens/packages.py', 'markup', "'   ·   '.join(parts)"):
        'badge() spans around fixed names',
    ('installer/frontend/gui/screens/packages.py', 'title', "f'{human}  ·  Required'"):
        '_GROUP_LABELS literals',
    ('installer/frontend/gui/screens/packages.py', 'title', 'human'):
        '_GROUP_LABELS literals',
    ('installer/frontend/gui/screens/user.py', 'description', "'Optional · EFI only. Set a password here to turn enrollment on; leave it empty "):
        "joined literals without '&' or '<'",
    ('installer/frontend/gui/screens/user.py', 'markup', "'   ·   '.join(parts)"):
        'badge spans around fixed names',
    ('installer/frontend/gui/screens/user.py', 'description', 'prior_key_advisory(len(self._prior_keys))'):
        'a fixed sentence with a count',
    ('installer/frontend/gui/screens/user.py', 'title', "f'{len(self._prior_keys)} key(s) this machine already trusts'"):
        'a count in a fixed sentence',
    ('installer/frontend/gui/screens/user.py', 'subtitle', 'PRIOR_KEY_KEEP_LINE'):
        "a literal without '&' or '<'",
    ('installer/frontend/gui/screens/user.py', 'subtitle', 'warn'):
        'fixed password-strength sentences',
    ('installer/frontend/gui/screens/user.py', 'title', 'f"Created {key[\'created\']}"'):
        "a certificate date parsed from mokutil's output",
    ('installer/frontend/gui/screens/user.py', 'subtitle', "key['sha1']"):
        'a hexadecimal fingerprint',
}


def _ctor_kind(call):
    f = call.func
    if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id in ("Adw", "Gtk"):
        return f.attr
    if (isinstance(f, ast.Attribute) and f.attr == "new" and isinstance(f.value, ast.Attribute)
            and isinstance(f.value.value, ast.Name) and f.value.value.id in ("Adw", "Gtk")):
        return f.value.attr
    return None


def _is_escape(node):
    return isinstance(node, ast.Call) and (
        getattr(node.func, "attr", None) in ESCAPES or getattr(node.func, "id", None) in ESCAPES)


def _form(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return "literal markup" if any(c in node.value for c in "&<") else "literal"
    if _is_escape(node):
        return "escaped"
    if isinstance(node, ast.JoinedStr):
        values = [v.value for v in node.values if isinstance(v, ast.FormattedValue)]
        if values and all(_is_escape(v) for v in values):
            return "escaped"
    return "runtime"


def census():
    """Every value installer/frontend/gui gives a markup-parsed property:
    (file, line, widget, property, form, source)."""
    rows = []
    for path in sorted(GUI.rglob("*.py")):
        rel = str(path.relative_to(ROOT))
        module = ast.parse(path.read_text(encoding="utf-8"))
        kinds = {}
        markup_labels = set()
        for node in ast.walk(module):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and _ctor_kind(node.value):
                for target in node.targets:
                    kinds[ast.unparse(target)] = _ctor_kind(node.value)
            if (isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "set_use_markup"
                    and node.args and isinstance(node.args[0], ast.Constant) and node.args[0].value is True):
                markup_labels.add(ast.unparse(node.func.value))
        for node in ast.walk(module):
            if not isinstance(node, ast.Call):
                continue
            kind = _ctor_kind(node)
            if kind:
                props = set(MARKUP.get(kind, ()))
                if kind == "Label" and any(k.arg == "use_markup" for k in node.keywords):
                    props.add("label")
                for kw in node.keywords:
                    if kw.arg in props:
                        rows.append((rel, node.lineno, kind, kw.arg, _form(kw.value), ast.unparse(kw.value)))
                if kind == "Toast" and node.args:
                    rows.append((rel, node.lineno, kind, "title", _form(node.args[0]), ast.unparse(node.args[0])))
                continue
            f = node.func
            if isinstance(f, ast.Attribute) and node.args:
                receiver = ast.unparse(f.value)
                if f.attr == "set_label" and receiver in markup_labels:
                    rows.append((rel, node.lineno, f"Label ({receiver})", "label",
                                 _form(node.args[0]), ast.unparse(node.args[0])))
                elif f.attr in SETTERS:
                    kind = kinds.get(receiver, "?")
                    prop = SETTERS[f.attr]
                    if kind == "?" or prop in MARKUP.get(kind, ()) or f.attr == "set_markup":
                        rows.append((rel, node.lineno, f"{kind} ({receiver})", prop,
                                     _form(node.args[0]), ast.unparse(node.args[0])))
    return rows


def _key(row):
    return (row[0], row[3], row[5][:80])


def test_the_census_reads_the_sites_it_must():
    rows = census()
    sites = {(r[0], r[2], r[3]) for r in rows}
    for site in (("installer/frontend/gui/screens/_base.py", "Toast", "title"),
                 ("installer/frontend/gui/screens/confirm.py", "SwitchRow (self._dest_carry_wifi)", "subtitle"),
                 ("installer/frontend/gui/screens/disk.py", "ActionRow (row)", "subtitle"),
                 ("installer/frontend/gui/screens/done.py", "StatusPage (self._status)", "description")):
        assert site in sites, f"the census no longer reads {site}"


def test_every_runtime_text_given_a_markup_property_is_escaped_or_recorded():
    unescaped = [r for r in census()
                 if r[4] in ("runtime", "literal markup") and _key(r) not in RECORDED]
    assert unescaped == [], (
        "Pango refuses the whole text at the first '&' or '<', so the widget shows "
        "none of it; escape each value (GLib.markup_escape_text) or record why its "
        f"text holds neither: {unescaped}")


def test_every_record_names_a_value_the_census_reads():
    keys = {_key(r) for r in census() if r[4] in ("runtime", "literal markup")}
    stale = sorted(set(RECORDED) - keys)
    assert stale == [], f"records no census row uses: {stale}"


def test_no_markup_property_is_written_in_a_form_the_census_does_not_read():
    props = "|".join(sorted({p for v in MARKUP.values() for p in v} | {"label", "markup"}))
    forms = re.compile(rf"\.props\.({props})\s*=|\.set_property\(\s*['\"]({props})['\"]"
                       rf"|\.bind_property\([^)]*['\"]({props})['\"]|Gtk\.Builder")
    found = [f"{p.relative_to(ROOT)}:{n}" for p in sorted(GUI.rglob("*.py"))
             for n, line in enumerate(p.read_text(encoding="utf-8").split("\n"), 1) if forms.search(line)]
    found += [str(p.relative_to(ROOT)) for p in sorted(GUI.rglob("*")) if p.suffix in (".ui", ".blp")]
    assert found == [], f"markup properties written where the census cannot read them: {found}"


class _RecordingToast:
    def __init__(self, title=None, timeout=None):
        self.title = title


class _Overlay:
    def __init__(self):
        self.toasts = []

    def add_toast(self, toast):
        self.toasts.append(toast)


def _tolerant_gi_module(name, **fixed):
    module = types.ModuleType(name)
    for attr, value in fixed.items():
        setattr(module, attr, value)
    module.__getattr__ = lambda attr: mock.MagicMock(name=f"{name}.{attr}")
    return module


def _import_base():
    """screens._base imported fresh with Adw and Gtk stubbed (a Toast that
    records its title) and the real GLib, dropped from the module cache again."""
    gi_stub = types.ModuleType("gi")
    repository = types.ModuleType("gi.repository")
    repository.Adw = _tolerant_gi_module("Adw", Toast=_RecordingToast,
                                         NavigationPage=type("NavigationPage", (), {}))
    repository.Gtk = _tolerant_gi_module("Gtk")
    repository.GLib = GLib
    gi_stub.repository = repository
    name = "installer.frontend.gui.screens._base"
    for m in [m for m in sys.modules if m.startswith("installer.frontend.gui.screens")]:
        sys.modules.pop(m, None)
    with mock.patch.dict(sys.modules, {"gi": gi_stub, "gi.repository": repository}):
        import installer.frontend.gui.screens._base as base_module
        sys.modules.pop(name, None)
    return base_module


def _shown(markup):
    """The text a label shows for this markup; Pango's refusal fails the case."""
    _ok, _attrs, text, _accel = Pango.parse_markup(markup, -1, "\0")
    return text


def test_a_toast_shows_an_error_text_as_written():
    base = _import_base()
    window = types.SimpleNamespace(toast_overlay=_Overlay())
    text = "Could not read the disk table: <boom> & co (lsblk exited 32)"
    base._toast(window, text)
    (toast,) = window.toast_overlay.toasts
    assert _shown(toast.title) == text
