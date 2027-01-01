# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A download server for tests that answers as the package mirror does.

The mirror runs Apache.  Its settings show four facts, and this server follows
them:

1. The server's account owns nothing below the site's root.  A file is served
   only when others may read it and may enter every folder on the way to it.
2. A symbolic link is followed only when the link and its target have the same
   owner; a link to nothing is refused, not reported as missing.
3. No rule names ``current``, so any other link beside it is answered alike.
4. The site speaks https.

Not copied: directory listings (501), links that leave the site (refused),
byte ranges, the styled error pages, and anything the server may cache.

``SSH`` is the mirror's other door: a program to put in front of the real ssh.
"""

from __future__ import annotations

import http.server
import shutil
import ssl
import stat
import subprocess
import threading
from pathlib import Path
from urllib.parse import unquote


# Runs the remote command on this machine.  MIRROR_SPOIL is run in the new
# snapshot after each upload into it, MIRROR_BEFORE_SWITCH in the folder of the
# snapshots right before clients are switched.
SSH = """#!/bin/bash
while [ $# -gt 0 ]; do
    case "$1" in -p|-o|-l) shift 2 ;; -*) shift ;; *) break ;; esac
done
shift
export PATH=/usr/bin:/bin
umask "$MIRROR_UMASK"
if [ "$1 $2" = "bash -s" ] && [ $# = 6 ]; then
    (cd "$4" && eval "$MIRROR_BEFORE_SWITCH")
fi
if [ "$1 $2" = "rsync --server" ]; then
    /bin/sh -c "$*" || exit
    snapshot="${!#}"
    (cd "${snapshot%sources/}" && eval "$MIRROR_SPOIL") 2>/dev/null
    exit 0
fi
exec /bin/sh -c "$*"
"""


def _uid(state) -> int:
    return state.st_uid


def decide(root: Path, target: str, owner=_uid) -> tuple[int, Path | None]:
    """The status for one request target, and the file to send with a 200."""
    names = [n for n in unquote(target.split("?", 1)[0]).split("/") if n]
    if any(n in (".", "..") or "\0" in n for n in names):
        return 400, None
    root = root.resolve()
    here = root
    for name in names:
        # The kernel lets the server's account look inside a folder only when
        # others may enter it, and that holds for every folder below the root.
        for folder in (here, *here.parents):
            if folder == root:
                break
            if folder.is_dir() and not folder.stat().st_mode & stat.S_IXOTH:
                return 403, None
        here = here / name
        try:
            entry = here.lstat()
        except (FileNotFoundError, NotADirectoryError):
            return 404, None
        if stat.S_ISLNK(entry.st_mode):
            try:
                there = here.stat()
            except OSError:
                return 403, None
            if owner(entry) != owner(there):
                return 403, None
            here = here.resolve()
            if root not in here.parents:
                return 403, None
    state = here.stat()
    if stat.S_ISDIR(state.st_mode):
        return 501, None
    if not stat.S_ISREG(state.st_mode) or not state.st_mode & stat.S_IROTH:
        return 403, None
    return 200, here


class MirrorStandIn:
    """``with MirrorStandIn(site_root, scratch) as mirror:`` serves on loopback.

    ``mirror.url`` is the https address and ``mirror.certificate`` the file a
    client has to trust; curl takes it from CURL_CA_BUNDLE.  ``mirror.asked``
    lists every request as (method, target, status).

    ``fault`` is called with each target before it is answered and may plant
    what the real mirror does not do: "silent" leaves the client without an
    answer (status 0), "redirect" sends it to the same file by another way,
    "changed" sends the file with another first byte.
    """

    def __init__(self, root: Path, scratch: Path, owner=_uid,
                 fault=lambda target: None):
        self.root, self.owner, self.fault = Path(root).resolve(), owner, fault
        self.asked: list[tuple[str, str, int]] = []
        self.closing = threading.Event()
        self.certificate = Path(scratch) / "mirror-certificate.pem"
        key = Path(scratch) / "mirror-key.pem"
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt",
             "ec_paramgen_curve:prime256v1", "-nodes", "-days", "2",
             "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
             "-keyout", str(key), "-out", str(self.certificate)],
            check=True, capture_output=True)
        mirror = self

        class Handler(http.server.BaseHTTPRequestHandler):
            timeout = 30

            def answer(self):
                fault = mirror.fault(self.path)
                if fault == "silent":
                    mirror.asked.append((self.command, self.path, 0))
                    mirror.closing.wait(60)
                    self.close_connection = True
                    return
                status, path = decide(mirror.root, self.path, mirror.owner)
                where = None
                if fault == "redirect" and path:
                    status, where, path = 302, path.relative_to(mirror.root), None
                mirror.asked.append((self.command, self.path, status))
                self.send_response(status)
                if where:
                    self.send_header("Location", f"/{where}")
                self.send_header("Content-Length",
                                 str(path.stat().st_size if path else 0))
                self.end_headers()
                if path and self.command == "GET":
                    with path.open("rb") as source:
                        if fault == "changed":
                            self.wfile.write(bytes([source.read(1)[0] ^ 1]))
                        shutil.copyfileobj(source, self.wfile)

            do_GET = do_HEAD = answer

            def log_message(self, *_):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.certificate, key)
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.url = "https://127.0.0.1:%d" % self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> "MirrorStandIn":
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.closing.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
