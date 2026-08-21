from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from turan.router import ModelRouter
from turan.deep_research import DeepResearchEngine
from turan.system_doctor import SystemDoctor
from turan.desktop_operator import DesktopOperator


class DummySettings:
    def __init__(self):
        self.data = {
            "features": {
                "desktop_operator": {
                    "max_actions": 40, "max_ui_steps": 14, "visible_mode": True,
                    "mouse_duration": 1.25, "visible_step_wait": .55,
                    "visible_result_clicks": 1, "hover_before_click": .4,
                    "prefer_uia": True, "require_click_verification": True,
                    "app_focus_timeout": 8, "browser_load_wait": 2.2,
                },
                "browser": {"deep_research_sources": 8},
            }
        }
    def get(self, dotted, default=None):
        cur=self.data
        for part in dotted.split('.'):
            if not isinstance(cur,dict) or part not in cur: return default
            cur=cur[part]
        return cur


class DummyLLM:
    def __init__(self): self.routes=[]
    def chat(self, route, messages, json_mode=False, images=None):
        self.routes.append(route)
        if json_mode: return '{"actions":[]}'
        return "Özet [1]\nKaynaklar\nhttps://example.com/a"
    @staticmethod
    def parse_json(text): return {"actions":[]}


class SearchRow:
    def __init__(self,title,url,snippet=""):
        self.title=title; self.url=url; self.snippet=snippet


class DummyBrowser:
    def search(self,q,limit=5):
        return [
            SearchRow("A","https://example.com/a"),
            SearchRow("B","https://example.org/b"),
            SearchRow("C","https://example.net/c"),
        ][:limit]
    def fetch(self,url): return {"url":url,"text":"Kaynak metni "*200}


class DummyVision: pass
class DummyAudit: pass
class DummyBackend: pass


class V14Tests(unittest.TestCase):
    def test_router_fast_default(self):
        r=ModelRouter()
        self.assertEqual(r.classify("Steam'i aç"),"fast")
        self.assertEqual(r.classify("Google'da ekran kartı fiyatlarını araştır"),"fast")
        self.assertEqual(r.classify("bilgisayarın durumunu kontrol et"),"fast")

    def test_router_smart_only_complex(self):
        r=ModelRouter()
        self.assertEqual(r.classify("Bu sorunun kök nedenini bul ve derin analiz yap"),"smart")
        self.assertEqual(r.classify("Python kodu yaz"),"code")
        self.assertEqual(r.classify("bu fotoğrafı analiz et"),"vision")

    def test_deep_research_uses_fast_and_links(self):
        llm=DummyLLM(); eng=DeepResearchEngine(DummyBrowser(),llm)
        row=eng.research("RTX 5070 fiyatları",limit=5)
        self.assertTrue(row["ok"])
        self.assertGreaterEqual(len(row["sources"]),3)
        self.assertTrue(all(x.get("url") for x in row["sources"]))
        self.assertIn("fast",llm.routes)
        self.assertNotIn("smart",llm.routes)

    def test_system_doctor_low_risk_network(self):
        d=SystemDoctor()
        fake={"checks":{"dns_ok":False,"internet":{"ok":False}},"recommendations":[]}
        with patch.object(d,"diagnose",return_value=fake), patch.object(d,"flush_dns",return_value={"ok":True}):
            row=d.handle("internet çalışmıyor")
        self.assertTrue(row["ok"])
        names=[x.get("action") for x in row["actions"]]
        self.assertIn("flush_dns",names)
        self.assertIn("open_settings",names)

    def _operator(self):
        td=tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup)
        return DesktopOperator(DummySettings(),DummyLLM(),DummyVision(),DummyBrowser(),DummyAudit(),workspace=Path(td.name),backend=DummyBackend())

    def test_deep_research_deterministic_route(self):
        op=self._operator()
        plan=op._deterministic_plan("Google'da RTX 5070 fiyatlarını derin araştır, kaynak linklerini ver")
        self.assertTrue(any(x.get("action")=="deep_research" for x in plan),plan)
        self.assertFalse(any(x.get("action")=="open_app" and x.get("name")=="Google Chrome" for x in plan),plan)

    def test_system_doctor_deterministic_route(self):
        op=self._operator()
        plan=op._deterministic_plan("Bilgisayar neden yavaş, sistemi kontrol et ve nedenini bul")
        self.assertTrue(any(x.get("action")=="system_doctor" for x in plan),plan)

    def test_compound_app_command_gets_ui_goal(self):
        op=self._operator()
        plan=op._deterministic_plan("Visual Studio Code'u aç ve yeni dosya oluştur, içine test yaz ve kaydet")
        self.assertTrue(any(x.get("action")=="open_app" for x in plan),plan)
        self.assertTrue(any(x.get("action")=="ui_goal" for x in plan),plan)

    def test_validate_v14_actions(self):
        op=self._operator()
        rows=op.validate_plan([
            {"action":"deep_research","query":"x"},
            {"action":"system_doctor","issue":"internet"},
            {"action":"safe_fix","fix":"format"},
        ])
        self.assertEqual([x["action"] for x in rows],["deep_research","system_doctor"])


if __name__ == '__main__': unittest.main()
