# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Real vectors from the installed embedding engine.

The assistant's own engine answers only the assistant: it asks for a key that nobody else is
given. So what needs real vectors starts an engine of its own, the way the daemon starts its:
the installed engine and model, through the assistant's own manager, on a free port. It starts at
the first request and ends with the program that asked.
"""
from __future__ import annotations

import atexit
import os
import socket

MODEL = "/var/lib/intergen/models/llm/nomic-embed-text-v1.5.Q8_0.gguf"
WHERE = f"the installed embedding engine ({os.path.basename(MODEL)})"

_manager = None


def embed(texts, timeout: float = 300.0) -> "list[list[float]]":
    """One vector a text, in order. Raises OSError, saying why, when there are none: a caller
    that measures must fail then, never measure without the engine."""
    global _manager
    if not texts:
        return []
    if _manager is None:
        from intergen.llama_manager import LlamaManager
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        manager = LlamaManager()
        if not manager.start(MODEL, port=port, context_size=2048, gpu_layers=0, parallel=1,
                             jinja=False, embedding=True):
            raise OSError(f"{WHERE} did not start: {manager.last_error}")
        atexit.register(manager.stop)
        _manager = manager
    vectors = _manager.embed(list(texts), timeout=timeout)
    if vectors is None or len(vectors) != len(texts):
        raise OSError(f"{WHERE} returned no vectors for {len(texts)} inputs")
    return vectors
