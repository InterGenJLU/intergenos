"""The route of the packages: how many are installed and which, what one is,
whether its files are as they were installed, whether a program can be had
here, which fit a wish, what was installed or updated last, and whether a newer
kernel is offered. It reads pkm's own record of this machine
(package_questions.PackageRecord, the router's seam), and has pkm check one
package's files.

THE REQUEST IS CLOSED BY THE WORDS IT KNOWS, as asked.py has it: beside a
package's name stands nothing but what these forms ask, and a wish is a
program (_A_PROGRAM) for a use (_USES). "Are my packages safe?", "the best pdf
editor" and "a pdf editor for my phone" hold a word that is neither, and no
route answers them.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import os
import re

from intergen import package_questions
from intergen.class_routes import asked
from intergen.package_questions import _release
from intergen.request_asked import _NAMES_NO_THING
from intergen.tools.open_application import IN_MORE_WORDS as _IN_MORE_WORDS

_KIND = r"(?:package|app|application|program|software)"
_THE = r"(?:(?:the|my|this|an?|installed) )*"
_NAME = rf"(?!(?:the|my|this|that|it|an?|installed|{_KIND})\b)(?P<name>[a-z0-9][\w.+-]*)"
_CLOSES = (r"(?: (?:is it|or not|right|yet|here|now|please|for me|"
           r"on (?:my|this|the) (?:machine|computer|system|laptop|pc)))*$")
_IS_IT_THERE = tuple(re.compile(form) for form in (
    rf"\b(?:if|whether) {_THE}{_NAME}(?: {_KIND})? is (?:already |currently |still |even )?installed{_CLOSES}",
    rf"\bis {_THE}{_NAME}(?: {_KIND})? (?:already|currently|still|even) installed{_CLOSES}",
    rf"\bdo i (?:already|still) have {_THE}{_NAME}(?: {_KIND})?(?: installed)?{_CLOSES}"))
# A check of the files of one package.
_INTACT = (r"(?:intact|corrupt|corrupted|damaged|broken|tampered with|tampered|modified|altered|complete)")
_CHECK = tuple(re.compile(form + _CLOSES) for form in (
    rf"\b(?:verify|check|test|validate) (?:the )?(?:integrity|files|installation|install) of {_THE}{_NAME}(?: {_KIND})?",
    rf"\bverify {_THE}{_NAME}(?: {_KIND})?",
    rf"\b(?:is|has) {_THE}{_NAME} (?:{_KIND}|install|installation) (?:been )?{_INTACT}",
    rf"\b(?:are|have) (?:the |any )?files of {_THE}{_NAME}(?: {_KIND})? (?:all |been )*{_INTACT}"))
_ON = r"\b(?:about|(?:info|information|details) (?:on|about|of)|describe)"
_ABOUT = tuple(re.compile(form + _CLOSES) for form in (
    rf"{_ON} {_THE}{_NAME} {_KIND}", rf"{_ON} {_THE}{_KIND} {_NAME}",
    rf"\b{_NAME} {_KIND} (?:info|information|details)"))
# Which version of a program is here, as people ask it: "what version of python do i have", "python version",
# "what version is python". The version of the system itself is another route's (this_system).
_HERE = (r"(?: (?:do i have|have i|i have|is (?:installed|running|this|here|on here)|am i (?:on|using|running)|i am (?:on|using|running)|"
         r"does (?:this(?: (?:machine|computer|system|laptop|pc|distro))?|intergenos) (?:have|use|run|ship(?: with)?|come with)))?")
_VERSION = tuple(re.compile(form + _CLOSES) for form in (
    rf"\bversion of {_THE}{_NAME}(?: {_KIND})?{_HERE}",
    rf"\b(?:what|which) version (?:is|does) (?!this ){_THE}{_NAME}(?: {_KIND})?(?: have| at| on)?",
    rf"(?:^|(?<=\s))(?!(?:what|which|whose|latest|newest|current|new|right|its|and|or)\b){_NAME} version{_HERE}"))
# "Now the python version", "give me a python version": one to be written, not the one that is here.
_TO_BE_WRITTEN = re.compile(r"^(?:now|then|do)(?: the)? (?!(?:what|which)\b)[\w.+-]+ version\b|\ban? [\w.+-]+ version\b")
# A program asked after by its version though pkm has no such name: that is said, for these forms ask of nothing else.
_VERSION_HERE = re.compile(rf"\b(?:what|which) version of {_THE}{_NAME}(?: {_KIND})? (?:do i have|have i|is installed|am i (?:on|using|running))" + _CLOSES)
_CURRENT = tuple(re.compile(form + _CLOSES) for form in (
    rf"\bdo i have the (?:latest|newest|current) version of {_THE}{_NAME}(?: {_KIND})?",
    rf"\bis {_THE}{_NAME}(?: {_KIND})? (?:on |at )?(?:the|its) (?:latest|newest|current) version"))
# The system, its hardware, a standard, another system: no package, and no program to ask.
_NO_PROGRAM = frozenset("intergenos linux os distro distribution kernel system operating release bios uefi firmware driver drivers bluetooth "
                        "wifi usb hdmi pcie opengl vulkan opencl directx windows macos android ios".split())
# What people call a program whose package bears another name here, in one word; in more words, IN_MORE_WORDS reads them as one.
_ALSO_CALLED = {"node": "nodejs", "node.js": "nodejs", "python3": "python", "gnome": "gnome-shell", "ssh": "openssh", "cargo": "rust",
                "rustc": "rust", "clang": "llvm", "apache": "apache-httpd", "httpd": "apache-httpd", "postgres": "postgresql"}
# Whether a program can be had here: "is vlc available", "can i get spotify on this", "does intergenos have steam".
_THIS = r"(?:(?:my|this|the) (?:machine|computer|system|laptop|pc|distro|distribution)|this|intergenos)"
_FOR_HERE = (rf"(?P<place>(?: (?:yet|now|please|also|too|(?:to|for) (?:install|installation|download)|here|(?:on|for) (?:here|linux|{_THIS})|"
             r"in (?:pkm|the (?:index|repo|repos|repository|catalog))|(?:from|through|with) pkm))*)$")
_CAN_BE_HAD = tuple(re.compile(form + _FOR_HERE) for form in (
    rf"^(?:is|are) {_THE}{_NAME}(?: (?P<kind>{_KIND}))? (?:also |already |still )?(?:available|offered|packaged)",
    rf"^(?:can|could) (?:i|we) (?P<had>get|install|download|have|use|run) {_THE}{_NAME}(?: (?P<kind>{_KIND}))?",
    rf"^is there {_THE}(?:(?:version|build|copy|package) (?:of|for) )?{_NAME}(?: (?P<kind>{_KIND}))?",
    rf"^(?:does|do) (?:i|we|you|it|pkm|{_THIS}) (?:have|offer|ship|ship with|come with|include) {_THE}{_NAME}(?: (?P<kind>{_KIND}))?"))
_IS_AVAILABLE, _CAN_I_GET = _CAN_BE_HAD[:2]
# Programs that people bring along from another system by name, by the kind that does the same here.
_THE_SAME_HERE = {
    "video player": "vlc quicktime kmplayer potplayer mplayer smplayer kodi",
    "photo editor": "photoshop lightroom affinity paint.net krita",
    "vector editor": "illustrator coreldraw",
    "sound editor": "ableton garageband",
    "office suite": "office word excel powerpoint onlyoffice openoffice wps",
    "web browser": "safari opera vivaldi chromium",
    "mail client": "outlook",
    "music player": "itunes winamp foobar2000",
    "torrent client": "utorrent bittorrent qbittorrent deluge",
    "pdf reader": "acrobat foxit",
    "text editor": "notepad notepad++ sublime atom",
    "archive manager": "winrar winzip 7zip 7-zip",
    "remote desktop client": "teamviewer anydesk rustdesk",
}
_BY_NAME = frozenset(" ".join(_THE_SAME_HERE.values()).split()).union(
    "skype teams slack telegram whatsapp minecraft roblox fortnite lutris heroic bottles netflix obs blender darktable kdenlive shotcut openshot "
    "davinci-resolve tor-browser virtualbox vmware dropbox onedrive obsidian notion evernote keepass keepassxc bitwarden filezilla putty plex "
    "pycharm eclipse intellij freecad godot unity".split())
# A thing of the machine, of the world or of a person: "is wifi available" and "can i get help here" ask for no program. Nor does a word for
# harm: that pkm has no package "malware" is no sign that none is here.
_NO_NAME = frozenset(
    "help support information info advice assistance feedback internet network networking ethernet access root sudo admin memory ram swap cpu gpu "
    "processor graphics microphone mic speaker speakers headphones headset earbuds keyboard mouse touchpad touchscreen printer monitor phone tablet "
    "battery power storage space room electricity telemetry tracking privacy security encryption warranty documentation docs manual guide tutorial "
    "virus viruses malware spyware ransomware adware trojan trojans rootkit rootkits keylogger hacker hackers money cash credit food coffee tea water "
    "service services delivery shipping parking tickets time hope life love pregnant sick rich "
    "update updates upgrade upgrades firewall vpn hibernation hibernate suspend sleep".split())
# What may stand before such a form, beside the words that only ask.
_BEFORE = "what what's which checking see"
_SUBJECTS = (
    ("installed", ("packages", "software", "programs", "applications", "apps"),
     "installed what which total short sample few examples example names see"),
    ("installed", ("what's installed",), ""),
)
_DAY = (" what what's which when was were did i been package packages program programs app apps software thing things one ones time "
        "history yesterday today")
# "Did the last update go well?" got the offer to run another one.
_WENT = (" did go went gone well work worked working ok okay fine alright good smoothly through successful successfully succeed succeeded "
         "finish finished complete completed done fail failed wrong anything everything any problem problems error errors without the "
         "change changed changes has have not it")
_HOW_IT_WENT = re.compile(r" (?:well|work(?:ed)?|ok|okay|fine|alright|good|smoothly|through|success\w*|succeed(?:ed)?|finish(?:ed)?|completed?|done|fail(?:ed)?|wrong|"
                          r"problems?|errors?) ")
# By what pkm's history calls it: what was done last, and on a day.
_LAST = (
    ("upgrade", ("last update", "latest update", "recent update", "last updated", "updated last", "recently updated", "updated recently",
                 "last upgrade", "upgraded last", "last upgraded", "updated today", "updated yesterday", "update last",
                 "update today", "update yesterday", "update recently", "last thing i updated", "last thing updated",
                 *(f"did {whose} update {go}" for whose in ("the", "my", "our", "that", "last") for go in ("go", "work", "finish", "succeed", "complete", "fail")),
                 *(f"update {went}" for went in ("went", "worked", "finished", "successful", "succeeded", "completed", "failed"))), _DAY + _WENT),
    ("install", ("installed last", "install last", "last installed", "last install", "recently installed", "installed recently",
                 "install recently", "installed today", "installed yesterday", "install yesterday", "install today", "last package",
                 "last thing i installed", "last thing installed",
                 "newest package", "latest package"), _DAY),
)
_KERNEL = (("kernel", ("newer kernel", "new kernel", "kernel update", "newest kernel", "latest kernel"),
            "out available offered version linux running installed released newer"),)
_WISH = tuple(re.compile(form) for form in (
    r"^(?:(?:search|look|hunt)(?: pkm| the (?:package )?(?:index|repo|repos|repository|catalog))? for|search(?! the )|"
    r"find(?: me| us)?) (?P<wish>.+)$",
    r"^(?:is|are) there (?P<wish>.+?) (?:available|to install|(?:that |which )?(?:i|we) (?:can|could) (?:install|get))\b",
    r"^(?:what|which) (?P<wish>.+?) (?:can|could) (?:i|we) (?:install|get)\b",
    r"^(?:is|are) (?P<wish>(?:an?|any|some) .+?) available\b", r"^(?:can|could) (?:i|we) (?:get|have|install) (?P<wish>(?:an?|any|some) .+)$"))
_WISH_END = re.compile(
    r"(?: (?:to install|(?:that |which )?(?:i|we) (?:can|could|might) (?:install|get|use)|for (?:me|linux|this machine|"
    r"this computer|my computer|intergenos)|on (?:linux|intergenos|here|this|(?:this|my|the) (?:machine|computer|system|laptop|pc))|here|please|"
    r"available|now|in the (?:index|repo|repos|repository|catalog)))+$")
# What a person calls a program: the first say nothing of its use.
_ANY_PROGRAM = frozenset("app application program package software tool".split())
_A_PROGRAM = _ANY_PROGRAM.union(
    "editor browser player viewer reader client manager emulator launcher recorder converter downloader compiler "
    "calculator terminal ide game suite utility".split())
# What a program is for: the thing, and what is done with it.
_THINGS = frozenset(
    "pdf image photo picture video audio music sound text code web internet email mail torrent bittorrent chat irc "
    "password file office spreadsheet presentation document drawing vector 3d cad math latex markdown note screen "
    "screenshot podcast radio chess card puzzle calendar map font archive zip backup ftp ssh vnc remote database hex "
    "python java system process partition disk network usb iso dvd cd camera webcam scanner movie film".split())
_DEEDS = frozenset("play edit view read record convert draw paint write burn download scan".split())
# The names one thing has: a description holds one of them.
_SAME = (("photo", "picture", "image"), ("movie", "film", "video", "media"), ("music", "sound", "audio", "media"),
         ("email", "mail"), ("torrent", "bittorrent"), ("viewer", "reader"))
_JOINS = frozenset("a an the some any that which to can".split())
# A package that another one uses, and no person starts, by its description.
_A_PART = re.compile(r"\b(?:librar(?:y|ies)|bindings?|headers|modules?|plugins?|codecs?|api|runtime|extension|decoder|"
                     r"framework|toolkit|data|fonts?|protocol|helper|parser|wrapper|firmware)\b", re.IGNORECASE)
_TIERS = {"extra": 0, "base": 1, "desktop": 2}


def _said(row: dict, clip: int = 90) -> str:
    """What a package is, by the first sentence of its description."""
    text = re.split(r"(?<=[a-z)])\. | [—-]{1,2} (?=\w+ing |telemetry)", str(row.get("description") or "").strip())[0]
    return text.rstrip(".") if len(text) <= clip else text[:clip - 3].rsplit(" ", 1)[0] + "..."


def _for_a_person(rows: list[dict]) -> list[dict]:
    """The packages a person starts: those with an application first, and none
    that by its name or its first sentence only serves another."""
    return sorted((row for row in rows if row.get("application")
                   or not _A_PART.search(f"{row['name']} {re.sub(r'[(].*?[)]', '', _said(row, 300))}")),
                  key=lambda row: (not row.get("application"), _TIERS.get(row.get("tier"), 3), row["name"].lower()))


def _installed(_router, record, _what) -> str:  # noqa: ANN001
    """How many are installed, some of them, and the way to all."""
    rows = record.all_installed()
    some = [row["name"] for row in _for_a_person(rows)[:12]]
    return (f"{len(rows)} packages are installed on this machine"
            + (f", among them {', '.join(some[:-1])} and {some[-1]}" if len(some) > 1 else "")
            + ". To see them all, each with its version and what it is, run `pkm list` in a terminal.")


def _when(row: dict) -> datetime:
    """The time of a row of pkm's history, which it writes in UTC."""
    return datetime.fromisoformat(str(row["timestamp"])).astimezone()


def _the_last(typed: str) -> str | None:
    """The operation whose last run the request asks for. "What if the update fails" asks what to do then."""
    return None if re.search(r"^\W*(?:(?:and|but|so)\W+)?if\b|\bwhat\s+if\b", typed, re.IGNORECASE) else asked.subject(typed, _LAST)


def asks_what_was_done_last(typed: str) -> bool:
    """Whether the whole request asks for the last update or installation, or how it went."""
    return _the_last(typed) is not None


def _last(_router, record, asks: tuple[str, str]) -> tuple[str, list[str]]:  # noqa: ANN001
    """What was installed or updated last, or on the day that is named, and
    the packages it names. The install that an update makes is no install of
    its own."""
    operation, words = asks
    rows, updated = [], set()
    for row in record.history(""):  # the newest first
        release = row["package_name"], row["new_version"]
        if row["success"] and row["operation"] == operation and release not in updated:
            rows.append(row)
        if row["success"] and row["operation"] == "upgrade":
            updated.add(release)
    one = "update" if operation == "upgrade" else "installation"
    done = "updated" if operation == "upgrade" else "installed"
    failed = [row for row in record.history("") if row["operation"] == operation and not row["success"]]
    if not rows:
        if failed:
            names = dict.fromkeys(row["package_name"] for row in failed if _when(row).date() == _when(failed[0]).date())
            return (f"pkm's history records no {one} that went in on this machine. The last try was on {_when(failed[0]):%B %-d at %H:%M} and failed for "
                    f"{asked.listed(list(names))}. `pkm history` in a terminal shows the rest.", list(names))
        return f"pkm's history records no {one} on this machine.", []
    told, last = "", _when(rows[0])
    for name, back in ((" today ", 0), (" yesterday ", 1)):
        if name in words:
            day = (datetime.now() - timedelta(days=back)).date()
            of_the_day = [row for row in rows if _when(row).date() == day]
            if of_the_day:
                rows, last = of_the_day, _when(of_the_day[0])
            else:
                told = f"pkm's history records nothing {done}{name.rstrip()}. "
    rows = [row for row in rows if _when(row).date() == last.date()]
    names = dict.fromkeys(f"{row['package_name']} {row['new_version'] or ''}".strip() for row in rows)
    went = ""
    if operation == "upgrade" and _HOW_IT_WENT.search(words):
        since = dict.fromkeys(row["package_name"] for row in failed if _when(row).date() >= last.date())
        # The history has no name for one whole update: what failed and went in on a later try is told as that.
        later = [name for name in since if any(row["package_name"] == name and _when(row) > max(_when(f) for f in failed if f["package_name"] == name) for row in rows)]
        missed = [name for name in since if name not in later]
        went = "".join((f" pkm recorded a failure for {asked.listed(missed)}." if missed else "",
                        f" {asked.listed(later)} failed at first and went in on a later try." if later else "")) or " pkm recorded no failure."
    return (f"{told}The last {one} {'of that day ' if rows and not told and re.search(' (?:today|yesterday) ', words) else ''}was on "
            f"{last:%B %-d at %H:%M}. {done.capitalize()} that day: {asked.listed(list(names))}.{went} `pkm history` in a terminal shows the rest.",
            [row["package_name"] for row in rows])


def _kernel(_router, record, _what) -> str:  # noqa: ANN001
    """Whether the synced index offers a newer kernel than the installed one,
    and whether that one is what runs."""
    told, row, runs = package_questions.currency_answer("linux-kernel", record), record.installed("linux-kernel"), os.uname().release
    waits = row and runs != f"{row['version']}-igos-{row['release']}"
    return told + (f" This machine still runs {runs}, until it is started anew." if waits else "")


def _is_it_there(_router, record, name: str) -> str:  # noqa: ANN001
    """Whether a package is installed or offered. The record's own reader opens
    with "No" where neither: here it says whose record that is. And it closes
    with a command, which the next sentence would run into."""
    return package_questions.availability_answer(name, record, said_absent=True).replace(
        f"No installed package is named {name!r}", f"pkm has no installed package named {name!r} on record", 1).replace(
        f"pkm installs it with: sudo pkm install {name}", f"`sudo pkm install {name}` installs it.", 1)


def _can_be_had(router, record, name: str) -> str:  # noqa: ANN001
    """Whether a program is installed here, offered, or neither, and then what
    does the same here where that is known, or how to look for one."""
    told = _is_it_there(router, record, name)
    try:
        if record.installed(name) is not None or record.index_entry(name) is not None:
            return told
        kind = next((kind for kind, names in _THE_SAME_HERE.items() if name in names.split()), None)
        same = "" if kind is None else _wished(router, record, kind)[0]
    except package_questions.RecordUnreadable:
        return told
    if same and not same.startswith("pkm offers no"):
        return f"{told} For the same use, {same[0].lower()}{same[1:]}"
    return told + " `pkm search WORD` looks for a program by its name and by what it does."


def _names_a_program(text: str, found: re.Match, name: str, known) -> bool:  # noqa: ANN001
    """Whether what is asked for is a program's name: one that people know, one
    that pkm knows, or a bare word that is asked for as something to be had
    here and names nothing else. "Do I have a screen" and "can I use sudo" ask
    for no program, though one is called so; and how a package that pkm offers
    is installed is the manual's."""
    if name in _NO_PROGRAM | _NO_NAME or (found.groupdict().get("had") in ("install", "download") and known(name)):
        return False
    if name in _BY_NAME:
        return True
    before = text[:found.start("name")].split()[-1]
    if found["kind"] is None and before in ("a", "an", "my", "this"):
        return False
    a_bare_word = (re.search(r"[a-z]{2}", name) is not None and not name.endswith("ed") and (before != "the" or found["kind"] is not None)
                   and not {name, _one(name)} & (_NO_NAME | _NAMES_NO_THING | _A_PROGRAM | _THINGS | _DEEDS))
    to_be_had = found.re is _IS_AVAILABLE or (
        found.re is _CAN_I_GET and found["place"] and found["had"] in ("get", "install", "download"))
    return bool(a_bare_word and to_be_had) or known(name)


def _about(router, record, name: str) -> str:  # noqa: ANN001
    """What a package is, its release, and whether it is installed."""
    told = _is_it_there(router, record, name)
    row = record.installed(name) or record.index_entry(name)
    if row is None:
        return told
    what = _said(row, 300)
    when = str(row.get("install_date") or "")[:10]
    return (told + (f" It is described as: {what}." if what else "")
            + (f" It was installed on {when}." if when else "")
            + f" `pkm info {name}` shows the rest: its license, what it needs and its files.")


def _version(router, record, called: str) -> str:  # noqa: ANN001
    """Which version of a program is here, by pkm's record of it: one that a
    package fetched from its maker by its own, not by that package's."""
    name = _ALSO_CALLED.get(called, called)
    told, row = "" if name == called else f"The package for {called} here is {name}. ", record.installed(name)
    if row is not None:
        build = row.get("payload_version")
        return (f"{told}{name} {build or _release(row)} is installed on this machine"
                f"{', as pkm recorded when it fetched it from its maker' if build else ''}. `pkm info {name}` shows the rest of its record.")
    return (f"{told}{_is_it_there(router, record, name)} If it is here all the same, it tells its version itself, most programs with "
            f"`{called} --version` in a terminal.")


def _current(_router, record, name: str) -> str:  # noqa: ANN001
    """Whether the synced index offers a newer release than the installed one."""
    return package_questions.currency_answer(name, record)


_NOT_THESE = " Permissions and owners are not compared."


def _left_out(name: str, settings: int, others: int) -> str:
    """The files that pkm's check does not compare: it sees that they are there."""
    told = ""
    if settings:
        its, were, they, them = ((f"{settings} configuration files", "were", "they are", "them") if settings > 1 else
                                 ("configuration file", "was", "it is", "it"))
        told = (f" Its {its} under /etc {were} not compared: pkm sees that {they} there, not whether "
                f"{they.split()[0]} {were} changed. `pkm files {name}` names {them}.")
    if others:
        told += (f" {others} more {'were' if others > 1 else 'was'} not compared{' either' if settings else ''}: "
                 f"{'links, or files' if others > 1 else 'a link, or a file'} that this machine writes anew by itself.")
    return told


def _checked(router, record, name: str) -> str | None:  # noqa: ANN001
    """What pkm's check of a package's files found: what it compared, what it
    does not compare, and never a fault where it names none (its exit 1, with
    the files on its output): a check that did not finish is told as that."""
    row = record.installed(name)
    if row is None:
        return f"Nothing was checked: {_is_it_there(router, record, name)}"
    failures: list[str] = []
    out = router._run_fixed_command(f"pkm verify {row['name']}", failures=failures)
    whole = " ".join((out or "".join(failures)).split())
    if not whole:
        return None
    name, named = row["name"], f"{row['name']} {_release(row)}"
    said, ended = whole.partition("[stderr]")[0].partition("[exit code:")[0].strip(), re.search(r"\[exit code: (\d+)\]", whole)
    ended = int(ended[1]) if ended else None
    if out and not re.search(r"\bok \(\d+ files verified", said):
        return f"Nothing was compared: {said}"
    if not out and not (ended == 3 or (ended == 1 and said)):
        limit = re.search(r"\b(?:timed out after|its limit of) (\S+ seconds)", whole)
        why = f"it was stopped after {limit[1]}" if limit else (re.sub(
            r"\[(ended by [^\]]+)\]", r"\1", re.sub(r"\[(?:stderr|exit code: \d+)\]", "", whole)).strip()
            or "pkm ended without a result")
        return (f"The check of the files of {named} did not finish: {why}. `pkm verify {name}` in a terminal runs it to "
                "its end.")
    compared, settings, others = record.compared_files(name)
    left_out = _left_out(name, settings, others)
    if ended == 1:
        return (f"pkm checked the files of {named} and not all is in order: "
                f"{said if len(said) <= 600 else said[:597] + '...'} `sudo pkm reinstall {name}` installs it anew.{left_out}")
    if ended == 3:
        return (f"pkm found no fault in the files of {named} that it could check, and could not check all of them. "
                + (f"`sudo pkm verify {name}` checks those that only root may read." if "not readable by this user" in said
                   else f"`pkm verify {name}` in a terminal names the others.") + _NOT_THESE + left_out)
    if not left_out:
        return (f"pkm found nothing wrong with {named}: it compared what its {compared} files hold with what it recorded when they "
                f"were installed, and none is missing or changed.{_NOT_THESE}")
    return (f"pkm compared {compared} files of {named} with what it recorded when they were installed, and none of them "
            f"is missing or changed.{_NOT_THESE}{left_out}")


def _one(word: str) -> str:
    """A word in the singular."""
    return re.sub(r"ies$", "y", word) if word.endswith("ies") else re.sub(r"(?<!s)s$", "", word)


def _stem(word: str) -> str:
    """A word without the ending that tells an editor from editing."""
    word = _one(word)
    return re.sub(r"(?:ion|ing|er|or)$", "", word) if len(word) > 4 else word


def _fit(rows: list[dict], words: list[str]) -> list[dict]:
    """The packages whose name and description hold each of the words, or
    another name of the same thing."""
    wanted = [{_stem(name) for name in {_one(word)}.union(*(names for names in _SAME if _one(word) in names))}
              for word in words]
    fitting = []
    for row in rows:
        held = {_stem(word) for word in re.findall(r"[a-z0-9]+", f"{row['name']} {row.get('description') or ''}".lower())}
        if all(names & held for names in wanted):
            fitting.append(row)
    return fitting


def _told_of(rows: list[dict]) -> str:
    return "\n".join(f"- {row['name']} {_release(row)}, {'installed' if row['here'] else 'not installed'}: {_said(row)}"
                     for row in rows)


def _wished(_router, record, wish: str) -> tuple[str, list[str]]:  # noqa: ANN001
    """The packages that fit a wish, or that none is described so and what
    comes nearest: what has to do with the thing it names; and the names of
    those it lists."""
    here = {row["name"]: {**row, "here": True} for row in record.all_installed()}
    rows = list({**{row["name"]: {**row, "here": False} for row in record.all_offered()}, **here}.values())
    words = [word for word in wish.split() if word not in _JOINS and _one(word) not in _ANY_PROGRAM]
    fitting = _for_a_person(_fit(rows, words))
    if fitting:
        said = (f"One package fits “{wish}”" if len(fitting) == 1 else f"{len(fitting)} packages fit “{wish}”")
        more = "" if len(fitting) <= 8 else " The first 8:"
        fitting = fitting[:8]
        told = f"{said}, by its name and description:{more}\n{_told_of(fitting)}"
    else:
        thing = next((word for word in words if _stem(word) not in _DEEDS), words[0])
        near = _for_a_person(_fit(rows, [thing])) if len(words) > 1 else []
        told = f"pkm offers no package here that is described as “{wish}”."
        if near:
            fitting = near[:6]
            told += f" These have to do with {thing}:\n{_told_of(fitting)}"
    if any(not row["here"] for row in fitting):
        told += "\n`sudo pkm install NAME` installs one."
    return told, [row["name"] for row in fitting]


def _beside(text: str, found: re.Match, known: str) -> bool:
    """Whether the words outside a form only ask, or are ``known``."""
    return asked.asks_only(asked.said(f"{text[:found.start()]} {text[found.end():]}"), (known,))


def _wish_of(text: str) -> str | None:
    """The kind of program a request looks for, or None where a word of it
    names neither a program nor a use."""
    found = next(filter(None, (form.search(text) for form in _WISH)), None)
    if found is None or not _beside(text, found, "install available on linux intergenos"):
        return None
    wish = _WISH_END.sub("", found["wish"])
    words = [word for word in wish.split() if word not in _JOINS]
    if (not any(_one(word) in _A_PROGRAM for word in words)
            or all(_one(word) in _ANY_PROGRAM for word in words)
            or not all({_one(word), _stem(word)} & (_A_PROGRAM | _THINGS | _DEEDS) for word in words)):
        return None
    return re.sub(r"^(?:(?:a|an|the|some|any) )+", "", wish)


def _asks(typed: str, known):  # noqa: ANN001, ANN202
    """What a request asks of the packages, as the function that tells it and
    what it is asked about; None where it asks nothing of them, or more.
    ``known`` says whether pkm knows a name, which a request needs that does
    not say "package", or asks whether a thing is there: that pkm has no
    package "spyware" is no sign that none is there."""
    text = " ".join(re.sub(r"[?!,;:]+|\.(?=\s|$)", " ", typed.lower().replace("’", "'")).split())
    text = re.sub(r"^(?:(?:hey|so|ok|okay|please|can you|could you|would you|i want to|i need to) )+", "", text)
    text = re.sub(r" (?:without (?:running|using)|(?:don't|do not) (?:run|use)|no)(?: (?:any|a|the))? "
                  r"(?:commands?|tools?)$", "", text)
    for words, one in _IN_MORE_WORDS:
        text = re.sub(rf"(?<!\S){words}(?!\S)", one, text)
    for forms, tell in ((_CHECK, _checked), (_ABOUT, _about), (_CURRENT, _current), (_VERSION, _version), (_IS_IT_THERE, _is_it_there)):
        for found in filter(None, (form.search(text) for form in forms)):
            name = _ALSO_CALLED.get(found["name"], found["name"])
            if (tell in (_version, _current) and (name in _NO_PROGRAM or _TO_BE_WRITTEN.search(text))) or not _beside(text, found, _BEFORE):
                continue
            # Asked first: it needs no index, which a new machine has not synced yet.
            if (tell is _version and _VERSION_HERE.search(text)) or known(name) or (
                    tell is not _is_it_there and re.search(r"\bpackage\b", text)):
                return tell, found["name"] if tell is _version else name
    for found in filter(None, (form.search(text) for form in _CAN_BE_HAD)):
        name = _ALSO_CALLED.get(found["name"], found["name"])
        if _names_a_program(text, found, name, known):
            return _can_be_had, name
    if asked.subject(typed, _SUBJECTS):
        return _installed, None
    last = _the_last(typed)
    if last or asked.subject(typed, _KERNEL):
        return (_last, (last, asked.said(typed))) if last else (_kernel, None)
    wish = _wish_of(text)
    return None if wish is None else (_wished, wish)


def _rolled_back(_router, record, name: str) -> str | None:  # noqa: ANN001
    """What this machine holds to put a package back to an earlier release."""
    return package_questions.rollback_answer(name, record)


# WHAT IS ASKED NEXT OF A PACKAGE THAT WAS JUST NAMED, in words that leave its name out: "what version is it", "is it up to
# date", "what does it do". The whole request is one of these forms, and the name is the one the talk gives (of_it).
_IT = r"(?:it|that|this|(?:the|that|this) (?:one|package|app|application|program|software))"
_HERE_NOW = r"(?: (?:do i have|have i|have i got|i have|is installed|am i (?:on|using|running)))?(?: installed)?"
_NEWEST = r"(?:the )?(?:latest|newest|current|most recent)(?: (?:version|release|one))?"
_NEXT = tuple((tell, re.compile(rf"^(?:{form}){_CLOSES}")) for tell, form in (
    (_version, rf"(?:(?:what|which|what's the|what is the|the) )?version(?: number)?(?: (?:is|of|does) {_IT}(?: (?:have|on|at))?| {_IT} is)?{_HERE_NOW}"),
    (_version, r"(?:what's |what is )?its version(?: number)?"),
    (_current, rf"is {_IT} (?:(?:still|already|all|fully|currently|really) )*(?:up to date|up-to-date|outdated|out of date|current|{_NEWEST})"),
    (_current, rf"(?:is there )?(?:a |any )?(?:newer|later|more recent|new) (?:version|release|one)(?: (?:of|for) {_IT})?(?: (?:available|out))?"),
    (_current, rf"(?:(?:is|are) there )?(?:an |any )?(?:update|upgrade)s? (?:available )?for {_IT}(?: (?:available|out))?"),
    (_current, rf"do i have {_NEWEST}(?: of {_IT})?"),
    (_current, rf"does {_IT} (?:need|have) (?:an |any )?(?:updates?|upgrades?|updating|upgrading|to be (?:updated|upgraded))"),
    (_current, rf"(?:do i (?:need|have) to|should i) (?:update|upgrade) {_IT}"),
    (_is_it_there, rf"is {_IT} (?:(?:already|still|even|really|actually|currently) )*installed"),
    (_is_it_there, rf"do i (?:(?:already|still|even|really|actually) )*have {_IT}(?: installed)?"),
    (_about, rf"(?:what(?:'s|s| is) {_IT}(?: (?:for|used for|good for|about))?|what {_IT} (?:is|does)|what does {_IT} do)(?: exactly| actually| anyway)?"),
    (_about, rf"(?:a bit |a little |something )?(?:more )?about {_IT}|(?:more )?(?:info|information|details)(?: (?:on|about|of) {_IT})?|(?:describe|explain) {_IT}"),
    (_about, rf"what (?:kind|sort|type) of (?:{_KIND}|tool|thing) is {_IT}|what can i (?:do with|use) {_IT}(?: for)?|when did i (?:install|get) {_IT}|"
             rf"when was {_IT} installed"),
    (_checked, rf"verify (?:{_IT}|its files)|(?:is {_IT}|are its files) (?:all )?{_INTACT}"),
    (_rolled_back, rf"(?:(?:can|could) (?:i|you|we) |how (?:do|can) i |i want to |let's )?(?:roll {_IT} back|roll back(?: {_IT})?|downgrade {_IT}|"
                   rf"(?:go|get|switch|(?:put|bring|change|set) {_IT}) back to the (?:old|older|previous|earlier|last|former) (?:version|release|one)(?: of {_IT})?)")))


def next_ask(typed: str):  # noqa: ANN201
    """What a request that leaves the name out asks of the package just named,
    as the function that tells it; None where it is no such request."""
    text = asked.in_short(typed)
    return next((tell for tell, form in _NEXT if form.search(text)), None)


def known_as(record, called: str) -> str | None:  # noqa: ANN001
    """The package of what a talk calls so ("Google Chrome", "gimp"), or None
    where pkm knows none by such a name."""
    words = called.lower().split()
    one = next((one for said, one in _IN_MORE_WORDS if said == " ".join(words)), "")
    for name in filter(None, (" ".join(words), one, _ALSO_CALLED.get(one or " ".join(words)), "-".join(words), "".join(words))):
        if record.installed(name) is not None or record.index_entry(name) is not None:
            return name
    return None


def of_it(router, turn, tell, called: str):  # noqa: ANN001, ANN201
    """The answer to such a request (next_ask) with the name that the talk
    gives; None where pkm knows no package of that name, or its record cannot
    be read."""
    record, told = router._pkm_record, asked.ran_nothing(router, "this machine's packages")
    try:
        name = called if told else known_as(record, called)
        told = told or (name and tell(router, record, name))
    except package_questions.RecordUnreadable:
        return None
    return told and asked.answered(router, turn, told, "packages", ("package", name))


# A version question about the mail program supplied with the desktop asks
# about Thunderbird, not a package called "mail" or the webmail in a browser.
_MAIL = r"(?:the |my )?(?:e-?mail|mail) (?:program|app|client)"
_MAIL_VERSION = re.compile(
    rf"(?:(?:what(?:'s| is)? |which )?(?:the )?version of {_MAIL}{_HERE}"
    rf"|(?:what(?:'s| is)? |which )?{_MAIL} version{_HERE})" + _CLOSES)
_PROGRAM = r"(?:firefox|thunderbird|libreoffice)"
_GOT = asked.frames(rf"({_PROGRAM}|vlc)", r"when did i (?:last )?get {thing}{here}")
_EDITION = re.compile(
    rf"(?:(?:which|what) {_THE}(?P<program>{_PROGRAM}) (?:do i have|is installed|is this|am i using)"
    rf"|(?:what|which) version of {_THE}(?P<version>{_PROGRAM}) is on "
    r"(?:this|my|the) (?:computer|machine|system|laptop|pc|box))" + _CLOSES)
_BOX = re.compile(
    rf"(?P<before>is |(?:if |whether )?|do i (?:already )?have ){_THE}{_NAME}"
    r"(?P<after> (?:is )?(?:already )?installed)? on (?:this|my|the) box")


_PRESENT = asked.frames(
    r"(?:my |the )?(vlc|firefox|thunderbird)",
    r"(?:is|do i have) {thing} (?:on here|here|on {machine})")
_AGE = asked.frames(
    r"(?:my |this |the )?(firefox|thunderbird|vlc)(?: installation| version)?",
    r"(?:how old is|how long have i had) {thing}(?: installed)?{here}")
_HISTORY = tuple(
    (operation, asked.frames(_NAME, form))
    for operation, verb, past in (
        ("install", "install", "installed|put on"),
        ("remove", "remove|uninstall", "removed|uninstalled"),
        ("upgrade", "update|upgrade", "updated|upgraded"),
    )
    for form in (
        rf"(?:when|what day) did (?:i|we) (?:last )?(?:{verb}) {{thing}}{{here}}",
        rf"(?:when|what day) was {{thing}} (?:last )?(?:{past}){{here}}",
    ))


def dated_package(words: str) -> tuple[str, str] | None:
    """A question about a past operation, never a request to perform it."""
    got = _GOT.fullmatch(words)
    if got:
        return "install", got[1]
    age = _AGE.fullmatch(words)
    if age:
        return "age", age[1]
    for action, form in _HISTORY:
        match = form.fullmatch(words)
        if match:
            name = match["name"]
            if (name not in _NO_NAME | _NAMES_NO_THING and name not in
                    ("it", "one", "files", "everything", "anything", "password", "account", "user", "system")):
                return action, _ALSO_CALLED.get(name, name)
    return None


def _local_day(value: str) -> str:
    when = datetime.fromisoformat(value)
    if when.tzinfo is None or when > datetime.now().astimezone():
        raise ValueError("missing zone or future timestamp")
    return when.astimezone().date().isoformat()


def _package_day(record, operation: str, name: str) -> str:  # noqa: ANN001
    """The current build's install time can differ from a package's first installation."""
    release = ""
    try:
        if operation in ("install", "age"):
            row = record.installed(name)
            if row:
                version = row.get("payload_version") or _release(row)
                release = f"{name} {asked.plain(str(version))} is installed, but "
                day = _local_day(row["install_date"])
                return f"pkm recorded the installation of {name} {asked.plain(str(version))} on {day}."
            if operation == "age":
                return f"pkm has no installed package named {name} on record."
        noun = {"install": "installation", "upgrade": "update", "remove": "removal"}[operation]
        for event in record.history(name):
            if event["package_name"] == name and event["operation"] == operation and event["success"]:
                return f"pkm last recorded a successful {noun} of {name} on {_local_day(event['timestamp'])}."
        return f"pkm has no successful {noun} of {name} in its local history."
    except (package_questions.RecordUnreadable, ValueError, KeyError, TypeError, OverflowError, OSError):
        command = f"pkm info {name}" if operation in ("age", "install") else "pkm history"
        return f"{release}I couldn't read the date for {name}, so check `{command}` in a terminal."


def _installed_here(text: str) -> str | None:
    present = _PRESENT.fullmatch(text)
    if present:
        return present[1]
    if _MAIL_VERSION.fullmatch(text):
        return "thunderbird"
    edition = _EDITION.fullmatch(text)
    if edition:
        return edition["program"] or edition["version"]
    box = _BOX.fullmatch(text)
    if box and (box["after"] or box["before"].startswith("do i ")):
        return box["name"]
    return None


def _local_release(record, name: str) -> str | None:  # noqa: ANN001
    """Report the installed build only, without consulting a repository."""
    try:
        row = record.installed(name)
    except package_questions.RecordUnreadable:
        return f"I couldn't read the installed version of {name}, so check `pkm info {name}` in a terminal."
    if row is None:
        if name not in ("firefox", "thunderbird", "libreoffice", "vlc"):
            return None
        return f"pkm has no installed package named {name} on record."
    release = row.get("payload_version") or _release(row)
    return f"{name} {asked.plain(str(release))} is installed on this machine."


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    record, told, names = router._pkm_record, asked.ran_nothing(router, "this machine's packages"), []
    words = asked.in_short(typed)
    dated = dated_package(words)
    if dated:
        operation, name = dated
        said = told or _package_day(record, operation, name)
        return asked.answered(router, turn, said, "packages", ("package", name))
    name = _installed_here(words)
    if name:
        said = told or _local_release(record, name)
        if said:
            return asked.answered(router, turn, said, "packages", ("package", name))
    own = package_questions.asked(typed)
    if own is not None and (own[0] != "availability_if_known"
                            or package_questions.availability_answer(own[1], record, said_absent=False) is not None):
        return None  # what the record's own reader answers stays its own
    try:
        asks = _asks(typed, lambda name: not told and (
            record.installed(name) is not None or record.index_entry(name) is not None))
        if asks and not told:
            tell, what = asks
            told = tell(router, record, what)
            if tell in (_last, _wished):
                told, names = told
            elif tell is not _installed:
                names = ["linux-kernel" if tell is _kernel else _ALSO_CALLED.get(what, what)]
    except package_questions.RecordUnreadable:
        return None
    return asks and told and asked.answered(router, turn, told, "packages", *(("package", name) for name in dict.fromkeys(names)))
