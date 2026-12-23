# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A kernel patch fits the source exactly, or the kernel is not built; and it says at its head what it is.

Both kernel passes carry fixes that the kernel team has not brought into the 6.18 series yet. Each one goes on the day the series
carries it, and what announces that day is that the patch no longer fits. GNU patch hides this: it also takes a patch at other lines
than it names, or one whose surroundings have changed a little, and reports success.

Here the configure() of each pass, as it stands in the recipe, meets a small source tree that the patch fits exactly, one that has
moved under it, one that has changed beside it, and one that already holds the fix. make and the check of the finished
configuration are stand-ins; patch, the reader of the declaration and the function that patches for the second pass are the real ones.

The second half holds the opening lines of every declared kernel patch: where it comes from, what it closes, what is different
here, and when it goes.
"""
import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PASSES = ["linux-kernel", "linux-kernel-pass2"]
NAME = "linux-1.2-a-fix-1.patch"
SOURCE = ["int first;", "int second;", "int third;", "int fault;", "int fifth;", "int sixth;", "int seventh;", "int eighth;", "int ninth;"]
PATCH = """--- a/net/part.c
+++ b/net/part.c
@@ -1,7 +1,7 @@
 int first;
 int second;
 int third;
-int fault;
+int cure;
 int fifth;
 int sixth;
 int seventh;
"""
TREES = {
    "fits": SOURCE,
    "moved": ["int newer;", "int newest;"] + SOURCE,
    "changed beside it": ["int first_of_all;"] + SOURCE[1:],
    "holds the fix": ["int cure;" if line == "int fault;" else line for line in SOURCE],
}


def shell_function(name):
    text = (ROOT / "scripts/pkg-functions.sh").read_text()
    return re.search(rf"^{name}\(\) \{{\n.*?^\}}$", text, re.M | re.S).group()


def configure(tmp_path, recipe, source):
    """Run the recipe's own configure() over a small tree: its exit status, what it said, and what make was asked for."""
    tree, patches, work, tools = (tmp_path / name for name in ("tree", "patches", "work", "tools"))
    for folder in (tree / "scripts", tree / "config/kernel/fragments", patches, work / "net", tools):
        folder.mkdir(parents=True)
    shutil.copy(ROOT / "scripts/parse-package-yml-patches.py", tree / "scripts")
    (tree / "scripts/check-kernel-required-symbols.py").write_text("")
    (tree / "config/kernel/fragments/one.config").write_text('CONFIG_LOCALVERSION=""\n')
    (patches / NAME).write_text(PATCH)
    declared = f'version: "1.2"\nrelease: 3\npatches:\n  - file: {NAME}\n    sha256: {hashlib.sha256(PATCH.encode()).hexdigest()}\n'
    for name in PASSES:
        folder = tree / "packages/core" / name
        folder.mkdir(parents=True)
        (folder / "package.yml").write_text(f"name: {name}\n{declared}")
        build = (ROOT / "packages/core" / name / "build.sh").read_text()
        (folder / "build.sh").write_text(build.replace("/mnt/intergenos", str(tree)))
    (work / "net/part.c").write_text("\n".join(source) + "\n")
    (tools / "make").write_text(f'#!/bin/bash\necho "$@" >> {tmp_path}/make.log\n')
    (tools / "make").chmod(0o755)
    here = tree / "packages/core" / recipe
    # The second pass gets its patches from its driver, before its build.sh is read.
    driver = f"apply_package_patches {here}/package.yml || exit 9\n" if recipe.endswith("pass2") else ""
    script = f"{shell_function('apply_package_patches')}\n{driver}source {here}/build.sh\nconfigure\n"
    ran = subprocess.run(["bash", "-c", script], cwd=work, capture_output=True, text=True, timeout=60, env={
        "PATH": f"{tools}:{Path(sys.executable).parent}:/usr/bin:/bin", "LC_ALL": "C", "PKG_VERSION": "1.2",
        "IGOS_PATCHES": str(patches), "SCRIPTS": str(tree / "scripts")})
    log = tmp_path / "make.log"
    return ran.returncode, ran.stdout + ran.stderr, log.read_text() if log.exists() else "", (work / "net/part.c").read_text()


@pytest.mark.parametrize("recipe", PASSES)
def test_a_patch_that_fits_exactly_is_taken(tmp_path, recipe):
    status, said, asked, file = configure(tmp_path, recipe, TREES["fits"])
    assert status == 0, said
    assert "int cure;" in file and "olddefconfig" in asked


@pytest.mark.parametrize("recipe", PASSES)
@pytest.mark.parametrize("tree", ["moved", "changed beside it"])
def test_a_patch_that_fits_only_nearly_stops_the_kernel(tmp_path, recipe, tree):
    status, said, asked, file = configure(tmp_path, recipe, TREES[tree])
    assert "int cure;" in file, f"patch refused by itself, so this case shows nothing:\n{said}"
    assert status != 0 and "olddefconfig" not in asked, f"{recipe} went on with a patch that does not fit exactly:\n{said}"
    assert "net/part.c" in said.split("FATAL", 1)[-1], f"the refusal does not name the file:\n{said}"


@pytest.mark.parametrize("recipe", PASSES)
def test_a_patch_whose_fix_is_already_there_stops_the_kernel(tmp_path, recipe):
    status, said, asked, _ = configure(tmp_path, recipe, TREES["holds the fix"])
    assert status != 0 and "olddefconfig" not in asked, said


PARTS = ["Where it comes from:", "What it closes:", "What is different here, line by line:", "When it goes:"]
OURS = "This is an InterGenOS patch. It is not an upstream commit"


def missing_at_the_head(text):
    """What the opening lines of a kernel patch leave out, one sentence each. Our own patch says that it is ours."""
    head = re.split(r"^--- a/", text, flags=re.M)[0]
    if OURS in " ".join(head.split()):
        return []
    parts = re.split("^(" + "|".join(map(re.escape, PARTS)) + ")$", head, flags=re.M)
    if parts[1::2] != PARTS:
        return [f"the head has {parts[1::2]}, not {PARTS} in this order"]
    said = dict(zip(PARTS, parts[2::2]))
    out = [f"nothing stands under {part!r}" for part in PARTS if not said[part].strip()]
    commit = re.search(r"^\s+([0-9a-f]{40})$", said[PARTS[0]], re.M)
    if not commit or f"commit/?id={commit.group(1)}" not in said[PARTS[0]]:
        out.append("the kernel team's change is not named by its whole id with its address")
    if not re.search(r"CVE-\d{4}-\d{4,}", said[PARTS[1]]):
        out.append("the fault is not named by its number")
    return out


@pytest.mark.parametrize("recipe", PASSES)
def test_every_declared_kernel_patch_says_what_it_is(recipe):
    declared = re.findall(r"^  - file: (\S+)$", (ROOT / "packages/core" / recipe / "package.yml").read_text(), re.M)
    assert declared
    gaps = {name: missing_at_the_head((ROOT / "build/patches" / name).read_text()) for name in declared}
    assert not any(gaps.values()), gaps


WHOLE = "\n    ".join([PARTS[0], "0" * 40, "https://example.invalid/commit/?id=" + "0" * 40]) + (
    f"\n{PARTS[1]}\n    CVE-2026-0001\n{PARTS[2]}\n    Nothing.\n{PARTS[3]}\n    When the series has it.\n") + PATCH


@pytest.mark.parametrize("left_out", [*PARTS, "id=0", "CVE-2026-0001", "    Nothing.", ""])
def test_a_head_that_leaves_something_out_is_seen(left_out):
    assert bool(missing_at_the_head(WHOLE.replace(left_out, "") if left_out else WHOLE)) == bool(left_out)
