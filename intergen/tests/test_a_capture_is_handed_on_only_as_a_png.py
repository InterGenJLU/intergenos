# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A capture is handed on only as a PNG image's bytes, from either path.

The screenshot portal's file was refused when it was empty or did not begin
with the PNG signature; the webcam program's file was not checked at all, so
a capture program that exited 0 and left its output empty was reported as
"[Image captured via fswebcam: 0KB PNG]" and its empty bytes were handed on
labelled as a PNG. One check (take_screenshot._checked_png) now stands on
both paths, each refusing in its own words.

The webcam cells run a stand-in capture program the test writes into its own
directory, first on PATH: no camera is touched. It exits 0 every time and
leaves its output empty, or not a PNG, or a real PNG.

* an empty webcam capture fails, and says no image bytes were produced;
* a webcam capture that is not a PNG fails, and says so;
* a real PNG from the webcam path is handed on as before;
* the one check refuses empty and non-PNG bytes in the words it is given and
  hands a PNG's bytes back unchanged.

The portal path's own cells (an empty file, a file that is not a PNG, a real
capture through the portal double) are test_take_screenshot.py's.
"""

from __future__ import annotations

import base64
import os
import shlex
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

from intergen.tools import take_screenshot as ts


def _png_1x1() -> bytes:
    """A complete one-pixel PNG image."""
    def chunk(kind: bytes, body: bytes) -> bytes:
        return (struct.pack(">I", len(body)) + kind + body
                + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF))
    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\x00\x20\x40\x60")
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", pixels) + chunk(b"IEND", b""))


class TheWebcamPath(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        self.frame = self.dir / "frame"

    def _capture(self, frame: bytes):
        """execute(source=webcam) with a stand-in fswebcam that exits 0 and
        leaves `frame` as its output file."""
        self.frame.write_bytes(frame)
        program = self.bin / "fswebcam"
        program.write_text(
            "#!/bin/sh\n"
            "# A stand-in capture program: its last argument is the output file.\n"
            'for out; do :; done\n'
            f'cat {shlex.quote(str(self.frame))} > "$out"\n',
            encoding="utf-8")
        program.chmod(0o755)
        path = f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}"
        with mock.patch.dict(os.environ, {"PATH": path}):
            tool = ts.TakeScreenshotTool()
            self.assertEqual(tool._webcam, "fswebcam")
            return tool.execute({"source": "webcam"})

    def test_an_empty_capture_fails_and_says_no_image_bytes_were_produced(self):
        result = self._capture(b"")
        self.assertFalse(result.success, result.content)
        self.assertIsNone(result.image_data)
        self.assertIn("the webcam capture (fswebcam) reported success but "
                      "produced no image bytes", result.content)

    def test_a_capture_that_is_not_a_png_fails_and_says_so(self):
        result = self._capture(b"GIF89a not a portable network graphic")
        self.assertFalse(result.success, result.content)
        self.assertIsNone(result.image_data)
        self.assertIn("is not a PNG image, so it is not handed on as one",
                      result.content)

    def test_a_real_png_is_handed_on_as_before(self):
        frame = _png_1x1()
        result = self._capture(frame)
        self.assertTrue(result.success, result.content)
        self.assertIn("[Image captured via fswebcam: 0KB PNG]", result.content)
        prefix = "data:image/png;base64,"
        self.assertTrue(result.image_data.startswith(prefix))
        self.assertEqual(base64.b64decode(result.image_data[len(prefix):]), frame)


class TheOneCheck(unittest.TestCase):

    def test_empty_bytes_are_refused_in_the_words_given(self):
        with self.assertRaisesRegex(RuntimeError, "^nothing here$"):
            ts._checked_png(b"", empty="nothing here", not_png="not one")

    def test_bytes_that_are_not_a_png_are_refused_in_the_words_given(self):
        with self.assertRaisesRegex(RuntimeError, "^not one$"):
            ts._checked_png(b"\x89PNG\r\n", empty="nothing here", not_png="not one")

    def test_a_pngs_bytes_are_handed_back_unchanged(self):
        frame = _png_1x1()
        self.assertIs(ts._checked_png(frame, empty="e", not_png="n"), frame)


if __name__ == "__main__":
    unittest.main()
