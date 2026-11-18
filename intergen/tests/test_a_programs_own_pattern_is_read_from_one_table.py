# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The pattern note reads a program's own pattern from one table.

semantic.unexpanded_pattern_words names the words a shell would have expanded
into file names and a run without a shell hands on as typed. A word the
program itself matches by is not one of them: the argument of the program's
own pattern option, in the separate and the joined form the program reads
("find . -name *.txt", "grep --include=*.py" and "--include *.py", "ls -I*.o"
and "ls -I *.o"), and an operand the program takes as its pattern (grep's
PATTERNS, pgrep's, locate's, cpio's in copy-in mode, and those of systemctl,
networkctl and systemd-analyze after a verb that takes one). Each is read
from ONE table, semantic.OWN_PATTERNS, so the four surfaces that read the one
reader (the card on the bus and on the panel, the reply on the bus and on the
panel) withhold it alike. A URL, and an address's bracket, are no pattern.

Every other word keeps the note: an operand a shell would have expanded, of a
program in the table (an option's own argument that is no pattern, a path,
an operand outside the verbs or the mode named) or outside it.

The router, registry and matcher are real; every tool's execute is a recorder
and the model a stand-in (the harness of
test_a_pattern_operand_is_told_it_is_not_expanded.py); no child process starts.
"""
import unittest
from unittest import mock

from intergen import semantic
from intergen.tests.test_a_pattern_operand_is_told_it_is_not_expanded import (
    NOTE, _bus, _call, _panel)

# (command, the words still told): a program's own pattern is withheld.
OWN = (
    # find's pattern primaries take the next word; find has no joined form.
    ("find . -name *.txt", ()),
    ("find . -iname *.JPG -o -ipath */cache/*", ()),
    ("find . -wholename ./a/* -o -iwholename ./B/*", ()),
    ("find . -lname *lib* -o -ilname *LIB*", ()),
    ("find . -regex .*[.]py -o -iregex .*[.]PY", ()),
    ("/usr/bin/find . -name *.txt", ()),
    ("find *.d -name x", ("*.d",)),
    ("find . -newer *.txt", ("*.txt",)),
    # A long option's argument, joined and separate.
    ("grep -r --include=*.py TODO .", ()),
    ("grep -r --include *.py TODO .", ()),
    ("grep -r --exclude=*.min.js --exclude-dir=node_* x .", ()),
    ("egrep -r --exclude *.log x .", ()),
    ("xzgrep --include=*.xz x a.xz", ()),
    ("pcre2grep -r --include-dir=src* x .", ()),
    ("rsync -a --exclude *.tmp --include=*.txt src/ dst/", ()),
    ("tar -czf out.tgz --exclude=*.o --xattrs-include *.user src", ()),
    ("du -sh --exclude=*.iso .", ()),
    ("ls --ignore=*.o --hide *.d", ()),
    ("dir --hide=*.bak", ()),
    ("vdir -I *.tmp", ()),
    # A short option's argument, separate, joined and at a cluster's end.
    ("ls -I *.o", ()),
    ("ls -I*.o", ()),
    ("ls -lI *.o", ()),
    ("ls -lI*.o", ()),
    ("ls -w 80 -I *.o", ()),
    ("ls *.txt", ("*.txt",)),
    ("ls -I x *.txt", ("*.txt",)),
    ("ls -- -I*.o", ("-I*.o",)),
    # grep's PATTERNS: the first operand, unless -e or -f names the patterns.
    ("grep a*b notes.txt", ()),
    ("grep -rn TODO* .", ()),
    ("grep -A 2 a*b notes.txt", ()),
    ("grep --max-count 2 a*b notes.txt", ()),
    ("grep -e a*b -e c?d notes.txt", ()),
    ("grep --regexp=a*b notes.txt", ()),
    ("grep -ea*b notes.txt", ()),
    ("grep -- -x* notes.txt", ()),
    ("grep foo *.txt", ("*.txt",)),
    ("grep -e foo *.txt", ("*.txt",)),
    ("grep -f pats.txt *.log", ("*.log",)),
    ("fgrep -i a*b *.c", ("*.c",)),
    # pgrep's pattern, and pkill's and pidwait's (one manual), after a signal.
    ("pgrep -f python3*", ()),
    ("pgrep -u root sshd*", ()),
    ("pkill -HUP nginx*", ()),
    ("pkill -TSTP fire*", ()),
    ("pidwait -x app*", ()),
    # locate's patterns; an option's own argument is no pattern.
    ("locate *.conf", ()),
    ("locate -d /var/lib/x.db -i *.CONF", ()),
    ("locate -d /tmp/*.db x", ("/tmp/*.db",)),
    # cpio's patterns in copy-in mode only.
    ("cpio -idv *.txt", ()),
    ("cpio --extract -t *.txt", ()),
    ("cpio -pd /mnt/b*", ("/mnt/b*",)),
    # systemctl's, networkctl's and systemd-analyze's after a verb taking one.
    ("systemctl status ssh*", ()),
    ("systemctl stop app@*.service", ()),
    ("systemctl --type=service list-units *ssh*", ()),
    ("systemctl -t service list-units ssh*", ()),
    ("systemctl restart 'a b' web*", ()),
    ("systemctl enable *.service", ("*.service",)),
    ("systemctl --root /mnt/* status x", ("/mnt/*",)),
    ("systemctl --root /mnt status ssh*", ()),
    ("networkctl status en*", ()),
    ("networkctl list wl*", ()),
    ("networkctl lldp en*", ()),
    ("networkctl up en*", ("en*",)),
    ("systemd-analyze dump *.socket", ()),
    ("systemd-analyze dot *.target", ()),
    ("systemd-analyze dot --from-pattern=*.target --to-pattern *.service", ()),
    ("systemd-analyze verify *.service", ("*.service",)),
    # journalctl's patterns are its options' own.
    ("journalctl -u ssh*", ()),
    ("journalctl --unit=app@*", ()),
    ("journalctl --user-unit app*", ()),
    ("journalctl -g fail*", ()),
    ("journalctl --grep=err[0-9]", ()),
    ("journalctl -i /var/log/journal/*/system.journal", ()),
    ("journalctl --file=*.journal", ()),
    ("journalctl --directory /var/log/journal/* -u x", ("/var/log/journal/*",)),
    # A URL, and an address's bracket, are no pattern.
    ("curl https://example.com/a?b=1", ()),
    ("wget http://[::1]:8080/", ()),
    ("xdg-open https://example.com/s?q=a*b", ()),
    ("scp notes.txt [::1]:/tmp/", ()),
    ("rsync -a src/ user@[fe80::1%eth0]:/backup/", ()),
    ("ls [ab]*.txt", ("[ab]*.txt",)),
    ("echo a?b", ("a?b",)),
    # A program outside the table keeps the note.
    ("cat *.log", ("*.log",)),
    ("rm -i *.txt", ("*.txt",)),
    ("tar -czf x.tgz *.txt", ("*.txt",)),
)

HELD = "find . -name *.txt -delete"
TOLD = "rm -i *.txt"


class AProgramsOwnPatternIsReadFromOneTable(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("intergen.wiki_retrieval.WikiRetrieval", lambda *a, **k: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_reader_withholds_each_programs_own_pattern_and_tells_the_rest(self):
        for command, words in OWN:
            with self.subTest(command=command):
                self.assertEqual(semantic.unexpanded_pattern_words(command), words)

    def test_every_row_of_the_table_names_a_program_and_where_its_pattern_is(self):
        self.assertTrue(semantic.OWN_PATTERNS)
        for row in semantic.OWN_PATTERNS:
            with self.subTest(programs=row.programs):
                self.assertTrue(row.programs)
                self.assertTrue(row.options or row.operands)

    def test_the_bus_card_and_reply_withhold_the_programs_own_pattern(self):
        runs, told, cards = _bus(f"run {HELD}", locked=False)
        reasons = [reason for name, _a, reason in cards if name == "run_command"]
        self.assertEqual(runs, [HELD])
        self.assertEqual(len(reasons), 1)
        self.assertNotIn("not expanded", reasons[0])
        self.assertNotIn("not expanded", told)

    def test_the_panel_card_and_reply_withhold_the_programs_own_pattern(self):
        runs, told, cards, source = _panel(f"what is the output of {HELD}", _call(HELD))
        reasons = [reason for name, _a, reason in cards if name == "run_command"]
        self.assertEqual(source, "llm_tools")
        self.assertEqual(runs, [HELD])
        self.assertEqual(len(reasons), 1)
        self.assertNotIn("not expanded", reasons[0])
        self.assertNotIn("not expanded", told)

    def test_every_surface_still_tells_a_pattern_a_shell_would_have_expanded(self):
        runs, told, cards = _bus(f"run {TOLD}", locked=False)
        reasons = [reason for name, _a, reason in cards if name == "run_command"]
        self.assertEqual(runs, [TOLD])
        self.assertTrue(reasons and reasons[0].endswith(NOTE.format(w="*.txt")), reasons)
        self.assertIn(NOTE.format(w="*.txt"), told)
        runs, told, cards, _source = _panel(f"what is the output of {TOLD}", _call(TOLD))
        reasons = [reason for name, _a, reason in cards if name == "run_command"]
        self.assertEqual(runs, [TOLD])
        self.assertTrue(reasons and reasons[0].endswith(NOTE.format(w="*.txt")), reasons)
        self.assertIn(NOTE.format(w="*.txt"), told)


if __name__ == "__main__":
    unittest.main()
