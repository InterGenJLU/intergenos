# SPDX-License-Identifier: GPL-3.0-or-later
"""Release facts for questions about the distribution, never a reading of a machine."""
from __future__ import annotations

import re


FACTS = (
    ("InterGenOS is based on Linux From Scratch 13.0 and Beyond Linux From Scratch 13.0. It is not "
     "based on Debian, Ubuntu, Fedora or Arch.",
     "README.md, intergen/data/howto/intergenos.json"),
    ("InterGenOS is a curated rolling distribution. Updates arrive in tested batches with no fixed "
     "schedule. Only the latest release gets support, and there is no long-term support (LTS) release.",
     "docs/release-policy.md"),
    ("The package manager is pkm. It checks the signature on the package index and matches "
     "downloaded archives against SHA-256 checksums in that index.",
     "docs/users/package-management.md, pkm/repo.py"),
    ("InterGenOS uses its own repository. It does not ship Flatpak or Snap or install packages from "
     "the Arch User Repository (AUR).",
     "docs/users/desktop-experience.md, intergen/data/howto/pkm.json"),
    ("The standard desktop is GNOME on Wayland, not on X11. The init system and service manager is systemd.",
     "installer/data/install-schema.yaml, packages/core/systemd/package.yml"),
    ("The installation image needs an x86-64-v2 or newer x86-64 processor and UEFI. It cannot boot "
     "on a 32-bit PC or on ARM devices such as a Raspberry Pi.",
     "docs/getting-started.md, scripts/chroot-enter.sh"),
    ("Forge erases the selected disk and formats the root filesystem as ext4. It cannot install "
     "alongside Windows on that disk.",
     "installer/frontend/gui/screens/disk.py, installer/frontend/gui/state.py, installer/backend/disks.py"),
    ("The desktop includes Firefox ESR for web browsing and Thunderbird for email.",
     "packages/desktop/intergenos-basic-set/package.yml, packages/extra/firefox/package.yml"),
    ("LibreOffice is available in the optional Extras group in Forge or through pkm.",
     "installer/data/install-schema.yaml, packages/extra/libreoffice/package.yml"),
    ("The nftables firewall is enabled by default. It blocks unsolicited incoming connections unless "
     "a rule permits them.",
     "packages/core/nftables/90-nftables.preset, packages/core/intergenos-firewall-defaults/nftables.conf"),
    ("Disk encryption is optional in Forge. LUKS protects the root filesystem and leaves the EFI "
     "boot partition readable.",
     "docs/users/full-disk-encryption.md"),
    ("Secure Boot requires firmware support and enrollment of the machine’s own key. A signed image "
     "alone does not mean Secure Boot is enabled.",
     "docs/users/secure-boot-and-mok.md"),
    ("Chronicle keeps settings and package restore points on the system disk. Backups of home "
     "folders need a configured external drive.",
     "packages/desktop/intergenos-backup/package.yml"),
    ("InterGenJLU leads InterGenOS. Its own code uses GPL-3.0-or-later. Other packages keep their "
     "own licenses.",
     "AUTHORS, README.md"),
    ("The desktop includes an offline manual. Report ordinary bugs through "
     "https://github.com/InterGenJLU/intergenos/issues and follow SECURITY.md for private security "
     "reports.",
     "packages/desktop/intergenos-wiki/build.sh, CONTRIBUTING.md"),
)


# Read the subject before selecting any facts. A program that runs "on
# InterGenOS" and a file whose name includes it are not the distribution.
_NAME = r"(?:inter ?gen ?os|this (?:linux )?(?:distribution|distro|operating system|os|system))"
_SUBJECT = rf"(?:{_NAME}|this|it)"
_ORIGIN = r"(?:debian|ubuntu|arch(?: linux)?|fedora|linux(?: from scratch)?|lfs|blfs)"
_ARTICLE = r"(?:(?:a|an|the) )?"
_DEFAULT = r"(?: by default| by design| as standard| out of the box| here| included| built in| on its own)?"
_PRODUCT = (rf"(?:{_ORIGIN}(?: based| derivative)?|(?:fork|derivative|version|variant) of {_ORIGIN}"
            rf"|(?:based on|built on|derived from) {_ORIGIN}(?: or {_ORIGIN})?|built from (?:source|scratch)"
            r"|rolling(?: distro| distribution| release)?(?: or a fixed release)?|fixed release|open source|proprietary)")
_HELP = r"(?:(?:official|user|users|support|community) )?(?:forum|support|help|manual|documentation|bug tracker)"
_SUBJECT_OF = (
    r"(?:(?:standard|default|linux|signed|local|optional|built in|dedicated|active) )?"
    r"(?:package (?:management|manager|tool|index|repository|format)|software manager|apt|pkm|rpm|pacman"
    r"|flatpaks?|snaps?|snapd|aur|arch user repository|deb(?:ian)? packages?|appimages?"
    r"|init(?: system)?|systemd|service manager|desktop(?: environment)?|kde|gnome|wayland|x11"
    r"|(?:cpu|processor)(?: architecture|s)?|architecture|arm(?:64)?(?: processors?)?|aarch64|raspberry pi(?: hardware)?"
    r"|32 bit (?:pc|hardware)|uefi(?: firmware)?|secure boot|(?:disk |drive |full disk )?encryption|luks"
    r"|(?:root )?file ?system|ext4|btrfs|raid|windows|(?:web )?browser|firefox|e?mail (?:client|program)|thunderbird"
    r"|office (?:suite|software)|libreoffice|firewall|nftables|backups?|backup (?:tool|utility)|chronicle"
    r"|system recovery|restore points?|snapshots?|licen[cs]e|source code|release model|release cycle|updates?|lts)"
)
_OBJECT = rf"{_ARTICLE}(?:{_SUBJECT_OF}|{_HELP})(?: and {_ARTICLE}{_SUBJECT_OF})?"
_WHAT = r"(?:what|which)"
_FORMS = re.compile(
    rf"(?:what is|tell me about) {_NAME}"
    rf"|{_WHAT} (?:(?:kind|sort|type) of )?(?:linux|linux distribution|distribution|distro|os) is {_SUBJECT}"
    rf"|{_WHAT} is {_SUBJECT} (?:based on|built (?:on|from)|derived from)"
    rf"|{_WHAT} (?:linux )?(?:distro|distribution) is {_SUBJECT} (?:based on|derived from)"
    rf"|what is the parent (?:distro|distribution) of {_SUBJECT}"
    rf"|is {_SUBJECT} {_ARTICLE}{_PRODUCT}(?: under the hood)?"
    rf"|is {_NAME} (?:its own distro(?: or based on {_ORIGIN})?|a standalone (?:distro|distribution))"
    rf"|how often (?:does {_SUBJECT} (?:get updates|update)|is {_NAME} updated)"
    rf"|how long is {_NAME} supported"
    rf"|is {_SUBJECT} (?:using|compatible with) {_OBJECT}"
    rf"|(?:does|can|will|would) {_SUBJECT} (?:have|support|use|include|require|need|ship with|"
    rf"come with|run on|boot on|install on|work (?:on|with)|install (?:next to|alongside)) {_OBJECT}"
    r"(?: support| for (?:root|the desktop|disk encryption|secure boot))?"
    rf"|(?:does|can) {_SUBJECT} (?:install (?:software|packages) from {_OBJECT}|use {_OBJECT} or something else"
    r"|verify (?:the )?packages(?: it downloads)?|block incoming connections|get updates(?: on a schedule)?"
    r"|backport fixes(?: to (?:old|previous|older) releases)?|require its own key for secure boot)"
    rf"|{_WHAT} {_OBJECT} (?:does {_SUBJECT} (?:use|have|support|need|require|ship with|come with|install on)"
    rf"|(?:ships|comes|is included) with {_SUBJECT}|is {_SUBJECT} (?:using|built for)|can i get for {_NAME})"
    rf"|{_WHAT} does {_SUBJECT} (?:use (?:for|to manage) (?:packages|software|{_SUBJECT_OF})"
    r"|offer for (?:backup|system recovery)|encrypt(?: during installation)?)"
    rf"|(?:is|are) {_OBJECT} (?:optional|standard|enabled|included|available|supported|on|installed|used|checked)"
    rf"{_DEFAULT} (?:on|in|with|for) {_NAME}"
    rf"|is {_OBJECT} part of {_ARTICLE}(?:normal |standard )?{_NAME} install(?:ation)?"
    rf"|is {_OBJECT} on {_NAME} {_ARTICLE}{_SUBJECT_OF}"
    rf"|does {_SUBJECT_OF} work (?:on|with) {_NAME}"
    rf"|{_WHAT} is (?:the )?{_SUBJECT_OF} (?:on|of|for|in) {_NAME}"
    rf"|are package downloads checked on {_NAME}"
    rf"|what happens to (?:the|my) (?:target )?disk when i install {_NAME}"
    rf"|who (?:makes|made|built|created|builds|maintains|develops|owns|is behind|is responsible for developing) {_SUBJECT}"
    rf"|is the (?:source )?code of {_NAME} (?:open source|proprietary)"
    rf"|{_WHAT} licen[cs]e is {_SUBJECT} (?:under|released under)"
    rf"|is there {_ARTICLE}(?:{_HELP}|long term support)(?: (?:for|on) {_SUBJECT})?"
    rf"|where (?:is|can i (?:get|find)) {_ARTICLE}{_HELP}(?: (?:for|on|with) {_SUBJECT})?"
    rf"|where (?:do|can|should) i (?:report|file|submit) {_ARTICLE}(?:bugs?|issues?|bug reports?)"
    rf"(?: (?:in|for|on) {_SUBJECT})?"
)
_NAMED = re.compile(rf"\b{_NAME}\b")
_END = re.compile(rf"{_DEFAULT}$")

# The first two facts identify the distribution and its release policy.
# Each expression selects just the related fact below those two.
_TOPICS = tuple(re.compile(rf"\b(?:{subject})\b") for subject in (
    r"packages?|pkm|apt|rpm|pacman|software manager|signatures?|checksums?|deb|repository|aur",
    r"flatpaks?|snaps?|snapd|aur|arch user repository|appimages?|(?:package|software) repository",
    r"desktop|gnome|kde|wayland|x11|init|systemd|service manager",
    r"32 bit|processors?|cpu|architecture|arm(?:64)?|aarch64|raspberry pi|uefi",
    r"file ?system|ext4|btrfs|raid|windows|target disk|disk when",
    r"firefox|thunderbird|browser|e?mail",
    r"office|libreoffice",
    r"firewall|nftables|incoming connections",
    r"encrypt(?:ion)?|luks",
    r"secure boot",
    r"chronicle|backups?|restore points?|recovery|snapshots?",
    r"who|licen[cs]e|open source|proprietary|source code",
    r"forum|help|(?:get|find) support|manual|documentation|bugs?|issues?|report",
))


def _question(typed: str, behind_talk: bool) -> str:
    if not typed or len(typed) > 256:
        return ""
    text = " ".join(typed.casefold().replace("’", "'").replace("-", " ").split()).rstrip("?.! ")
    text = re.sub(r"^who's ", "who is ", text)
    text = re.sub(r"^what's ", "what is ", text)
    if behind_talk and not _NAMED.search(text):
        return ""
    return text if _FORMS.fullmatch(_END.sub("", text)) else ""


def asks_of_the_distribution(typed: str, *, behind_talk: bool = False) -> bool:
    """A standalone question can name the distribution by 'it' or 'this'."""
    return bool(_question(typed, behind_talk))


def told_to_the_model(typed: str, *, behind_talk: bool = False) -> str | None:
    """Only the default installation is described. Live readings remain separate."""
    question = _question(typed, behind_talk)
    if not question:
        return None
    facts = [fact for fact, _ in FACTS[:2]]
    facts.extend(fact for match, (fact, _) in zip(_TOPICS, FACTS[2:], strict=True)
                 if match.search(question))
    return "\n".join((*facts, "Do not guess anything these facts do not say."))
