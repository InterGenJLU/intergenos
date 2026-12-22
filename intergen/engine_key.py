# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The key a local engine asks for.

An engine started without a key does the work of whoever reaches its port, and a page open in a
browser on this machine can reach it. So each start gives its engine a key of its own:

  * 256 random bits, made for that start. The key is never put in a log, a command line, an
    environment, a record or a reply.
  * The engine is handed it in a file only this account can read, in the private folder that is
    closed to every tool's process (privileged_request.crossing_dirs). The command line names the
    file. The engine reads the file once, as it starts, so the file is removed as soon as the
    engine has shown that it asks for the key.
  * The manager that started the engine gives the key to that engine's callers, for that engine's
    address and no other (LlamaManager.headers_for). While that engine has not shown that it asks
    for the key, or no longer runs, no request is made to its address at all (EngineNotReady).
"""
from __future__ import annotations

import os
import re
import secrets

#: The one address the engines listen on (llama-server's own default). Requests name it rather
#: than "localhost", which can also be another program's port on the IPv6 loopback.
ENGINE_HOST = "127.0.0.1"

#: What a person is told when an engine refuses the key it was started with.
REFUSED = "Local engine authentication failed; restart the assistant."

_FILE_PREFIX = "engine-key-"

# The engine's own line about its keys, which prints the last four characters of one.
_KEY_LINE = re.compile(r"^[^\n]*\bapi_keys: [^\n]*(?:\n|\Z)", re.M)


class EngineNotReady(ConnectionRefusedError):
    """No engine of the assistant's own serves at its address with its lock shown, so nothing is
    sent there: another program may hold the port, and a web proxy may be sent what is meant
    for it. A caller reads it as it reads a connection nobody accepted."""

    def __init__(self) -> None:
        super().__init__("the assistant's engine is not ready, so nothing was sent to it")


class EngineKeyError(RuntimeError):
    """The key could not be handed to the engine, so the engine is not started."""


def new_key() -> str:
    """A key for one start: 64 hex characters, 256 random bits."""
    return secrets.token_hex(32)


def bearer(key: str) -> dict[str, str]:
    """The header that carries `key`."""
    return {"Authorization": f"Bearer {key}"}


def write_key_file(port: int, key: str) -> str:
    """Write `key` for the engine about to start on `port`, and return the file's path.

    The folder must be this account's own, closed to every other, or this refuses. The file is
    created new, never through a link and never over another. One already there was left by a
    daemon that was killed before its engine had shown its lock: the folder is this account's
    alone and the port is free, so it is removed, and a crash never blocks the next start.
    """
    from intergen import privileged_request
    try:
        path = os.path.join(privileged_request._ensure_request_dir(), f"{_FILE_PREFIX}{port}")
        remove_key_file(path)
        fd = privileged_request._create_request_file(path)
        with os.fdopen(fd, "w", encoding="ascii") as fh:
            fh.write(key + "\n")
    except (privileged_request.RequestError, OSError) as exc:
        raise EngineKeyError(f"the engine could not be handed its key, so it was not "
                             f"started: {exc}") from exc
    return path


def remove_key_file(path: str) -> None:
    """Remove a key file; one that is already gone is the wanted end."""
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def left_out(text: str, key: str | None) -> str:
    """`text`, an engine's own output, without its line about its keys and without the key."""
    text = _KEY_LINE.sub("", text)
    return text.replace(key, "[the engine's key]") if key else text


def keep_off_the_proxy() -> None:
    """Have requests to the engine's address go to it directly.

    urllib sends an http request to the proxy the environment names unless no_proxy lists its
    host, and a person who set http_proxy may not have listed this machine's own address: the
    conversation and the key would then go to the proxy. The address joins no_proxy, the
    standard way to say it, and what the person listed stays.
    """
    listed = os.environ.get("no_proxy") or os.environ.get("NO_PROXY") or ""
    names = [name.strip() for name in listed.split(",") if name.strip()]
    if "*" not in names and ENGINE_HOST not in names:
        os.environ["no_proxy"] = ",".join([*names, ENGINE_HOST])
