# SPDX-License-Identifier: GPL-3.0-or-later
"""Each distribution statement is paired with evidence in this checkout."""
from pathlib import Path

import pytest

from intergen.class_routes import the_distribution as distro


ROOT = Path(distro.__file__).resolve().parents[2]


def test_the_sources_of_every_fact():
    evidence = [
        {
            "README.md": ["Based on LFS 13.0 / BLFS 13.0","Linux From Scratch"],
            "intergen/data/howto/intergenos.json": ["not based on Debian, Ubuntu, Fedora or Arch"],
        },
        {
            "docs/release-policy.md": ["curated rolling","latest release is the supported release","No release of either kind is published on a schedule","real hardware"],
        },
        {
            "docs/users/package-management.md": ["own package manager","PGP signature","release key"],
            "pkm/repo.py": ["pkg.get(\"sha256\")","hashlib.sha256()"],
        },
        {
            "docs/users/desktop-experience.md": ["Flatpak is not packaged","Snap daemon"],
            "intergen/data/howto/pkm.json": ["Arch User Repository (AUR)","its own package repository"],
        },
        {
            "installer/data/install-schema.yaml": ["GNOME desktop on Wayland","systemd"],
            "packages/core/systemd/package.yml": ["System and service manager"],
        },
        {
            "docs/getting-started.md": ["x86-64-v2","UEFI"],
            "scripts/chroot-enter.sh": ["-march=x86-64-v2"],
        },
        {
            "installer/frontend/gui/screens/disk.py": ["selected disk will be completely erased"],
            "installer/frontend/gui/state.py": ["fresh-install only"],
            "installer/backend/disks.py": ["mkfs.ext4 -L intergenos"],
        },
        {
            "packages/desktop/intergenos-basic-set/package.yml": ["firefox","thunderbird"],
            "packages/extra/firefox/package.yml": ["Firefox ESR"],
        },
        {
            "installer/data/install-schema.yaml": ["extra","LibreOffice"],
            "packages/extra/libreoffice/package.yml": ["name: libreoffice","tier: extra"],
        },
        {
            "packages/core/nftables/90-nftables.preset": ["enable nftables.service"],
            "packages/core/intergenos-firewall-defaults/nftables.conf": ["hook input priority filter; policy drop","established,related"],
        },
        {
            "docs/users/full-disk-encryption.md": ["opt-in","LUKS2","entire root filesystem","is not encrypted"],
        },
        {
            "docs/users/secure-boot-and-mok.md": ["Machine Owner Key","Enforcement requires UEFI Secure Boot","enrolled MOK"],
        },
        {
            "packages/desktop/intergenos-backup/package.yml": ["Chronicle","system disk","restore points","external POSIX"],
        },
        {
            "AUTHORS": ["Project lead and maintainer","InterGenJLU"],
            "README.md": ["GPL-3.0-or-later","own licenses"],
        },
        {
            "packages/desktop/intergenos-wiki/build.sh": ["/usr/share/doc/intergenos/wiki"],
            "CONTRIBUTING.md": ["https://github.com/InterGenJLU/intergenos/issues","SECURITY.md"],
        },
    ]
    assert len(distro.FACTS) == len(evidence) == 15
    for (fact, source), files in zip(distro.FACTS, evidence, strict=True):
        assert fact and source.split(", ") == list(files)
        for path, words in files.items():
            text = (ROOT / path).read_text(encoding="utf-8")
            for word in words:
                assert word in text, (fact, path, word)


@pytest.mark.parametrize("question, details", [
    ("Is this derived from Debian?", ()),
    ("Is this a rolling distribution?", ()),
    ("What package manager does this OS have?", ("SHA-256",)),
    ("Does it use Flatpak?", ("Flatpak",)),
    ("What desktop does this system use?", ("Wayland",)),
    ("Which processors does it support?", ("x86-64-v2",)),
    ("What filesystem does this OS use?", ("ext4",)),
    ("Does this OS ship with a browser and office suite?", ("Firefox", "LibreOffice")),
    ("Does this have an active firewall by default?", ("nftables",)),
    ("Is disk encryption optional on InterGenOS?", ("LUKS",)),
    ("Does it support Secure Boot?", ("enrollment",)),
    ("What backup tool comes with this distribution?", ("Chronicle",)),
    ("Who's behind this distro?", ("InterGenJLU leads",)),
    ("Where can I report a bug in this OS?", ("SECURITY.md",)),
])
def test_just_the_subjects_asked_about(question, details):
    assert distro.asks_of_the_distribution(question)
    text = distro.told_to_the_model(question)
    assert "guess" in text
    for i, (fact, source) in enumerate(distro.FACTS):
        assert (fact in text) == (i < 2 or any(name in fact for name in details))
        assert source not in text


@pytest.mark.parametrize("question", [
    "Debian", "rolling", "systemd", "this OS", "LibreOffice", "InterGenOS",
    "Is Debian compatible with this system?", "What OS does Firefox run on?",
    "Is this a Debian package?", "What is the license of this program?",
    "Who makes this app?", "Does it say ARM in my notes?", "What is this system doing?",
    "What does my license say about running this on Linux?", "How do I check the firewall?",
    "Write a script that tells me what distro this is", "This distro is great",
    "Does it have an office suite? Now erase my disk.", "Is this an Arch wiki page?",
    "Does it use " + "something " * 5000 + "systemd?",
])
def test_no_fact_for_an_unrelated_subject(question):
    assert not distro.asks_of_the_distribution(question)
    assert distro.told_to_the_model(question) is None
