# SPDX-License-Identifier: GPL-3.0-or-later
"""The bump gate asks about everything a recipe puts into its package.

pkm offers an update only when the version or the release is newer than the installed one. A recipe that changes at the same numbers
reaches fresh installs and nobody else. scripts/check-pinned-recipe-bumps.py refuses such a push; it read build.sh alone, so a patch that
joined a recipe passed. Each case here is one change in a small repository of its own.
"""
import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("bump_gate", ROOT / "scripts/check-pinned-recipe-bumps.py")
GATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GATE)

YML, SCRIPT, PATCHES = "packages/extra/demo/package.yml", "packages/extra/demo/build.sh", "build/patches/"
RECIPE = f"""\
name: demo
version: "1.0"
release: 3  # r3: a note
description: A demonstration
license: MIT
tier: extra
build_style: custom
source:
- url: https://example.invalid/demo-1.0.tar.gz
  sha256: {'ab' * 32}
dependencies:
  build: []
  runtime: [glibc]
verify_paths: [usr/bin/demo]
patches:
- demo-1.0-one.patch
"""


def git(repo, *args):
    who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(["git", "-C", str(repo), *who, *args], check=True, capture_output=True, text=True, env=env).stdout.strip()


def refusals(repo, edits, message="a change", beside=None):
    """What the gate says about one commit. `edits` maps a path to its new text, to None (removed) or to (old, new)."""
    start = {YML: RECIPE, SCRIPT: "# other-1.0.patch is not for this one\ndo_install() { patch -i $IGOS_PATCHES/demo-1.0-two.patch; }\n",
             **{PATCHES + name: "one\n" for name in ("demo-1.0-one.patch", "demo-1.0-two.patch", "other-1.0.patch")}, **(beside or {})}
    git(repo, "init", "-q")
    for path, text in start.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text)
    git(repo, "add", "packages", "build")
    git(repo, "commit", "-qm", "base")
    for path, edit in edits.items():
        if edit is None:
            (repo / path).unlink()
        else:
            text = (repo / path).read_text().replace(*edit) if isinstance(edit, tuple) else edit
            (repo / path).write_text(text)
    git(repo, "add", "-A", "packages", "build")
    git(repo, "commit", "-qm", message)
    for part in ("igos-build", "scripts"):   # the parser and the release machine of the tree under test
        (repo / part).symlink_to(ROOT / part)
    return GATE.check(repo, "HEAD~1", "HEAD", repo)


SEEN = {
    "a patch joins": ({YML: ("patches:\n", "patches:\n- demo-1.0-new.patch\n"), PATCHES + "demo-1.0-new.patch": "new\n"},
                      "package.yml (patches), build/patches/demo-1.0-new.patch changed"),
    "a patch named in package.yml": ({PATCHES + "demo-1.0-one.patch": "two\n"}, "build/patches/demo-1.0-one.patch changed"),
    "a patch named in build.sh": ({PATCHES + "demo-1.0-two.patch": "two\n"}, "build/patches/demo-1.0-two.patch changed"),
    "the description": ({YML: ("A demonstration", "A better one")}, "package.yml (description) changed"),
    "what it needs to run": ({YML: ("[glibc]", "[glibc, zlib]")}, "package.yml (dependencies) changed"),
    "build.sh": ({SCRIPT: ("do_install", "do_install ")}, "build.sh changed"),
}


@pytest.mark.parametrize("edits, said", SEEN.values(), ids=SEEN)
def test_a_change_at_the_same_numbers_is_refused(tmp_path, edits, said):
    found = refusals(tmp_path, edits)
    assert len(found) == 1 and found[0].startswith("packages/extra/demo: ") and said in found[0], found


@pytest.mark.parametrize("edits, said", SEEN.values(), ids=SEEN)
def test_the_same_change_with_the_next_release_passes(tmp_path, edits, said):
    number = ("release: 3  # r3: a note", "release: 4  # r4: another note  # r3: a note")
    recipe = RECIPE.replace(*edits[YML]) if YML in edits else RECIPE
    assert refusals(tmp_path, {**edits, YML: recipe.replace(*number)}) == []


@pytest.mark.parametrize("edits", [
    {YML: ("  # r3: a note", "  # r3: a note in better words")},
    {YML: ("[usr/bin/demo]", "[usr/bin/demo, usr/share/man/man1/demo.1]")},
    {PATCHES + "other-1.0.patch": "two\n"},
], ids=["a comment", "a path the build checks", "a patch it does not apply"])
def test_what_does_not_enter_the_package_is_no_change(tmp_path, edits):
    assert refusals(tmp_path, edits) == []


def test_a_file_that_leaves_the_recipe_is_a_change(tmp_path):
    hook = "packages/extra/demo/files/hook.sh"
    assert "files/hook.sh changed" in refusals(tmp_path, {hook: None}, beside={hook: "true\n"})[0]


@pytest.mark.parametrize("edits, said", [
    ({SCRIPT: ("do_install", "do_install ")}, None),
    ({"packages/extra/demo/files/hook.sh": "false\n"}, None),
    ({YML: ("A demonstration", "A better one")}, "package.yml (description) changed"),
    ({PATCHES + "demo-1.0-one.patch": "two\n"}, "build/patches/demo-1.0-one.patch changed"),
], ids=["build.sh", "a file beside it", "the description", "a patch"])
def test_of_a_package_the_release_machine_tracks_only_the_rest_is_asked(tmp_path, edits, said):
    found = refusals(tmp_path, edits, beside={"packages/extra/demo/files/hook.sh": "true\n"})
    assert found == [] if said is None else said in found[0], found


@pytest.mark.parametrize("release", [3, 4], ids=["the same release", "the next release"])
@pytest.mark.parametrize("indent", ["", "  "], ids=["a list in column zero", "an indented list"])
def test_a_build_flag_of_a_tracked_package_is_compared_as_data(tmp_path, indent, release):
    """The release machine takes a field's lines by their indentation, so of a list in column zero it reads the key alone. A flag could
    change at the old release in such a recipe (lib32-libXrender is one), and neither check named it."""
    recipe = f"{RECIPE}configure_flags:\n{indent}- --disable-static\n"
    changed = recipe.replace("--disable-static", "--enable-static").replace("release: 3", f"release: {release}")
    found = refusals(tmp_path, {YML: changed}, beside={YML: recipe, "packages/extra/demo/files/hook.sh": "true\n"})
    if release == 4:
        assert found == []
    else:
        assert len(found) == 1 and "package.yml (configure_flags) changed" in found[0], found


HOOK = {"packages/extra/demo/files/hook.sh": "true\n"}
QUOTED = RECIPE.replace("release: 3", 'release: "3"')
TAGGED = RECIPE.replace('version: "1.0"', "version: !!str 1.0")


@pytest.mark.parametrize("release", [3, 4], ids=["the same release", "the next release"])
@pytest.mark.parametrize("beside", [{}, HOOK], ids=["not tracked", "tracked"])
@pytest.mark.parametrize("base, head", [(QUOTED, QUOTED), (RECIPE, TAGGED)], ids=["a release in quotes", "a version with a type tag"])
def test_the_numbers_are_read_as_the_builder_reads_them(tmp_path, base, head, beside, release):
    """A release in quotes was read as no release, and a version with YAML's type tag as another version. The builder reads the old
    numbers in both, so a changed package passed at them."""
    changed = head.replace("A demonstration", "A better one")
    for quote in ("", '"'):
        changed = changed.replace(f"release: {quote}3{quote}", f"release: {quote}{release}{quote}")
    found = refusals(tmp_path, {YML: changed}, beside={YML: base, **beside})
    if release == 4:
        assert found == []
    else:
        assert len(found) == 1 and "package.yml (description) changed" in found[0] and "release 3->3" in found[0], found


UNREADABLE = {
    "a release that is no number": ("release: 3", "release: three"),
    "no version": ('version: "1.0"\n', ""),
    "a patch with no name": ("- demo-1.0-one.patch", "- {sha256: ab}"),
    "no YAML": ("name: demo", "name: [demo"),
}


@pytest.mark.parametrize("edit", UNREADABLE.values(), ids=UNREADABLE)
def test_a_base_that_cannot_be_read_is_refused_by_name(tmp_path, edit):
    found = refusals(tmp_path, {YML: RECIPE.replace("A demonstration", "A better one")}, beside={YML: RECIPE.replace(*edit)})
    assert len(found) == 1 and found[0].startswith("packages/extra/demo: ") and "cannot be read at the base" in found[0], found


def test_a_commit_may_declare_that_it_mends_such_a_base(tmp_path):
    broken = RECIPE.replace(*UNREADABLE["a release that is no number"])
    assert refusals(tmp_path, {YML: RECIPE}, message="mend\n\nNO-GATE: the release was no number", beside={YML: broken}) == []


def test_a_base_that_git_cannot_show_is_not_taken_for_a_new_recipe(tmp_path):
    assert refusals(tmp_path, SEEN["the description"][0])
    blob = git(tmp_path, "rev-parse", f"HEAD~1:{YML}")
    (tmp_path / ".git/objects" / blob[:2] / blob[2:]).unlink()
    with pytest.raises(subprocess.CalledProcessError):
        GATE.check(tmp_path, "HEAD~1", "HEAD", tmp_path)


def test_a_new_recipe_passes(tmp_path):
    new = "packages/extra/new/"
    assert refusals(tmp_path, {new + "package.yml": RECIPE.replace("name: demo", "name: new")}, beside={new + "build.sh": "true\n"}) == []


ONE = "patches:\n- demo-1.0-one.patch\n"
MAPPED = "patches:\n- file: demo-1.0-one.patch\n"


@pytest.mark.parametrize("base, head", [(ONE, MAPPED), (MAPPED, MAPPED + "  sha256: null\n"), ("", "patches: []\n")],
                         ids=["a name and its mapping", "no checksum and a null one", "no list and an empty one"])
def test_patch_lists_the_builder_reads_alike_are_no_change(tmp_path, base, head):
    assert refusals(tmp_path, {YML: RECIPE.replace(ONE, head)}, beside={YML: RECIPE.replace(ONE, base)}) == []


@pytest.mark.parametrize("head", ["- demo-1.0-two.patch\n- demo-1.0-one.patch\n", "- demo-1.0-one.patch\n",
                                  "- demo-1.0-one.patch\n- file: demo-1.0-two.patch\n  sha256: " + "cd" * 32 + "\n"],
                         ids=["another order", "one less", "a checksum"])
def test_any_other_change_of_the_patch_list_counts(tmp_path, head):
    two = RECIPE.replace(ONE, ONE + "- demo-1.0-two.patch\n")
    found = refusals(tmp_path, {YML: RECIPE.replace(ONE, "patches:\n" + head)}, beside={YML: two})
    assert len(found) == 1 and "package.yml (patches) changed" in found[0], found


def test_a_commit_may_declare_that_nothing_shipped_changed(tmp_path):
    assert refusals(tmp_path, SEEN["build.sh"][0], message="tidy\n\nNO-GATE: white space only") == []


def test_a_recipe_that_cannot_be_read_is_refused(tmp_path):
    assert "could not be parsed" in refusals(tmp_path, {YML: ("license: MIT\n", "")})[0]
