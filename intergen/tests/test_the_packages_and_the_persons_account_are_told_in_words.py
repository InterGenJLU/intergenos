"""The packages of this machine and the person's own account: read when asked,
and told in plain sentences by the routes of the kind read."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from intergen import package_questions, route_dispatch, router
from intergen.class_routes import account, packages
from intergen.request_asked import asks_after_the_own_sudo
from intergen.tool_process import ACCOUNT_DATABASE_FACT


def _row(name, description, version="1.0", tier="extra", **fields):  # noqa: ANN001, ANN003, ANN202
    return {"name": name, "version": version, "release": 2, "tier": tier, "description": description, **fields}


HERE = (_row("acpica", "ACPI Component Architecture utilities"),
        _row("Mako", "Python template library", tier="desktop"),
        _row("firefox", "Mozilla Firefox ESR web browser -- telemetry-OFF posture via its library policies", "140.9",
             application=True, install_date="2026-10-27T10:27:23+00:00"),
        _row("gimp", "GNU Image Manipulation Program — advanced image editor", application=True),
        _row("transmission", "Fast, easy, free BitTorrent client (daemon, CLI utils, GTK4 GUI)", application=True),
        _row("libdht", "BitTorrent Mainline DHT client library (jech/dht)"),
        _row("mupdf", "Lightweight PDF and XPS viewer", tier="desktop"),
        _row("rhythmbox", "Music player", application=True))
OFFERED = (*({**row, "application": None} for row in HERE), _row("handbrake", "Video transcoder with a GTK front-end"),
           _row("libtheora", "Reference implementation of the Theora video codec"),
           _row("steam", "The vendor's game client"))


class _Record:
    """pkm's record, constructed; ``unread`` is the part that cannot be read,
    ``by_check`` the files that pkm's check compares, and those it does not."""

    def __init__(self, unread="", by_check=(39, 0, 0)):  # noqa: ANN001
        self._unread, self._by_check = unread, by_check

    def _all(self, rows, part):  # noqa: ANN001, ANN202
        if self._unread == part:
            raise package_questions.RecordUnreadable("it could not be read")
        return list(rows)

    def all_installed(self):  # noqa: ANN201
        return self._all(HERE, "installed")

    def all_offered(self):  # noqa: ANN201
        return self._all(OFFERED, "index")

    def installed(self, name):  # noqa: ANN001, ANN201
        return next((row for row in self.all_installed() if row["name"] == name), None)

    def index_entry(self, name):  # noqa: ANN001, ANN201
        return next((row for row in self.all_offered() if row["name"] == name), None)

    def compared_files(self, _name):  # noqa: ANN001, ANN201
        return self._by_check


class _Router:
    """Hands back what a route has the direct answer give, and runs nothing."""

    _summarize_own_account = staticmethod(router.ConversationRouter._summarize_own_account)

    def __init__(self, said=None, failed="", forbids=False, unread="", by_check=(39, 0, 0)):  # noqa: ANN001
        self._said, self._failed, self._turn_forbids_tools, self.ran = said, failed, forbids, []
        self._pkm_record = _Record(unread, by_check)

    def _direct_answer_result(self, _typed, text, *_named, **_fields):  # noqa: ANN001, ANN002, ANN003, ANN202
        return text

    def _run_fixed_command(self, command, failures=None):  # noqa: ANN001, ANN202
        self.ran.append(command)
        if self._failed:
            failures.append(self._failed)
        return self._said


def _tell(route, typed, **fields):  # noqa: ANN001, ANN003, ANN202
    return route.answer(_Router(**fields), SimpleNamespace(user_input=typed, t0=0.0), typed)


# ------------------------------------------------------------------ the packages

@pytest.mark.parametrize("typed", [
    "what packages do I have installed?", "list my installed packages", "list my installed packages with a short sample",
    "how many packages are installed? show a few examples", "how many packages do I have", "show me all installed packages",
    "what software do I have installed?", "which apps are installed on this machine",
])
def test_the_installed_packages_are_counted_with_some_and_the_way_to_all(typed):
    assert _tell(packages, typed) == (
        "8 packages are installed on this machine, among them firefox, gimp, rhythmbox, transmission, acpica and mupdf. "
        "To see them all, each with its version and what it is, run `pkm list` in a terminal.")


@pytest.mark.parametrize("typed, told", [
    ("tell me about the gimp package", "gimp 1.0-2 is installed on this machine. It is described as: GNU Image Manipulation "
                                       "Program — advanced image editor. `pkm info gimp` shows the rest"),
    ("tell me about the steam package", "steam 1.0-2 is available from the package index this machine last synced, and it "
                                        "is not installed here."),
    ("tell me about the vlc package", "pkm has no installed package named 'vlc' on record, and the package index this "
                                      "machine last synced lists no package of that name."),
    ("can you tell me if gimp is installed?", "gimp 1.0-2 is installed on this machine."),
    ("do I already have steam?", "steam 1.0-2 is available from the package index"),
    ("is firefox still installed on this machine?", "firefox 140.9-2 is installed on this machine."),
])
def test_a_package_is_told_by_its_record(typed, told):
    assert _tell(packages, typed).startswith(told)


@pytest.mark.parametrize("typed", [
    "what version of firefox do I have?", "which version of firefox is installed", "what is the version of firefox", "firefox version",
    "what version is firefox", "what's my firefox version?", "check the version of firefox", "show me the firefox version",
    "which version of firefox do i have", "what version of firefox am i using", "which firefox version do i have",
    "which firefox version is installed", "What version of the firefox app is this?", "tell me the version of firefox on this machine",
])
def test_the_version_of_a_program_is_told_in_every_everyday_wording(typed):
    assert _tell(packages, typed) == (
        "firefox 140.9-2 is installed on this machine. `pkm info firefox` shows the rest of its record.")


@pytest.mark.parametrize("typed, told", [
    ("what version of java do i have", "pkm has no installed package named 'java' on record, and the package index this machine last "
     "synced lists no package of that name. If it is here all the same, it tells its version itself, most programs with "
     "`java --version` in a terminal."),
    ("which version of java is installed?", "pkm has no installed package named 'java' on record"),
    ("what version of steam do i have", "steam 1.0-2 is available from the package index this machine last synced, and it is not installed"),
])
def test_a_program_that_is_not_here_is_never_told_a_version(typed, told):
    """The words "what version" alone read the system's own release: "what version of java do i have" was told that of InterGenOS."""
    assert _tell(packages, typed).startswith(told)
    unsynced = _tell(packages, typed, unread="index")
    assert "InterGenOS" not in unsynced and "--version` in a terminal" in unsynced


@pytest.fixture
def more_here(monkeypatch):
    """Programs that people call by another name than their package's, and two that a package fetches from their maker."""
    monkeypatch.setitem(globals(), "HERE", (
        *HERE, _row("gnome-shell", "GNOME desktop shell", "49.4"), _row("openssh", "Secure Shell client and server", "10.2p1"),
        _row("nodejs", "JavaScript runtime", "22.22.0"), _row("rust", "Rust toolchain", "1.95.0"),
        _row("python", "The Python interpreter", "3.14.3"), _row("file", "Tells what a file holds", "5.46"),
        _row("chrome", "Helper to download and install Google Chrome", payload_version="159.0.8154.107-1"),
        _row("vscode", "Helper to download and install Microsoft Visual Studio Code", payload_version="1.151.1-1797643246")))


@pytest.mark.parametrize("typed, called, name, release", [
    ("what version of gnome do i have", "gnome", "gnome-shell", "49.4-2"), ("gnome version", "gnome", "gnome-shell", "49.4-2"),
    ("what gnome version is this", "gnome", "gnome-shell", "49.4-2"), ("which version of gnome does this have", "gnome", "gnome-shell", "49.4-2"),
    ("what is my python3 version", "python3", "python", "3.14.3-2"), ("show me the ssh version", "ssh", "openssh", "10.2p1-2"),
    ("what version of GNOME does InterGenOS ship with?", "gnome", "gnome-shell", "49.4-2"),
    ("what version of ssh is installed", "ssh", "openssh", "10.2p1-2"), ("which version of node do i have", "node", "nodejs", "22.22.0-2"),
    ("what version of cargo do i have", "cargo", "rust", "1.95.0-2"),
])
def test_a_program_is_known_by_what_people_call_it(more_here, typed, called, name, release):
    """GNOME was told as a package nobody has, on its own desktop."""
    assert _tell(packages, typed) == (f"The package for {called} here is {name}. {name} {release} is installed on this machine. "
                                      f"`pkm info {name}` shows the rest of its record.")


@pytest.mark.parametrize("typed, name, build", [
    ("what version of chrome do i have", "chrome", "159.0.8154.107-1"), ("what version of google chrome do i have?", "chrome", "159.0.8154.107-1"),
    ("google chrome version", "chrome", "159.0.8154.107-1"), ("which version of VS Code is installed", "vscode", "1.151.1-1797643246"),
    ("what version is visual studio code", "vscode", "1.151.1-1797643246"),
])
def test_a_vendors_program_is_told_by_its_own_version(more_here, typed, name, build):
    """Chrome was told as version 1.0-8: the release of the package that fetches it."""
    assert _tell(packages, typed) == (f"{name} {build} is installed on this machine, as pkm recorded when it fetched it from its maker. "
                                      f"`pkm info {name}` shows the rest of its record.")


@pytest.mark.parametrize("typed", [
    "give me a python version", "now a python version", "do a python version", "now the python version", "then the python version",
    "write the python version", "write a python version of it", "make a python version", "what version is this file",
])
def test_a_version_to_be_written_and_a_file_are_no_question_of_what_is_installed(more_here, typed):
    assert _tell(packages, typed) is None


@pytest.mark.parametrize("typed", [
    "what version of the bios do i have", "what version of bluetooth do i have", "what version of windows am i running",
    "which version of the firmware is installed", "what version of the driver do i have", "what version of vulkan do i have",
    "what version of opengl do i have", "which version of usb do i have",
])
def test_what_is_no_program_is_not_told_to_ask_it_for_its_version(typed):
    """The BIOS was told as "most of them with `bios --version` in a terminal"."""
    assert _tell(packages, typed) is None and _tell(packages, typed, unread="index") is None


def test_the_command_that_installs_a_package_ends_where_it_ends():
    """"sudo pkm install steam It is described as" ran on into the next sentence."""
    for typed in ("tell me about the steam package", "what version of steam do i have"):
        told = _tell(packages, typed)
        assert "it is not installed here. `sudo pkm install steam` installs it. " in told and "installs it with" not in told


@pytest.mark.parametrize("typed", [
    "what version is this", "what version of InterGenOS do i have", "what version of linux am i running", "which kernel version is this",
    "what is the version of the operating system", "java version", "what is the latest version of java", "what version should i use",
    "which version of firefox is safe", "which version of firefox is best", "what version of firefox should i install",
    "what's new in the latest firefox version", "is there a newer version", "what version of firefox does ubuntu have",
    "downgrade firefox to an older version", "install version 3 of firefox", "which version",
    "what version of gnome does ubuntu have", "what version of gnome does fedora ship with",
])
def test_a_version_that_pkms_record_does_not_hold_is_left_to_others(typed):
    assert _tell(packages, typed) is None


def test_what_the_records_own_reader_takes_is_left_to_it(monkeypatch):
    """That reader stands in the ladder and says the same of the record: a
    wording it learns to read is no longer this route's."""
    typed = "can you tell me if gimp is installed?"
    assert package_questions.asked(typed) is None and _tell(packages, typed)
    assert package_questions.asked("check whether gimp is installed") and _tell(packages, "check whether gimp is installed") is None
    monkeypatch.setattr(package_questions, "asked", lambda text: ("installed", "gimp") if text == typed else None)
    assert _tell(packages, typed) is None


@pytest.mark.parametrize("typed", [
    "Can you verify the integrity of the installed firefox package?", "verify firefox", "are the files of firefox intact?",
    "has the firefox package been tampered with?", "check the integrity of the firefox app",
])
def test_the_files_of_a_package_are_checked_by_pkm_and_told_as_it_found_them(typed):
    asked_of = _Router(said="✓ firefox: ok (39 files verified)\n")
    turn = SimpleNamespace(user_input=typed, t0=0.0)
    assert packages.answer(asked_of, turn, typed) == (
        "pkm found nothing wrong with firefox 140.9-2: it compared what its 39 files hold with what it recorded when they were "
        "installed, and none is missing or changed. Permissions and owners are not compared.")
    assert asked_of.ran == ["pkm verify firefox"]
    faulty = _tell(packages, typed, failed="missing (1):\n    /usr/bin/firefox\n[exit code: 1]")
    assert faulty == ("pkm checked the files of firefox 140.9-2 and not all is in order: missing (1): /usr/bin/firefox "
                      "`sudo pkm reinstall firefox` installs it anew.")
    unread = _tell(packages, typed, failed="could not be checked — not readable by this user (1):\n /usr/x\n[exit code: 3]")
    assert unread == ("pkm found no fault in the files of firefox 140.9-2 that it could check, and could not check all of "
                      "them. `sudo pkm verify firefox` checks those that only root may read. Permissions and owners are not "
                      "compared.")
    assert _tell(packages, typed) is None  # nothing came back: nothing is said


SETTINGS = (" Its 8 configuration files under /etc were not compared: pkm sees that they are there, not whether they were "
            "changed. `pkm files firefox` names them.")


@pytest.mark.parametrize("by_check, left_out", [
    ((170, 8, 0), SETTINGS),
    ((170, 1, 0), " Its configuration file under /etc was not compared: pkm sees that it is there, not whether it was "
                  "changed. `pkm files firefox` names it."),
    ((170, 0, 1), " 1 more was not compared: a link, or a file that this machine writes anew by itself."),
    ((170, 8, 35), SETTINGS + " 35 more were not compared either: links, or files that this machine writes anew by itself."),
])
def test_only_what_pkm_compared_is_told_as_unchanged(by_check, left_out):
    """pkm looks whether a package's configuration files are there, and never
    whether they were changed: no answer may pass that for a check of them."""
    typed = "has the firefox package been tampered with?"
    told = _tell(packages, typed, said="✓ firefox: ok (178 files verified)\n", by_check=by_check)
    assert told == ("pkm compared 170 files of firefox 140.9-2 with what it recorded when they were installed, and none of "
                    "them is missing or changed. Permissions and owners are not compared." + left_out)
    assert "intact" not in told
    for code, fault in ((1, "modified (1):\n    /usr/bin/firefox"), (3, "could not be checked — not readable by this user (1):")):
        assert _tell(packages, typed, failed=f"{fault}\n[exit code: {code}]", by_check=by_check).endswith(left_out)


@pytest.mark.parametrize("failed, why", [
    ("Command timed out after 30 seconds: pkm verify firefox", "it was stopped after 30 seconds"),
    ("[told to end at its limit of 30 seconds, and waited for until it had]", "it was stopped after 30 seconds"),
    ("[stderr]\n✗ error: pkm's database could not be opened\n[exit code: 1]", "✗ error: pkm's database could not be opened"),
    ("[stderr]\nTraceback (most recent call last):\nOSError: [Errno 5] Input/output error\n[exit code: 1]",
     "Traceback (most recent call last): OSError: [Errno 5] Input/output error"),
    ("Package 'firefox' is not installed\n[exit code: 4]", "Package 'firefox' is not installed"),
    ("[ended by signal KILL]", "ended by signal KILL"),
])
def test_a_check_that_did_not_finish_is_never_told_as_damage(failed, why):
    assert _tell(packages, "verify firefox", failed=failed) == (
        f"The check of the files of firefox 140.9-2 did not finish: {why}. `pkm verify firefox` in a terminal runs it to its "
        "end.")


def test_a_package_that_another_took_the_place_of_is_told_as_not_compared():
    said = "firefox 140.9 was superseded by firefox-esr on 2026-12-01. Run 'pkm verify firefox-esr' to verify the active state."
    assert _tell(packages, "verify firefox", said=said) == f"Nothing was compared: {said}"


def test_the_files_counted_as_compared_are_those_whose_change_pkm_sees(tmp_path):
    """On a root of its own, with a database that pkm wrote: each file is
    changed in turn, and the count is of those that pkm then names."""
    from pkm.database import GENERATED_VERIFY_EXEMPT, PackageDB
    files = {"usr/bin/thing", "usr/lib/libthing.so.1", "usr/share/thing/words", "usr/share/thing/made", "etc/thing.conf",
             "etc/thing.d/10-own.conf", *GENERATED_VERIFY_EXEMPT}
    for path in files:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(path)
    (tmp_path / "usr/lib/libthing.so").symlink_to("nowhere-yet")
    db = PackageDB(db_path=tmp_path / "pkm.db", root=tmp_path)
    here = db.add_installed("thing", "1.0", release=1)
    db.add_files(here, [*sorted(files), "usr/lib/libthing.so", "usr/share/doc/gone"])
    db.mark_files_generated(here, ["usr/share/thing/made"])
    (tmp_path / "usr/lib/libthing.so").unlink()
    (tmp_path / "usr/lib/libthing.so").symlink_to("libthing.so.1")

    class _Here(package_questions.PackageRecord):
        def _database(self):  # noqa: ANN202
            return PackageDB(db_path=tmp_path / "pkm.db", root=tmp_path, read_only=True)

    seen, unseen = set(), set()
    for path in sorted(files):
        (tmp_path / path).write_text("changed")
        (seen if path in db.verify_package("thing")["modified"] else unseen).add(path)
        (tmp_path / path).write_text(path)
    db.close()
    settings = {path for path in unseen if path.startswith("etc/")}
    assert _Here().compared_files("thing") == (len(seen), len(settings), len(unseen - settings) + 1)
    assert (len(seen), settings) == (3, {"etc/thing.conf", "etc/thing.d/10-own.conf"})


def test_nothing_is_checked_of_a_package_that_is_not_here():
    asked_of, typed = _Router(said="ok (1 files verified)"), "Can you verify the integrity of the installed VLC package?"
    told = packages.answer(asked_of, SimpleNamespace(user_input=typed, t0=0.0), typed)
    assert told.startswith("Nothing was checked: pkm has no installed package named 'vlc'") and not asked_of.ran


@pytest.mark.parametrize("typed, told", [
    ("search for an image editor", "One package fits “image editor”, by its name and description:\n- gimp 1.0-2, "
                                   "installed: GNU Image Manipulation Program — advanced image editor"),
    ("is there a torrent client available to install?", "One package fits “torrent client”, by its name and description:\n"
                                                        "- transmission 1.0-2, installed: Fast, easy, free "
                                                        "BitTorrent client (daemon, CLI utils, GTK4 GUI)"),
    ("look for a package that plays music", "One package fits “package that plays music”, by its name and description:\n"
                                            "- rhythmbox 1.0-2, installed: Music player"),
    ("search for a video editor I could install", "pkm offers no package here that is described as “video editor”. These "
                                                  "have to do with video:\n- handbrake 1.0-2, not installed: Video "
                                                  "transcoder with a GTK front-end\n`sudo pkm install NAME` installs one."),
    ("search for a pdf editor", "pkm offers no package here that is described as “pdf editor”. These have to do with pdf:\n"
                                "- mupdf 1.0-2, installed: Lightweight PDF and XPS viewer"),
    ("what spreadsheet program can I install?", "pkm offers no package here that is described as “spreadsheet program”."),
    # by another name of the same thing, and by the word itself: "chess" stands in "searches", "ide" in "video"
    ("look for an app to edit photos", "One package fits “app to edit photos”, by its name and description:\n- gimp 1.0-2, "
                                       "installed: GNU Image Manipulation Program — advanced image editor"),
    ("is there a pdf reader I can install?", "One package fits “pdf reader”, by its name and description:\n- mupdf 1.0-2, "
                                             "installed: Lightweight PDF and XPS viewer"),
    ("is there a chess game I can install?", "pkm offers no package here that is described as “chess game”."),
    ("search for an ide", "pkm offers no package here that is described as “ide”."),
])
def test_a_wish_is_answered_by_the_packages_that_fit_it_or_come_near(typed, told):
    assert _tell(packages, typed) == told


@pytest.mark.parametrize("typed", [
    "what packages can be updated?", "which packages depend on openssl", "how many packages did I install last week",
    "list the python packages I have", "tell me about python", "verify my backup", "search for my tax documents",
    "search for flights to Rome", "find a good restaurant near me", "find a pdf editor and install it",
    "check if docker is installed and if not, install it", "Is there a way to search for available software from the terminal?",
    "is the printer already installed", "how do I list my installed packages", "what programs are using my memory",
    "tell me about the package I sent yesterday", "is gimp installed?", "find a file about my package",
    "is spyware still installed on this machine?", "is the malware package still installed", "tell me about the space program",
])
def test_what_asks_nothing_of_the_packages_goes_on(typed):
    assert _tell(packages, typed) is None


def test_a_record_that_cannot_be_read_gives_no_answer_of_its_own():
    assert _tell(packages, "list my installed packages", unread="installed") is None
    assert _tell(packages, "search for a pdf editor", unread="index") is None


# --------------------------------------------------------------------- the account

ID = "uid=1000(someone) gid=1000(someone) groups=1000(someone),11(audio){}\n" + ACCOUNT_DATABASE_FACT
ADMIN, PLAIN = ID.format(",97(wheel)"), ID.format("")


@pytest.mark.parametrize("typed, record, told", [
    ("does my user have sudo on this machine?", ADMIN, "Your account can use sudo: the account database lists you in the "),
    ("does my user have sudo on this machine?", PLAIN, "By its groups your account cannot use sudo: the account database does not list "),
    ("am I allowed to run commands as root?", ADMIN, "Your account can use sudo: the account database lists you in the wh"),
    ("do I need sudo for this, and can I use it?", ADMIN, "Your account can use sudo: the account database lists you in "
                                                          "the wheel group, which sudo lets run commands as root on "
                                                          "InterGenOS. What you need it"),
    ("do I need root for this?", PLAIN, "By its groups your account cannot use sudo: the account database does not list you in the wheel "
                                        "group, which is the group sudo lets run commands as root on InterGenOS. What you"),
    ("can I sudo without typing a password?", ADMIN, "Whether sudo asks you for your password I have not read:"),
    ("does sudo ask me for my password?", ADMIN, None),
    ("am I in the required group?", ADMIN, "Which group do you mean by “required”? The account database lists you in 3 "
                                           "groups: someone, your main group, and audio and wheel."),
    ("am I in the audio group?", ADMIN, None), ("can I use sudo?", ADMIN, None), ("what groups am I in?", ADMIN, None),
    ("does my user have sudo on this machine?", None, None),
])
def test_the_account_is_told_from_the_account_database(typed, record, told):
    said = _tell(account, typed, said=record)
    assert said is None if told is None else said.startswith(told)


def test_no_password_is_never_told_as_needless():
    said = _tell(account, "can I sudo without typing a password?", said=ADMIN)
    assert "which only root can read" in said and "As InterGenOS ships them, sudo asks for it." in said
    # -k: without it a password given minutes ago is still held, and nothing is asked for
    assert "`sudo -k -n true`" in said
    assert said.endswith("Your account can use sudo: the account database lists you in the wheel group, which sudo lets "
                         "run commands as root on InterGenOS.")


def test_only_a_question_after_the_persons_own_right_is_read_as_one():
    for typed in ("does my user have sudo on this machine?", "can I sudo without typing a password?", "do I have sudo rights",
                  "do I need sudo for this, and can I use it?", "is my account allowed to use sudo here?",
                  "do I need root for this?"):
        assert asks_after_the_own_sudo(typed), typed
    for typed in ("can you use sudo?", "do you have root access on this system", "do I need sudo to install packages?",
                  "how do I use sudo?", "why can't I use sudo?", "should I use sudo for this", "run this as root",
                  "give my user sudo rights", "can I give you sudo", "is root allowed to use sudo", "can I trust you with sudo",
                  "does my user have access", "do I have sudo on that server and can I reboot it",
                  "can I run this without sudo", "am I running as root?", "am I running this as root?",
                  "have I been running commands as root?", "is something running with sudo on my account?",
                  "am I using sudo right now", "can I do this without using sudo", "can root access my files",
                  "is my user in the sudoers file", "am I in the sudoers",
                  "can root access my account", "is my sudo safe"):
        assert not asks_after_the_own_sudo(typed), typed


def test_a_request_that_forbids_commands_is_told_that_none_ran():
    for route, typed in ((packages, "list my installed packages, without running any commands"),
                         (packages, "verify the firefox package, no commands"),
                         (account, "does my user have sudo on this machine?")):
        asked_of = _Router(said=ADMIN, forbids=True)
        told = route.answer(asked_of, SimpleNamespace(user_input=typed, t0=0.0), typed)
        assert told.startswith("As you asked, I ran nothing, so I have not read ") and not asked_of.ran, typed


def test_the_two_routes_stand_in_the_row_of_the_kind_read():
    routes = route_dispatch.kind_named("read").routes
    assert routes.index("packages") + 1 == routes.index("account")


# ------------------------------------------- what was done last, and the kernel

def _history(*rows):  # noqa: ANN002, ANN202
    """pkm's history, the newest first: (hours ago, what, which, its version)."""
    from datetime import datetime, timedelta, timezone
    noon = datetime.now().astimezone().replace(hour=12, minute=0, second=0, microsecond=0)
    return [{"timestamp": (noon - timedelta(hours=ago)).astimezone(timezone.utc).isoformat(), "operation": what, "package_name": name,
             "old_version": "", "new_version": version, "success": good} for ago, what, name, version, good in rows]


def _tell_of(typed, history, kernel=("6.18.51", 11), offered=11):  # noqa: ANN001, ANN202
    from intergen.class_routes import packages
    row = {"name": "linux-kernel", "version": kernel[0], "release": kernel[1]}
    record = SimpleNamespace(history=lambda _name: history, installed=lambda name: row if name == "linux-kernel" else None,
                             index_entry=lambda name: {**row, "release": offered} if name == "linux-kernel" else None)
    router = SimpleNamespace(_pkm_record=record, _turn_forbids_tools=False, _direct_answer_result=lambda _typed, told, *_n, **_f: told)
    return packages.answer(router, SimpleNamespace(user_input=typed, t0=0.0), typed)


DONE = _history((0, "upgrade", "mesa", "25.3.5", 1), (0, "install", "mesa", "25.3.5", 1), (1, "install", "broken", "1", 0),
                (24, "install", "vscode", "1.0", 1), (25, "install", "nodejs", "24", 1), (24 * 9, "install", "gimp", "3.0", 1))


@pytest.mark.parametrize("typed, told", [
    *((typed, " at 12:00. Updated that day: mesa 25.3.5. `pkm history` in a terminal shows the rest.") for typed in (
        "when was the last update", "what was updated last", "show me the last updates", "when did I last update", "what got updated today")),
    *((typed, " at 12:00. Installed that day: vscode 1.0 and nodejs 24. `pkm history` in a terminal") for typed in (
        "what did I install last", "which packages were installed recently", "what did I install yesterday", "what was installed last",
        "what is the last package I installed?")),
])
def test_what_was_done_last_is_told_from_pkms_history(typed, told):
    if "got" in typed:
        typed = typed.replace("got", "was")
    said = _tell_of(typed, DONE)
    assert told in said and "broken" not in said


def test_a_day_on_which_nothing_was_done_is_told_as_that():
    assert _tell_of("what did I install today", DONE).startswith("pkm's history records nothing installed today. The last installation was on ")
    assert _tell_of("when was the last update", []) == "pkm's history records no update on this machine."


def test_a_newer_kernel_is_told_by_the_synced_index(monkeypatch):
    from intergen.class_routes import packages
    monkeypatch.setattr(packages.os, "uname", lambda: SimpleNamespace(release="6.18.51-igos-11"))
    for typed in ("is there a newer kernel", "is there a newer kernel available", "is a newer kernel out?", "is a new kernel available for this machine?"):
        told = _tell_of(typed, DONE)
        assert "linux-kernel 6.18.51-11 is installed" in told and "up to date" in told and "still runs" not in told
        assert "6.18.51-12" in _tell_of(typed, DONE, offered=12)
    assert _tell_of("is there a newer kernel", DONE, kernel=("6.18.51", 12), offered=12).endswith(
        " This machine still runs 6.18.51-igos-11, until it is started anew.")


@pytest.mark.parametrize("typed", [
    "install the last update", "is the last update safe", "why did the last update fail", "undo the last update", "what should I install today",
    "when is the next update", "is the latest kernel better", "should I install a newer kernel", "when was my phone last updated",
])
def test_what_asks_more_than_what_was_done_last_goes_on(typed):
    assert _tell_of(typed, DONE) is None
