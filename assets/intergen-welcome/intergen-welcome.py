#!/usr/bin/env python3
"""
InterGenOS Welcome — First-boot greeter
GTK4 / libadwaita native application

Flows naturally from the boot animation:
  ECG pulse → "Hello." → "Shall we get started?" → fade → this greeter
"""

import gi
import importlib.util
import hashlib
import re
import subprocess
import threading
import json
import os
import sys

gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('Graphene', '1.0')
from gi.repository import Gtk, Adw, Gio, GLib, Gdk, GObject, Graphene, Pango


# ---------------------------------------------------------------------------
# The shared "why can't this machine reach the download sources" module
# ---------------------------------------------------------------------------

def _load_net_diagnostics():
    """Load net_diagnostics.py — the one place that decides what a failed
    name lookup means and what to tell the user about it.

    This application deliberately does not import the intergen package (it is
    a separate GTK application with its own package), so it cannot say
    ``from intergen.net_diagnostics import ...``. Instead the file itself is
    staged into this package by the source-tarball generator and installed
    beside this script, and it is loaded from there.

    Two locations are searched, and they are the only two that exist:
      1. beside this script — the installed layout,
         /usr/libexec/intergen-welcome/net_diagnostics.py;
      2. <repo>/intergen/net_diagnostics.py — the source tree, where this
         script is two directories below the repository root. That is the
         layout the tests and the local render harness run in.

    Failing to find it raises, loudly, rather than falling back to a private
    copy of the logic. A private copy is exactly the thing this module exists
    to prevent, and on a built system the file cannot be missing: the package
    declares it in verify_paths, so a build that did not ship it halts at the
    pre-squashfs audit rather than reaching a user.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = (
        os.path.join(here, 'net_diagnostics.py'),
        os.path.join(here, os.pardir, os.pardir, 'intergen',
                     'net_diagnostics.py'),
    )
    for path in candidates:
        if os.path.exists(path):
            spec = importlib.util.spec_from_file_location(
                'intergen_welcome_net_diagnostics', path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise FileNotFoundError(
        'net_diagnostics.py was not found beside this script '
        f'({candidates[0]}) or in the source tree ({candidates[1]}). '
        'The intergen-welcome package installs it into '
        '/usr/libexec/intergen-welcome/ and declares it in verify_paths.')


netdiag = _load_net_diagnostics()


# ---------------------------------------------------------------------------
# CSS — background images, gradients, and visual polish
# ---------------------------------------------------------------------------

# Image paths — replace with FLUX-generated art when ready.
# For now, uses gradient backgrounds as placeholders.
IMAGE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'backgrounds')

CUSTOM_CSS = """
/* ============================================================
   InterGenOS Welcomer — visual-language layer
   "Light emerging from dark": void canvas, ECG-blue glow, no tint.
   Vocabulary aligned with the Forge installer (style.py).
   ============================================================ */

window.welcome-window {
    background-color: #050810;
    color: #e2e8f0;
    font-family: 'Inter', 'Cantarell', sans-serif;
}

/* Unified dark canvas with a soft ECG wash from the top — consistent
   across every page (no arbitrary per-page color tints). */
.welcome-bg, .appearance-bg, .extensions-bg, .shortcuts-bg, .community-bg {
    background:
        radial-gradient(120% 75% at 50% -8%,
            rgba(0, 153, 255, 0.10) 0%,
            rgba(0, 153, 255, 0.03) 34%,
            rgba(5, 8, 16, 0.0) 68%),
        #050810;
}
/* Brand-moment pages carry a centered pulse of blue behind the content. */
.welcome-bg, .intergen-bg, .done-bg {
    background:
        radial-gradient(85% 65% at 50% 40%,
            rgba(0, 153, 255, 0.15) 0%,
            rgba(0, 153, 255, 0.045) 42%,
            rgba(5, 8, 16, 0.0) 72%),
        #050810;
}

.welcome-header, headerbar.welcome-header {
    background: transparent; box-shadow: none; border: none;
}

/* ---- Typography (the type scale) ---- */
.welcome-pulse { margin-bottom: 4px; }
.welcome-title { font-size: 30px; font-weight: 700; color: #ffffff; letter-spacing: -0.01em; }
.welcome-subtitle { font-size: 15px; font-weight: 400; color: #b6c3d2; line-height: 1.6; }
.page-title { font-size: 25px; font-weight: 700; color: #ffffff; letter-spacing: -0.01em; margin-bottom: 2px; }
.page-subtitle { font-size: 14px; color: #7a8ba8; line-height: 1.5; margin-bottom: 8px; }

/* The network notice above the print and discovery switches. Its colours are
   the theme's own named colours and nothing else, so it follows the person's
   theme and accent colour in light and dark alike; the text keeps the
   window's own colour. */
.services-network-notice {
    background-color: alpha(@accent_bg_color, 0.18);
    border: 1px solid alpha(@accent_color, 0.70);
    border-radius: 12px;
    padding: 12px 16px;
}
.services-network-notice-icon { color: @accent_color; }
.services-network-notice-text { font-size: 1.0em; line-height: 1.5; }

/* ---- Boxed groups (row containers): card tone + glow border ---- */
.transparent-group {
    background-color: #0f1525;
    border: 1px solid rgba(0, 153, 255, 0.18);
    border-radius: 14px;
    padding: 0;
}
.transparent-group row {
    background-color: transparent;
    border-bottom: 1px solid rgba(0, 153, 255, 0.06);
    min-height: 46px;
    padding: 2px 6px;
}
.transparent-group row:last-child { border-bottom: none; }
.transparent-group row:hover { background-color: rgba(0, 153, 255, 0.06); }
.transparent-group row label.title { color: #e2e8f0; font-weight: 600; }
.transparent-group row label.subtitle { color: #7a8ba8; }
/* The card's border is drawn around the whole group, header included, so a
   group title lands on the border itself (measured x=1 in window coordinates)
   while the row titles below it start at x=33. This inset gives the title the
   same start position as those row titles. 32px is the measured row-title
   inset on GTK 4.20.3 / libadwaita 1.8.4, not a chosen value; the labels box
   is targeted so a group description moves with its title. */
.transparent-group box.labels { margin-left: 32px; }
.heading { color: #ffffff; font-weight: 700; }
.dim-label { color: #7a8ba8; }

/* ---- Theme picker ---- */
.theme-row-box { padding: 10px 12px; }
.theme-preview {
    border-radius: 10px; border: 1px solid rgba(0, 153, 255, 0.18);
    min-width: 160px; min-height: 100px; background-color: #0a0e1a;
}
.theme-preview-active { border-color: #0099FF; border-width: 2px; }

/* ---- Prompt page: monospace example chip ---- */
.prompt-example-frame {
    background-color: #050810;
    border: 1px solid rgba(0, 153, 255, 0.22);
    border-radius: 8px;
}
.prompt-example-text {
    font-family: 'JetBrains Mono', 'Noto Sans Mono', monospace;
    font-size: 0.85em; color: #b6c3d2;
}

/* ---- Meet InterGen ---- */
.intergen-name { font-size: 20px; font-weight: 700; color: #ffffff; }
.intergen-example {
    background-color: rgba(0, 153, 255, 0.05);
    border: 1px solid rgba(0, 153, 255, 0.14);
    border-left: 2px solid rgba(0, 153, 255, 0.55);
    border-radius: 8px; padding: 8px 12px; margin: 3px 0;
}
.intergen-example-text { color: #cdd8e6; font-size: 0.92em; }
.intergen-summon {
    background: linear-gradient(135deg, rgba(0,153,255,0.10) 0%, rgba(0,153,255,0.02) 60%, transparent 100%), #0a0e1a;
    border: 1px solid rgba(0, 153, 255, 0.22);
    border-radius: 12px; padding: 11px 20px; margin-top: 8px;
}
.intergen-summon-key { font-size: 1.05em; font-weight: 700; color: #0099FF; }
/* Body copy is sized RELATIVE to the user's font, never in physical pixels.
   A fixed 12px ignored a raised text size entirely: the hint under the setup
   heading stayed 12 pixels tall on a machine whose whole desktop had been
   scaled up, which is the one place it needed to grow. Every size in this
   stylesheet's prose is an em for that reason. */
.intergen-summon-text { font-size: 0.92em; color: #a8b6c8; }
/* Driver advisory — the ONE thing on this page that must not be missed.
   Deliberately loud: amber warning colour, a border, a filled background and a
   font two steps up from body copy. Guidance a user is meant to ACT on cannot
   be set in the same 12px grey as the surrounding prose — nobody reads that,
   and an advisory nobody reads is the same as no advisory (decided 2026-07-31,
   after the first build put this text in .intergen-summon-text and it was
   invisible in practice on the hardware it was written for). */
.intergen-advisory {
    background-color: rgba(255, 193, 7, 0.14);
    border: 2px solid #ffc107;
    border-radius: 12px;
    padding: 16px 22px;
    margin-top: 6px;
    margin-bottom: 2px;
}
.intergen-advisory-title { font-size: 1.35em; font-weight: 800; color: #ffc107; }
.intergen-advisory-text { font-size: 1.05em; color: #f6e7bf; }
.intergen-advisory-action { font-size: 1.05em; font-weight: 700; color: #ffd54f; }

/* ---- Switch rows INSIDE the advisory box ----
   Photographed on both reference machines: the switch rows sat in a panel
   whose grey description text read as DISABLED, and whose card looked as
   though the amber banner were painted over it. Live options that look
   unselectable are worse than absent ones — a user who believes a switch is
   greyed out never touches it.

   THERE IS NO RULE HERE FOR THE ROWS' OWN SURFACE OR THEIR LABEL COLOUR, and
   that is deliberate rather than an omission. Measured on GTK 4.20.3 /
   libadwaita 1.8.4, by rendering this page and reading the pixels back:
   neither a background nor a colour written for these rows from the
   application stylesheet reaches them — libadwaita styles a row's surface and
   its labels from inside the row's own implementation, and the rules were
   silently doing nothing. Writing them anyway would leave a stylesheet that
   states an intention the interface does not carry out.

   The description's colour is set as a Pango attribute on the text instead
   (_OFFER_DETAIL_COLOR), which does take effect and is verified by measuring
   the rendered pixels. The `offer-row` class stays on the rows as the handle
   this comment is about. */
.intergen-advisory row.offer-row { min-height: 46px; }
/* THE OPAQUE BASE UNDER THE ROWS. The rows' card is drawn by libadwaita with a
   translucent fill, and this box's fill is translucent amber, so the card's
   colour was the amber showing through it: measured by rendering this page,
   the card read (27, 28, 24) — red and green above blue, an olive cast — on a
   page whose own ground is (5, 8, 16). That is the "overwritten" look
   photographed on the reference laptop (2026-09-02): live options on a
   surface that looks like a stain. The card's own surface still cannot be
   styled from here (see above), but the plain box the rows are placed IN can,
   and an opaque ground under a translucent card gives the card that ground's
   colour. Proven by rendering (dev/render_page.py, scenario nvidia-offer) and
   reading the card's pixels back: blue at or above red. */
.intergen-advisory .offer-card-base {
    background-color: #0d1117;
    border-radius: 12px;
}
/* Panel-icon preview — exactly what the user should hunt for in the top bar.
   Brand-blue (matches the live panel indicator), seated in a panel-like pill. */
.intergen-icon-preview {
    color: #0099FF;
    background-color: rgba(5, 8, 16, 0.55);
    border: 1px solid rgba(0, 153, 255, 0.22);
    border-radius: 8px;
    padding: 5px;
}

/* ---- Buttons: glow, not tint ---- */
.nav-next { padding: 8px 24px; }
button {
    background-color: rgba(15, 21, 37, 0.5); color: #e2e8f0;
    border: 1px solid rgba(0, 153, 255, 0.08); border-radius: 8px;
    padding: 6px 16px; font-weight: 500;
}
button:hover { border-color: rgba(0, 153, 255, 0.22); background-color: rgba(0, 153, 255, 0.06); color: #ffffff; }
button.suggested-action { background-color: rgba(0, 153, 255, 0.18); border-color: rgba(0, 153, 255, 0.40); color: #ffffff; font-weight: 600; }
button.suggested-action:hover { background-color: rgba(0, 153, 255, 0.30); border-color: rgba(0, 153, 255, 0.65); }

checkbutton check, checkbutton radio { border: 1px solid rgba(0, 153, 255, 0.30); background-color: #0f1525; }
checkbutton:checked check, checkbutton:checked radio { background-color: #0099FF; border-color: #0099FF; }

link, button.link { color: #0099FF; }
link:hover { color: #66bfff; }

/* ---- Community page: branded link cards (G3-14) ---- */
button.community-card {
    background-color: rgba(15, 21, 37, 0.55);
    border: 1px solid rgba(0, 153, 255, 0.12);
    border-radius: 12px;
    padding: 14px 18px;
    transition: all 160ms ease;
}
button.community-card:hover {
    background-color: rgba(0, 153, 255, 0.08);
    border-color: rgba(0, 153, 255, 0.45);
}
button.community-card .community-card-icon { color: #0099FF; }
button.community-card .community-card-heading {
    color: #ffffff; font-weight: 700; font-size: 15px;
}
button.community-card .community-card-desc {
    color: #7a8ba8; font-size: 12.5px;
}
button.community-card .community-card-arrow {
    color: rgba(0, 153, 255, 0.55); font-size: 16px; font-weight: 700;
}
button.community-card:hover .community-card-arrow { color: #66bfff; }
button.community-card:hover .community-card-heading { color: #66bfff; }
.community-creed {
    color: #4a5872; font-size: 12.5px; font-style: italic;
    letter-spacing: 0.02em;
}
"""


def load_css():
    """Load custom CSS into the GTK display."""
    provider = Gtk.CssProvider()
    provider.load_from_string(CUSTOM_CSS)
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(),
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )


# ---------------------------------------------------------------------------
# Theme / Extension / Cursor definitions
# ---------------------------------------------------------------------------

THEME_COMBOS = [
    {
        'name': 'InterGenOS',
        'description': 'ECG blue on deep navy — the native InterGenOS look',
        'gtk_theme': 'InterGenOS',
        'shell_theme': 'InterGenOS',
        'icon_theme': 'InterGenOS',
        'cursor_theme': 'Bibata-Modern-Classic',
        'color_scheme': 'prefer-dark',
    },
    {
        'name': 'Orchis Dark',
        'description': 'Clean, modern Material Design',
        'gtk_theme': 'adw-gtk3-dark',
        'shell_theme': 'Orchis-Dark',
        'icon_theme': 'Papirus-Dark',
        'cursor_theme': 'Bibata-Modern-Classic',
        'color_scheme': 'prefer-dark',
    },
    {
        'name': 'WhiteSur',
        'description': 'macOS-inspired elegance',
        'gtk_theme': 'WhiteSur-Dark',
        'shell_theme': 'WhiteSur-Dark',
        'icon_theme': 'WhiteSur-dark',
        'cursor_theme': 'macOS',
        'color_scheme': 'prefer-dark',
    },
    {
        'name': 'Catppuccin Mocha',
        'description': 'Warm pastel dark theme',
        'gtk_theme': 'catppuccin-mocha-blue-standard+default',
        'shell_theme': 'Orchis-Dark',
        'icon_theme': 'Papirus-Dark',
        'cursor_theme': 'Bibata-Modern-Ice',
        'color_scheme': 'prefer-dark',
    },
    {
        'name': 'Nordic',
        'description': 'Cool blue-grey Nord palette',
        'gtk_theme': 'Nordic',
        'shell_theme': 'Nordic',
        'icon_theme': 'Papirus-Dark',
        'cursor_theme': 'phinger-cursors-dark',
        'color_scheme': 'prefer-dark',
    },
    {
        'name': 'Graphite',
        'description': 'Minimal flat design',
        'gtk_theme': 'Graphite-Dark',
        'shell_theme': 'Graphite-Dark',
        'icon_theme': 'Tela-dark',
        'cursor_theme': 'Bibata-Modern-Classic',
        'color_scheme': 'prefer-dark',
    },
    {
        'name': 'Dracula',
        'description': 'The classic dark color scheme',
        'gtk_theme': 'Dracula',
        'shell_theme': 'Orchis-Dark',
        'icon_theme': 'Papirus-Dark',
        'cursor_theme': 'Bibata-Modern-Amber',
        'color_scheme': 'prefer-dark',
    },
    {
        'name': 'Fluent',
        'description': 'Microsoft Fluent Design language',
        'gtk_theme': 'Fluent-Dark',
        'shell_theme': 'Fluent-Dark',
        'icon_theme': 'Fluent-dark',
        'cursor_theme': 'Bibata-Modern-Classic',
        'color_scheme': 'prefer-dark',
    },
    {
        'name': 'Orchis Light',
        'description': 'Clean and bright',
        'gtk_theme': 'adw-gtk3',
        'shell_theme': 'Orchis-Light',
        'icon_theme': 'Papirus',
        'cursor_theme': 'Bibata-Modern-Classic',
        'color_scheme': 'prefer-light',
    },
    {
        'name': 'Cybernetic Blue',
        'description': 'Full cybernetic aesthetic — featured alternate to default',
        'gtk_theme': 'InterGenOS',
        'shell_theme': 'InterGenOS',
        'icon_theme': 'Cybernetic - Blue',
        'cursor_theme': 'Bibata-Modern-Classic',
        'color_scheme': 'prefer-dark',
    },
]

EXTENSION_GROUPS = {
    'Appearance': [
        ('blur-my-shell@aunetx', 'Blur my Shell',
         'Blur effects on panel, overview, and lockscreen'),
        ('burn-my-windows@schneegans.github.com', 'Burn My Windows',
         'Stylish window open/close animations'),
        ('rounded-window-corners@fxgn', 'Rounded Window Corners',
         'Add rounded corners to all windows'),
        ('desktop-cube@schneegans.github.com', 'Desktop Cube',
         '3D cube workspace switching'),
        ('nightthemeswitcher@romainvigier.fr', 'Night Theme Switcher',
         'Auto-switch light/dark by time of day'),
    ],
    'Productivity': [
        ('CoverflowAltTab@palatis.blogspot.com', 'Coverflow Alt-Tab',
         '3D window switcher for Alt-Tab'),
        ('clipboard-indicator@tudmotu.com', 'Clipboard Indicator',
         'Clipboard history with search'),
        ('tilingshell@ferrarodomenico.com', 'Tiling Shell',
         'Windows-style snap and custom layouts'),
        ('forge@jmmaranan.com', 'Forge',
         'Auto-tiling window manager (i3-style)'),
        ('ddterm@amezin.github.com', 'ddterm',
         'Drop-down terminal (Quake-style)'),
        ('AlphabeticalAppGrid@stuarthayhurst', 'Alphabetical App Grid',
         'Sort the app grid alphabetically'),
    ],
    'Layout': [
        ('dash-to-dock@micxgx.gmail.com', 'Dash to Dock',
         'Persistent dock on any screen edge'),
        ('dash-to-panel@jderose9.github.com', 'Dash to Panel',
         'Windows/KDE-style taskbar'),
        ('arcmenu@arcmenu.com', 'ArcMenu',
         'Full app menu with search and layouts'),
        ('show-desktop-button@amivaleo', 'Show Desktop Button',
         'One-click minimize all windows'),
    ],
    'Utilities': [
        ('appindicatorsupport@rgcjonas.gmail.com', 'AppIndicator Support',
         'System tray icons for apps'),
        ('bluetooth-quick-connect@bjarosze.gmail.com', 'Bluetooth Quick Connect',
         'Pair and connect Bluetooth from the panel'),
        ('caffeine@patapon.info', 'Caffeine',
         'Disable auto-suspend with a toggle'),
        ('Vitals@CoreCoding.com', 'Vitals',
         'CPU, memory, temperature in the panel'),
        ('mediacontrols@cliffniff.github.com', 'Media Controls',
         'Now-playing info in the panel'),
        ('gsconnect@andyholmes.github.io', 'GSConnect',
         'Connect your phone — notifications, files, clipboard'),
        ('just-perfection-desktop@just-perfection', 'Just Perfection',
         'Tweak every aspect of the GNOME Shell'),
        ('ding@rastersoft.com', 'Desktop Icons NG',
         'Desktop icons with drag and drop'),
    ],
}

# Extensions enabled by default
DEFAULT_EXTENSIONS = {
    'user-theme@gnome-shell-extensions.gcampax.github.com',
    'appindicatorsupport@rgcjonas.gmail.com',
    'CoverflowAltTab@palatis.blogspot.com',
    'blur-my-shell@aunetx',
    'bluetooth-quick-connect@bjarosze.gmail.com',
    'burn-my-windows@schneegans.github.com',
}


# ---------------------------------------------------------------------------
# Helper: apply a theme combo via gsettings
# ---------------------------------------------------------------------------

# What a choice page writes on the row the person chose when the choice could
# not be applied. The row goes back to the state drawn before and these words
# say why, as the service switches do (build_services_page).
SETTING_LOCKED = 'Not applied: {what} is locked on this machine, so nothing was changed.'
SETTING_NOT_WRITTEN = 'Not applied: {what} could not be written.'
NO_LOOK_SCHEMA = ('Not applied: this machine has no settings schema for its look '
                  '(org.gnome.desktop.interface), so nothing was changed.')


def apply_theme(combo):
    """Apply a theme combination to the current session.

    Returns None when the look is applied, or the reason it is not. Every key
    is checked before any is written, so a locked one (an administrator's
    lock) leaves the machine as it was.
    """
    source = Gio.SettingsSchemaSource.get_default()
    # Gio.Settings.new on a schema that is not installed ends the process,
    # which no try can catch, so each schema is looked up first.
    if source is None or source.lookup('org.gnome.desktop.interface', True) is None:
        return NO_LOOK_SCHEMA
    settings_if = Gio.Settings.new('org.gnome.desktop.interface')
    writes = [(settings_if, 'gtk-theme', combo['gtk_theme']),
              (settings_if, 'icon-theme', combo['icon_theme']),
              (settings_if, 'cursor-theme', combo['cursor_theme']),
              (settings_if, 'color-scheme', combo['color_scheme'])]
    # The shell theme is set only where the user-theme schema is installed,
    # as theme_in_force reads it.
    if source.lookup('org.gnome.shell.extensions.user-theme', True) is not None:
        settings_ut = Gio.Settings.new('org.gnome.shell.extensions.user-theme')
        writes.append((settings_ut, 'name', combo['shell_theme']))

    # The shell theme is drawn by the user-theme extension, so choosing a
    # look turns that extension on when it is off.
    enabled = _enabled_extensions_list()
    turn_on = USER_THEME_EXTENSION not in enabled
    locked = [key for settings, key, _value in writes if not settings.is_writable(key)]
    if turn_on and not Gio.Settings.new('org.gnome.shell').is_writable('enabled-extensions'):
        locked.append('enabled-extensions')
    if locked:
        return SETTING_LOCKED.format(what='the look (' + ', '.join(locked) + ')')
    for settings, key, value in writes:
        if not settings.set_string(key, value):
            return SETTING_NOT_WRITTEN.format(what=key)
    if turn_on:
        return set_enabled_extensions(enabled + [USER_THEME_EXTENSION])
    return None


USER_THEME_EXTENSION = 'user-theme@gnome-shell-extensions.gcampax.github.com'


def theme_in_force():
    """The index in THEME_COMBOS of the look the machine is in, or None when
    its settings match no look on the Appearance page or cannot be read."""
    # Gio.Settings.new ends the process on a schema that is not installed, so
    # each schema is looked up first (a render host may carry neither).
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup(
            'org.gnome.desktop.interface', True) is None:
        return None
    settings_if = Gio.Settings.new('org.gnome.desktop.interface')
    live = {
        'gtk_theme': settings_if.get_string('gtk-theme'),
        'icon_theme': settings_if.get_string('icon-theme'),
        'cursor_theme': settings_if.get_string('cursor-theme'),
        'color_scheme': settings_if.get_string('color-scheme'),
    }
    # The shell theme is compared when the user-theme schema is installed;
    # without it apply_theme cannot set one either.
    if source.lookup('org.gnome.shell.extensions.user-theme', True) is not None:
        live['shell_theme'] = Gio.Settings.new(
            'org.gnome.shell.extensions.user-theme').get_string('name')
    for i, combo in enumerate(THEME_COMBOS):
        if all(combo[key] == value for key, value in live.items()):
            return i
    return None


def get_enabled_extensions():
    """Get the current list of enabled extensions."""
    settings = Gio.Settings.new('org.gnome.shell')
    return set(settings.get_strv('enabled-extensions'))


# Kept first in the enabled list whatever writes the list, as the 91 gschema
# override ships it. The list's order is the order the shell enables the
# extensions in again after an unlock; it is not the order they start in (the
# 91 override's comment says what that order is).
NO_OVERVIEW_EXTENSION = 'intergen-no-overview@intergenos.org'


def _enabled_extensions_list():
    """The enabled extensions, in the list's order."""
    settings = Gio.Settings.new('org.gnome.shell')
    return list(settings.get_strv('enabled-extensions'))


def _ordered_extensions(uuids):
    """The list as it is written: each extension once, in the order given,
    with intergen-no-overview first when it is in the list."""
    ordered = []
    for uuid in uuids:
        if uuid not in ordered:
            ordered.append(uuid)
    if NO_OVERVIEW_EXTENSION in ordered:
        ordered.remove(NO_OVERVIEW_EXTENSION)
        ordered.insert(0, NO_OVERVIEW_EXTENSION)
    return ordered


def set_enabled_extensions(uuids):
    """Set the list of enabled extensions, keeping the order it is given in.

    Every writer of the list goes through here, so none of them can move
    intergen-no-overview from the front. A list equal to the machine's own
    writes nothing. Returns None when the machine's list is the one asked
    for, or the reason it is not; nothing is written then.
    """
    settings = Gio.Settings.new('org.gnome.shell')
    wanted = list(uuids)
    if wanted == list(settings.get_strv('enabled-extensions')):
        return None
    if not settings.is_writable('enabled-extensions'):
        return SETTING_LOCKED.format(what='the list of enabled extensions')
    if not settings.set_strv('enabled-extensions', _ordered_extensions(wanted)):
        return SETTING_NOT_WRITTEN.format(what='The list of enabled extensions')
    return None


# ---------------------------------------------------------------------------
# Page builders
# ---------------------------------------------------------------------------

def wrap_with_background(content, css_class, scroll=False):
    """Wrap a content widget in a background overlay container.

    When scroll=True, the content is placed inside a vertically-scrolling
    GtkScrolledWindow so a page whose natural height exceeds the window
    scrolls instead of clipping. Without it, a tall valign=CENTER page
    (the text-heavy Meet InterGen page) is centered past both edges — the
    title is pushed up under the header bar and the final paragraph is cut
    off the bottom. The ScrolledWindow is transparent, so the background
    overlay shows through, identical to the in-page scrolled lists on the
    Appearance and Extensions pages.
    """
    overlay = Gtk.Overlay()
    overlay.set_vexpand(True)
    overlay.set_hexpand(True)

    # Background layer (receives the gradient/image CSS)
    bg = Gtk.Box()
    bg.set_vexpand(True)
    bg.set_hexpand(True)
    bg.add_css_class(css_class)
    overlay.set_child(bg)

    # Content on top — optionally in a vertical scroller for tall pages.
    if scroll:
        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        scroller.set_hexpand(True)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_child(content)
        overlay.add_overlay(scroller)
    else:
        overlay.add_overlay(content)

    return overlay


# ---------------------------------------------------------------------------
# Secure Boot: is this machine's own signing key enrolled? (R001.3 row 37 (b))
#
# The installer stages the machine's Machine Owner Key certificate at
# /etc/intergenos/mok.der (world-readable; the certificate is public) and on
# the boot partition at EFI/InterGenOS/mok.der. Enrolment happens in
# MokManager at the first start after the install, with Secure Boot on or off,
# and is easy to miss: the prompt waits 10 seconds and a sleeping monitor can
# hide it, after which the queued request is gone. This card runs at the first
# login — the moment a person is looking at the screen — and says, in plain
# words, what state the key is in and what to do next. It only ever READS: the
# public certificate, mokutil's listings (readable without privilege) and the
# Secure Boot state. It is silent when there is nothing to say.
# ---------------------------------------------------------------------------
_MOK_PUBLIC_CERT = '/etc/intergenos/mok.der'
_MOK_ESP_PATH_WORDS = 'EFI > InterGenOS > mok.der'


def _mokutil_lines(*args):
    """mokutil's output lines for ``args``, or None when it cannot be asked."""
    try:
        proc = subprocess.run(['mokutil', *args], capture_output=True, text=True,
                              timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0 and not (proc.stdout or '').strip():
        return None
    return (proc.stdout or '').splitlines()


def _fingerprints_in(lines):
    """The SHA1 fingerprints mokutil printed, lower-case, without colons."""
    out = set()
    for line in lines or []:
        line = line.strip()
        if line.lower().startswith('sha1 fingerprint:'):
            out.add(line.split(':', 1)[1].strip().replace(':', '').lower())
    return out


def _mok_enrolment_state(cert_path=_MOK_PUBLIC_CERT, mokutil=_mokutil_lines):
    """What is known about this machine's own Secure Boot key.

    Returns None when the machine has no staged certificate (a BIOS install,
    an install that skipped enrolment, or a release before the certificate
    was staged) — there is nothing to advise. Otherwise a dict:
        enrolled    True / False / None (mokutil unavailable)
        queued      True / False / None — an enrolment request still waits
                    for the next start
        secure_boot True / False / None — the firmware's current state
        fingerprint the certificate's SHA1, for the person to compare
    """
    try:
        with open(cert_path, 'rb') as fh:
            der = fh.read()
    except OSError:
        return None
    if not der:
        return None
    fingerprint = hashlib.sha1(der).hexdigest()
    enrolled_lines = mokutil('--list-enrolled')
    enrolled = None if enrolled_lines is None else fingerprint in _fingerprints_in(enrolled_lines)
    queued_lines = mokutil('--list-new')
    queued = None if queued_lines is None else fingerprint in _fingerprints_in(queued_lines)
    sb_lines = mokutil('--sb-state')
    if sb_lines is None:
        secure_boot = None
    else:
        text = ' '.join(sb_lines).lower()
        secure_boot = True if 'enabled' in text else (False if 'disabled' in text else None)
    return {'enrolled': enrolled, 'queued': queued, 'secure_boot': secure_boot,
            'fingerprint': fingerprint}


def _secure_boot_card_text(state):
    """(title, body, action) for the card, or None when nothing needs saying."""
    if state is None or state['enrolled'] is not False:
        return None
    pretty = ':'.join(state['fingerprint'][i:i + 2] for i in range(0, 40, 2))
    if state['queued']:
        body = ('This machine signs its own boot loader and kernels with a key '
                'made during the install, and that key is not enrolled in the '
                'firmware yet. At the next start, with Secure Boot on or off, a '
                'blue screen (MokManager) offers to enrol it: press a key within '
                '10 seconds, then type the enrolment password you set for the '
                'request. If the 10 seconds pass, the request is gone.')
    else:
        body = ('This machine signs its own boot loader and kernels with a key '
                'made during the install, and that key is not enrolled in the '
                'firmware. No enrolment request is waiting, so the next start '
                'with Secure Boot on would stop at a "Verification failed" '
                'menu.')
    action = ('If MokManager does not appear, or the boot stops at '
              '"Verification failed": choose "Enroll key from disk", open the '
              'boot partition, pick ' + _MOK_ESP_PATH_WORDS + ', then Continue and '
              'reboot. No password is needed on that path. The key\'s '
              'fingerprint is ' + pretty + '.')
    if state['secure_boot'] is True:
        title = 'Secure Boot is on but this machine\'s key is not enrolled'
    elif state['secure_boot'] is False:
        title = 'Secure Boot is off — enrol this machine\'s key before turning it on'
    else:
        title = 'This machine\'s Secure Boot key is not enrolled'
    return (title, body, action)


# Is this machine's signing key protected by a passphrase? (2026-09-17)
#
# The key that signs this machine's boot images and driver modules is encrypted
# at rest since 2026-09-17. A machine installed before that carries one with no
# passphrase, which is the state where any process running as root can sign a
# boot image the firmware trusts.
#
# This page runs as the person and CANNOT read the key: it lives in a directory
# readable only by root, which is correct and is not going to change for the
# sake of a status line. What it reads instead is a small world-readable record
# that the two places which change the state write — the installer when it
# generates the key, and the signing helper when it protects an older one. The
# record is plain text a person can read with cat, which is the point.
#
# No record is its own answer. A machine installed before the change has no
# record and an unprotected key, and saying "protected" there would be the exact
# kind of reassuring silence this whole change exists to remove.
_MOK_PROTECTION_RECORD = '/etc/intergenos/mok-key-protection'


def _signing_key_protected(path=_MOK_PROTECTION_RECORD):
    """True, False, or None when there is no record or it cannot be understood."""
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            text = fh.read()
    except OSError:
        return None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        if key.strip() != 'protected':
            continue
        value = value.strip().lower()
        if value in ('yes', 'true', '1'):
            return True
        if value in ('no', 'false', '0'):
            return False
        return None
    return None


def _signing_key_card_text(protected):
    """(title, body, action) for the card, or None when nothing needs saying.

    Silence on a protected key is deliberate: the page advises, it does not
    congratulate, and a first login that lists everything that is fine teaches a
    person to skim past the one thing that is not.
    """
    if protected is True:
        return None
    if protected is False:
        title = 'This machine\'s signing key has no passphrase'
        body = ('The key that signs this machine\'s boot images and driver '
                'modules is stored without a passphrase, so any program running '
                'as root can sign one in your name. Machines installed before '
                'September 2026 are all in this state.')
    else:
        title = 'This machine\'s signing key is not recorded as protected'
        body = ('Nothing on this machine records whether the key that signs its '
                'boot images and driver modules has a passphrase. Machines '
                'installed before September 2026 have no such record and no '
                'passphrase, which means any program running as root can sign '
                'in your name.')
    action = ('The next kernel or graphics-driver update will offer to set a '
              'passphrase for it, and will ask for that passphrase each time '
              'this machine signs something afterwards. To do it now, at a '
              'terminal: sudo pkm reinstall linux-kernel')
    return (title, body, action)


def _machine_has_a_signing_key(cert_path=_MOK_PUBLIC_CERT):
    """Whether this machine has a signing key at all.

    A BIOS install has none and signs nothing, so telling that machine its
    signing key is not recorded as protected would be advice about something
    that does not exist. The public certificate copy is the readable signal:
    it is staged beside the key on every install that makes one.
    """
    try:
        with open(cert_path, 'rb') as fh:
            return bool(fh.read())
    except OSError:
        return False


def _build_signing_key_card(protected=None, has_key=None):
    """The advisory box for the welcome page, or None when it has nothing to say."""
    if has_key is None:
        has_key = _machine_has_a_signing_key()
    if not has_key:
        return None
    if protected is None:
        protected = _signing_key_protected()
    text = _signing_key_card_text(protected)
    if text is None:
        return None
    title, body, action = text
    return _advisory_box(title, body, action)


def _advisory_box(title, body, action, extra=''):
    """One advisory box: a title, what is true, what to do, an optional line."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    box.add_css_class('intergen-advisory')
    box.set_halign(Gtk.Align.CENTER)
    t = Gtk.Label(label=title)
    t.add_css_class('intergen-advisory-title')
    t.set_justify(Gtk.Justification.CENTER)
    t.set_wrap(True)
    box.append(t)
    b = Gtk.Label(label=body)
    b.add_css_class('intergen-advisory-text')
    b.set_justify(Gtk.Justification.CENTER)
    b.set_wrap(True)
    b.set_max_width_chars(88)
    box.append(b)
    a = Gtk.Label(label=action)
    a.add_css_class('intergen-advisory-action')
    a.set_justify(Gtk.Justification.CENTER)
    a.set_wrap(True)
    a.set_max_width_chars(88)
    box.append(a)
    if extra:
        c = Gtk.Label(label=extra)
        c.add_css_class('intergen-advisory-text')
        c.set_justify(Gtk.Justification.CENTER)
        c.set_wrap(True)
        c.set_max_width_chars(88)
        box.append(c)
    return box


def _build_secure_boot_card(state=None):
    """The advisory box for the welcome page, or None when it has nothing to say."""
    if state is None:
        state = _mok_enrolment_state()
    text = _secure_boot_card_text(state)
    if text is None:
        return None
    title, body, action = text
    return _advisory_box(title, body, action, _firmware_ca_line())


def _firmware_ca_line():
    """The installer's firmware-database sentence, when its module is present
    on this system (the installer package ships it); empty otherwise."""
    try:
        from installer.backend.mok_guidance import firmware_ca_line
    except Exception:
        return ''
    try:
        return firmware_ca_line() or ''
    except Exception:
        return ''


# ---------------------------------------------------------------------------
# Prior machine owner keys: did the retirement the person asked for happen?
# (R001.3 row 10)
#
# When a person asks during the install to retire the machine owner keys that
# earlier installs left in the firmware, the installer writes each chosen
# certificate to /var/lib/intergen/mok/enrolled/retire-<fingerprint>.der and
# asks for its deletion. MokManager does the deleting, at its own prompt, at the
# next start, with Secure Boot on or off — a prompt that waits ten seconds and
# is easy to miss, after which the request is dropped and the key store is left
# exactly as it was. That is the safe direction, but it is silent:
# without this card the person would believe old keys were retired while the
# machine still trusts them. This card reads the request files, asks mokutil
# what is enrolled and which deletions it still holds, and says which of the two
# happened. It only ever READS, and it is silent when every requested key is
# gone or when nobody asked for anything.
# ---------------------------------------------------------------------------
_MOK_RETIRE_DIR = '/var/lib/intergen/mok/enrolled'
_MOK_RETIRE_PREFIX = 'retire-'
_MOK_RETIRE_SUFFIX = '.der'


def _mok_retirement_state(retire_dir=_MOK_RETIRE_DIR, mokutil=_mokutil_lines,
                          decisions_path=None):
    """What became of the prior-key retirement this install asked for.

    Returns None when nothing was asked for (no request file) or when mokutil
    cannot be asked at all — in both cases there is nothing this page can
    honestly say. Otherwise a dict:
        requested   the fingerprints the install asked the firmware to delete
        still_trusted  requested keys the firmware still trusts and holds no
                       deletion for any more — the missed-prompt case
        waiting     requested keys whose deletion the firmware still holds
        gone        requested keys the firmware no longer trusts
    A request file's name carries the fingerprint, and the file's own SHA-1 is
    that same fingerprint, so the name is checked against the bytes and a file
    whose name and content disagree is ignored rather than trusted.

    ON A REAL MACHINE THIS DIRECTORY CANNOT BE LISTED BY THE PERSON. Its parent
    is mode 0700 root:root, this page runs as the person, and the listing raises
    PermissionError — so this card was silent on every installed machine,
    measured 2026-09-17 on a workstation whose firmware trusts four machine
    owner certificates. The fallback is the world-readable record the install
    writes: when the directory cannot be listed, the fingerprints it marks as
    retired ARE the request list. `from_record` says which of the two was read,
    because a card that never saw the request files must not print their names
    as though it had.
    """
    from_record = False
    try:
        names = sorted(os.listdir(retire_dir))
    except OSError:
        names = None
    if names is None:
        decisions = _prior_key_decisions(
            _MOK_DECISION_RECORD if decisions_path is None else decisions_path)
        requested = sorted(f for f, decision in decisions.items()
                           if decision == 'retired')
        if not requested:
            return None
        from_record = True
        return _retirement_state_from(requested, mokutil, from_record)
    requested = []
    for name in names:
        if not (name.startswith(_MOK_RETIRE_PREFIX)
                and name.endswith(_MOK_RETIRE_SUFFIX)):
            continue
        claimed = name[len(_MOK_RETIRE_PREFIX):-len(_MOK_RETIRE_SUFFIX)].lower()
        try:
            with open(os.path.join(retire_dir, name), 'rb') as fh:
                der = fh.read()
        except OSError:
            continue
        if not der or hashlib.sha1(der).hexdigest() != claimed:
            continue
        requested.append(claimed)
    if not requested:
        return None
    return _retirement_state_from(requested, mokutil, from_record)


def _retirement_state_from(requested, mokutil, from_record):
    """What the firmware says about the keys an install asked it to remove."""
    enrolled_lines = mokutil('--list-enrolled')
    if enrolled_lines is None:
        return None
    enrolled = _fingerprints_in(enrolled_lines)
    waiting_lines = mokutil('--list-delete')
    waiting = set() if waiting_lines is None else _fingerprints_in(waiting_lines)
    return {
        'requested': requested,
        'still_trusted': [f for f in requested if f in enrolled and f not in waiting],
        'waiting': [f for f in requested if f in waiting],
        'gone': [f for f in requested if f not in enrolled],
        'from_record': from_record,
    }


def _count_words(n, singular, plural=None):
    """"one machine owner key" / "three machine owner keys" — small counts as
    words, because a person reads a sentence, not a number."""
    names = {1: 'one', 2: 'two', 3: 'three', 4: 'four', 5: 'five',
             6: 'six', 7: 'seven', 8: 'eight', 9: 'nine', 10: 'ten'}
    word = names.get(n, str(n))
    if plural is None:
        plural = singular + 's'
    return f"{word} {singular if n == 1 else plural}"


def _prior_key_card_text(state):
    """(title, body, action) for the card, or None when nothing needs saying."""
    if state is None:
        return None
    missed = state['still_trusted']
    waiting = state['waiting']
    if not missed and not waiting:
        return None
    asked = _count_words(len(state['requested']), 'machine owner key')
    if missed:
        title = ('An older Secure Boot key you asked to retire is still trusted'
                 if len(missed) == 1 else
                 'Older Secure Boot keys you asked to retire are still trusted')
        body = ('During the install you asked to retire ' + asked + ' left in the '
                'firmware by earlier installs. '
                + _count_words(len(missed), 'of them is', 'of them are')
                + ' still trusted: the firmware asks you to confirm a removal at '
                  'its own prompt, that prompt waits about 10 seconds, and when it '
                  'is missed the request is dropped. Nothing was removed and '
                  'nothing was damaged — the machine simply still trusts the same '
                  'keys it did before.')
        if state.get('from_record'):
            # The request files were never seen — only the record that says a
            # removal was asked for — so this names the documented path rather
            # than file names it cannot vouch for.
            action = ('To ask again, in a terminal: mokutil --export writes '
                      'every trusted certificate to a file here, and sudo '
                      'mokutil --delete <file> queues one for removal. Restart, '
                      'press a key within 10 seconds on the blue screen, and '
                      'confirm it with the password mokutil asked you to set. '
                      'The fingerprints still trusted:\n'
                      + '\n'.join('  ' + ':'.join(f[i:i + 2]
                                                  for i in range(0, 40, 2))
                                   for f in missed))
        else:
            action = ('To ask again, run this, restart, press a key within 10 '
                      'seconds on the blue screen, and confirm the removal with '
                      'the password mokutil asked you to set:\n'
                      'sudo mokutil --delete '
                      + ' '.join(os.path.join(_MOK_RETIRE_DIR,
                                              _MOK_RETIRE_PREFIX + f + _MOK_RETIRE_SUFFIX)
                                 for f in missed))
        return (title, body, action)
    title = ('A Secure Boot key you asked to retire is still waiting for the firmware'
             if len(waiting) == 1 else
             'Secure Boot keys you asked to retire are still waiting for the firmware')
    body = ('During the install you asked to retire ' + asked + ' left in the '
            'firmware by earlier installs. The firmware still holds '
            + _count_words(len(waiting), 'request', 'requests')
            + ': the next start asks you, with Secure Boot on or off. Press a '
              'key within 10 seconds on the blue screen, then confirm the removal '
              'with the password of that request: your enrolment password, or, if '
              'you asked again, the one mokutil asked you to set. Until then the '
              'key stays trusted.')
    action = ('Restart and answer that prompt. If you miss it, '
              'the request is dropped and this page will say so — nothing is '
              'removed without your answer.')
    return (title, body, action)


def _build_prior_key_card(state=None):
    """The retirement advisory for the welcome page, or None when silent."""
    if state is None:
        state = _mok_retirement_state()
    text = _prior_key_card_text(state)
    if text is None:
        return None
    return _advisory_box(*text)


# ---------------------------------------------------------------------------
# What the install decided about earlier machine owner keys
#
# The install writes a world-readable record of the earlier keys the person
# chose to keep or to retire, one fingerprint per line, kept= or retired=. The
# retirement card above reads it when the request directory cannot be listed,
# which is the case on every installed machine.
# ---------------------------------------------------------------------------
_MOK_DECISION_RECORD = '/etc/intergenos/mok-prior-keys'


def _prior_key_decisions(path=_MOK_DECISION_RECORD):
    """{fingerprint: 'kept' | 'retired'} from the install's own record.

    An absent record supplies no recorded choice to keep or retire a key.
    It is not an error and it is not a decision.
    """
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            text = fh.read()
    except OSError:
        return {}
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        key = key.strip().lower()
        value = value.strip().lower()
        if key in ('kept', 'retired') and re.fullmatch(r'[0-9a-f]{40}', value):
            out[value] = key
    return out


def build_welcome_page():
    """Page 1: Welcome — brand moment."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
    box.set_valign(Gtk.Align.CENTER)
    box.set_halign(Gtk.Align.CENTER)
    box.set_margin_top(40)
    box.set_margin_bottom(48)

    # Brand moment — the ECG pulse hero (the system has a heartbeat).
    # Shipped at /usr/share/intergenos; repo path is the dev/render fallback.
    for _hero in ('/usr/share/intergenos/intergenos_pulse_forge_hero.png',
                  '/mnt/intergenos/assets/intergen-mark/png/intergenos_pulse_forge_hero.png'):
        if os.path.exists(_hero):
            pulse = Gtk.Picture.new_for_filename(_hero)
            pulse.set_content_fit(Gtk.ContentFit.CONTAIN)
            pulse.set_size_request(460, 150)
            pulse.set_halign(Gtk.Align.CENTER)
            pulse.add_css_class('welcome-pulse')
            box.append(pulse)
            break

    title = Gtk.Label(label='Welcome to InterGenOS')
    title.add_css_class('welcome-title')
    box.append(title)

    subtitle = Gtk.Label(
        label='You\'re now running a system built from source — every '
              'package compiled deliberately, every default chosen by '
              'someone who actually uses it.\n\n'
              'The next few steps make it yours: appearance, extensions, '
              'terminal prompt, your local AI assistant.'
    )
    subtitle.add_css_class('welcome-subtitle')
    subtitle.set_justify(Gtk.Justification.CENTER)
    subtitle.set_wrap(True)
    subtitle.set_max_width_chars(70)
    box.append(subtitle)

    # The Secure Boot key advisory (row 37): shown only when the machine's
    # own key is staged and not enrolled; silent everywhere else.
    sb_card = _build_secure_boot_card()
    if sb_card is not None:
        box.append(sb_card)

    # Whether this machine's signing key has a passphrase on it (2026-09-17):
    # shown when it does not, or when nothing records that it does — which is
    # every machine installed before that date. Silent on a machine with no
    # signing key, and silent once the key is protected.
    protection_card = _build_signing_key_card()
    if protection_card is not None:
        box.append(protection_card)

    # The prior-key retirement advisory (row 10): shown only when a retirement
    # this install asked for has not happened yet; silent everywhere else.
    prior_card = _build_prior_key_card()
    if prior_card is not None:
        box.append(prior_card)

    return wrap_with_background(box, 'welcome-bg', scroll=True)


def build_appearance_page():
    """Page 2: Theme gallery with curated combos and thumbnails."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    box.set_margin_top(24)
    box.set_margin_bottom(24)
    box.set_margin_start(24)
    box.set_margin_end(24)

    title = Gtk.Label(label='Choose Your Look')
    title.add_css_class('page-title')
    box.append(title)

    subtitle = Gtk.Label(
        label='Pick a style. You can change it anytime by re-running this '
              'welcomer.')
    subtitle.add_css_class('page-subtitle')
    box.append(subtitle)

    # Scrollable theme list
    scrolled = Gtk.ScrolledWindow()
    scrolled.set_vexpand(True)
    scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

    list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    list_box.set_margin_top(8)
    scrolled.set_child(list_box)
    box.append(scrolled)

    in_force = theme_in_force()
    current_theme = [in_force]
    preview_images = []
    first_check = None
    checks = []
    descriptions = []
    # True while a choice that could not be applied is put back, so the row
    # drawn before becoming chosen again applies nothing.
    putting_back = [False]

    # Previews directory — FLUX images go here later
    preview_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'previews')

    for i, combo in enumerate(THEME_COMBOS):
        # Each theme is a horizontal box: [radio + text] [preview thumbnail]
        row_frame = Gtk.Frame()
        row_frame.add_css_class('transparent-group')

        row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        row_box.add_css_class('theme-row-box')
        row_frame.set_child(row_box)

        # Left side: radio + text
        left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        left.set_hexpand(True)
        left.set_valign(Gtk.Align.CENTER)

        check = Gtk.CheckButton()
        if first_check is None:
            first_check = check
        else:
            check.set_group(first_check)
        # Chosen only when the machine is in this look: a look the person
        # put together elsewhere is drawn with no row chosen.
        check.set_active(i == in_force)
        checks.append(check)

        left.append(check)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        name_label = Gtk.Label(label=combo['name'], xalign=0)
        name_label.add_css_class('heading')
        text_box.append(name_label)

        desc_label = Gtk.Label(label=combo['description'], xalign=0)
        desc_label.add_css_class('dim-label')
        desc_label.add_css_class('caption')
        desc_label.set_wrap(True)
        descriptions.append((desc_label, combo['description']))
        text_box.append(desc_label)

        # Show what's in the combo
        details = f"{combo['icon_theme']}  •  {combo['cursor_theme']}"
        detail_label = Gtk.Label(label=details, xalign=0)
        detail_label.add_css_class('dim-label')
        detail_label.add_css_class('caption')
        text_box.append(detail_label)

        left.append(text_box)
        row_box.append(left)

        # Right side: preview thumbnail
        # Check for preview image: previews/<theme_name>.png
        safe_name = combo['name'].lower().replace(' ', '-')
        preview_path = os.path.join(preview_dir, f'{safe_name}.png')

        preview = Gtk.Box()
        preview.add_css_class('theme-preview')
        preview.set_size_request(160, 100)
        preview.set_valign(Gtk.Align.CENTER)

        if os.path.exists(preview_path):
            picture = Gtk.Picture.new_for_filename(preview_path)
            picture.set_content_fit(Gtk.ContentFit.COVER)
            picture.set_size_request(160, 100)
            preview.append(picture)
        else:
            # Placeholder — show color swatch based on theme
            placeholder = Gtk.Label(label='Preview')
            placeholder.add_css_class('dim-label')
            # Centred in the box, not at its left edge (the box is horizontal).
            placeholder.set_hexpand(True)
            placeholder.set_halign(Gtk.Align.CENTER)
            placeholder.set_valign(Gtk.Align.CENTER)
            preview.append(placeholder)
            preview.set_halign(Gtk.Align.CENTER)

        preview_images.append(preview)
        row_box.append(preview)

        def on_toggled(button, idx=i):
            if not button.get_active() or putting_back[0]:
                return
            reason = apply_theme(THEME_COMBOS[idx])
            if reason is None:
                current_theme[0] = idx
                for label, words in descriptions:
                    label.set_label(words)
            else:
                # The look did not change, so the row drawn before is drawn
                # chosen again, and the reason goes on the row the person
                # chose, where they are looking.
                putting_back[0] = True
                try:
                    if current_theme[0] is None:
                        button.set_active(False)
                    else:
                        checks[current_theme[0]].set_active(True)
                finally:
                    putting_back[0] = False
                descriptions[idx][0].set_label(reason)
            # Update preview borders
            for j, p in enumerate(preview_images):
                if j == current_theme[0]:
                    p.add_css_class('theme-preview-active')
                else:
                    p.remove_css_class('theme-preview-active')

        check.connect('toggled', on_toggled)

        # Make entire row clickable
        gesture = Gtk.GestureClick()
        def on_row_click(g, n, x, y, chk=check):
            chk.set_active(True)
        gesture.connect('pressed', on_row_click)
        row_frame.add_controller(gesture)

        list_box.append(row_frame)

    # Set initial active border
    if in_force is not None:
        preview_images[in_force].add_css_class('theme-preview-active')

    return wrap_with_background(box, 'appearance-bg')


# ── Layout choice (GNOME top bar, Windows-style taskbar, top bar + dock) ───
# Greenlit 2026-06-10 (G3-20): the page AFTER the Theme page. The image ships
# the top bar with the dock (decided 2026-11-18; see the 91 gschema override);
# the stock top bar alone and the taskbar are choices here. The page draws chosen
# the layout the machine is in, and a choice APPLIES live by toggling the
# layout extensions. The dock's *look* ships as a dconf system db
# (intergenos-default-settings) so it stays authoritative + updatable; this
# page only flips which layout extensions are enabled — it does not write
# per-user dconf overrides.
LAYOUT_DTP = 'dash-to-panel@jderose9.github.com'
LAYOUT_ARCMENU = 'arcmenu@arcmenu.com'
LAYOUT_DTD = 'dash-to-dock@micxgx.gmail.com'

LAYOUT_CHOICES = [
    {
        'id': 'gnome',
        'name': 'GNOME top bar + dock',
        'description': 'The layout InterGenOS starts with: a top bar with '
                       'Activities and a dock for your apps.',
        'detail': 'Top bar  •  app dock  •  Activities overview',
    },
    {
        'id': 'stock',
        'name': 'GNOME top bar',
        'description': 'The stock GNOME layout: a top bar with Activities, '
                       'and your apps in the overview.',
        'detail': 'Top bar  •  Activities overview',
    },
    {
        'id': 'windows',
        'name': 'Windows-style taskbar',
        'description': 'A familiar bottom taskbar with a start button — the '
                       'easiest move from Windows.',
        'detail': 'Bottom bar  •  start menu  •  system tray',
    },
]

# The layout extensions each layout runs (True) and does not run (False).
LAYOUT_EXTENSIONS = {
    'stock': {LAYOUT_DTP: False, LAYOUT_ARCMENU: False, LAYOUT_DTD: False},
    'windows': {LAYOUT_DTP: True, LAYOUT_ARCMENU: True, LAYOUT_DTD: False},
    'gnome': {LAYOUT_DTP: False, LAYOUT_ARCMENU: False, LAYOUT_DTD: True},
}


def layout_in_force(enabled):
    """The id of the layout the machine is in, read from its enabled
    extensions, or None when they match no layout on the page (a mix made on
    the Extensions page)."""
    for choice in LAYOUT_CHOICES:
        runs = LAYOUT_EXTENSIONS[choice['id']]
        if all((uuid in enabled) == on for uuid, on in runs.items()):
            return choice['id']
    return None


def apply_layout(choice_id):
    """Apply a desktop layout live by toggling the layout extensions.

    The list's order is kept and intergen-no-overview stays first, as the 91
    gschema override ships it.
    """
    enabled = _enabled_extensions_list()
    for uuid, on in LAYOUT_EXTENSIONS[choice_id].items():
        if on and uuid not in enabled:
            enabled.append(uuid)
        elif not on and uuid in enabled:
            enabled.remove(uuid)
    return set_enabled_extensions(enabled)


# The shape every layout example is measured at: the layout previews are
# drawn at 400x250, the box's own 200x125 at twice the scale.
LAYOUT_EXAMPLE_SIZE = (400, 250)


class LayoutExample(GObject.Object, Gdk.Paintable):
    """A layout's example image, drawn whole and centred in a box of the
    example shape. It reports that shape as its own size, so a row whose
    image has another shape (the stock layout's is a 1920x1080 screen
    capture, wider than the box) is measured and drawn in the same box as
    the rows whose images have the box's shape."""

    def __init__(self, path, size=LAYOUT_EXAMPLE_SIZE):
        super().__init__()
        self.path = path
        self.texture = Gdk.Texture.new_from_filename(path)
        self.size = size

    def do_get_intrinsic_width(self):
        return self.size[0]

    def do_get_intrinsic_height(self):
        return self.size[1]

    def drawn_rect(self, width, height):
        """Where the image is drawn in a box of width by height: scaled to
        fit whole, centred."""
        tw, th = self.texture.get_width(), self.texture.get_height()
        scale = min(width / tw, height / th)
        w, h = tw * scale, th * scale
        return ((width - w) / 2.0, (height - h) / 2.0, w, h)

    def do_snapshot(self, snapshot, width, height):
        x, y, w, h = self.drawn_rect(width, height)
        snapshot.save()
        snapshot.translate(Graphene.Point().init(x, y))
        self.texture.snapshot(snapshot, w, h)
        snapshot.restore()


def build_layout_page():
    """Layout page (after Appearance): the GNOME top bar, a Windows-style
    taskbar, or the top bar with the dock the image ships, drawn as the
    machine is."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    box.set_margin_top(24)
    box.set_margin_bottom(24)
    box.set_margin_start(24)
    box.set_margin_end(24)

    title = Gtk.Label(label='Choose Your Layout')
    title.add_css_class('page-title')
    box.append(title)

    subtitle = Gtk.Label(
        label='How should your desktop be arranged? You can change this '
              'anytime by re-running this welcomer.')
    subtitle.add_css_class('page-subtitle')
    box.append(subtitle)

    list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    list_box.set_margin_top(8)
    list_box.set_vexpand(True)
    box.append(list_box)

    preview_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'previews')
    rows = []
    first_check = None
    in_force = layout_in_force(get_enabled_extensions())
    # True while the page draws the machine again: a row that becomes chosen
    # then is the layout already in force, so nothing is applied.
    redrawing = [False]
    descriptions = {}

    def mark_chosen_preview():
        for _cid, row_check, row_preview in rows:
            if row_check.get_active():
                row_preview.add_css_class('theme-preview-active')
            else:
                row_preview.remove_css_class('theme-preview-active')

    for choice in LAYOUT_CHOICES:
        row_frame = Gtk.Frame()
        row_frame.add_css_class('transparent-group')
        row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        row_box.add_css_class('theme-row-box')
        row_frame.set_child(row_box)

        left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        left.set_hexpand(True)
        left.set_valign(Gtk.Align.CENTER)

        check = Gtk.CheckButton()
        if first_check is None:
            first_check = check
        else:
            check.set_group(first_check)
        # Chosen only when the machine is in this layout: a machine in none
        # of them is drawn with no row chosen.
        check.set_active(choice['id'] == in_force)
        left.append(check)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        name_label = Gtk.Label(label=choice['name'], xalign=0)
        name_label.add_css_class('heading')
        text_box.append(name_label)
        desc_label = Gtk.Label(label=choice['description'], xalign=0)
        desc_label.add_css_class('dim-label')
        desc_label.add_css_class('caption')
        desc_label.set_wrap(True)
        desc_label.set_max_width_chars(42)
        descriptions[choice['id']] = (desc_label, choice['description'])
        text_box.append(desc_label)
        detail_label = Gtk.Label(label=choice['detail'], xalign=0)
        detail_label.add_css_class('dim-label')
        detail_label.add_css_class('caption')
        text_box.append(detail_label)
        left.append(text_box)
        row_box.append(left)

        preview = Gtk.Box()
        preview.add_css_class('theme-preview')
        preview.set_size_request(200, 125)
        preview.set_valign(Gtk.Align.CENTER)
        preview_path = os.path.join(preview_dir, f"layout-{choice['id']}.png")
        if os.path.exists(preview_path):
            # Drawn whole and centred in the box: the stock layout's example is
            # a capture of a 1920x1080 screen, wider than the box, and covering
            # the box would cut both ends of its top bar off.
            picture = Gtk.Picture.new_for_paintable(LayoutExample(preview_path))
            picture.set_content_fit(Gtk.ContentFit.CONTAIN)
            picture.set_size_request(200, 125)
            preview.append(picture)
        else:
            placeholder = Gtk.Label(label='Preview')
            placeholder.add_css_class('dim-label')
            # The box is horizontal: without hexpand the label keeps its own
            # width at the box's left edge.
            placeholder.set_hexpand(True)
            placeholder.set_halign(Gtk.Align.CENTER)
            placeholder.set_valign(Gtk.Align.CENTER)
            preview.append(placeholder)
        rows.append((choice['id'], check, preview))
        row_box.append(preview)

        # A choice is applied when the person makes it. The row already
        # chosen is the layout in force, and choosing it again emits nothing.
        def on_toggled(button, cid=choice['id']):
            if button.get_active() and not redrawing[0]:
                reason = apply_layout(cid)
                if reason is None:
                    for label, words in descriptions.values():
                        label.set_label(words)
                else:
                    # Nothing was written, so the page draws the layout the
                    # machine is still in, and the reason goes on the row the
                    # person chose.
                    refresh_from_machine()
                    descriptions[cid][0].set_label(reason)
            mark_chosen_preview()
        check.connect('toggled', on_toggled)

        gesture = Gtk.GestureClick()
        def on_row_click(g, n, x, y, chk=check):
            chk.set_active(True)
        gesture.connect('pressed', on_row_click)
        row_frame.add_controller(gesture)

        list_box.append(row_frame)

    def refresh_from_machine(*_args):
        # Every page is built when the Welcomer starts, and the Extensions
        # page after this one changes the same list, so each time this page
        # is shown it draws the layout the machine is in now.
        now = layout_in_force(get_enabled_extensions())
        redrawing[0] = True
        try:
            for cid, row_check, _row_preview in rows:
                row_check.set_active(cid == now)
        finally:
            redrawing[0] = False
        mark_chosen_preview()

    box.connect('map', refresh_from_machine)
    mark_chosen_preview()

    # Three rows take most of the window's height, so the page scrolls rather
    # than clips when its text is drawn larger.
    return wrap_with_background(box, 'appearance-bg', scroll=True)


def build_extensions_page():
    """Page 3: Extension picker by category."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    box.set_margin_top(24)
    box.set_margin_bottom(24)
    box.set_margin_start(24)
    box.set_margin_end(24)

    title = Gtk.Label(label='Extensions')
    title.add_css_class('page-title')
    box.append(title)

    subtitle = Gtk.Label(
        label='These are pre-installed and ready to go. Toggle what you want.'
    )
    subtitle.add_css_class('page-subtitle')
    box.append(subtitle)

    # Shown when the Next could not write the switches changed: why, above
    # the switches, which are drawn from the machine again.
    status = Gtk.Label(xalign=0)
    status.set_wrap(True)
    status.add_css_class('dim-label')
    status.add_css_class('caption')
    status.set_visible(False)
    box.append(status)

    scrolled = Gtk.ScrolledWindow()
    scrolled.set_vexpand(True)
    scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    scrolled.set_child(inner)
    box.append(scrolled)

    enabled = get_enabled_extensions()
    switches = {}
    # The state each switch was last drawn in from the machine. A switch the
    # person changed is one that differs from it, and those are the only
    # extensions this page's Next writes.
    drawn_state = {}

    for category, extensions in EXTENSION_GROUPS.items():
        group = Adw.PreferencesGroup()
        group.set_title(category)
        inner.append(group)

        for uuid, name, description in extensions:
            row = Adw.SwitchRow()
            row.set_title(name)
            row.set_subtitle(description)
            row.set_active(uuid in enabled)
            switches[uuid] = row
            drawn_state[uuid] = uuid in enabled
            group.add(row)

    def refresh_from_machine(*_args):
        # Every page is built when the Welcomer starts, and the Layout page
        # before this one changes the same list, so each time this page is
        # shown it draws the machine again. A switch the person changed here
        # and has not applied yet keeps the person's setting.
        live = get_enabled_extensions()
        for uuid, row in switches.items():
            changed = row.get_active() != drawn_state[uuid]
            drawn_state[uuid] = uuid in live
            if not changed:
                row.set_active(drawn_state[uuid])

    box.connect('map', refresh_from_machine)

    def collect_extensions():
        # The machine's own list, in its order, with only the switches the
        # person changed on this page applied to it: a switch turned off
        # leaves its place, a switch turned on joins the end. Everything else
        # in the list (the InterGenOS infrastructure extensions, the AI panel,
        # a layout chosen on the Layout page) is left exactly as it is, and
        # when the person changed nothing the list comes back unchanged.
        result = _enabled_extensions_list()
        for uuid, row in switches.items():
            on = row.get_active()
            if on != drawn_state[uuid]:
                if on and uuid not in result:
                    result.append(uuid)
                elif not on and uuid in result:
                    result.remove(uuid)
        return result

    def apply_changes():
        # The Next's write. Returns None when the machine holds the switches
        # as drawn, or the reason it does not: nothing was written then, so
        # the switches are drawn from the machine again and the page says why.
        reason = set_enabled_extensions(collect_extensions())
        if reason is None:
            for uuid, row in switches.items():
                drawn_state[uuid] = row.get_active()
            status.set_visible(False)
            return None
        live = get_enabled_extensions()
        for uuid, row in switches.items():
            drawn_state[uuid] = uuid in live
            row.set_active(drawn_state[uuid])
        status.set_label(reason)
        status.set_visible(True)
        return reason

    box._apply_changes = apply_changes
    wrapped = wrap_with_background(box, 'extensions-bg')
    wrapped._apply_changes = apply_changes
    return wrapped


PROMPT_OPTIONS = [
    {
        'id': 'stock',
        'name': 'Stock',
        'description': 'Clean classic bash prompt — minimal, universal, '
                       'no extra processing on each line.',
        'example': '[user@intergenos][<~/projects>]:$ ',
    },
    {
        'id': 'starship',
        'name': 'Starship',
        'description': 'Minimal, fast, contextual — shows git branch, '
                       'language version, exit code, command duration.',
        'example': '~/projects on  main [!?] via  v22 ❯ ',
    },
]


STARSHIP_INIT_LINE = 'eval "$(starship init bash)"'
STARSHIP_BLOCK_START = '# >>> intergen-welcome: starship >>>'
STARSHIP_BLOCK_END = '# <<< intergen-welcome: starship <<<'


def prompt_in_force():
    """'starship' when ~/.bashrc carries the starship block this page writes,
    'stock' when it does not, or None when ~/.bashrc cannot be read."""
    import pathlib
    bashrc = pathlib.Path.home() / '.bashrc'
    try:
        content = bashrc.read_text() if bashrc.exists() else ''
    except (OSError, UnicodeDecodeError):
        return None
    in_block = False
    for line in content.split('\n'):
        stripped = line.strip()
        if stripped == STARSHIP_BLOCK_START:
            in_block = True
        elif stripped == STARSHIP_BLOCK_END:
            in_block = False
        elif in_block and stripped == STARSHIP_INIT_LINE:
            return 'starship'
    return 'stock'


PROMPT_NOT_READ = 'Not applied: ~/.bashrc could not be read ({why}), so it was not changed.'
PROMPT_NOT_WRITTEN = 'Not applied: ~/.bashrc could not be written ({why}); it is as it was.'


def _why(exc):
    """An exception as the few words a row can carry."""
    if isinstance(exc, UnicodeDecodeError):
        return 'it holds text that is not UTF-8'
    return getattr(exc, 'strerror', None) or str(exc)


def _replace_whole(path, text):
    """Write text to path whole or not at all: a file beside the one it
    replaces (the link's target, when path is a link, so the link stays),
    with that file's mode, renamed over it once it is written."""
    import tempfile
    target = path.resolve()
    if target.exists():
        mode = target.stat().st_mode & 0o7777
    else:
        umask = os.umask(0)
        os.umask(umask)
        mode = 0o666 & ~umask
    fd, temporary = tempfile.mkstemp(prefix='.bashrc.', dir=target.parent)
    try:
        with os.fdopen(fd, 'w') as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, target)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def apply_prompt(prompt_id):
    """Append or strip the starship init block in ~/.bashrc. Idempotent.

    Returns None when ~/.bashrc carries the prompt chosen, or the reason it
    does not; the file is then as it was. It is replaced whole or not at
    all, so a write that fails (a full or read-only home) cannot cut it short.
    """
    import pathlib
    bashrc = pathlib.Path.home() / '.bashrc'
    starship_line = STARSHIP_INIT_LINE
    marker_start = STARSHIP_BLOCK_START
    marker_end = STARSHIP_BLOCK_END

    try:
        content = bashrc.read_text() if bashrc.exists() else ''
    except (OSError, UnicodeDecodeError) as exc:
        return PROMPT_NOT_READ.format(why=_why(exc))

    # Strip any existing intergen-welcome starship block (idempotent both ways).
    in_block = False
    new_lines = []
    for line in content.split('\n'):
        stripped = line.strip()
        if stripped == marker_start:
            in_block = True
            continue
        if stripped == marker_end:
            in_block = False
            continue
        if not in_block:
            new_lines.append(line)
    content = '\n'.join(new_lines).rstrip('\n')

    # Append the starship block iff the user chose starship.
    if prompt_id == 'starship':
        content += (f'\n\n{marker_start}\n'
                    f'{starship_line}\n'
                    f'{marker_end}\n')
    else:
        content += '\n'

    try:
        _replace_whole(bashrc, content)
    except OSError as exc:
        return PROMPT_NOT_WRITTEN.format(why=_why(exc))
    return None


def build_prompt_page():
    """Page 5: Choose terminal prompt — Stock or Starship.

    Aligns with the D-014 (2026-05-20) ratification: starship ships
    ISO-resident specifically because the first-login welcomer presents
    this toggle.
    """
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    box.set_margin_top(24)
    box.set_margin_bottom(24)
    box.set_margin_start(24)
    box.set_margin_end(24)

    title = Gtk.Label(label='Choose Your Prompt')
    title.add_css_class('page-title')
    box.append(title)

    subtitle = Gtk.Label(
        label='Pick your terminal prompt style. You can change this '
              'anytime by re-running this welcomer or editing ~/.bashrc.'
    )
    subtitle.add_css_class('page-subtitle')
    # Wider than the page at the window's width: unwrapped, it pushed the
    # page's right edge, and the cards' with it, past the right margin.
    subtitle.set_wrap(True)
    subtitle.set_justify(Gtk.Justification.CENTER)
    box.append(subtitle)

    # Two option cards
    cards_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    cards_box.set_margin_top(8)

    first_check = None
    in_force = prompt_in_force()
    # The prompt drawn chosen, kept as choices are applied; a choice that
    # could not be applied puts this row back.
    drawn_prompt = [in_force]
    checks = {}
    descriptions = {}
    putting_back = [False]
    for opt in PROMPT_OPTIONS:
        row_frame = Gtk.Frame()
        row_frame.add_css_class('transparent-group')

        row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        row_box.add_css_class('theme-row-box')
        row_frame.set_child(row_box)

        # Left: radio + name + description
        left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        left.set_hexpand(True)
        left.set_valign(Gtk.Align.CENTER)

        check = Gtk.CheckButton()
        if first_check is None:
            first_check = check
        else:
            check.set_group(first_check)
        # Chosen only when the machine has this prompt, so the re-run the
        # subtitle names as the way to change it starts from the prompt the
        # person has.
        check.set_active(opt['id'] == in_force)
        checks[opt['id']] = check
        left.append(check)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        name_label = Gtk.Label(label=opt['name'], xalign=0)
        name_label.add_css_class('heading')
        text_box.append(name_label)

        desc_label = Gtk.Label(label=opt['description'], xalign=0)
        desc_label.add_css_class('dim-label')
        desc_label.add_css_class('caption')
        desc_label.set_wrap(True)
        desc_label.set_max_width_chars(60)
        descriptions[opt['id']] = (desc_label, opt['description'])
        text_box.append(desc_label)
        left.append(text_box)
        row_box.append(left)

        # Right: monospace example
        example_frame = Gtk.Frame()
        example_frame.add_css_class('prompt-example-frame')
        # The prompt as a terminal draws it, on one line: the card is sized
        # to it.
        example_label = Gtk.Label(label=opt['example'], xalign=0)
        example_label.add_css_class('prompt-example-text')
        example_label.set_margin_top(10)
        example_label.set_margin_bottom(10)
        example_label.set_margin_start(14)
        example_label.set_margin_end(14)
        example_frame.set_child(example_label)
        example_frame.set_hexpand(False)
        example_frame.set_halign(Gtk.Align.END)
        example_frame.set_valign(Gtk.Align.CENTER)
        row_box.append(example_frame)

        def on_toggled(button, prompt_id=opt['id']):
            if not button.get_active() or putting_back[0]:
                return
            reason = apply_prompt(prompt_id)
            if reason is None:
                drawn_prompt[0] = prompt_id
                for label, words in descriptions.values():
                    label.set_label(words)
                return
            # ~/.bashrc is as it was, so the row drawn before is drawn
            # chosen again (none, when none was), and the reason goes on the
            # row the person chose.
            putting_back[0] = True
            try:
                if drawn_prompt[0] in checks:
                    checks[drawn_prompt[0]].set_active(True)
                else:
                    button.set_active(False)
            finally:
                putting_back[0] = False
            descriptions[prompt_id][0].set_label(reason)
        check.connect('toggled', on_toggled)

        # Make entire row clickable.
        gesture = Gtk.GestureClick()
        def on_row_click(g, n, x, y, chk=check):
            chk.set_active(True)
        gesture.connect('pressed', on_row_click)
        row_frame.add_controller(gesture)

        cards_box.append(row_frame)

    box.append(cards_box)

    # Footer hint: prompt activates in new shells.
    hint = Gtk.Label(
        label='Open a new terminal after selecting to see your prompt.'
    )
    hint.add_css_class('dim-label')
    hint.add_css_class('caption')
    hint.set_margin_top(16)
    box.append(hint)

    return wrap_with_background(box, 'shortcuts-bg', scroll=True)


# ── The privileged helper ───────────────────────────────────────────────────
# One helper carries every privileged action this application can take: the
# opt-in service toggles below (the services InterGenOS ships OFF by default,
# security-first) and the name-server selection on the Finding Websites page.
# Each call goes through pkexec — polkit prompts for the admin password (the
# advisory above the toggles says so) — the helper does the whole action, and
# every action is reversible by its counterpart.
PRIVHELPER = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          'intergen-welcome-privhelper')

# toggle key -> the systemd unit whose enabled-state the switch reflects
_SERVICE_UNITS = {
    'printing':  'cups.socket',
    'discovery': 'avahi-daemon.service',
    'ssh':       'sshd.service',
}


def _service_enabled(unit):
    """True if the unit is enabled (persists across boot). Read-only — needs no
    privilege, so the page reflects live state without a password prompt."""
    try:
        r = subprocess.run(['systemctl', 'is-enabled', unit],
                           capture_output=True, text=True, timeout=5)
        return r.returncode == 0 and r.stdout.strip() in ('enabled',
                                                           'enabled-runtime')
    except Exception:
        return False


# pkexec's own exit codes, which are how a privileged action that did not
# happen says WHY it did not happen. Naming them here rather than at each call
# site is what lets every privileged path in this application give the user the
# same three answers instead of one shrug.
#
# Written after a first boot on an installed machine recorded this pair:
#   polkitd: ... FAILED to authenticate to gain authorization for action
#            org.freedesktop.policykit.exec for [the Welcomer]
#   pkexec:  Error executing command as another user: Request dismissed
# Nothing was misconfigured — the person closed the prompt. The Welcomer showed
# them a switch sliding back to off and said nothing at all, which is the same
# thing it would have shown if the action were broken.
# CORRECTED. These were first named 126 "dismissed" and 127 "authentication
# failed", which put the wrong sentence on 127. pkexec's documented behaviour is
# 126 when the AUTHORIZATION COULD NOT BE OBTAINED — the prompt was closed, or
# the password did not match, which the caller cannot tell apart and should not
# pretend to — and 127 when the COMMAND COULD NOT BE EXECUTED, which is not an
# authentication event at all. The tree's own record agrees: model_manager's
# provisioning path reads 127 as "runner missing".
PKEXEC_NOT_AUTHORIZED = 126        # the authorization was not obtained
PKEXEC_COMMAND_NOT_EXECUTED = 127  # the program could not be run


class PrivilegedResult:
    """What happened to one privileged action: whether it ran, and why not."""

    __slots__ = ('ok', 'returncode', 'reason')

    def __init__(self, ok, returncode, reason=None):
        self.ok = ok
        self.returncode = returncode
        self.reason = reason

    def __bool__(self):
        return self.ok


def _pkexec_failure_reason(returncode):
    """One sentence for the user, chosen by what pkexec actually reported.

    The three cases are genuinely different actions on the user's part, and
    collapsing them loses the only one they can fix in the next second.
    """
    if returncode == PKEXEC_NOT_AUTHORIZED:
        return ('Administrator authorization was not given — the password '
                'prompt was closed, or the password did not match — so nothing '
                'was changed. Try again and enter an administrator password.')
    if returncode == PKEXEC_COMMAND_NOT_EXECUTED:
        return ('The program that makes this change could not be run, so '
                'nothing was changed. The system log names it.')
    return ('The change did not complete (the helper exited with code %d). '
            'Nothing was changed.' % returncode)


def _record_privileged_failure(action, returncode, reason):
    """Put the same fact in the journal, beside polkit's own line.

    The Welcomer runs under a session scope, so stderr is journalled. Without
    this the record holds polkit's refusal and nothing that says WHICH of this
    application's actions was refused.
    """
    try:
        sys.stderr.write(
            'intergen-welcome: privileged action %r did not run '
            '(pkexec exit %d): %s\n' % (action, returncode, reason))
        sys.stderr.flush()
    except Exception:
        pass


def _run_privileged(action, argv, timeout=180):
    """Run one privileged argv through pkexec and report what happened.

    Every privileged path in this application goes through here, so a refusal
    is recorded and explained the same way wherever it happens.
    """
    try:
        r = subprocess.run(argv, timeout=timeout)
    except Exception as exc:
        reason = ('The change could not be started (%s). Nothing was changed.'
                  % exc)
        _record_privileged_failure(action, -1, reason)
        return PrivilegedResult(False, -1, reason)
    if r.returncode == 0:
        return PrivilegedResult(True, 0, None)
    reason = _pkexec_failure_reason(r.returncode)
    _record_privileged_failure(action, r.returncode, reason)
    return PrivilegedResult(False, r.returncode, reason)


def _apply_service(key, want_on):
    """Run the privileged helper via pkexec and report the outcome.

    pkexec authenticates the caller as an administrator (password prompt). A
    closed prompt, a refused authentication and an error inside the helper are
    three different outcomes; the returned result carries which one it was so
    the caller can say it rather than silently putting the row back.
    """
    verb = ('enable-' if want_on else 'disable-') + key
    return _run_privileged(key, ['pkexec', PRIVHELPER, verb], timeout=180)


# The services page must say what is TRUE on this machine. The installer lets
# the person turn the SSH server on during install (with their public key), so
# a page that says "these ship OFF" while sshd is enabled and listening at first
# boot contradicts the machine (filed 2026-09-04, R001.3 row 13). The sentence
# names the services that are already on and why.
_SERVICE_NAMES = {
    'printing':  'Print Services',
    'discovery': 'Network Discovery',
    'ssh':       'the SSH Server',
}


def services_page_subtitle(enabled=None):
    """The one sentence above the toggles, true for this machine.

    ``enabled`` is the set of toggle keys already enabled (read live when
    None). With nothing on, the sentence is the shipped promise; with
    something on, it says which and that the person chose it at install."""
    if enabled is None:
        enabled = {k for k, unit in _SERVICE_UNITS.items()
                   if _service_enabled(unit)}
    tail = ('Turn on what you need — each is set up for you and can be turned '
            'back off any time.')
    if not enabled:
        return 'These ship OFF for security. ' + tail
    names = [_SERVICE_NAMES[k] for k in _SERVICE_UNITS if k in enabled]
    if len(names) == 1:
        who = names[0] + ' is'
    else:
        who = ', '.join(names[:-1]) + ' and ' + names[-1] + ' are'
    who = who[0].upper() + who[1:]
    return (f'These ship OFF for security. {who} already on because you '
            f'turned it on during install. ' + tail)


# What the print and discovery switches mean on a network, said directly
# above them in words for someone new to Linux. Each clause is a fact of the
# helper's verbs: Network Discovery starts the responder that announces this
# computer's name and answers on udp/5353 on every network the machine joins,
# and lets this computer look up the devices that announce themselves; with
# Print Services on as well, printers other machines advertise become print
# queues here; both stay enabled, on every network and across restarts, until
# the same switches turn them off.
SERVICES_NETWORK_NOTICE = (
    'Print Services and Network Discovery let this computer and the devices '
    'on your network find each other. Use them only on a network you trust, '
    'not on public Wi-Fi. They stay on wherever you connect, until you turn '
    'them off here.')


# The SSH row. A fixed "key-only" stood here while the server took passwords, so
# the words now follow what the helper reads from the machine.
SSH_ROW = 'Allow incoming SSH connections to this machine. Opens tcp/22. '
SSH_LOGINS = {
    'keys': 'Only SSH keys are accepted, no passwords.',
    'password': (
        'Your password is accepted too, so use a strong one. To accept keys '
        'only, add an SSH key to ~/.ssh/authorized_keys (ssh-copy-id on the '
        'other computer does it), then turn this off and on again.'),
}


def _ssh_logins():
    """'keys' or 'password': what a login over SSH takes on this machine, or
    would take once SSH is turned on. The helper answers, by the rule its switch
    follows; it only reads, so no password is asked. No answer counts as
    'password': the page never promises more than it knows."""
    try:
        r = subprocess.run([PRIVHELPER, 'ssh-logins'],
                           capture_output=True, text=True, timeout=15)
        return 'keys' if r.returncode == 0 and r.stdout.strip() == 'keys' else 'password'
    except Exception:
        return 'password'


def ssh_row_description():
    return SSH_ROW + SSH_LOGINS[_ssh_logins()]


def build_services_page():
    """Enable Services: opt-in privileged toggles (print / discovery / SSH)."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    box.set_margin_top(24)
    box.set_margin_bottom(24)
    box.set_margin_start(24)
    box.set_margin_end(24)

    title = Gtk.Label(label='Enable Services')
    title.add_css_class('page-title')
    box.append(title)

    subtitle = Gtk.Label(label=services_page_subtitle())
    subtitle.add_css_class('page-subtitle')
    subtitle.set_wrap(True)
    subtitle.set_justify(Gtk.Justification.CENTER)
    # Cap the width + center the label so it wraps into a tidy column instead of
    # running edge-to-edge and stranding a single word on line 2.
    subtitle.set_max_width_chars(48)
    subtitle.set_halign(Gtk.Align.CENTER)
    box.append(subtitle)

    # Required advisory, directly above the toggles.
    advisory = Gtk.Label(
        label='You will be prompted to provide your root password if you '
              'choose to enable the services with the toggles below.')
    advisory.add_css_class('page-subtitle')
    advisory.set_wrap(True)
    advisory.set_justify(Gtk.Justification.CENTER)
    advisory.set_max_width_chars(48)
    advisory.set_halign(Gtk.Align.CENTER)
    advisory.set_margin_top(4)
    box.append(advisory)

    # The network notice, directly above the two switches it is about.
    notice = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12,
                     accessible_role=Gtk.AccessibleRole.NOTE)
    notice.add_css_class('services-network-notice')
    notice.set_margin_top(8)
    # The icon only marks the box as a notice; the words carry it, so a
    # screen reader is not handed an unnamed image.
    notice_icon = Gtk.Image(icon_name='dialog-information-symbolic',
                            accessible_role=Gtk.AccessibleRole.PRESENTATION)
    notice_icon.add_css_class('services-network-notice-icon')
    notice_icon.set_valign(Gtk.Align.START)
    notice.append(notice_icon)
    notice_text = Gtk.Label(label=SERVICES_NETWORK_NOTICE)
    notice_text.add_css_class('services-network-notice-text')
    notice_text.set_wrap(True)
    notice_text.set_xalign(0)
    notice_text.set_hexpand(True)
    notice.append(notice_text)
    box.append(notice)

    group = Adw.PreferencesGroup()
    group.set_margin_top(12)
    box.append(group)

    rows = [
        ('printing', 'Enable Print Services',
         'Start the CUPS print service and let you add and manage printers in '
         'Settings. A USB printer made since about 2016 needs no driver: plug '
         'it in and it appears.'),
        ('discovery', 'Enable Network Discovery',
         'Find printers, media servers, and other devices on your local '
         'network (mDNS / Avahi). Opens udp/5353 on the LAN. With Print '
         'Services on as well, printers other machines advertise are added '
         'for you.'),
        ('ssh', 'Enable SSH Server', ssh_row_description()),
    ]

    # Guard so the revert-on-failure set_active() does not re-fire the handler.
    guard = {'busy': False}

    # Kept so a row whose action failed can be put back to its own words once
    # the user succeeds on a later attempt.
    _row_descriptions = {k: d for k, _n, d in rows}

    for key, name, desc in rows:
        row = Adw.SwitchRow()
        row.set_title(name)
        row.set_subtitle(desc)
        row.set_active(_service_enabled(_SERVICE_UNITS[key]))

        def on_active(sw, _pspec, k=key, r=row):
            if guard['busy']:
                return
            want = sw.get_active()
            # Run pkexec off the UI thread so an ignored auth dialog can't
            # freeze the Welcomer; disable the row meanwhile.
            sw.set_sensitive(False)

            def worker():
                result = _apply_service(k, want)
                # Read again: turning SSH on may have turned passwords off.
                words = ssh_row_description() if k == 'ssh' else _row_descriptions[k]

                def finish():
                    sw.set_sensitive(True)
                    if result.ok:
                        # Back to the row's own description once it worked.
                        r.set_subtitle(words)
                        return False
                    guard['busy'] = True
                    sw.set_active(not want)
                    guard['busy'] = False
                    # The switch going back to where it was is not an
                    # explanation. Put the reason where the user is already
                    # looking — on the row itself — so a closed password
                    # prompt cannot read as a broken toggle.
                    r.set_subtitle(result.reason)
                    return False

                GLib.idle_add(finish)

            threading.Thread(target=worker, daemon=True).start()

        row.connect('notify::active', on_active)
        group.add(row)

    return wrap_with_background(box, 'extensions-bg', scroll=True)


# ── Finding Websites (name-server) page ─────────────────────────────────────
# Why this page exists: a network whose name server does not answer leaves a
# machine that is connected to everything and can find nothing. Package
# updates fail, InterGen's model never downloads, and every message the system
# produced before this page said "you are offline — connect to WiFi", which is
# advice a user on a working network cannot act on. The page shows which name
# server is in use, changes nothing unless the user chooses to, and is put in
# front of the user by itself when name lookups are what failed.
#
# Everything it reads is read-only and unprivileged (resolvectl reports state
# to any user). Everything it writes goes through the same privileged helper
# the service toggles use, and is read back out of systemd-resolved afterwards
# before anything is described as applied.

# The file the helper writes. Its presence is how this page knows the current
# name servers were chosen here rather than handed out by the network.
_RESOLVER_DROPIN = '/etc/systemd/resolved.conf.d/50-intergen-welcome-dns.conf'

# The addresses the helper writes for each named provider. Kept here as well
# so the page can recognise them in what systemd-resolved reports back, which
# is what turns "we ran the helper" into "the machine is actually using this".
_PROVIDER_ADDRESSES = {
    'cloudflare': ('1.1.1.1', '1.0.0.1',
                   '2606:4700:4700::1111', '2606:4700:4700::1001'),
    'quad9': ('9.9.9.9', '149.112.112.112',
              '2620:fe::fe', '2620:fe::9'),
}


# Installed by the application once its navigation exists. Any part of the
# interface that discovers name lookups are what failed calls
# _request_dns_page(cause) to have the Finding Websites page put in front of
# the user with that cause named on it. It is a module-level hook because
# every page is built before the navigation that would carry it, so a page
# cannot hold a reference to something that does not exist yet.
_surface_dns_page = None


def _request_dns_page(cause):
    """Ask for the Finding Websites page to be put in front, naming ``cause``,
    and say whether it is now the page the person sees.

    Returns True only when the application's hook is installed and the page
    reads back as the visible one afterwards; False before the hook exists
    (nothing happens) and when the page could not be brought in front. It
    touches widgets, so it runs on the main loop only: a worker thread reaches
    it through an idle callback that returns False (_surface_dns_page_once,
    _finish_on_the_dns_page). It is never itself handed to GLib.idle_add,
    where a True return would have it called again on every pass of the main
    loop.
    """
    if _surface_dns_page is None:
        return False
    return bool(_surface_dns_page(cause))


def _surface_dns_page_once(cause):
    """GLib.idle_add callback: put the Finding Websites page in front for
    ``cause``, once."""
    _request_dns_page(cause)
    return False


def _in_navigation_stack(nav, page):
    """Is ``page`` in the navigation stack of ``nav``, visible or below it?"""
    stack = nav.get_navigation_stack()
    return any(stack.get_item(i) is page for i in range(stack.get_n_items()))


def _put_page_in_front(nav, page):
    """Put ``page`` in front of the person in the navigation view ``nav``, and
    read back whether it is now the page they see.

    libadwaita refuses to push a page that is already in the navigation stack
    and leaves the visible page as it was, so a page the person has walked
    past is returned to with pop_to_page, which takes the pages after it off
    the stack; a page not in the stack is pushed. Returns True only when the
    visible page read back afterwards is ``page``.
    """
    if nav.get_visible_page() is not page:
        if _in_navigation_stack(nav, page):
            nav.pop_to_page(page)
        else:
            nav.push(page)
    return nav.get_visible_page() is page


def _surface_page_for_cause(nav, page, content, cause):
    """Main loop: put ``page`` in front for ``cause``, and only then reveal the
    banner on ``content`` that says why the person is on it.

    Returns the read-back of _put_page_in_front: when the page is not the one
    the person sees, nothing is revealed and the caller is told False. When
    later pages were taken off the stack to bring it back, the banner names
    the page the person was on, which Next leads back to.
    """
    was_on = nav.get_visible_page()
    came_back = (was_on is not None and was_on is not page
                 and _in_navigation_stack(nav, page))
    if not _put_page_in_front(nav, page):
        return False
    if hasattr(content, '_show_resolution_cause'):
        content._show_resolution_cause(
            cause, was_on.get_title() if came_back else None)
    return True


def _resolver_state(run=None, dropin_exists=None):
    """What systemd-resolved is doing right now, as a plain dictionary.

    Reads ``resolvectl status --json=short``, which any user may run — showing
    the current name server needs no privilege, so the page reflects live
    state without a password prompt (the same rule the service toggles follow
    with ``systemctl is-enabled``).

    Returns::

        {'read': bool,          # was the state actually read
         'error': str | None,   # why not, when read is False
         'managed': bool,       # the drop-in this page writes is present
         'entries': [ {...} ]}  # one per scope, global first

    Each entry::

        {'scope': 'global' | 'link',
         'ifname': str | None,
         'default_route': bool,
         'servers': [{'address': str, 'name': str | None}],
         'current': str | None,
         'over_tls': str,       # 'yes' | 'no' | 'opportunistic'
         'fallback': [...] | None}  # global scope: the fallback servers the
                                    # resolver reports, None when it reports
                                    # none at all (links: always None)

    ``read`` False is reported to the user as "this could not be read", never
    smoothed into a guess: a page about what the machine is doing is worthless
    if it invents the answer when it cannot find out.

    ``run`` is the subprocess runner and ``dropin_exists`` the test for this
    page's own configuration file — both injectable, so tests can present any
    resolver state without needing a machine configured that way and without
    writing into the machine's own configuration.
    """
    if run is None:
        run = subprocess.run
    if dropin_exists is None:
        def dropin_exists():  # noqa: E306 — local default
            return os.path.exists(_RESOLVER_DROPIN)
    try:
        proc = run(['resolvectl', 'status', '--json=short'],
                   capture_output=True, text=True, timeout=10)
    except Exception as exc:
        return {'read': False, 'error': str(exc), 'managed': False,
                'entries': []}
    if proc.returncode != 0:
        return {'read': False,
                'error': (proc.stderr or '').strip() or
                         f'resolvectl exited {proc.returncode}',
                'managed': False, 'entries': []}
    try:
        raw = json.loads(proc.stdout)
    except Exception as exc:
        return {'read': False, 'error': f'unreadable resolvectl output: {exc}',
                'managed': False, 'entries': []}
    if not isinstance(raw, list):
        return {'read': False, 'error': 'unexpected resolvectl output shape',
                'managed': False, 'entries': []}

    entries = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        servers = []
        for server in item.get('servers') or ():
            if not isinstance(server, dict):
                continue
            address = server.get('addressString')
            if address:
                servers.append({'address': address, 'name': server.get('name')})
        current = (item.get('currentServer') or {}).get('addressString') \
            if isinstance(item.get('currentServer'), dict) else None
        scope = 'link' if item.get('ifindex') is not None else 'global'
        # The fallback list is reported for the global scope only. A missing
        # or malformed list stays None — "not reported" — so that nothing
        # reads it as "reported empty".
        fallback = None
        raw_fallback = item.get('fallbackServers')
        if scope == 'global' and isinstance(raw_fallback, list):
            fallback = [{'address': server.get('addressString'),
                         'name': server.get('name')}
                        for server in raw_fallback
                        if isinstance(server, dict)
                        and server.get('addressString')]
        entries.append({
            'scope': scope,
            'ifname': item.get('ifname'),
            'default_route': bool(item.get('defaultRoute')),
            'servers': servers,
            'current': current,
            'over_tls': str(item.get('dnsOverTLS') or 'no'),
            'fallback': fallback,
        })

    return {'read': True, 'error': None,
            'managed': bool(dropin_exists()),
            'entries': entries}


def _effective_resolver(state):
    """Which name servers this machine actually uses for internet names.

    systemd-resolved keeps servers per network interface and, separately, a
    global set — and the ORDER matters. A network interface that was handed
    servers uses those; the global set is consulted when no interface has any.
    The one thing that overrides that is the routing rule this page writes
    alongside its servers, which sends every name to the global set. So:

      1. this page's own file is present AND no network interface carries
         servers of its own that differ from it -> the global servers, because
         the file that put them there also carries the rule that sends every
         name to them. If an interface carrying the default route DOES still
         have servers of its own, the choice is reported as NOT IN EFFECT and
         that interface is named: systemd-resolved queries such an interface
         for every name too, so claiming the chosen servers are the answer
         would name servers the machine may not be using. Measured 2026-09-20
         on two machines: with the drop-in written, every profile still had
         ipv4/ipv6.ignore-auto-dns=no, so the network's own servers stayed on
         the interface with Default Route: yes and answered;
      2. otherwise the interface carrying the default route, then any other
         interface with servers;
      3. otherwise the global set.

    Getting that order the other way round would have this panel name servers
    the machine is not actually using, which is worse than saying nothing.

    ``also_global`` carries a global set that exists but is NOT the answer, so
    the panel can mention it rather than pretend it is not there.

    ``competing`` carries the servers an interface is still answering with
    when the choice is not in effect, so the panel can name them.

    Known boundary, stated rather than papered over: routing domains are not
    read here, only which scope carries the default route and what servers it
    has. That is enough to tell "in effect" from "not in effect" for the state
    this machine can actually be in; a network interface that independently
    carried the "all names" routing domain WITHOUT servers of its own would
    still not be noticed, and nothing InterGenOS installs configures that.

    Returns ``{'known': False, ...}`` when there is nothing to report, rather
    than an empty list that reads like "no name server configured".
    """
    if not state.get('read'):
        return {'known': False, 'origin': 'unreadable', 'servers': [],
                'over_tls': 'no', 'ifname': None, 'also_global': [],
                'competing': []}

    entries = state.get('entries') or []
    global_entry = next((e for e in entries if e['scope'] == 'global'), None)
    global_servers = list(global_entry['servers']) if global_entry else []

    link = next((e for e in entries
                 if e['scope'] == 'link' and e['default_route'] and e['servers']),
                None)
    if link is None:
        link = next((e for e in entries
                     if e['scope'] == 'link' and e['servers']), None)

    if state.get('managed') and global_servers:
        chosen = {s['address'] for s in global_servers}
        # An interface answering with the SAME servers is not competing with
        # the choice — it is carrying it. Only servers the choice does not
        # contain mean something else is answering.
        competing = [s for s in (link['servers'] if link else [])
                     if s['address'] not in chosen]
        if competing:
            return {'known': True, 'origin': 'chosen-here-not-in-effect',
                    'servers': global_servers,
                    'over_tls': global_entry['over_tls'],
                    'ifname': link['ifname'],
                    'also_global': [], 'competing': competing}
        return {'known': True, 'origin': 'chosen-here',
                'servers': global_servers,
                'over_tls': global_entry['over_tls'], 'ifname': None,
                'also_global': [], 'competing': []}

    if link is not None:
        return {'known': True, 'origin': 'network',
                'servers': list(link['servers']),
                'over_tls': link['over_tls'], 'ifname': link['ifname'],
                'also_global': global_servers, 'competing': []}

    if global_servers:
        return {'known': True, 'origin': 'system-wide',
                'servers': global_servers,
                'over_tls': global_entry['over_tls'], 'ifname': None,
                'also_global': [], 'competing': []}

    return {'known': False, 'origin': 'none', 'servers': [],
            'over_tls': 'no', 'ifname': None, 'also_global': [],
            'competing': []}


def _selection_from_state(state):
    """Which of this page's four choices matches the machine's current state.

    Returns ``(selection, addresses, encrypted)`` where selection is one of
    ``'network'``, ``'cloudflare'``, ``'quad9'``, ``'custom'`` or
    ``'unknown'``. This is what preselects the radio button, so the page opens
    describing the machine rather than proposing a change to it, and it is
    what the read-back after an apply is compared against.

    A provider is recognised when every address in use belongs to that
    provider's set — not when the sets are equal — because a machine with no
    IPv6 route legitimately shows only the provider's IPv4 addresses.
    """
    effective = _effective_resolver(state)
    if not effective['known']:
        return ('unknown', [], False)

    addresses = [s['address'] for s in effective['servers']]
    encrypted = effective['over_tls'] == 'yes'

    # A choice that is not in effect is still the choice the user made: the
    # radio button follows what this page was told to do, and the panel above
    # it is what says the machine is not obeying. Dropping back to 'network'
    # here would offer to "change" the setting to the one already written.
    if effective['origin'] not in ('chosen-here', 'chosen-here-not-in-effect',
                                   'system-wide'):
        return ('network', addresses, encrypted)

    in_use = set(addresses)
    for provider, known in _PROVIDER_ADDRESSES.items():
        if in_use and in_use <= set(known):
            return (provider, addresses, encrypted)
    return ('custom', addresses, encrypted)


def _address_is_valid(address, run=None):
    """True if the privileged helper would accept ``address``.

    Runs the helper's ``check-address`` verb, which validates and does nothing
    else — no privilege, no write, no side effect. Using the helper rather
    than a second parser here is the point: the check the user is shown and
    the check that gates the privileged write are the same code, so they
    cannot drift apart and let the interface promise something the boundary
    then refuses.
    """
    if run is None:
        run = subprocess.run
    try:
        proc = run([PRIVHELPER, 'check-address', address],
                   capture_output=True, text=True, timeout=10)
    except Exception:
        return False
    return proc.returncode == 0


def _apply_resolver(selection, addresses=(), encrypted=True, run=None):
    """Ask the privileged helper to make ``selection`` the machine's choice.

    Returns ``(ok, message)``. ``ok`` means only that the helper exited zero;
    whether the machine actually ended up in that state is a separate question
    the caller answers by reading systemd-resolved back afterwards. The two
    are kept apart deliberately — "the command succeeded" and "the machine
    changed" are different claims and only the second one is worth showing.

    Runs off the GTK main thread by its callers, like the service toggles, so
    an authentication dialog the user ignores cannot freeze the interface.
    """
    if run is None:
        run = subprocess.run
    if selection == 'network':
        argv = ['pkexec', PRIVHELPER, 'dns-use-network-default']
    elif selection in ('cloudflare', 'quad9'):
        argv = ['pkexec', PRIVHELPER, f'dns-use-{selection}']
    elif selection == 'custom':
        mode = 'encrypted' if encrypted else 'cleartext'
        argv = ['pkexec', PRIVHELPER, 'dns-use-custom', mode] + list(addresses)
    else:
        return (False, f'unknown selection {selection!r}')
    try:
        proc = run(argv, capture_output=True, text=True, timeout=180)
    except Exception as exc:
        return (False, str(exc))
    if proc.returncode == 0:
        return (True, '')
    detail = (proc.stderr or '').strip()
    if proc.returncode in (PKEXEC_NOT_AUTHORIZED, PKEXEC_COMMAND_NOT_EXECUTED):
        # pkexec's own codes. These used to share one sentence here; they are
        # two different things the user did, and only one of them is fixed by
        # entering the password. The same mapping every other privileged path
        # in this file uses now answers it, and the journal gets the fact too.
        reason = _pkexec_failure_reason(proc.returncode)
        _record_privileged_failure('name servers', proc.returncode, reason)
        return (False, reason)
    reason = detail or f'the helper exited {proc.returncode}'
    _record_privileged_failure('name servers', proc.returncode, reason)
    return (False, reason)


# What each choice does, and — the part that matters — what it does not do.
# Every entry says who can see the lookups afterwards, because a name server
# is a thing that watches you type; a page that offered "private" resolvers
# without saying that would be selling the feeling of privacy rather than the
# fact of it.
_DNS_CHOICES = (
    ('network', 'Use what this network provides',
     'The name servers your router or internet provider hands out. This is '
     'what the machine uses unless you change it, and choosing it here undoes '
     'any choice made on this page. Whether these lookups are encrypted is up '
     'to your network — the panel above says whether they are right now. When '
     'they are not, everyone between this machine and that server can see '
     'every name you look up, and can change the answers.'),
    ('cloudflare', 'Cloudflare — 1.1.1.1, encrypted',
     'Lookups go to Cloudflare inside an encrypted connection, so the network '
     'you are sitting on can no longer read them or alter the answers. '
     'Cloudflare itself can see every name you look up; its published '
     'policy says its logs are deleted within 25 hours, while a list of the '
     'names looked up, without who asked, may be kept for good. Encryption is part of this choice '
     'and cannot be switched off: a privacy-branded name server queried in '
     'plain text gives you the appearance of protection and none of it.'),
    ('quad9', 'Quad9 — 9.9.9.9, encrypted',
     'The same encrypted arrangement, run by a Swiss non-profit foundation, '
     'which additionally declines to answer for names it knows to be used by '
     'malicious software. Quad9 itself can see every name you look up. '
     'Encryption is part of this choice and cannot be switched off, for the '
     'same reason.'),
    ('custom', 'A name server I choose',
     'For a name server you run yourself, or one your workplace or school '
     'gave you. It has to be an address rather than a name — this machine '
     'cannot look up a name until it has a name server that works.'),
)

_ENCRYPT_CUSTOM_TITLE = 'Require encryption for this name server'

_ENCRYPT_CUSTOM_DETAIL = (
    'Lookups are encrypted, and they FAIL rather than quietly falling back to '
    'plain text if this server does not offer encryption with a certificate '
    'matching the address you typed. If that happens, come back here and '
    'choose "Use what this network provides". Left off, the lookups are sent '
    'in plain text and anyone on the path can read them and change the '
    'answers.'
)


def _describe_current(effective):
    """The three plain sentences the "Right now" panel shows.

    Returns ``(servers_text, origin_text, encryption_text)``. Each is written
    to be true even when nothing could be read, because "could not be read" is
    itself a fact the user is entitled to.
    """
    if not effective['known']:
        if effective['origin'] == 'unreadable':
            return ('Could not be read',
                    'The system\'s resolver service did not answer, so this '
                    'panel is not describing your machine.',
                    'Could not be read')
        return ('None configured',
                'This machine has not been given a name server, which is why '
                'nothing with a name can be reached.',
                'Not applicable')

    addresses = [s['address'] for s in effective['servers']]
    servers_text = ', '.join(addresses) if addresses else 'None configured'

    origin_text = {
        'chosen-here': 'Chosen on this page. Selecting "Use what this network '
                       'provides" below puts it back the way your network had '
                       'it.',
        'system-wide': 'Set on this machine itself rather than handed out by '
                       'a network, and no network connection supplied one of '
                       'its own.',
        'network': ('Handed out by the network on ' + (effective['ifname'] or
                    'this machine\'s connection') + '.'),
        'chosen-here-not-in-effect':
            ('Chosen on this page, but NOT IN EFFECT: the connection on '
             + (effective['ifname'] or 'this machine') + ' is still using the '
             'name servers its network handed out ('
             + ', '.join(s['address'] for s in
                         (effective.get('competing') or []))
             + '), and lookups go there as well.'),
    }.get(effective['origin'], 'Origin unknown.')

    # A machine-wide setting that exists but is not what gets used is worth a
    # sentence: leaving it out would make the panel look like the whole story
    # when it is not.
    also_global = effective.get('also_global') or []
    if also_global:
        origin_text += (' This machine also carries a machine-wide setting ('
                        + ', '.join(s['address'] for s in also_global)
                        + '), which is not what these lookups use.')

    if effective['over_tls'] == 'yes':
        encryption_text = ('Yes — encrypted (DNS over TLS). The network you '
                           'are on cannot read which names you look up or '
                           'change the answers.')
    elif effective['over_tls'] == 'opportunistic':
        encryption_text = ('Only when the server offers it. Because it falls '
                           'back to plain text without telling you, treat '
                           'these lookups as readable.')
    else:
        encryption_text = ('No — sent in plain text. Anyone between this '
                           'machine and the name server can see every name '
                           'you look up, and can change the answers that come '
                           'back.')

    return (servers_text, origin_text, encryption_text)


def build_dns_page():
    """Finding Websites: show the name server in use, and let the user change
    it — with the encryption question answered honestly for every option.

    The returned widget carries ``_show_resolution_cause(cause)``: the
    application calls it when its start-up check finds, in the machine's own
    state, that there is no name server to use, and when the probe a download
    makes finds that name lookups are what failed; either reveals a banner
    naming the cause. Building the banner hidden and revealing it later is
    required because every page is built before the window is shown, long
    before either can have answered.
    """
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    box.set_margin_top(24)
    box.set_margin_bottom(24)
    box.set_margin_start(24)
    box.set_margin_end(24)

    title = Gtk.Label(label='Finding Websites')
    title.add_css_class('page-title')
    box.append(title)

    subtitle = Gtk.Label(
        label='Before this machine can open a website, install an update, or '
              'download InterGen\'s model, it has to turn a name such as '
              'repo.intergenos.org into an address. A name server does that. '
              'This page shows which one you are using, and lets you choose a '
              'different one.')
    subtitle.add_css_class('page-subtitle')
    subtitle.set_wrap(True)
    subtitle.set_justify(Gtk.Justification.CENTER)
    subtitle.set_max_width_chars(64)
    subtitle.set_halign(Gtk.Align.CENTER)
    box.append(subtitle)

    # The cause banner — hidden until the start-up check or a download's probe
    # names a cause this page can fix. Same loud treatment as the driver
    # advisory, for the same reason: this is the one thing on the page a user
    # must not miss.
    cause_banner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    cause_banner.add_css_class('intergen-advisory')
    cause_banner.set_halign(Gtk.Align.CENTER)
    cause_banner.set_visible(False)
    cause_headline = Gtk.Label()
    cause_headline.add_css_class('intergen-advisory-title')
    cause_headline.set_wrap(True)
    cause_headline.set_max_width_chars(56)
    cause_headline.set_justify(Gtk.Justification.CENTER)
    cause_banner.append(cause_headline)
    cause_detail = Gtk.Label()
    cause_detail.add_css_class('intergen-advisory-text')
    cause_detail.set_wrap(True)
    cause_detail.set_max_width_chars(80)
    cause_detail.set_xalign(0)
    cause_banner.append(cause_detail)
    box.append(cause_banner)

    # ---- Right now ----
    current_group = Adw.PreferencesGroup()
    current_group.set_title('Right now')
    current_group.add_css_class('transparent-group')
    current_group.set_margin_top(8)

    row_servers = Adw.ActionRow()
    row_servers.set_title('Name server in use')
    row_servers.set_subtitle_lines(0)
    row_origin = Adw.ActionRow()
    row_origin.set_title('Where it came from')
    row_origin.set_subtitle_lines(0)
    row_encrypted = Adw.ActionRow()
    row_encrypted.set_title('Are these lookups encrypted?')
    row_encrypted.set_subtitle_lines(0)
    for row in (row_servers, row_origin, row_encrypted):
        current_group.add(row)
    box.append(current_group)

    # ---- Choose ----
    choice_group = Adw.PreferencesGroup()
    choice_group.set_title('Choose a name server')
    choice_group.set_description(
        'Nothing changes until you press Apply, and the choice that matches '
        'your machine right now is the one already selected.')
    choice_group.set_margin_top(12)

    radios = {}
    first_radio = None
    for choice_id, label, detail in _DNS_CHOICES:
        holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        holder.set_margin_top(6)
        holder.set_margin_bottom(6)
        radio = Gtk.CheckButton(label=label)
        if first_radio is None:
            first_radio = radio
        else:
            radio.set_group(first_radio)
        radios[choice_id] = radio
        holder.append(radio)
        note = Gtk.Label(label=detail)
        note.add_css_class('intergen-summon-text')
        note.set_wrap(True)
        note.set_xalign(0)
        note.set_max_width_chars(78)
        note.set_margin_start(28)
        holder.append(note)
        row = Adw.PreferencesRow()
        row.set_activatable(False)
        row.set_child(holder)
        choice_group.add(row)

    # Custom address entry + its encryption switch, shown only for the custom
    # choice so the page does not ask for an address it is not going to use.
    custom_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    custom_box.set_margin_start(28)
    custom_box.set_margin_end(12)
    custom_box.set_margin_bottom(8)
    custom_box.set_visible(False)

    custom_entry = Gtk.Entry()
    custom_entry.set_placeholder_text('for example 192.0.2.10, or two '
                                      'addresses separated by a space')
    custom_box.append(custom_entry)

    encrypt_switch_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                                 spacing=10)
    encrypt_switch = Gtk.Switch()
    encrypt_switch.set_active(True)
    encrypt_switch.set_valign(Gtk.Align.CENTER)
    encrypt_label = Gtk.Label(label=_ENCRYPT_CUSTOM_TITLE)
    encrypt_label.add_css_class('heading')
    encrypt_label.set_xalign(0)
    encrypt_switch_row.append(encrypt_switch)
    encrypt_switch_row.append(encrypt_label)
    custom_box.append(encrypt_switch_row)

    encrypt_note = Gtk.Label(label=_ENCRYPT_CUSTOM_DETAIL)
    encrypt_note.add_css_class('intergen-summon-text')
    encrypt_note.set_wrap(True)
    encrypt_note.set_xalign(0)
    encrypt_note.set_max_width_chars(78)
    custom_box.append(encrypt_note)

    custom_row = Adw.PreferencesRow()
    custom_row.set_activatable(False)
    custom_row.set_child(custom_box)
    choice_group.add(custom_row)
    box.append(choice_group)

    apply_btn = Gtk.Button(label='Apply this choice')
    apply_btn.add_css_class('suggested-action')
    apply_btn.set_halign(Gtk.Align.CENTER)
    apply_btn.set_margin_top(12)
    box.append(apply_btn)

    status = Gtk.Label(label='')
    status.add_css_class('intergen-summon-text')
    status.set_wrap(True)
    status.set_justify(Gtk.Justification.CENTER)
    status.set_max_width_chars(78)
    status.set_visible(False)
    status.set_margin_top(6)
    box.append(status)

    # `current` holds the selection the machine is actually in, so Apply can
    # stay switched off while the user is only looking at the page — the
    # strongest form of "this page changes nothing by itself".
    current = {'selection': 'unknown'}

    def _refresh_current():
        state = _resolver_state()
        effective = _effective_resolver(state)
        servers_text, origin_text, encryption_text = _describe_current(effective)
        row_servers.set_subtitle(servers_text)
        row_origin.set_subtitle(origin_text)
        row_encrypted.set_subtitle(encryption_text)

        selection, addresses, encrypted = _selection_from_state(state)
        current['selection'] = selection
        if selection in radios:
            radios[selection].set_active(True)
            if selection == 'custom':
                custom_entry.set_text(' '.join(addresses))
                encrypt_switch.set_active(encrypted)
        _sync_sensitivity()
        return selection

    def _picked():
        for choice_id, radio in radios.items():
            if radio.get_active():
                return choice_id
        return 'network'

    def _sync_sensitivity(*_args):
        picked = _picked()
        custom_box.set_visible(picked == 'custom')
        # Apply is live when the pick differs from the machine's state, and
        # for the custom choice also whenever an address is typed — the same
        # provider with a different address is still a change.
        differs = picked != current['selection']
        if picked == 'custom':
            differs = True
        was_live = apply_btn.get_sensitive()
        apply_btn.set_sensitive(differs)
        # Choosing a different name server changes nothing until Apply is
        # pressed, and Apply sits at the bottom of a scrolling page. On a
        # short window a user picked a provider, saw nothing happen, and had
        # no way to know a button below the fold had just become the required
        # next step. Focusing it scrolls it into view — a focused widget
        # inside a GtkScrolledWindow is brought into view by GTK itself — and
        # puts the keyboard on the thing to press.
        if _should_reveal_apply(was_live, differs):
            apply_btn.grab_focus()

    for radio in radios.values():
        radio.connect('toggled', _sync_sensitivity)

    def _on_apply(btn):
        picked = _picked()
        addresses = []
        if picked == 'custom':
            addresses = custom_entry.get_text().replace(',', ' ').split()
            if not addresses:
                status.set_visible(True)
                status.set_text('Enter the address of the name server you '
                                'want to use, then press Apply.')
                return
            if len(addresses) > 3:
                status.set_visible(True)
                status.set_text('Enter at most three addresses.')
                return
            bad = [a for a in addresses if not _address_is_valid(a)]
            if bad:
                status.set_visible(True)
                status.set_text(
                    'This is not an address: ' + ', '.join(bad) + '. A name '
                    'server has to be given as an address such as '
                    '192.0.2.10 or 2001:db8::1, because this machine cannot '
                    'look up a name before it has a name server that works.')
                return

        encrypted = encrypt_switch.get_active() if picked == 'custom' else True
        btn.set_sensitive(False)
        status.set_visible(True)
        status.set_text('Applying…')

        def worker():
            ok, message = _apply_resolver(picked, addresses, encrypted)
            verified = None
            if ok:
                # Apply-then-verify: read the machine back rather than
                # trusting the exit code. A change that did not take is never
                # reported as applied.
                verified = _selection_from_state(_resolver_state())

            def finish():
                btn.set_sensitive(True)
                if not ok:
                    status.set_text(message or 'Nothing was changed.')
                    _refresh_current()
                    return False
                selection, addresses_now, encrypted_now = verified
                _refresh_current()
                if selection != picked:
                    status.set_text(
                        'The change did not take. The machine is still using '
                        + (', '.join(addresses_now) or 'its previous name '
                           'servers') + '. Nothing here is claiming otherwise '
                        '— the panel above is what the system reports.')
                elif picked == 'custom' and set(addresses_now) != set(addresses):
                    status.set_text(
                        'Applied, but the machine reports '
                        + ', '.join(addresses_now) + ' rather than what was '
                        'entered. The panel above is what the system reports.')
                elif picked == 'custom' and encrypted and not encrypted_now:
                    status.set_text(
                        'The addresses were applied, but encryption is not on. '
                        'Treat these lookups as readable until the panel above '
                        'says otherwise.')
                else:
                    status.set_text(
                        'Applied, and confirmed by reading the system back. '
                        'The panel above shows what it now reports.')
                return False

            GLib.idle_add(finish)

        threading.Thread(target=worker, daemon=True).start()

    apply_btn.connect('clicked', _on_apply)

    def _show_resolution_cause(cause, came_from=None):
        """Reveal the banner naming why the user was brought here; with
        ``came_from``, the title of the page they were on when this one was
        brought back in front of them, say that Next leads back to it."""
        headline, detail, why = _cause_words(cause)
        if came_from:
            why += (' Next leads back, page by page, to the ' + came_from
                    + ' page you were on.')
        cause_headline.set_text(headline)
        cause_detail.set_text(detail + '\n\n' + why)
        cause_banner.set_visible(True)

    _refresh_current()

    wrapped = wrap_with_background(box, 'extensions-bg', scroll=True)
    wrapped._show_resolution_cause = _show_resolution_cause
    wrapped._refresh_current = _refresh_current
    return wrapped


def build_shortcuts_page():
    """Page 4: Keyboard shortcuts reference — compact two-column layout."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    box.set_margin_top(24)
    box.set_margin_bottom(24)
    box.set_margin_start(24)
    box.set_margin_end(24)

    # Title area — pinned toward top
    title = Gtk.Label(label='Keyboard Shortcuts')
    title.add_css_class('page-title')
    box.append(title)

    subtitle = Gtk.Label(label='The essentials to get you moving fast.')
    subtitle.add_css_class('page-subtitle')
    subtitle.set_margin_bottom(20)
    box.append(subtitle)

    # Every pair below is a binding that is ACTIVE on the installed system.
    # Read back with gsettings on 2026-08-24 rather than copied from GNOME's
    # documented defaults, because four of the previous entries named bindings
    # this release does not set: Ctrl+Alt+T (custom-keybindings is empty),
    # Super+D (show-desktop is unbound), Super+Tab (bound to switch-
    # applications, not workspaces) and Super+Down (unmaximize only, with
    # minimize on Super+H). A first-run page that teaches a key combination
    # which does nothing is worse than one that teaches fewer.
    shortcuts_left = [
        ('Super', 'Activities overview'),
        ('Super + A', 'All applications'),
        ('Alt + Tab', 'Switch applications'),
        ('Super + backtick', 'Switch windows of one app'),
        ('Ctrl + Alt + T', 'Open a terminal'),
        ('Super + L', 'Lock screen'),
    ]

    shortcuts_right = [
        ('Super + Left/Right', 'Tile to half screen'),
        ('Super + Up', 'Maximize window'),
        ('Super + Down', 'Unmaximize window'),
        ('Super + H', 'Minimize window'),
        ('Super + D', 'Show the desktop'),
        ('Super + Page Up/Down', 'Switch workspace'),
    ]

    columns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    columns.set_homogeneous(True)
    columns.set_margin_top(4)

    for col_shortcuts in [shortcuts_left, shortcuts_right]:
        group = Adw.PreferencesGroup()
        group.add_css_class('transparent-group')

        for key, desc in col_shortcuts:
            row = Adw.ActionRow()
            row.set_title(desc)

            label = Gtk.Label(label=key)
            label.add_css_class('dim-label')
            label.add_css_class('caption')
            label.set_xalign(1.0)
            row.add_suffix(label)
            group.add(row)

        columns.append(group)

    columns.set_margin_top(10)
    box.append(columns)

    return wrap_with_background(box, 'shortcuts-bg', scroll=True)


def _probe_download_sources(timeout=4.0):
    """Can a model download source be reached, and if not, WHY?

    Delegates to net_diagnostics, the module intergen.setup uses for the same
    question, so the command line and this application cannot end up telling
    the same user two different things about the same machine.

    Returns the module's ProbeResult: a plain boolean plus the cause. The
    cause is the reason this exists. The previous version of this function
    answered only True or False, and its own docstring recorded the mistake
    that followed: it described a machine with a route and no working name
    server as "correctly reported as offline", and the caller then told that
    user to connect to WiFi — a network they were already on. Reporting the
    cause is what lets the caller say something the user can act on.

    The hosts are the model download's own sources — the mirror first, the
    vendor second — because the question is "can the download run". It is
    asked only when the person starts a download, by the set-up card
    (_launch_intergen_setup); the start-up check looks up no name and opens no
    connection (see _startup_name_server_cause).

    Always called off the GTK main thread; the connect timeouts would freeze
    the interface otherwise.
    """
    return netdiag.probe_hosts(netdiag.MODEL_SOURCE_HOSTS, timeout=timeout)


# The start-up check, and the one thing it can find.
#
# The Welcomer opens by itself at each new account's first login and whenever
# someone opens it from the app grid, before the person has asked it for
# anything, so whatever it does at start-up it does on nobody's request. The
# start-up check therefore reads and never asks: it looks up no name and opens
# no connection, and answers from the machine's own state alone. The download
# sources are probed when the person starts a download, and not before.
_NO_NAME_SERVER = 'no-name-server'

# The banner's words for the cause the start-up check can find. Every other
# cause is one a download's probe found, and net_diagnostics words those, so
# the command line and this application say the same thing about them; this
# one is found only here, from the resolver's own report.
_LOCAL_CAUSE_WORDS = {
    _NO_NAME_SERVER: (
        'This machine is connected, but it has no name server to look up '
        'website names with.',
        'The network connection itself is working, but no name server is set '
        'for it: the network handed out none, none is set on this machine, '
        'and no fallback is configured. Without one, a name such as '
        'repo.intergenos.org cannot be turned into an address to connect to.',
        'This page was opened for you because this machine reports that it '
        'has no name server; nothing was sent over the network to find that '
        'out. Choosing a name server below is the change that fixes it.'),
}


def _cause_words(cause):
    """The Finding Websites banner's words for ``cause``: (headline, detail,
    and why the person was brought to the page)."""
    if cause in _LOCAL_CAUSE_WORDS:
        return _LOCAL_CAUSE_WORDS[cause]
    return (netdiag.cause_headline(cause), netdiag.cause_detail(cause),
            'You were brought to this page because that is what failed. '
            'Choosing a different name server below is the change that fixes '
            'it.')


def _startup_name_server_cause(state=None, route_check=None):
    """Does this machine's own state show that it has no name server to use?

    The start-up check. It reads two things and sends nothing:

      * systemd-resolved's report of the name servers in use, through
        _resolver_state (``resolvectl status``, the read the Finding Websites
        page already makes; it asks the local resolver service and nothing
        beyond it), and
      * the kernel's routing tables (net_diagnostics.has_default_route, a file
        read).

    Returns _NO_NAME_SERVER when the machine is on a network (a default route
    exists) and the resolver reports no server it could send a lookup to: none
    handed out by a network, none set on this machine, and a fallback list it
    reports as empty. Returns None otherwise. A state that could not be read,
    and a fallback list the resolver does not report at all, return None as
    well: they show nothing, and this page is not opened on a guess.

    What local state cannot show, stated rather than papered over: a name
    server that a network handed out and that does not answer looks, from
    here, the same as one that does. Only a lookup can tell them apart, and
    this check makes none. That case is found when the person starts a
    download: the set-up card's probe names the cause and opens this page.

    ``state`` and ``route_check`` are injectable, so tests can present any
    machine without needing one configured that way.
    """
    if state is None:
        state = _resolver_state()
    if route_check is None:
        route_check = netdiag.has_default_route
    if not state.get('read'):
        return None
    entries = state.get('entries') or []
    if any(entry.get('servers') for entry in entries):
        return None
    global_entry = next((entry for entry in entries
                         if entry.get('scope') == 'global'), None)
    if global_entry is None or global_entry.get('fallback') is None:
        return None
    if global_entry['fallback']:
        return None
    if not route_check():
        return None
    return _NO_NAME_SERVER


def _model_offer():
    """What model tiers this box can run, or None if it could not be asked.

    Runs `intergen setup --show-offer`, which is read-only and unprivileged and
    prints JSON. Standalone by the same rule as _probe_download_sources: the
    Welcomer is a GTK app, not part of the intergen package, so it asks over a
    process boundary instead of importing it.

    Returns the parsed dict, or None on any failure — the caller then shows the
    plain one-click card, which is exactly the pre-existing behaviour. A missing
    offer must never block setup.
    """
    try:
        proc = subprocess.run(['intergen', 'setup', '--show-offer'],
                              capture_output=True, text=True, timeout=20)
        if proc.returncode != 0:
            return None
        data = json.loads(proc.stdout)
    except Exception:
        return None
    if not isinstance(data, dict) or 'tiers' not in data or data.get('error'):
        return None
    return data


def _qwen_attribution():
    """The model attribution line, or None when none is owed.

    Runs `intergen --version`, which is the one command that renders this
    sentence. Standalone by the same rule as _model_offer and
    _probe_download_sources: the Welcomer is a GTK app, not part of the
    intergen package, so it asks over a process boundary instead of importing
    it — and asking the CLI means the greeter cannot drift into wording of its
    own about someone else's license.

    Returns None on any failure, and the caller then renders nothing. A
    first-boot greeter must never block on a child process, so the call is
    bounded; and only a line that IS the attribution is accepted, because
    matching loosely would let any later line of version output be shown to
    the user as a license statement.
    """
    try:
        proc = subprocess.run(['intergen', '--version'],
                              capture_output=True, text=True, timeout=20)
        if proc.returncode != 0:
            return None
    except Exception:
        return None
    for raw in (proc.stdout or '').splitlines():
        line = raw.strip()
        if line.startswith('Powered by Qwen') and 'Tongyi Qianwen' in line:
            return line
    return None


# What each rung means, in the user's terms. The 2B is described as a real
# choice because it IS one — a smaller, faster model is a legitimate preference,
# not a consolation prize (decided 2026-07-31).
_TIER_CHOICE_LABELS = {
    1: ('InterGen 2B — fastest replies, smallest download',
        'Runs well on any machine.'),
    2: ('InterGen 9B — the full experience',
        'The model InterGen is designed around.'),
    3: ('InterGen 35B — the largest model',
        'For graphics cards with the memory to hold it.'),
}


def _format_download_size(total_bytes):
    """A download size in the units a person reads on their own connection."""
    gib = total_bytes / (1024 ** 3)
    return f'{gib:.1f} GB' if gib < 10 else f'{gib:.0f} GB'


def _tier_label(tier, offer):
    """The rung's title, with its real download size when the offer states one.

    The size is NOT written into _TIER_CHOICE_LABELS any more. What setup
    fetches for a rung is recorded in the signed models manifest — model file
    plus multimodal projector — and `intergen setup --show-offer` now reports
    that total per offered tier. A constant in this file was wrong on every
    rung: it understated Tier 1 by about 0.6 GB by omitting the projector and
    understated Tier 2 by about 1 GB.

    When the offer carries no size (an early-install state, or a manifest this
    box cannot read) the title simply carries no size. Saying nothing is
    correct; carrying a number that came from nowhere is not.
    """
    title, note = _TIER_CHOICE_LABELS[tier]
    sizes = (offer or {}).get('download_bytes') or {}
    total = sizes.get(tier, sizes.get(str(tier)))
    if total:
        title = f'{title} (about {_format_download_size(total)})'
    return title, note


def _setup_size_phrase(offer):
    """The parenthetical in the setup sentence, derived from the offer.

    One offered rung gives one number; several give the range across exactly the
    rungs THIS box is offered. No offer, or no sizes in it, gives an empty
    string and the sentence is written without a size clause.
    """
    sizes = (offer or {}).get('download_bytes') or {}
    tiers = [int(t) for t in (offer or {}).get('tiers', [])
             if int(t) in _TIER_CHOICE_LABELS]
    totals = sorted(sizes.get(t, sizes.get(str(t))) for t in tiers
                    if sizes.get(t, sizes.get(str(t))))
    if not totals:
        return ''
    if len(totals) == 1 or totals[0] == totals[-1]:
        return f'about {_format_download_size(totals[0])}; '
    return (f'about {_format_download_size(totals[0])} to '
            f'{_format_download_size(totals[-1])} depending on the model you '
            f'choose; ')


# The driver advisory, in the two forms it is shown: a banner at the top of the
# page, and a dialog at the moment the user commits. Same words in both places.
_ADVISORY_HEADING = ('NVIDIA GPU DETECTED - PROPRIETARY DRIVERS ARE '
                     'RECOMMENDED FOR THE BEST USER EXPERIENCE')

# The one command, written once and used in three places: the sentence the user
# can copy, the button that runs it for them, and the dialog's detail text. One
# definition means the instruction and the action can never drift apart.
_ADVISORY_COMMAND = 'sudo pkm update && sudo pkm install nvidia'

_ADVISORY_BODY_BEFORE_CMD = (
    'This machine is currently running the Nouveau opensource GPU driver. For '
    'the best user experience, it is strongly recommended that you install the '
    'Nvidia graphics driver. To install it, run the command '
)

_ADVISORY_BODY_AFTER_CMD = (
    ' from a terminal, or click the button below to have this module open a '
    'terminal and run it for you. Note- you\'ll need to provide the sudo '
    'password in the authorization prompt that will open if you use the button '
    'below. With either installation method, you\'ll need to accept Nvidia\'s '
    'EULA (End User License Agreement) in the terminal in order to allow the '
    'installation to complete. Once the driver is installed, you\'ll be '
    'presented a choice of model sizes your GPU can accommodate. While '
    'InterGen runs incredibly well on the smallest 2B model, running a larger '
    'model increases his performance with more parameters available for more '
    'complex tasks.'
)

# Plain-text form for the dialog, which takes no markup.
_ADVISORY_BODY_PLAIN = (_ADVISORY_BODY_BEFORE_CMD + _ADVISORY_COMMAND
                        + _ADVISORY_BODY_AFTER_CMD)

# How long the notice shown when the button is pressed is left alone on screen
# before the terminal opens over it. It has to be readable in those seconds —
# at body size it was covered by the terminal window before it could be read
# (decided 2026-07-31).
_TERMINAL_OPEN_DELAY_SECONDS = 6

# The promise that the Welcomer comes back after the driver reboot, in ONE
# place. It is made three times — in the notice before the terminal opens, in
# the success verdict after it closes, and as the last line printed inside
# the terminal — and the released build carried it in the first two only. The
# last line of the terminal is what a user carries away, and on the reference
# laptop that line said "Run: sudo reboot" and nothing about returning
# (2026-09-02). The launcher keeps the promise (see _request_welcomer_rearm).
_WELCOMER_RETURNS_AFTER_REBOOT = (
    'You\'ll be shown the Welcomer again after the reboot, so you can carry '
    'on where you left off.')

# The package the driver offer installs. Named once, so the command, the
# outcome check and the message cannot drift apart.
_DRIVER_PACKAGE = 'nvidia'

# The sentences a user reads before and after an install are no longer fixed
# strings. There were eight of them, one per situation, and each one described
# a situation its author had in mind rather than the selection actually in
# front of the user — which is how a machine installing only a compute engine
# came to be told to reboot after "the driver", and how a promise that the
# Welcomer would return survived onto a path where nothing arranged it.
# _install_notice and _install_outcome compose them from the selection.


def _driver_leg_is_done():
    """Whether the graphics-driver step has been completed on this machine.

    True only when the machine was offered a driver AND that driver is now
    installed. Both halves matter: a machine that was never offered one has no
    driver leg to have finished, and reordering the page for it would move a
    call to action above the disclosure it is supposed to follow.

    A machine whose record cannot be read, or whose package state cannot be
    determined, answers False — the unchanged page order is the safe default,
    since being asked to scroll is a far smaller harm than being shown a button
    before the explanation of what it does.
    """
    record = _gpu_detection_record()
    if not record:
        return False
    if record.get('vendor') != 'nvidia':
        # The driver offer on this page is the NVIDIA proprietary one; no other
        # vendor has a driver leg here to complete.
        return False
    return _package_is_installed(_DRIVER_PACKAGE) is True


def _engine_leg_is_done():
    """Whether this machine's offered compute engine is confirmed installed.

    Reuse the offer definitions for the package list, including the CUDA
    toolkit. A missing offer or an unreadable package state keeps the current
    page order, just as the graphics-driver check does.
    """
    record = _gpu_detection_record()
    engines = [offer for offer in _gpu_offers(record, probe=lambda name: False)
               if offer['key'] == 'compute_engine']
    return bool(engines) and all(_offer_is_installed(offer) for offer in engines)


def _package_is_installed(name):
    """Whether ``name`` is installed, or None when that cannot be determined.

    Asked of the package database, because that is the thing that knows. The
    three-valued answer is deliberate: "not installed" and "I could not ask"
    lead to different messages, and collapsing them would either accuse a
    successful install of having failed or claim success on a machine where
    nothing could be checked.

    Read the output as well as the process result: older pkm versions return
    zero even for an absent package, while a nonzero result can also mean the
    database could not be read. An installed package prints an `install_date`
    record, and an absent one prints "is not installed". A registered download
    helper can still lack its application payload, which is reported separately.
    A package whose install did not finish (pkm's `degraded` line) is not an
    installed one here: its install record is real, but what it was installed
    for has not happened — see _package_unfinished_reason.
    """
    text = _pkm_info_text(name)
    if text is None:
        return None
    if _unfinished_reason_in(text):
        return False
    has_install_record = False
    for line in text.splitlines():
        stripped = line.strip()
        # A download-helper package (the CUDA toolkit is one) has an install
        # record the moment its small installer package lands, before the
        # vendor download it exists to perform has run. The package manager
        # says so on a `payload` line; that line, not the install record, is
        # the answer for such a package.
        if stripped.startswith('payload ') and 'not installed' in stripped:
            return False
        if stripped.startswith('install_date'):
            has_install_record = True
    if has_install_record:
        return True
    if 'is not installed' in text:
        return False
    # Output that matches neither shape means pkm answered something this code
    # does not understand. Saying "not installed" would accuse a possibly
    # successful install of having failed; unknown is the honest answer.
    return None


def _pkm_info_text(name):
    """`pkm info <name>`'s whole output, or None when pkm could not be asked."""
    try:
        proc = subprocess.run(['pkm', 'info', name],
                              capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    text = (proc.stdout or '') + (proc.stderr or '')
    return text if text.strip() else None


_UNFINISHED_LINE = re.compile(r'^\s*degraded\s*:\s*(.+?)\s*$', re.M)


def _unfinished_reason_in(text):
    """The reason on pkm info's `degraded` line, or None when there is none."""
    m = _UNFINISHED_LINE.search(text or '')
    return m.group(1) if m else None


def _package_unfinished_reason(name):
    """Why the package database records ``name``'s install as NOT FINISHED.

    pkm marks a package DEGRADED when a critical post-install hook fails, and a
    hook that refused to sign is one: the driver installs, but the boot image
    that carries it was not signed, so a reboot starts the machine without it
    (measured 2026-10-16: the external display wired to the NVIDIA card stayed
    dark). Returns pkm's own reason, or None when the install finished or pkm
    could not be asked — the latter is _package_is_installed's None to report.
    """
    text = _pkm_info_text(name)
    return _unfinished_reason_in(text) if text else None

# Written when a driver install is started from this page; the launcher reads
# it after this process exits. The path is built from $HOME rather than from
# GLib's config dir deliberately: the launcher hardcodes
# "${HOME}/.config/intergen-welcome", so on a machine with XDG_CONFIG_HOME set
# elsewhere the two would point at different files and the sentinel would never
# be seen — the writer must match the reader exactly.
_REARM_SENTINEL = os.path.join(
    os.path.expanduser('~'), '.config', 'intergen-welcome', 'rearm')


def _request_welcomer_rearm():
    """Ask the launcher to clear the "already seen" marker as it exits.

    The driver install needs a reboot, and the notice above promises the
    Welcomer will be back afterwards so setup can be finished — a promise that
    is only true if the first-login marker is cleared.

    The clearing is done by the LAUNCHER, not here, and that is the whole point
    of the sentinel: the launcher writes the done-marker on every clean exit,
    so a marker deleted from inside this process would be re-created by the
    launcher moments later and the promise would silently be false.

    Never raises — a machine where this cannot be written still installs the
    driver correctly; the user just opens the Welcomer from the app grid
    instead of being shown it.
    """
    try:
        os.makedirs(os.path.dirname(_REARM_SENTINEL), exist_ok=True)
        with open(_REARM_SENTINEL, 'w') as fh:
            fh.write('nvidia-driver-install\n')
        return True
    except OSError:
        return False


def _clear_welcomer_rearm():
    """Withdraw the request written by :func:`_request_welcomer_rearm`.

    Called when the install could not actually be started, so a request that
    no longer corresponds to anything does not survive to re-show the Welcomer
    for a reboot that is never going to happen. The launcher clears a stale one
    at startup as well; this is the same correction made at the moment it is
    known, rather than at the next launch.
    """
    try:
        os.remove(_REARM_SENTINEL)
    except OSError:
        pass


def _code_span(text):
    """Render ``text`` as a code span — monospace on a tinted chip.

    The same treatment markdown gives backticked text, and for the same reason:
    a command a user is expected to TYPE has to be visibly separate from the
    prose around it. Monospace alone (a bare <tt>) does not carry at body size.
    The hair spaces inside the span are the chip's padding — Pango attributes
    colour a run of text, they cannot add a margin.
    """
    return ('<span font_family="monospace" size="105%" '
            'background="#0d1117" foreground="#ffd54f"> '
            + GLib.markup_escape_text(text) + ' </span>')


def _open_terminal_running(command, closing_note=None):
    """Open a terminal window running ``command``, leaving it open afterwards.

    ``closing_note``, when given, is repeated at the very END of a successful
    run, after the finished line — see the comment on the script below.

    The trailing pause is load-bearing: the NVIDIA install presents an EULA and
    then a summary, and a terminal that closes the instant the command returns
    would take both off the screen before they could be read.

    Returns the terminal's process handle so the caller can tell when the
    window closes. Returns None if no terminal emulator could be started — the
    caller then shows the command so the user can run it themselves, rather
    than leaving a dead button.
    """
    # The closing line reports the ACTUAL exit status. It used to say
    # "Installation finished." unconditionally, so a refused license, a failed
    # download or an unresolvable dependency ended with a sentence stating the
    # opposite of what happened — and the user closed the window believing the
    # package was installed.
    #
    # A successful install RE-ECHOES the next step beside that line. The
    # package manager already prints its advisory when the transaction ends,
    # but the last thing on the screen is what a user carries away, and the
    # last thing on the screen was "Installation finished successfully.
    # Press Enter to close this window." — so the impression was done, not
    # reboot. The closing note is repeated here, at the very end, in the same
    # bold amber the package manager paints the advisory in.
    note = ''
    if closing_note:
        loud = '\033[1;33m' + closing_note.replace('"', "'") + '\033[0m'
        note = f'  echo; echo "{loud}"; '
    script = (f'{command}; __rc=$?; echo; '
              'if [ "$__rc" -eq 0 ]; then '
              '  echo "Installation finished successfully."; '
              + note +
              'else '
              '  echo "Installation FAILED (exit $__rc). Nothing above this '
              'line was necessarily completed — read the output for the '
              'reason."; '
              'fi; '
              'read -r -p "Press Enter to close this window."; '
              'exit "$__rc"')
    # `--wait` IS THE OUTCOME MECHANISM, not an option. Without it the
    # gnome-terminal process started here is only a client: it hands the
    # command to the terminal server and exits at once, so the handle returned
    # below reported "closed" two seconds after the window OPENED. The page
    # then asked the package database while the install was still running and
    # told the user the terminal had closed with nothing installed — the
    # verdict photographed on the reference laptop at 16:16 on 2026-09-02,
    # while the packages finished at 16:18. With --wait the client stays
    # alive until the command's shell exits, and the handle means what the
    # caller takes it to mean. xterm blocks by nature; xdg-terminal-exec
    # delegates to whatever terminal it finds and is the last resort.
    for argv in (['gnome-terminal', '--wait', '--', 'bash', '-lc', script],
                 ['xdg-terminal-exec', 'bash', '-lc', script],
                 ['xterm', '-e', 'bash', '-lc', script]):
        try:
            return subprocess.Popen(argv)
        except (OSError, FileNotFoundError):
            continue
    return None




# ---------------------------------------------------------------------------
# The GPU driver / compute-engine offer
# ---------------------------------------------------------------------------
#
# Decided 2026-08-05: this offer used to be a page in the installer. It was
# moved here because the installer can never perform it — the vendor driver
# and the per-vendor compute engines are mirror-only, the installer reaches no
# network, and all that page could produce was a command the user had to
# remember across a reboot. Here the package manager is present, the machine
# is on a network, and the vendor's own license gate can run with its full
# text on the user's own machine.
#
# The installer still runs the vendor probe and writes what it found to the
# record below; nothing here re-derives the hardware or the engine ranking.

# Written by the installer (installer/backend/gpu_detect.py). Absent on a
# machine installed before this landed, or one where the write failed — both
# are handled by offering nothing, which is what hardware with no upgrade path
# gets anyway.
_GPU_RECORD_PATH = '/etc/intergen/gpu-detection.json'
_GPU_RECORD_VERSION = 2

# Every schema version this build can read. Version 2 only ADDED keys to
# version 1 — gfx_targets and upgrade_engine_supported — and every key is read
# through .get(), so a version-1 record still describes the machine correctly
# and its absent keys read as "not determined", which is exactly what they mean
# on a machine installed before the check existed.
#
# This is a SET rather than an equality test because the alternative silently
# withdraws the offer from every machine installed by an older medium. That
# failure would look identical to hardware having no upgrade path, which is the
# kind of silence this file is written to avoid. A version that genuinely
# CHANGED the meaning of a key would be left out of this set on purpose.
_GPU_RECORD_READABLE_VERSIONS = (1, 2)


def _gpu_detection_record(path=_GPU_RECORD_PATH):
    """The installer's display-controller record, or None.

    Returns None for every failure — absent, unreadable, malformed, or written
    by a schema version this build does not know. Unknown records authorize no
    offer; the page explains that state instead of guessing at the hardware.
    Never raises.
    """
    try:
        with open(path) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get('version') not in _GPU_RECORD_READABLE_VERSIONS:
        return None
    if 'vendor' not in data:
        return None
    return data


# The package names, stated once each. Every other thing this page says about
# an offer — the command it runs, the question it asks the package database,
# the outcome it reports afterwards — is derived from these names rather than
# written again, so the offer, the install and the check cannot disagree about
# which software is being talked about.
_DRIVER_PACKAGES = ('nvidia',)
# The toolkit is named explicitly, and FIRST. It is a download-helper package:
# installing it means running its helper, which fetches NVIDIA's toolkit after
# the person accepts NVIDIA's license. Named on the command line the package
# manager routes it through that flow. Pulled in only as a dependency of the
# engine it was deployed as a stub, recorded as installed, and its download
# never ran — the engine then could not start for want of the CUDA libraries
# (measured on the reference laptop 2026-09-02). The package manager now runs
# the download step for helper dependencies too; naming the toolkit here means
# the outcome check below asks about it by name as well.
_CUDA_ENGINE_PACKAGES = ('cuda-toolkit', 'llama-cpp-cuda')
_HIP_ENGINE_PACKAGES = ('llama-cpp-hip',)

# EVERY install here SYNCS THE PACKAGE INDEX FIRST. This page is shown during
# first boot, which is precisely when the index cache is empty — nothing has
# run `pkm update` on this machine yet — and an install against an empty index
# fails with the package "not found", which reads to a user as the package not
# existing rather than as the machine never having looked. That was the
# measured root cause of the offer failing on a fresh install.
#
# `&&` rather than `;` so a failed sync stops the chain: installing against a
# sync that just failed would produce the same confusing not-found error one
# step later.
_SYNC_COMMAND = 'sudo pkm update'


def _install_command_for(packages):
    """The one shell command that syncs the index and installs ``packages``.

    ONE sync and ONE install, however many packages are named. The released
    build composed a separate sync-and-install per offer and joined them with
    `&&`, which made a two-item selection two package transactions — and the
    package manager prints its closing "next steps" advisory at the end of
    EACH transaction. So on the machine where a driver and a compute engine
    were chosen together, the driver transaction's REBOOT REQUIRED block
    printed and the engine transaction's several thousand lines of output
    then scrolled it off the screen. One transaction prints one advisory,
    last, where it is still on screen when the flow stops.
    """
    return f'{_SYNC_COMMAND} && sudo pkm install ' + ' '.join(packages)


_CUDA_ENGINE_COMMAND = _install_command_for(_CUDA_ENGINE_PACKAGES)
_HIP_ENGINE_COMMAND = _install_command_for(_HIP_ENGINE_PACKAGES)

# Said on every proprietary offer. It promises only what is true of both: the
# package manager runs the vendor's gate before it installs. The CUDA toolkit
# is fetched from the vendor and asks first, before any download; the driver
# comes from this project's mirror, so its archive is fetched and the gate runs
# before the install. The weaker true sentence is the one that covers both.
_VENDOR_LICENSE_NOTICE = (
    'This is proprietary software under a vendor license. The package manager '
    'shows you the vendor\'s license — its full text, on this machine — and '
    'installs nothing until you accept it in the terminal.'
)

# What has to happen before a just-installed package actually does anything.
# Ranked strongest first; a selection takes the strongest step any of its
# parts needs.
#
# 'reboot'          — the graphics driver. Its kernel modules install behind
#                     the running kernel's already-loaded open source driver
#                     and take over only at the next boot.
# 'service-restart' — a compute engine. The assistant chooses which inference
#                     engine to serve with when it starts a server, so a newly
#                     installed engine is not used until that service
#                     restarts. Nothing said this, on either graphics path.
# 'none'            — nothing to do.
_ACTIVATION_ORDER = ('reboot', 'service-restart', 'none')

_ENGINE_SETUP_NEXT_STEP = (
    'InterGen is not set up yet — set him up next; he will use the new '
    'engine from his first start.')

_ENGINE_SETUP_ADVISORY = (
    'InterGen is not set up yet — set him up below; he will use the new '
    'engine from his first start.')


def _gpu_offers(record, probe=None):
    """The offers for this machine, in the order they are shown.

    An offer is a statement that this machine CAN ADD something. Software the
    machine already has is therefore not an offer, and the released build's
    failure to ask is the defect at the centre of this page: on a workstation
    where the compute engine was installed, and on a laptop where the driver
    and the engine were both installed and running, the page went on offering
    all of it as available with the switches off — under a heading, on the
    laptop, that had just said the driver was installed.

    ``probe`` answers "is this package installed" — True, False, or None when
    the question could not be answered. It defaults to asking the package
    database. An offer is withdrawn ONLY on a confirmed True for every package
    it installs: unknown is not installed, and withdrawing an offer because
    the question could not be answered would hide a real upgrade path behind
    something that looks exactly like hardware that has none.

    Every per-vendor decision comes from the record the installer wrote, which
    derived it from the ratified engine preference table. Nothing here ranks
    engines or reads hardware.

    Each offer is a dict: key / title / detail / command / packages /
    activation / proprietary. An empty list means there is nothing to offer
    and the section is not built.
    """
    if not record:
        return []
    vendor = record.get('vendor')
    upgrade = record.get('upgrade_engine')
    outranks = bool(record.get('upgrade_outranks_shipped'))
    offers = []

    if vendor == 'nvidia':
        offers.append({
            'key': 'nvidia_driver',
            'title': 'NVIDIA proprietary graphics driver',
            'detail': (
                'Replaces the open source nouveau driver this machine is '
                'running now. On NVIDIA hardware this is what gives you the '
                'full performance of the card, and InterGen cannot read how '
                'much video memory the card has until it is installed. Needs '
                'one reboot to take effect.'),
            'command': _ADVISORY_COMMAND,
            'packages': _DRIVER_PACKAGES,
            'activation': 'reboot',
            'proprietary': True,
        })
    if upgrade == 'cuda':
        offers.append({
            'key': 'compute_engine',
            'title': 'CUDA compute engine for InterGen',
            'detail': (
                'Adds NVIDIA\'s CUDA build of the inference engine alongside '
                'the Vulkan one, and the CUDA toolkit it needs (about 4.1 GB '
                'to download, about 6.7 GB installed). It requires the '
                'proprietary driver above, so choosing it chooses that too. '
                + _cuda_speed_sentence(outranks)),
            'command': _CUDA_ENGINE_COMMAND,
            'packages': _CUDA_ENGINE_PACKAGES,
            'activation': 'service-restart',
            'proprietary': True,
        })
    elif upgrade == 'hip':
        supported = record.get('upgrade_engine_supported')
        # A measured "this build has no code for this GPU" removes the offer
        # entirely. The HIP build carries device code only for the
        # architectures it was compiled for, and on an AMD GPU outside that
        # list the inference server crashes at model load rather than refusing
        # cleanly — so installing it would replace a working setup with a
        # broken one. There is nothing to offer, so nothing is offered.
        if supported is not False:
            offers.append({
                'key': 'compute_engine',
                'title': 'HIP/ROCm compute engine for InterGen',
                'detail': (
                    'Adds AMD\'s HIP build of the inference engine and the '
                    'ROCm runtime it needs. '
                    + _hip_preference_sentence(supported)
                    + ' Open source; no vendor license to accept.'),
                'command': _HIP_ENGINE_COMMAND,
                'packages': _HIP_ENGINE_PACKAGES,
                'activation': 'service-restart',
                'proprietary': False,
            })
    return [o for o in offers if not _offer_is_installed(o, probe)]


def _offer_is_installed(offer, probe=None):
    """Whether every package this offer installs is CONFIRMED present.

    Confirmed, not assumed. ``probe`` answers True / False / None per package
    and None means the question could not be answered — an offer is withdrawn
    only when every one of its packages answered True, so a machine whose
    package database could not be read keeps being offered its upgrade path
    rather than silently losing it.
    """
    ask = probe or _package_is_installed
    return all(ask(name) is True for name in offer.get('packages', ()))


def _activation_required(selected, offers):
    """What has to happen before the selection actually does anything.

    The strongest step any selected offer needs: a reboot outranks a service
    restart, which outranks nothing. One function answers this for the notice
    shown before the install, for the re-arm decision, and for the outcome
    reported afterwards — so those three cannot say different things about
    the same selection, which is exactly what the released build did.
    """
    chosen = set(selected)
    needed = {o.get('activation', 'none') for o in offers if o['key'] in chosen}
    for step in _ACTIVATION_ORDER:
        if step in needed:
            return step
    return 'none'


def _welcomer_rearm_is_needed(selected, offers):
    """Whether the launcher must be asked to show this page again.

    True exactly when the selection ends in a reboot — which is the only case
    in which the user leaves the session, and therefore the only case in
    which anything has to arrange for their return.

    The released build tied this to one offer key (the NVIDIA driver) while
    the notice promised a return unconditionally. On the AMD path the user
    was told the Welcomer would be back after the reboot, rebooted, and it
    was not: nothing had written the request. Deriving both the promise and
    the request from this one function is what makes that impossible.
    """
    return _activation_required(selected, offers) == 'reboot'



def _hip_preference_sentence(supported):
    """What to say about HIP taking over from Vulkan.

    Scoped to what was actually measured, and on which hardware. The previous
    wording said "on this hardware it is the preferred engine" for every AMD
    machine, which stated a measurement taken on one card as though it were a
    fact about the machine in front of the user. Where the architecture could
    not be read, that is said plainly rather than papered over — a user reading
    an offer is entitled to know which parts of it were checked here and which
    were carried over from elsewhere.
    """
    measured = ('On the AMD hardware this project measured, the Vulkan driver '
                'kept the model\'s weights in system memory instead of the '
                'card\'s and the HIP build put them on the card.')
    if supported:
        return (measured + ' This machine\'s GPU is one the HIP build '
                'supports, so it takes over from Vulkan once installed.')
    return (measured + ' Whether this machine\'s GPU is one the HIP build '
            'supports could not be determined here, so it may or may not take '
            'over from Vulkan once installed.')


def _cuda_speed_sentence(outranks):
    """What to say about CUDA's effect on which engine serves.

    Read off the installer's record rather than asserted here, so this cannot
    contradict the table that actually decides: the record says whether the
    CUDA engine outranks the shipped Vulkan one on this machine (it does on
    the table as decided 2026-09-15; a record written by an earlier installer
    may say otherwise), and each sentence below states only what its branch
    of that fact means for the user. Saying which engine will serve is the
    difference between an honest offer and selling several gigabytes on a
    promise this code cannot check.
    """
    if outranks:
        return ('On this hardware the CUDA engine is preferred over Vulkan '
                'and takes over once installed.')
    return ('Measured on this project\'s NVIDIA hardware, the Vulkan engine '
            'that already ships was FASTER than the CUDA one on every '
            'measurement taken, so Vulkan stays the engine that serves even '
            'after CUDA is installed. Choose this to have the CUDA engine '
            'available, not to make InterGen faster.')


def _selected_packages(selected, offers):
    """Every package the selection installs, in the order it is offered.

    Order matters: the driver is offered first because the CUDA engine links
    a library only the driver provides, and the package manager installs the
    names in the order it is given them.
    """
    chosen = set(selected)
    names = []
    for offer in offers:
        if offer['key'] in chosen:
            for name in offer.get('packages', ()):
                if name not in names:
                    names.append(name)
    return names


def _gpu_install_command(selected, offers):
    """The one shell command that installs everything selected, in order.

    Returns None when nothing is selected. ONE index sync and ONE install
    invocation, however many packages were chosen — see _install_command_for
    for why that matters: the package manager's closing advisory prints per
    transaction, so more than one transaction buries the first one's advisory
    under the second one's output.
    """
    names = _selected_packages(selected, offers)
    if not names:
        return None
    return _install_command_for(names)


def _install_notice(selected, offers):
    """What the user is told in the seconds before the terminal opens.

    It describes THIS selection and nothing else. The released build showed
    one fixed sentence for every selection: it named a vendor license gate on
    a selection with no proprietary part, told the user to reboot after "the
    driver" on a machine where no driver was being installed, and promised
    the Welcomer would be shown again afterwards — a promise that on that
    path nothing arranged (see _welcomer_rearm_is_needed).

    The promise about coming back is emitted under exactly the condition that
    writes the request, because both read the same function.
    """
    chosen = [o for o in offers if o['key'] in set(selected)]
    parts = ['A TERMINAL WINDOW WILL OPEN MOMENTARILY - enter your password '
             'when the package manager asks for it.']
    if any(o.get('proprietary') for o in chosen):
        parts.append(
            'ACCEPT the vendor license when it is shown; nothing is '
            'installed until you do.')
    activation = _activation_required(selected, offers)
    if activation == 'reboot':
        parts.append(
            'REBOOT once the installation finishes — what you are installing '
            'does not take effect until you do. '
            + _WELCOMER_RETURNS_AFTER_REBOOT)
    elif activation == 'service-restart':
        if _intergen_is_set_up():
            parts.append(
                'InterGen chooses which engine to run with when his service '
                'starts, so once the installation finishes, restart InterGen — '
                'or the whole machine — for the new engine to take over.')
        else:
            parts.append(_ENGINE_SETUP_ADVISORY)
    return ' '.join(parts)


def _install_outcome(selected, offers, probe=None, unfinished_probe=None):
    """What actually happened, asked of the package database.

    A terminal window closing is not an outcome. The released build's engine
    path said only that the window had closed and offered a retry regardless,
    so a user whose install had succeeded was shown a retry implying it had
    not — and was told nothing about the step needed to make the new software
    do anything.

    Returns a dict:
        installed  — True (everything selected is present), False (something
                     is confirmed absent, or its install did not finish), or
                     None (the question could not be answered for at least one
                     package and none is confirmed absent). Three states,
                     because "it failed" and "I could not tell" are not the
                     same thing to a user deciding what to do next.
        missing    — the packages confirmed absent.
        unknown    — the packages whose state could not be read.
        unfinished — (package, pkm's reason) for each package installed but
                     not finished: a critical post-install hook failed, a
                     refused signing among them. Checked first, because such a
                     package has an install record and would otherwise read as
                     installed — and then the page said to reboot into a boot
                     image that does not carry it (2026-10-16).
        activation — the step this selection still needs, from
                     _activation_required.
        message    — the sentence to show.

    ``unfinished_probe`` answers pkm's reason or None per package; it defaults
    to the package database only when ``probe`` does, so an injected probe is
    never mixed with a real query.
    """
    ask = probe or _package_is_installed
    why = unfinished_probe or (
        _package_unfinished_reason if probe is None else (lambda name: None))
    names = _selected_packages(selected, offers)
    missing, unknown, unfinished = [], [], []
    for name in names:
        reason = why(name)
        if reason:
            unfinished.append((name, reason))
            continue
        state = ask(name)
        if state is False:
            missing.append(name)
        elif state is None:
            unknown.append(name)

    activation = _activation_required(selected, offers)
    if unfinished:
        installed = False
        who = _and_list([name for name, _ in unfinished])
        reasons = '; '.join(reason for _, reason in unfinished)
        finish = ' and '.join(f'sudo pkm reinstall {name}'
                              for name, _ in unfinished)
        message = (
            who + ' installed, but the install did not finish (' + reasons
            + '). '
            + ('DO NOT REBOOT for it yet: it does not take effect until this '
               'is finished. ' if activation == 'reboot' else '')
            + 'Finish it in a terminal with: ' + finish + '. If it asks for '
            'the signing key passphrase, that is the one set when this system '
            'was installed, not the MOK enrollment password.'
            + (' Reboot once it has finished. ' + _WELCOMER_RETURNS_AFTER_REBOOT
               if activation == 'reboot' else ''))
    elif missing:
        installed = False
        message = (
            'The terminal window closed and ' + _and_list(missing) + ' '
            + ('is' if len(missing) == 1 else 'are') + ' still not installed. '
            'The most common causes are a mistyped password and a declined '
            'license. Open the terminal again with the button above to retry; '
            'the output in that window says which it was.')
    elif unknown:
        installed = None
        message = (
            'The terminal window closed. Whether ' + _and_list(unknown)
            + ' installed could not be determined on this machine, so nothing '
            'here claims it did. If the installation did not finish, open the '
            'terminal again with the button above.')
    else:
        installed = True
        done = _and_list(names) if names else 'the selection'
        if activation == 'reboot':
            message = (
                done + ' installed. REBOOT NOW to start using it — it only '
                'takes effect after a restart. '
                + _WELCOMER_RETURNS_AFTER_REBOOT)
        elif activation == 'service-restart':
            if _intergen_is_set_up():
                message = (
                    done + ' installed. InterGen chooses which engine to run with '
                    'when his service starts, so restart InterGen — or the whole '
                    'machine — for the new engine to take over.')
            else:
                message = done + ' installed. ' + _ENGINE_SETUP_NEXT_STEP
        else:
            message = done + ' installed.'
    return {
        'installed': installed,
        'missing': missing,
        'unknown': unknown,
        'unfinished': unfinished,
        'activation': activation,
        'message': message,
    }


def _closing_note(selected, offers):
    """The one line repeated at the very end of the terminal's output.

    A successful install of a multi-gigabyte package scrolls for thousands of
    lines. The package manager's own advisory prints when its transaction
    ends, and on the released build a SECOND transaction then ran and scrolled
    it away — fixed by installing one selection as one transaction. Even so,
    the final line of the window is what a user carries away from it, and that
    line was "Installation finished successfully." So the step is said once
    more, last.

    Returns '' when the selection needs nothing, so nothing extra is printed.
    """
    activation = _activation_required(selected, offers)
    if activation == 'reboot':
        return ('>>> REBOOT REQUIRED: what you just installed does not take '
                'effect until you restart. ' + _WELCOMER_RETURNS_AFTER_REBOOT
                + ' Run: sudo reboot')
    if activation == 'service-restart':
        if not _intergen_is_set_up():
            return '>>> ' + _ENGINE_SETUP_NEXT_STEP
        return ('>>> RESTART INTERGEN: he chooses which engine to run with '
                'when his service starts, so the new engine takes over after '
                'a restart.')
    return ''


def _and_list(names):
    """"a", "a and b", "a, b and c" — a list read as a sentence."""
    names = list(names)
    if not names:
        return ''
    if len(names) == 1:
        return names[0]
    return ', '.join(names[:-1]) + ' and ' + names[-1]


def _driver_advisory_applies(record, probe=None):
    """Whether the "install the proprietary driver" explanation still holds.

    It is a statement about the machine's CURRENT state — "this machine is
    currently running the open source driver" — so it must not be shown on a
    machine where the proprietary driver is installed. The released build
    showed it unconditionally: on the reference laptop, the page said the
    driver was installed in one line and asserted the machine was still on
    the open source driver a few centimetres below it.
    """
    if not record or record.get('vendor') != 'nvidia':
        return False
    ask = probe or _package_is_installed
    return ask(_DRIVER_PACKAGE) is not True


def _standalone_driver_banner_applies(record, probe=None):
    """Whether the driver explanation needs a box of its OWN.

    It does not when the offer box already carries the driver — and it always
    does carry it when the advisory applies, so in practice the answer is
    never yes. That is the point. The released page built both: a
    "proprietary drivers are recommended" box with its own install button,
    and directly beneath it an "optional software is available" box whose
    first switch was that same driver. Two boxes, two buttons, one driver.

    Decided 2026-08-22: one box. The explanation moves inside the box that
    carries the switches, and this predicate is the rule that keeps a second
    one from reappearing.
    """
    if not _driver_advisory_applies(record, probe):
        return False
    offers = _gpu_offers(record, probe=probe)
    return not any(o['key'] == 'nvidia_driver' for o in offers)


def _setup_card_placement(driver_leg_done):
    """Where the "set InterGen up" card belongs on the Meet InterGen page.

    After the driver or engine leg, setup is the next action, so the card
    is lifted from below the fold to directly under the page's own heading —
    'after-title'. The released build lifted it to position ZERO instead,
    which put it, and a line of running text, ABOVE the "Meet InterGen"
    heading they belong under. A page's heading stays at the top of it.
    """
    return 'after-title' if driver_leg_done else 'default'


def _should_reveal_apply(was_live, is_live):
    """Whether the Apply button has just become the next action.

    On the name-server page the Apply button sits at the bottom of a
    scrolling page and is inert until the choice differs from the machine's
    current state. A user who picks a different name server on a short window
    arms a button they cannot see, and nothing tells them the choice still
    has to be applied. True here means "put it in front of them".
    """
    return bool(is_live) and not bool(was_live)


def _gpu_required_dependencies(selected, offers):
    """Add what a selection cannot work without.

    The CUDA engine links the CUDA driver API, which comes from the
    proprietary driver and nowhere else. Stated on the offer and enforced
    here, rather than left for the package manager to discover.
    """
    chosen = set(selected)
    if 'compute_engine' in chosen and any(
            o['key'] == 'nvidia_driver' for o in offers):
        chosen.add('nvidia_driver')
    return [o['key'] for o in offers if o['key'] in chosen]



# The widest the offer box may be drawn, in pixels, inside the 760-pixel
# window. The released build centred the box at its natural width, and on the
# reference laptop — where two switch rows carry long descriptions — that
# natural width exceeded the window: the box was clipped at both edges and its
# button row went with it. A bounded box wraps its text instead of growing.
# 660 leaves a 50-pixel margin either side of the window's 760.
_OFFER_BOX_MAX_WIDTH = 660

# The colour a switch row's description is drawn in inside the advisory box.
# Applied as a Pango attribute on the text rather than as a stylesheet rule —
# see the comment at the call site for why the stylesheet cannot reach it.
# Near-white on the box's dark card: this text is the whole description of
# what is about to be installed, so it is body copy, not a caption.
_OFFER_DETAIL_COLOR = '#dbe4ef'


def _build_gpu_install_offer(record, probe=None, on_engine_installed=None):
    """THE box: what was detected, why it matters, and a switch per item.

    One box, not two. The released page built a "proprietary drivers are
    recommended" banner with its own install button and, directly beneath it,
    an "optional software is available" box whose first switch was that same
    driver — the same install offered twice by two different controls. The
    explanatory text now lives INSIDE this box, above the switches it
    explains, and there is one button (decided 2026-08-22).

    Built only when the installer's record names something this machine can
    add and does not already have. The switches choose; ONE button performs
    the whole selection as ONE package transaction in a terminal, where the
    vendor's own license gate runs and the user answers it with the vendor's
    text in front of them. Nothing here accepts a license on anyone's behalf,
    and the toggles cannot: the license text ships inside the download, so the
    only honest place to accept it is the terminal.

    Returns None when there is nothing to offer, so the caller appends
    nothing rather than an empty box.
    """
    offers = _gpu_offers(record, probe=probe)
    if not offers:
        return None

    section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    section.add_css_class('intergen-advisory')
    section.set_halign(Gtk.Align.FILL)

    heading = Gtk.Label(label=_gpu_offer_heading(record))
    heading.add_css_class('intergen-advisory-title')
    heading.set_justify(Gtk.Justification.CENTER)
    heading.set_wrap(True)
    heading.set_max_width_chars(48)
    section.append(heading)
    section.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

    # The driver explanation, when it still describes this machine. It sits
    # here, above the switches, because it is the reason the first switch
    # exists — and it is WITHHELD once the driver is installed, because it
    # opens by stating that the machine is running the open source one.
    if _driver_advisory_applies(record, probe):
        body = Gtk.Label()
        body.set_markup(
            GLib.markup_escape_text(_ADVISORY_BODY_BEFORE_CMD)
            + _code_span(_ADVISORY_COMMAND)
            + GLib.markup_escape_text(_ADVISORY_BODY_AFTER_CMD))
        body.add_css_class('intergen-advisory-text')
        body.set_justify(Gtk.Justification.LEFT)
        body.set_xalign(0)
        body.set_wrap(True)
        body.set_max_width_chars(74)
        section.append(body)
        section.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

    rows = {}
    group = Adw.PreferencesGroup()
    # The rows' card is translucent and this box's fill is amber, so the card
    # took an amber cast and its description text read as disabled. The group
    # is placed on a plain box painted opaque (the .offer-card-base rule): the
    # card keeps its own look and gets a dark ground instead of amber.
    for offer in offers:
        row = Adw.SwitchRow()
        # libadwaita parses row titles and subtitles as Pango markup, so a bare
        # ampersand in ordinary prose aborts the parse and the WHOLE row
        # renders nothing but a GTK warning. The driver command contains one
        # (`sudo pkm update && sudo pkm install nvidia`), so the offer that
        # matters most is exactly the one that would silently vanish (measured
        # 2026-08-05). None of this copy wants markup.
        row.set_title(offer['title'])
        detail = offer['detail']
        if offer['proprietary']:
            detail = detail + '\n\n' + _VENDOR_LICENSE_NOTICE
        detail = detail + '\n\nRuns: ' + offer['command']
        # THE DESCRIPTION'S COLOUR IS SET ON THE TEXT, NOT IN THE STYLESHEET.
        #
        # A row subtitle is drawn in the greyed-down secondary colour, and on
        # the amber advisory panel that read as DISABLED: the operator's own
        # words for the photographed frame were that the live options looked
        # non-selectable. A user who believes a switch is greyed out never
        # touches it, so this is not a cosmetic complaint.
        #
        # It could not be fixed from the stylesheet. Measured here on GTK
        # 4.20.3 / libadwaita 1.8.4 by rendering the page and reading the
        # pixels back: a CSS class on the row, and every descendant rule
        # written from it, left the subtitle at exactly the secondary colour —
        # libadwaita styles the label from inside the row's own implementation
        # and the application stylesheet does not get to override it. A Pango
        # attribute does, because it colours the text run itself.
        #
        # Markup therefore has to be ON, and the text has to be ESCAPED before
        # it goes in: the driver command contains a bare ampersand
        # (`sudo pkm update && sudo pkm install nvidia`), and an unescaped one
        # aborts the parse so the WHOLE row renders nothing but a GTK warning
        # — the offer that matters most would be exactly the one that silently
        # vanished (measured 2026-08-05).
        row.set_use_markup(True)
        row.set_subtitle(f'<span foreground="{_OFFER_DETAIL_COLOR}">'
                         + GLib.markup_escape_text(detail) + '</span>')
        row.set_active(False)
        row.add_css_class('offer-row')
        group.add(row)
        rows[offer['key']] = row
    card_base = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    card_base.add_css_class('offer-card-base')
    card_base.append(group)
    section.append(card_base)

    install_btn = Gtk.Button(label=_GPU_INSTALL_BUTTON_LABEL)
    install_btn.add_css_class('suggested-action')
    install_btn.set_halign(Gtk.Align.CENTER)
    install_btn.set_sensitive(False)
    section.append(install_btn)

    status = Gtk.Label(label='')
    status.add_css_class('intergen-advisory-title')
    status.set_justify(Gtk.Justification.CENTER)
    status.set_wrap(True)
    status.set_max_width_chars(64)
    status.set_visible(False)
    status.set_margin_top(4)
    section.append(status)

    # Re-entrance guard: switching the driver on from inside the handler must
    # not re-enter it.
    coupling = {'busy': False}

    def _selected():
        return [k for k, r in rows.items() if r.get_active()]

    def _on_toggled(_row, _pspec):
        if not coupling['busy']:
            coupling['busy'] = True
            try:
                for key in _gpu_required_dependencies(_selected(), offers):
                    row = rows.get(key)
                    if row is not None and not row.get_active():
                        row.set_active(True)
            finally:
                coupling['busy'] = False
        install_btn.set_sensitive(bool(_selected()))

    for row in rows.values():
        row.connect('notify::active', _on_toggled)

    def _on_install_clicked(btn):
        chosen = _gpu_required_dependencies(_selected(), offers)
        command = _gpu_install_command(chosen, offers)
        if command is None:
            return
        # One transaction at a time — a second press would open a second
        # terminal running a second privileged package transaction.
        btn.set_sensitive(False)
        status.set_visible(True)
        # The notice describes THIS selection, and the request to be shown
        # again after a reboot is written under exactly the condition the
        # notice promises it — both read _welcomer_rearm_is_needed, so the
        # promise and the arrangement cannot disagree.
        status.set_text(_install_notice(chosen, offers))
        if _welcomer_rearm_is_needed(chosen, offers):
            _request_welcomer_rearm()

        def _open_after_delay():
            # The step this selection still needs is re-echoed at the very end
            # of the terminal's output. The package manager already prints its
            # advisory when the transaction ends, but the LAST line on the
            # screen is what the user carries away, and that was "Installation
            # finished successfully."
            proc = _open_terminal_running(
                command, closing_note=_closing_note(chosen, offers))
            if proc is None:
                _clear_welcomer_rearm()
                status.set_markup(
                    GLib.markup_escape_text(
                        'A terminal could not be opened on this machine. Open '
                        'one yourself and run: ')
                    + _code_span(command))
                btn.set_sensitive(True)
            else:
                _watch(btn, proc, chosen)
            return GLib.SOURCE_REMOVE

        # The delay is the point: the notice has to be read BEFORE the terminal
        # window opens over it and takes the foreground.
        GLib.timeout_add_seconds(_TERMINAL_OPEN_DELAY_SECONDS,
                                 _open_after_delay)

    def _watch(btn, proc, chosen):
        """Report the OUTCOME when the terminal window closes.

        The window closing is not the outcome, and the released build could
        only say that it had closed — then offered a retry regardless, so a
        user whose install had just succeeded was shown a retry banner
        implying it had not, and was told nothing about the step that makes
        the new software actually do anything.

        The outcome is ASKED OF THE PACKAGE DATABASE, per package. Installed,
        not installed and could-not-tell are three different messages, and a
        successful install replaces the retry rather than sitting beside it.
        """
        def _poll():
            if btn.get_root() is None:      # window closed; stop the timer
                return GLib.SOURCE_REMOVE
            if proc.poll() is None:
                return GLib.SOURCE_CONTINUE
            outcome = _install_outcome(chosen, offers)
            status.set_text(outcome['message'])
            if outcome['installed'] is True:
                btn.set_visible(False)
                if (outcome['activation'] == 'service-restart'
                        and on_engine_installed is not None):
                    on_engine_installed()
            elif outcome['unfinished']:
                # Running the same install again would find the package
                # installed and finish nothing; the message names the command
                # that does.
                btn.set_visible(False)
            else:
                btn.set_sensitive(True)
                btn.set_label(_GPU_INSTALL_RETRY_LABEL)
            return GLib.SOURCE_REMOVE

        GLib.timeout_add_seconds(2, _poll)

    install_btn.connect('clicked', _on_install_clicked)

    # Bounded to the window rather than centred at its natural width: two
    # switch rows with long descriptions grew the box past the 760-pixel
    # window on the reference laptop and its own button row was clipped off
    # the edge. Clamped, the text wraps instead.
    clamp = Adw.Clamp()
    clamp.set_maximum_size(_OFFER_BOX_MAX_WIDTH)
    clamp.set_tightening_threshold(_OFFER_BOX_MAX_WIDTH)
    clamp.set_child(section)
    return clamp


def _gpu_offer_heading(record):
    """The section's headline: what the installer found on this machine."""
    vendor = (record or {}).get('vendor')
    if vendor == 'nvidia':
        return 'NVIDIA GRAPHICS DETECTED - OPTIONAL SOFTWARE IS AVAILABLE'
    if vendor == 'amd':
        return 'AMD GRAPHICS DETECTED - OPTIONAL SOFTWARE IS AVAILABLE'
    return 'OPTIONAL GRAPHICS SOFTWARE IS AVAILABLE FOR THIS MACHINE'


def _gpu_detection_statement(record, model_offer, has_offers):
    """Describe the measured hardware even when there is no software offer.

    The model offer supplies the current device name; the installer's record
    supplies the vendor, AMD architecture and engine included at install time.
    That historical engine is not a claim about what is running now.
    """
    model = (model_offer or {}).get('gpu_model')
    vendor = (record or {}).get('vendor')
    vendors = {'nvidia': 'NVIDIA', 'amd': 'AMD', 'intel': 'Intel'}
    if isinstance(model, str) and model.strip():
        identity = model.strip()
    else:
        identity = vendors.get(vendor) if isinstance(vendor, str) else None
    targets = (record or {}).get('gfx_targets')
    if vendor == 'amd' and isinstance(targets, list):
        targets = [t for t in targets if isinstance(t, str) and t.strip()]
        if targets:
            identity = (identity or 'AMD') + ' (' + ', '.join(targets) + ')'
    if identity:
        text = 'Graphics detected: ' + identity + '.'
    elif record is None:
        text = 'Graphics detection is unavailable.'
    else:
        text = 'Graphics hardware was not identified.'
    engines = {'vulkan': 'Vulkan', 'cuda': 'CUDA', 'hip': 'HIP/ROCm', 'cpu': 'CPU'}
    shipped = (record or {}).get('shipped_engine')
    if isinstance(shipped, str) and shipped in engines:
        text += ' Included compute engine: ' + engines[shipped] + '.'
    if has_offers:
        return text
    if record is None:
        return (text + ' No additional graphics software is offered because '
                'the installer\'s detection record is unavailable.')
    upgrade = record.get('upgrade_engine')
    if upgrade == 'hip' and record.get('upgrade_engine_supported') is False:
        return (text + ' No HIP/ROCm engine is offered because this build '
                'does not support this GPU architecture.')
    if vendor == 'nvidia' or upgrade in ('cuda', 'hip'):
        return (text + ' The graphics software offered for this GPU is '
                'already installed.')
    return text + ' No additional graphics software is offered for this hardware.'


_GPU_INSTALL_BUTTON_LABEL = 'Open a terminal and install what I selected'
_GPU_INSTALL_RETRY_LABEL = 'Open the terminal again'


# The stable marker `intergen setup` prints on the line after it explains a
# refused install. Matching a marker rather than a sentence is what lets the
# wording on either side change without silently breaking this mapping.
_SETUP_MARKER_PREFIX = 'intergen-setup: result='
_SETUP_REFUSAL_MARKERS = {
    'provisioning-refused': (
        'The model downloaded, but the administrator password was not entered, '
        'so it was not installed. Click "Set up InterGen now" again and enter '
        'it — the download does not have to be repeated.'),
    'provisioning-runner-missing': (
        'The model downloaded, but the program that installs it is missing from '
        'this system, so it was not installed. The system log names the file.'),
    'provisioning-dispatcher-refused': (
        'The model downloaded, but the installer refused to install it, so it '
        'was not installed. The system log says why.'),
}


def _intergen_setup_argv(tier):
    """The command the one-click setup runs. UNPRIVILEGED, deliberately.

    This used to begin with pkexec, which escalated the whole of `intergen
    setup` — hardware detection, the license gate and a download of up to about
    22.9 GB (the largest model in the shipped pin manifest, 22,016,023,168 bytes,
    plus its 899,283,648-byte vision projector) — to root, under polkit's generic
    exec action, because /usr/bin/intergen has no action of its own and must
    never be given one: annotating a
    general-purpose command-line tool as a pkexec target would make every one of
    its subcommands root-runnable under a single action.

    Nothing was gained by it. `intergen setup` already does the privileged part
    correctly on its own: it downloads and pin-verifies into a staging directory
    as the user, then escalates ONCE through
    /usr/bin/intergen-model-setup-runner under the registered action
    org.intergenos.intergen.provision-model-storage, whose root side re-verifies
    the staged file's checksum before writing it into the store. That is the one
    prompt the user should see, and it is the one that can say which model is
    being installed.
    """
    argv = ['intergen', 'setup', '--yes']
    if tier is not None:
        # The user picked a model on the card above; pass it through so setup
        # installs THAT one rather than re-deciding.
        argv.append(f'--tier={int(tier)}')
    return argv


def _setup_failure_reason(returncode, lines):
    """The sentence for a setup run that did not finish, or None if it did.

    With no outer pkexec there is no outer exit code to read: `intergen setup`
    exits 1 for every failure. What tells the cases apart is the marker setup
    prints, so this reads the marker and falls back to the general sentence when
    there is none — a download that failed for a network reason has already been
    explained line by line in the stream the user was watching.
    """
    if returncode == 0:
        return None
    for line in reversed(list(lines)):
        text = line.strip()
        if not text.startswith(_SETUP_MARKER_PREFIX):
            continue
        result = text[len(_SETUP_MARKER_PREFIX):].strip()
        if result in _SETUP_REFUSAL_MARKERS:
            return _SETUP_REFUSAL_MARKERS[result]
    return ('Setup did not finish. The lines above say how far it got; you can '
            'try again, or run "intergen setup" in a terminal.')


# The set-up card's last sentence when its probe finds name lookups failing:
# the first only once the Finding Websites page reads back as the page the
# person sees, the second otherwise, so the card never says that the page was
# opened when it was not.
_DNS_PAGE_OPENED = ' The Finding Websites page has been opened for you.'
_DNS_PAGE_IS_BACK = (' Back leads to the Finding Websites page, where a '
                     'different name server can be chosen.')


def _finish_on_the_dns_page(cause, message, on_done):
    """GLib.idle_add callback for the set-up card's worker: put the Finding
    Websites page in front for ``cause``, read it back, then report
    ``message`` with the sentence that is true. Runs once."""
    if _request_dns_page(cause):
        message += _DNS_PAGE_OPENED
    else:
        message += _DNS_PAGE_IS_BACK
    on_done(False, message)
    return False


def _launch_intergen_setup(on_line, on_done, tier=None):
    """Run the InterGen model setup as a one-click action (Issue #2).

    Spawns the command _intergen_setup_argv builds — `intergen setup --yes`,
    UNPRIVILEGED — in a background thread and streams its stdout (hardware tier,
    the chosen model + its license URL, download progress) line-by-line to
    on_line(text); calls on_done(success: bool, message=None) when it exits. On
    success it also unmasks the user service and enables and starts it, so
    InterGen is live without a reboot; a step that fails is reported as a
    failed setup. `intergen setup` itself does the real work — hardware
    detect, fit the model to the tier, record license acceptance, download and
    pin-verify as the user, escalate once under the registered action to install
    into the root-owned store, mint the auth/dispatch tokens. Factored to module
    scope so the dev preview harness can stub it (no privileged call and no
    multi-GB download in a render).
    """
    import threading

    def worker():
        try:
            # Connectivity pre-check (GBC004.1 Issue-1): the model download
            # needs the network, so a setup that cannot succeed does not get to
            # fire a polkit prompt first. Runs in the worker thread so the
            # short probe never freezes the UI. `intergen setup` guards this
            # too (defense in depth); this just avoids a doomed auth prompt.
            #
            # The message now depends on WHY. Until this changed, every reason
            # produced "connect to WiFi", which for the user whose network is
            # fine and whose name server is not was an instruction they could
            # follow perfectly and still get nowhere. When name lookups are the
            # failure, the Finding Websites page is put in front of them, since
            # that page is where the failure can actually be fixed.
            probe = _probe_download_sources()
            if not probe.reachable:
                message = (netdiag.cause_headline(probe.cause) + ' '
                           + netdiag.cause_detail(probe.cause))
                if netdiag.cause_is_name_resolution(probe.cause):
                    # The page is put in front, and the card's sentence
                    # chosen, on the main loop once the page the person sees
                    # has been read back: the card says that the page was
                    # opened only when it is the one in front of them.
                    GLib.idle_add(_finish_on_the_dns_page, probe.cause,
                                  message, on_done)
                    return
                message += (' Then click "Set up InterGen now" again.')
                GLib.idle_add(on_done, False, message)
                return
            argv = _intergen_setup_argv(tier)
            proc = subprocess.Popen(
                argv,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1,
            )
            streamed = []
            for line in proc.stdout:
                line = line.rstrip()
                if line:
                    # Kept as well as shown: the marker setup prints at the end
                    # is what decides the sentence on a failure, and by then the
                    # stream is gone.
                    streamed.append(line)
                    GLib.idle_add(on_line, line)
            proc.wait()
            ok = proc.returncode == 0
            if not ok:
                # There is no outer pkexec any more, so there is no outer 126 or
                # 127 to read: setup exits 1 for everything. What the user is
                # told comes from the marker setup printed, which distinguishes
                # an install the user did not authorize — the download already
                # succeeded — from a run that failed for some other reason.
                reason = _setup_failure_reason(proc.returncode, streamed)
                _record_privileged_failure(
                    'intergen setup', proc.returncode, reason)
                GLib.idle_add(on_done, False, reason)
                return
            if ok:
                # Opt the user in for real — unmask (the toggle's OFF masks
                # the unit), then enable+start the user daemon so InterGen is
                # usable immediately. A step that fails is told: the setup
                # is never reported as an assistant that is on when it is not.
                for verb in (['unmask'], ['enable', '--now']):
                    try:
                        step = subprocess.run(
                            ['systemctl', '--user'] + verb + ['intergen'],
                            check=False, timeout=30,
                            capture_output=True, text=True,
                        )
                        failure = (step.stderr or '').strip() if step.returncode else None
                    except Exception as exc:
                        failure = str(exc)
                    if failure is not None:
                        GLib.idle_add(
                            on_done, False,
                            'The model is set up, but the assistant could not '
                            f'be turned on: systemctl --user {" ".join(verb)} '
                            f'intergen failed ({failure or "no message"}). '
                            'Turn it on from the Enable InterGen AI '
                            'application.')
                        return
            GLib.idle_add(on_done, ok)
        except Exception as e:  # defensive — surface, don't crash the greeter
            GLib.idle_add(on_line, f'Setup error: {e}')
            GLib.idle_add(on_done, False)

    threading.Thread(target=worker, daemon=True).start()


def _intergen_is_set_up():
    """True if an InterGen chat model is installed in the system model store.

    Standalone, read-only filesystem check — no network, no `intergen` import
    (same rationale as _probe_download_sources: the Welcomer is a GTK app, not part
    of the intergen package). Mirrors the exact signal `intergen setup` itself
    uses to short-circuit to "InterGen is ready": its `model.downloaded` test
    is just "the model's .gguf exists in the store" (intergen.model_manager
    MODEL_DIR = /var/lib/intergen/models/llm; setup.py `if model.downloaded:
    ... 'InterGen is ready'`). The embedding model (nomic-embed*) and the
    multimodal projector (mmproj-*) live in that same dir but are companions,
    not a chat model, so they're excluded — the presence of a primary LLM
    .gguf is the "he's set up" signal (verified against a real install: the
    dir holds the InternVL LLM, its mmproj, and the nomic embedding). The
    store is root-owned but world-readable (0755 dirs / 0644 files), so the
    check works from the unprivileged Welcomer.

    Fails toward "not set up" on any error (missing/unreadable dir): a false
    "not set up" merely re-offers a one-click setup that no-ops if the model
    is already present, whereas a false "ready" would hide the only onboarding
    path — so the safe default is to show setup.
    """
    store = '/var/lib/intergen/models/llm'
    try:
        for entry in os.listdir(store):
            if not entry.endswith('.gguf'):
                continue
            low = entry.lower()
            if 'embed' in low or 'nomic' in low or low.startswith('mmproj'):
                continue
            if os.path.getsize(os.path.join(store, entry)) > 0:
                return True
    except OSError:
        return False
    return False


# ── Engine readiness probe (mirror of intergen/panel/extension/extension.js) ──
# _intergen_is_set_up() answers "is a model in the store" — the download. It
# CANNOT see whether the engine (llama-server) is actually serving. The panel
# extension gates its icon on exactly that engine signal
# (components.llama_server === true), so a "ready — look for his icon" card that
# trusts only the store read claims ready while the panel keeps the icon hidden
# (a post-install evaluation finding). These helpers add the same engine probe.
_INTERGEN_BUS = 'com.intergenos.InterGen'
_INTERGEN_PATH = '/com/intergenos/InterGen'


def _engine_state_from_json(payload):
    """Map a daemon Status (s) JSON payload to 'ready' or 'down'.

    'ready' iff components.llama_server is truthy — the exact signal the panel
    extension gates its icon on (extension.js _checkReady:
    status.components.llama_server). Any other well-formed status (model present
    but llama-server not serving) is 'down'. Raises on malformed JSON; the
    caller treats a decode failure as inconclusive.
    """
    status = json.loads(payload)
    components = (status or {}).get('components') or {}
    return 'ready' if components.get('llama_server') else 'down'


def _intergen_engine_state_blocking():
    """Probe the InterGen daemon's engine readiness over D-Bus. BLOCKING — run
    off the UI thread (see _intergen_engine_probe).

    Returns one of:
      'ready'        — daemon answered, components.llama_server === true.
      'down'         — daemon answered but the engine is not up (model present,
                       llama-server not serving) OR the daemon is not running at
                       all (SERVICE_UNKNOWN / NAME_HAS_NO_OWNER — the definitive
                       "gone" the extension handles via its name-vanished cb).
      'inconclusive' — the call timed out / no-reply, almost always because the
                       single-threaded daemon is BUSY doing inference and cannot
                       answer Status (the G3-6 false-negative class). Must NOT
                       downgrade an already-shown ready card.

    Mirrors extension.js _checkReady: same bus / path / iface / method, same 5s
    timeout, same components.llama_server gate, same inconclusive discipline.
    """
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        # NO_AUTO_START: the assistant ships a D-Bus activation file, so a
        # plain call would START an assistant the person turned off in order
        # to read it. With no owner the call fails NAME_HAS_NO_OWNER: 'down'.
        reply = bus.call_sync(
            _INTERGEN_BUS, _INTERGEN_PATH, _INTERGEN_BUS, 'Status', None,
            GLib.VariantType('(s)'), Gio.DBusCallFlags.NO_AUTO_START,
            5000, None)
        (payload,) = reply.unpack()
        return _engine_state_from_json(payload)
    except GLib.Error as e:
        # No name owner / no such service => the daemon is not running => a
        # definitive not-ready (down), mirroring the extension's name-vanished
        # path. Anything else (timeout / no-reply while the daemon is busy) is
        # inconclusive and must not downgrade a shown ready card.
        if (e.matches(Gio.dbus_error_quark(), Gio.DBusError.SERVICE_UNKNOWN) or
                e.matches(Gio.dbus_error_quark(), Gio.DBusError.NAME_HAS_NO_OWNER)):
            return 'down'
        return 'inconclusive'
    except Exception:
        # Malformed Status payload / unexpected error — treat as inconclusive so
        # a transient glitch never downgrades a shown ready card.
        return 'inconclusive'


def _next_shown_state(current, probe):
    """The state a state-driven view should show, given what is currently shown
    and a fresh probe result. Pure — the testable core of the extension's
    inconclusive discipline.

      - 'inconclusive' NEVER flips a shown card: keep ``current``; with nothing
        shown yet, fall to the honest not-ready default ('down').
      - 'ready' / 'down' are definitive and replace the shown state.
    """
    if probe == 'inconclusive':
        return current if current is not None else 'down'
    return probe


def _intergen_engine_probe(on_state):
    """Probe engine readiness on a worker thread, then deliver the result to
    ``on_state(state)`` back on the GTK main loop. Returns immediately to the
    caller (same threading shape as _launch_intergen_setup)."""
    def worker():
        state = _intergen_engine_state_blocking()
        GLib.idle_add(on_state, state)
    threading.Thread(target=worker, daemon=True).start()


def _attribution_label():
    """An empty label that fills itself with the model attribution, or stays
    empty and invisible when none is owed.

    Built empty and filled from a worker thread on purpose. Determining the
    attribution runs `intergen --version` as a child process, and a first-boot
    greeter must never wait on one on the GTK main loop — the same threading
    shape _intergen_engine_probe uses. An empty label is hidden, so a machine
    owing no attribution shows no gap where a line would be.

    The text is set with set_label, never set_markup: this string is not
    markup, and a model name containing an ampersand would blank the whole
    label if it were parsed as one.
    """
    label = Gtk.Label()
    label.add_css_class('intergen-summon-text')
    label.set_justify(Gtk.Justification.CENTER)
    label.set_wrap(True)
    label.set_max_width_chars(88)
    label.set_margin_top(6)
    label.set_visible(False)

    def deliver(line):
        if line:
            label.set_label(line)
            label.set_visible(True)
        return False

    def worker():
        line = _qwen_attribution()
        GLib.idle_add(deliver, line)

    threading.Thread(target=worker, daemon=True).start()
    return label


def _build_intergen_ready_card():
    """The 'InterGen is ready' card — shown ONLY when the engine is definitively
    up. Points the user at the panel icon, which the panel extension shows on the
    same components.llama_server === true gate, so the two never disagree."""
    ready = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    ready.add_css_class('intergen-summon')
    ready.set_halign(Gtk.Align.CENTER)
    ready.set_margin_top(8)

    ready_title = Gtk.Label()
    # GREEN status: engine up.
    ready_title.set_markup(
        '<span foreground="#3ddc84">●</span>  InterGen is ready')
    ready_title.add_css_class('intergen-summon-key')
    ready.append(ready_title)

    ready_desc = Gtk.Label(
        label='InterGen is already set up on this machine — there\'s nothing '
              'more to do here. He\'s live and waiting in your top panel.'
    )
    ready_desc.add_css_class('intergen-summon-text')
    ready_desc.set_justify(Gtk.Justification.CENTER)
    ready_desc.set_wrap(True)
    ready_desc.set_max_width_chars(88)
    ready.append(ready_desc)

    ready_hint = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    ready_hint.set_halign(Gtk.Align.CENTER)
    ready_hint.set_margin_top(6)
    ready_icon = Gtk.Image.new_from_icon_name('intergenos-symbolic')
    ready_icon.set_pixel_size(30)
    ready_icon.add_css_class('intergen-icon-preview')
    ready_hint_label = Gtk.Label(
        label='Look for this icon in the top-right of your panel — '
              'click it anytime to start a conversation.')
    ready_hint_label.add_css_class('intergen-summon-text')
    ready_hint_label.set_wrap(True)
    ready_hint_label.set_max_width_chars(48)
    ready_hint.append(ready_icon)
    ready_hint.append(ready_hint_label)
    ready.append(ready_hint)
    # The model attribution the payload license requires, on the page that
    # reports the assistant set up on this machine.
    ready.append(_attribution_label())
    return ready


def _build_intergen_starting_card():
    """The honest intermediate card — InterGen is set up (model present) but his
    engine is not serving yet (first-boot warm-up, or the daemon restarting after
    setup). Does NOT claim ready and does NOT point at the panel icon (the panel
    gate won't show it until the engine is up), so the Welcomer and the panel
    never disagree. Flips to the ready card automatically when the engine comes
    up (see the poll in build_intergen_page)."""
    starting = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    starting.add_css_class('intergen-summon')
    starting.set_halign(Gtk.Align.CENTER)
    starting.set_margin_top(8)

    starting_title = Gtk.Label()
    # AMBER status: set up, engine warming up / not yet serving.
    starting_title.set_markup(
        '<span foreground="#e5a13a">●</span>  InterGen is starting…')
    starting_title.add_css_class('intergen-summon-key')
    starting.append(starting_title)

    starting_desc = Gtk.Label(
        label='InterGen is set up on this machine, but his engine isn\'t '
              'responding yet — he may still be warming up. There\'s nothing '
              'you need to do; once he\'s running he\'ll appear in your top '
              'panel automatically.'
    )
    starting_desc.add_css_class('intergen-summon-text')
    starting_desc.set_justify(Gtk.Justification.CENTER)
    starting_desc.set_wrap(True)
    starting_desc.set_max_width_chars(88)
    starting.append(starting_desc)
    # The model is on the machine on this card too — the engine is warming up,
    # not absent — so the attribution is owed here as well.
    starting.append(_attribution_label())
    return starting


def build_intergen_page():
    """Page 5: Meet InterGen — the AI assistant.

    This is the tallest page (intro copy + a 6-item example grid + an
    opt-in disclosure + a summon hint). valign=FILL + scroll=True below
    lets it scroll from the top rather than centering past both window
    edges (which clipped the title under the header and the last
    paragraph off the bottom — GBC001 welcomer overflow).
    """
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=11)
    box.set_valign(Gtk.Align.FILL)
    box.set_halign(Gtk.Align.CENTER)
    box.set_margin_start(20)
    box.set_margin_end(20)
    box.set_margin_top(24)
    box.set_margin_bottom(24)

    title = Gtk.Label(label='Meet InterGen')
    title.add_css_class('welcome-title')
    box.append(title)

    # Let the copy WRAP to the (now wider) content box rather than hard-breaking
    # at fixed points — fewer lines, so the one-click setup card below lifts
    # into the initial view instead of sitting under the fold.
    subtitle = Gtk.Label(
        label='InterGen is your personal AI, built right into InterGenOS. '
              'He can help you find files, explain system settings, troubleshoot '
              'problems, and he\'ll remember the preferences you ask him to.\n\n'
              'Talk to him like you\'d talk to a colleague who knows his way '
              'around your system.'
    )
    subtitle.add_css_class('welcome-subtitle')
    subtitle.set_justify(Gtk.Justification.CENTER)
    subtitle.set_wrap(True)
    subtitle.set_max_width_chars(82)
    box.append(subtitle)

    # What this machine can run — asked ONCE, here, because the model-size
    # question below depends on it (decided 2026-07-31).
    offer = _model_offer()

    # ONE box for the graphics subject: what the installer detected, why the
    # vendor driver is worth having (when it still is), and a switch per item
    # this machine can add and does not already have.
    #
    # It used to be two. A standalone "proprietary drivers are recommended"
    # banner with its own install button sat above a second box whose first
    # switch installed the same driver — the same action offered twice by two
    # controls that could disagree about state. The explanation now lives
    # inside the box it explains (decided 2026-08-22), and
    # _standalone_driver_banner_applies is the rule that keeps a second box
    # from coming back.
    #
    # State the detection even when there is no optional software to add.
    record = _gpu_detection_record()
    is_set_up = _intergen_is_set_up()

    def _on_engine_installed():
        if not is_set_up:
            lifted = _place_setup_card()
            setup_btn.grab_focus()
            if lifted:
                # Focus may scroll using the card's allocation before the
                # reorder. Reveal the stable heading without changing focus.
                viewport = setup_btn.get_ancestor(Gtk.Viewport)
                if viewport is not None:
                    viewport.scroll_to(title, None)

    gpu_section = _build_gpu_install_offer(
        record, on_engine_installed=_on_engine_installed)
    graphics = Gtk.Label(label=_gpu_detection_statement(
        record, offer, gpu_section is not None))
    graphics.add_css_class('intergen-graphics-statement')
    graphics.add_css_class('intergen-summon-text')
    graphics.set_justify(Gtk.Justification.CENTER)
    graphics.set_wrap(True)
    graphics.set_max_width_chars(82)
    box.append(graphics)
    if gpu_section is not None:
        box.append(gpu_section)
    if not is_set_up:
        scroll_hint = Gtk.Label(
            label='Scroll down to set InterGen up and choose his size.')
        scroll_hint.add_css_class('intergen-summon-text')
        scroll_hint.set_justify(Gtk.Justification.CENTER)
        scroll_hint.set_wrap(True)
        box.append(scroll_hint)

    # Example prompts — two columns. No "Things you can ask:" label: the boxed
    # questions are self-evidently prompts, so the heading is inferred visually
    # and just costs vertical space the setup card needs.
    examples_left = [
        '"What\'s using my disk space?"',
        '"Set up a firewall"',
        '"Why is my WiFi dropping?"',
    ]

    # Example prompts are drawn from request forms the shipped models pass in
    # measured testing — swap only for other measured-passing forms.
    examples_right = [
        '"What\'s my IP address?"',
        '"Explain what this process does"',
        '"Is sshd running?"',
    ]

    columns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    columns.set_homogeneous(True)

    for column_examples in [examples_left, examples_right]:
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        for example in column_examples:
            frame = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            frame.add_css_class('intergen-example')

            label = Gtk.Label(label=example)
            label.add_css_class('intergen-example-text')
            label.set_halign(Gtk.Align.START)
            frame.append(label)
            col.append(frame)
        columns.append(col)

    box.append(columns)

    # State detection (observed 2026-07-05; engine probe added 2026-07-11
    # after a post-install evaluation). On a Welcomer re-run where
    # InterGen is ALREADY set up, don't offer the setup button — but "set up"
    # (a model is in the store) is NOT "ready" (the engine is serving). The
    # store read is truthful about the download yet blind to the daemon, so the
    # old ready card claimed "look for his icon" while the panel extension —
    # which gates that icon on components.llama_server === true — kept it hidden
    # (the eval finding). So gate the ready card on the SAME engine signal, and
    # show an honest "starting" card until the engine is definitively up. First-
    # run onboarding is UNCHANGED: the opt-in disclosure + one-click setup card
    # below only build when NOT set up (this branch returns early).
    if is_set_up:
        state_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        state_box.set_halign(Gtk.Align.CENTER)
        # `shown['state']` carries the currently-displayed state across probe
        # callbacks so an INCONCLUSIVE probe never flips an already-shown ready
        # card (extension.js _checkReady discipline; logic in _next_shown_state).
        shown = {'state': None}

        def _render(probe):
            new_state = _next_shown_state(shown['state'], probe)
            if new_state == shown['state']:
                return
            shown['state'] = new_state
            child = state_box.get_first_child()
            while child is not None:
                nxt = child.get_next_sibling()
                state_box.remove(child)
                child = nxt
            state_box.append(_build_intergen_ready_card() if new_state == 'ready'
                             else _build_intergen_starting_card())

        # Honest default until a definitive ready arrives — mirrors the extension
        # starting with its icon HIDDEN and showing it only on a definitive ready.
        _render('down')
        box.append(state_box)

        def _poll():
            # GLib timers outlive widgets: stop once this page leaves the window
            # tree (Welcomer closed / page destroyed — GTK4 has no ::destroy).
            if state_box.get_root() is None:
                return GLib.SOURCE_REMOVE
            _intergen_engine_probe(_render)
            return GLib.SOURCE_CONTINUE

        # Probe now, then re-probe on a timer: the engine may still be warming up
        # while the user reads this page (first boot / just-finished setup), so
        # the card flips starting -> ready the moment llama_server comes up.
        _intergen_engine_probe(_render)
        # PyGObject override signature is (interval, function) — NOT the GJS
        # (priority, interval, function) the extension.js mirror uses.
        GLib.timeout_add_seconds(15, _poll)

        return wrap_with_background(box, 'intergen-bg', scroll=True)

    # Opt-in disclosure (D-010 posture: the AI does not run without
    # explicit user consent)
    opt_in = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    opt_in.add_css_class('intergen-summon')
    opt_in.set_halign(Gtk.Align.CENTER)
    opt_in.set_margin_top(8)

    opt_in_title = Gtk.Label(label='InterGen is opt-in — we don\'t run AI without your consent')
    opt_in_title.add_css_class('intergen-summon-key')
    opt_in.append(opt_in_title)

    opt_in_desc = Gtk.Label(
        label='Forge prompted you during installation: "Enable the InterGen AI assistant?" '
              '(default: NO). If you said YES, your service is already enabled. '
              'If you said NO, you can opt in any time — either by opening the '
              'InterGen AI app from your Applications menu, or with the '
              'one-click button below.'
    )
    opt_in_desc.add_css_class('intergen-summon-text')
    opt_in_desc.set_justify(Gtk.Justification.CENTER)
    opt_in_desc.set_wrap(True)
    opt_in_desc.set_max_width_chars(88)
    opt_in.append(opt_in_desc)

    box.append(opt_in)

    # One-click setup (Issue #2: no-terminal model-install onboarding).
    # Replaces the old "run intergen setup in a terminal" dead-end. Clicking
    # this IS the explicit opt-in gesture (D-010 consent posture); the streamed
    # output shows the chosen model + its license before the download proceeds.
    setup_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    setup_box.add_css_class('intergen-summon')
    setup_box.set_halign(Gtk.Align.CENTER)
    setup_box.set_margin_top(8)

    setup_title = Gtk.Label(label='Ready to meet him? Set InterGen up now')
    setup_title.add_css_class('intergen-summon-key')
    setup_box.append(setup_title)

    # The size comes from the offer, which reads it from the signed models
    # manifest — not from a constant. The retired sentence said "about 4-5 GB"
    # whatever the box was offered, and that was wrong on every rung once the
    # multimodal projector each model pulls is counted.
    _size_phrase = _setup_size_phrase(offer)
    setup_desc = Gtk.Label(
        label='One click downloads the local AI model that fits your hardware '
              f'({_size_phrase}5–30 minutes) and gets InterGen ready — no '
              'terminal needed. The model runs on your machine and sends '
              'nothing in the background; a web search you ask for, or accept '
              'when it is offered, sends its search words to the search service '
              'and fetches the first result\'s page. A network check such as '
              'ping or dig reaches the host it names, and runs without asking '
              'only when you ask for it directly and nothing from outside has '
              'been read in the conversation; otherwise the assistant asks you '
              'first. Your IP address is looked up at a public DNS resolver '
              'only when you ask for it, and a question goes to a cloud '
              'provider only if you set one up. You\'ll be asked to '
              'authenticate once.'
    )
    setup_desc.add_css_class('intergen-summon-text')
    setup_desc.set_justify(Gtk.Justification.CENTER)
    setup_desc.set_wrap(True)
    setup_desc.set_max_width_chars(88)
    setup_box.append(setup_desc)

    # Which model to install. The box reports what it can run; the person
    # decides (decided 2026-07-31). One runnable model = nothing to ask, so the
    # card stays exactly as it was. More than one = a real choice. An NVIDIA
    # card on the open-source driver reports no video memory, so capability
    # cannot be read at all — say so plainly and offer the 2B now or drivers
    # first, rather than silently installing the smallest model.
    # `offer` was read at the top of the page (the advisory banner is up there).
    chosen_tier = {'value': None}
    if offer:
        tiers = [int(t) for t in offer.get('tiers', []) if int(t) in _TIER_CHOICE_LABELS]
        if len(tiers) > 1:
            chosen_tier['value'] = tiers[0]
            choice_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            choice_box.set_halign(Gtk.Align.CENTER)
            choice_box.set_margin_top(6)
            first_radio = None
            for t in tiers:
                # Distinct names, on purpose. This loop used to bind `title`
                # and `note` — and `title` is also the page HEADING widget,
                # bound at the top of this function. The loop runs only when
                # more than one model size is offered, which on an NVIDIA
                # machine is only once the vendor driver is installed; on
                # exactly those machines the heading's name was left holding
                # a string, and the driver-done branch further down passed it
                # to reorder_child_after as the sibling widget. The Welcomer
                # then crashed before it had a window, at the precise moment
                # it came back to finish setting InterGen up (measured on the
                # reference laptop 2026-09-02). tests/welcome/
                # test_welcomer_after_the_driver_leg.py builds this page in
                # that state.
                rung_title, rung_note = _tier_label(t, offer)
                radio = Gtk.CheckButton(label=f'{rung_title} — {rung_note}')
                if first_radio is None:
                    first_radio = radio
                    radio.set_active(True)
                else:
                    radio.set_group(first_radio)

                def _on_pick(button, tier_value=t):
                    if button.get_active():
                        chosen_tier['value'] = tier_value

                radio.connect('toggled', _on_pick)
                choice_box.append(radio)
            setup_box.append(choice_box)
        elif tiers:
            chosen_tier['value'] = tiers[0]

    setup_btn = Gtk.Button(label='Set up InterGen now')
    setup_btn.add_css_class('suggested-action')
    setup_btn.set_halign(Gtk.Align.CENTER)
    setup_btn.set_margin_top(4)
    setup_box.append(setup_btn)

    setup_status = Gtk.Label(label='')
    setup_status.add_css_class('intergen-summon-text')
    setup_status.set_justify(Gtk.Justification.CENTER)
    setup_status.set_wrap(True)
    setup_status.set_max_width_chars(70)
    setup_status.set_visible(False)
    setup_box.append(setup_status)

    # On completion, show EXACTLY what to look for: the brand-blue panel icon
    # the user will see in the top bar (top-right, next to the system icons).
    setup_done_hint = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    setup_done_hint.set_halign(Gtk.Align.CENTER)
    setup_done_hint.set_margin_top(6)
    setup_done_hint.set_visible(False)
    done_icon = Gtk.Image.new_from_icon_name('intergenos-symbolic')
    done_icon.set_pixel_size(28)
    done_icon.add_css_class('intergen-icon-preview')
    done_hint_label = Gtk.Label(
        label='Look for this icon in the top-right of your panel — click it anytime.')
    done_hint_label.add_css_class('intergen-summon-text')
    done_hint_label.set_wrap(True)
    done_hint_label.set_max_width_chars(48)
    setup_done_hint.append(done_icon)
    setup_done_hint.append(done_hint_label)
    setup_box.append(setup_done_hint)

    def _start_setup(btn):
        btn.set_sensitive(False)
        btn.set_label('Setting InterGen up…')
        setup_status.set_visible(True)
        setup_status.set_text('Starting setup…')

        def on_line(line):
            setup_status.set_text(line)

        def on_done(success, message=None):
            if success:
                btn.set_label('InterGen is ready ✓')
                setup_status.set_text(
                    'InterGen is ready — find him in your top panel.')
                setup_done_hint.set_visible(True)
            else:
                btn.set_sensitive(True)
                btn.set_label('Set up InterGen now')
                setup_status.set_text(
                    message or
                    'Setup didn\'t finish. You can try again, or run '
                    '"intergen setup" in a terminal.')

        _launch_intergen_setup(on_line, on_done, tier=chosen_tier['value'])

    def _on_setup_clicked(btn):
        """Gate the install behind an explicit choice when the advisory is on.

        Without this the button silently meant "install the 2B" on a machine
        whose capability could not be read — the user was told nothing at the
        moment they committed, and the choice they were supposed to be offered
        (drivers first, or the 2B now) existed only in the terminal flow. The
        dialog puts the same two options in front of them here, and installs
        nothing until one is picked (decided 2026-07-31).
        """
        if not (offer and offer.get('advisory')):
            _start_setup(btn)
            return
        dialog = Gtk.AlertDialog()
        dialog.set_modal(True)
        dialog.set_message(_ADVISORY_HEADING)
        dialog.set_detail(_ADVISORY_BODY_PLAIN)
        dialog.set_buttons(['Install NVIDIA drivers first',
                            'Continue with the 2B model'])
        dialog.set_default_button(0)
        dialog.set_cancel_button(0)

        def _answered(dlg, result):
            try:
                choice = dlg.choose_finish(result)
            except Exception:
                # Dismissed (Escape / closed) — the safe reading is "I did not
                # agree to anything", so nothing installs.
                choice = 0
            if choice == 1:
                _start_setup(btn)
                return
            setup_status.set_visible(True)
            setup_status.set_text(
                'Nothing was installed. Install NVIDIA\'s drivers, reboot, '
                'then open this page again to be offered the larger models.')

        dialog.choose(btn.get_root(), None, _answered)

    setup_btn.connect('clicked', _on_setup_clicked)
    box.append(setup_box)

    # Keep one setup card. Either completed leg makes it the next action;
    # a missing record or an inconclusive package check leaves the disclosure
    # before it. The NVIDIA driver-only path retains its existing wording.
    done_note = Gtk.Label()
    done_note.add_css_class('intergen-summon-key')
    done_note.set_justify(Gtk.Justification.CENTER)
    done_note.set_wrap(True)
    done_note.set_max_width_chars(88)

    def _place_setup_card():
        driver_done = _driver_leg_is_done()
        if _setup_card_placement(driver_done or _engine_leg_is_done()) != 'after-title':
            return False
        done_note.set_text(
            'Your graphics driver is installed. The next step is to set '
            'InterGen up.' if driver_done else
            'Your compute engine is installed. The next step is to set '
            'InterGen up.')
        if done_note.get_parent() is None:
            box.append(done_note)
        box.reorder_child_after(done_note, title)
        box.reorder_child_after(setup_box, done_note)
        scroll_hint.set_visible(False)
        return True

    _place_setup_card()

    # Once enabled — where to find InterGen
    summon = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    summon.add_css_class('intergen-summon')
    summon.set_halign(Gtk.Align.CENTER)
    summon.set_margin_top(8)

    summon_icon = Gtk.Image.new_from_icon_name('intergenos-symbolic')
    summon_icon.set_pixel_size(30)
    summon_icon.add_css_class('intergen-icon-preview')
    summon_icon.set_halign(Gtk.Align.CENTER)
    summon.append(summon_icon)

    summon_title = Gtk.Label(label='This is InterGen\'s icon — once enabled, it lives in your top panel')
    summon_title.add_css_class('intergen-summon-key')
    summon.append(summon_title)

    summon_desc = Gtk.Label(
        label='Click it anytime to start a conversation. He\'s there, ready when you are.'
    )
    summon_desc.add_css_class('intergen-summon-text')
    summon_desc.set_justify(Gtk.Justification.CENTER)
    summon.append(summon_desc)

    box.append(summon)

    return wrap_with_background(box, 'intergen-bg', scroll=True)


def build_community_page():
    """Page 7: Documentation and community links — branded link cards (G3-14)."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    box.set_valign(Gtk.Align.CENTER)
    box.set_halign(Gtk.Align.CENTER)

    title = Gtk.Label(label='You\'re Part of Something')
    title.add_css_class('page-title')
    box.append(title)

    subtitle = Gtk.Label(
        label='InterGenOS is open source and built in the open.\n'
              'Read it, build it, make it better.'
    )
    subtitle.add_css_class('page-subtitle')
    subtitle.set_justify(Gtk.Justification.CENTER)
    box.append(subtitle)

    cards_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    cards_box.set_halign(Gtk.Align.CENTER)
    cards_box.set_margin_top(8)

    # (icon, heading, description, url). Every name here must resolve in the
    # shipped InterGenOS -> Adwaita -> hicolor lookup chain; emblem-* symbolics
    # are pruned from modern Adwaita and render as image-missing (the wiki row
    # shipped that way on ge9b-11). The wiki row carries the first-party mark.
    links = [
        ('applications-engineering-symbolic', 'Source & Releases',
         'Every line is on GitHub — clone it, build it from scratch, follow development.',
         'https://github.com/InterGenJLU/intergenos'),
        ('dialog-warning-symbolic', 'Report an Issue',
         'Found something off? Every report makes the system more secure.',
         'https://github.com/InterGenJLU/intergenos/issues'),
        ('org.intergenos.Wiki', 'Documentation & Wiki',
         'Install guides, the build pipeline, and how every piece fits together.',
         'https://github.com/InterGenJLU/intergenos/wiki'),
    ]

    def _open_uri(url):
        try:
            Gio.AppInfo.launch_default_for_uri(url, None)
        except Exception:
            subprocess.Popen(['xdg-open', url])

    for icon_name, heading_text, desc_text, url in links:
        card = Gtk.Button()
        card.add_css_class('community-card')
        card.add_css_class('flat')
        card.set_can_focus(True)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        row.set_hexpand(True)

        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.set_pixel_size(26)
        icon.add_css_class('community-card-icon')
        icon.set_valign(Gtk.Align.CENTER)
        row.append(icon)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text_box.set_hexpand(True)
        text_box.set_valign(Gtk.Align.CENTER)
        name_label = Gtk.Label(label=heading_text, xalign=0)
        name_label.add_css_class('community-card-heading')
        text_box.append(name_label)
        desc_label = Gtk.Label(label=desc_text, xalign=0)
        desc_label.add_css_class('community-card-desc')
        desc_label.set_wrap(True)
        desc_label.set_max_width_chars(50)
        text_box.append(desc_label)
        row.append(text_box)

        arrow = Gtk.Label(label='↗')  # ↗ — opens in your browser
        arrow.add_css_class('community-card-arrow')
        arrow.set_valign(Gtk.Align.START)
        row.append(arrow)

        card.set_child(row)
        card.connect('clicked', lambda b, u=url: _open_uri(u))
        cards_box.append(card)

    box.append(cards_box)

    creed = Gtk.Label(label='Security is not first — it is only.')
    creed.add_css_class('community-creed')
    creed.set_justify(Gtk.Justification.CENTER)
    creed.set_margin_top(6)
    box.append(creed)

    return wrap_with_background(box, 'community-bg', scroll=True)


def build_done_page():
    """Page 8: All set."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
    box.set_valign(Gtk.Align.CENTER)
    box.set_halign(Gtk.Align.CENTER)

    title = Gtk.Label(label='You\'re All Set')
    title.add_css_class('welcome-title')
    box.append(title)

    subtitle = Gtk.Label(
        label='Your InterGenOS desktop is configured and ready.\n\n'
              'Anything you chose here can be changed anytime — re-run '
              'this welcomer, or use Settings, the Extensions app, '
              'or the InterGen AI app from your Applications menu.\n\n'
              'Enjoy your machine.'
    )
    subtitle.add_css_class('welcome-subtitle')
    subtitle.set_justify(Gtk.Justification.CENTER)
    subtitle.set_wrap(True)
    subtitle.set_max_width_chars(70)
    box.append(subtitle)

    return wrap_with_background(box, 'done-bg', scroll=True)


# ---------------------------------------------------------------------------
# Main application
# ---------------------------------------------------------------------------

# Exit status when the window could not be built. The launcher marks the
# Welcomer as done — and hides it from every later login — on a clean exit,
# so a run that never showed a window has to say so in its status. It did not:
# an exception in do_activate is printed by the GTK bindings and swallowed,
# the main loop ends with no window, and the process exited 0. On the reference
# laptop that turned the crash above into a permanent state — the crashed run
# was recorded as the user having finished, and the app-menu entry crashed the
# same way (2026-09-02). Any non-zero value would do; this one is out of the
# way of the codes the launcher passes through unchanged.
_EXIT_ACTIVATION_FAILED = 70


class WelcomeApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id='com.intergenos.welcome')
        self.activation_failed = False

    def do_activate(self):
        try:
            self._activate()
        except Exception:
            # The traceback still goes to the journal, as before; what is new
            # is that the failure reaches the exit status. Nothing here tries
            # to carry on: a page that could not be built is a wizard that
            # would be missing a step.
            import traceback
            traceback.print_exc()
            self.activation_failed = True
            self.quit()

    def _activate(self):
        load_css()

        win = Adw.ApplicationWindow(application=self)
        win.set_title('InterGenOS')
        # 760x720 gives every page vertical headroom (font-scale variance,
        # the Meet InterGen page) while still fitting a 1366x768 laptop
        # under the GNOME top bar. The Meet InterGen page additionally
        # scrolls (wrap_with_background scroll=True) for any residual
        # overflow at large text scale.
        win.set_default_size(760, 720)
        win.add_css_class('welcome-window')

        # Main layout: navigation view
        nav = Adw.NavigationView()
        win.set_content(nav)

        # Build all pages
        pages = []

        # Page 1: Welcome
        welcome = build_welcome_page()
        pages.append(('Welcome', welcome))

        # Page 2: Appearance
        appearance = build_appearance_page()
        pages.append(('Appearance', appearance))

        # Page 3: Layout (the GNOME top bar the image ships, a Windows-style
        # taskbar, or the top bar with a dock) — directly after the Theme page
        # per the G3-20 greenlit design; drawn as the machine is.
        layout = build_layout_page()
        pages.append(('Layout', layout))

        # Page 4: Extensions
        extensions = build_extensions_page()
        pages.append(('Extensions', extensions))

        # Page 4: Shortcuts
        shortcuts = build_shortcuts_page()
        pages.append(('Shortcuts', shortcuts))

        # Enable Services (opt-in print / discovery / SSH toggles — privileged
        # via pkexec). After Shortcuts, before the Prompt/Meet-InterGen pages.
        services = build_services_page()
        pages.append(('Enable Services', services))

        # Finding Websites — which name server this machine uses. After the
        # service toggles because it is the same kind of thing (a system
        # setting the user may want to change), and before the pages about
        # InterGen because a machine that cannot look names up cannot download
        # his model, which is the failure that brings people here.
        dns = build_dns_page()
        pages.append(('Finding Websites', dns))

        # Page 5: Prompt (Stock vs Starship — D-014 ratified 2026-05-20)
        prompt = build_prompt_page()
        pages.append(('Prompt', prompt))

        # Page 6: Meet InterGen
        # Short header title — 'Introducing your system AI' was truncated in
        # the header bar (wordmark + Next button squeeze the centered title
        # slot), so this stays well under the length that fits.
        #
        # Changed 2026-07-31 from 'Meet InterGen', which repeated the page's
        # own H1 verbatim and spent the header on a word the reader has just
        # read. 'AI Assistant' says what the page is about to someone who does
        # not yet know the product name, and it stays accurate once InterGen is
        # set up and the page shows its ready state instead of a setup card —
        # which a 'Setup' wording would not.
        intergen = build_intergen_page()
        pages.append(('AI Assistant', intergen))

        # Page 6: Community
        community = build_community_page()
        pages.append(('Community', community))

        # Page 7: Done
        done = build_done_page()
        pages.append(('Done', done))

        # Build navigation pages with Next/Back buttons
        # Header-bar wordmark crop (170x45). The full
        # /usr/share/intergenos/intergenos_wordmark_transparent.png is
        # too tall and trips a Gtk.Picture+ContentFit.CONTAIN measure
        # assertion in libadwaita when its aspect is shorter than the
        # widget slot. intergen-mark ships the header crop at this path.
        wordmark_path = '/usr/share/intergenos/intergenos_wordmark_header.png'

        for i, (title, content) in enumerate(pages):
            page = Adw.NavigationPage()
            page.set_title(title)

            toolbar = Adw.ToolbarView()
            header = Adw.HeaderBar()
            header.add_css_class('welcome-header')
            header.add_css_class('flat')

            # Wordmark in the header bar's left-aligned slot via
            # pack_start (decided 2026-05-22: left-aligned).
            # pack_start leaves the centered title-widget slot free, so
            # each page's title text still renders in the center per
            # Adw.HeaderBar default behavior. Gtk.Picture handles HiDPI.
            if os.path.exists(wordmark_path):
                wordmark = Gtk.Picture.new_for_filename(wordmark_path)
                wordmark.set_content_fit(Gtk.ContentFit.CONTAIN)
                # Native aspect 170:45 = 3.778; sits just above the
                # widget's 170:46 = 3.696 so CONTAIN is width-bound.
                wordmark.set_size_request(170, 46)
                # can_shrink(False) pins the minimum at the requested size
                # (PI-11). All 8 page headers are built upfront, before the
                # window is sized; without this the header Picture gets a
                # transient 0x0 allocation and ContentFit.CONTAIN snapshots a
                # degenerate rect — a flood of "pixman_region32_init_rect:
                # Invalid rectangle passed" (dozens of repeats, one wave per
                # page) and a relayout churn that pegged CPU at first boot on
                # 1366x768. The crop is shown at ~native size, so refusing to
                # shrink is render-neutral.
                wordmark.set_can_shrink(False)
                wordmark.add_css_class('welcome-header-wordmark')
                header.pack_start(wordmark)

            # Navigation buttons
            if i < len(pages) - 1:
                next_btn = Gtk.Button(label='Next')
                next_btn.add_css_class('suggested-action')

                def on_next(btn, idx=i):
                    # Apply the extension picks when leaving the page that
                    # carries them.
                    #
                    # Found by identity, not by position. This used to read
                    # pages[2] and fire on idx == 2, which was the Extensions
                    # page when it was written and stopped being it the day
                    # the Layout page was inserted ahead of it. Nothing failed
                    # loudly: the Layout widget has no _collect_extensions (now
                    # _apply_changes), so
                    # the hasattr guard turned the whole thing into a silent
                    # no-op and every extension toggle on that page went
                    # nowhere. Asking the widget what it is removes the class
                    # rather than re-fixing the number (corrected 2026-08-04).
                    # A write that could not be made keeps the person on the
                    # page, which says why (its apply_changes).
                    leaving_widget = pages[idx][1]
                    if hasattr(leaving_widget, '_apply_changes'):
                        if leaving_widget._apply_changes() is not None:
                            return

                    next_page_title = pages[idx + 1][0]
                    for child_page in nav_pages:
                        if child_page.get_title() == next_page_title:
                            nav.push(child_page)
                            break

                next_btn.connect('clicked', on_next)
                header.pack_end(next_btn)
            else:
                # Last page: Close button
                close_btn = Gtk.Button(label='Get Started')
                close_btn.add_css_class('suggested-action')
                close_btn.connect('clicked', lambda b: self.quit())
                header.pack_end(close_btn)

            if i == 0:
                skip_btn = Gtk.Button(label='Skip Setup')
                skip_btn.connect('clicked', lambda b: self.quit())
                header.pack_start(skip_btn)

            toolbar.add_top_bar(header)
            toolbar.set_content(content)
            page.set_child(toolbar)
            pages[i] = (title, content, page)

        nav_pages = [p[2] for p in pages]
        nav.push(nav_pages[0])

        # ---- Auto-surface the Finding Websites page ----
        # The ruled behaviour: when name resolution is what failed, this page
        # is shown by itself, with the cause named. It is what makes this a
        # fix rather than a settings panel — the user who needs it is exactly
        # the user who has no way of knowing it exists, because from where
        # they are sitting the machine simply does not work.
        #
        # At start-up the cause comes from the machine's own state alone
        # (_startup_name_server_cause): no name is looked up and no connection
        # is opened, because nobody has asked for anything yet. The read runs
        # on a worker thread, since resolvectl is a subprocess with a timeout
        # and the interface has to stay responsive; the result arrives back on
        # the main loop. A download the person starts later surfaces the page
        # through _request_dns_page when its probe finds name lookups failing.
        #
        # Both go through the one hook below. The page is put in front first
        # and read back (_surface_page_for_cause): a page the person has
        # already walked past is returned to, since libadwaita refuses to push
        # a page that is in the stack, and its banner then says that Next
        # leads back to where they were; the banner is revealed, and anything
        # said about the page being opened, only once it is the page they see.
        dns_page_title = 'Finding Websites'
        dns_nav_page = next(p for p in nav_pages
                            if p.get_title() == dns_page_title)

        def _surface(cause):
            return _surface_page_for_cause(nav, dns_nav_page, dns, cause)

        global _surface_dns_page
        _surface_dns_page = _surface

        def _startup_check():
            cause = _startup_name_server_cause()
            if cause is not None:
                GLib.idle_add(_surface_dns_page_once, cause)

        threading.Thread(target=_startup_check, daemon=True).start()

        win.present()


def main():
    app = WelcomeApp()
    rc = app.run()
    if app.activation_failed and rc == 0:
        rc = _EXIT_ACTIVATION_FAILED
    sys.exit(rc)


if __name__ == '__main__':
    main()
