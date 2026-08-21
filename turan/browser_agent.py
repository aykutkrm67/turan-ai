from __future__ import annotations

import html
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass

from .policy import Policy, SecurityError


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str = ""


class BrowserAgent:
    def __init__(self, policy: Policy, enabled: bool = True, max_bytes: int = 2_000_000):
        self.policy = policy
        self.enabled = enabled
        self.max_bytes = int(max_bytes)
        self.user_agent = "TuranAI/ONE (+local personal assistant)"

    def _ensure(self):
        if not self.enabled:
            raise SecurityError("Internet/browser agent devre dışı.")

    def fetch(self, url: str) -> dict:
        self._ensure()
        safe = self.policy.public_http_url(url)
        req = urllib.request.Request(safe, headers={"User-Agent": self.user_agent, "Accept":"text/html,text/plain;q=0.9,*/*;q=0.5"})
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read(self.max_bytes + 1)
            if len(raw) > self.max_bytes:
                raw = raw[: self.max_bytes]
            ctype = r.headers.get_content_type()
            charset = r.headers.get_content_charset() or "utf-8"
            text = raw.decode(charset, errors="replace")
            final = r.geturl()
        return {"url": final, "content_type": ctype, "text": self.extract_text(text) if "html" in ctype else text[:200_000], "bytes": len(raw)}

    @staticmethod
    def extract_text(doc: str) -> str:
        doc = re.sub(r"<(script|style|noscript).*?</\1>", " ", doc, flags=re.I|re.S)
        doc = re.sub(r"<br\s*/?>|</p>|</div>|</li>|</h\d>", "\n", doc, flags=re.I)
        doc = re.sub(r"<[^>]+>", " ", doc)
        doc = html.unescape(doc)
        doc = re.sub(r"[ \t]+", " ", doc)
        doc = re.sub(r"\n\s*\n+", "\n\n", doc)
        return doc.strip()[:200_000]

    @classmethod
    def _parse_search_html(cls, doc: str, limit: int) -> list[SearchResult]:
        out: list[SearchResult] = []
        seen: set[str] = set()
        patterns = (
            re.compile(r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.I | re.S),
            re.compile(r'<a[^>]+href="([^"]+)"[^>]*class="[^"]*result-link[^"]*"[^>]*>(.*?)</a>', re.I | re.S),
            re.compile(r'<a[^>]+rel="nofollow"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.I | re.S),
        )
        for pattern in patterns:
            for href, title in pattern.findall(doc):
                title = cls.extract_text(title).replace("\n", " ")
                href = html.unescape(href)
                parsed = urllib.parse.urlparse(href)
                actual = urllib.parse.parse_qs(parsed.query).get("uddg", [href])[0]
                actual = urllib.parse.unquote(actual)
                if actual.startswith("//"):
                    actual = "https:" + actual
                if not actual.startswith(("http://", "https://")) or actual in seen:
                    continue
                seen.add(actual)
                out.append(SearchResult(title=title[:180], url=actual))
                if len(out) >= limit:
                    return out
        return out

    def search(self, query: str, limit: int = 5) -> list[SearchResult]:
        self._ensure()
        q = urllib.parse.quote_plus(query[:500])
        endpoints = (
            f"https://html.duckduckgo.com/html/?q={q}",
            f"https://lite.duckduckgo.com/lite/?q={q}",
        )
        for endpoint in endpoints:
            try:
                safe = self.policy.public_http_url(endpoint)
                req = urllib.request.Request(safe, headers={"User-Agent": self.user_agent, "Accept": "text/html,*/*;q=0.5"})
                with urllib.request.urlopen(req, timeout=15) as r:
                    doc = r.read(self.max_bytes).decode(r.headers.get_content_charset() or "utf-8", errors="replace")
                rows = []
                for row in self._parse_search_html(doc, max(1, int(limit))):
                    try:
                        row.url = self.policy.public_http_url(row.url)
                    except Exception:
                        continue
                    rows.append(row)
                    if len(rows) >= limit:
                        break
                if rows:
                    return rows
            except Exception:
                continue
        return []

