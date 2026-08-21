from __future__ import annotations

import json


class ResearchAgent:
    def __init__(self, browser, llm):
        self.browser = browser
        self.llm = llm

    def research(self, question: str, limit: int = 4) -> dict:
        results = self.browser.search(question, limit=limit)
        sources=[]
        for r in results:
            try:
                page=self.browser.fetch(r.url)
                sources.append({"title":r.title,"url":r.url,"text":page["text"][:10000]})
            except Exception as exc:
                sources.append({"title":r.title,"url":r.url,"error":str(exc)})
        prompt=("Aşağıdaki web kaynaklarından soruya kısa, kaynak URL'leri belirtilmiş araştırma özeti çıkar. "
                "Kaynakta olmayan bilgi uydurma. JSON döndür: {\"summary\":\"...\",\"findings\":[...],\"sources\":[...]}\n"
                f"SORU: {question}\nKAYNAKLAR: {json.dumps(sources,ensure_ascii=False)[:28000]}")
        text=self.llm.chat("smart",[{"role":"user","content":prompt}],json_mode=True)
        return self.llm.parse_json(text)
