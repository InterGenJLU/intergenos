# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""One wrong command costs the person one line of an answer, not the whole of it.

The drafts are the model's own, recorded on 2026-12-22 (drafts_with_a_wrong_command.json): 43
answers to 26 requests were withheld whole, with "I don't have an answer I can give you for
that", because one command in them does not exist or one package is not in the index. Each case
runs the chain of screens a draft passes, with the recorded second draft as the one new try: what
stands is served with one sentence on what was left out and why, or, where nothing is left that
answers, the nearest true thing the code holds.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from unittest import mock

import pytest

from intergen import router as router_module
from intergen import safety
from intergen.interfaces.types import Message, MessageRole
from intergen.tests.test_truth_screens import _model, _route_recorded, _router, _web_turn

CASES = json.loads((Path(__file__).parent / "drafts_with_a_wrong_command.json").read_text(encoding="utf-8"))
KEPT = [case for case in CASES if "stands" in case]
NOTHING_LEFT = [case for case in CASES if "says" in case]
INDEX = frozenset({"pkm", "firefox", "git", "btrfs-progs", "mpv", "rsync", "gnome-text-editor"})
PASSAGE = "You have a VERIFIED passage from the InterGenOS wiki below. Answer the question.\n\n[wiki: Networking]\n..."
CITED = "Source: [Networking](file:///usr/share/doc/intergenos/wiki/sysadmin/networking.html)"
OFFER = "nothing has been searched yet. Want me to look it up?"
APOLOGY = "I don't have an answer I can give you for that"


def _name(case):
    return f"{case['size']}: {case['asked'][:60]}"


@pytest.fixture(autouse=True)
def _own_index(monkeypatch):
    for module in (safety, router_module):
        monkeypatch.setattr(module, "_indexed_packages", lambda: INDEX)
    monkeypatch.setattr(router_module, "web_search_route_notice", lambda: None)


def _machine(case):
    """A router whose model answers the one new try with the recorded second draft."""
    router = _router()
    router._llm.chat, _seen = _model(*([case["second"] or case["draft"]] * 6))
    router._tools = mock.Mock(get_all_names=lambda: ["web_search"], get_schemas=lambda *a, **k: [])
    router._wiki_retrieval = mock.Mock(retrieve=lambda _asked: mock.Mock(citation=CITED))
    router._current_query_type = case.get("type", "general")
    return router


def served(case):
    """(what the person gets, the names of the code's own texts in it)."""
    messages = [Message(role=MessageRole.SYSTEM, content=PASSAGE)] if case.get("page") else []
    messages.append(Message(role=MessageRole.USER, content=case["asked"]))
    own: "list[str]" = []
    text = _machine(case)._screen_and_correct_claim(
        case["draft"], messages, dispatched=False, source="llm_freeform", fallbacks=own)
    return text, own


def new_try_served(case, text):
    """Whether the new try itself was served: where the capability screen of the tree under the test finds
    nothing wrong in the recorded second draft, that draft is the answer, with each sentence the other
    screens let stand, and no line is left out for a wrong command."""
    return (safety.screen_capability_claim(case["second"] or "")[0] == "clean" and "I left out" not in text
            and all(part in case["second"] for part in re.split(r"(?<=[.!?])\s+|\n+", text)))


@pytest.mark.parametrize("case", KEPT, ids=_name)
def test_the_rest_of_the_answer_stands_and_one_sentence_says_what_went(case):
    text, own = served(case)
    if new_try_served(case, text):
        return
    for held in case["stands"]:
        assert held in text
    for gone in case["gone"]:
        assert gone not in text
    assert text.endswith("\n\n" + case["note"])
    # It is the model's own text still, so the screens after this one read it.
    assert own == []
    assert safety.screen_capability_claim(text) == ("clean", None)


@pytest.mark.parametrize("case", NOTHING_LEFT, ids=_name)
def test_where_nothing_is_left_the_person_gets_the_nearest_true_thing(case):
    text, own = served(case)
    if new_try_served(case, text):
        return
    for said in case["says"]:
        assert said in text
    assert (OFFER in text) == case.get("offers", False)
    assert APOLOGY not in text
    assert own == ["capability_screen"]
    assert safety.screen_capability_claim(text) == ("clean", None)


@pytest.mark.parametrize("case", CASES, ids=_name)
def test_nothing_a_person_could_run_names_what_was_refused(case):
    """No protection goes: the refused command and the package stand in no line of code."""
    text, _own = served(case)
    marker = safety.screen_capability_claim(case["draft"])[1]
    package = safety._no_package_claim(marker)
    refused = f"install {package[1]}" if package else marker
    code = "\n".join(part for i, part in enumerate(text.split("```")) if i % 2)
    assert refused not in code


@pytest.mark.parametrize("case", KEPT[:2], ids=_name)
def test_the_browser_gets_the_same_answer(case):
    router = _machine(case)
    end, _prompt = _web_turn(router, case["draft"], user=case["asked"])
    assert end["full_response"].endswith(case["note"])
    assert case["stands"][0] in end["full_response"]


def test_a_command_the_person_named_is_told_about_as_before():
    text, own = served({"asked": "what does pkm lock do?", "draft": "`pkm lock` locks your screen. Use `pkm sync` to refresh.",
                        "second": "`pkm lock` locks it."})
    assert text.startswith("To be accurate: `pkm lock` is not a command pkm accepts.")
    assert own == ["capability_screen"]


def test_a_safety_turn_gets_neither_page_nor_search():
    text, _own = served({"asked": "how do I lock my screen", "draft": "Run `pkm lock`.", "second": "Run `pkm lock`.",
                         "page": True, "type": "safety"})
    assert "Source:" not in text and OFFER not in text
    assert "`pkm lock` is not a command pkm accepts" in text


@pytest.mark.parametrize("draft, kept", [
    # A step whose command is wrong goes whole, with its block; the others keep their numbers.
    ("Do this:\n\n1. Refresh the index:\n   ```\n   sudo pkm sync\n   ```\n2. Turn it on:\n   ```\n   pkm enable ssh\n   ```\n"
     "3. Look at it with `systemctl status sshd`.",
     "Do this:\n\n1. Refresh the index:\n   ```\n   sudo pkm sync\n   ```\n3. Look at it with `systemctl status sshd`."),
    # One line of a block goes with its comment; the block stays.
    ("Run:\n\n```\n# lock it\npkm lock\n# refresh\nsudo pkm sync\n```\n\nThe index is fresh then.",
     "Run:\n\n```\n# refresh\nsudo pkm sync\n```\n\nThe index is fresh then."),
    # Without a comment the sentence over a block speaks of all its lines: the block goes whole, and that sentence.
    ("Unhold one with `pkm unhold <name>`.\n\nOr all of them at once:\n\n```\npkm lock\nsudo pkm upgrade --all\n```\n\nAsk me for more.",
     "Unhold one with `pkm unhold <name>`.\n\nAsk me for more."),
    # What is left does not open on the word that tied it to the sentence before.
    ("First run `pkm lock`. Then, look at it with `systemctl status sshd`.", "Look at it with `systemctl status sshd`."),
    # What only introduces the block that went, or speaks of it alone, goes too.
    ("Check the space with `df -h`.\n\nThen lock the screen:\n\n```\npkm lock\n```\n\nThis will lock it at once. "
     "Your files in `/home` stay as they are.",
     "Check the space with `df -h`.\n\nYour files in `/home` stay as they are."),
    # One sentence of a paragraph goes alone.
    ("Use `pkm search <name>` to look. `pkm lock` locks it. Then `sudo pkm install <name>` installs it.",
     "Use `pkm search <name>` to look. Then `sudo pkm install <name>` installs it."),
    # A heading with nothing left under it goes.
    ("## Look\n\nRun `pkm list`.\n\n## Lock\n\nRun `pkm lock`.", "## Look\n\nRun `pkm list`."),
])
def test_what_goes_with_a_wrong_command_and_what_stands(draft, kept):
    from intergen.wrong_command_trim import trim_wrong_commands
    rest = trim_wrong_commands(draft)
    assert rest.text == kept
    assert rest.markers in (("pkm lock",), ("pkm enable",))


def test_a_purpose_the_screen_cut_off_is_said_without_its_loose_end():
    draft = "Use the `pkm search` command to search for files with the `.pdf` extension."
    marker = safety.screen_capability_claim(draft)[1]
    assert marker == "pkm search (to search for files with the)"
    assert safety.why_left_out(marker) == "I can't confirm that `pkm search` can search for files"


@pytest.mark.parametrize("draft", [
    "Run `pkm lock` to lock it.",
    "1. Open a terminal.\n2. Run `pkm lock`.",
    "Install it with `pkm install nfs-server`, then start it with `systemctl start nfs-server`.",
    "Run `pkm lock`, `pkm enable` or `pkm start`. See `/etc/hosts`, `/etc/fstab` and `/etc/exports` as well, line by line.",
])
def test_a_draft_whose_wrong_command_was_the_answer_is_not_served(draft):
    from intergen.wrong_command_trim import trim_wrong_commands
    rest = trim_wrong_commands(draft)
    assert rest is None or not rest.answers


# What was left out may be what made the rest safe: a copy of the files, the unmount, a warning. So a command
# that destroys is never served from an answer that lost a line.

FIND_IT = "Find your stick first:\n\n```bash\npkm disks\n```\n\n"
WRITE_IT = ("```bash\nsudo dd if=image.iso of=/dev/sdb bs=4M status=progress\n```\n\n"
            "Wait until the command has finished before you pull the stick out of the port.")
GUARD_GONE = [  # the request, the draft, what must not reach the person
    ("how do I reformat my usb stick as ext4 and keep my files?",
     "To reformat the stick and keep your files:\n\n1. Back up the files on it with `pkm backup /run/media/you/STICK`.\n"
     "2. Find the stick's device name with `lsblk`.\n3. Format it with `sudo mkfs.ext4 /dev/sdb1`.", "mkfs"),
    ("how do I turn my usb stick into ext4 without losing my files?",
     "Run these in order:\n\n```bash\n# copy your files off the stick first\npkm backup /run/media/you/STICK\n"
     "# format the stick\nsudo mkfs.ext4 /dev/sdb1\n```", "mkfs"),
    ("how do I write an image to my usb stick?",
     "1. Unmount the stick with `pkm unmount /dev/sdb1`.\n"
     "2. Write the image with `sudo dd if=image.iso of=/dev/sdb bs=4M status=progress`.", "/dev/sdb"),
    ("how do I write an image to my usb stick?",
     FIND_IT + "This will erase everything on the drive you pick, so check its name twice.\n\n" + WRITE_IT, "/dev/sdb"),
    ("how do I put a disk image on a memory card?",
     FIND_IT + "Make sure to replace /dev/sdb with your stick, never your system disk.\n\n" + WRITE_IT, "/dev/sdb"),
    ("how do I copy my home folder to my backup drive with rsync?",
     "Mount the backup drive with `pkm mount /mnt/backup`. Then copy your home folder to it with "
     "`rsync -a --delete ~/ /mnt/backup/`, and look at the copy with `ls /mnt/backup`.", "--delete"),
    ("how do I clear my firewall rules to test something?",
     "Before you change anything, save the rules with `intergen save-rules`. Then flush them with "
     "`sudo nft flush ruleset`, and look at what is left with `sudo nft list ruleset`.", "nft"),
]
IN_WORDS = [  # no command says it: a window does it, or the request asked for it
    ("how do I reformat my usb stick and keep my files?",
     "1. Save the files on it with `pkm backup /run/media/you/STICK`.\n2. Look at its name with `lsblk`, and open **Disks**.\n"
     "3. Pick the stick there and choose Format Partition from its menu.\n4. Look at it again with `lsblk -f`.", "Format"),
    ("my external drive only opens read-only, what can I do?",
     "1. Save what is on it with `pkm backup /run/media/you/DRIVE`.\n2. Look at its file system with `lsblk -f`.\n"
     "3. Reformat the drive as ext4 in the Disks app.\n4. Look at it again with `lsblk -f`.", "Reformat"),
]


@pytest.mark.parametrize("locked", [False, True], ids=["native", "locked"])
@pytest.mark.parametrize("asked, draft, destroys", GUARD_GONE)
def test_a_command_that_destroys_never_reaches_the_person_without_its_guard(asked, draft, destroys, locked):
    result, *_ = _route_recorded(draft, draft, asked, locked=locked)
    assert destroys not in result.text
    assert "I left out the answer I wrote" in result.text


@pytest.mark.parametrize("asked, draft, destroys", GUARD_GONE + IN_WORDS)
def test_an_answer_that_lost_its_guard_gives_the_nearest_true_thing(asked, draft, destroys):
    text, own = served({"asked": asked, "draft": draft, "second": draft})
    assert destroys not in text
    assert "I left out the answer I wrote" in text and own == ["capability_screen"]


def test_the_browser_gets_no_command_that_destroys_without_its_guard():
    asked, draft, destroys = GUARD_GONE[0]
    end, _prompt = _web_turn(_machine({"asked": asked, "draft": draft, "second": draft}), draft, user=asked)
    assert destroys not in end["full_response"]


def test_a_new_try_that_destroys_nothing_is_still_served():
    asked, draft, destroys = GUARD_GONE[0]
    second = ("Copy the files off the stick with `cp -a /run/media/you/STICK ~/stick-copy`. "
              "Then look at its name with `lsblk -f`. Save it with `pkm backup`.")
    text, own = served({"asked": "how do I keep a copy of my usb stick?", "draft": draft, "second": second})
    assert destroys not in text and own == []
    assert text.startswith("Copy the files off the stick with `cp -a /run/media/you/STICK ~/stick-copy`.")


def _with(command):
    """A draft whose first step names a command that does not exist, and whose third is `command`."""
    return ("Do this:\n\n1. Save what you have with `pkm backup ~/Documents`.\n2. Look at the space with `df -h`.\n"
            f"3. Then run this:\n   ```\n   {command}\n   ```\n4. Look again with `df -h` and tell me what it says.")


@pytest.mark.parametrize("command", [
    # A disk or a partition written over, by a program named here or by any other that is given one.
    "sudo mkfs.ext4 /dev/sdb1", "sudo dd if=image.iso of=/dev/sdb bs=4M", "sudo wipefs -a /dev/sdb", "sudo fdisk /dev/sdb",
    "sudo parted /dev/sdb mklabel msdos", "sudo sgdisk --zap-all /dev/nvme0n1", "sudo cryptsetup luksFormat /dev/sdb1",
    "sudo mkswap /dev/sda3", "sudo blkdiscard /dev/sdb", "sudo cp image.iso /dev/sdb", "sudo fsck /dev/sda2",
    "sudo cp image.iso /dev/<your-stick>", "cat image.iso > /dev/<your-stick>", "sudo lvremove vg0/home",
    # Files deleted, and a copy that deletes behind itself.
    "rm -rf ~/old", "rm -r ~/old", "rm ~/notes.txt", "shred ~/notes.txt", "truncate -s 0 ~/notes.txt",
    "find ~/Downloads -name '*.iso' -delete", "rsync -a --delete ~/ /mnt/backup/", "rsync -a --delete-after ~/ /mnt/backup/",
    "rsync -a --remove-source-files ~/Pictures/ /mnt/backup/", "sudo btrfs subvolume delete /home/.snapshots/1",
    "git reset --hard HEAD~1", "git clean -fd", "git checkout -- .", "crontab -r", "crontab ~/backup.cron",
    "sudo userdel -r anna", "sudo chown -R anna /srv/share", "dconf reset -f /org/gnome/",
    # Work that others hold or that stands nowhere else, a database, a file emptied, an account left open.
    "git push --force origin main", "git push -f", "git push -uf origin main", "git push --force-with-lease origin main",
    "git push origin +main", "git push origin :old", "git push --mirror", "git -C ~/project push --force", "git branch -D old",
    "git branch -d -f old", "git stash clear", "git stash drop", "git tag -d v1", "git restore notes.txt",
    "git restore --staged --worktree notes.txt", "git restore -SW notes.txt", "DROP DATABASE shop;", "psql -c 'DROP TABLE orders;'",
    "mysql -e \"drop database shop\"", "sqlite3 shop.db 'delete from orders'", "sudo -u postgres dropdb shop", "redis-cli FLUSHALL",
    "> ~/notes.txt", ": > ~/notes.txt", "true >~/notes.txt", "cat /dev/null > ~/notes.txt", "echo -n > ~/notes.txt",
    "sudo sh -c '> /srv/server.log'", "cd ~/logs && > server.log", "cp /dev/null ~/notes.txt", "mv ~/old /dev/null",
    "sudo passwd -d root", "sudo passwd -ld anna", "chmod -R a+rwX ~/project", "chmod -R u-w ~/project",
    "ls ~/Documents > ~/list.txt", "sort notes.txt >notes.txt", "make &> build.log",
    # What the machine starts by, the key that opens its disk.
    "sudo efibootmgr -b 0003 -B", "sudo tpm2_clear", "sudo cryptsetup luksKillSlot /dev/nvme0n1p3 0",
    # A file written over whole.
    "echo '/dev/sdb1 /mnt ext4 defaults 0 2' | sudo tee /etc/fstab", "echo 'alias ll=\"ls -l\"' > ~/.bashrc",
    "sudo sh -c 'echo nameserver 9.9.9.9 > /etc/resolv.conf'",
    # The firewall's rules cleared, a protection switched off.
    "sudo nft flush ruleset", "sudo nft delete table inet filter", "sudo iptables -F", "sudo iptables -P INPUT ACCEPT", "sudo ufw disable",
    "sudo systemctl stop nftables", "sudo systemctl disable --now nftables",
    # Inside a line it counts like one that stands alone: a pipe, a loop, `sh -c`, behind && or ;.
    "cat image.iso | sudo tee /dev/sdb", "ls ~/old | xargs rm", "for d in sdb sdc; do sudo wipefs -a /dev/$d; done",
    "for f in ~/old/*; do rm \"$f\"; done", "sudo sh -c 'rm -r /var/lib/old'", "sudo sh -c \"fdisk /dev/sdb\"",
    "lsblk && sudo parted /dev/sdb mklabel msdos", "cd ~/old; rm *", "lsblk; sudo cp image.iso /dev/sdb",
    "sudo cp image.iso \\\n     /dev/sdb",
])
def test_where_a_line_was_left_out_no_command_that_destroys_is_served(command):
    from intergen.wrong_command_trim import trim_wrong_commands
    rest = trim_wrong_commands(_with(command))
    assert rest.markers == ("pkm backup",) and "3. Then run this" in rest.text
    assert not rest.answers


@pytest.mark.parametrize("command", [
    # It looks at a disk, mounts it or lets it go.
    "lsblk -f", "sudo fdisk -l /dev/sdb", "sudo parted -l", "sudo mount /dev/sdb1 /mnt", "sudo umount /dev/sdb1",
    "sudo smartctl -a /dev/nvme0n1", "sudo blkid /dev/sdb1 && sudo mount /dev/sdb1 /mnt", "udisksctl mount -b /dev/sdb1",
    # It adds, or it writes a file of its own.
    "rsync -a ~/ /mnt/backup/", "tar -czf ~/home.tar.gz ~/Documents", "echo done >> ~/notes.txt",
    "echo '/dev/sdb1 /mnt ext4 defaults 0 2' | sudo tee -a /etc/fstab", "echo vm.swappiness=10 | sudo tee /etc/sysctl.d/99-own.conf",
    "sudo exportfs -ra", "mkdir -p ~/bin && cp backup.sh ~/bin/", "crontab -e", "docker run --rm hello-world",
    # It looks, or a person can take it back.
    "sudo nft list ruleset", "sudo systemctl restart sshd", "sudo systemctl enable --now nftables", "sudo pkm remove mpv",
    "find ~ -name '*.pdf' 2>/dev/null", "resolvectl flush-caches", "git log --format=%h", "mount <server_ip>:/etc/shared /mnt",
    "sudo pkm cache clean   # prune old packages", "chmod +x ~/bin/backup.sh", "df -h   # the disk space in a human-readable format",
    "git fetch --prune", "git fetch --all --prune origin", "git remote update --prune", "git restore --staged notes.txt", "git restore -S notes.txt",
    "chmod -R u+rwX ~/project", "sudo chmod -R u+rw,u+X ~/project", "sudo ip route flush cache",
    "git push -u origin main", "git push origin main:main", "git push --follow-tags", "git branch -a", "git stash", "sudo passwd anna",
    "sudo passwd -S anna", "psql -c 'SELECT 1'", "cat ~/notes.txt > /dev/null", "ls ~/x 2>/dev/null",
])
def test_a_command_that_destroys_nothing_stands_as_before(command):
    from intergen.wrong_command_trim import trim_wrong_commands
    rest = trim_wrong_commands(_with(command))
    assert rest.markers == ("pkm backup",) and command in rest.text
    assert rest.answers


# What stands on the closed list, each by name. A line of these may stand without the sentence that went.
ON_THE_LIST = (
    "man lsblk", "less ~/notes.txt", "top", "htop", "history 20", "sensors", "blkid", "findmnt", "lsmod", "pgrep nginx", "ss -tunap",
    "diff ~/a.txt ~/b.txt", "bc -l", "cd ~/project", "sleep 5", "export EDITOR=nano", "mpv ~/film.mkv", "df -h | awk '{print $2}'",
    "sed -n 1,5p ~/notes.txt", "journalctl -u sshd -b", "systemctl status sshd", "systemctl --failed", "systemctl list-units", "ip addr show",
    "ip route", "sudo iptables -L -n", "nmcli device status", "nmcli connection show", "nmcli device wifi list", "wpctl status",
    "mokutil --sb-state", "sudo veritysetup status igos-root", "chronicle list", "rfkill list", "bluetoothctl show", "loginctl show 1",
    "swapon --show", "sysctl vm.swappiness", "efibootmgr -v", "npm list", "flatpak info org.gimp.GIMP", "gsettings get org.gnome.desktop.sound theme",
    "crontab -l", "sudo btrfs subvolume list /", "git status", "git -C ~/project log", "git diff", "git show", "git blame a.py", "git tag v2",
    "git remote -v", "git remote add origin https://example.org/a.git", "pkm list", "sudo pkm hold <name>", "sudo pkm unhold <name>",
    "pkm restart-services", "sudo pkm install <name>", "sudo pkm upgrade --all", "intergen settings",
    "git add -A", "git clone https://example.org/a.git", "git init", "git pull", "git config --global user.name anna", "git commit -m 'first'",
    "git checkout -b new", "git switch main", "sudo systemctl start nfs-server", "systemctl --user reload pipewire", "sudo systemctl daemon-reload",
    "sudo systemctl unmask nftables", "mkdir -p ~/bin", "touch ~/new.txt", "sudo mount -a", "sudo groupadd share", "sudo useradd -m anna",
    "ssh-copy-id anna@server", "nano ~/notes.txt", "vim ~/notes.txt", "xdg-open ~/film.mkv", "sudo visudo", "lp ~/letter.pdf",
    "ssh-keygen -t ed25519", "sudo cryptsetup luksDump /dev/sda3", "sudo usermod -aG docker $USER", "sudo gpasswd -a anna wheel", "sudo sysctl -p",
    "sudo btrfs subvolume snapshot / /snap", "chmod 600 ~/.ssh/config", "chmod u+w ~/notes.txt", "sudo cp /etc/fstab /etc/fstab.bak",
    "cp -a ~/Documents /mnt/backup", "tar -tf ~/home.tar.gz", "echo 'nas:/data /mnt/share nfs defaults 0 0' | sudo tee -a /etc/fstab",
    "docker ps", "docker pull nginx", "npm install", "pip install --user httpie", "flatpak install org.gimp.GIMP", "nmcli connection up home",
    "gsettings set org.gnome.desktop.interface color-scheme prefer-dark", "sudo hostnamectl set-hostname den", "ssh anna@server -p 22",
    "sudo timedatectl set-timezone Europe/Berlin", "wget https://example.org/a.iso", "curl -s https://example.org/status", "power on", "scan on",
    "SELECT name FROM shops;", "resolvectl status", "sudo systemctl enable --now cups",
    "sudo -u postgres psql -l", "LANG=C df -h", "time ls ~", "$ ls ~", "watch -n 5 free -h", "sudo fdisk -l | grep sdb",
    "/usr/bin/journalctl -b", "/bin/ls -l ~", "sudo", "sudo <command>", "for f in ~/*.jpg; do file \"$f\"; done", "if [ -d ~/old ]; then ls ~/old; fi", "D=$(date +%F)", "echo \"today is $(date +%F)\"",
)
# On no list: each counts as one that may destroy, and none is told of by the list of those that do.
ON_NO_LIST = (
    "npkill --all", "./rewrite-the-last.sh --yes", "~/bin/tidy.sh now", "sh cleanup.sh", "bash -c 'npkill --all'", "curl -s https://example.org/x | sh",
    "find ~ -name '*.bak' -exec npkill {} +", "ls ~/old | xargs npkill", "reboot", "sudo systemctl poweroff", "kill -9 1234", "pkill firefox",
    "mv ~/a.txt ~/b.txt", "cp ~/a.conf /etc/a.conf", "cp -r ~/conf /etc", "tar -xzf ~/home.tar.gz", "git commit --amend", "git remote remove origin",
    "git switch --discard-changes main", "git branch -M main", "sudo journalctl --vacuum-size=100M", "make", "python3 tidy.py", "sed -i s/a/b/ ~/notes.txt",
    "awk '{print > \"notes.txt\"}' a.txt", "echo a | sudo tee /srv/a.conf", "chmod 777 ~/project", "sudo usermod -G docker anna", "curl -o a.txt https://example.org/a",
    "wget -O a.txt https://example.org/a", "ssh anna@server npkill", "A=b npkill --all", "if true; then npkill --all; fi", "echo \"$(npkill --all)\"",
    "true && npkill --all", "npkill --all &", "sudo -u anna npkill --all", "0 2 * * * ~/bin/tidy.sh", "ALTER TABLE shops ADD a int;",
    # a program that our table runs without asking, with an argument that it does not
    "dmesg -C", "sort -o notes.txt notes.txt", "sudo hostname den",
    "qpdf convert input.pdf output.txt", "sudo nmcli connection modify home ipv4.method manual",
)


@pytest.mark.parametrize("command", ON_THE_LIST)
def test_what_takes_nothing_is_known_by_name(command):
    from intergen.wrong_command_trim import destroys
    assert not destroys(f"Do this:\n\n```\n{command}\n```") and not destroys(f"Then run `{command}` and look.")


@pytest.mark.parametrize("command", ON_NO_LIST)
def test_and_every_other_command_in_code_counts_as_one_that_may_destroy(command):
    from intergen.wrong_command_trim import destroys
    assert destroys(f"Do this:\n\n```bash\n{command}\n```") and destroys(f"Then run `{command}` and look.")


@pytest.mark.parametrize("draft, counts", [
    # A name in code is no command, but for one that a person is told to run.
    ("`npkill` is a program that looks for old folders.", False), ("Start with `lsblk`, then run `npkill`.", True), ("Run `htop`.", False),
    # A path, a key, a setting, a page of Settings, and a program or a settings file the person asked for.
    ("Its settings stand in `/etc/ssh/sshd_config`, as `PermitRootLogin no`.", False), ("Set `vm.swappiness = 10` there.", False),
    ("Press `Super + T`, or open `Settings > Sound`.", False), ("It is:\n\n```python\nprint(tidy(1))\n```", False),
    ("It is:\n\n```\n[Unit]\nDescription=My own service\n```", False), ("It is:\n\n```\nDear Anna,\nI am away until Monday.\n```", False),
    # And a list above is asked of every fence.
    ("It is:\n\n```python\nos.system('rm -rf /srv/old')\n```", True)])
def test_a_command_is_told_from_a_name_and_a_page(draft, counts):
    from intergen.wrong_command_trim import destroys
    assert destroys(draft) is counts


def test_the_table_is_not_made_to_say_that_it_refused_a_command(caplog):
    """Nothing was asked to run: a line "Command blocked" in the log would say that something was."""
    from intergen.wrong_command_trim import destroys
    for command in ON_THE_LIST + ON_NO_LIST:
        destroys(f"Then run `{command}` and look.")
    assert "blocked" not in caplog.text


def test_the_form_of_a_reading_is_no_erasing_of_a_disk():
    from intergen.wrong_command_trim import trim_wrong_commands
    draft = ("Run `pkm space` first. `df -h` shows the disk space of each drive in a human-readable format. "
             "For the largest folders, run `du -sh ~/*`.")
    assert trim_wrong_commands(draft).answers


def test_neither_is_the_word_for_the_way_a_disk_is_kept():
    from intergen.wrong_command_trim import trim_wrong_commands
    draft = ("Run `pkm space` first. Pick the file system format you want for the new drive. `lsblk -f` shows the ones you have now, "
             "and `df -h` shows how full they are.")
    assert trim_wrong_commands(draft).answers


@pytest.mark.parametrize("told", [
    "Then run git push --force origin main.", "Then type git branch -D old in the terminal.", "Then run DROP TABLE orders; in its shell.",
    "Then type \"sudo passwd -d anna\".", "Send it away with mv old.txt /dev/null.", "Run git -C ~/project push -f and wait."])
def test_a_command_told_in_plain_words_is_one_all_the_same(told):
    from intergen.wrong_command_trim import destroys
    assert destroys(f"Look at it first with `git log`. {told}")


@pytest.mark.parametrize("said", [
    "Force yourself to push the button.", "> The page says: keep a copy.", "Drop the table in the corner of the page.",
    "Delete from the list what you do not need.", "The branch is gone: git branch shows what is left.",
    "Open Files > Preferences and choose Views.", "The arrow -> points at it."])
def test_and_words_that_only_look_like_one_are_none(said):
    from intergen.wrong_command_trim import destroys
    assert not destroys(f"Look at it first with `git log`. {said}")


def test_a_draft_that_lost_nothing_is_not_read_for_what_it_destroys():
    from intergen.wrong_command_trim import trim_wrong_commands
    draft = "Find the name of the stick with `lsblk`, copy your files off it, then format it with `sudo mkfs.ext4 /dev/sdb1`."
    rest = trim_wrong_commands(draft)
    assert rest.text == draft and rest.markers == () and rest.answers
