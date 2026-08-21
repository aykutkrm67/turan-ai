from __future__ import annotations

import concurrent.futures
import json
import re
import urllib.parse
from typing import Any


class DeepResearchEngine:
    """Fast, source-linked research over the existing bounded BrowserAgent.

    Search and fetch are deterministic/network bounded. Synthesis defaults to
    the FAST model so everyday research does not wake the 8B model.
    """

    def __init__(self, browser, llm, settings=None):
        self.browser = browser
        self.llm = llm
        self.settings = settings

    @staticmethod
    def _host(url: str) -> str:
        try:
            return (urllib.parse.urlparse(url).hostname or "").lower()
        except Exception:
            return ""

    @staticmethod
    def _clean_query(question: str) -> str:
        q = re.sub(r"\s+", " ", str(question or "")).strip()
        return q[:500]

    def _search(self, query: str, limit: int) -> list[dict[str, Any]]:
        rows = []
        seen_urls: set[str] = set()
        seen_hosts: dict[str, int] = {}
        # One broad query and one corroboration query. Keep the second query
        # conservative so it does not distort product/technical names.
        variants = [query]
        if len(query.split()) >= 2:
            variants.append(query + " inceleme kaynak")
        for q in variants:
            try:
                results = self.browser.search(q, limit=max(4, limit))
            except Exception:
                continue
            for r in results:
                url = str(getattr(r, "url", "") or "")
                if not url or url in seen_urls:
                    continue
                host = self._host(url)
                if not host:
                    continue
                # Avoid letting one domain dominate the synthesis.
                if seen_hosts.get(host, 0) >= 2:
                    continue
                seen_urls.add(url)
                seen_hosts[host] = seen_hosts.get(host, 0) + 1
                rows.append({
                    "title": str(getattr(r, "title", "") or "")[:220],
                    "url": url,
                    "snippet": str(getattr(r, "snippet", "") or "")[:1200],
                    "host": host,
                })
                if len(rows) >= limit:
                    return rows
        return rows

    def _fetch_one(self, row: dict[str, Any]) -> dict[str, Any]:
        out = dict(row)
        try:
            page = self.browser.fetch(row["url"])
            text = str(page.get("text") or "")
            out.update({"ok": True, "final_url": page.get("url") or row["url"], "text": text[:18000]})
        except Exception as exc:
            out.update({"ok": False, "error": str(exc), "text": ""})
        return out

    def research(self, question: str, limit: int = 8) -> dict[str, Any]:
        query = self._clean_query(question)
        if not query:
            return {"ok": False, "query": query, "summary": "Araştırma sorgusu boş.", "sources": []}
        limit = max(3, min(int(limit), 10))
        found = self._search(query, limit)
        if not found:
            return {"ok": False, "query": query, "summary": "Arama sonucu bulunamadı.", "sources": []}

        docs: list[dict[str, Any]] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(found))) as ex:
            futs = [ex.submit(self._fetch_one, row) for row in found]
            for fut in futs:
                try:
                    docs.append(fut.result(timeout=20))
                except Exception as exc:
                    docs.append({"ok": False, "error": str(exc), "text": ""})

        usable = [d for d in docs if d.get("ok") and str(d.get("text") or "").strip()]
        source_rows = [
            {"title": d.get("title", ""), "url": d.get("final_url") or d.get("url", ""), "host": d.get("host", ""), "ok": bool(d.get("ok"))}
            for d in docs
        ]
        if not usable:
            return {"ok": False, "query": query, "summary": "Kaynak sayfaları okunamadı.", "sources": source_rows}

        packed = []
        for i, d in enumerate(usable[:6], 1):
            packed.append({"id": i, "title": d.get("title", ""), "url": d.get("final_url") or d.get("url", ""), "text": str(d.get("text") or "")[:14000]})
        prompt = (
            "Aşağıdaki web kaynaklarına dayanarak Türkçe, kısa ama faydalı bir araştırma özeti çıkar. "
            "Kaynakta olmayan bilgi uydurma. Çelişki varsa belirt. Her önemli bulguda kaynak numarasını [1] biçiminde yaz. "
            "En sonda 'Kaynaklar' altında URL'leri listele.\n"
            f"SORU: {query}\nKAYNAKLAR: {json.dumps(packed, ensure_ascii=False)[:52000]}"
        )
        try:
            # Performance policy: research synthesis stays on FAST by default.
            summary = self.llm.chat("fast", [{"role": "user", "content": prompt}])[:12000]
        except Exception as exc:
            summary = "Kaynaklar toplandı ancak model özeti üretilemedi: " + str(exc)
        return {
            "ok": True,
            "query": query,
            "summary": summary,
            "sources": source_rows,
            "fetched": len(usable),
            "searched": len(found),
        }
