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
Measured the same way with '<b>x</b>' as a second text, a Banner's title and a
ComboRow's title and subtitle show their text as written: the widget's own
use-markup reads False, and they parse markup only once set_use_markup(True) is
called on the widget (PLAIN below).

The census reads installer/frontend/gui by its syntax tree. Every value given
such a property is a literal without '&' or '<', a value that passes
GLib.markup_escape_text (or done.py's _as_markup) on its way - the escape's own
call, or an f-string each of whose values is one - or a value RECORDED below
with the reason its text holds neither character, or holds them as intended
markup. A row whose widget is set plain by set_use_markup(False), a direct
statement of the function that builds it, shows its text as written and is
recorded as plain (PLAIN_ROWS). A widget built with a use_markup keyword other than
False and bound to a name parses markup in every later setter on that name, as
set_use_markup(True) makes it. A new runtime value fails the case until it is
escaped or recorded, a record no census row uses fails it, a recorded source
that holds either character fails it, and so does a markup property, or the
use-markup switch itself, written in a form the census does not read.
"""

import ast
import base64
import collections
import re
import struct
import sys
import types
from pathlib import Path
from unittest import mock

import gi
import pytest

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
#: Shown as written unless set_use_markup(True) is called on the widget (measured on libadwaita 1.8.4: each kind
#: built with 'a & <b' and with '<b>x</b>' and every label read back; the widget's own use-markup reads False).
PLAIN = {"Banner": {"title"}, "ComboRow": {"title", "subtitle"}}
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
    ('installer/frontend/gui/screens/confirm.py', 'subtitle', "'Queued — ' + mok_first_boot_line(state.secure_boot_enabled)"):
        'fixed first-boot sentences for the three Secure Boot states',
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
    ('installer/frontend/gui/screens/packages.py', 'markup', "'   ·   '.join(parts)"):
        'badge() spans around fixed names',
    ('installer/frontend/gui/screens/user.py', 'description', '_mok_group_description(_secure_boot_state())'):
        "fixed enrollment and firmware-authority sentences without '&' or '<'",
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
    ('installer/frontend/gui/screens/user.py', 'description', '_USER_GROUP_TEXT'):
        "a literal without '&' or '<'",
    ('installer/frontend/gui/screens/user.py', 'description', '_USER_GROUP_TEXT + typing_layout_note(state.keymap)'):
        "that literal and a fixed sentence without '&' or '<'",
}

#: (file, property, the value's source, its first 80 characters) -> why the row shows it as written: its widget is set
#: plain by set_use_markup(False), a direct statement of the function that builds the row.
PLAIN_ROWS = {
    ('installer/frontend/gui/screens/packages.py', 'title', "f'{human}  ·  Required'"):
        'the group row is set plain by row.set_use_markup(False) in _build_group_switch',
    ('installer/frontend/gui/screens/packages.py', 'title', 'human'):
        'the group row is set plain by row.set_use_markup(False) in _build_group_switch',
    ('installer/frontend/gui/screens/packages.py', 'subtitle', "spec.get('description', '')"):
        "the group row is set plain by row.set_use_markup(False) in _build_group_switch; the Extras description "
        "holds '&' and is shown as written",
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


def _bound_names(node):
    """The names a node binds: assignment, loop, with and walrus targets."""
    targets = []
    if isinstance(node, ast.Assign):
        targets = node.targets
    elif isinstance(node, (ast.AnnAssign, ast.AugAssign, ast.For, ast.AsyncFor, ast.NamedExpr)):
        targets = [node.target]
    elif isinstance(node, ast.withitem) and node.optional_vars is not None:
        targets = [node.optional_vars]
    return [ast.unparse(target) for target in targets]


def _markup_ctor_names(node):
    """The names a node binds to a widget constructor whose use_markup keyword is anything but False (an assignment,
    an annotated assignment or a walrus): every later setter on such a name parses markup, as set_use_markup(True)
    makes it."""
    if isinstance(node, ast.Assign):
        targets, value = node.targets, node.value
    elif isinstance(node, (ast.AnnAssign, ast.NamedExpr)):
        targets, value = [node.target], node.value
    else:
        return set()
    if not (isinstance(value, ast.Call) and _ctor_kind(value)):
        return set()
    use = [k.value for k in value.keywords if k.arg == "use_markup"]
    if not use or (isinstance(use[0], ast.Constant) and use[0].value is False):
        return set()
    return {ast.unparse(target) for target in targets}


def _plain_setter_calls(module):
    """The setter calls on a widget set plain by set_use_markup(False), when that call is a direct statement of the
    function's body and the function binds the widget's name at most once (nested functions are not followed)."""
    found = set()
    for func in [n for n in ast.walk(module) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        inner, stack = [], list(ast.iter_child_nodes(func))
        while stack:
            node = stack.pop()
            inner.append(node)
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                stack.extend(ast.iter_child_nodes(node))
        bound = collections.Counter(name for node in inner for name in _bound_names(node))
        for stmt in func.body:
            call = stmt.value if isinstance(stmt, ast.Expr) else None
            if not (isinstance(call, ast.Call) and getattr(call.func, "attr", None) == "set_use_markup" and call.args
                    and isinstance(call.args[0], ast.Constant) and call.args[0].value is False):
                continue
            receiver = ast.unparse(call.func.value)
            if bound[receiver] <= 1:
                found |= {id(n) for n in inner if isinstance(n, ast.Call) and getattr(n.func, "attr", None) in SETTERS
                          and n.func.attr != "set_markup" and ast.unparse(n.func.value) == receiver}
    return found


def census(with_nodes=False):
    """Every value installer/frontend/gui gives a markup-parsed property, and every value it gives a property that
    shows its text as written by its widget's use-markup: (file, line, widget, property, form, source), and the
    value's node when asked."""
    rows = []
    for path in sorted(GUI.rglob("*.py")):
        rel = str(path.relative_to(ROOT))
        module = ast.parse(path.read_text(encoding="utf-8"))
        kinds = collections.defaultdict(set)  # every kind the module builds under a name
        markup_on = set()
        for node in ast.walk(module):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and _ctor_kind(node.value):
                for target in node.targets:
                    kinds[ast.unparse(target)].add(_ctor_kind(node.value))
            if (isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "set_use_markup" and node.args
                    and not (isinstance(node.args[0], ast.Constant) and node.args[0].value is False)):
                markup_on.add(ast.unparse(node.func.value))
            markup_on |= _markup_ctor_names(node)
        plain_calls = _plain_setter_calls(module)

        def add(line, widget, prop, form, value):
            rows.append((rel, line, widget, prop, form, ast.unparse(value)) + ((value,) if with_nodes else ()))

        for node in ast.walk(module):
            if not isinstance(node, ast.Call):
                continue
            kind = _ctor_kind(node)
            if kind:
                props = set(MARKUP.get(kind, ()))
                plain = set(PLAIN.get(kind, ()))
                use = [k.value for k in node.keywords if k.arg == "use_markup"]
                if kind == "Label" and use:
                    props.add("label")
                if plain and use and not (isinstance(use[0], ast.Constant) and use[0].value is False):
                    props |= plain
                for kw in node.keywords:
                    if kw.arg in props:
                        add(node.lineno, kind, kw.arg, _form(kw.value), kw.value)
                    elif kw.arg in plain:
                        add(node.lineno, kind, kw.arg, f"plain ({kind} default)", kw.value)
                if kind == "Toast" and node.args:
                    add(node.lineno, kind, "title", _form(node.args[0]), node.args[0])
                continue
            f = node.func
            if isinstance(f, ast.Attribute) and node.args:
                receiver = ast.unparse(f.value)
                if f.attr == "set_label" and receiver in markup_on:
                    add(node.lineno, f"Label ({receiver})", "label", _form(node.args[0]), node.args[0])
                elif f.attr in SETTERS:
                    # a name the module builds as more than one kind: the property parses where any of them parses it
                    built = kinds.get(receiver, set())
                    kind = "/".join(sorted(built)) or "?"
                    prop = SETTERS[f.attr]
                    widget = f"{kind} ({receiver})"
                    parses = (not built or f.attr == "set_markup" or any(prop in MARKUP.get(k, ()) for k in built)
                              or (receiver in markup_on and any(prop in PLAIN.get(k, ()) for k in built)))
                    if (f.attr != "set_markup" and built and receiver not in markup_on
                            and all(prop in PLAIN.get(k, ()) for k in built)):
                        add(node.lineno, widget, prop, f"plain ({kind} default)", node.args[0])
                    elif id(node) in plain_calls:
                        add(node.lineno, widget, prop, "plain (set_use_markup(False))", node.args[0])
                    elif parses:
                        add(node.lineno, widget, prop, _form(node.args[0]), node.args[0])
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


def test_every_plain_row_is_recorded_and_every_plain_record_is_read():
    rows = census()
    plain = {_key(r) for r in rows if r[4] == "plain (set_use_markup(False))"}
    assert plain == set(PLAIN_ROWS), (
        f"rows set plain that are not recorded: {sorted(plain - set(PLAIN_ROWS))}; "
        f"records no plain row uses: {sorted(set(PLAIN_ROWS) - plain)}")
    # each site by its file, its widget's name, the property and the form: the text it is given may change
    read = {(r[0], r[2].rsplit(" (", 1)[-1][:-1], r[3], r[4]) for r in rows}
    for site in (("installer/frontend/gui/screens/packages.py", "row", "subtitle", "plain (set_use_markup(False))"),
                 ("installer/frontend/gui/screens/keyboard_locale.py", "self._locale_row", "title",
                  "plain (ComboRow default)")):
        assert site in read, f"the census no longer reads {site}"


CONFIRM = "installer/frontend/gui/screens/confirm.py"
DISK = "installer/frontend/gui/screens/disk.py"
USER = "installer/frontend/gui/screens/user.py"


def _module(rel):
    return ast.parse((ROOT / rel).read_text(encoding="utf-8"))


def _strings(node):
    """Every string constant under the node, an f-string's literal parts included."""
    return [n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def _function(rel, name):
    found = [n for n in ast.walk(_module(rel)) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
             and n.name == name]
    assert len(found) == 1, f"{rel}: {len(found)} functions named {name}"
    return found[0]


def _module_literal(rel, name):
    found = [ast.literal_eval(n.value) for n in _module(rel).body
             if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == name for t in n.targets)]
    assert len(found) == 1, f"{rel}: {len(found)} module assignments of {name}"
    return found[0]


def _arg_strings(func, receiver, setter):
    """The string constants of every argument the function passes <receiver>.<setter>()."""
    found = [s for n in ast.walk(func) if isinstance(n, ast.Call) and getattr(n.func, "attr", None) == setter
             and ast.unparse(n.func.value) == receiver for a in n.args for s in _strings(a)]
    assert found, f"{func.name} passes {receiver}.{setter} no string"
    return found


def _built_from(func, names):
    """The string constants of the statements that build the named locals: their assignments and their appends."""
    found = []
    for node in ast.walk(func):
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if node.value is not None and any(getattr(t, "id", None) in names for t in targets):
                found += _strings(node.value)
        elif (isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "append"
              and getattr(node.func.value, "id", None) in names):
            found += [s for a in node.args for s in _strings(a)]
    assert found, f"{func.name} builds none of {sorted(names)}"
    return found


def _ed25519_line():
    blob = b"".join(struct.pack(">I", len(part)) + part for part in (b"ssh-ed25519", bytes(range(32))))
    return "ssh-ed25519 " + base64.b64encode(blob).decode("ascii") + " a test key"


def _mok_descriptions():
    """Read the rendered descriptions over every firmware state, without probing firmware."""
    from installer.backend import secureboot
    from installer.frontend.gui.screens import user as user_screen

    authorities = [None] + [{"2011": old, "2023": new}
                            for old in (False, True) for new in (False, True)]
    descriptions = []
    for authority in authorities:
        with mock.patch.object(secureboot, "microsoft_uefi_ca_state", return_value=authority):
            descriptions.extend(user_screen._mok_group_description(state)
                                for state in (True, False, None))
    return descriptions


def test_the_recorded_sources_hold_neither_character():
    """Each record whose reason names text the installer holds itself is read for either character: the language,
    keyboard and timezone names locale_data gives over this machine's tables, the software row's group names, the
    words the encryption and services rows are built from (a key's fingerprint through the parser itself), the
    strength sentences, the MOK group's description and the prior-key sentences; the hostname and username
    validators refuse either character. A value the person's machine supplies (a kernel block-device path, mokutil's
    dates and fingerprints) is not read here."""
    from installer.backend import _validators, mok_guidance, sshkeys
    from installer.backend.packages import GROUPS
    from installer.frontend.gui import locale_data as ld

    locales, layouts, zones = ld.list_locales(), ld.list_keyboard_layouts(), sorted(ld._load_zone1970())
    assert len(locales) > 100 and len(layouts) > 50 and len(zones) > 100, (
        f"locale_data read {len(locales)} locales, {len(layouts)} layouts and {len(zones)} zones on this machine")
    on_load, build_body = _function(CONFIRM, "on_load"), _function(USER, "_build_body")
    keys = sshkeys.parse(_ed25519_line()).accepted
    assert len(keys) == 1
    found = {
        # the values the region rows' f-strings read, each over every entry this machine's tables hold
        "the language row": " ".join(ld.humanize_locale(name)[k] for name in locales for k in ("flag", "primary", "raw")),
        "the keyboard row": " ".join(ld.humanize_keyboard(code)[k] for code, _d in layouts
                                     for k in ("flag", "primary", "raw")),
        "the timezone row": " ".join(v for tz in zones for v in (
            *(ld.humanize_timezone(tz)[k] for k in ("flag", "city", "country_name", "raw")),
            ld.format_offset(tz), ld.format_local_time(tz))),
        "the software row's _GROUP_LABELS": " ".join(_module_literal(CONFIRM, "_GROUP_LABELS").values()),
        "the software row's GROUPS names": " ".join(GROUPS),
        "the encryption row's words": " ".join(_built_from(on_load, {"extras", "tail"})
                                               + _arg_strings(on_load, "self._dest_encryption", "set_subtitle")),
        "the services row's words": " ".join(_built_from(on_load, {"services", "ssh_str"})
                                             + _arg_strings(on_load, "self._sw_services", "set_subtitle")),
        "a key's fingerprint": keys[0].fingerprint,
        "_luks_passphrase_strength": " ".join(_strings(_function(DISK, "_luks_passphrase_strength"))),
        "_password_strength_warning": " ".join(_strings(_function(USER, "_password_strength_warning"))),
        "the MOK group's description": " ".join(_mok_descriptions()),
        "the MOK first-boot line": " ".join(mok_guidance.mok_first_boot_line(state)
                                          for state in (True, False, None)),
        "PRIOR_KEY_KEEP_LINE": mok_guidance.PRIOR_KEY_KEEP_LINE,
        "prior_key_advisory": " ".join(mok_guidance.prior_key_advisory(n) for n in range(1, 6)),
        "the prior-key listing's title": " ".join(_arg_strings(build_body, "listing", "set_title")),
    }
    assert all(found.values()), [name for name, text in found.items() if not text]
    holding = sorted(name for name, text in found.items() if set(text) & set("&<"))
    assert holding == [], f"a recorded source holds '&' or '<': {holding}"
    for validate in (_validators.validate_hostname, _validators.validate_username):
        for value in ("cafe&bar", "cafe<bar"):
            assert validate(value) is not None, f"{validate.__name__} accepts {value!r}"


@pytest.mark.parametrize("character", ["&", "<"])
@pytest.mark.parametrize("producer", ["mok_first_boot_line", "firmware_ca_line"])
def test_the_recorded_mok_sources_reject_markup_characters(producer, character):
    from installer.frontend.gui.screens import user as user_screen

    with mock.patch.object(user_screen, producer, return_value=f"a {character} b"):
        with pytest.raises(AssertionError, match="a recorded source holds"):
            test_the_recorded_sources_hold_neither_character()


def test_no_markup_property_is_written_in_a_form_the_census_does_not_read():
    props = "|".join(sorted({p for v in (*MARKUP.values(), *PLAIN.values()) for p in v}
                            | {"label", "markup", "use_markup", "use-markup"}))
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
