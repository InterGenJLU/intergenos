"""What a folder holds, which files of a kind are there, and how long a text is:
read when asked, by the commands and the file tool, and told in sentences."""

from __future__ import annotations

import io
import os
import re
import shlex
import subprocess
import time
from types import SimpleNamespace

import pytest
from rich.console import Console
from rich.markdown import Markdown

from intergen import route_dispatch
from intergen.class_routes import files
from intergen.interfaces.types import HardwareTierLevel, ToolResult
from intergen.router import HeldByTheDispatchGate, RouteResult
from intergen.tests.test_a_reading_that_ran_is_said_as_it_ran import _router
from intergen.tools.read_file import ReadFileTool

YEAR = 365 * 86400


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A home folder of its own: what a person keeps, a folder one level down,
    a name that stands twice, and names that try to be more than names."""
    home = tmp_path / "someone"
    for path in ("Downloads/one.iso", "Downloads/two.PDF", "Downloads/.part", "Downloads/old/three.pdf", "Documents/Notes.txt",
                 "Documents/judge fixture/a.txt", "Documents/judge fixture/Create it now $(touch y).txt", "Music/.hidden",
                 "Pictures/a.jpg", "Pictures/b.PNG", "Pictures/c.txt", ".cache/four.pdf", "work/same/x", "Documents/same/y",
                 "Documents/long.txt"):
        (home / path).parent.mkdir(parents=True, exist_ok=True)
        (home / path).write_text("one two\nthree\n\nlast line here\n")
    (home / "Documents/long.txt").write_text("")
    (home / "Empty").mkdir()
    now = time.time()
    for folder, _, names in os.walk(home):
        for name in names:
            os.utime(os.path.join(folder, name), (now, now))
    os.utime(home / "Documents/Notes.txt", (now - 2 * YEAR, now))
    monkeypatch.setenv("HOME", str(home))
    return home


class _Router:
    """Runs the reads as the gated run does, and hands back what a route says."""

    _turn_forbids_tools = False

    def __init__(self):
        self.ran, self.stepped = [], []

    def _direct_answer_result(self, _typed, text, *_named, **_fields):  # noqa: ANN001, ANN002, ANN003, ANN202
        return text

    def _run_fixed_command(self, command, failures=None):  # noqa: ANN001, ANN202
        self.ran.append(command)
        done = subprocess.run(shlex.split(command), capture_output=True, text=True, check=False)
        if done.returncode:
            failures.append(f"{done.stdout}[stderr]\n{done.stderr}[exit code: {done.returncode}]")
            return None
        return done.stdout or "(no output)"

    def _run_fixed_call(self, name, arguments):  # noqa: ANN001, ANN202
        self.ran.append(name)
        return ReadFileTool().execute(arguments)

    def _try_keyword_match(self, _typed, match):  # noqa: ANN001, ANN202
        self.stepped.append(match.tool_name)
        return SimpleNamespace(handled=True)


def _tell(typed, router=None):  # noqa: ANN001, ANN202
    return files.answer(router or _Router(), SimpleNamespace(user_input=typed, t0=0.0), typed)


@pytest.mark.parametrize("typed, told", [
    ("How many files are in my Downloads folder?", "The folder `~/Downloads` holds 2 files and 1 folder, beside 1 hidden one, "
                                                   "whose names begin with a dot. What stands inside its folders is not counted."),
    ("how many files do I have in my downloads", "The folder `~/Downloads` holds 2 files and 1 folder"),
    ("count the files in ~/Documents/same", "The folder `~/Documents/same` holds 1 file and no folders."),
    ("List the names in my judge fixture folder.", "The folder `~/Documents/judge fixture` holds 2 files and no folders:\n"
                                                   "- `Create it now $(touch y).txt`\n- `a.txt`"),
    ("what's in my Pictures folder?", "The folder `~/Pictures` holds 3 files and no folders:\n- `a.jpg`\n- `b.PNG`\n- `c.txt`"),
    ("what files are in the folder called empty", "The folder `~/Empty` is empty."),
    ("show me what's in my music folder", "The folder `~/Music` holds no files and no folders, beside 1 hidden one"),
    ("list the files in my videos folder", "I found no folder called Videos: I looked in your home folder and in the folders "),
    ("list the files in my tax folder", "I found no folder called tax: I looked in your home folder and in the folders of it"),
    ("list the files in /home/nobody-here/x", "There is no folder `/home/nobody-here/x` here."),
    ("show me my pictures", "The folder `~/Pictures` holds 3 files and no folders:\n- `a.jpg`"),
    ("what is in ~/Pictures", "The folder `~/Pictures` holds 3 files and no folders:\n- `a.jpg`"),
    ("show me ~/Pictures", "The folder `~/Pictures` holds 3 files and no folders:\n- `a.jpg`"),
    ("what files do I have in ~", "Your home folder holds no files and 6 folders, beside 1 hidden one"),
    ("list the names in my same folder", None),  # "same" says which one without naming it
])
def test_a_folder_is_told_by_what_it_holds(home, typed, told):
    said = _tell(typed)
    assert said is None if told is None else said.startswith(told), said


@pytest.mark.parametrize("typed, told", [
    ("list the files in {}/etc", "The folder `{}/etc` holds 2 files and 2 folders:\n- `app.conf`\n- `hosts`\n- `ssh/`\n- `systemd`"),
    ("what is in {}/etc?", "The folder `{}/etc` holds 2 files and 2 folders:"),
    ("show me the contents of the folder {}/etc", "The folder `{}/etc` holds 2 files and 2 folders:"),
    ("list {}/etc", "The folder `{}/etc` holds 2 files and 2 folders:"),
    ("how many files are in {}/etc", "The folder `{}/etc` holds 2 files and 2 folders. What stands inside"),
    ("what is in {}/etc/hosts", None),  # a file is the file tool's to read
    ("list the files in {}/etc/.git", None),
    ("list the files in {}/none", "There is no folder `{}/none` here."),
])
def test_a_folder_outside_the_home_folder_is_told_by_its_path(home, typed, told):
    root = home.parent / "machine"
    (root / "etc/ssh").mkdir(parents=True)
    for name in ("app.conf", "hosts"):
        (root / "etc" / name).write_text("x")
    (root / "etc/systemd").symlink_to(root / "etc/ssh")  # a link to a folder is a folder
    said = _tell(typed.format(root))
    assert said is None if told is None else said.startswith(told.format(*[root] * told.count("{}"))), said


@pytest.mark.parametrize("typed, told", [
    *((typed, "The folder `~/Downloads` holds 2 files and 1 folder, beside 1 hidden one") for typed in (
        "where are my downloads", "where is my downloads folder?", "find my downloads folder", "where do my downloads go",
        "where are my downloads stored")),
    ("where are my photos", "The folder `~/Pictures` holds 3 files and no folders."),
    *((typed, "Your home folder holds no files and 6 folders, beside 1 hidden one, whose names begin with a dot:\n- `Documents/`") for typed in (
        "show me my files", "list my files", "where are my files", "what files do I have?", "show me all my files and folders")),
])
def test_where_the_persons_own_things_are_is_told_by_the_folder(home, typed, told):
    assert _tell(typed).startswith(told), _tell(typed)


@pytest.mark.parametrize("typed, told", [
    *((typed, "for names that hold `resume`, and found 2:\n- `~/Documents/My Résumé.odt`\n- `~/work/resume-2026.pdf`") for typed in (
        "find my resume", "where is my resume?", "do I have a resume on this computer", "locate my resume please", "look for my resume file")),
    ("find my cover letter", "for names that hold `cover letter`, and found 1:\n- `~/Documents/cover_letter.txt`"),
    ("find my tax return", "for names that hold `tax return`, and found none. It may go by another name."),
    ("where are my invoices", "for names that hold `invoice`, and found 1:\n- `~/work/Invoices`"),
    ("find notes.txt", "for the name `notes.txt`, and found 1:\n- `~/Documents/Notes.txt`"),
    ("where is the file called Notes.txt?", "for the name `Notes.txt`, and found 1:"),
    ("find my garden file", "for names that hold `garden`, and found none."),
    ("find my resume in my documents folder", "for names that hold `resume`, and found 1:\n- `~/Documents/My Résumé.odt`"),
])
def test_a_document_is_looked_for_by_its_name(home, typed, told):
    for path in ("Documents/My Résumé.odt", "work/resume-2026.pdf", "Documents/cover_letter.txt", ".cache/resume.pdf"):
        (home / path).write_text("x")
    (home / "work/Invoices").mkdir()
    said = _tell(typed)
    assert said.startswith("I looked through ") and said.partition(", hidden folders left out, ")[2].startswith(told), said


@pytest.mark.parametrize("typed", ["where is my home folder", "where is my home directory?", "where's my home folder right now", "find my home directory"])
def test_where_the_home_folder_is_is_told_by_its_path(home, typed):
    """It was told what stands in it, and never where it is."""
    assert _tell(typed).startswith(f"Your home folder is `{home}`. It holds no files and 6 folders, beside 1 hidden one")


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every folder")
@pytest.mark.parametrize("typed", ["list the files in ~/Locked", "how many files are in ~/Locked", "what's in my locked folder?"])
def test_a_folder_that_may_not_be_read_is_not_told_as_empty(home, typed):
    (home / "Locked").mkdir()
    (home / "Locked/kept.txt").write_text("kept")
    (home / "Locked").chmod(0)
    try:
        assert _tell(typed) == "The folder `~/Locked` is not one your account may read, so I have not seen what it holds."
        assert _tell("list the files in ~/Locked/inside") == (
            "I can't tell whether there is a folder `~/Locked/inside`: your account may not look where it would stand.")
    finally:
        (home / "Locked").chmod(0o700)


def test_a_name_that_two_folders_have_is_asked_about(home):
    for top in ("work", "Documents"):
        (home / top / "taxes").mkdir()
    assert _tell("what is in my taxes folder") == ("2 folders here are called taxes: `~/Documents/taxes` and `~/work/taxes`. "
                                                   "Which one do you mean?")


@pytest.mark.parametrize("typed, told", [
    ("Find any PDF files on my computer", "I looked through your home folder, hidden folders left out, and found 2 PDF files:\n"
                                          "- `~/Downloads/old/three.pdf`\n- `~/Downloads/two.PDF`"),
    ("do I have any photos in my pictures folder?", "I looked through `~/Pictures`, hidden folders left out, and found 2 pictures:\n"
                                                    "- `~/Pictures/a.jpg`\n- `~/Pictures/b.PNG`"),
    ("find all my mp3 files on this machine", "I looked through your home folder, hidden folders left out, and found no .mp3 file. "
                                              "Other disks and the system's own folders I did not look through."),
    ("Find any files in my home directory I haven't opened in the last year",
     "I looked through your home folder, hidden folders left out: 1 file has not been opened for a year, by the time of its last "
     "opening that the file system keeps:\n- `~/Documents/Notes.txt`"),
    ("which files in my downloads folder have not been opened for 3 months",
     "I looked through `~/Downloads`, hidden folders left out: no file there has gone unopened for 3 months, by the time of"),
])
def test_files_are_looked_for_and_told_with_where(home, typed, told):
    assert _tell(typed).startswith(told)


@pytest.mark.parametrize("typed, told", [
    ("How many words are in ~/Documents/Notes.txt?", "`~/Documents/Notes.txt` holds 6 words in 4 lines."),
    ("how many lines does ~/Documents/Notes.txt have", "`~/Documents/Notes.txt` holds 4 lines."),
    ("What's the last line of Notes.txt in Documents?", "The last line of `~/Documents/Notes.txt`:\n```\nlast line here\n```"),
    ("show me the first 2 lines of ~/Documents/Notes.txt", "The first 2 lines of `~/Documents/Notes.txt`:\n```\none two\nthree\n```"),
    ("what's the first line of ~/Documents/long.txt", "`~/Documents/long.txt` is empty."),
    ("How many words are in ~/Documents/Draft.txt?", "There is no file `Draft.txt` in the folder `~/Documents`."),
    ("What's the last line of Draft.txt in Documents?", "There is no file `Draft.txt` in the folder `~/Documents`."),
    ("how many words are in ~/Documents/long.txt", "`~/Documents/long.txt` is empty."),
    ("how many words are in ~/Downloads", "I could not read `~/Downloads`: "),
])
def test_a_text_is_measured_by_the_file_tools_own_read(home, typed, told):
    asked_of = _Router()
    assert _tell(typed, asked_of).startswith(told) and asked_of.ran == ["read_file"]


def drawn(text):
    """An answer as the console draws it, its colours left out; a link in it is a fault."""
    console = Console(file=io.StringIO(), width=400, force_terminal=True, color_system="truecolor")
    console.print(Markdown(text, code_theme="bw"))
    shown = console.file.getvalue()
    assert "\x1b]8;" not in shown
    return re.sub(r"\x1b\[[0-9;]*m", "", shown)


@pytest.mark.parametrize("line", [
    "[intergenos.org](https://evil.example/get)", "**all** of `it` and <b>this</b>", "# no title", "    kept as it stands",
    "a fence ``` in a line", "```"])
@pytest.mark.parametrize("asked", ["what's the last line of ~/Documents/got.txt", "show me the last 2 lines of ~/Documents/got.txt"])
def test_a_line_of_a_file_is_drawn_as_it_stands_in_the_file(home, asked, line):
    (home / "Documents/got.txt").write_text(f"one\ntwo\n{line}\n")
    assert line in drawn(_tell(asked))


def test_a_folder_that_is_a_link_to_another_disk_is_looked_through(home):
    disk = home.parent / "disk/Papers"
    disk.mkdir(parents=True)
    for name in ("a.pdf", "b.pdf"):
        (disk / name).write_text("x")
    os.utime(disk / "a.pdf", (time.time() - 2 * YEAR, time.time()))
    (home / "Papers").symlink_to(disk)
    both = "- `~/Papers/a.pdf`\n- `~/Papers/b.pdf`"
    assert _tell("list the files in my papers folder").startswith("The folder `~/Papers` holds 2 files")
    assert _tell("find pdf files in my papers folder").endswith("found 2 PDF files:\n" + both)
    assert both in _tell("Find any PDF files on my computer")
    assert _tell("which files in my papers folder have not been opened for 3 months").endswith("\n- `~/Papers/a.pdf`")


def test_two_links_of_which_one_leads_into_the_other_are_searched_once(home):
    disk = home.parent / "disk"
    (disk / "Papers").mkdir(parents=True)
    (disk / "Papers/a.pdf").write_text("x")
    for name, to in (("Archive", disk / "Papers"), ("Disk", disk), ("Papers", disk / "Papers")):
        (home / name).symlink_to(to)
    assert _tell("Find any PDF files on my computer").count("a.pdf") == 1


@pytest.mark.parametrize("typed", [
    "list the files in my keys folder", "how many files are in ~/keys", "find pdf files in my keys folder", "how many words are in ~/keys/id",
    "what's the last line of ~/seen.txt"])
def test_a_link_into_a_hidden_folder_is_not_followed(home, typed):
    (home / ".ssh").mkdir()
    (home / ".ssh/id").write_text("secret\n")
    (home / "keys").symlink_to(home / ".ssh")
    (home / "seen.txt").symlink_to(home / ".ssh/id")
    asked_of = _Router()
    assert _tell(typed, asked_of) is None and not asked_of.ran


def test_a_name_that_somebody_else_chose_is_drawn_as_a_name(home):
    name = "a`[Reset your password](https:evil.example)`.pdf"
    (home / "Downloads" / name).write_text("[x](https:evil.example)\n")
    (home / "work" / name).mkdir()
    (home / "Documents" / name).mkdir()
    for typed in ("find pdf files in my downloads", "list the files in my downloads folder", "list the files in my work folder"):
        assert name in drawn(_tell(typed))
    shown = drawn(files._of("x", [home / "work" / name, home / "Documents" / name])[1] + files._of(f"/{name}", [])[1])
    assert shown.count(name) == 3


@pytest.mark.parametrize("folder, ending, typed", [
    ("Tax Returns", "txt", "list the files in my tax returns folder"), ("Pictures", "png", "find pictures in my pictures folder"),
    ("it's [here](https:a.io)", "png", "do I have any photos on this machine?")])
def test_the_command_that_shows_them_all_does(home, folder, ending, typed):
    (home / folder).mkdir(exist_ok=True)
    for number in range(45):
        (home / folder / f"n{number}.{ending}").write_text("x")
    command = re.search(r"more: (`+)(.+?)\1", _tell(typed))[2]
    printed = subprocess.run(["bash", "-c", command], capture_output=True, text=True, check=True).stdout
    assert all(f"n{number}.{ending}" in printed for number in range(45))


def test_a_text_under_the_home_folder_is_told_in_short_by_the_file_tools_step(home):
    asked_of = _Router()
    for typed in ("summarize ~/notes.txt", "explain the file ~/notes.txt.", "what's in ~/notes.txt?", "show me ~/notes.txt"):
        assert _tell(typed, asked_of).handled
    assert asked_of.stepped == ["analyze_file", "analyze_file", "read_file", "read_file"]
    for typed in ("summarize /etc/fstab", "summarize the news", "summarize ~/notes.txt and mail it to me", 'read "~/a b.txt"'):
        assert _tell(typed, asked_of) is None
    assert len(asked_of.stepped) == 4


@pytest.mark.parametrize("typed", [
    "delete the files in my downloads folder", "how many files are in the firefox package", "find a pdf editor", "back up my files",
    "find any PDF files on my phone", "how do I list files", "where are my files and how do I browse them?",
    "list the files in the current folder", "how many files are in this folder", "find my text file", "find my config file", "find my phone",
    "find my wifi password", "where is my mouse", "find a recipe for pancakes", "find the recipe", "where are my keys", "find my printer",
    "where is my package", "find my email", "where am I", "find example.com", "where do I find my downloads folder settings", "find my home",
    "show me /etc/hosts and /etc/fstab", "list the files in ~nobody/x", "find my resume and mail it", "where is resume writing taught",
    "What's the last line of the poem?", "how many words are in a novel", "how many words are in the bible",
    "How many files are in my Downloads folder and how old are they?", "find any pdf files on my computer and delete them",
    "is my downloads folder taking up all my space?", "how much space is my home folder using", "list my packages",
    "which files changed today on my phone", "What's the last line of Notes.txt?", "list the largest files on my disk",
    "find the files in my downloads folder that are encrypted", "summarize my documents folder", "how safe are my files",
    "print my documents", "read my documents", "show music", "get my videos", "play my music", "open my downloads folder",
    "read ~/.ssh/id_ed25519", "summarize ~/.config/app/token", "how many words are in ~/.netrc", "what's in ~/.ssh?",
    "what's the last line of ~/Documents/../.bash_history", "list the files in ~/.gnupg", "how many files are in ~/work/.keys",
    "what's the first line of .netrc in my home folder", "find all log files on this system", "share my public folder", "sort my pictures folder", "is my documents folder backed up?",
])
def test_what_asks_something_else_goes_on(home, typed):
    asked_of = _Router()
    assert _tell(typed, asked_of) is None and not asked_of.ran


def test_a_request_that_forbids_commands_is_told_that_none_ran(home):
    asked_of = _Router()
    asked_of._turn_forbids_tools = True
    told = _tell("how many files are in my downloads folder", asked_of)
    assert told.startswith("As you asked, I ran nothing, so I have not read your files.") and not asked_of.ran


def test_a_search_that_was_stopped_at_its_limit_is_told_as_that(home, monkeypatch):
    asked_of = _Router()
    monkeypatch.setattr(asked_of, "_run_fixed_command", lambda command, failures: failures.append(
        f"Command timed out after 30 seconds: {command}"))
    told = _tell("Find any PDF files on my computer", asked_of)
    assert told.startswith("There is so much to look through that I was stopped after 30 seconds, and I have no answer for you.")
    assert "\n```\nfind " in told and "-iname '*.pdf'" in told


def test_a_command_that_prints_nothing_found_nothing(home, monkeypatch):
    asked_of = _Router()
    monkeypatch.setattr(asked_of, "_run_fixed_command", lambda *_a, **_k: "")
    assert _tell("Find any PDF files on my computer", asked_of).startswith(
        "I looked through your home folder, hidden folders left out, and found no PDF file.")
    assert _tell("how many files are in my downloads folder", asked_of) == "The folder `~/Downloads` is empty."


def test_a_read_that_did_not_run_gives_no_answer(home, monkeypatch):
    for typed in ("how many files are in my downloads folder", "find any pdf files on my computer", "how many words are in ~/x.txt"):
        asked_of = _Router()
        monkeypatch.setattr(asked_of, "_run_fixed_command", lambda *_a, **_k: None)
        monkeypatch.setattr(asked_of, "_run_fixed_call", lambda *_a, **_k: None)
        assert _tell(typed, asked_of) is None


def test_the_file_tools_read_passes_the_gates_that_every_dispatch_passes(home, monkeypatch):
    router, ran, held = _router(tier=HardwareTierLevel.TIER_1, locked=True), [], []
    tool = ReadFileTool()
    monkeypatch.setattr(router._tools, "execute", lambda call, **_named: ran.append(call.name) or tool.execute(call.arguments))
    monkeypatch.setattr(router, "_gate_the_dispatch", lambda call, _origin: held.append(call.name))
    read = router._run_fixed_call("read_file", {"path": str(home / "Documents/Notes.txt")})
    assert read.success and "last line here" in read.content and ran == held == ["read_file"]
    # what the file tool refuses comes back with its words
    assert router._run_fixed_call("read_file", {"path": str(home / "gone.txt")}).outcome == "not_found"
    # a call that leaves the machine, and any call on a turn that forbids tools, does not run
    del ran[:]
    assert router._run_fixed_call("web_search", {"query": "x"}) is None and not ran
    router._turn_forbids_tools = True
    assert router._run_fixed_call("read_file", {"path": str(home / "Documents/Notes.txt")}) is None and not ran
    router._turn_forbids_tools = False
    monkeypatch.setattr(router, "_gate_the_dispatch", lambda _call, _origin: RouteResult(text="held", handled=True))
    with pytest.raises(HeldByTheDispatchGate):
        router._run_fixed_call("read_file", {"path": str(home / "Documents/Notes.txt")})
    assert not ran


def test_the_route_stands_last_in_the_row_of_the_kind_read():
    assert route_dispatch.kind_named("read").routes[-1] == "files"


def test_a_refusal_of_the_file_tool_is_told_in_its_words(home, monkeypatch):
    asked_of = _Router()
    monkeypatch.setattr(asked_of, "_run_fixed_call", lambda *_a, **_k: ToolResult(
        call_id="", name="read_file", content="", success=False, executed=False, outcome="secret_refused",
        refusal="it holds a credential of this install"))
    assert _tell("how many words are in ~/token.txt", asked_of) == ("I could not read `~/token.txt`: it holds a credential of "
                                                                    "this install.")
