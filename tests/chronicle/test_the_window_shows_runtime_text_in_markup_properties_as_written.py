# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Runtime text the Chronicle window gives a property that GTK or libadwaita
parses as Pango markup reaches the person as written.

Pango refuses the whole text at the first stray '&' or '<', and the widget then
shows none of it: an engine error that quotes '<store>', a backup drive whose
label holds an ampersand, the setup page's own placeholder '<mountpoint>' for a
volume that is not mounted. libadwaita 1.8 parses as markup (each measured by
building the widget with the text 'a & <b' and reading its label back): the
title and subtitle of an ActionRow, ExpanderRow and SwitchRow; the title of an
EntryRow and PasswordEntryRow; a PreferencesGroup's title and description; a
StatusPage description; a Toast's title. SpinRow (an ActionRow) and
PreferencesRow (the rows' base) are read the same way, and so is a Gtk.Label's
text under set_markup or use_markup.

The census reads the chronicle package by its syntax tree. Every value given
such a property is a literal without '&' or '<', a value that passes
GLib.markup_escape_text on its way - the escape's own call, or an f-string each
of whose values is one - or a value RECORDED below, by its function, widget,
property and source, with the reason its text holds neither character. A new
runtime value fails the case until it is escaped or recorded, a record no
census row uses fails it, and so does a markup property written in a form the
census does not read. Each escaped value is also fired through the window's own
method with a text holding both characters, and what the widget shows is read
back through Pango.
"""

import ast
import re
import types
from pathlib import Path
from unittest import mock

import gi
import pytest

gi.require_version("Pango", "1.0")
from gi.repository import Pango  # noqa: E402

from chronicle import enumerate as _enumerate  # noqa: E402
from chronicle import gui as _gui  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CHRONICLE = ROOT / "assets" / "intergenos-backup" / "chronicle"
GUI = "assets/intergenos-backup/chronicle/gui.py"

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
ESCAPES = {"markup_escape_text"}

_COPY = "protection.py copy (the module holds no '&' or '<' anywhere)"

#: (file, function, widget, property, the value's source, its first 80
#: characters) -> why its text holds no '&' or '<'. Every reason names text the
#: package writes itself; text from outside it (an error, a reason, a mount
#: point, a device or filesystem name) is escaped instead.
RECORDED = {
    (GUI, '_overview_page', 'ActionRow', 'title', 'label'):
        'the two literal (label, layer) pairs the loop reads',
    (GUI, '_verdict_row', 'ActionRow', 'title', 'text'):
        "protection.py copy formatted with _ts_verdict's time and short_version_note's layer names and counts",
    (GUI, '_add_status_rows', 'ActionRow', 'subtitle', '_human(free)'):
        'a size: digits and a unit',
    (GUI, '_add_status_rows', 'ActionRow', 'title', "f'Last {layer}'"):
        "the engine's layer names (paths.LAYERS)",
    (GUI, '_add_status_rows', 'ActionRow', 'subtitle', '_ts(w)'):
        "a timestamp, or 'never'",
    (GUI, '_add_status_rows', 'ActionRow', 'subtitle',
     'f"system clock moved backward at sequence {ev[\'at_sequence\']}"'):
        "a fixed sentence with the event's sequence number",
    (GUI, '_add_status_rows', 'ActionRow', 'title', "_RETENTION_TITLES.get(ev.get('kind'), 'Retention notice')"):
        '_RETENTION_TITLES literals or the literal fallback',
    (GUI, '_add_service_down_rows', 'ActionRow', 'subtitle', "_protection.COPY['card.meaning']"): _COPY,
    (GUI, '_add_service_down_rows', 'ActionRow', 'subtitle', "_protection.COPY['card.existing']"): _COPY,
    (GUI, '_add_service_down_rows', 'ExpanderRow', 'title', "_protection.COPY['expander.technical']"): _COPY,
    (GUI, '_add_service_down_rows', 'ActionRow', 'title', '_protection.SERVICE_UNIT'): _COPY,
    (GUI, '_add_service_down_rows', 'ActionRow', 'subtitle', "' '.join(_protection.START_ARGV)"): _COPY,
    (GUI, '_add_no_access_rows', 'ActionRow', 'subtitle', "_protection.COPY['card.existing']"): _COPY,
    (GUI, '_add_no_access_rows', 'ActionRow', 'subtitle', "_protection.COPY['no_access.remedy']"): _COPY,
    (GUI, '_add_no_access_rows', 'ExpanderRow', 'title', "_protection.COPY['expander.technical']"): _COPY,
    (GUI, '_add_no_access_rows', 'ActionRow', 'title', 'str(_paths.SOCKET_PATH)'):
        "the engine socket's fixed path (paths.py)",
    (GUI, '_add_no_access_rows', 'ActionRow', 'subtitle', "f'group {_protection.ENGINE_GROUP}, mode 0660'"):
        "protection.py's group name in a fixed sentence",
    (GUI, '_reload_timeline', 'ActionRow', 'title', "_protection.COPY['verdict.no_access']"): _COPY,
    (GUI, '_reload_timeline', 'ActionRow', 'subtitle', "_protection.COPY['no_access.remedy']"): _COPY,
    (GUI, '_reload_timeline', 'ActionRow', 'title', "_protection.COPY['verdict.service_down']"): _COPY,
    (GUI, '_reload_timeline', 'ActionRow', 'title', "_ts(v['wall_clock'])"):
        'a timestamp',
    (GUI, '_reload_targets', 'ActionRow', 'title', "_protection.COPY['verdict.no_access']"): _COPY,
    (GUI, '_reload_targets', 'ActionRow', 'subtitle', "_protection.COPY['no_access.remedy']"): _COPY,
    (GUI, '_reload_targets', 'ActionRow', 'title', "_protection.COPY['verdict.service_down']"): _COPY,
    (GUI, '_reload_targets', 'ExpanderRow', 'subtitle', "c['protection_text']"):
        "enumerate.py's _PROTECTION_TEXT literals",
    (GUI, '_add_remediation_row', 'ActionRow', 'title', "opt['action']"):
        "the remediation options' literal action names (enumerate.py _non_posix_remediation)",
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


def _calls(module):
    """(the enclosing function's name, call) for every call in the module."""
    found = []

    def visit(node, owner):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.Call):
                found.append((owner, child))
            inner = child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else owner
            visit(child, inner)

    visit(module, "<module>")
    return found


def census():
    """Every value the chronicle package gives a markup-parsed property:
    (file, line, function, widget, property, form, source)."""
    rows = []
    for path in sorted(CHRONICLE.rglob("*.py")):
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
        for owner, node in _calls(module):
            kind = _ctor_kind(node)
            if kind:
                props = set(MARKUP.get(kind, ()))
                if kind == "Label" and any(k.arg == "use_markup" for k in node.keywords):
                    props.add("label")
                for kw in node.keywords:
                    if kw.arg in props:
                        rows.append((rel, node.lineno, owner, kind, kw.arg, _form(kw.value), ast.unparse(kw.value)))
                if kind == "Toast" and node.args:
                    rows.append((rel, node.lineno, owner, kind, "title", _form(node.args[0]),
                                 ast.unparse(node.args[0])))
                continue
            f = node.func
            if isinstance(f, ast.Attribute) and node.args:
                receiver = ast.unparse(f.value)
                if f.attr == "set_label" and receiver in markup_labels:
                    rows.append((rel, node.lineno, owner, f"Label ({receiver})", "label",
                                 _form(node.args[0]), ast.unparse(node.args[0])))
                elif f.attr in SETTERS:
                    kind = kinds.get(receiver, "?")
                    prop = SETTERS[f.attr]
                    if kind == "?" or prop in MARKUP.get(kind, ()) or f.attr == "set_markup":
                        rows.append((rel, node.lineno, owner, f"{kind} ({receiver})", prop,
                                     _form(node.args[0]), ast.unparse(node.args[0])))
    return rows


def _key(row):
    return (row[0], row[2], row[3], row[4], row[6][:80])


def test_the_census_reads_the_sites_it_must():
    sites = {(r[0], r[2], r[3], r[4]) for r in census()}
    for site in ((GUI, "_toast", "Toast", "title"),
                 (GUI, "_add_status_rows", "ActionRow", "subtitle"),
                 (GUI, "_add_adopt_row", "ActionRow", "subtitle"),
                 (GUI, "_reload_targets", "ExpanderRow", "title")):
        assert site in sites, f"the census no longer reads {site}"


def test_every_runtime_text_given_a_markup_property_is_escaped_or_recorded():
    unescaped = [r for r in census()
                 if r[5] in ("runtime", "literal markup") and _key(r) not in RECORDED]
    assert unescaped == [], (
        "Pango refuses the whole text at the first '&' or '<', so the widget shows "
        "none of it; escape each value (GLib.markup_escape_text) or record why its "
        f"text holds neither: {unescaped}")


def test_every_record_names_a_value_the_census_reads():
    keys = {_key(r) for r in census() if r[5] in ("runtime", "literal markup")}
    stale = sorted(set(RECORDED) - keys)
    assert stale == [], f"records no census row uses: {stale}"


def test_the_recorded_sources_hold_neither_character():
    found = {"protection.py": (CHRONICLE / "protection.py").read_text(encoding="utf-8"),
             "SOCKET_PATH": str(_gui._paths.SOCKET_PATH),
             "LAYERS": " ".join(_gui._paths.LAYERS),
             "_RETENTION_TITLES": " ".join(_gui._RETENTION_TITLES.values()),
             "_PROTECTION_TEXT": " ".join(_enumerate._PROTECTION_TEXT.values())}
    for fstype in sorted(_enumerate.NON_POSIX_FSTYPES) + ["unknown-type"]:
        for gparted in (True, False):
            options = _enumerate._non_posix_remediation(fstype, gparted)["options"]
            found[f"remediation {fstype} {gparted}"] = " ".join(o["action"] for o in options)
    assert len(found) > 5 and all(found.values())
    holding = sorted(name for name, text in found.items() if set(text) & set("&<"))
    assert holding == [], f"a recorded source holds '&' or '<': {holding}"


def test_no_markup_property_is_written_in_a_form_the_census_does_not_read():
    props = "|".join(sorted({p for v in MARKUP.values() for p in v} | {"label", "markup"}))
    forms = re.compile(rf"\.props\.({props})\s*=|\.set_property\(\s*['\"]({props})['\"]"
                       rf"|\.bind_property\([^)]*['\"]({props})['\"]|Gtk\.Builder")
    found = [f"{p.relative_to(ROOT)}:{n}" for p in sorted(CHRONICLE.rglob("*.py"))
             for n, line in enumerate(p.read_text(encoding="utf-8").split("\n"), 1) if forms.search(line)]
    found += [str(p.relative_to(ROOT)) for p in sorted(CHRONICLE.rglob("*")) if p.suffix in (".ui", ".blp")]
    assert found == [], f"markup properties written where the census cannot read them: {found}"


# -- each escaped value, fired through the window's own method -------------

class _Widget:
    """A stand-in row or toast: keeps its constructor's keywords and the rows
    added to it; every other method is a no-op."""

    def __init__(self, *args, **props):
        self.given = props
        self.rows = []

    @classmethod
    def new(cls, title):
        return cls(title=title)

    def add_row(self, row):
        self.rows.append(row)

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


class _Overlay:
    def __init__(self):
        self.toasts = []

    def add_toast(self, toast):
        self.toasts.append(toast)


class _Engine:
    """Answers each verb with a value, or raises the exception it was given."""

    def __init__(self, up=True, **answers):
        self.up, self.answers = up, answers

    def available(self):
        return self.up

    def call(self, verb, **args):
        answer = self.answers[verb.replace("-", "_")]
        if isinstance(answer, BaseException):
            raise answer
        return answer


class _Window:
    """ChronicleWindow's own methods, bound to a stand-in that keeps what each
    page adds; Adw's rows and toast are _Widget, Gtk a mock, GLib the real one."""

    def __init__(self, engine):
        self.engine = engine
        self.toasts = _Overlay()
        self._banner = mock.MagicMock(name="banner")
        self._capture_buttons = []
        self._start_failure = None
        self._status_group, self._status_rows = mock.MagicMock(name="status"), []
        self._versions_group, self._version_rows = mock.MagicMock(name="versions"), []
        self._targets_group, self._target_rows = mock.MagicMock(name="targets"), []
        self._targets_group_added = True
        self._layer_drop = mock.MagicMock(name="layer", **{"get_selected.return_value": 0})

    def __getattr__(self, name):
        return types.MethodType(getattr(_gui.ChronicleWindow, name), self)


@pytest.fixture
def window():
    adw = types.SimpleNamespace(ActionRow=_Widget, ExpanderRow=_Widget, Toast=_Widget)
    with mock.patch.object(_gui, "Adw", adw), mock.patch.object(_gui, "Gtk", mock.MagicMock(name="Gtk")):
        yield _Window


def _shown(markup):
    """The text a label shows for this markup; Pango's refusal fails the case."""
    _ok, _attrs, text, _accel = Pango.parse_markup(markup, -1, "\0")
    return text


def _rows(rows):
    return {r.given["title"]: r for r in rows if isinstance(r, _Widget)}


MOUNT = "/run/media/person/Photos & <Scans>"
REFUSAL = f"the backup target's store {MOUNT}/ChronicleBackups is refused: <writable by another account>"


def _toast_from_a_caller(w):
    w.engine.answers["unpin"] = RuntimeError(REFUSAL)
    w._on_pin_clicked(None, "v1", True)
    (toast,) = w.toasts.toasts
    return toast.given["title"], REFUSAL


def _toast(w):
    w._toast("Capture failed: <boom> & co")
    (toast,) = w.toasts.toasts
    return toast.given["title"], "Capture failed: <boom> & co"


def _engine_error_on_the_status_card(w):
    w.engine.answers["status"] = RuntimeError("status: <state.json> & its lock are unreadable")
    w._refresh_overview()
    return _rows(w._status_rows)["Engine error"].given["subtitle"], "status: <state.json> & its lock are unreadable"


def _status(w, **status):
    w._add_status_rows(status)
    return _rows(w._status_rows)


def _refused_target(w):
    rows = _status(w, target={"mountpoint": MOUNT, "class": "directory"}, target_refused=REFUSAL)
    return rows["Target"].given["subtitle"], f"{MOUNT} (directory) — refused: {REFUSAL}"


def _attached_target(w):
    rows = _status(w, target={"mountpoint": MOUNT, "class": "whole-volume"}, target_present=True)
    return rows["Target"].given["subtitle"], f"{MOUNT} (whole-volume) — attached"


def _queue_summary(w):
    summary = f"1 user-data capture is waiting for a usable backup target. Target refused: {REFUSAL}"
    return _status(w, queue={"summary": summary})["Queue"].given["subtitle"], summary


def _prune_stopped(w):
    rows = _status(w, retention_events=[{
        "kind": "prune-stopped", "version_ids": ["v1", "v2"], "layer": "user-data", "reason": "over the cap",
        "wall_clock": 0, "removed": ["v1"], "remaining": ["v2"], "error": "rename failed: <store> & co"}])
    return rows["Pruning stopped"].given["subtitle"], (
        "2 user-data version(s), over the cap, never — 1 removed, 1 remaining: rename failed: <store> & co")


def _prune_refused(w):
    rows = _status(w, retention_events=[{
        "kind": "prune-refused", "version_ids": ["v3"], "layer": "config-state", "reason": "kept & <pinned>",
        "wall_clock": 0, "problems": ["v3 is held & <open>", "v4"]}])
    return rows["Pruning refused"].given["subtitle"], (
        "1 config-state version(s), kept & <pinned>, never — nothing removed: v3 is held & <open>; v4")


def _failed_start(w):
    class _Start:
        def communicate_utf8_finish(self, _result):
            return True, "", "Failed to start <chronicle.service> & its socket\n"

        def get_successful(self):
            return False

    w.engine.up = False
    w._on_start_service_done(_Start(), None)
    return _rows(w._status_rows)["Start failed"].given["subtitle"], "Failed to start <chronicle.service> & its socket"


def _engine_error_on_the_timeline(w):
    w.engine.answers["list"] = RuntimeError("list: <manifest> & index disagree")
    w._reload_timeline()
    return _rows(w._version_rows)["Engine error"].given["subtitle"], "list: <manifest> & index disagree"


def _capture_reason_on_the_timeline(w):
    w.engine.answers["list"] = [{"version_id": "v1", "files": 3, "reason": "before <upgrade> & reboot",
                                 "wall_clock": 0, "unreadable": 2}]
    w._reload_timeline()
    return _rows(w._version_rows)["never"].given["subtitle"], (
        "v1 · 3 files · before <upgrade> & reboot · 2 path(s) could not be read")


def _engine_error_on_the_setup_page(w):
    w.engine.answers["target_scan"] = RuntimeError("lsblk: <sdb> & <sdc> unreadable")
    w._reload_targets()
    return _rows(w._target_rows)["Engine error"].given["subtitle"], "lsblk: <sdb> & <sdc> unreadable"


def _candidate(name, mountpoint, fstype="ext4"):
    """A candidate as the engine's own enumerate.classify_candidate reports it."""
    return _enumerate.classify_candidate(
        {"name": name, "fstype": fstype, "size_bytes": 2 ** 40, "free_bytes": 2 ** 40,
         "parent_disk": "/dev/sdb", "mountpoint": mountpoint, "is_system": False},
        "/dev/sda", 0, 0, True)


def _scanned(w, cand):
    w.engine.answers["target_scan"] = [cand]
    w._reload_targets()
    (expander,) = w._target_rows
    return expander


def _device_mapper_name(w):
    # A device-mapper name holds any character but '/' when the mapping was
    # made with name mangling off (dmsetup(8)).
    expander = _scanned(w, _candidate("/dev/mapper/home&<backup>", MOUNT))
    return expander.given["title"], "/dev/mapper/home&<backup>  [ext4]"


def _offer(w, cand, title, mode):
    expander = _scanned(w, cand)
    offered = {t["mode"]: t["description"] for t in cand["supported_targets"]}
    return _rows(expander.rows)[title].given["subtitle"], offered[mode]


def _whole_volume(w):
    return _offer(w, _candidate("/dev/sdb1", None), "Dedicate the whole volume", "whole-volume")


def _folder_of_an_unmounted_volume(w):
    # Its own placeholder: the volume is not mounted, so the subtree reads
    # '<mountpoint>/ChronicleBackups'.
    cand = _candidate("/dev/sdb1", None)
    markup, expected = _offer(w, cand, "Use a size-capped folder", "directory")
    assert "<mountpoint>/ChronicleBackups" in expected
    return markup, expected


def _folder_of_a_mounted_volume(w):
    cand = _candidate("/dev/sdb1", MOUNT)
    markup, expected = _offer(w, cand, "Use a size-capped folder", "directory")
    assert f"{MOUNT}/ChronicleBackups" in expected
    return markup, expected


def _foreign_filesystem(w):
    # The filesystem type is the one lsblk reports, in the refusal and in the
    # remediation sentences.
    cand = _candidate("/dev/sdb2", None, fstype="ntfs&<x>")
    expander = _scanned(w, cand)
    info, *options = expander.rows
    markups = [info.given["subtitle"]] + [r.given["subtitle"] for r in options]
    expected = [cand["disqualified"]] + [o["description"] for o in cand["remediation"]["options"]]
    assert "ntfs&<x>" in expected[0] and any("ntfs&<x>" in e for e in expected[1:])
    return markups, expected


#: a firing -> (the firing, the (function, value) pairs it shows through an escape)
FIRED = {
    "a caller's toast": (_toast_from_a_caller, [("_toast", "text")]),
    "a toast": (_toast, [("_toast", "text")]),
    "the status card's engine error": (_engine_error_on_the_status_card, [("_refresh_overview", "reason")]),
    "a refused target": (_refused_target, [("_add_status_rows", "sub")]),
    "an attached target": (_attached_target, [("_add_status_rows", "sub")]),
    "the queue summary": (_queue_summary, [("_add_status_rows", "q['summary']")]),
    "a stopped prune": (_prune_stopped, [("_add_status_rows", "_retention_event_subtitle(ev)")]),
    "a refused prune": (_prune_refused, [("_add_status_rows", "_retention_event_subtitle(ev)")]),
    "a failed start": (_failed_start, [("_add_service_down_rows", "self._start_failure")]),
    "the timeline's engine error": (_engine_error_on_the_timeline, [("_reload_timeline", "str(e)")]),
    "a capture's reason": (_capture_reason_on_the_timeline, [("_reload_timeline", "timeline_subtitle(v)")]),
    "the setup page's engine error": (_engine_error_on_the_setup_page, [("_reload_targets", "str(e)")]),
    "a device-mapper name": (_device_mapper_name, [("_reload_targets", 'f"{c[\'device\']}  [{c[\'fstype\']}]"')]),
    "the whole-volume offer": (_whole_volume, [("_add_adopt_row", "tgt['description']")]),
    "an unmounted volume's folder": (_folder_of_an_unmounted_volume, [("_add_adopt_row", "tgt['description']")]),
    "a mounted volume's folder": (_folder_of_a_mounted_volume, [("_add_adopt_row", "tgt['description']")]),
    "a foreign filesystem": (_foreign_filesystem, [("_reload_targets", "c['disqualified']"),
                                                   ("_add_remediation_row", "opt['description']")]),
}


@pytest.mark.parametrize("firing", sorted(FIRED))
def test_each_escaped_value_is_shown_as_written(window, firing):
    markup, expected = FIRED[firing][0](window(_Engine()))
    if isinstance(markup, list):
        assert [_shown(m) for m in markup] == expected
    else:
        assert _shown(markup) == expected


def _escaped_value(source):
    node = ast.parse(source, mode="eval").body
    return ast.unparse(node.args[0]) if _is_escape(node) else source


def test_every_escaped_value_is_fired():
    escaped = {(r[2], _escaped_value(r[6])) for r in census() if r[5] == "escaped"}
    fired = {pair for _firing, pairs in FIRED.values() for pair in pairs}
    assert escaped and escaped == fired, (
        f"escaped, never fired: {sorted(escaped - fired)}; fired, not escaped: {sorted(fired - escaped)}")
