# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A package how-to that names this computer is answered, never told the
documentation is missing while the corpus holds the package's own page.

"how do i update vlc on this computer?" and "how do i upgrade vlc on this
computer?" reach the wiki path's "I don't have documentation for that" on
both floors, while "how do i install vlc" is answered by the corpus's VLC
page (VLC is not packaged; mpv is). The index lookup answers no for vlc, as
this package index does, so the row does not depend on the machine's index.
"""
import unittest
from unittest import mock

from intergen.interfaces.types import LLMResponse
from intergen.tests.test_truth_screens import _router

DEFLECTION = "I don't have documentation for that"


class APackageHowToOnThisComputerIsAnswered(unittest.TestCase):
    def test_update_and_upgrade_vlc_on_this_computer(self):
        for floor, locked in (("locked", True), ("native", False)):
            router = _router(locked=locked)
            router._llm.chat = mock.Mock(return_value=LLMResponse(text="stub answer", model="stub"))
            router._llm.stream = mock.Mock(side_effect=lambda *a, **k: iter(["stub answer"]))
            router._llm.stream_with_tools = mock.Mock(side_effect=lambda *a, **k: iter(["stub answer"]))
            for question in ("how do i update vlc on this computer?",
                             "how do i upgrade vlc on this computer?"):
                router.reset_conversation_state()
                with mock.patch.object(router, "_cite_source", return_value=""), \
                        mock.patch.object(router, "_package_in_index", return_value=False):
                    result = router.route(question)
                with self.subTest(floor=floor, question=question):
                    self.assertNotIn(DEFLECTION, result.text or "",
                                     f"{question!r} answered by {result.source}: {(result.text or '')[:160]!r}")


if __name__ == "__main__":
    unittest.main()
