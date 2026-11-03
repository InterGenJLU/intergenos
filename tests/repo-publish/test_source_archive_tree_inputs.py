"""The source archive carries the tree inputs the build reads, verified.

README.SOURCES states that the archive is the complete corresponding source
of its binary. The generator used to take only build.sh, package.yml, the
recipe's own patches/*.patch and its sources_extra entries from the tree, so a
patch the recipe declares under ``patches:`` from build/patches/ — which the
build applies — never reached the archive unless the recipe also listed it in
sources_extra. Measured on the tree at the time of this change: 61 declared
entries in 45 recipes were missing from their archives.

What is pinned here:

  1. every declared patch lands in patches/ with the bytes its declaration
     pins, whether it lives in build/patches/, in the recipe's own patches/ or,
     with no tracked copy, in the sources directory (the build's second home);
  2. a declared patch found nowhere, a copy that contradicts its declaration,
     a declaration with no usable sha256, and a patches: block the build's two
     readers see differently each refuse the archive, named, with nothing
     written;
  3. a sources_extra entry for a declared patch stays valid and keeps its
     extras/ copy;
  4. the recipe directory travels whole, each file at its path — the units,
     configs and helpers build.sh reads and the files/ overlay the builder
     deploys, which the generator used to leave behind — minus the churn the
     fingerprint also ignores; a symbolic link, a special file or a recipe
     file that would shadow a member the generator writes refuses the archive;
  5. the tree files build.sh reads outside the recipe directory — through
     /mnt/intergenos/ or ${IGOS_SOURCE_ROOT:-/mnt/intergenos}/, the same read —
     land at extras/<their tree path>, and the tracked build/patches/ files it
     applies itself from /sources (IGOS_PATCHES, IGOS_SOURCES) land in
     patches/; a read that leaves the tree, and a tree directory read no
     sources_extra entry covers, refuse the archive;
  6. the status line and README.SOURCES state what the archive holds;
  7. the inputs the build reads from the sources directory that no source:
     or patches: entry declares — each build_artifacts: entry (a vendored
     dependency set) and each file or directory build.sh reads from /sources
     that the tree does not hold — ride beside the upstream tarballs with a
     .sha256 member holding the hash of the bytes carried (a directory's
     lists every file in it), an entry that is also a source: entry rides
     once, and an absent or linked input refuses the archive, named.

The assertions read the emitted archive, not the generator's internals.
"""

import hashlib
import importlib.util
import sys
import tarfile
import tempfile
from pathlib import Path

import pytest
import yaml

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPT_PATH = _PROJECT_ROOT / "scripts" / "build-source-archives.py"

spec = importlib.util.spec_from_file_location("build_source_archives_ti", SCRIPT_PATH)
_bsa = importlib.util.module_from_spec(spec)
sys.modules["build_source_archives_ti"] = _bsa
spec.loader.exec_module(_bsa)

TARBALL = ("demo-2.1.tar.xz", b"UPSTREAM-DEMO-SOURCE")
PATCH = ("demo-2.1-security_fix-1.patch", b"--- a/x\n+++ b/x\n@@ -1 +1 @@\n-old\n+new\n")
RECIPE = Path("packages") / "desktop" / "demo"
ARCHIVE = "demo-2.1-3.igos.src.tar.gz"


def _sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _package_yml(patches=None, extra_lines="") -> str:
    lines = [
        "name: demo",
        'version: "2.1"',
        "release: 3",
        "source:",
        f"- url: https://example.invalid/{TARBALL[0]}",
        f"  sha256: {_sha(TARBALL[1])}",
    ]
    if patches is not None:
        lines.append("patches:")
        for fname, pin in patches:
            lines.append(f"  - file: {fname}")
            if pin is not None:
                lines.append(f"    sha256: {pin}")
    return "\n".join(lines) + "\n" + extra_lines


@pytest.fixture
def workspace():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        pkg_dir = root / RECIPE
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "build.sh").write_text("#!/bin/bash\n:\n")
        (root / "build" / "patches").mkdir(parents=True)
        sources = root / "sources"
        sources.mkdir()
        (sources / TARBALL[0]).write_bytes(TARBALL[1])
        out = root / "out"
        out.mkdir()
        yield root, pkg_dir, sources, out


def _emit(workspace, yml: str, expect="ok"):
    root, pkg_dir, sources, out = workspace
    (pkg_dir / "package.yml").write_text(yml)
    meta = yaml.safe_load(yml)
    status, msg = _bsa.build_source_archive(pkg_dir, meta, sources, out, root)
    assert status == expect, f"expected {expect}, got {status}: {msg}"
    if expect != "ok":
        assert not list(out.iterdir()), "no archive may be written on a refusal"
    return msg


def _members(workspace) -> dict[str, bytes]:
    """Archive members by their path under the archive's top directory."""
    _, _, _, out = workspace
    with tarfile.open(out / ARCHIVE, "r:gz") as tf:
        return {
            m.name.split("/", 1)[1]: tf.extractfile(m).read()
            for m in tf.getmembers() if m.isfile()
        }


class TestEveryDeclaredPatchIsCarried:
    def test_a_build_patches_entry_lands_in_patches_with_its_declared_bytes(self, workspace):
        root, _, _, _ = workspace
        (root / "build" / "patches" / PATCH[0]).write_bytes(PATCH[1])
        _emit(workspace, _package_yml([(PATCH[0], _sha(PATCH[1]))]))
        members = _members(workspace)
        assert f"patches/{PATCH[0]}" in members, "the declared patch is not in the archive"
        assert _sha(members[f"patches/{PATCH[0]}"]) == _sha(PATCH[1])

    def test_a_recipe_local_entry_is_carried(self, workspace):
        _, pkg_dir, _, _ = workspace
        (pkg_dir / "patches").mkdir()
        (pkg_dir / "patches" / PATCH[0]).write_bytes(PATCH[1])
        _emit(workspace, _package_yml([(PATCH[0], _sha(PATCH[1]))]))
        assert _members(workspace)[f"patches/{PATCH[0]}"] == PATCH[1]

    def test_a_compressed_entry_is_carried_as_declared(self, workspace):
        # The build verifies a .gz patch on its compressed bytes; so does the
        # archive, and it carries them unexpanded.
        root, _, _, _ = workspace
        payload = b"\x1f\x8b\x08\x00compressed-patch-bytes"
        (root / "build" / "patches" / "demo-2.1-apng.patch.gz").write_bytes(payload)
        _emit(workspace, _package_yml([("demo-2.1-apng.patch.gz", _sha(payload))]))
        assert _members(workspace)["patches/demo-2.1-apng.patch.gz"] == payload

    def test_every_entry_of_several_is_carried(self, workspace):
        root, _, _, _ = workspace
        second = ("demo-2.1-gcc15-1.patch", b"--- a/y\n+++ b/y\n")
        for fname, payload in (PATCH, second):
            (root / "build" / "patches" / fname).write_bytes(payload)
        msg = _emit(workspace, _package_yml(
            [(PATCH[0], _sha(PATCH[1])), (second[0], _sha(second[1]))]))
        members = _members(workspace)
        assert members[f"patches/{PATCH[0]}"] == PATCH[1]
        assert members[f"patches/{second[0]}"] == second[1]
        assert "2 declared patch(es)" in msg

    def test_an_entry_with_no_tracked_copy_is_taken_from_the_sources_directory(self, workspace):
        # The build's second home for a declared patch: /sources holds
        # build/sources/ as well as build/patches/.
        _, _, sources, _ = workspace
        (sources / PATCH[0]).write_bytes(PATCH[1])
        msg = _emit(workspace, _package_yml([(PATCH[0], _sha(PATCH[1]))]))
        assert _members(workspace)[f"patches/{PATCH[0]}"] == PATCH[1]
        assert f"taken from sources/: {PATCH[0]}" in msg, msg

    def test_a_tracked_copy_wins_over_a_stale_sources_directory_copy(self, workspace):
        # build-intergenos.sh stages build/patches/ into /sources AFTER
        # build/sources/, so the tracked copy is the one the build applied.
        root, _, sources, _ = workspace
        (root / "build" / "patches" / PATCH[0]).write_bytes(PATCH[1])
        (sources / PATCH[0]).write_bytes(b"a stale download of another revision")
        msg = _emit(workspace, _package_yml([(PATCH[0], _sha(PATCH[1]))]))
        assert _members(workspace)[f"patches/{PATCH[0]}"] == PATCH[1]
        assert "taken from" not in msg


class TestAPatchThatCannotBeVerifiedRefusesTheArchive:
    def test_an_absent_patch_is_refused_by_name(self, workspace):
        msg = _emit(workspace, _package_yml([(PATCH[0], _sha(PATCH[1]))]), expect="fail")
        assert PATCH[0] in msg

    def test_the_control_present_patch_is_accepted(self, workspace):
        # The same recipe with the file present emits: the refusal above is
        # caused by the absence, not by the declaration.
        root, _, _, _ = workspace
        (root / "build" / "patches" / PATCH[0]).write_bytes(PATCH[1])
        _emit(workspace, _package_yml([(PATCH[0], _sha(PATCH[1]))]))

    def test_a_mismatched_patch_is_refused_naming_both_hashes(self, workspace):
        root, _, _, _ = workspace
        (root / "build" / "patches" / PATCH[0]).write_bytes(b"a different patch body")
        msg = _emit(workspace, _package_yml([(PATCH[0], _sha(PATCH[1]))]), expect="fail")
        assert PATCH[0] in msg
        assert _sha(PATCH[1]) in msg
        assert _sha(b"a different patch body") in msg

    def test_a_mismatched_sources_directory_copy_is_refused(self, workspace):
        _, _, sources, _ = workspace
        (sources / PATCH[0]).write_bytes(b"a different patch body")
        msg = _emit(workspace, _package_yml([(PATCH[0], _sha(PATCH[1]))]), expect="fail")
        assert PATCH[0] in msg

    def test_a_recipe_local_copy_that_contradicts_the_declaration_is_refused(self, workspace):
        # Both copies would claim patches/<file> in the archive; the one that
        # differs from the declaration is not the patch the build applied.
        root, pkg_dir, _, _ = workspace
        (root / "build" / "patches" / PATCH[0]).write_bytes(PATCH[1])
        (pkg_dir / "patches").mkdir()
        (pkg_dir / "patches" / PATCH[0]).write_bytes(b"an older local revision")
        msg = _emit(workspace, _package_yml([(PATCH[0], _sha(PATCH[1]))]), expect="fail")
        assert f"{RECIPE.as_posix()}/patches/{PATCH[0]}" in msg

    def test_a_declaration_without_a_sha256_is_refused(self, workspace):
        root, _, _, _ = workspace
        (root / "build" / "patches" / PATCH[0]).write_bytes(PATCH[1])
        msg = _emit(workspace, _package_yml([(PATCH[0], None)]), expect="fail")
        assert PATCH[0] in msg
        assert "sha256" in msg

    def test_an_entry_naming_a_path_is_refused(self, workspace):
        msg = _emit(workspace, _package_yml([("../../outside.patch", "a" * 64)]),
                    expect="fail")
        assert "../../outside.patch" in msg

    def test_a_block_the_two_readers_see_differently_is_refused(self, workspace):
        # A bare string entry is applied by the Python-tier builder
        # (igos-build/parser.py) and invisible to the tree's stdlib parser the
        # chroot uses; an archive built from either reading alone could be short.
        root, _, _, _ = workspace
        (root / "build" / "patches" / PATCH[0]).write_bytes(PATCH[1])
        yml = _package_yml([(PATCH[0], _sha(PATCH[1]))]).replace(
            "patches:\n", "patches:\n  - demo-2.1-bare-string.patch\n")
        msg = _emit(workspace, yml, expect="fail")
        assert "demo-2.1-bare-string.patch" in msg


class TestSourcesExtraEntriesForPatchesStayValid:
    def test_the_extras_copy_is_kept_beside_the_patches_copy(self, workspace):
        # A recipe that already lists its build/patches/ patch in sources_extra
        # keeps that declaration's member: sources_extra is honoured as written.
        root, _, _, _ = workspace
        (root / "build" / "patches" / PATCH[0]).write_bytes(PATCH[1])
        _emit(workspace, _package_yml(
            [(PATCH[0], _sha(PATCH[1]))],
            extra_lines=f"sources_extra:\n- build/patches/{PATCH[0]}\n"))
        members = _members(workspace)
        assert members[f"patches/{PATCH[0]}"] == PATCH[1]
        assert members[f"extras/build/patches/{PATCH[0]}"] == PATCH[1]


class TestTheArchiveStatesWhatItCarries:
    def test_readme_names_patches_as_every_patch_the_build_applies(self, workspace):
        root, _, _, _ = workspace
        (root / "build" / "patches" / PATCH[0]).write_bytes(PATCH[1])
        _emit(workspace, _package_yml([(PATCH[0], _sha(PATCH[1]))]))
        readme = _members(workspace)["README.SOURCES"].decode()
        assert "patches/" in readme
        assert "every patch the build applies" in readme
        assert "This archive is the complete corresponding source" in readme

    def test_two_runs_produce_identical_bytes(self, workspace):
        root, _, _, out = workspace
        (root / "build" / "patches" / PATCH[0]).write_bytes(PATCH[1])
        digests = []
        for _ in range(2):
            _emit(workspace, _package_yml([(PATCH[0], _sha(PATCH[1]))]))
            digests.append(_sha((out / ARCHIVE).read_bytes()))
            (out / ARCHIVE).unlink()
        assert digests[0] == digests[1]


class TestTheRecipeDirectoryTravelsWhole:
    FILES = {
        "files/usr/lib/sysusers.d/demo.conf": b"u demo - - /var/lib/demo\n",
        "demo.service": b"[Service]\nExecStart=/usr/bin/demo\n",
        "configs/nested/demo.conf": b"key = value\n",
        "patches/series": b"0001-local.patch\n",
    }

    def _plant(self, pkg_dir):
        for rel, payload in self.FILES.items():
            (pkg_dir / rel).parent.mkdir(parents=True, exist_ok=True)
            (pkg_dir / rel).write_bytes(payload)

    def test_every_recipe_file_rides_at_its_path(self, workspace):
        _, pkg_dir, _, _ = workspace
        self._plant(pkg_dir)
        _emit(workspace, _package_yml())
        members = _members(workspace)
        for rel, payload in self.FILES.items():
            assert members.get(rel) == payload, f"{rel} is not in the archive as the tree holds it"
        assert "build.sh" in members and "package.yml" in members

    def test_an_executable_helper_keeps_its_executable_bit(self, workspace):
        root, pkg_dir, _, out = workspace
        hook = pkg_dir / "hooks" / "post-install.sh"
        hook.parent.mkdir()
        hook.write_text("#!/bin/sh\n:\n")
        hook.chmod(0o755)
        _emit(workspace, _package_yml())
        with tarfile.open(out / ARCHIVE, "r:gz") as tf:
            mode = tf.getmember("demo-2.1-3/hooks/post-install.sh").mode
        assert mode == 0o755

    def test_the_churn_the_fingerprint_ignores_is_not_carried(self, workspace):
        _, pkg_dir, _, _ = workspace
        self._plant(pkg_dir)
        (pkg_dir / "__pycache__").mkdir()
        (pkg_dir / "__pycache__" / "helper.cpython-314.pyc").write_bytes(b"\x00bytecode")
        (pkg_dir / "demo.service~").write_text("editor backup\n")
        (pkg_dir / "demo.service.orig").write_text("patch leftover\n")
        _emit(workspace, _package_yml())
        members = _members(workspace)
        assert not [m for m in members if "__pycache__" in m or m.endswith(("~", ".orig"))]
        assert "demo.service" in members

    def test_a_symbolic_link_is_refused(self, workspace):
        _, pkg_dir, _, _ = workspace
        (pkg_dir / "hosts").symlink_to("/etc/hosts")
        msg = _emit(workspace, _package_yml(), expect="fail")
        assert f"{RECIPE.as_posix()}/hosts" in msg
        assert "symbolic link" in msg

    def test_a_recipe_file_that_would_shadow_a_generated_member_is_refused(self, workspace):
        _, pkg_dir, _, _ = workspace
        (pkg_dir / "README.SOURCES").write_text("not the generated text\n")
        msg = _emit(workspace, _package_yml(), expect="fail")
        assert "README.SOURCES" in msg

    def test_readme_lists_the_rest_of_the_recipe_directory(self, workspace):
        _, pkg_dir, _, _ = workspace
        self._plant(pkg_dir)
        _emit(workspace, _package_yml())
        readme = _members(workspace)["README.SOURCES"].decode()
        for entry in ("configs/", "demo.service", "files/"):
            assert f"  {entry}" in readme, f"README.SOURCES does not list {entry}"
        assert "the rest of the recipe directory" in readme


class TestWhatBuildShReadsFromTheTreeIsCarried:
    def _build_sh(self, pkg_dir, body):
        (pkg_dir / "build.sh").write_text("#!/bin/bash\n" + body)

    def test_an_igos_source_root_read_rides_at_extras(self, workspace):
        root, pkg_dir, _, _ = workspace
        (root / "assets" / "theme").mkdir(parents=True)
        (root / "assets" / "theme" / "bg.png").write_bytes(b"\x89PNG-greeter")
        self._build_sh(pkg_dir, 'cp "${IGOS_SOURCE_ROOT:-/mnt/intergenos}/assets/theme/bg.png" "$WORK/"\n')
        _emit(workspace, _package_yml())
        members = _members(workspace)
        assert members.get("extras/assets/theme/bg.png") == b"\x89PNG-greeter"
        assert "extras/" in members["README.SOURCES"].decode()

    def test_a_literal_tree_read_rides_at_extras(self, workspace):
        root, pkg_dir, _, _ = workspace
        (root / "scripts").mkdir()
        (root / "scripts" / "helper.sh").write_text("helper\n")
        self._build_sh(pkg_dir, "source /mnt/intergenos/scripts/helper.sh\n")
        _emit(workspace, _package_yml())
        assert _members(workspace).get("extras/scripts/helper.sh") == b"helper\n"

    def test_a_path_named_only_in_a_comment_is_not_carried(self, workspace):
        root, pkg_dir, _, _ = workspace
        (root / "docs").mkdir()
        (root / "docs" / "notes.md").write_text("notes\n")
        self._build_sh(pkg_dir, "# see /mnt/intergenos/docs/notes.md\n:  # and /mnt/intergenos/docs/notes.md\n")
        _emit(workspace, _package_yml())
        assert "extras/docs/notes.md" not in _members(workspace)

    def test_a_read_that_leaves_the_tree_is_refused(self, workspace):
        _, pkg_dir, _, _ = workspace
        self._build_sh(pkg_dir, "cat /mnt/intergenos/../outside/secret\n")
        msg = _emit(workspace, _package_yml(), expect="fail")
        assert "../outside/secret" in msg

    def test_an_undeclared_tree_directory_read_is_refused(self, workspace):
        root, pkg_dir, _, _ = workspace
        (root / "config" / "fragments").mkdir(parents=True)
        (root / "config" / "fragments" / "a.config").write_text("CONFIG_A=y\n")
        self._build_sh(pkg_dir, "cat /mnt/intergenos/config/fragments/*.config\n")
        msg = _emit(workspace, _package_yml(), expect="fail")
        assert "config/fragments" in msg

    def test_the_control_declared_directory_read_is_accepted(self, workspace):
        root, pkg_dir, _, _ = workspace
        (root / "config" / "fragments").mkdir(parents=True)
        (root / "config" / "fragments" / "a.config").write_text("CONFIG_A=y\n")
        self._build_sh(pkg_dir, "cat /mnt/intergenos/config/fragments/*.config\n")
        _emit(workspace, _package_yml(
            extra_lines="sources_extra:\n- config/fragments/a.config\n"))
        assert _members(workspace)["extras/config/fragments/a.config"] == b"CONFIG_A=y\n"

    def test_a_patch_build_sh_applies_from_igos_patches_rides_in_patches(self, workspace):
        root, pkg_dir, _, _ = workspace
        docs = ("demo-2.1-install_docs-1.patch", b"--- a/Makefile\n+++ b/Makefile\n")
        (root / "build" / "patches" / docs[0]).write_bytes(docs[1])
        self._build_sh(pkg_dir, f"patch -Np1 -i $IGOS_PATCHES/{docs[0]}\n")
        _emit(workspace, _package_yml())
        assert _members(workspace).get(f"patches/{docs[0]}") == docs[1]

    def test_a_versioned_igos_sources_read_of_a_tracked_patch_rides_in_patches(self, workspace):
        root, pkg_dir, _, _ = workspace
        payload = b"--- a/src/x.c\n+++ b/src/x.c\n"
        (root / "build" / "patches" / "demo-2.1-xbm-1.patch").write_bytes(payload)
        self._build_sh(pkg_dir, 'patch -Np1 -i "${IGOS_SOURCES}/demo-${PKG_VERSION}-xbm-1.patch"\n')
        _emit(workspace, _package_yml())
        assert _members(workspace).get("patches/demo-2.1-xbm-1.patch") == payload


VENDOR = ("demo-2.1-vendor.tar.xz", b"VENDORED-DEPENDENCY-SET")
BUILD_ARTIFACT = ("build_artifacts:\n- name: demo-${version}-vendor.tar.xz\n"
                  "  generated_by: cargo-vendor\n")


class TestTheCacheSideInputsAreCarried:
    def _build_sh(self, pkg_dir, body):
        (pkg_dir / "build.sh").write_text("#!/bin/bash\n" + body)

    def test_a_build_artifacts_entry_rides_beside_the_upstream_tarball(self, workspace):
        _, _, sources, _ = workspace
        (sources / VENDOR[0]).write_bytes(VENDOR[1])
        msg = _emit(workspace, _package_yml(extra_lines=BUILD_ARTIFACT))
        members = _members(workspace)
        assert members.get(VENDOR[0]) == VENDOR[1]
        assert members.get(f"{VENDOR[0]}.sha256") == f"{_sha(VENDOR[1])}  {VENDOR[0]}\n".encode()
        assert f"1 cache-side input(s): {VENDOR[0]}" in msg

    def test_a_file_build_sh_reads_from_the_sources_directory_rides_with_its_hash(self, workspace):
        _, pkg_dir, sources, _ = workspace
        go_vendor = ("demo-2.1-go-vendor.tar.xz", b"GO-MODULE-SET")
        (sources / go_vendor[0]).write_bytes(go_vendor[1])
        self._build_sh(pkg_dir, 'tar -xf "${IGOS_SOURCES}/demo-${PKG_VERSION}-go-vendor.tar.xz"\n')
        _emit(workspace, _package_yml())
        members = _members(workspace)
        assert members.get(go_vendor[0]) == go_vendor[1]
        assert members.get(f"{go_vendor[0]}.sha256") == f"{_sha(go_vendor[1])}  {go_vendor[0]}\n".encode()

    def test_a_directory_input_rides_whole_with_one_manifest(self, workspace):
        _, pkg_dir, sources, _ = workspace
        ext = sources / "demo-externals"
        (ext / "sub").mkdir(parents=True)
        (ext / "a-1.0.tar.gz").write_bytes(b"EXTERNAL-A")
        (ext / "sub" / "b-2.0.zip").write_bytes(b"EXTERNAL-B")
        self._build_sh(pkg_dir, 'for f in "${IGOS_SOURCES}"/demo-externals/*; do\n'
                                '    ln -s "$f" .\ndone\n')
        _emit(workspace, _package_yml())
        members = _members(workspace)
        assert members.get("demo-externals/a-1.0.tar.gz") == b"EXTERNAL-A"
        assert members.get("demo-externals/sub/b-2.0.zip") == b"EXTERNAL-B"
        assert members.get("demo-externals.sha256") == (
            f"{_sha(b'EXTERNAL-A')}  demo-externals/a-1.0.tar.gz\n"
            f"{_sha(b'EXTERNAL-B')}  demo-externals/sub/b-2.0.zip\n").encode()
        assert "demo-externals/" in members["README.SOURCES"].decode()

    def test_an_absent_build_artifacts_entry_is_refused_by_name(self, workspace):
        msg = _emit(workspace, _package_yml(extra_lines=BUILD_ARTIFACT), expect="fail")
        assert VENDOR[0] in msg

    def test_an_absent_sources_read_is_refused_by_name(self, workspace):
        _, pkg_dir, _, _ = workspace
        self._build_sh(pkg_dir, 'tar -xf "${IGOS_SOURCES}/demo-${PKG_VERSION}-go-vendor.tar.xz"\n')
        msg = _emit(workspace, _package_yml(), expect="fail")
        assert "demo-2.1-go-vendor.tar.xz" in msg

    def test_a_linked_input_is_refused(self, workspace):
        root, _, sources, _ = workspace
        (root / "elsewhere").write_bytes(b"NOT-IN-THE-CACHE")
        (sources / VENDOR[0]).symlink_to(root / "elsewhere")
        msg = _emit(workspace, _package_yml(extra_lines=BUILD_ARTIFACT), expect="fail")
        assert "symbolic link" in msg

    def test_a_link_inside_a_directory_input_is_refused(self, workspace):
        root, pkg_dir, sources, _ = workspace
        (sources / "demo-externals").mkdir()
        (sources / "demo-externals" / "a-1.0.tar.gz").write_bytes(b"EXTERNAL-A")
        (root / "elsewhere").write_bytes(b"NOT-IN-THE-CACHE")
        (sources / "demo-externals" / "b").symlink_to(root / "elsewhere")
        self._build_sh(pkg_dir, 'ls "${IGOS_SOURCES}/demo-externals"\n')
        msg = _emit(workspace, _package_yml(), expect="fail")
        assert "symbolic link" in msg

    def test_an_entry_that_is_also_a_source_entry_rides_once(self, workspace):
        _, _, sources, _ = workspace
        (sources / VENDOR[0]).write_bytes(VENDOR[1])
        yml = _package_yml(extra_lines=BUILD_ARTIFACT).replace(
            "source:\n", f"source:\n- url: https://example.invalid/{VENDOR[0]}\n"
                         f"  sha256: {_sha(VENDOR[1])}\n", 1)
        msg = _emit(workspace, yml)
        assert _members(workspace).get(VENDOR[0]) == VENDOR[1]
        assert "cache-side" not in msg

    def test_a_read_still_holding_a_variable_is_not_refused(self, workspace):
        _, pkg_dir, _, _ = workspace
        self._build_sh(pkg_dir, 'for a in x y; do tar -xf "${IGOS_SOURCES}/${a}.tar.xz"; done\n')
        _emit(workspace, _package_yml())

    def test_two_runs_with_cache_side_inputs_produce_identical_bytes(self, workspace):
        _, pkg_dir, sources, out = workspace
        (sources / VENDOR[0]).write_bytes(VENDOR[1])
        (sources / "demo-externals").mkdir()
        (sources / "demo-externals" / "a-1.0.tar.gz").write_bytes(b"EXTERNAL-A")
        self._build_sh(pkg_dir, 'ls "${IGOS_SOURCES}/demo-externals"\n')
        _emit(workspace, _package_yml(extra_lines=BUILD_ARTIFACT))
        first = (out / ARCHIVE).read_bytes()
        (out / ARCHIVE).unlink()
        _emit(workspace, _package_yml(extra_lines=BUILD_ARTIFACT))
        assert (out / ARCHIVE).read_bytes() == first

    def test_an_input_named_like_a_generated_member_is_refused(self, workspace):
        _, pkg_dir, sources, _ = workspace
        (sources / "README.SOURCES").write_bytes(b"NOT-THE-GENERATED-README")
        self._build_sh(pkg_dir, 'cat "${IGOS_SOURCES}/README.SOURCES"\n')
        msg = _emit(workspace, _package_yml(), expect="fail")
        assert "README.SOURCES would collide" in msg
