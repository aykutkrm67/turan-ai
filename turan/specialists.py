from __future__ import annotations

import json


class SpecialistTeam:
    def __init__(self,llm):
        self.llm=llm

    def _ask(self,role: str, prompt: str, schema: str) -> dict:
        system=f"Sen Turan {role} uzmanısın. Güvenlik sınırlarını değiştirme. Sadece JSON döndür. Beklenen şema: {schema}"
        route = "reviewer" if "Reviewer" in role else ("code" if role == "Coder" else "smart")
        text=self.llm.chat(route,[{"role":"system","content":system},{"role":"user","content":prompt}],json_mode=True)
        return self.llm.parse_json(text)

    def code_review(self,files_summary: str,goal: str):
        return self._ask("Code Reviewer",f"HEDEF:{goal}\nDOSYALAR:{files_summary[:20000]}",'{"score":0-100,"issues":[],"suggestions":[]}')

    def security_review(self,files_summary: str):
        return self._ask("Security Reviewer",f"Yerel kişisel ajan projesindeki kodu güvenlik sınırları açısından incele:\n{files_summary[:20000]}",'{"pass":true,"issues":[],"summary":"..."}')

    def memory_extract(self,prompt: str,result: str):
        return self._ask("Memory Agent",f"Görevden gelecekte tekrar yararlı olacak en fazla 5 kalıcı karar/ders çıkar.\nGÖREV:{prompt}\nSONUÇ:{result}",'{"memories":[{"kind":"lesson","title":"...","content":"...","importance":0-100}]}')
