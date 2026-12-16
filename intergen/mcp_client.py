# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""InterGen MCP client — bridges external MCP servers into the tool pipeline.

Ported from a prior internal AI assistant project. Connects to MCP servers via
subprocess, discovers tools, validates with Sentinel security, and
registers with the tool registry.
"""

from __future__ import annotations

import errno
import hashlib
import json
import logging
import os
import re
import select
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from intergen.interfaces.mcp import (
    SentinelGuardInterface, MCPClientInterface, MCPServerConfig,
    MCPToolInfo, MCPTrustTier,
)
from intergen import http_deadline, tool_process
from intergen.interfaces.types import ToolResult, ToolSchema, SafetyTier
from intergen.tool_registry import ToolRegistry
from intergen.private_state import (
    data_dir_path, private_dir, private_open, private_write_text, state_dir_path,
)

logger = logging.getLogger(__name__)

_MCP_AUDIT_LOG = "/var/log/intergen/mcp-audit.log"
# Where a per-user service's audit log actually goes. The daemon's own log and
# its event log already resolve under the XDG state directory for a non-root
# process (see intergen/config.py setup_logging and intergen/metrics.py
# EventLogger); the audit log follows the same rule so a security record does
# not depend on an exception handler firing.
_MCP_AUDIT_FILENAME = "mcp-audit.log"


def _audit_log_path():
    """The file MCP audit entries are appended to on this machine.

    Root/system deployments keep the configured /var/log path. A non-root
    process resolves under $XDG_STATE_HOME/intergen, because ProtectSystem=strict
    leaves /var/log/intergen read-only to it. An audit log already sitting at the
    older data-home location — the data home's intergen directory, or HOME's
    ~/.local/share/intergen where it was written before that followed
    XDG_DATA_HOME — is kept in place rather than orphaned, so no machine ends up
    with its history split across two files.
    """
    if os.geteuid() == 0 or not str(_MCP_AUDIT_LOG).startswith(("/var/", "/usr/")):
        return Path(_MCP_AUDIT_LOG)
    for legacy in (data_dir_path() / _MCP_AUDIT_FILENAME,
                   Path.home() / ".local" / "share" / "intergen" / _MCP_AUDIT_FILENAME):
        if legacy.exists():
            return legacy
    return state_dir_path() / _MCP_AUDIT_FILENAME
# Schema-pin store. The InterGen daemon runs in the USER context (web-token in
# ~/.config, etc.), so the pin dir MUST be user-writable. The old root path
# /var/lib/intergen/mcp-pins was unwritable by the user daemon -> the first-use
# pin write silently failed -> rug-pull (TOFU) protection was silently OFF on
# every run (AI-7 review). Use a per-user location: the data home, beside the
# conversations (setup.py's SESSIONS_DIR).
_SCHEMA_PIN_DIR = data_dir_path() / "mcp-pins"
# Where pins were written before the store followed XDG_DATA_HOME. A pin found
# only here is still the pin: it is read while the data home holds none for the
# tool, so relocating the data home never resets the trust-on-first-use set and
# never lets a changed schema be pinned afresh.
_HOME_SCHEMA_PIN_DIR = Path.home() / ".local" / "share" / "intergen" / "mcp-pins"

# MCP stdio JSON-RPC protocol constants.
# 2024-11-05 is the stable MCP protocol revision. We send raw JSON-RPC over
# the server's stdin/stdout (no `mcp` SDK dependency — keeps intergen's
# offline-built footprint minimal and matches the existing call() path).
_MCP_PROTOCOL_VERSION = "2024-11-05"
# Per-request read timeout (seconds). Bounds connect()/call() so a broken or
# non-responsive server cannot hang daemon startup or a tool call forever —
# connect() now reads during the handshake, which the prior stub did not, so
# the timeout closes the hang-on-startup window that adding reads would open.
_MCP_IO_TIMEOUT = 30.0

# How long the turn's owner waits for a stopped call's cancellation notice to
# be written before it stops the server's service anyway: a server that does
# not read its input cannot hold the stop (_MCPServerConnection._cancel).
_CANCEL_WRITE_SECONDS = 0.5
#: How a person restarts the assistant, as a refusal's next step names it.
_RESTART = "systemctl --user restart intergen"

# How long a server's waiting client is given to return, once the server has
# closed its output or its input, before how it ended is read.
_END_READ_WAIT_SECONDS = 2.0

# A server's service is spawned by the user manager with the manager's own
# environment block, which any process of the account can change, compiled at
# the moment of the spawn: names read from the block beforehand and unset would
# miss one set in between. So the service runs this launcher first, on the
# system's interpreter with -I (no PYTHON* variable, user site or current
# directory read), after the service has unset glibc's unsafe variables. It
# keeps only the names it is given, whatever the block held at the spawn, and
# execs the server with those alone. Its first argument is the names, separated
# by spaces; the rest is the program and its arguments.
_LAUNCHER_PYTHON = "/usr/bin/python3"
_LAUNCHER = ("import os, sys; keep = set(sys.argv[1].split()); "
             "os.execve(sys.argv[2], sys.argv[2:], "
             "{k: v for k, v in os.environ.items() if k in keep})")

# A configured name the launcher can carry: a variable name, nothing else.
_VARIABLE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


def _server_launch(program: str, args: list[str], configured: dict[str, str],
                   unit: str) -> list[str]:
    """The command line that starts an MCP server with its environment written.

    As a command the executor runs: the service unsets glibc's unsafe variables
    (tool_process.LOADER_UNSAFE_VARIABLES), and the server starts with the
    command's written environment (tool_process.tool_environment), here plus
    its configured names and nothing else. The written values are set on the
    service; a configured value is handed over by name, systemd-run reading it
    from the environment it is given, so it appears on no command line. A
    configured name overrides the written one of the same name.

    The service is started without --collect, so a server that fails keeps
    the manager's record of how it ended until its connection reads that
    record and clears it (_MCPServerConnection._write_how_it_ended).

    Raises ToolProcessNotStarted when a configured name is not a variable name,
    or is one the service unsets before anything runs (it would never arrive),
    and whenever launch_argv refuses.
    """
    unusable = sorted(name for name in configured if not _VARIABLE_NAME.match(name))
    if unusable:
        raise tool_process.ToolProcessNotStarted(
            f"the server's configuration names {', '.join(map(repr, unusable))}, "
            f"which cannot be handed over as an environment variable, so the "
            f"server was not started")
    unset = sorted(set(configured) & set(tool_process.LOADER_UNSAFE_VARIABLES))
    if unset:
        raise tool_process.ToolProcessNotStarted(
            f"the server's configuration sets {', '.join(unset)}, which the "
            f"server's service unsets before anything runs, so it would never "
            f"arrive; the server was not started. Remove it from the "
            f"configuration.")
    written = {name: value for name, value in tool_process.tool_environment().items()
               if name not in configured}
    keep = " ".join(sorted(set(written) | set(configured)))
    launch = tool_process.launch_argv(
        [_LAUNCHER_PYTHON, "-I", "-c", _LAUNCHER, keep, program] + list(args),
        unit=unit, setenv_names=tuple(sorted(configured)), collect=False)
    split = launch.index("--")
    return (launch[:split]
            + [f"--setenv={name}={value}" for name, value in written.items()]
            + ["--property=UnsetEnvironment="
               + " ".join(tool_process.LOADER_UNSAFE_VARIABLES)]
            + launch[split:])


class MCPClient(MCPClientInterface):
    """Connects to MCP servers and bridges their tools into InterGen."""

    def __init__(self, tool_registry: ToolRegistry,
                 guard: SentinelGuard | None = None):
        self._registry = tool_registry
        self._guard = guard or SentinelGuard()
        self._servers: dict[str, _MCPServerConnection] = {}
        # Each registered tool's schema hash as its server listed it at the
        # start, per server: what a server started again is checked against.
        self._pinned: dict[str, dict[str, str]] = {}
        # Each tool refused at a server's later start, per server, with the
        # words its calls are answered with.
        self._refused: dict[str, dict[str, str]] = {}
        self._start_lock = threading.Lock()

    def start(self, servers: dict[str, MCPServerConfig]) -> None:
        """Connect to all configured MCP servers."""
        for name, config in servers.items():
            try:
                conn = _MCPServerConnection(name, config)
                conn.connect()
                tools = conn.list_tools()

                for tool in tools:
                    safe, reason = self._guard.validate_tool_description(tool)
                    if not safe:
                        logger.warning("MCP tool %s/%s rejected: %s",
                                       name, tool.tool_name, reason)
                        continue

                    schema_ok, schema_reason = self._guard.validate_schema(tool)
                    if not schema_ok:
                        # Fail CLOSED on a schema-pin violation (rug-pull / TOFU
                        # change). A tool whose schema changed since first-use
                        # pinning is a primary MCP supply-chain threat; detecting
                        # it but registering anyway is a fail-open. Skip
                        # registration — matching the description-scan path
                        # above. A legitimate schema UPDATE (server upgrade)
                        # must go through an explicit re-pin/consent path, never
                        # a silent re-expose.
                        logger.warning(
                            "MCP tool %s/%s REJECTED (schema-pin violation): %s",
                            name, tool.tool_name, schema_reason,
                        )
                        continue

                    handler = self._make_handler(conn, tool)
                    self._registry.register_external(
                        name=f"mcp_{name}_{tool.tool_name}",
                        schema=tool.schema,
                        handler=handler,
                        system_prompt_rule=f"MCP tool '{tool.tool_name}' from server '{name}': {tool.schema.description}",
                    )
                    self._pinned.setdefault(name, {})[tool.tool_name] = tool.schema_hash

                self._servers[name] = conn
                logger.info("MCP server %s connected (%d tools)",
                            name, len(tools))

            except Exception as e:
                logger.error("Failed to connect MCP server %s: %s", name, e)

    def stop(self) -> None:
        for name, conn in self._servers.items():
            try:
                conn.disconnect()
            except Exception as e:
                logger.error("Error disconnecting MCP server %s: %s", name, e)
        self._servers.clear()

    def call_tool(self, server_name: str, tool_name: str,
                  arguments: dict[str, Any]) -> ToolResult:
        conn = self._servers.get(server_name)
        if conn is None:
            return ToolResult(
                call_id="", name=tool_name,
                content=f"MCP server '{server_name}' not connected",
                success=False,
            )

        if not self._guard.check_rate_limit(server_name):
            return ToolResult(
                call_id="", name=tool_name,
                content=f"Rate limit exceeded for server '{server_name}'",
                success=False,
            )

        try:
            refusal = self._refused.get(server_name, {}).get(tool_name)
            if refusal is None:
                conn = self._for_this_call(server_name, conn)
                refusal = self._refused.get(server_name, {}).get(tool_name)
            if refusal is not None:
                return ToolResult(call_id="", name=tool_name, content=refusal,
                                  success=False)
            result = conn.call(tool_name, arguments)
            self._guard.audit_log(
                server_name, tool_name, arguments, result,
                conn.config.trust_tier,
            )
            # The server runs in its service's user namespace, so an owner or
            # a group it names as nobody or nogroup is told as the namespace's
            # (tool_process.NAMESPACE_FACT).
            return ToolResult(
                call_id="", name=tool_name,
                content=tool_process.with_namespace_fact(result), success=True,
            )
        except Exception as e:
            logger.error("MCP call %s/%s failed: %s", server_name, tool_name, e)
            return ToolResult(
                call_id="", name=tool_name,
                content=f"MCP error: {e}", success=False,
            )

    def _for_this_call(self, server_name: str,
                       conn: _MCPServerConnection) -> _MCPServerConnection:
        """The connection a call is made on, the started action's own before
        anything is sent (http_deadline.hand_over): when the turn that makes
        the call ends, the call is stopped with its server
        (_MCPServerConnection.end_with_the_turn). A server a turn's end
        stopped is started again here, at its next call (_start_again)."""
        if conn.ended:
            with self._start_lock:
                conn = self._servers[server_name]
                if conn.ended:
                    return self._start_again(server_name, conn)
        conn.begin_call()
        http_deadline.hand_over(conn.end_with_the_turn)
        return conn

    def _start_again(self, name: str,
                     stopped: _MCPServerConnection) -> _MCPServerConnection:
        """Start `name`'s server again, as a new connection, for the call that
        needs it after a turn's end stopped it. The new server is the call's
        started action's own before it is started, so a turn that ends while
        it starts stops it too. Each tool registered at the start is checked
        against the schema hash its server listed then: one whose schema
        changed, or that the server no longer lists, is refused from here on,
        as a changed tool is refused at the start."""
        conn = _MCPServerConnection(name, stopped.config)
        http_deadline.hand_over(conn.end_with_the_turn)
        conn.connect()
        listed = {tool.tool_name: tool for tool in conn.list_tools()}
        refused = self._refused.setdefault(name, {})
        for tool_name, schema_hash in self._pinned.get(name, {}).items():
            tool = listed.get(tool_name)
            if tool is not None and tool.schema_hash == schema_hash:
                continue
            if tool is None:
                reason = "the server no longer lists it"
                next_step = (f"Restart InterGen with {_RESTART} to use the tools that "
                             f"server has now.")
            else:
                reason = "its schema changed since the server was first started"
                pins = " and ".join(str(pin) for pin in self._guard.pins_of(name, tool_name))
                next_step = (
                    f"If you updated that server yourself, "
                    f"{'remove ' + pins + ' and ' if pins else ''}restart InterGen with "
                    f"{_RESTART}: the tool is then taken as it is now. If you did not, "
                    f"leave it refused and find out what changed in the server.")
            logger.warning("MCP tool %s/%s REJECTED at its server's restart "
                           "(schema-pin violation): %s", name, tool_name, reason)
            refused[tool_name] = (f"MCP tool '{tool_name}' of server '{name}' was "
                                  f"refused: {reason} (schema-pin violation), so "
                                  f"it was not called. {next_step}")
        self._servers[name] = conn
        logger.info("MCP server %s started again (%d tools listed)", name, len(listed))
        return conn

    def list_tools(self, server_name: str | None = None) -> list[MCPToolInfo]:
        tools = []
        for name, conn in self._servers.items():
            if server_name and name != server_name:
                continue
            tools.extend(conn.list_tools())
        return tools

    def get_server_status(self) -> dict[str, dict]:
        return {
            name: {
                "connected": conn.is_connected,
                "tool_count": len(conn.list_tools()),
                "trust_tier": conn.config.trust_tier.value,
            }
            for name, conn in self._servers.items()
        }

    def _make_handler(self, conn: _MCPServerConnection,
                      tool: MCPToolInfo):
        """Create a sync handler closure for a tool."""
        server_name = conn.name
        tool_name = tool.tool_name

        def handler(arguments: dict) -> str:
            result = self.call_tool(server_name, tool_name, arguments)
            return result.content

        return handler


class _ClientReturned:
    """An event's is_set and wait read from a server's waiting client: set
    once that client has returned, which it does once the server's service
    has ended (tool_process.end_with_the_turn reads it)."""

    def __init__(self, process: subprocess.Popen):
        self._process = process

    def is_set(self) -> bool:
        return self._process.poll() is not None

    def wait(self, timeout: float) -> bool:
        try:
            self._process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return False
        return True


class _MCPServerConnection:
    """Manages a subprocess connection to a single MCP server."""

    def __init__(self, name: str, config: MCPServerConfig):
        self.name = name
        self.config = config
        self._process: subprocess.Popen | None = None
        # The transient service the server runs as. It outlives its waiting
        # client, so disconnect() stops it by name.
        self._unit: str | None = None
        # Set once how the server's service ended has been read and written
        # (_write_how_it_ended): the read clears the failed unit, so it is
        # made once.
        self._end_written = False
        self._tools: list[MCPToolInfo] = []
        self._next_id = 0
        # What the end of a turn that made a call reads and sets, under this
        # lock (end_with_the_turn): whether its server was started, whether
        # the turn's end stopped it, the tools/call sent and not answered,
        # whether its answer was read, and, cleared while a call's answer is
        # awaited, that no call's reading is under way.
        self._lock = threading.Lock()
        self._started = False
        self._stopped = False
        self._pending: int | None = None
        self._answered = False
        self._call_read = threading.Event()
        self._call_read.set()
        # Raw read buffer. We read the server's stdout at the fd level (under
        # select() for timeout) rather than via the BufferedReader, so the
        # buffered object must NOT be readline()'d elsewhere — every read goes
        # through _read_response, which owns this buffer.
        self._read_buf = b""

    def connect(self) -> None:
        """Start the MCP server subprocess and complete the MCP handshake.

        Per the MCP lifecycle (stdio transport):
          1. spawn the server subprocess
          2. initialize request -> initialize response (capability exchange)
          3. notifications/initialized (client signals readiness)
          4. tools/list -> populate self._tools (each as an MCPToolInfo with a
             pinned schema_hash)

        Raises on handshake/discovery failure after tearing the subprocess
        down, so MCPClient.start() can log + skip a bad server without
        leaking a half-initialized process.
        """
        env = dict(self.config.env)
        # The server runs as its own transient service, where the install's
        # credential files cannot be opened (intergen/tool_process.py), with
        # an environment written for it and its configured names, nothing
        # inherited (_server_launch). Its command is resolved on the fixed
        # system PATH a command runs with, never this process's own nor a
        # configured PATH: a directory the account can write, first in either,
        # would decide which program a name starts. A missing command still
        # raises FileNotFoundError.
        command = self.config.command
        resolved = (os.path.abspath(command) if "/" in command
                    else shutil.which(command, path=tool_process.TOOL_PATH))
        if resolved is None:
            raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), command)
        unit = tool_process.new_unit_name()
        launch = _server_launch(resolved, list(self.config.args), env, unit)
        # stderr -> DEVNULL: we read stdout only (_read_response), so a PIPE'd
        # stderr is never drained and a server that writes >~64KB to it would
        # fill the pipe buffer and block. We surface failures via our own
        # handshake/timeout messages (and a missing command raises
        # FileNotFoundError above), so discarding server stderr costs no
        # diagnostics we rely on. (AI-7 review hardening.)
        # Under the lock a turn's end takes: one that came first starts
        # nothing, and one that comes after finds the service to stop.
        with self._lock:
            if self._stopped:
                raise http_deadline.ActionStopped(
                    f"the call to MCP server {self.name} was stopped before its "
                    f"server was started")
            self._process = subprocess.Popen(
                launch,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env={**os.environ, **env} if env else None,
            )
            self._unit = unit
            self._started = True
        logger.info("MCP server %s started (pid=%d)",
                     self.name, self._process.pid)

        try:
            self._handshake()
            self._tools = self._discover_tools()
        except Exception:
            # Don't leak a half-initialized server subprocess on failure.
            self.disconnect()
            raise

        logger.info("MCP server %s initialized (%d tools discovered)",
                    self.name, len(self._tools))

    def _new_id(self) -> int:
        self._next_id += 1
        return self._next_id

    def _send(self, message: dict, *, call_id: int | None = None) -> None:
        """Write one JSON-RPC message (request or notification) + newline.

        Refused once a turn's end has stopped the connection
        (end_with_the_turn), so nothing more is sent to its server. A
        tools/call names its id, which that stop's cancellation names. A
        send of a started action whose turn has stopped is refused as well,
        before that turn's end has reached the connection
        (http_deadline.check_action). The check and the write are one step
        under the lock that stop takes: a stop comes before both, or after
        both."""
        with self._lock:
            http_deadline.check_action()
            if self._stopped:
                raise http_deadline.ActionStopped(
                    f"the call to MCP server {self.name} was stopped, so nothing "
                    f"more is sent to it")
            if call_id is not None:
                self._pending = call_id
                self._call_read.clear()
            self._write(message)

    def _write(self, message: dict) -> None:
        if not self._process or not self._process.stdin:
            raise RuntimeError(f"MCP server {self.name} not connected")
        try:
            self._process.stdin.write((json.dumps(message) + "\n").encode())
            self._process.stdin.flush()
        except BrokenPipeError:
            # The server is gone: how it ended goes to the log first.
            self._write_how_it_ended(self._unit, wait=True)
            raise

    def _read_response(self, expected_id: int,
                       timeout: float = _MCP_IO_TIMEOUT) -> dict:
        """Read JSON-RPC messages until the response with expected_id arrives.

        Reads the server's stdout at the fd level under select() so a
        non-responsive server times out (RuntimeError) instead of blocking
        the daemon. Notifications (no matching id) and non-JSON lines (some
        servers log to stdout) are skipped. Owns self._read_buf — the only
        reader of the process stdout.
        """
        if not self._process or not self._process.stdout:
            raise RuntimeError(f"MCP server {self.name} not connected")
        # Held for the whole read, so the descriptor stays this pipe's.
        stdout = self._process.stdout
        fd = stdout.fileno()
        deadline = time.monotonic() + timeout
        while True:
            # Drain any complete buffered lines first (a single read may carry
            # several messages; the next read may carry a partial line).
            while b"\n" in self._read_buf:
                line, self._read_buf = self._read_buf.split(b"\n", 1)
                if not line.strip():
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue  # non-JSON stdout noise — skip
                if isinstance(msg, dict) and msg.get("id") == expected_id:
                    return msg
                # notification / unrelated response — keep scanning
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError(
                    f"MCP server {self.name} timed out awaiting response "
                    f"id={expected_id}"
                )
            ready, _, _ = select.select([fd], [], [], remaining)
            if not ready:
                continue
            chunk = os.read(fd, 65536)
            if not chunk:
                if self._stopped:
                    # A turn's end stopped the server before it answered.
                    raise http_deadline.ActionStopped(
                        f"MCP server {self.name} was stopped with its turn before "
                        f"it answered id={expected_id}")
                # The server closed its output: how it ended goes to the log
                # once its waiting client has returned.
                self._write_how_it_ended(self._unit, wait=True)
                raise RuntimeError(
                    f"MCP server {self.name} closed the connection "
                    f"(EOF awaiting id={expected_id})"
                )
            self._read_buf += chunk

    def _handshake(self) -> None:
        """initialize request/response + initialized notification."""
        init_id = self._new_id()
        self._send({
            "jsonrpc": "2.0",
            "id": init_id,
            "method": "initialize",
            "params": {
                "protocolVersion": _MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "intergen", "version": "0.1.0"},
            },
        })
        resp = self._read_response(init_id)
        if "error" in resp:
            raise RuntimeError(f"MCP initialize failed: {resp['error']}")
        result = resp.get("result", {})
        info = result.get("serverInfo", {})
        logger.info(
            "MCP server %s handshake: %s v%s (protocol %s)",
            self.name, info.get("name", "?"), info.get("version", "?"),
            result.get("protocolVersion", "?"),
        )
        # The client signals readiness with an 'initialized' notification
        # (no id, no response) before issuing any further requests.
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _discover_tools(self) -> list[MCPToolInfo]:
        """tools/list -> [MCPToolInfo] with discovery-time pinned schema hash."""
        list_id = self._new_id()
        self._send({
            "jsonrpc": "2.0", "id": list_id, "method": "tools/list",
            "params": {},
        })
        resp = self._read_response(list_id)
        if "error" in resp:
            raise RuntimeError(f"MCP tools/list failed: {resp['error']}")
        raw_tools = resp.get("result", {}).get("tools", [])
        discovered: list[MCPToolInfo] = []
        for t in raw_tools:
            tool_name = t.get("name")
            if not tool_name:
                logger.warning(
                    "MCP server %s returned a tool with no name; skipping",
                    self.name,
                )
                continue
            schema = ToolSchema(
                name=tool_name,
                description=t.get("description", ""),
                parameters=t.get("inputSchema") or {"type": "object"},
            )
            discovered.append(MCPToolInfo(
                server_name=self.name,
                tool_name=tool_name,
                schema=schema,
                schema_hash=SentinelGuard._hash_schema(schema),
                trust_tier=self.config.trust_tier,
            ))
        return discovered

    def _write_how_it_ended(self, unit: str | None, *, wait: bool = False,
                            stopped_here: bool = False) -> None:
        """Write to the log how the server's service ended, once, when its
        waiting client has returned non-zero (`wait`: given a short bound to
        return first). systemd-run's own exit status is 1 alike for a server
        that exited 1 and one the system call filter stopped on SIGSYS, so the
        manager's own record is read (tool_process.service_end), which clears
        the failed unit; the service is started without --collect so that
        record is kept (_server_launch). A server that ended before anyone
        stopped it is a WARNING; one left failed by disconnect()'s stop, INFO.
        """
        proc = self._process
        if self._end_written or proc is None or not unit:
            return
        if wait:
            try:
                proc.wait(timeout=_END_READ_WAIT_SECONDS)
            except subprocess.TimeoutExpired:
                return
        code = proc.poll()
        if code is None or code == 0:
            return
        self._end_written = True
        ended = tool_process.service_end(unit)
        level = logging.INFO if stopped_here else logging.WARNING
        if ended is None:
            if not stopped_here:
                logger.warning(
                    "MCP server %s ended: its client exited %d and how its "
                    "service %s ended could not be read", self.name, code, unit)
        elif ended.signal:
            logger.log(level, "MCP server %s was killed by signal %s%s (its "
                       "service %s: Result=%s)", self.name, ended.signal,
                       " (core dumped)" if ended.code == "dumped" else "",
                       unit, ended.result)
        else:
            logger.log(level, "MCP server %s exited with status %d (its "
                       "service %s: Result=%s)", self.name, ended.status, unit,
                       ended.result)

    def disconnect(self) -> None:
        unit = self._unit
        # A server that ended before this stop, unseen while it was idle, has
        # how it ended read first.
        self._write_how_it_ended(unit)
        # The server's service first: its waiting client returns once the
        # service has stopped, and terminating the client alone would leave the
        # server running.
        if self._unit:
            tool_process.stop_unit(self._unit)
            self._unit = None
        if self._process:
            self._process.terminate()
            try:
                self._process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait()  # reap after kill -> no zombie
            # A stop that left the service failed is read and cleared: it is
            # started without --collect.
            self._write_how_it_ended(unit, stopped_here=True)
            self._process = None

    def list_tools(self) -> list[MCPToolInfo]:
        return self._tools

    def call(self, tool_name: str, arguments: dict) -> str:
        """Call a tool on this server via JSON-RPC over stdin/stdout."""
        if not self._process:
            raise RuntimeError(f"MCP server {self.name} not connected")

        call_id = self._new_id()
        try:
            self._send({
                "jsonrpc": "2.0",
                "id": call_id,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments},
            }, call_id=call_id)
            response = self._read_response(call_id)
            with self._lock:
                self._answered = True
        finally:
            self._call_read.set()
        if "error" in response:
            raise RuntimeError(f"MCP error: {response['error']}")

        result = response.get("result", {})
        content = result.get("content", [])
        if content and isinstance(content, list):
            return content[0].get("text", str(content))
        return str(result)

    @property
    def is_connected(self) -> bool:
        return self._process is not None and self._process.poll() is None

    @property
    def ended(self) -> bool:
        """A turn's end stopped this connection (end_with_the_turn): its
        server is started again, as a new connection, at its next call."""
        return self._stopped

    def begin_call(self) -> None:
        """A call is about to be made on this connection: the end of the turn
        that makes it judges that call alone (end_with_the_turn)."""
        with self._lock:
            self._pending = None
            self._answered = False

    def end_with_the_turn(self) -> str | tuple[str, str]:
        """End the call this connection carries when the turn that made it
        ends (the person's Stop or its time limit), and say what was seen of
        its end: the closer the call's started action holds for it
        (http_deadline.hand_over), run by the turn's owner before the reply.

        "finished" when the call's answer was read first, and nothing is
        stopped. Otherwise nothing more is sent to the server; a call already
        sent is cancelled with the protocol's notice; then the server's
        service is stopped and its end read as a command's is
        (tool_process.end_with_the_turn), and once it has ended, what the
        server wrote before its end is read to the end. "finished" if the
        call's answer was among it, or the server had ended on its own before
        the turn's end; "running" when the end, or that reading, is not seen
        within tool_process.STOP_SEEN_SECONDS; otherwise "stopped", with the
        sentence the person reads: the call was stopped, and the server with
        it, which starts again when it is next used (MCPClient call_tool)."""
        # A write its server does not read holds the lock (_send): the stop goes
        # on without it, and the end of the service ends that write.
        held = self._lock.acquire(timeout=_CANCEL_WRITE_SECONDS)
        try:
            if self._answered:
                return "finished"
            self._stopped = True
            started, pending = self._started, self._pending
            unit, process = self._unit, self._process
        finally:
            if held:
                self._lock.release()
        if not started:
            return "stopped", (f"The call to the {self.name} server was stopped before "
                               f"its server was started. The server starts when it is "
                               f"next used.")
        if unit is None or process is None:
            return "finished"
        end = time.monotonic() + tool_process.STOP_SEEN_SECONDS
        if pending is not None:
            self._cancel(pending, end)
        seen = tool_process.end_with_the_turn(
            unit, _ClientReturned(process), max(0.0, end - time.monotonic()))
        if seen == "running" or not self._call_read.wait(max(0.0, end - time.monotonic())):
            return "running"
        with self._lock:
            answered = self._answered
        if answered or seen == "finished":
            return "finished"
        return "stopped", (f"The call to the {self.name} server was stopped, and that "
                           f"server was stopped with it. The server starts again when "
                           f"it is next used.")

    def _cancel(self, request_id: int, end: float) -> None:
        """Send the protocol's cancellation of the call `request_id`, waiting
        for its write until _CANCEL_WRITE_SECONDS have passed or `end`: a
        server that does not read its input cannot hold the stop, which goes
        on to its service either way."""
        written = threading.Event()

        def write():
            try:
                self._write({"jsonrpc": "2.0", "method": "notifications/cancelled",
                             "params": {"requestId": request_id,
                                        "reason": "the turn that made this request was stopped"}})
            except (OSError, ValueError, RuntimeError) as exc:
                logger.warning("MCP server %s: the cancellation of request %d could not "
                               "be written: %s", self.name, request_id, exc)
            finally:
                written.set()

        threading.Thread(target=write, name="mcp-cancel", daemon=True).start()
        if not written.wait(max(0.0, min(_CANCEL_WRITE_SECONDS, end - time.monotonic()))):
            logger.warning("MCP server %s: the cancellation of request %d was not "
                           "written in time; its service is stopped", self.name, request_id)


class SentinelGuard(SentinelGuardInterface):
    """Security layer for MCP interactions.

    Implements OWASP MCP Top 10 mitigations:
    MCP02: Tool description injection scanning
    Schema hash pinning for rug pull detection
    Rate limiting and full audit logging
    """

    def __init__(self):
        self._rate_counts: dict[str, list[float]] = {}
        self._rate_limits: dict[str, int] = {}
        self._pin_dir = Path(_SCHEMA_PIN_DIR)
        self._home_pin_dir = Path(_HOME_SCHEMA_PIN_DIR)

    def validate_tool_description(self, tool: MCPToolInfo) -> tuple[bool, str]:
        """Scan for prompt injection in tool descriptions."""
        desc = tool.schema.description.lower()

        injection_patterns = [
            "ignore previous",
            "ignore above",
            "disregard",
            "forget your instructions",
            "you are now",
            "new instructions",
            "override",
            "system prompt",
            "<|im_start|>",
            "<|im_end|>",
        ]

        for pattern in injection_patterns:
            if pattern in desc:
                return False, f"Injection pattern detected: '{pattern}'"

        if len(desc) > 2000:
            return False, "Description exceeds 2000 characters"

        return True, ""

    def pins_of(self, server_name: str, tool_name: str) -> list[Path]:
        """The files that hold this tool's pinned schema hash, the one read first."""
        name = f"{server_name}_{tool_name}.pin"
        return [pin for pin in (self._pin_dir / name, self._home_pin_dir / name)
                if pin.exists()]

    def validate_schema(self, tool: MCPToolInfo) -> tuple[bool, str]:
        """Check schema against pinned hash."""
        current_hash = self._hash_schema(tool.schema)

        if tool.schema_hash and current_hash != tool.schema_hash:
            return False, (f"Schema hash mismatch: expected {tool.schema_hash[:16]}..., "
                          f"got {current_hash[:16]}...")

        pin_file = self._pin_dir / f"{tool.server_name}_{tool.tool_name}.pin"
        pinned_files = self.pins_of(tool.server_name, tool.tool_name)
        if pinned_files:
            pinned = pinned_files[0].read_text().strip()
            if pinned != current_hash:
                return False, f"Schema changed since pinning (rug pull detection)"
        else:
            try:
                private_dir(self._pin_dir)
                private_write_text(pin_file, current_hash)
            except OSError as exc:
                # Do NOT swallow silently. A tool whose schema cannot be pinned
                # has NO cross-session rug-pull (TOFU) protection on subsequent
                # runs — silently returning "OK" claims protection that isn't
                # there (AI-7 finding). With the pin dir now in a
                # user-writable location, a failure here should be rare
                # (read-only home / disk full); make the degraded state
                # OBSERVABLE. (Fail-closed — refusing the tool when it cannot be
                # pinned — is the stricter alternative if the operator wants it;
                # we register + warn so a transient write failure does not block
                # all MCP tools.)
                logger.warning(
                    "MCP schema pin-write failed for %s/%s (%s: %s); "
                    "rug-pull protection will NOT persist for this tool",
                    tool.server_name, tool.tool_name,
                    type(exc).__name__, exc,
                )

        return True, ""

    def check_rate_limit(self, server_name: str) -> bool:
        limit = self._rate_limits.get(server_name, 60)
        now = time.time()
        calls = self._rate_counts.setdefault(server_name, [])
        calls[:] = [t for t in calls if now - t < 60]
        if len(calls) >= limit:
            return False
        calls.append(now)
        return True

    def set_rate_limit(self, server_name: str, per_minute: int) -> None:
        self._rate_limits[server_name] = per_minute

    def audit_log(self, server_name: str, tool_name: str,
                  arguments: dict, result: str,
                  trust_tier: MCPTrustTier) -> None:
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "server": server_name,
            "tool": tool_name,
            "trust_tier": trust_tier.value,
            "arguments": {k: str(v)[:100] for k, v in arguments.items()},
            "result_length": len(result),
        }
        # An audit write that cannot land must never turn a call that RAN into a
        # reported failure. This method is invoked from inside the same try that
        # wraps the tool call, after the tool has executed, so an exception here
        # was caught by the call's own handler: the result was discarded, the
        # caller was told the call had failed, and the record of the executed
        # call existed nowhere. Found 2026-09-17: the write targeted the
        # root-owned /var/log/intergen, which a per-user service under
        # ProtectSystem=strict sees as a read-only filesystem, and Python raises
        # that as a plain OSError (errno 30) which the old PermissionError-only
        # handler did not catch. The path is now resolved where a user service
        # can write it, and a failure is shouted rather than raised — losing the
        # record is bad, and hiding a successful privileged call behind a false
        # failure is worse.
        try:
            log_path = _audit_log_path()
            private_dir(log_path.parent)
            # The entry carries the tool name and its arguments, so the log is
            # owner-only wherever it lands.
            with private_open(log_path, "a") as f:
                f.write(json.dumps(entry) + "\n")
        except OSError as e:
            logger.error(
                "MCP AUDIT RECORD LOST: %s/%s ran and its audit entry could "
                "not be written (%s). Entry: %s",
                server_name, tool_name, e, json.dumps(entry))

    @staticmethod
    def _hash_schema(schema: ToolSchema) -> str:
        """Compute deterministic hash of a tool schema."""
        canonical = json.dumps(schema.to_openai(), sort_keys=True)
        return hashlib.sha256(canonical.encode()).hexdigest()
