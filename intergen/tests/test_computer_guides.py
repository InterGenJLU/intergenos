# SPDX-License-Identifier: GPL-3.0-or-later
"""Check computer guides, nearby questions and credential prompts."""
import json
from pathlib import Path
import re

import pytest

from intergen.howto import HowtoCorpus


DATA = Path(__file__).parents[1] / "data" / "howto"


@pytest.mark.parametrize("domain", ["files", "hardware", "media", "display", "networking", "system"])
def test_secrets_are_not_command_arguments(domain):
    rows = json.loads((DATA / f"{domain}.json").read_text(encoding="utf-8"))
    bad = []
    for row in rows:
        examples = re.findall(r"`([^`]+)`", row["answer"].replace("```", "`"))
        examples.append((row.get("action") or {}).get("command", ""))
        for example in examples:
            for line in example.splitlines():
                argv = line.partition("#")[0].strip()
                if re.search(r"\bnmcli\b.*\bwifi connect\b", argv):
                    if not re.fullmatch(r'nmcli --ask device wifi connect "NAME"', argv):
                        bad.append(row["id"])
                elif re.search(r"(?i)(?:^|\s)(?:--?(?:password|passphrase|token|api-key|secret)|"
                               r"(?:password|passphrase|token|psk|secret|api_key)=)(?:\S|\s+\S)", argv):
                    bad.append(row["id"])
    assert not bad, bad


# Similar requests for other tasks must stay off these guides.
BACKUP = (
    "how do i update chronicle",
    "how do i set an alarm for every hour",
    "where can i find my downloads",
    "how do i restore a package",
    "how can i undo a kernel upgrade",
    "how do i schedule a meeting",
    "how do i back up my phone contacts",
    "when did i last update the computer",
    "how do i restore my browser tabs",
    "how do i change the time zone",
)
SHARE = (
    "how do i share my wifi password",
    "how do i share my screen",
    "how do i share a printer",
    "how do i make a private folder",
    "why is my internet so slow",
    "how do i use an nfs share",
    "how do i create a folder",
    "how do i stop sharing my screen",
    "how do i change the resolution of my tv",
    "how do i move a folder",
)
AUDIO = (
    "how do i change my alert sound",
    "why is the laptop fan so loud",
    "how do i show my screen in a video call",
    "how do i mute my microphone",
    "how do i change my keyboard input source",
    "where can i watch videos",
    "how do i adjust screen brightness",
    "how do i open an audio file",
    "why is my monitor blank",
    "can i record my screen",
)
DISPLAY = (
    "how do i pair a bluetooth keyboard",
    "how do i set a wake up alarm",
    "how do i print a page",
    "what is the charge on my laptop",
    "how do i connect a printer",
    "how do i set the sound output",
    "what does a disk do",
    "how do i take a screenshot",
    "how do i show hidden folders",
    "how do i switch off my laptop",
)
PAPER = (
    "what printers are installed",
    "how do i find a network printer",
    "how do i scan for viruses",
    "how do i scan a qr code",
    "how do i scan for wifi networks",
    "how do i save a web page to pdf",
    "how do i share my printer",
    "how do i print a test page",
    "how do i open a pdf file",
    "how do i make a video call",
)
FILES = (
    "how do i unzip a file",
    "how do i empty the trash",
    "how do i delete a user",
    "how do i get a deleted document back",
    "how do i set a home page",
    "how do i join a hidden network",
    "how do i create a folder",
    "how do i check my disk space",
    "how do i change my wallpaper",
    "how do i list installed packages",
)
WIRELESS = (
    "how do i pair a wireless mouse",
    "how do i add a wireless printer",
    "how do i share the wifi password",
    "how do i change my router password",
    "how do i connect a bluetooth keyboard",
    "what is my ip address",
    "how do i set up a vpn",
    "where are my network shares",
    "can i use my laptop as a hotspot",
    "how do i change the name of my computer",
)

# Each case names the expected guide and a detail needed to answer the question.
CASES = [
    ("system-backup-schedule", "user_data_paths", BACKUP,
     "how do i choose what chronicle saves and set the time"),
    ("system-restore-documents", "single file", BACKUP,
     "how do i put an old copy of a photo back"),
    ("system-backup-location", "ChronicleBackups", BACKUP,
     "where on the external drive are my chronicle backups"),
    ("hw-automatic-sleep", "On Battery Power", DISPLAY,
     "how do i make my laptop sleep sooner on battery"),
    ("net-browse-share", "smb://", SHARE,
     "how do i get into a shared folder on another computer"),
    ("net-share-one-folder", "valid users", SHARE,
     "how can i give my other pc access to just one folder"),
    ("net-tv-folder", "Mirror", SHARE,
     "where do i pick which folder the tv can see"),
    ("net-hidden-wifi", "hidden network", WIRELESS,
     "how do i join wifi if its name doesnt show"),
    ("hw-why-is-there-no-sound", "Output Device", AUDIO,
     "my laptop speakers have gone quiet"),
    ("hw-my-microphone-isn-t-working", "Input Volume", AUDIO,
     "why cant the people in my meeting hear me"),
    ("hw-how-do-i-change-my-audio-output-device", "Output Device", AUDIO,
     "how do i get sound out of my monitor instead"),
    ("hw-my-webcam-isn-t-working", "Camera Access", AUDIO,
     "how do i let people see me on a video call"),
    ("disp-my-second-monitor-isn-t-detected", "cable", DISPLAY,
     "why is the screen on my tv blank over hdmi"),
    ("disp-how-do-i-turn-on-night-light", "warmer", DISPLAY,
     "what does night light do to the screen"),
    ("hw-scan-pages", "Document Scanner", PAPER,
     "how can i get a page from my scanner onto the computer"),
    ("net-print-queue", "lpstat -o", PAPER,
     "why are my print jobs sitting there"),
    ("hw-import-pictures", "Ctrl+C", PAPER,
     "how do i bring pictures over from my phone"),
    ("hw-sound-input", "Input Device", AUDIO,
     "what is an input device in sound"),
    ("hw-eject-drive", "Eject", FILES,
     "where is the eject button for my flash drive"),
    ("disk-mount-meaning", "lsblk", FILES,
     "what does it mean to mount a disk"),
    ("files-hidden-items", "Ctrl+H", FILES,
     "how do i see files that start with a dot"),
    ("files-home-directory", "Home", FILES,
     "what is the home folder for"),
    ("files-trash-meaning", "Restore From Trash", FILES,
     "where do the things i delete go"),
    ("files-zip-meaning", "Extract", FILES,
     "what is a zip file used for"),
    ("disk-how-big-is-this-folder", "Properties", FILES,
     "how do i find out how much room a folder uses"),
    ("net-wifi-connect", "Wi-Fi", WIRELESS,
     "how can i get back on my home wifi"),
    ("hw-how-do-i-connect-my-bluetooth-headphones", "gnome-control-center bluetooth", AUDIO,
     "what is bluetooth pairing for"),
    ("net-wifi-pages-wont-load", "portal", WIRELESS,
     "why is wifi conected but nothing loads"),
]


@pytest.fixture(scope="module")
def corpus():
    return HowtoCorpus(data_dir=DATA, embedder=None)


@pytest.mark.parametrize("key, detail, neighbours, question", CASES, ids=[c[0] for c in CASES])
def test_computer_guide(corpus, key, detail, neighbours, question):
    match, score = corpus.retrieve(question)
    assert match and match.id == key, (question, match and match.id, score)
    assert detail.casefold() in match.answer.casefold()
    for other in neighbours:
        answer, _ = corpus.retrieve(other)
        assert answer is None or answer.id != key, other


def test_restore_preview_comes_before_recovery(corpus):
    guide, _ = corpus.retrieve("how do I restore an old copy of a picture")
    assert guide and guide.id == "system-restore-documents"
    assert guide.answer.index("--dry-run") < guide.answer.index("--mode beside")
    assert "all the files" in guide.answer and "single file" in guide.answer
    assert "--yes" not in guide.answer


def test_schedule_distinguishes_the_app_from_system_settings(corpus):
    guide, _ = corpus.retrieve("how do I choose which folders get backed up and how often")
    assert guide and guide.id == "system-backup-schedule"
    for fact in ("every hour", "user_data_paths", "exclude_globs", "chronicle-userdata.timer"):
        assert fact in guide.answer
    assert "chronicle schedule" not in guide.answer


@pytest.mark.parametrize("key, required, misleading", [
    ("files-open", ("default app", "Open With…", "usually"), "a PDF in **Document Viewer**"),
    ("hw-keyboard-or-mouse-not-working",
     ("keyboard still works", "Bluetooth", "USB", "Ctrl+C"), "No new line at all points to"),
    ("net-internet-not-working",
     ("may be having trouble", "last known state"), "the trouble is the router"),
])
def test_guides_distinguish_possibilities_from_certainties(key, required, misleading):
    from intergen.tests.howto_content_helpers import answer

    text = answer(key)
    assert misleading not in text
    for phrase in required:
        assert phrase in text
