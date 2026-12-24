# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Analyze and explain file contents using LLM.

Reads a file and uses the local LLM to explain, diagnose, or summarize
its contents. This is the "file comprehension" tool — it answers
questions ABOUT files, not just reads them.

Use cases:
  - "What does this config do?"
  - "Is there anything wrong with this log?"
  - "Explain this systemd unit"
  - "Summarize this script"
"""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.request
from pathlib import Path
from typing import Any

from intergen import dispatch_token, engine_key, http_deadline, tool_process
from intergen.held_open import HeldOpenRefused
from intergen.interfaces.tool import BaseTool, MachineReach
from intergen.interfaces.types import SafetyTier, ToolResult, ToolSchema
from intergen.tools.read_file import may_not_be_looked_for

log = logging.getLogger(__name__)

MAX_FILE_SIZE = 65536  # 64 KB — files larger than this are too big for LLM context
# The analysis request to the model server.
MODEL_REQUEST_TIMEOUT_SECONDS = 120


class AnalyzeFileTool(BaseTool):
    """Read a file and explain its contents using the LLM."""

    # It reads a file here and asks the engine this daemon started, once that has shown its lock.
    leaves_the_machine = MachineReach.NEVER

    # The manager of the engine that serves, set by the daemon (use_engine): it names the
    # engine's address and gives the key for it. Without one the file's text is sent nowhere.
    _engine = None

    def use_engine(self, engine) -> None:
        """Ask the model of `engine`'s manager from now on."""
        self._engine = engine

    @property
    def name(self) -> str:
        return "analyze_file"

    @property
    def description(self) -> str:
        return (
            "Read a file and INTERPRET it — explain a config file, diagnose a "
            "log, summarize a script, or answer a specific question about what "
            "a file means or why it is failing. Use this when the user wants "
            "understanding, not just the text. For the raw verbatim contents "
            "use read_file instead."
        )

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Path to the file to analyze.",
                    },
                    "question": {
                        "type": "string",
                        "description": (
                            "What to analyze — e.g., 'explain this config', "
                            "'is there anything wrong', 'summarize this'."
                        ),
                        "default": "Explain what this file does.",
                    },
                },
                "required": ["path"],
            },
            safety_tier=SafetyTier.AUTO,
        )

    def run_bound_s(self, arguments: dict[str, Any]) -> float | None:
        # The read is of a file this tool caps at MAX_FILE_SIZE; the model
        # request is the part that can run long.
        return float(MODEL_REQUEST_TIMEOUT_SECONDS)

    def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Read the file and analyze it with the LLM."""
        deadline = time.monotonic() + self.run_bound_s(arguments)
        path_str = arguments.get("path", "")
        question = arguments.get("question", "Explain what this file does.")

        # A call refused before the file is read ran nothing: each is told in
        # its own words (`refusal`), never narrated as an analysis that
        # errored. A path is named as the card names one, quoted.
        if not path_str:
            return ToolResult(
                call_id="", name=self.name,
                content="Error: no path provided", success=False,
                executed=False, outcome="invalid_arguments",
                refusal="no file was named to analyze",
            )

        path = Path(path_str).expanduser().resolve()

        # As read_file: a path under the assistant's own /tmp or /var/tmp is not
        # the person's file, so it is refused before anything is read.
        directory = tool_process.in_the_assistants_tmp(
            os.path.abspath(os.path.expanduser(path_str)), path)
        if directory:
            return ToolResult(
                call_id="", name=self.name,
                content=(f"Not analyzed: {str(path)!r} is under {directory}, and "
                         f"the {directory} the assistant reads is its own private "
                         f"one, not the one the person sees."),
                success=False, executed=False, outcome="private_tmp",
                refusal=tool_process.PRIVATE_TMP_WORDS,
            )

        if not path.exists():
            if may_not_be_looked_for(path):
                return ToolResult(
                    call_id="", name=self.name,
                    content=f"Cannot look for the file: {path}: permission denied on a folder above it",
                    success=False, executed=False, outcome="unavailable",
                    refusal=(f"whether there is a file at {str(path)!r} is not known: your account "
                             f"may not look into the folder it would stand in"),
                )
            return ToolResult(
                call_id="", name=self.name,
                content=f"File not found: {path}", success=False,
                executed=False, outcome="not_found",
                refusal=f"there is no file at {str(path)!r}",
            )

        if not path.is_file():
            return ToolResult(
                call_id="", name=self.name,
                content=f"Not a regular file: {path}", success=False,
                executed=False, outcome="invalid_arguments",
                refusal=f"{str(path)!r} is not a regular file",
            )

        try:
            size = path.stat().st_size
        except OSError as e:
            return ToolResult(
                call_id="", name=self.name,
                content=f"Cannot stat file: {e}", success=False,
                executed=False, outcome="not_found",
                refusal=(f"{str(path)!r} could not be examined "
                         f"({e.strerror or e})"),
            )

        if size > MAX_FILE_SIZE:
            return ToolResult(
                call_id="", name=self.name,
                content=(
                    f"File too large for analysis ({size:,} bytes, "
                    f"max {MAX_FILE_SIZE:,}). Try read_file with a line range."
                ),
                success=False,
                executed=False, outcome="invalid_arguments",
                refusal=(f"the file is too large to analyze whole ({size:,} "
                         f"bytes, the most is {MAX_FILE_SIZE:,}); a range of "
                         f"its lines can be read instead"),
            )

        log.info("Analyzing %s (%d bytes): %s", path, size, question)

        try:
            # Refused on the object that opens, before a single byte can reach
            # the analysis prompt. This tool posts the whole file body to a model
            # server, so a refusal that landed any later would already have put
            # the credential on a request.
            content = dispatch_token.read_text_refusing_install_secrets(path)
        except dispatch_token.InstallSecretRefused as refused:
            return ToolResult(
                call_id="", name=self.name,
                content=dispatch_token.opened_file_refusal_text(refused.reason),
                success=False, executed=False,
                # The outcome the renderer tells this refusal by: with none, the
                # person read only that nothing ran.
                outcome="secret_refused",
            )
        except HeldOpenRefused as refused:
            # The regular file checked above was replaced before the open by a
            # FIFO or a device: refused on the descriptor that opened, at once.
            return ToolResult(
                call_id="", name=self.name,
                content=f"Not a regular file: {refused}", success=False,
                executed=False, outcome="invalid_arguments",
                refusal=str(refused),
            )
        except OSError as e:
            log.error("Cannot read %s: %s", path, e)
            return ToolResult(
                call_id="", name=self.name,
                content=f"Cannot read file: {e}", success=False,
            )

        # Detect file type for context
        file_type = self._detect_type(path, content)

        # Read in the daemon's own namespace: an owner or a group the file
        # names as 65534 (a /proc/<pid>/status, for one) is told as the
        # namespace's (tool_process.NAMESPACE_FACT), to the model that analyzes
        # it and after the answer. /etc/passwd and /etc/group are the account
        # database's own record, and say so instead
        # (tool_process.ACCOUNT_DATABASE_FACT).
        fact = tool_process.fact_for_a_file_read(path, content)

        # Build analysis prompt
        prompt = (
            f"Analyze this {file_type} file ({path.name}).\n"
            f"User's question: {question}\n\n"
            f"File contents:\n```\n{content}\n```\n\n"
            + (f"{fact}\n\n" if fact else "")
            + f"Provide a clear, concise analysis. If the user asked a specific "
            f"question, answer it directly. If they asked for an explanation, "
            f"describe what the file does and note anything important."
        )

        # Call LLM for analysis
        analysis = self._call_llm(prompt, deadline=deadline)
        if analysis is None:
            # LLM unavailable — return the file with basic info
            return ToolResult(
                call_id="", name=self.name,
                content=(
                    f"File: {path} ({file_type}, {size:,} bytes)\n"
                    f"LLM unavailable for analysis. File contents:\n{content}"
                    + (f"\n{fact}" if fact else "")
                ),
                success=True,
            )

        return ToolResult(
            call_id="", name=self.name,
            content=f"{analysis}\n{fact}" if fact and fact not in analysis else analysis,
            success=True,
        )

    def _detect_type(self, path: Path, content: str) -> str:
        """Detect file type from extension and content."""
        ext = path.suffix.lower()
        name = path.name.lower()

        type_map = {
            ".conf": "configuration",
            ".cfg": "configuration",
            ".ini": "configuration",
            ".yml": "YAML configuration",
            ".yaml": "YAML configuration",
            ".json": "JSON",
            ".xml": "XML",
            ".toml": "TOML configuration",
            ".service": "systemd unit",
            ".timer": "systemd timer",
            ".socket": "systemd socket",
            ".mount": "systemd mount",
            ".py": "Python",
            ".sh": "shell script",
            ".bash": "Bash script",
            ".log": "log",
            ".rules": "rules",
            ".desktop": "desktop entry",
        }

        if ext in type_map:
            return type_map[ext]
        if name in ("makefile", "dockerfile", "vagrantfile"):
            return name
        if content.startswith("#!/"):
            return "script"
        if content.startswith("[Unit]") or content.startswith("[Service]"):
            return "systemd unit"
        return "text"

    def _call_llm(self, prompt: str, *, deadline: float | None = None) -> str | None:
        """Call the local LLM for analysis. Returns None if unavailable."""
        try:
            data = json.dumps({
                "model": "local",
                "messages": [
                    {"role": "system", "content": (
                        "You are InterGen, analyzing a file on this system. "
                        "Be concise and technical. No filler."
                    )},
                    {"role": "user", "content": prompt},
                ],
                "max_tokens": 1024,
                "temperature": 0.3,
            }).encode()

            if self._engine is None:
                raise engine_key.EngineNotReady()
            endpoint = self._engine.get_endpoint()
            req = urllib.request.Request(
                endpoint,
                data=data,
                headers={"Content-Type": "application/json", **self._engine.headers_for(endpoint)},
            )

            with http_deadline.open_url(
                    req, timeout=MODEL_REQUEST_TIMEOUT_SECONDS, deadline=deadline) as resp:
                result = json.loads(resp.read())

            content = result["choices"][0]["message"].get("content", "")
            if content.strip():
                return content.strip()

            # Reasoning model may have put everything in reasoning_content
            reasoning = result["choices"][0]["message"].get("reasoning_content", "")
            if reasoning.strip():
                log.debug("LLM returned reasoning only — using as analysis")
                return reasoning.strip()

            return None
        except Exception as e:
            log.warning("LLM analysis failed: %s", e)
            return None
