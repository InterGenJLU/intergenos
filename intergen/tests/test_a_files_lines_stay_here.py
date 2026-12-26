"""A command that is free to run sends nothing of a person's file off the machine.

`dig -f FILE` asks a name server one question for every line of the file. It was
free to run, so the lines left with no card. `pip list --outdated` sends the name
of every installed Python package to the package index. Both are held for a yes
now, and the card says what leaves. The same commands without the option run as
they did.
"""

from __future__ import annotations

import unittest

from intergen import safety
from intergen.safety import SafetyTier, classify_command

FILE = "/home/ada/notes.txt"
READS_A_FILE = (
    f"dig -f {FILE}", f"dig -f{FILE}", f"dig -4f {FILE}", f"dig -rf{FILE}", f"dig @192.0.2.1 -f {FILE}",
    f"dig +short -f {FILE}", f"dig -p 5353 -f {FILE}", f"/usr/bin/dig -f {FILE}", f"'dig' '-f' {FILE}",
    "dig -f -", f"dig -k {FILE} example.com", f"dig -k{FILE} example.com",
    f"dig +tls-certfile={FILE} example.com", f"dig +tls-keyfile={FILE} example.com",
    f"dig +tls-ca={FILE} example.com", f"dig +tls-cert={FILE} example.com", f"dig +TLS-CA={FILE} example.com",
)
AROUND = ("{}", "timeout 5 {}", "env {}", "nohup {}", "nice {}", "time {}", "watch {}")
STRINGS = ('bash -c "{}"', 'sh -c "{}"')
ASKS_THE_INDEX = ("pip list --outdated", "pip list -o", "pip list --uptodate", "pip list -u", "pip list --outd",
                  "pip list --user --outdated", "timeout 60 pip list --outdated")
AS_BEFORE = (
    "dig example.com", "dig @192.0.2.1 example.com", "dig -x 192.0.2.1", "dig +short example.com",
    "dig -t MX example.com", "dig example.com MX", "dig -4 example.com", "dig -6 example.com",
    "dig -p 5353 example.com", "dig +trace example.com", "dig +tls example.com",
    "dig +tls-hostname=dns.example.com example.com", "dig -q example.com", "dig -b 192.0.2.7 example.com",
    "dig -u example.com", "dig -r example.com", "dig -v", "dig -h", "dig +noall +answer example.com",
    "host example.com", "nslookup example.com", "ping -c 1 example.com", "traceroute example.com",
    "pip list", "pip list --format json", "pip list --user", "pip list -l", "pip show requests", "pip freeze",
)


class AFilesLinesStayHere(unittest.TestCase):

    def test_a_command_that_sends_a_files_lines_asks_first(self):
        for command in READS_A_FILE:
            for form in AROUND + (STRINGS if "'" not in command else ()):
                with self.subTest(command=form.format(command)):
                    self.assertIs(classify_command(form.format(command)), SafetyTier.CONFIRM)

    def test_a_command_that_asks_the_package_index_asks_first(self):
        for command in ASKS_THE_INDEX:
            with self.subTest(command=command):
                self.assertIs(classify_command(command), SafetyTier.CONFIRM)

    def test_the_same_commands_without_the_option_run_as_before(self):
        for command in AS_BEFORE:
            for form in AROUND + STRINGS:
                with self.subTest(command=form.format(command)):
                    self.assertIs(classify_command(form.format(command)), SafetyTier.AUTO)

    def test_the_card_says_what_leaves(self):
        line = f"Every line of {FILE} is sent to a name server as a question."
        for form in AROUND + STRINGS:
            with self.subTest(form=form):
                self.assertEqual(safety.what_a_command_sends(form.format(f"dig -f {FILE}")), line)
        self.assertIn(FILE, safety.what_a_command_sends(f"dig -k {FILE} example.com"))
        # dig reads ONE batch file, by its own reading of the line: the last -f, but not one
        # that another option takes as its value, and not one behind a % sign (each shown at
        # the installed dig 9.20.19, on the loopback). The card names every file behind a -f,
        # so it never names a harmless file while another one leaves.
        both = f"Every line of /etc/hosts or {FILE} is sent to a name server as a question."
        for command in (f"dig -f /etc/hosts -f {FILE}", f"dig -f /etc/hosts % -f {FILE}",
                        f"dig -f /etc/hosts -q -f {FILE}", f"dig -f /etc/hosts -t -f {FILE}",
                        f"dig -f /etc/hosts -c -f {FILE}", f"dig -f /etc/hosts -x -f {FILE}",
                        f"dig -f/etc/hosts % -f{FILE}", f"timeout 5 dig -f /etc/hosts % -f {FILE}",
                        f"sh -c 'dig -f /etc/hosts -q -f {FILE}'", f"env -S 'dig -f /etc/hosts % -f {FILE}'"):
            with self.subTest(command=command):
                self.assertEqual(safety.what_a_command_sends(command), both)
        self.assertEqual(safety.what_a_command_sends(f"dig -f {FILE} % -f /etc/hosts"),
                         f"Every line of {FILE} or /etc/hosts is sent to a name server as a question.")
        self.assertEqual(safety.what_a_command_sends(f"dig -f {FILE} -f {FILE}"), line)
        for command in (f"env -S 'dig -f' {FILE}",
                        f"env --split-string='dig -f {FILE}'", f"xargs dig -f {FILE}",
                        f"script -qc 'dig -f {FILE}' /dev/null"):
            with self.subTest(command=command):
                self.assertEqual(safety.what_a_command_sends(command), line)
        for command in (f"dig -k /etc/key -f {FILE}", f"dig +tls-ca=/etc/key -f {FILE}",
                        f"dig -f {FILE} -k /etc/key"):
            with self.subTest(command=command):
                self.assertEqual(safety.what_a_command_sends(command),
                                 line + " It reads /etc/key for its connection to a name server.")
        for command in ("pip list --o", "pip list --out", "pip list --up", "pip3 list -lo"):
            with self.subTest(command=command):
                self.assertIs(classify_command(command), SafetyTier.CONFIRM)
                self.assertIn("the package index", safety.what_a_command_sends(command))
        for option in ("--index https://192.0.2.1/simple", "--index-url=https://192.0.2.1/simple",
                       "--extra-index https://192.0.2.1/simple", "-i https://192.0.2.1/simple"):
            with self.subTest(option=option):
                self.assertEqual(safety.what_a_command_sends("pip list -o " + option),
                                 "The names of the installed Python packages are sent to "
                                 "https://192.0.2.1/simple.")
        self.assertIn("package index", safety.what_a_command_sends("pip list --outdated"))
        for command in AS_BEFORE + ("dig -f", "df -h", "echo dig -f", "grep dig notes.txt",
                                     f"rm dig -f {FILE}", "pip install -U requests"):
            with self.subTest(command=command):
                self.assertEqual(safety.what_a_command_sends(command), "")

    def test_the_card_of_the_real_registry_carries_it(self):
        from intergen.interfaces.types import ToolCall
        from intergen.tool_registry import describe_call
        def card(command):
            return describe_call(ToolCall(name="run_command", arguments={"command": command}, call_id="t",
                                          source_of_request="test")).what
        self.assertIn("is sent to a name server", card(f"dig -f {FILE}"))
        self.assertNotIn("sent", card("dig example.com"))


if __name__ == "__main__":
    unittest.main()
