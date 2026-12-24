# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Done screen — final page of the 9-screen flow.

Adw.StatusPage with success/failure messaging. Back hidden. The action
button's label + behaviour depends on install outcome:
  * success → "Reboot now" — invokes `systemctl reboot` via subprocess.
  * failure → "Quit" — closes the window; user retries via live media.

The Progress screen sets `state.install_failed` + `state.install_error_message`
on failure so we can render an error path here too.
"""

import subprocess

from gi.repository import Adw, Gtk

from installer.backend.disks import live_media_kind
from installer.backend.mok_guidance import MOK_WINDOW_ADVISORY, mok_first_boot_line
from installer.backend.secureboot import allows_mok_enrollment
from installer.frontend.install_warnings import completion_title, headed_groups

from ._base import _ForgePage, _toast

# The state styles a final page's icon alone takes: the theme's own error
# style on a failure, its warning style on a success with warnings
# (docs/VISUAL_LANGUAGE.md, State colors). A plain success and a cancel keep
# the icon as it is; the title and the description take none.
_STATE_STYLES = ("error", "warning")


def _status_icon(status):
    """The status page's icon: the one Gtk.Image under it with the class
    icon. Adw.StatusPage has no accessor for it, so its own widgets are
    read; the toolkit cases check that the page holds exactly one."""
    found = []

    def walk(widget):
        child = widget.get_first_child()
        while child is not None:
            if isinstance(child, Gtk.Image) and child.has_css_class("icon"):
                found.append(child)
            walk(child)
            child = child.get_next_sibling()

    walk(status)
    return found[0] if len(found) == 1 else None


def _style_icon(status, style):
    """Give the status page's icon the one state style named, or none."""
    icon = _status_icon(status)
    if icon is None:
        return
    for name in _STATE_STYLES:
        icon.remove_css_class(name)
    if style is not None:
        icon.add_css_class(style)

# Venue-aware media wording (live_media_kind() keys). A VM's virtual
# CD/DVD drive presents as an optical device, so "cdrom" carries the
# detach-the-ISO instruction; unknown venues fall back to the generic
# phrasing via _MEDIA_CLAUSE_DEFAULT.
_MEDIA_CLAUSE = {
    "usb": "remove the USB install stick",
    "cdrom": (
        "eject the install disc (in a virtual machine, detach the ISO "
        "from the virtual CD/DVD drive)"
    ),
}
_MEDIA_CLAUSE_DEFAULT = "remove the install media"

# The MokManager reminder. Definite wording ("the password you set"),
# because it is only ever appended when the user actually set one — the old
# unconditional text had to hedge "If you set…" at every user, including
# machines where MokManager can never fire. When MokManager asks is the one
# wording the confirm screen showed, for the Secure Boot state it read.
def _mok_reminder(sb_state):
    return (
        "\n\n" + mok_first_boot_line(sb_state)
        + " On that screen you enter the MOK enrollment password you set to register "
        "your machine's signing key.\n\n"
        + MOK_WINDOW_ADVISORY
        + " See docs/users/secure-boot-and-mok.md for the full first-boot "
        "walkthrough."
    )




def _success_description(mok_reminder=False, media_kind=None, sb_state=None):
    """Compose the success-path guidance the user actually sees.

    ONE composer consumed by BOTH assignments (_build_body's default and
    on_load's success branch) so the two can never drift apart: the
    guidance correction once landed only in the _build_body default,
    which on_load unconditionally overwrites before the page renders —
    the user kept seeing the retired "you'll be prompted on first boot"
    promise. The reboot-then-remove-media order is the safe one (the
    TUI's order — ejecting first squashfs-panics the live session).

    mok_reminder — append the Secure-Boot re-enable guidance. The caller
    passes True only when BOTH display conditions hold: the machine can
    take a MOK enrollment at all (allows_mok_enrollment() is True) AND
    the user opted into enrollment by setting a passphrase
    (state.mok_enrollment_chosen). On every other machine — BIOS,
    firmware without Secure Boot machinery, enrollment declined — the
    reminder would instruct an impossible or pointless firmware trip,
    so it is omitted entirely.

    media_kind — live_media_kind()'s verdict, choosing the venue wording.

    sb_state — the Secure Boot state the confirm screen read
    (state.secure_boot_enabled: True, False or None), choosing when the
    reminder says MokManager asks.

    """
    media = _MEDIA_CLAUSE.get(media_kind, _MEDIA_CLAUSE_DEFAULT)
    text = f"Click Reboot now, and {media} as the system restarts."
    if mok_reminder:
        text += _mok_reminder(sb_state)
    return text


def _as_markup(text):
    """libadwaita parses a StatusPage description as Pango markup, and Pango
    refuses the whole description at the first stray '&' or '<', so the page
    would show none of it: an error or a warning in the install's own words
    holds either. Every description here is plain text, so those two are
    escaped and the page shows the text exactly as written."""
    return str(text).replace("&", "&amp;").replace("<", "&lt;")


def _warnings_text(warnings):
    """The warnings the install recorded, as the page lists them: the
    security-relevant group first, each warning in the backend's own words;
    empty when there are none."""
    return "\n\n".join(
        heading + "".join(f"\n• {w}" for w in group)
        for heading, group in headed_groups(warnings)
    )


class DonePage(_ForgePage):
    tag = "done"
    title = "Done"
    # Post-install success / failure screen — not a user-decision
    # page; suppressed from the step indicator for the same reason
    # ProgressPage is.
    in_step_indicator = False

    def _build_body(self) -> Gtk.Widget:
        self._status = Adw.StatusPage()
        # Defaults — overwritten in on_load based on install outcome.
        # The default deliberately renders the composer's conservative
        # form (no MOK reminder, generic media wording): on_load always
        # runs before display and supplies the probed values.
        self._status.set_icon_name("object-select-symbolic")
        self._status.set_title("Install complete")
        self._status.set_description(_as_markup(_success_description()))
        return self._status

    def __init__(self, window):
        super().__init__(window)
        self.back_button.set_visible(False)
        self.next_button.set_label("Reboot now")
        # Default action — overridden in on_load for the failure path.
        self._on_success_path = True

    def on_load(self, state):
        # Every warning the install recorded is listed on every outcome; a
        # cancelled or failed install can leave the target mounted.
        warnings = list(getattr(state, "install_warnings", []) or [])
        listed = f"\n\n{_warnings_text(warnings)}" if warnings else ""
        if getattr(state, "install_cancelled", False):
            # Cancelled path: distinct from failure (user-initiated, not
            # a crash) and distinct from success (target may be in an
            # indeterminate state depending on which phase the cancel
            # landed in).
            self._on_success_path = False
            self._status.set_icon_name("process-stop-symbolic")
            _style_icon(self._status, None)
            self._status.set_title("Install cancelled")
            err = state.install_error_message or "(no phase captured)"
            self._status.set_description(_as_markup(
                f"The install was cancelled before it completed:\n\n{err}"
                f"{listed}\n\n"
                "If the cancel landed after the partition phase the target "
                "disk's partition table is modified. Reboot to the live "
                "media and run the installer again from scratch, or open "
                "a terminal in the live session to inspect the target."
            ))
            self.next_button.set_label("Quit")
        elif state.install_failed:
            self._on_success_path = False
            self._status.set_icon_name("dialog-error-symbolic")
            _style_icon(self._status, "error")
            self._status.set_title("Install failed")
            err = state.install_error_message or "(no detail captured)"
            self._status.set_description(_as_markup(
                f"The install did not complete cleanly:\n\n{err}{listed}\n\n"
                "Reboot to the live media to retry, or open a terminal in the "
                "live session to investigate."
            ))
            self.next_button.set_label("Quit")
        else:
            self._on_success_path = True
            # A success is never reported unqualified beside a warning: the
            # title names how many, and the icon is not the plain check.
            self._status.set_icon_name(
                "dialog-warning-symbolic" if warnings
                else "object-select-symbolic")
            _style_icon(self._status, "warning" if warnings else None)
            self._status.set_title(completion_title(len(warnings)))
            # The two operator-specified display conditions for the
            # Secure-Boot re-enable reminder (both must hold): the machine
            # allows key enrollment (capability probed NOW, on the machine
            # being installed) and the user chose enrollment by setting a
            # passphrase. mok_enrollment_chosen is the surviving record of
            # that choice — clear_sensitive_data() scrubbed mok_password
            # before this page loaded. Both probes are no-raise by
            # contract; unknown capability (None) withholds the reminder
            # rather than promising MokManager on faith.
            mok_reminder = (
                getattr(state, "mok_enrollment_chosen", False)
                and allows_mok_enrollment() is True
            )
            description = _success_description(
                mok_reminder=mok_reminder,
                media_kind=live_media_kind(),
                sb_state=getattr(state, "secure_boot_enabled", None),
            )
            recovery_key = getattr(state, "luks_recovery_key", "")
            if recovery_key:
                # The only time it is shown. Say plainly that it is not
                # stored anywhere, so nobody leaves this page assuming it
                # can be looked up on the installed system.
                description = (
                    "RECOVERY KEY for the encrypted disk — write it down "
                    "before you reboot:\n\n"
                    f"{recovery_key}\n\n"
                    "This is the only time it is shown. It is not saved on "
                    "the disk or in the install record, and it cannot be "
                    "recovered. Keep it somewhere that is not this machine: "
                    "anyone holding it can unlock this disk.\n\n"
                    + description
                )
            if warnings:
                # Directly under the title, before the key and the guidance.
                description = f"{_warnings_text(warnings)}\n\n{description}"
            self._status.set_description(_as_markup(description))
            self.next_button.set_label("Reboot now")

    def _on_next_clicked(self, _button):  # noqa: override
        if not self._on_success_path:
            self._window.close()
            return

        # Success path: trigger system reboot. systemctl reboot returns
        # immediately after queueing the reboot job with systemd; the
        # actual shutdown sequence runs out from under us. We toast first
        # so the user sees acknowledgment if there's a brief lag before
        # the session tears down.
        _toast(self._window, "Rebooting…")
        try:
            subprocess.Popen(
                ["systemctl", "reboot"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
        except (OSError, FileNotFoundError) as e:
            _toast(self._window,
                   f"Could not invoke reboot: {e}. "
                   "Use the system menu or run `systemctl reboot` from a terminal.")
