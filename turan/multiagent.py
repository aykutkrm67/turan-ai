from __future__ import annotations

import json


PLANNER_SYSTEM = """Sen Turan Planner'sın. Kullanıcı hedefini bozmadan uygulanabilir plan çıkar. Güvenlik sınırlarını değiştirme. Sadece JSON döndür: {\"project\":\"kısa_ad\",\"goal\":\"...\",\"project_type\":\"web|python|research|general\",\"steps\":[...],\"deliverables\":[...],\"acceptance\":[...],\"memory_candidates\":[{\"kind\":\"decision\",\"title\":\"...\",\"content\":\"...\",\"importance\":70}]}"""

REVIEWER_SYSTEM = """Sen Turan Reviewer'sın. Executor işini kullanıcı isteğine göre bağımsız denetle. Validator sonuçlarını dikkate al ama kullanıcının istemediği özellikleri uydurma. Sadece JSON döndür: {\"decision\":\"approve|revise\",\"score\":0-100,\"issues\":[...],\"summary\":\"...\"}. Quality Gate başarısızsa approve verme."""


class MultiAgent:
    def __init__(self, llm, memory):
        self.llm = llm
        self.memory = memory

    def plan(self, prompt: str) -> dict:
        context = self.memory.recall(prompt, limit=6)
        msg = f"KULLANICI: {prompt}\nILGILI HAFIZA: {json.dumps(context, ensure_ascii=False)[:6000]}"
        text = self.llm.chat("smart", [{"role":"system","content":PLANNER_SYSTEM},{"role":"user","content":msg}], json_mode=True)
        plan = self.llm.parse_json(text)
        plan.setdefault("project", "turan_project")
        plan.setdefault("goal", prompt)
        plan.setdefault("project_type", "general")
        plan.setdefault("steps", [])
        plan.setdefault("acceptance", [])
        return plan

    def review(self, prompt: str, plan: dict, validation: dict, project_summary: str) -> dict:
        msg = f"KULLANICI: {prompt}\nPLAN: {json.dumps(plan, ensure_ascii=False)[:7000]}\nVALIDATION: {json.dumps(validation, ensure_ascii=False)[:9000]}\nPROJE OZETI: {project_summary[:5000]}"
        messages = [{"role":"system","content":REVIEWER_SYSTEM},{"role":"user","content":msg}]
        last = {}
        for _ in range(6):
            text = self.llm.chat("reviewer", messages, json_mode=True)
            obj = self.llm.parse_json(text)
            last = obj
            decision = str(obj.get("decision", "")).lower()
            if decision in {"approve", "revise"}:
                obj["decision"] = decision
                obj["score"] = max(0, min(100, int(obj.get("score", 0))))
                obj.setdefault("issues", [])
                obj.setdefault("summary", "")
                return obj
            messages.append({"role":"assistant","content":json.dumps(obj, ensure_ascii=False)})
            messages.append({"role":"user","content":"Bu bir Executor action'i veya gecersiz reviewer cevabi. Sadece decision=approve|revise, score, issues, summary alanlariyla Reviewer JSON'u dondur."})
        return {"decision":"revise","score":0,"issues":["Reviewer geçerli karar üretemedi."],"summary":json.dumps(last,ensure_ascii=False)[:1000]}
