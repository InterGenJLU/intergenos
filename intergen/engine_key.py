# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Where the local engines are asked, and how a request reaches them."""
from __future__ import annotations

import os

#: The one address the engines listen on (llama-server's own default). Requests name it rather
#: than "localhost", which can also be another program's port on the IPv6 loopback.
ENGINE_HOST = "127.0.0.1"


def keep_off_the_proxy() -> None:
    """Have requests to the engine's address go to it directly.

    urllib sends an http request to the proxy the environment names unless no_proxy lists its
    host, and a person who set http_proxy may not have listed this machine's own address: the
    conversation would then go to the proxy. The address joins no_proxy, the
    standard way to say it, and what the person listed stays.
    """
    listed = os.environ.get("no_proxy") or os.environ.get("NO_PROXY") or ""
    names = [name.strip() for name in listed.split(",") if name.strip()]
    if "*" not in names and ENGINE_HOST not in names:
        os.environ["no_proxy"] = ",".join([*names, ENGINE_HOST])
