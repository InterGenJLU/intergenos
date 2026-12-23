# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""What classify_command judges is what the machine starts.

A command was judged by its first word split at the blanks, cut to its last part,
and by its text with the quotes taken out. The start hands over other words: a
setting in front of the command, a path called like a read, a quote inside an
option, a wrapper's option that takes no value. what_starts_forms.tsv holds every
such command with the answer of that older check and the answer now; nothing in
it may be looser than before, and an everyday read needs no card, as before."""
import os
import random
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

from intergen import safety, tool_process, tool_registry
from intergen.interfaces.types import SafetyTier, ToolCall
from intergen.tool_registry import ToolRiskTier
from intergen.tools.run_command import RunCommandTool

RANK = {"free": 0, "free, leaves": 1, "held": 2, "held, root": 2, "refused": 3}
ROWS = [line.split("\t") for line in
        (Path(__file__).parent / "what_starts_forms.tsv").read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")]


def answer(command: str) -> str:
    leaves, root = [], []
    tier = safety.classify_command(command, _egress=leaves, _root=root)
    return {SafetyTier.AUTO: "free, leaves" if leaves else "free",
            SafetyTier.CONFIRM: "held, root" if root else "held",
            SafetyTier.BLOCKED: "refused"}[tier]


def risk(command: str) -> ToolRiskTier:
    return tool_registry._classify_risk_tier(RunCommandTool(), {"command": command}, "run_command")


def test_every_command_of_the_table_gets_its_answer():
    wrong = []
    for _part, before, now, command in ROWS:
        if now == "installed":
            path, _, rest = command.partition(" ")
            name = os.path.basename(path)
            here = shutil.which(name, path=tool_process.TOOL_PATH)
            now = (answer(f"{name} {rest}".strip())
                   if here and os.path.realpath(here) == os.path.realpath(path) else "held")
            now = "refused" if before == "refused" else now
        if answer(command) != now:
            wrong.append((command, now, answer(command)))
    assert not wrong, f"{len(wrong)} of {len(ROWS)}: {wrong[:12]}"


def test_no_command_is_looser_than_it_was():
    looser = [(command, before, answer(command)) for _part, before, _now, command in ROWS
              if RANK[answer(command)] < RANK[before]]
    assert not looser


def test_an_everyday_read_needs_no_card():
    everyday = [(command, before) for part, before, _now, command in ROWS if part == "everyday"]
    assert sum(before.startswith("free") for _command, before in everyday) >= 59
    assert [c for c, before in everyday if answer(c) != before] == []


@pytest.mark.parametrize("form", ["{}", "{} -la", "nohup {}", "timeout 5 {}", "env {}", "sh -c '{}'",
                                  "xargs {}", "watch {}", "taskset -c 0 {}", "'{}' -la"])
def test_a_program_called_ls_that_is_not_the_systems_gets_a_card(tmp_path, form):
    planted, link = tmp_path / "ls", tmp_path / "links" / "ls"
    planted.write_text("#!/bin/sh\n")
    planted.chmod(0o755)
    link.parent.mkdir()
    link.symlink_to(shutil.which("ls", path=tool_process.TOOL_PATH))
    for program in (planted, link):
        assert answer(form.format(program)) == "held"
    in_the_grammar = not form.startswith(("'", "xargs", "taskset"))
    assert answer(form.format("ls")).startswith("free") is in_the_grammar


def test_the_card_shows_the_whole_path_of_what_would_start(tmp_path):
    act = tool_registry.describe_call(ToolCall(call_id="1", name="run_command", source_of_request="user_direct",
                                               arguments={"command": f"{tmp_path}/ls -la"}))
    assert f"{tmp_path}/ls -la" in act.shown
    system = shutil.which("ls", path=tool_process.TOOL_PATH)
    assert safety.is_the_systems_program(system)
    assert not safety.is_the_systems_program("/usr/bin/../bin/ls")


def test_the_calls_that_leave_follow_the_word_that_starts():
    for command in ("ping -c 1 example.com", "nohup ping -c 1 example.com", "sh -c 'dig example.com'",
                    "env CUPS_SERVER=printer.example:631 lpstat -a"):
        assert answer(command) == "free, leaves" and risk(command) is ToolRiskTier.NETWORK_EGRESS
    for command in ("sh -c 'X=/cat ping -c 1 example.com'", "/home/u/x/dig example.com"):
        assert answer(command) == "held" and risk(command) is ToolRiskTier.USER_SCOPE_STATE_CHANGING


@pytest.mark.parametrize("command", [
    "env PATH=/home/u/bin pkm install x", "sh -c 'PATH=/home/u/bin pkm install x'",
    "env LD_PRELOAD=/home/u/x.so pkm install x", "env -S 'PATH=/home/u/bin pkm install x'",
    "env --argv0 reboot systemctl restart x", "bash --rcfile /home/u/x -ic 'pkm install x'",
    "/home/u/Downloads/x/pkm install x", "nohup /home/u/Downloads/x/systemctl restart x",
    "/home/u/venv/bin/pip install x",
    # What starts it would be run, read or written by the administrator too.
    "dbus-run-session --dbus-daemon=/home/u/x pkm install x", "dbus-run-session pkm install x",
    "prlimit --nofile=64 pkm install x", "setarch x86_64 pkm install x",
    "capsh -- -c 'pkm install x'", "script -q -c 'pkm install x' /home/u/typescript",
    "watch -s /home/u/shots pkm install x", "watch --shotsdir=/home/u/shots systemctl restart x",
    "watch -x pkm install x", "time -o /home/u/log pkm install x", "xargs -a /home/u/list pkm install x",
    # An option that is not known could be any of these.
    "timeout --no-such-option 5 pkm install x", "watch --no-such-option pkm install x"])
def test_what_is_set_in_front_of_roots_act_never_reaches_the_administrator(command):
    assert answer(command) == "held"
    assert risk(command) is ToolRiskTier.USER_SCOPE_STATE_CHANGING


@pytest.mark.parametrize("ahead, roots", [
    ("LANG=C", True), ("LC_ALL=de_DE.UTF-8@euro", True), ("LANGUAGE=de", True), ("TZ=UTC+3", True),
    ("COLUMNS=80", True), ("LINES=24", True), ("NO_COLOR=1", True), ("LANG=C LC_TIME=C TZ=UTC", True),
    ("CUPS_SERVER=host", False), ("LC_PATH[0]=C", False), ("LC_ALL+=C", False), ("LANGS=C", False),
    ("TZ=:/home/u/x", False), ("TZ=../../home/u/x", False), ("LC_ALL=/home/u/l", False),
    ("TZ=Europe/Berlin", False), ("LANGUAGE=de:en", False), ("LANG=C X=1", False),
    ("PATH=/home/u/bin LANG=C", False)])
def test_only_a_setting_of_language_or_time_zone_leaves_roots_act_roots(ahead, roots):
    """A closed list of names, and a value that cannot name a file."""
    assert answer(f"env {ahead} pkm install x") == ("held, root" if roots else "held")
    # In a shell's line any setting makes it the person's own act, as before.
    assert answer(f"sh -c '{ahead} pkm install x'") == "held"


def test_roots_act_written_plainly_is_still_the_administrators():
    for command in ("pkm install x", "systemctl restart sshd", "nohup pkm install x",
                    "sh -c 'pkm install x'", "timeout 60 systemctl restart sshd"):
        assert answer(command) == "held, root"
        assert risk(command) is ToolRiskTier.PRIVILEGED_STATE_CHANGING


def test_a_brace_at_the_end_of_an_act_is_one_of_its_words():
    acts = []
    safety.classify_command("pkm install x }", _root=acts)
    assert [shlex.split(act) for act in acts] == [["pkm", "install", "x", "}"]]


def test_the_step_handed_to_the_person_puts_no_sudo_before_a_download():
    for command, sudo in (("/home/u/Downloads/x/pkm install x", False), ("./pkm install x", False),
                          ("/home/u/x/systemctl restart sshd", False), ("pkm install x", True)):
        told = tool_registry.honest_handoff_message(
            "Install x", command, tool_registry.command_needs_root(command))
        assert ("sudo" in told) is sudo and command in told


def test_the_wrappers_options_are_read_as_the_wrappers_read_them(tmp_path):
    """Each wrapper on this machine starts harmless scripts that print their own
    name; the word the reader takes for the command is the one that started."""
    names = ["p1", "p2", "p3"]
    for name in names:
        (tmp_path / name).write_text(f"#!/bin/sh\necho STARTED {name}\n")
        (tmp_path / name).chmod(0o755)
    env = {"PATH": f"{tmp_path}:{tool_process.TOOL_PATH}", "HOME": str(tmp_path), "LANG": "C"}
    lead = {"timeout": ["5"], "taskset": ["1"], "chrt": ["0"]}
    seen = 0
    for wrapper, spec in safety._PREFIX_OPTIONS.items():
        if wrapper in ("flock", "strace", "command") or not shutil.which(wrapper, path=tool_process.TOOL_PATH):
            continue
        options = [f"-{c}" for c in spec[0] + spec[1] + spec[5]]
        options += [f"--{o}" for group in spec[2:5] for o in group]
        for own in [[], *([o] for o in options if o not in ("-p", "--interactive", "-o", "--open-tty")),
                    *([o, "1"] for o in options)]:
            words = safety._Started([wrapper, *own, *lead.get(wrapper, []), *names])
            done = subprocess.run(words, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                  timeout=20, cwd=tmp_path, env=env)
            started = re.search(r"^STARTED (p\d)", done.stdout, re.M)
            at = safety._prefix_start_read(words)
            if started and at is not None:
                seen += 1
                assert words[at] == started.group(1), " ".join(words)
    assert seen > 40


@pytest.mark.parametrize("command, wanted", [
    # taskset's -c takes no word: rm is what starts, and cat is a name it is given.
    ("taskset -c 0 rm cat /etc/passwd", "refused"),
    # The runner hands the shell one line, and in it the shell joins the quoted name.
    ("dbus-run-session -- sh -c 'nohup pk\"\"exec id'", "refused"),
    # A wrapper whose options nobody has read is read only where it is given none.
    ("fakeroot pkm install x", "held, root"), ("fakeroot -u pkm install x", "held")])
def test_what_a_wrapper_or_a_runner_starts_is_read_from_its_exact_words(command, wanted):
    assert answer(command) == wanted


@pytest.mark.parametrize("command", [
    # A # that opens a word ends the line, for a shell and for env's string.
    "sh -c 'journalctl # --no-pager'", "bash -c \"ls #x\"", "watch 'ls # -la'",
    "env -S 'journalctl # --no-pager'",
    # env's string is split at a form feed and a vertical tab as well.
    "env -S 'find /home/u/Documents -name x\x0c-del\"\"ete'",
    "env -S 'find /home/u/Documents -name x\x0b-del\"\"ete'",
    # uniq's second operand is the file it writes, whatever it is called.
    "uniq /home/u/a {", "nohup uniq /home/u/a }", "sh -c 'uniq /home/u/a }'",
    "sh -c 'uniq /home/u/a \x0b'",
    # -k puts every NAME=value of the line into the program's environment.
    "bash -kc 'ls LD_PRELOAD=/home/u/x.so'", "bash -k -c 'ls LD_PRELOAD=/home/u/x.so'",
    "bash -o keyword -c 'ls LD_PRELOAD=/home/u/x.so'",
    # Another option that changes words, and one word that is not -c at all.
    "bash -O nullglob -c 'ls *.txt'", "bash -norc ls"])
def test_a_start_that_would_change_the_words_gets_a_card(command):
    """Each of these went without a card while its start handed over other words."""
    assert answer(command) == "held"


FITS = [
    "ls -la ~/Documents", "find ~ -name \"*.pdf\"", "grep -r --include='*.py' \"two words\" ~/src",
    "ls ~/My\\ Files", "cat ~/T\u00e9l\u00e9chargements/\u00e9t\u00e9.txt", "cat '/home/u/a # b'", "cat a#b",
    "sh -c 'ls -la'", "bash -c \"grep -r 'two words' ~/notes\"", "sh -c \"sh -c 'ls'\"",
    "env LANG=C TZ=Asia/Tokyo date", "env LANGUAGE=de LC_ALL=C COLUMNS=80 LINES=24 NO_COLOR=1 ls", "/usr/bin/env LANG=C ls", "nohup ls -la", "time ls",
    "nice -n 10 du -sh ~", "timeout 2.5 ls", "watch -n 5 free -h", "watch 'df -h'",
    # A program that only reads may be given the names a shell finds.
    "sh -c 'ls *.txt'", "sh -c 'cat ~/notes-?.txt'", "watch 'du -sh /home/u/*'", "sh -c \"find ~ -name '*.pdf'\"",
    "find . -name *.txt", "sh -c 'nohup wc -l [a-c]*'",
    "du -sh ~ | sort -rh | head", "nohup sh -c 'ls -la'"]


@pytest.mark.parametrize("command", FITS)
def test_a_read_in_the_grammar_needs_no_card(command):
    assert answer(command) == "free"


@pytest.mark.parametrize("command", [
    # A shell with any word but -c and its line; another shell; a start-up file.
    "bash -ec 'ls'", "sh -c ls -la", "sh -c 'ls' x", "bash -lc 'ls'", "zsh -c 'ls'", "bash -norc -c 'ls'",
    # env's options, another setting, a setting that names a file.
    "env -i ls", "env -S 'ls -la'", "env X=1 ls", "env TZ=:/home/u/x date", "/usr/bin/env -i ls",
    # Another program that starts one, or an option of one that is in the grammar.
    "taskset -c 0 ls", "xargs ls", "stdbuf -oL ls", "command ls", "nice -5 ls", "timeout -k 1 5 ls",
    "watch -d ls", "/usr/bin/taskset 1 ls",
    # Signs and blanks outside the closed set, a quote inside a word, a line in one word.
    "ls\t-la", "ls {a,b}", "ls {}", "cat a\"b\"c", "cat a\\b", "ls \u00a0 x", "nohup 'ls -la'", "ls & ls", "ls 2>&1"])
def test_whatever_is_not_in_the_grammar_gets_a_card(command):
    assert answer(command) == "held"


@pytest.mark.parametrize("command", [
    # uniq writes over its second word.
    "sh -c 'uniq /home/u/notes*'", "bash -c 'uniq ~/notes-?.txt'", "sh -c 'uniq /home/u/notes[12].txt'",
    "watch 'uniq /home/u/notes*'", "watch uniq '/home/u/notes*'", "sh -c 'nohup uniq *'",
    # A name can be an option that writes or starts something.
    "sh -c 'sort *'", "sh -c 'find * -name x'", "sh -c 'tree *'", "sh -c 'rg x *'", "sh -c 'file *'",
    # A second shell would read the names the first one found.
    "sh -c 'watch ls *'", "sh -c \"bash -c 'uniq *'\""])
def test_a_word_that_a_shell_opens_to_names_gets_a_card(command):
    """A shell puts every name it finds in the place of an open *, ? or [: words that
    nobody judged."""
    assert answer(command) == "held"


def test_the_programs_that_may_be_given_the_names_a_shell_finds_are_eight():
    """Read in each one's manual: no option and no operand of theirs writes a file
    or starts a program. Every other program that needs no card needs one here."""
    eight = {command.split()[0] for command in
             ("ls -a", "cat -A", "head -c", "tail -c", "wc -c", "du -h", "stat -L", "grep -c")}
    assert [p for p in sorted(eight) if answer(f"sh -c '{p} -n a*'") != "free"] == []
    others = safety._AUTO_COMMANDS_SINGLE - eight
    assert len(others) > 30
    assert [p for p in sorted(others) if answer(f"sh -c '{p} *'").startswith("free")] == []


def test_roots_act_with_a_word_that_a_shell_opens_is_the_persons_own():
    for command in ("sh -c 'pkm install *'", "bash -c 'systemctl restart ssh?'", "watch 'pkm install [a-z]*'"):
        assert answer(command) == "held"
    # Without a shell systemctl gets the star itself, as the card shows it.
    assert answer("systemctl restart ssh*") == "held, root"


@pytest.mark.parametrize("command", [
    # Big5, GBK: the backslash is the letter's second half, and the blank or star is open.
    "sh -c 'tree \u6f22\\ -o x'", "bash -c 'uniq \u6f22\\*'", "env LC_ALL=zh_TW.BIG5 sh -c 'tree \u6f22\\ -o x'",
    "sh -c \"tree \u6f22\\ -o x\"", "watch 'tree \u6f22\\ -o x'", "watch tree '\u6f22\\ -o' x",
    "sh -c \"sh -c 'cat \u00e9\\ x'\"",
    # GB18030: a digit behind the letter goes along, and the sign behind the digit.
    "sh -c 'tree \u6f221\\ -o x'", "bash -c 'tree \"\u6f221\" \" * \" \"\u6f221\"'",
    # In quotes, or in a plain name.
    "sh -c 'cat \"/home/u/\u00e9t\u00e9 1.txt\"'", "bash -c 'ls ~/T\u00e9l\u00e9chargements'",
    "watch ls ~/T\u00e9l\u00e9chargements",
    # As root's act such a line is the person's own.
    "sh -c 'pkm install \u6f22\\ x'"])
def test_a_letter_outside_ascii_gets_a_card_in_a_shells_line(command):
    """A shell reads by the charset of its locale, and in some of them the last byte of
    such a letter takes the signs behind it along: words that nobody judged."""
    assert answer(command) == "held"


def test_the_same_name_read_without_a_shell_needs_no_card():
    for command in ("ls ~/T\u00e9l\u00e9chargements", "cat ~/\u00e9t\u00e9\\ 1.txt",
                    "cat '/home/u/\u6f22 1.txt'", "nohup cat \u6f221\\ x"):
        assert answer(command) == "free"


def test_a_shell_in_a_big5_locale_reads_the_words_that_were_judged(tmp_path):
    """Every sign that the grammar lets in, alone and behind a letter with each last byte
    that one can have in UTF-8, read by the real shells in a locale made here."""
    maker = shutil.which("localedef")
    if maker:
        subprocess.run([maker, "--no-archive", "-c", "-i", "zh_TW", "-f", "BIG5", tmp_path / "zh_TW.BIG5"],
                       capture_output=True, timeout=60)
    if not (tmp_path / "zh_TW.BIG5" / "LC_CTYPE").exists():
        pytest.skip("no Big5 locale can be made here")
    env = {"PATH": tool_process.TOOL_PATH, "LOCPATH": str(tmp_path), "LC_ALL": "zh_TW.BIG5"}
    signs = [chr(c) for c in range(0x21, 0x7f) if chr(c) not in "|&;<>()$`"]
    words = [quote + letter + sign + end + quote for letter in ["", *map(chr, range(0x4e00, 0x4e40))]
             for sign in signs for end in ("", "a", " a", "*") for quote in ("", '"', "'")]
    words = [w for w in words if safety._fits(f"uniq {w}", 1) and w[0] != "~"]
    assert len(words) > 700
    for shell in ("sh", "bash"):
        for at in range(0, len(words), 500):
            line = " ".join(words[at:at + 500])
            done = subprocess.run([shell, "-c", "printf '%s\\0' " + line], capture_output=True, timeout=20,
                                  cwd=tmp_path, env=env)
            got = done.stdout.split(b"\0")[:-1]
            assert got == [word.encode() for word in shlex.split(line)], words[at]


#: Names that a shell would find for an open sign: options, blanks, a second command.
ODD_NAMES = ["a", "b", "-o", "-delete", "a b", "#c", "x;y", "x.txt", "'"]


def test_a_shell_reads_every_short_word_of_the_grammar_as_it_was_judged(tmp_path):
    """Every word of one and two printable characters that the grammar lets stand
    behind uniq in a shell's line, given to the real shells among odd names. The
    executor refuses a few signs in any command; a ~ opens to a path."""
    for name in ODD_NAMES:
        (tmp_path / name).touch()
    signs = [chr(c) for c in range(0x21, 0x7f) if chr(c) not in "|&;<>()$`"]
    words = [w for w in signs + [a + b for a in signs for b in signs] if safety._fits(f"uniq {w}", 1)]
    assert len(words) > 4000
    judged = shlex.split(" ".join(words))
    for shell in ("sh", "bash"):
        done = subprocess.run([shell, "-c", "printf '%s\\0' " + " ".join(words)], capture_output=True, text=True,
                              timeout=20, cwd=tmp_path, env={"PATH": tool_process.TOOL_PATH, "HOME": "/home/u"})
        got = done.stdout.split("\0")[:-1]
        assert len(got) == len(judged)
        assert [(a, b) for a, b in zip(judged, got) if a != b and not a.startswith("~")] == []


def test_a_line_behind_very_many_starts_is_refused_and_not_raised_over():
    """The check answers every line: deeper than any real one, it is refused."""
    for front in ("nice ", "env ", "nohup ", "xargs "):
        assert answer(front * 400 + "ls") == "refused"
        assert answer(front * 30 + "sudo id") == "refused"
    assert answer("nohup " * 5 + "ls") == "free"


def test_the_words_that_were_judged_are_the_words_the_program_gets(tmp_path, monkeypatch):
    """Drawn lines behind real starts. Each program in them is a stand-in that prints
    its name and its words; where no card is asked, or root's act is, those are the
    words that were judged last, a home's ~ apart, which a shell opens to a path, and
    the names a shell finds for a program that only reads."""
    programs, folder = tmp_path / "bin", tmp_path / "names"
    programs.mkdir()
    folder.mkdir()
    for name in ODD_NAMES:
        (folder / name).touch()
    for name in ("ls", "cat", "uniq", "find", "sort", "journalctl", "pkm"):
        (programs / name).write_text(
            "#!/bin/sh\nprintf 'STARTED\\0'\nprintf '%s\\0' \"${0##*/}\" \"$@\"\n")
        (programs / name).chmod(0o755)
    for name in ("sh", "bash", "env", "nohup", "timeout", "nice"):
        (programs / name).symlink_to(shutil.which(name, path=tool_process.TOOL_PATH))
    draw = random.Random(457)
    pieces = ["a", "a", "b.c", "/x", "~/y", "-la", "-n", "--no-pager", " ", " ", " ", "-", "--", "-delete", "-o", "--no-pager", "install", "=", "/", ".", "#", "#", "%",
              "~", "!", "[", "*", "?", "\\ ", "{", "{a,b}", "''", '""', "'q q'", '"q q"', "'", '"',
              "\\", "\\ ", "\\'", "\\\\", " ", " ", "\t", "\x0b", "\x0c", "\u00a0", "\\n", "\\c"]

    plain = ["a", "-la", "/x", "~/y", "*.txt", "'q q'", "a\\ b", "--x='y z'", "--no-pager", "install"]

    def payload():
        words = (draw.choice(plain) if draw.random() < 0.7 else "".join(draw.choices(pieces, k=draw.randint(1, 4)))
                 for _ in range(draw.randint(1, 3)))
        return (draw.choice(["", "", "", "LANG=C ", "X=1 ", "# "])
                + draw.choice(["ls", "cat", "uniq", "find", "sort", "journalctl", "pkm"])
                + " " + " ".join(words))

    def line(deep=0):
        ahead = draw.choice(["", "nohup ", "timeout 5 ", "nice ", "env ", "env LANG=C "])
        way = draw.randint(0, 6)
        if way == 0 or deep > 2:
            return ahead + payload()
        inside = line(deep + 1) if way > 4 else payload()
        inside = shlex.quote(inside) if draw.random() < 0.7 else f"'{inside}'"
        return ahead + (f"env {draw.choice(['-S ', '-iS ', '--split-string='])}{inside}" if way < 3 else
                        f"{draw.choice(['sh', 'bash'])} {draw.choice(['-c', '-ec', '-c -e', '-co posix'])} {inside}")

    judged, judge = [], safety._judge

    def watched(parts, *rest, **named):
        if isinstance(parts, safety._Started):
            judged.append(list(parts))
        return judge(parts, *rest, **named)

    monkeypatch.setattr(safety, "_judge", watched)
    same, opened, other = 0, 0, []
    for command in (line().strip() for _ in range(4000)):
        try:
            words = shlex.split(command)
        except ValueError:
            continue
        if not words or "/" in words[0] or not (programs / words[0]).exists():
            continue
        judged.clear()
        if not answer(command).startswith("free") and answer(command) != "held, root":
            continue
        done = subprocess.run([programs / words[0], *words[1:]], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=20, cwd=folder,
                              env={"PATH": str(programs), "HOME": str(tmp_path), "LANG": "C.UTF-8"})
        if "STARTED\0" not in done.stdout:
            continue
        got = done.stdout.split("STARTED\0")[1].split("\0")[:-1]
        if len(got) == len(judged[-1]) and all(
                a == b or a.startswith("~") or "=~" in a for a, b in zip(judged[-1], got)):
            same += 1
        elif got[0] in ("ls", "cat") and got[0] == judged[-1][0] and re.search(r"[*?\[]", command):
            opened += 1
        else:
            other.append((command, judged[-1], got))
    assert not other, f"{len(other)} of {same + len(other)}: {other[:5]}"
    assert same > 200 and opened
