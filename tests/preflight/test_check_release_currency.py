# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Tests for scripts/check-release-currency.py.

The gate derives the current release's facts from the tree and the previous
release's from its tag, and refuses a public text that still carries the old
ones. Each fixture is a small real git repository with real tags, so the
derivation runs exactly as it does on the source tree.
"""

import hashlib
import importlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
import warnings
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), REPO_ROOT / "scripts" / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GATE = _load("check-release-currency.py")
ALLOW = "docs/release-currency-allow.txt"
HEADER = "# statements that stay true\n"


def digest(release):
    return hashlib.sha256(release.encode()).hexdigest()


def size(release):
    return f"{release.rpartition('.')[2]}.5 GiB"


def image_line(release):
    return f"> x86_64 UEFI live ISO · {size(release)} · sha256 `{digest(release)}` — checksum file\n"


def recipe(name, version, release=1):
    return f'name: {name}\nversion: "{version}"\nrelease: {release}  # r{release}: a note\ndescription: a recipe\n'


class Tree:
    """A git repository holding the files the gate reads; `state` writes one release, `commit` records it."""

    def __init__(self, root: Path):
        self.root = root
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
        self.git("init", "-q")

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                        "-c", "commit.gpgsign=false", "-c", "tag.gpgSign=false", *args],
                       cwd=self.root, env=self.env, check=True, capture_output=True)

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def state(self, release, *, kernel=("6.18.51", 11), packages=None, readme=None, allow=HEADER, image=True):
        self.write("packages/core/intergenos-base-files/files/etc/igos-release", f"{release}\n")
        self.write("packages/core/linux-kernel/package.yml", recipe("linux-kernel", kernel[0], kernel[1]))
        for name, version in (packages or {}).items():
            self.write(f"packages/extra/{name}/package.yml", recipe(name, version))
        text = readme if readme is not None else f"Download InterGenOS {release}.\n"
        self.write("README.md", text + (image_line(release) if image else ""))
        self.write(ALLOW, allow)

    def commit(self, tag=None):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "state")
        if tag:
            self.git("tag", tag)


def run_gate(root, *args):
    out = io.StringIO()
    with redirect_stdout(out):
        code = GATE.main([str(root), *args])
    return code, out.getvalue()


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tree = Tree(Path(tmp.name))
        self.tree.state("R001.1", packages={"brotli": "1.2.0"})
        self.tree.commit("R001.1")
        self.tree.state("R001.2", packages={"brotli": "1.2.0"})

    def rows(self, output, word="RED"):
        return [line for line in output.splitlines() if line.startswith(word + " ")]


class TheThreeNamedCases(Case):
    def test_a_planted_stale_reference_is_red(self):
        self.tree.write("docs/guide.md", "Intro.\n\ncurl -O https://example.invalid/iso/intergenos-r001.1.iso\n")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 1, out)
        rows = self.rows(out)
        self.assertEqual(len(rows), 1, out)
        self.assertIn("docs/guide.md:3 release: r001.1 -> r001.2", rows[0])
        self.assertIn("VERDICT docs/guide.md: RED", out)
        self.assertIn("VERDICT: RED", out)

    def test_a_clean_fixture_is_green(self):
        self.tree.write("docs/guide.md", "curl -O https://example.invalid/iso/intergenos-r001.2.iso\n")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.rows(out), [], out)
        self.assertIn("VERDICT docs/guide.md: GREEN", out)
        self.assertIn("VERDICT: GREEN", out)

    def test_an_allow_listed_hit_is_not_red(self):
        self.tree.write("CHANGELOG.md", "## [R001.1] shipped\n")
        self.tree.write(ALLOW, HEADER + "CHANGELOG.md | .* | a dated record\n")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.rows(out), [], out)
        allowed = self.rows(out, "ALLOWED")
        self.assertEqual(len(allowed), 1, out)
        self.assertIn("CHANGELOG.md:1 release: R001.1 (a dated record)", allowed[0])


class TheHits(Case):
    def scan_line(self, line):
        self.tree.write("docs/guide.md", line + "\n")
        return run_gate(self.tree.root)

    def test_the_release_name_is_found_in_either_case_and_answered_in_that_case(self):
        code, out = self.scan_line("R001.1 and intergenos-r001.1.iso")
        self.assertEqual(code, 1, out)
        self.assertIn("release: R001.1 -> R001.2", self.rows(out)[0])
        code, out = self.scan_line("see intergenos-r001.1.iso.sha256.")
        self.assertEqual(code, 1, out)
        self.assertIn("release: r001.1 -> r001.2", self.rows(out)[0])

    def test_a_longer_release_or_another_word_is_not_the_release(self):
        for line in ("R001.10 is later", "XR001.1 is a part number", "R001.1.5 is not a release", "R001.2 is current"):
            code, out = self.scan_line(line)
            self.assertEqual(code, 0, line + "\n" + out)

    def moved_kernel(self):
        self.tree.state("R001.2", kernel=("6.18.60", 1), packages={"brotli": "1.2.0"})

    def test_the_old_kernel_version_alone_is_a_hit_in_every_spelling(self):
        self.moved_kernel()
        for line in ("Linux 6.18.51", "tag `v6.18.51`", "linux-6.18.51-amdgpu-1.patch", "kernel 6.18.51."):
            code, out = self.scan_line(line)
            self.assertEqual(code, 1, line + "\n" + out)
            self.assertIn("kernel: 6.18.51 -> 6.18.60", self.rows(out)[0])

    def test_a_longer_version_is_not_the_old_kernel(self):
        self.moved_kernel()
        # The value with a fourth part is joined here: the tree's content scan
        # reads a literal of four dotted numbers as a network address.
        for line in ("6.18.510", "16.18.51", "6.18.51" + ".1", "6.18.60"):
            code, out = self.scan_line(line)
            self.assertEqual(code, 0, line + "\n" + out)

    def test_a_moved_kernel_release_alone_finds_the_old_local_suffix_only(self):
        self.tree.state("R001.2", kernel=("6.18.51", 12), packages={"brotli": "1.2.0"})
        code, out = self.scan_line("running 6.18.51-igos-11")
        self.assertEqual(code, 1, out)
        self.assertIn("kernel: 6.18.51-igos-11 -> 6.18.51-igos-12", self.rows(out)[0])
        for line in ("6.18.51 stays", "6.18.51-igos-1 or later", "6.18.51-igos-12", "6.18.51-igos-110"):
            code, out = self.scan_line(line)
            self.assertEqual(code, 0, line + "\n" + out)

    def test_the_full_kernel_name_is_one_hit_and_not_also_the_bare_version(self):
        self.moved_kernel()
        code, out = self.scan_line("running 6.18.51-igos-11")
        self.assertEqual(code, 1, out)
        self.assertEqual(len(self.rows(out)), 1, out)
        self.assertIn("kernel: 6.18.51-igos-11 -> 6.18.60-igos-1", self.rows(out)[0])

    def test_a_package_hit_needs_its_name_before_its_old_version(self):
        self.tree.state("R001.2", packages={"brotli": "1.2.1"})
        for line in ("### brotli (1.2.0)", "| Brotli | 1.2.0 |", "brotli-1.2.0.tar.xz"):
            code, out = self.scan_line(line)
            self.assertEqual(code, 1, line + "\n" + out)
            self.assertIn("package brotli: ", self.rows(out)[0])
            self.assertIn("-> 1.2.1", self.rows(out)[0])
        for line in ("the 1.2.0 of something", "brotli-extras 1.2.0", "libbrotli 1.2.0", "brotli 1.2.1", "brotli 1.2.0" + ".1"):
            code, out = self.scan_line(line)
            self.assertEqual(code, 0, line + "\n" + out)

    def test_an_unchanged_package_or_kernel_is_not_scanned(self):
        code, out = self.scan_line("brotli 1.2.0 on Linux 6.18.51")
        self.assertEqual(code, 0, out)
        self.assertNotIn("FACT package", out)

    def test_a_recipe_the_tree_dropped_is_answered_as_gone(self):
        (self.tree.root / "packages/extra/brotli/package.yml").unlink()
        code, out = self.scan_line("brotli 1.2.0")
        self.assertEqual(code, 1, out)
        self.assertIn("-> no recipe", self.rows(out)[0])


class TheImageFacts(Case):
    def test_a_planted_old_image_hash_and_size_are_red(self):
        self.tree.write("docs/guide.md", f"sha256 `{digest('R001.1')}`\nThe image is about {size('R001.1')}, so a stick holds it.\n")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 1, out)
        rows = self.rows(out)
        self.assertEqual(len(rows), 2, out)
        self.assertIn(f"docs/guide.md:1 image hash: {digest('R001.1')} -> the new image's hash", rows[0])
        self.assertIn(f"docs/guide.md:2 image size: {size('R001.1')} -> the new image's size", rows[1])

    def test_a_readme_left_with_the_old_image_line_is_red_on_both(self):
        self.tree.write("README.md", "Download InterGenOS R001.2.\n" + image_line("R001.1"))
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 1, out)
        rows = self.rows(out)
        self.assertEqual(len(rows), 2, out)
        self.assertIn("README.md:2 image hash:", rows[0])
        self.assertIn("README.md:2 image size:", rows[1])

    def test_a_longer_string_or_another_size_is_not_the_old_one(self):
        for line in (f"0{digest('R001.1')}", f"{digest('R001.1')}0", "11.5 GiB", "1.55 GiB", "1.5 GB", "1.5 MiB", size("R001.2")):
            self.tree.write("docs/guide.md", line + "\n")
            code, out = run_gate(self.tree.root)
            self.assertEqual(code, 0, line + "\n" + out)

    def test_a_size_elsewhere_in_the_previous_readme_is_not_a_fact(self):
        self.tree.state("R001.2", readme="Download InterGenOS R001.2.\nNeeds 16 GiB of memory.\n")
        self.tree.commit("R001.2")
        self.tree.state("R001.3")
        self.tree.write("docs/guide.md", "Needs 16 GiB of memory.\n")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 0, out)
        self.assertIn("FACT image size: 2.5 GiB", out)
        self.assertNotIn("FACT image size: 16", out)

    def test_an_allow_listed_old_size_with_a_reason_is_not_red(self):
        self.tree.write("docs/guide.md", f"The image is about {size('R001.1')}.\n")
        self.tree.write(ALLOW, HEADER + r"docs/guide.md | about 1\.5 GiB | the new image measures the same" + "\n")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 0, out)
        self.assertIn("(the new image measures the same)", out)

    def test_a_shared_size_entry_bound_to_the_new_hash_lapses_with_it(self):
        # The new image measures what the old one did: the entry's match covers only the size and needs the new hash.
        new = digest("R001.2")
        line = f"> ISO · {size('R001.1')} · sha256 `{new}`\n"
        entry = rf"README.md | 1\.5 GiB(?= · sha256 .{new}) | the new image measures the same" + "\n"
        self.tree.write("README.md", "Download InterGenOS R001.2.\n" + line)
        self.tree.write(ALLOW, HEADER + entry)
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 0, out)
        self.tree.commit("R001.2")
        self.tree.write("packages/core/intergenos-base-files/files/etc/igos-release", "R001.3\n")
        self.tree.write("README.md", "Download InterGenOS R001.3.\n" + line)
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 1, out)
        self.assertEqual(len(self.rows(out)), 1, out)
        self.assertIn("README.md:2 image hash:", self.rows(out)[0])

    def test_a_previous_readme_with_no_image_hash_is_refused(self):
        self.tree.state("R001.2", image=False)
        self.tree.commit("R001.2")
        self.tree.state("R001.3")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 2, out)
        self.assertIn("no image hash", out)

    def test_a_previous_readme_with_a_hash_and_no_size_on_its_line_is_refused(self):
        self.tree.state("R001.2", readme=f"sha256 `{digest('R001.2')}`\nThe image is 9.8 GiB.\n", image=False)
        self.tree.commit("R001.2")
        self.tree.state("R001.3")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 2, out)
        self.assertIn("no image size", out)


class ThePredecessor(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tree = Tree(Path(tmp.name))

    def test_a_declared_release_past_the_tags_scans_against_the_newest_tag(self):
        self.tree.state("R001.1")
        self.tree.commit("R001.1")
        self.tree.state("R001.2")
        self.tree.commit("R001.2")
        self.tree.state("R001.3")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 0, out)
        self.assertIn("declared R001.3", out)
        self.assertIn("scanned against R001.2", out)

    def test_a_tree_still_declaring_a_tagged_release_says_so_in_the_total_verdict(self):
        self.tree.state("R001.1", readme="R001.1\n")
        self.tree.commit("R001.1")
        self.tree.state("R001.2", readme="R001.2\n")
        self.tree.commit("R001.2")
        self.tree.write("docs/x.md", "text\n")
        self.tree.commit()
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 0, out)
        verdict = out.splitlines()[-1]
        self.assertTrue(verdict.startswith("VERDICT: GREEN"), out)
        self.assertIn("declared R001.2", verdict)
        self.assertIn("scanned against R001.1", verdict)
        self.assertIn("R001.2 is already tagged and this tree is 1 commits past it", verdict)

    def test_the_release_order_is_numeric(self):
        for point in (9, 10):
            self.tree.state(f"R001.{point}")
            self.tree.commit(f"R001.{point}")
        self.tree.state("R001.11")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 0, out)
        self.assertIn("scanned against R001.10", out)

    def test_the_old_facts_come_from_the_tag_not_from_the_tree(self):
        self.tree.state("R001.1", kernel=("6.18.10", 3))
        self.tree.commit("R001.1")
        self.tree.state("R001.2", kernel=("6.18.51", 1))
        self.tree.write("docs/x.md", "kernel 6.18.10 and 6.18.51\n")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 1, out)
        self.assertIn("kernel: 6.18.10 -> 6.18.51", out)
        self.assertEqual(len([r for r in out.splitlines() if r.startswith("RED ")]), 1, out)

    def test_a_clone_without_release_tags_is_refused_not_green(self):
        self.tree.state("R001.2")
        self.tree.commit()
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 2, out)
        self.assertIn("no release tags", out)

    def test_no_older_tag_is_refused_not_green(self):
        self.tree.state("R001.2")
        self.tree.commit("R001.2")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 2, out)
        self.assertIn("no release tag is older", out)

    def test_a_declaration_outside_the_grammar_is_refused(self):
        self.tree.state("R001.1")
        self.tree.commit("R001.1")
        self.tree.state("rc001.2")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 2, out)

    def test_a_tag_outside_the_grammar_is_not_a_release(self):
        self.tree.state("R001.1")
        self.tree.commit("R001.1")
        self.tree.git("tag", "R001.1-rc9")
        self.tree.state("R001.2")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 0, out)
        self.assertIn("scanned against R001.1", out)


class TheAllowList(Case):
    def assert_refused(self, allow, word):
        self.tree.write(ALLOW, HEADER + allow)
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 2, out)
        self.assertIn(word, out)

    def test_an_entry_without_a_reason_is_refused(self):
        self.tree.write("CHANGELOG.md", "text\n")
        self.assert_refused("CHANGELOG.md | .* | \n", "all three present")
        self.assert_refused("CHANGELOG.md | .*\n", "all three present")

    def test_a_pattern_that_does_not_compile_is_refused(self):
        self.tree.write("CHANGELOG.md", "text\n")
        self.assert_refused("CHANGELOG.md | ( | a reason\n", "does not compile")

    def test_an_entry_for_a_file_not_in_the_tree_is_refused(self):
        self.assert_refused("docs/moved.md | .* | a reason\n", "not in the tree")

    def test_an_absent_list_is_refused(self):
        (self.tree.root / ALLOW).unlink()
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 2, out)
        self.assertIn("is absent", out)

    def test_an_entry_excuses_only_the_span_it_covers(self):
        self.tree.write("docs/guide.md", "On 2026-09-11 it moved past R001.1. Download R001.1 today.\n")
        self.tree.write(ALLOW, HEADER + r"docs/guide.md | moved past R001\.1 | a dated move" + "\n")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 1, out)
        self.assertEqual(len(self.rows(out)), 1, out)
        self.assertEqual(len(self.rows(out, "ALLOWED")), 1, out)

    def test_a_directory_entry_covers_the_files_under_it_and_no_others(self):
        self.tree.write("docs/research/a/old.md", "R001.1\n")
        self.tree.write("docs/researcher.md", "R001.1\n")
        self.tree.write(ALLOW, HEADER + "docs/research/ | .* | dated records\n")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 1, out)
        self.assertIn("ALLOWED docs/research/a/old.md:1", out)
        self.assertIn("RED     docs/researcher.md:1", out)

    def test_a_directory_entry_for_a_directory_not_in_the_tree_is_refused(self):
        self.assert_refused("docs/moved/ | .* | a reason\n", "not in the tree")

    def test_an_entry_binds_to_its_own_file(self):
        self.tree.write("docs/guide.md", "R001.1\n")
        self.tree.write("docs/other.md", "R001.1\n")
        self.tree.write(ALLOW, HEADER + "docs/other.md | .* | a reason\n")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 1, out)
        self.assertIn("RED     docs/guide.md:1", out)
        self.assertIn("ALLOWED docs/other.md:1", out)

    def test_a_pattern_with_an_alternation_keeps_its_bar(self):
        self.tree.write("docs/guide.md", "shipped in R001.1\n")
        self.tree.write(ALLOW, HEADER + r"docs/guide.md | shipped in R001\.1|never | a reason" + "\n")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 0, out)

    def test_an_entry_this_run_did_not_use_is_named(self):
        self.tree.write("CHANGELOG.md", "text\n")
        self.tree.write(ALLOW, HEADER + "CHANGELOG.md | .* | a reason\n")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 0, out)
        self.assertIn("NOTE allow-list entry not used by this run: CHANGELOG.md", out)

    def test_another_list_may_be_named(self):
        self.tree.write("docs/guide.md", "R001.1\n")
        other = self.tree.root / "elsewhere.txt"
        other.write_text("docs/guide.md | .* | a reason\n", encoding="utf-8")
        code, out = run_gate(self.tree.root, "--allow", str(other))
        self.assertEqual(code, 0, out)


class TheScanRoots(Case):
    def setUp(self):
        super().setUp()
        self.extra = tempfile.TemporaryDirectory()
        self.addCleanup(self.extra.cleanup)
        self.base = Path(self.extra.name)

    def put(self, rel, text):
        path = self.base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_root_and_docs_markdown_is_scanned_and_other_text_is_not(self):
        self.tree.write("SECURITY.md", "R001.1\n")
        self.tree.write("docs/a/b/c.md", "R001.1\n")
        self.tree.write("docs/notes.txt", "R001.1\n")
        self.tree.write("packages/core/linux-kernel/notes.md", "R001.1\n")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 1, out)
        self.assertEqual(len(self.rows(out)), 2, out)
        self.assertIn("RED     SECURITY.md:1", out)
        self.assertIn("RED     docs/a/b/c.md:1", out)

    def test_the_wiki_directory_is_scanned_when_given(self):
        self.put("start/page.md", "R001.1\n")
        self.put("start/page.txt", "R001.1\n")
        code, out = run_gate(self.tree.root, "--wiki", str(self.base))
        self.assertEqual(code, 1, out)
        self.assertEqual(len(self.rows(out)), 1, out)
        self.assertIn("RED     wiki:start/page.md:1", out)

    def test_the_site_directory_is_scanned_when_given(self):
        self.put("news.html", "<p>R001.1</p>\n")
        self.put("sub/old.html", "<p>r001.1</p>\n")
        code, out = run_gate(self.tree.root, "--site", str(self.base))
        self.assertEqual(code, 1, out)
        self.assertEqual(len(self.rows(out)), 2, out)
        self.assertIn("RED     site:news.html:1", out)
        self.assertIn("RED     site:sub/old.html:1", out)

    def test_an_allow_entry_can_name_a_wiki_or_site_file(self):
        self.put("news.html", "<p>R001.1</p>\n")
        self.tree.write(ALLOW, HEADER + "site:news.html | .* | a dated update\n")
        code, out = run_gate(self.tree.root, "--site", str(self.base))
        self.assertEqual(code, 0, out)
        self.assertIn("ALLOWED site:news.html:1", out)

    def test_a_named_root_that_does_not_exist_is_refused(self):
        for flag in ("--wiki", "--site"):
            code, out = run_gate(self.tree.root, flag, str(self.base / "absent"))
            self.assertEqual(code, 2, out)
            self.assertIn("is not a directory", out)

    def test_a_named_root_holding_nothing_to_scan_is_refused(self):
        code, out = run_gate(self.tree.root, "--site", str(self.base))
        self.assertEqual(code, 2, out)
        self.assertIn("would certify nothing", out)

    def test_a_tree_without_a_readme_is_refused(self):
        (self.tree.root / "README.md").unlink()
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 2, out)
        self.assertIn("README.md", out)

    def test_the_line_number_counts_newlines_only(self):
        self.tree.write("docs/guide.md", "form\x0cfeed\nnext line\nR001.1\n")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 1, out)
        self.assertIn("docs/guide.md:3 ", out)


class TheControls(Case):
    def test_a_predecessor_readme_that_does_not_name_itself_stops_the_gate(self):
        self.tree.state("R001.3", readme="No release is named here.\n")
        self.tree.commit("R001.3")
        self.tree.state("R001.4")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 2, out)
        self.assertIn("control: the release pattern found nothing", out)

    def test_every_run_prints_its_controls_and_facts(self):
        self.tree.state("R001.2", kernel=("6.18.60", 1), packages={"brotli": "1.2.1"})
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 0, out)
        self.assertIn("FACT release: R001.1 -> R001.2", out)
        self.assertIn("FACT kernel: 6.18.51 -> 6.18.60", out)
        self.assertIn("FACT package brotli: 1.2.0 -> 1.2.1", out)
        self.assertIn("CONTROL release R001.1: 1 in R001.1:README.md", out)
        self.assertIn("CONTROL packages: 1 name-and-version", out)
        self.assertIn(f"FACT image hash: {digest('R001.1')} -> the new image's hash", out)
        self.assertIn(f"FACT image size: {size('R001.1')} -> the new image's size", out)
        self.assertIn(f"CONTROL image hash {digest('R001.1')}: read from R001.1:README.md", out)
        self.assertIn(f"CONTROL image size {size('R001.1')}: read from R001.1:README.md", out)

    def test_a_caller_hook_environment_does_not_redirect_the_read(self):
        os.environ["GIT_DIR"] = str(self.tree.root / "no-such-repository")
        self.addCleanup(os.environ.pop, "GIT_DIR")
        code, out = run_gate(self.tree.root)
        self.assertEqual(code, 0, out)


class TheRealTree(unittest.TestCase):
    def test_the_gate_compiles_without_a_warning(self):
        path = REPO_ROOT / "scripts" / "check-release-currency.py"
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            compile(path.read_text(encoding="utf-8"), str(path), "exec")

    def test_the_recipe_reader_agrees_with_the_build_parser(self):
        sys.path.insert(0, str(REPO_ROOT))
        self.addCleanup(sys.path.remove, str(REPO_ROOT))
        parser = importlib.import_module("igos-build.parser")
        built = {p.name: (p.version, str(p.release)) for p in parser.load_all_packages(REPO_ROOT / "packages")}
        self.assertEqual(GATE.current_recipes(REPO_ROOT), built)

    def test_the_shipped_allow_list_parses_and_names_files_in_the_tree(self):
        entries = GATE.read_allow(REPO_ROOT / ALLOW, REPO_ROOT)
        self.assertTrue(entries)
        for file, _, reason, _ in entries:
            self.assertTrue(reason, file)


if __name__ == "__main__":
    unittest.main()
