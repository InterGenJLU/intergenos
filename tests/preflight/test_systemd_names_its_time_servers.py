"""systemd's default time servers are a stated project choice, never meson's compiled-in fallback.

The recipe passed no ntp-servers option, so every installed machine's systemd-timesyncd
polled the option's compiled-in default (Google's time servers) while nothing in the tree
named that choice. The option is read from the recipe as text: the NTP Pool's four
numbered zones, and nothing else.
"""

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BUILD_SH = REPO_ROOT / "packages" / "core" / "systemd" / "build.sh"
EXPECTED = ["0.pool.ntp.org", "1.pool.ntp.org", "2.pool.ntp.org", "3.pool.ntp.org"]


def _stated_servers():
    text = BUILD_SH.read_text(encoding="utf-8")
    match = re.search(r"-D\s+ntp-servers=(['\"])(.*?)\1", text)
    return match.group(2).split() if match else None


class TestSystemdNamesItsTimeServers(unittest.TestCase):
    def test_the_recipe_states_the_time_servers(self):
        self.assertIsNotNone(
            _stated_servers(),
            "packages/core/systemd/build.sh passes no -D ntp-servers option, so meson's "
            "compiled-in fallback would be the default time source")

    def test_the_stated_servers_are_the_pool_zones_only(self):
        self.assertEqual(_stated_servers(), EXPECTED)

    def test_no_compiled_in_fallback_host_is_named(self):
        self.assertIsNotNone(_stated_servers())
        for server in _stated_servers():
            self.assertNotIn("google", server)


if __name__ == "__main__":
    unittest.main()
