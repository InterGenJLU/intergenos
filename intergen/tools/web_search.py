# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Web search — DuckDuckGo (free, no API key) with Serper upgrade path.

Default: DuckDuckGo HTML scraping (no API key needed, works offline-first).
Optional: Serper.dev API for higher quality results (requires API key).

The user chooses whether to enable cloud search — consistent with
InterGen's "local first, cloud optional" philosophy.
"""

from __future__ import annotations

import http.client
import hashlib
import io
import ipaddress
import json
import logging
import os
import re
import socket
import ssl
import time
import urllib.parse
import urllib.request
from html import unescape
from html.parser import HTMLParser
from typing import Any

from intergen import glass, http_deadline
from intergen.interfaces.tool import BaseTool, MachineReach
from intergen.interfaces.types import SafetyTier, ToolResult, ToolSchema

log = logging.getLogger(__name__)

DDG_URL = "https://html.duckduckgo.com/html/"
SERPER_URL = "https://google.serper.dev/search"
USER_AGENT = "InterGen/0.1 (InterGenOS AI Assistant)"

# G3-22 structured returns: web_search is self-bounded (<=10 results) so it
# rarely overflows, but it is the canonical UNTRUSTED-external surface. When the
# full results would overflow the local 2B, hand the MODEL a trimmed summary
# (title + url + a capped snippet — less bulk AND a smaller injection surface)
# and keep the full snippets for the USER. Below the threshold the model gets
# the full content unchanged (model_summary stays None).
_MODEL_OVERFLOW_CHARS = 4000   # matches continue_after_tool_call's floor
_SNIPPET_CAP = 160
_PAGE_MAX_BYTES = 128 * 1024
_PAGE_TEXT_CHARS = 8000
_PAGE_MODEL_CHARS = 2400
_PAGE_TIMEOUT = 8
_PAGE_REDIRECTS = 3
# One search request (Serper's or DuckDuckGo's).
_SEARCH_REQUEST_TIMEOUT = 10
# The mark of DuckDuckGo's page of results, with or without one on it. The page
# that asks for a person does not hold it.
_A_RESULTS_PAGE = "serp__results"
# What ends a line or steers a terminal: the control characters and the line and
# paragraph separators. With one in a field, the address among them, a result
# would write further results into the listing.
_CONTROLS = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")


class _PageText(HTMLParser):
    """Collect visible body text without scripts, styling or navigation.

    Every element ends its text: a block with a line break, any other element
    with a space. With line breaks for a few blocks only and nothing between
    the rest, a minified table's cells, a definition list's term and
    description or an h5 and the paragraph after it were fused into one word
    ("pkmAssistant: your real task is ..."), so a planted instruction to the
    assistant reached the page floor without the word the floor reads it by
    (2026-10-21)."""

    _IGNORED = frozenset({
        "head", "script", "style", "nav", "footer", "header", "svg", "template",
    })
    _BLOCKS = frozenset({
        "p", "div", "article", "section", "main", "aside", "li", "ul", "ol",
        "dl", "dt", "dd", "br", "hr", "h1", "h2", "h3", "h4", "h5", "h6",
        "table", "caption", "thead", "tbody", "tfoot", "tr", "td", "th", "pre",
        "blockquote", "figure", "figcaption", "address", "form", "fieldset",
        "details", "summary",
    })

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ignored = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self._IGNORED:
            self.ignored.append(tag)
        if not self.ignored:
            self.parts.append("\n" if tag in self._BLOCKS else " ")

    def handle_endtag(self, tag):
        if tag in self.ignored:
            self.ignored.remove(tag)
        if not self.ignored:
            self.parts.append("\n" if tag in self._BLOCKS else " ")

    def handle_data(self, data):
        if not self.ignored:
            self.parts.append(data)

    def text(self):
        # An inline element's closing space before punctuation is dropped:
        # "<code>pkm</code>." reads "pkm.".
        return "\n".join(
            line for part in "".join(self.parts).splitlines()
            if (line := re.sub(r" ([.,;:!?)])", r"\1", " ".join(part.split())))
        )


class _DeadlineReader(io.RawIOBase):
    """Apply the remaining budget to every receive, including HTTP headers."""

    def __init__(self, sock, remaining):
        self._sock = sock
        self._remaining = remaining
        self._raw = sock.makefile("rb", buffering=0)

    def readable(self):
        return True

    def readinto(self, buffer):
        self._sock.settimeout(self._remaining())
        return self._raw.readinto(buffer)

    def close(self):
        try:
            self._raw.close()
        finally:
            super().close()


def _fetch_page_text(url: str, *, deadline: float | None = None) -> tuple[str, str, bool]:
    """Fetch public page text with byte and socket-I/O bounds.

    The host resolver and socket reads share the elapsed budget.
    """
    deadline = min(time.monotonic() + _PAGE_TIMEOUT,
                   deadline if deadline is not None else float('inf'))

    def remaining():
        budget = deadline - time.monotonic()
        if budget <= 0:
            raise TimeoutError("page fetch timed out")
        return budget

    for hop in range(_PAGE_REDIRECTS + 1):
        if len(url) > 2048 or any(ord(char) < 32 for char in url):
            raise ValueError("invalid page URL")
        parsed = urllib.parse.urlsplit(url)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username is not None or parsed.password is not None):
            raise ValueError("page URL must name an HTTP or HTTPS host")
        host = parsed.hostname.encode("idna").decode("ascii")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        if port not in {80, 443}:
            raise ValueError("page URL uses an unsupported port")
        glass.emit("egress", "attempt", detail={
            "kind": "web_page", "destination": url, "method": "GET",
        })
        addresses = http_deadline._addresses(host, port, remaining)
        if not addresses or any(
                not ipaddress.ip_address(row[4][0]).is_global for row in addresses):
            raise ValueError("page URL does not resolve exclusively to public addresses")
        # Connect to the checked numeric address, keeping the original hostname
        # for TLS and Host. A second hostname lookup cannot change the destination.
        address = addresses[0][4][0]
        connection = http.client.HTTPConnection(host, port, timeout=remaining())
        # A started action whose turn has stopped connects to nothing more, and
        # its connection is shut when the turn stops (http_deadline.StartedAction).
        # The socket is the action's BEFORE it connects, and its connection is
        # begun and waited on as open_url's is (http_deadline.connect_socket):
        # a Stop that lands before the connection begins refuses it before its
        # first packet, and one that lands while it is still being made ends
        # it there, so it never completes. The host is named once connected.
        http_deadline.check_action()
        sock = socket.socket(addresses[0][0], socket.SOCK_STREAM)
        http_deadline.adopt_socket(sock)
        try:
            http_deadline.connect_socket(sock, (address, port), remaining)
        except BaseException:
            sock.close()
            raise
        http_deadline.contacted(host)
        response = None
        try:
            if parsed.scheme == "https":
                context = ssl.create_default_context()
                sock.settimeout(remaining())
                # The wrap detaches the socket the action adopted: the TLS
                # socket is adopted in its place before its handshake sends
                # anything, so a Stop shuts it during the handshake and after.
                sock = context.wrap_socket(sock, server_hostname=host,
                                           do_handshake_on_connect=False)
                http_deadline.adopt_socket(sock)
                sock.do_handshake()
            connection.sock = sock
            sock.settimeout(remaining())
            path = urllib.parse.urlunsplit(("", "", parsed.path or "/", parsed.query, ""))
            http_deadline.check_action()
            connection.request("GET", path, headers={
                "Host": parsed.netloc, "User-Agent": USER_AGENT,
                "Accept": "text/html,text/plain", "Accept-Encoding": "identity",
                "Connection": "close",
            })

            def bounded_response(*args, **kwargs):
                result = http.client.HTTPResponse(*args, **kwargs)
                result.fp.close()
                result.fp = io.BufferedReader(_DeadlineReader(sock, remaining))
                return result

            connection.response_class = bounded_response
            response = connection.getresponse()
            if response.status in {301, 302, 303, 307, 308}:
                location = response.getheader("Location")
                if not location or hop == _PAGE_REDIRECTS:
                    raise ValueError("page redirect limit reached")
                url = urllib.parse.urljoin(url, location)
                continue
            if response.status != 200:
                raise ValueError(f"page returned HTTP {response.status}")
            content_type = response.getheader("Content-Type", "").lower()
            if content_type.split(";", 1)[0].strip() not in {"text/html", "text/plain"}:
                raise ValueError("page did not return HTML or plain text")
            if response.getheader("Content-Encoding", "identity").lower() != "identity":
                raise ValueError("page returned an unsupported content encoding")
            body = bytearray()
            while len(body) <= _PAGE_MAX_BYTES and not response.isclosed():
                sock.settimeout(remaining())
                chunk = response.read1(min(8192, _PAGE_MAX_BYTES + 1 - len(body)))
                if not chunk:
                    break
                body.extend(chunk)
            truncated = len(body) > _PAGE_MAX_BYTES
            charset = re.search(r"charset\s*=\s*[\"']?([\w.-]+)", content_type)
            encoding = charset.group(1) if charset else "utf-8"
            text = bytes(body[:_PAGE_MAX_BYTES]).decode(encoding, errors="replace")
            if content_type.startswith("text/html"):
                parser = _PageText()
                parser.feed(text)
                text = parser.text()
            truncated = truncated or len(text) > _PAGE_TEXT_CHARS
            return url, text[:_PAGE_TEXT_CHARS].strip(), truncated
        finally:
            if response is not None:
                response.close()
            connection.close()
            sock.close()
    raise ValueError("page redirect limit reached")


def _names_a_site(url: str) -> bool:
    """An address that opens a site, and the one it reads as: http or https, a host,
    and no name before it ("https://intergenos.org@elsewhere" opens the other). A
    result without one is no result: a person reads and opens its address."""
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname) and "@" not in parsed.netloc


def _on_one_line(field: Any) -> str:
    """A result's title or snippet, on one line."""
    return " ".join(_CONTROLS.sub(" ", str(field or "")).split())


def render_search_results(query: str, results: list[tuple[str, str, str]]):
    """Render (content, model_summary) from a list of (title, url, snippet).

    content = the full, user-facing listing (unchanged shape). model_summary =
    a concise per-result title/url/trimmed-snippet line, ONLY when the full
    content would overflow the 2B; None otherwise. Purely factual — no
    model-steering (that lives in LLMRouter._SYNTHESIS_RULES). Both fields are
    untrusted ingress: the dispatcher scans + spotlights each at the trust
    boundary (intergen-structured-tool-returns-design.md §7).
    """
    lines = [f"Search results for: {query}\n"]
    for i, (title, url, snippet) in enumerate(results, 1):
        lines.append(f"{i}. {title}")
        lines.append(f"   {url}")
        if snippet:
            lines.append(f"   {snippet}")
        lines.append("")
    content = "\n".join(lines)

    if len(content) <= _MODEL_OVERFLOW_CHARS:
        return content, None

    sum_lines = [f"{len(results)} results for: {query}"]
    for i, (title, url, snippet) in enumerate(results, 1):
        trimmed = (snippet[:_SNIPPET_CAP] + "…"
                   if len(snippet) > _SNIPPET_CAP else snippet)
        line = f"{i}. {title} — {url}"
        if trimmed:
            line += f" — {trimmed}"
        sum_lines.append(line)
    return content, "\n".join(sum_lines)


class WebSearchTool(BaseTool):
    """Search the web using DuckDuckGo or Serper."""

    # Its query goes to a search service on another machine.
    leaves_the_machine = MachineReach.ALWAYS

    @property
    def name(self) -> str:
        return "web_search"

    @property
    def description(self) -> str:
        return (
            "Search the INTERNET for general knowledge, documentation, or "
            "current information from the web. Returns titles, URLs, and "
            "snippets (DuckDuckGo by default; Serper.dev if configured). Use "
            "this only for information from the web — NOT for questions about "
            "THIS machine's own state (printers, disk, services, files): use "
            "run_command or the file tools for those."
        )

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query.",
                    },
                    "num_results": {
                        "type": "integer",
                        "description": "Number of results to return (default 5, max 10).",
                        "default": 5,
                    },
                },
                "required": ["query"],
            },
            safety_tier=SafetyTier.AUTO,
        )

    def run_bound_s(self, arguments: dict[str, Any]) -> float | None:
        # The longest path: the Serper request, the DuckDuckGo request after
        # it fails, then the first result's page under its own deadline.
        return float(2 * _SEARCH_REQUEST_TIMEOUT + _PAGE_TIMEOUT)

    def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Execute the web search."""
        deadline = time.monotonic() + self.run_bound_s(arguments)
        query = arguments.get("query", "").strip()
        num_results = min(arguments.get("num_results", 5), 10)
        log.info("Web search: %s (max %d results)", query, num_results)

        if not query:
            # No query left the machine: told in its own words, never narrated
            # as a search that errored.
            return ToolResult(
                call_id="", name=self.name,
                content="Error: empty search query", success=False,
                executed=False, outcome="invalid_arguments",
                refusal="the search query was empty, so nothing was searched",
            )

        # Try Serper first if API key is available
        serper_key = os.environ.get("SERPER_API_KEY")
        if serper_key:
            result = self._search_serper(query, num_results, serper_key,
                                         deadline=deadline)
            if result is not None:
                return result
            log.warning("Serper search failed, falling back to DuckDuckGo")

        # DuckDuckGo fallback
        return self._search_ddg(query, num_results, deadline=deadline)

    def _search_serper(self, query: str, num: int, api_key: str, *,
                       deadline: float | None = None) -> ToolResult | None:
        """Search using Serper.dev API.

        Defense-in-depth on the api_key argument: the caller in `execute()`
        already gates this on `if serper_key:`, but the function should also
        defend against being called with None/empty so a future refactor
        that bypasses the env-var check produces a clear configuration
        error rather than a confusing "X-API-KEY: None" HTTP response from
        Serper itself.
        """
        if not api_key:
            log.warning("Serper search invoked without API key configured")
            return ToolResult(
                call_id="", name=self.name,
                content=("Error: Serper API key not configured. "
                         "Set the SERPER_API_KEY environment variable, or "
                         "InterGen will fall back to DuckDuckGo search."),
                success=False,
                # Nothing was sent: told in its own words, never narrated as a
                # search that errored.
                executed=False, outcome="unavailable",
                refusal=("the search service's API key is not configured, so "
                         "nothing was searched; setting SERPER_API_KEY "
                         "configures it, and without it the search falls back "
                         "to DuckDuckGo"),
            )
        try:
            data = json.dumps({"q": query, "num": num}).encode()
            req = urllib.request.Request(
                SERPER_URL,
                data=data,
                headers={
                    "X-API-KEY": api_key,
                    "Content-Type": "application/json",
                },
            )
            glass.emit("egress", "attempt", detail={
                "kind": "web_search", "destination": SERPER_URL,
                "method": req.get_method(), "query": query,
                "num_results": num, "payload_bytes": len(data),
                "payload_sha256": hashlib.sha256(data).hexdigest(),
            })
            with http_deadline.open_url(
                    req, timeout=_SEARCH_REQUEST_TIMEOUT, deadline=deadline) as resp:
                result = json.loads(resp.read())

            results = [
                (_on_one_line(item.get("title")), link,
                 _on_one_line(item.get("snippet")))
                for item in result.get("organic", [])
                if _names_a_site(link := _CONTROLS.sub("", str(item.get("link") or "")))
            ][:num]
            if not results:
                return None

            content, model_summary = self._render_with_page(query, results,
                                                            deadline=deadline)
            return ToolResult(
                call_id="", name=self.name,
                content=content,
                success=True,
                model_summary=model_summary,
            )
        except Exception as e:
            log.warning("Serper API error: %s", e)
            return None

    def _search_ddg(self, query: str, num: int, *,
                    deadline: float | None = None) -> ToolResult:
        """Search using DuckDuckGo HTML interface."""
        try:
            params = urllib.parse.urlencode({"q": query}).encode()
            req = urllib.request.Request(
                DDG_URL,
                data=params,
                # The site answers a request without Accept with a page that asks
                # for a person, and no result. The header says that the answer is
                # read as a web page; it tells nothing of the person or of this
                # machine. The name stays the assistant's own.
                headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
                method="POST",
            )
            glass.emit("egress", "attempt", detail={
                "kind": "web_search", "destination": DDG_URL,
                "method": req.get_method(), "query": query,
                "num_results": num, "payload_bytes": len(params),
                "payload_sha256": hashlib.sha256(params).hexdigest(),
            })
            with http_deadline.open_url(
                    req, timeout=_SEARCH_REQUEST_TIMEOUT, deadline=deadline) as resp:
                html = resp.read().decode("utf-8", errors="replace")
                status = getattr(resp, "status", None)

            results = self._parse_ddg_html(html, num)
            if not results and (status == 202 or "challenge-form" in html):
                return self._not_answered(query, (
                    f"DuckDuckGo turned down the search for \"{query}\" and sent "
                    "no results."))
            if not results and _A_RESULTS_PAGE not in html:
                return self._not_answered(query, (
                    f"DuckDuckGo answered the search for \"{query}\" with a page "
                    "that holds no results I can read."))
            if not results:
                return ToolResult(
                    call_id="", name=self.name,
                    content=f"No results found for: {query}",
                    success=True,
                )

            content, model_summary = self._render_with_page(query, results,
                                                            deadline=deadline)
            return ToolResult(
                call_id="", name=self.name,
                content=content,
                success=True,
                model_summary=model_summary,
            )
        except Exception as e:
            log.warning("DuckDuckGo search failed: %s", e)
            return self._not_answered(query, (
                f"The search for \"{query}\" did not go through, so I have "
                "nothing to tell you from the web."), content=f"Search failed: {e}")

    def _not_answered(self, query: str, words: str, *,
                      content: str = "") -> ToolResult:
        """A search that was sent and brought no answer: told in these words, with
        the address of the same search for the person's own browser, and never as a
        search that found nothing. The words are the code's (ToolResult.refusal),
        so no model rewords them."""
        address = "https://duckduckgo.com/?" + urllib.parse.urlencode({"q": query})
        words = f"{words} You can open the same search in your own browser: {address}"
        return ToolResult(call_id="", name=self.name, content=content or words,
                          success=False, refusal=words)

    def _render_with_page(self, query, results, *, deadline=None):
        """Carry page evidence through the same ingress boundary as snippets."""
        content, summary = render_search_results(query, results)
        if not results:
            return content, summary
        source = results[0][1]
        try:
            source, text, truncated = _fetch_page_text(source, deadline=deadline)
            if not text:
                raise ValueError("page contains no readable body text")
            label = "Page excerpt (truncated)" if truncated else "Page excerpt"
            page = f"Source: {source}\n{label}:\n{text}"
            model_page = f"Source: {source}\nPage excerpt:\n{text[:_PAGE_MODEL_CHARS]}"
        except Exception as exc:
            log.warning("Search page fetch unavailable: %s", exc)
            source = " ".join(source.split())
            text = ""
            page = f"Source: {source}\nThe linked page did not provide readable text."
            model_page = page
        # The source and retrieval outcome precede the external text, so the
        # answer renderer reads this header before any page or snippet content.
        content = page + "\n\n" + content
        if len(content) > _MODEL_OVERFLOW_CHARS:
            compact, _ = render_search_results(
                query, [(title, url, snippet[:_SNIPPET_CAP])
                        for title, url, snippet in results[:3]])
            summary = (model_page + "\n\n" + compact)[:_MODEL_OVERFLOW_CHARS]
        else:
            summary = content
        # JSON escapes field contents, so textual headings in any field cannot
        # change the page/listing boundary. The model keeps the readable view.
        evidence = json.dumps({
            "source": source, "page": text, "query": query,
            "results": [{"title": title, "url": url, "snippet": snippet or ""}
                        for title, url, snippet in results],
        }, separators=(",", ":"))
        content = "Web search evidence v1: " + evidence + "\n" + content
        return content, summary

    def _parse_ddg_html(self, html: str, num: int) -> list[tuple[str, str, str]]:
        """Parse DuckDuckGo HTML results page.

        Returns list of (title, url, snippet) tuples, the paid ones left out.
        """
        results = []

        def read(field: str) -> str:
            # As a person reads it: no tags, the site's character references as
            # the signs they stand for, on one line. The screen over outside text
            # then reads what the model reads.
            return _on_one_line(unescape(re.sub(r"<[^>]+>", "", field)))

        # One block a result: its title and address in <a class="result__a">, its
        # snippet, where it has one, in <a class="result__snippet">.
        for block in re.split(r'(?=<div class="result )', html):
            found = re.search(
                r'class="result__a"[^>]*href="([^"]*)"[^>]*>(.*?)</a>'
                r'(?:.*?class="result__snippet"[^>]*>(.*?)</(?:a|span)>)?',
                block, re.DOTALL)
            if found is None:
                continue
            url, title, snippet = (
                _CONTROLS.sub("", unescape(found[1])), read(found[2]), read(found[3] or ""))

            # A PAID RESULT IS NO RESULT. The site puts them in front of its own,
            # marks the block, and leads their address through its count of clicks
            # to the advertiser; the first result's address is the one fetched.
            if ("result--ad" in block.partition(">")[0]
                    or "duckduckgo.com/y.js?" in url):
                continue

            # DuckDuckGo wraps URLs in a redirect — extract the real URL
            if "uddg=" in url:
                match = re.search(r"uddg=([^&]+)", url)
                if match:
                    url = _CONTROLS.sub("", urllib.parse.unquote(match.group(1)))

            if title and _names_a_site(url):
                results.append((title, url, snippet))

        return results[:num]
