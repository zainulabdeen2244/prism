"""Fetch a public web page and return it as readable text.

Blocks localhost / private-network addresses (including after redirects) so
the model can't use this tool to poke at PRISM's own API or the local network.
"""

import html
import ipaddress
import re
import socket
from urllib.parse import urljoin, urlparse

import httpx

from .base import Tool, ToolContext, ToolError, ToolResult

MAX_BYTES = 2 * 1024 * 1024
MAX_CHARS = 20_000
MAX_REDIRECTS = 5


def _check_public(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ToolError("Only http(s) URLs are allowed")
    try:
        infos = socket.getaddrinfo(parsed.hostname, None)
    except socket.gaierror as e:
        raise ToolError(f"Cannot resolve host: {parsed.hostname}") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ToolError("Local and private network addresses are blocked")


def _html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr)>", "\n", raw)
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


class WebFetch(Tool):
    name = "web_fetch"
    description = "Read a web page as text."
    parameters = {"url": {"type": "string", "description": "http(s) URL"}}
    required = ["url"]

    def run(self, ctx: ToolContext, url: str) -> ToolResult:
        try:
            with httpx.Client(timeout=20, follow_redirects=False, headers={"User-Agent": "PRISM/0.1"}) as client:
                for _ in range(MAX_REDIRECTS + 1):
                    _check_public(url)
                    r = client.get(url)
                    if r.is_redirect and "location" in r.headers:
                        url = urljoin(url, r.headers["location"])
                        continue
                    break
                else:
                    raise ToolError("Too many redirects")
        except httpx.HTTPError as e:
            raise ToolError(f"Fetch failed: {e}") from e

        if r.status_code >= 400:
            raise ToolError(f"HTTP {r.status_code} for {url}")
        body = r.content[:MAX_BYTES].decode(r.encoding or "utf-8", errors="replace")
        text = _html_to_text(body) if "html" in r.headers.get("content-type", "") else body
        if len(text) > MAX_CHARS:
            text = text[:MAX_CHARS] + "\n[...page truncated...]"
        return ToolResult(True, f"URL: {url}\n\n{text}")
