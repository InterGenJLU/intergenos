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
    """

    def __init__(self, root: Path, scratch: Path, owner=_uid):
        self.root, self.owner = Path(root), owner
        self.asked: list[tuple[str, str, int]] = []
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
                status, path = decide(mirror.root, self.path, mirror.owner)
                mirror.asked.append((self.command, self.path, status))
                self.send_response(status)
                self.send_header("Content-Length",
                                 str(path.stat().st_size if path else 0))
                self.end_headers()
                if path and self.command == "GET":
                    with path.open("rb") as source:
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
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
