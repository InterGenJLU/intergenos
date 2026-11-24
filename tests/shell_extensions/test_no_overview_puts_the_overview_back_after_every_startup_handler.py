"""intergen-no-overview puts the overview back after every startup handler.

While the shell starts, intergen-no-overview sets Main.sessionMode.hasOverview
to false so the first session is not drawn in the overview, and on
startup-complete it puts the value it found back. Other shipped extensions
copy hasOverview while the shell starts and write their copy back at
startup-complete: dash-to-dock (docking.js 2473 and 2498), dash-to-panel and
ArcMenu. One that starts after intergen-no-overview copies its false, and its
handler, connected later, runs after the restore, so the session would keep
hasOverview false until the next session-mode change. The shell starts
extensions in its scan order, not the enabled list's, so which one starts
first is the install's. The end state must not depend on it.

Each case runs the shipped extension.js under gjs, with stand-ins for the
three shell modules it imports: the session mode, a layout manager that is a
real GObject with the startup-complete signal (so its handlers run in the
order they were connected, as the shell's do), the overview and its controls.
Only the three import lines are rewritten, each checked to be there once.
Nothing here starts a shell, a display or a bus.
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EXTENSION = (REPO / "assets" / "intergen-no-overview"
             / "intergen-no-overview@intergenos.org" / "extension.js")

IMPORTS = {
    "import * as Main from 'resource:///org/gnome/shell/ui/main.js';":
        "import * as Main from './stand-in-main.js';",
    "import * as OverviewControls from 'resource:///org/gnome/shell/ui/overviewControls.js';":
        "import * as OverviewControls from './stand-in-overview-controls.js';",
    "import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';":
        "import {Extension} from './stand-in-extension.js';",
}

STAND_IN_MAIN = r"""
import GObject from 'gi://GObject';
const LayoutManager = GObject.registerClass(
    {Signals: {'startup-complete': {}}},
    class LayoutManager extends GObject.Object {});
export const layoutManager = new LayoutManager();
layoutManager._startingUp = true;
export const sessionMode = {currentMode: 'user', hasOverview: true};
export const overview = {
    visible: false,
    hides: 0,
    hide() { this.visible = false; this.hides += 1; },
    show() { this.visible = true; },
    runStartupAnimation: async function () {},
    _overview: {controls: {_stateAdjustment: {value: 1}}},
};
"""

STAND_IN_CONTROLS = "export const ControlsState = {HIDDEN: 0, WINDOW_PICKER: 1, APP_GRID: 2};\n"

STAND_IN_EXTENSION = ("export class Extension {\n"
                      "    constructor(metadata) { this.metadata = metadata; }\n"
                      "}\n")

# The shell's startup as each case runs it: the other extension (when there
# is one) starts before or after intergen-no-overview, copying hasOverview
# at its start and writing the copy back at startup-complete, as
# dash-to-dock does; then startup completes, and the main loop runs past
# intergen-no-overview's post-startup timer. MODE_CHANGE, when true, moves
# the session to another mode before the timer, with hasOverview false as
# that mode has it.
DRIVER = r"""
import GLib from 'gi://GLib';
import * as Main from './stand-in-main.js';
import NoOverview from './extension.js';

const OTHER = '%(other)s';
const MODE_CHANGE = %(mode_change)s;
function otherStarts() {
    const copied = Main.sessionMode.hasOverview;
    Main.layoutManager.connect('startup-complete', () => {
        Main.sessionMode.hasOverview = copied;
    });
    return copied;
}
let copied = null;
if (OTHER === 'before')
    copied = otherStarts();
const ext = new NoOverview({uuid: 'intergen-no-overview@intergenos.org'});
ext.enable();
const whileStarting = Main.sessionMode.hasOverview;
if (OTHER === 'after')
    copied = otherStarts();
Main.layoutManager._startingUp = false;
Main.layoutManager.emit('startup-complete');
const afterHandlers = Main.sessionMode.hasOverview;
if (MODE_CHANGE) {
    Main.sessionMode.currentMode = 'unlock-dialog';
    Main.sessionMode.hasOverview = false;
}
const loop = new GLib.MainLoop(null, false);
GLib.timeout_add(GLib.PRIORITY_DEFAULT, 1000, () => {
    loop.quit();
    return GLib.SOURCE_REMOVE;
});
loop.run();
print(JSON.stringify({copied, whileStarting, afterHandlers,
                      afterTimer: Main.sessionMode.hasOverview,
                      hides: Main.overview.hides}));
"""


def _startup(other, mode_change=False):
    gjs = shutil.which("gjs")
    if gjs is None:
        raise unittest.SkipTest("gjs is not installed here")
    source = EXTENSION.read_text()
    for line, stand_in in IMPORTS.items():
        if source.count(line) != 1:
            raise AssertionError("extension.js no longer imports this line once: " + line)
        source = source.replace(line, stand_in)
    with tempfile.TemporaryDirectory(prefix="igos-no-overview-") as tmp:
        d = Path(tmp)
        (d / "extension.js").write_text(source)
        (d / "stand-in-main.js").write_text(STAND_IN_MAIN)
        (d / "stand-in-overview-controls.js").write_text(STAND_IN_CONTROLS)
        (d / "stand-in-extension.js").write_text(STAND_IN_EXTENSION)
        (d / "driver.js").write_text(DRIVER % {"other": other,
                                               "mode_change": "true" if mode_change else "false"})
        env = {k: v for k, v in os.environ.items()
               if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
        env["HOME"] = tmp
        r = subprocess.run([gjs, "-m", str(d / "driver.js")], cwd=tmp, env=env,
                           capture_output=True, text=True, timeout=60)
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("{")]
    if r.returncode != 0 or not lines:
        raise AssertionError("the startup did not run (status %s):\n%s"
                             % (r.returncode, r.stderr[-3000:]))
    return json.loads(lines[-1])


class TheOverviewIsBackAfterEveryStartupHandler(unittest.TestCase):

    def test_alone_it_puts_the_overview_back(self):
        out = _startup("none")
        self.assertFalse(out["whileStarting"], "the overview was not suppressed while the shell started")
        self.assertTrue(out["afterTimer"])

    def test_an_extension_that_starts_after_it_and_writes_false_back_is_overruled(self):
        out = _startup("after")
        self.assertFalse(out["copied"], "the other extension did not copy the false")
        self.assertFalse(out["afterHandlers"], "the other extension's handler did not write false back")
        self.assertTrue(out["afterTimer"],
                        "the session keeps hasOverview false after an extension wrote its copy back")

    def test_an_extension_that_starts_before_it_leaves_the_overview_back(self):
        out = _startup("before")
        self.assertTrue(out["copied"])
        self.assertTrue(out["afterTimer"])

    def test_a_session_mode_change_before_the_timer_is_left_as_the_mode_has_it(self):
        out = _startup("after", mode_change=True)
        self.assertFalse(out["afterTimer"],
                         "the overview was put back in a session mode that has none")
