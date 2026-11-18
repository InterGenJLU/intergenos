#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""ImageMagick ships a security policy under which it starts no delegate program.

The recipe installs upstream's limited policy file as /etc/ImageMagick-7/policy.xml
and adds to it one rule, taken verbatim from upstream's secure file:

    <policy domain="delegate" rights="none" pattern="*"/>

The limited file refuses to read PDF, PostScript, SVG, MVG, TXT and XPS by coder
name, but other names reach the same programs. Under the limited file alone the
built magick starts Ghostscript for a file read as AI, EPDF, PDFA, EPI, EPS, EPSF,
EPSI, EPT, EPT2, EPT3 or pocketmod, for an EPS file by its extension and for EPT
content under a .png name; Inkscape for SVGZ read by name; and darktable-cli for
a camera raw file. The delegate rule refuses every one of those programs.

The first tests fire the recipe's own do_install against a staged stand-in of the
limited file and hold its edit to the decision: the rule present once and
uncommented, on the line after the limited file's commented copy of it, the rest
of the file unchanged, and a staged file that is not the expected limited file
refused, so the build stops.

The last tests run the built magick, from the archive IGOS_IMAGEMAGICK_ARCHIVE
names, with call-counting stand-ins for gs, inkscape and darktable-cli first on
PATH. Every read runs twice: under the shipped policy, where no stand-in may be
started, and under the shipped policy less the rule (the limited file alone),
where the read's program must be started. A read that starts nothing under the
limited file proves nothing about the shipped one, so it fails the test. The
runs happen inside a user and mount namespace that hides the host's own
/etc/ImageMagick-7, so the archive's policy is the only one loaded, and
`magick -list policy` is checked for that. Without the variable those tests
skip and say that nothing was verified.
"""
import gzip
import os
import pathlib
import re
import struct
import subprocess

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
RECIPE = REPO_ROOT / "packages/desktop/imagemagick"
BUILD_SH = RECIPE / "build.sh"
ARCHIVE_ENV = "IGOS_IMAGEMAGICK_ARCHIVE"

COMMENTED = '  <!-- <policy domain="delegate" rights="none" pattern="*"/> -->'
RULE = '  <policy domain="delegate" rights="none" pattern="*"/>'

# The limited file's shape around the rule: its coder line, the commented copy
# of the delegate rule with its own comment, and the next optional rule.
HEAD = ('<?xml version="1.0" encoding="UTF-8"?>\n'
        '<policymap>\n'
        '  <policy domain="coder" rights="write" pattern="{MVG,PDF,PS,SVG,TXT,XPS}"/>\n'
        '  <!-- Optional: disable execution of all delegates. -->\n')
TAIL = ('\n'
        '  <!-- Optional: disable loading of all image filter modules. -->\n'
        '  <!-- <policy domain="filter" rights="none" pattern="*"/> -->\n'
        '</policymap>\n')

STUB_MAKE = """#!/bin/bash
set -e
for a in "$@"; do case "$a" in DESTDIR=*) d="${a#DESTDIR=}";; esac; done
[ "${!#}" = install ] || { echo "stub make: expected the install target" >&2; exit 2; }
mkdir -p "$d/etc/ImageMagick-7"
cp "$STANDIN" "$d/etc/ImageMagick-7/policy.xml"
"""


def fire_do_install(tmp_path, standin_text):
    """Source the recipe and run its do_install, with a make that stages
    standin_text as the installed policy file. Returns (rc, stderr, policy)."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    make = bindir / "make"
    make.write_text(STUB_MAKE)
    make.chmod(0o755)
    standin = tmp_path / "policy-limited.xml"
    standin.write_text(standin_text)
    destdir = tmp_path / "destdir"
    env = {"PATH": f"{bindir}:/usr/bin:/bin", "HOME": str(tmp_path), "LC_ALL": "C",
           "DESTDIR": str(destdir), "STANDIN": str(standin)}
    proc = subprocess.run(["bash", "-c", 'set -e; source "$1"; do_install', "fire", str(BUILD_SH)],
                          env=env, cwd=tmp_path, capture_output=True, text=True, timeout=60)
    return proc.returncode, proc.stderr, destdir / "etc/ImageMagick-7/policy.xml"


def test_do_install_adds_the_rule_once_after_the_commented_copy(tmp_path):
    rc, err, policy = fire_do_install(tmp_path, HEAD + COMMENTED + "\n" + TAIL)
    assert rc == 0, f"do_install failed on the limited file's shape: {err}"
    shipped = policy.read_text()
    assert shipped == HEAD + COMMENTED + "\n" + RULE + "\n" + TAIL, (
        "the staged policy is not the limited file with the delegate rule on the "
        f"line after its commented copy:\n{shipped}")
    assert shipped.splitlines().count(RULE) == 1


@pytest.mark.parametrize("name, text", [
    ("no commented copy", HEAD + TAIL),
    ("two commented copies", HEAD + COMMENTED + "\n" + COMMENTED + "\n" + TAIL),
    ("the rule already active", HEAD + COMMENTED + "\n" + RULE + "\n" + TAIL),
])
def test_do_install_refuses_a_policy_it_does_not_expect(tmp_path, name, text):
    rc, err, _ = fire_do_install(tmp_path, text)
    assert rc != 0, f"do_install accepted a staged policy with {name}"
    assert "is not the limited file this recipe expects" in err, err


# The reads that start a program under the limited file alone, as measured on a
# built 7.1.2-36 r2 archive: id, the arguments after magick, the program.
CELLS = [
    ("9.ai", ["ai:{w}/w.pdf", "{o}/9-ai.png"], "gs"),
    ("9.epdf", ["epdf:{w}/w.pdf", "{o}/9-epdf.png"], "gs"),
    ("9.pdfa", ["pdfa:{w}/w.pdf", "{o}/9-pdfa.png"], "gs"),
    ("9.epi", ["epi:{w}/w.eps", "{o}/9-epi.png"], "gs"),
    ("9.eps", ["eps:{w}/w.eps", "{o}/9-eps.png"], "gs"),
    ("9.epsf", ["epsf:{w}/w.eps", "{o}/9-epsf.png"], "gs"),
    ("9.epsi", ["epsi:{w}/w.eps", "{o}/9-epsi.png"], "gs"),
    ("9.ept", ["ept:{w}/w.ept", "{o}/9-ept.png"], "gs"),
    ("9.ept2", ["ept2:{w}/w.ept", "{o}/9-ept2.png"], "gs"),
    ("9.ept3", ["ept3:{w}/w.ept", "{o}/9-ept3.png"], "gs"),
    ("f.eps", ["{w}/w.eps", "{o}/f-eps.png"], "gs"),
    ("f.pocketmod", ["pocketmod:{w}/w.pdf", "{o}/f-pocketmod.png"], "gs"),
    ("f.ept-as-png", ["{w}/ept-as.png", "{o}/f-ept-as.png"], "gs"),
    ("f.svgz-name-ink", ["svgz:{w}/f.svgz", "{o}/f-svgzn.png"], "inkscape"),
    ("a.raw-ext-dt", ["{w}/cam.dng", "{o}/a-raw-ext.png"], "darktable-cli"),
    ("a.raw-prefix-dt", ["dng:{w}/cam.dng", "{o}/a-raw-prefix.png"], "darktable-cli"),
    ("a.raw-content-dt", ["{w}/cam-as.png", "{o}/a-raw-content.png"], "darktable-cli"),
    ("a.raw-content-id", ["identify", "{w}/cam-as.png"], "darktable-cli"),
]
STUBS = ("gs", "inkscape", "darktable-cli")

# Hides the host's own policy directory, so only MAGICK_CONFIGURE_PATH's loads,
# and puts the archive's modules where a host build of the same series keeps its
# own, so no coder can load from the host.
NAMESPACE_SH = ('set -e; empty=$1; modules=$2; shift 2; '
                'if [ -d /etc/ImageMagick-7 ]; then mount --bind "$empty" /etc/ImageMagick-7; fi; '
                'host=/usr/lib/$(basename "$modules"); '
                'if [ -d "$host" ]; then mount --bind "$modules" "$host"; fi; '
                'exec "$@"')


def camera_raw_fixture():
    """A little-endian TIFF holding one 16x16 16-bit CFA strip with the DNG tags
    (DNGVersion 1.4.0.0, UniqueCameraModel, a 2x2 RGGB CFA pattern): 758 bytes."""
    width = height = 16
    data = bytes(range(256)) * 2
    entries = []

    def add(tag, typ, vals):
        if typ == 2:
            raw = vals.encode() + b"\0"
            entries.append((tag, typ, len(raw), raw))
            return
        fmt = {1: "B", 3: "H", 4: "I"}[typ]
        entries.append((tag, typ, len(vals), struct.pack("<" + fmt * len(vals), *vals)))

    for tag, typ, vals in ((254, 4, [0]), (256, 4, [width]), (257, 4, [height]), (258, 3, [16]),
                           (259, 3, [1]), (262, 3, [32803]), (271, 2, "IGOS"), (272, 2, "fixture"),
                           (273, 4, [0]), (277, 3, [1]), (278, 4, [height]), (279, 4, [len(data)]),
                           (284, 3, [1]), (33421, 3, [2, 2]), (33422, 1, [0, 1, 1, 2]),
                           (50706, 1, [1, 4, 0, 0]), (50708, 2, "IGOS fixture")):
        add(tag, typ, vals)
    entries.sort()
    extra = 8 + 2 + 12 * len(entries) + 4
    blob, records = b"", []
    for tag, typ, count, raw in entries:
        if len(raw) <= 4:
            records.append(struct.pack("<HHI", tag, typ, count) + raw.ljust(4, b"\0"))
        else:
            records.append(struct.pack("<HHI", tag, typ, count) + struct.pack("<I", extra + len(blob)))
            blob += raw + (b"\0" if len(raw) % 2 else b"")
    strip = extra + len(blob)
    records = [r if struct.unpack("<H", r[:2])[0] != 273 else r[:8] + struct.pack("<I", strip)
               for r in records]
    return (b"II*\0" + struct.pack("<I", 8) + struct.pack("<H", len(entries)) + b"".join(records)
            + b"\0\0\0\0" + blob + data)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    archive = os.environ.get(ARCHIVE_ENV)
    if not archive:
        pytest.skip(f"NOT VERIFIED: {ARCHIVE_ENV} names no built imagemagick archive, so no built "
                    "magick ran and nothing about the built policy was checked")
    base = tmp_path_factory.mktemp("built")
    root = base / "root"
    root.mkdir()
    subprocess.run(["tar", "-xzf", archive, "-C", str(root)], check=True, timeout=300)
    shipped = (root / "etc/ImageMagick-7/policy.xml").read_text()
    lib = root / "usr/lib"
    modules = sorted(lib.glob("ImageMagick-*/modules-*"))
    assert len(modules) == 1, f"the archive holds {len(modules)} module directories: {modules}"

    def config(name, policy_text):
        cfg = base / name
        cfg.mkdir()
        (cfg / "policy.xml").write_text(policy_text)
        (cfg / "delegates.xml").write_bytes((root / "etc/ImageMagick-7/delegates.xml").read_bytes())
        return cfg

    lines = shipped.splitlines(keepends=True)
    limited = "".join(line for line in lines if line.rstrip("\n") != RULE)
    configs = {"shipped": config("cfg-shipped", shipped), "limited": config("cfg-limited", limited)}
    empty, home, tmpdir, out, calls, stubs, work = (base / d for d in
                                                     ("empty", "home", "tmp", "out", "calls", "stubs", "work"))
    for d in (empty, home, tmpdir, out, calls, stubs, work):
        d.mkdir()
    for prog in STUBS:
        stub = stubs / prog
        stub.write_text(f"#!/bin/sh\necho \"$*\" >> '{calls / prog}.log'\nexit 1\n")
        stub.chmod(0o755)

    def run(policy, args):
        env = {"PATH": f"{stubs}:/usr/bin:/bin", "HOME": str(home), "TMPDIR": str(tmpdir), "LC_ALL": "C",
               "LD_LIBRARY_PATH": str(lib), "MAGICK_CONFIGURE_PATH": str(configs[policy]),
               "MAGICK_CODER_MODULE_PATH": str(modules[0] / "coders"),
               "MAGICK_FILTER_MODULE_PATH": str(modules[0] / "filters")}
        before = {p: count(calls / f"{p}.log") for p in STUBS}
        argv = [a.format(w=work, o=out) for a in args]
        proc = subprocess.run(["unshare", "--user", "--map-root-user", "--mount", "--net", "sh", "-c",
                               NAMESPACE_SH, "namespace", str(empty), str(modules[0].parent),
                               str(root / "usr/bin/magick"), *argv],
                              env=env, capture_output=True, text=True, timeout=180)
        started = {p: count(calls / f"{p}.log") - before[p] for p in STUBS}
        return proc, started

    version = re.search(r'^version: "([^"]+)"', (RECIPE / "package.yml").read_text(), re.M).group(1)
    proc, _ = run("shipped", ["-version"])
    assert proc.returncode == 0 and f"ImageMagick {version} " in proc.stdout, (
        f"the archive's magick does not run as {version} here: {proc.stdout}{proc.stderr}")
    proc, _ = run("shipped", ["-list", "policy"])
    paths = [line.split(":", 1)[1].strip() for line in proc.stdout.splitlines() if line.startswith("Path:")]
    assert paths == [str(configs["shipped"] / "policy.xml")], (
        f"policy files loaded besides the archive's: {paths}")
    for args in (["-size", "8x8", "xc:white", "{w}/w.pdf"], ["-size", "8x8", "xc:white", "{w}/w.eps"],
                 ["-size", "8x8", "xc:white", "{w}/w.ept"]):
        proc, started = run("shipped", args)
        assert proc.returncode == 0 and not any(started.values()), (args, proc.stderr, started)
    (work / "ept-as.png").write_bytes((work / "w.ept").read_bytes())
    (work / "f.svgz").write_bytes(gzip.compress(
        b'<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8">'
        b'<rect width="8" height="8" fill="red"/></svg>\n', mtime=0))
    (work / "cam.dng").write_bytes(camera_raw_fixture())
    (work / "cam-as.png").write_bytes(camera_raw_fixture())
    return {"shipped": shipped, "run": run}


def count(log):
    return len(log.read_text().splitlines()) if log.exists() else 0


def test_the_built_policy_carries_the_rule_once_uncommented(built):
    assert built["shipped"].splitlines().count(RULE) == 1, (
        "the archive's /etc/ImageMagick-7/policy.xml does not carry the delegate rule once")


@pytest.mark.parametrize("cell, args, program", CELLS, ids=[c[0] for c in CELLS])
def test_the_built_magick_starts_no_delegate_program(built, cell, args, program):
    _, red = built["run"]("limited", args)
    assert red[program] >= 1, (
        f"{cell}: under the limited file alone {program} was not started, so this read cannot "
        f"show what the shipped policy refuses (started: {red})")
    proc, green = built["run"]("shipped", args)
    assert not any(green.values()), (
        f"{cell}: the shipped policy let magick start {green}: {proc.stderr}")
