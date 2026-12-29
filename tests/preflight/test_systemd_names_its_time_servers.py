"""systemd's default time servers are a stated project choice, never meson's compiled-in fallback.

The recipe passed no ntp-servers option, so every installed machine's systemd-timesyncd
polled the option's compiled-in default (Google's time servers) while nothing in the tree
named that choice. systemd is built twice: a newly installed system runs the second build's
systemd-timesyncd, an upgraded one the first's, so a choice stated in one recipe alone leaves
the other's machines out. The option is read, as text, from every recipe that builds systemd:
the NTP Pool's four numbered zones, and nothing else.
"""

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
EXPECTED = ["0.pool.ntp.org", "1.pool.ntp.org", "2.pool.ntp.org", "3.pool.ntp.org"]


def _recipes_that_build_the_time_service():
    """Every systemd recipe that configures the whole of systemd, by its path from the root."""
    found = []
    for build_sh in sorted(REPO_ROOT.glob("packages/*/systemd*/build.sh")):
        text = build_sh.read_text(encoding="utf-8")
        if "meson setup" in text:
            found.append(build_sh.relative_to(REPO_ROOT).as_posix())
    return found


def _stated_servers(recipe):
    text = (REPO_ROOT / recipe).read_text(encoding="utf-8")
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    match = re.search(r"-D\s*ntp-servers=(['\"])(.*?)\1", code)
    return match.group(2).split() if match else None


class TestSystemdNamesItsTimeServers(unittest.TestCase):
    def test_both_builds_are_read(self):
        self.assertEqual(
            _recipes_that_build_the_time_service(),
            ["packages/core/systemd/build.sh", "packages/desktop/systemd-pass2/build.sh"])

    def test_every_build_states_the_pool_zones_only(self):
        for recipe in _recipes_that_build_the_time_service():
            with self.subTest(recipe=recipe):
                self.assertIsNotNone(
                    _stated_servers(recipe),
                    f"{recipe} passes no -D ntp-servers option, so meson's compiled-in "
                    "fallback would be the time source of the machines it reaches")
                self.assertEqual(_stated_servers(recipe), EXPECTED)

    def test_no_compiled_in_fallback_host_is_named(self):
        for recipe in _recipes_that_build_the_time_service():
            with self.subTest(recipe=recipe):
                for server in _stated_servers(recipe) or []:
                    self.assertNotIn("google", server)


if __name__ == "__main__":
    unittest.main()
