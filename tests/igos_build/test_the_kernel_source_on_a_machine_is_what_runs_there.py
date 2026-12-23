# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The kernel source on a person's machine is the source of the kernel that runs there.

Both kernel passes put a source tree into /usr/src: to build drivers against, to build a kernel of one's own from, and to read. It
used to be the plain archive, while the kernel had been built with the declared patches on top. A kernel built from that tree lost
every fix carried here, and nothing said so; and a driver built against its headers looked for fields in the wrong place, because
two of the fixes add one inside a structure and module versions are off.

Here the do_install() of each pass, as it stands in the recipe, stages a small kernel: the tree has to hold what was compiled, the
patches have to lie beside it, the archive has to stay as it came, and a patch that does not fit stops the package. make and depmod
are stand-ins; the archive, patch, and the reader of the declaration are the real ones.
"""
import hashlib
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PASSES = ["linux-kernel", "linux-kernel-pass2"]
NAME = "linux-1.2-a-fix-1.patch"
HEADER = ["struct conn {", "\tint refs;", "\tvoid *owner;", "\tvoid *data;", "\tvoid *parent;", "\tint state;", "};"]
PATCHED = HEADER[:3] + ["\tint lock;"] + HEADER[3:]
PATCH = """--- a/include/net/conn.h
+++ b/include/net/conn.h
@@ -1,6 +1,7 @@
 struct conn {
 \tint refs;
 \tvoid *owner;
+\tint lock;
 \tvoid *data;
 \tvoid *parent;
 \tint state;
"""
# What do_install() of the first pass takes out of the repository besides the kernel itself.
HELPERS = ["scripts/parse-package-yml-patches.py", "scripts/prune-old-kernels.sh", "scripts/update-boot-menu.sh",
           "scripts/mok-signing.sh", "scripts/build-microcode-cpio.sh", "scripts/check-initramfs-commands.py",
           "installer/init/fde-init.sh", "installer/init/build-fde-initramfs.sh", "packages/core/linux-kernel/hooks/post-install.sh"]


def text(lines):
    return "\n".join(lines) + "\n"


def stage(tmp_path, recipe, shipped=HEADER, declared=None):
    """Run the recipe's own do_install() on a small kernel that was compiled with the patch: its exit status, its words, /usr/src."""
    tree, sources, work, tools, dest = (tmp_path / name for name in ("tree", "sources", "work", "tools", "dest"))
    for folder in (sources, tools, dest, work / "include/net", work / "arch/x86/boot", work / "Documentation", work / "usr/include"):
        folder.mkdir(parents=True)
    for name in HELPERS:
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tree / name)
    (sources / NAME).write_text(PATCH)
    sha = declared or hashlib.sha256(PATCH.encode()).hexdigest()
    for name in PASSES:
        folder = tree / "packages/core" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "package.yml").write_text(f'name: {name}\nversion: "1.2"\nrelease: 3\npatches:\n  - file: {NAME}\n    sha256: {sha}\n')
        (folder / "build.sh").write_text((ROOT / "packages/core" / name / "build.sh").read_text().replace("/mnt/intergenos", str(tree)))
    archive = tmp_path / "linux-1.2/include/net/conn.h"
    archive.parent.mkdir(parents=True)
    archive.write_text(text(shipped))
    with tarfile.open(sources / "linux-1.2.tar.xz", "w:xz") as packed:
        packed.add(tmp_path / "linux-1.2", "linux-1.2")
    (work / "include/net/conn.h").write_text(text(PATCHED))
    for name in ("arch/x86/boot/bzImage", "System.map", ".config", "Module.symvers", "Documentation/index.rst", "usr/include/one.h"):
        (work / name).write_text(f"{name}\n")
    (tools / "make").write_text('#!/bin/bash\n[[ " $* " != *" modules_install "* ]] || mkdir -p "$DESTDIR/lib/modules/1.2-igos-3"\n')
    (tools / "depmod").write_text("#!/bin/bash\n")
    for name in ("make", "depmod"):
        (tools / name).chmod(0o755)
    ran = subprocess.run(["bash", "-c", f"source {tree}/packages/core/{recipe}/build.sh\ndo_install\n"], cwd=work, capture_output=True,
                         text=True, timeout=60, env={"PATH": f"{tools}:{Path(sys.executable).parent}:/usr/bin:/bin", "LC_ALL": "C",
                                                     "PKG_VERSION": "1.2", "IGOS_SOURCES": str(sources), "IGOS_PATCHES": str(sources),
                                                     "DESTDIR": str(dest)})
    return ran.returncode, ran.stdout + ran.stderr, dest / "usr/src", sources


@pytest.mark.parametrize("recipe", PASSES)
def test_the_tree_holds_what_the_kernel_was_built_from(tmp_path, recipe):
    status, said, src, _ = stage(tmp_path, recipe)
    assert status == 0, said
    assert (src / "linux-1.2/include/net/conn.h").read_text() == text(PATCHED), "the tree is not what the kernel was built from"


@pytest.mark.parametrize("recipe", PASSES)
def test_the_patches_lie_beside_the_tree_and_the_archive_stays_as_it_came(tmp_path, recipe):
    status, said, src, sources = stage(tmp_path, recipe)
    assert status == 0, said
    assert (src / "patches-linux-1.2" / NAME).read_text() == PATCH
    assert (src / "linux-1.2.tar.xz").read_bytes() == (sources / "linux-1.2.tar.xz").read_bytes()


@pytest.mark.parametrize("recipe", PASSES)
@pytest.mark.parametrize("shipped", [["/* newer */"] + HEADER, PATCHED], ids=["it has moved", "it holds the fix"])
def test_a_patch_that_does_not_fit_the_archive_stops_the_package(tmp_path, recipe, shipped):
    status, said, _, _ = stage(tmp_path, recipe, shipped=shipped)
    assert status != 0, f"{recipe} shipped a tree that a patch does not fit:\n{said}"
    assert "include/net/conn.h" in said, said


@pytest.mark.parametrize("recipe", PASSES)
def test_a_patch_that_is_not_the_declared_one_stops_the_package(tmp_path, recipe):
    status, said, _, _ = stage(tmp_path, recipe, declared="0" * 64)
    assert status != 0 and NAME in said, said


def test_both_passes_do_it_with_the_same_lines():
    def lines(recipe):
        body = (ROOT / "packages/core" / recipe / "build.sh").read_text().split("\ndo_install() {", 1)[1]
        found = re.search(r"^ *local _list .*?^ *done <<< \"\$_list\"$.*?^ *fi$", body, re.M | re.S)
        assert found, f"{recipe}: the lines that patch the tree are not where they are looked for"
        return [line.strip() for line in found.group().splitlines()]
    assert lines(PASSES[0]) == lines(PASSES[1])
