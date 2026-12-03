"""Search the web. Uses Tavily when TAVILY_API_KEY is set, otherwise DuckDuckGo's HTML page.

The DuckDuckGo fallback needs no key but is unofficial and may break or rate-limit.
"""

import html
import re
from urllib.parse import parse_qs, unquote, urlparse

import httpx

import config

from .base import Tool, ToolContext, ToolError, ToolResult

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PRISM/0.1"


def _strip_tags(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()


def _tavily(query: str, max_results: int) -> list[dict]:
    r = httpx.post(
        "https://api.tavily.com/search",
        headers={"Authorization": f"Bearer {config.TAVILY_API_KEY}"},
        json={"query": query, "max_results": max_results},
        timeout=20,
    )
    r.raise_for_status()
    return [
        {"title": x.get("title", ""), "url": x.get("url", ""), "snippet": x.get("content", "")}
        for x in r.json().get("results", [])
    ]


def _duckduckgo(query: str, max_results: int) -> list[dict]:
    r = httpx.post(
        "https://html.duckduckgo.com/html/",
        data={"q": query},
        headers={"User-Agent": USER_AGENT},
        timeout=20,
        follow_redirects=True,
    )
    r.raise_for_status()
    links = re.findall(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', r.text, re.S)
    snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</(?:a|div)>', r.text, re.S)
    results = []
    for i, (href, title) in enumerate(links[:max_results]):
        url = html.unescape(href)
        if "uddg=" in url:  # DuckDuckGo redirect link -> real target
            url = unquote(parse_qs(urlparse(url).query).get("uddg", [url])[0])
        results.append({
            "title": _strip_tags(title),
            "url": url,
            "snippet": _strip_tags(snippets[i]) if i < len(snippets) else "",
        })
    return results


class WebSearch(Tool):
    name = "web_search"
    description = "Search the web."
    parameters = {
        "query": {"type": "string", "description": "Query"},
        "max_results": {"type": "integer", "description": "1-10"},
    }
    required = ["query"]

    def run(self, ctx: ToolContext, query: str, max_results: int = 5) -> ToolResult:
        if not query.strip():
            raise ToolError("query must not be empty")
        max_results = max(1, min(int(max_results), 10))
        try:
            results = _tavily(query, max_results) if config.TAVILY_API_KEY else _duckduckgo(query, max_results)
        except httpx.HTTPError as e:
            raise ToolError(f"Search failed: {e}") from e
        if not results:
            return ToolResult(True, "No results.")
        lines = [f"{i}. {r['title']}\n   {r['url']}\n   {r['snippet']}" for i, r in enumerate(results, 1)]
        return ToolResult(True, "\n".join(lines))
