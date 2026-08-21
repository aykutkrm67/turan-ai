from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from turan.audit import AuditLog
from turan.config import Settings
from turan.llm import FakeLLM
from turan.task_engine import TaskEngine
from tests.test_core import VALID_HTML, VALID_CSS, VALID_JS, PROMPT


class WorkflowGuardRegression(unittest.TestCase):
    def _wait(self, engine, tid, seconds=25):
        deadline=time.time()+seconds
        row=None
        while time.time()<deadline:
            row=engine.task(tid)
            if row and row["status"] in {"completed","error","cancelled"}:
                return row
            time.sleep(.05)
        return row

    def test_local_web_task_cannot_drift_into_browser_404_loop(self):
        home=Path(tempfile.mkdtemp(prefix="turan_guard_"))
        settings=Settings(home)
        settings.set("security.approval_for_overwrite",False)
        plan={
            "project":"guard_demo",
            "goal":PROMPT,
            "project_type":"web",
            "steps":["build","validate","review"],
            "deliverables":["index.html","style.css","app.js"],
            "acceptance":["quality>=90"],
            "memory_candidates":[],
        }

        # This deliberately reproduces the bad real-world sequence:
        # after build the model tries run_python, browser_search, browser_fetch,
        # browser_search. The deterministic guard must convert those four actions
        # into the four required validators.
        scripted=[
            plan,
            {"action":"write_file","path":"guard_demo/index.html","content":VALID_HTML},
            {"action":"write_file","path":"guard_demo/style.css","content":VALID_CSS},
            {"action":"write_file","path":"guard_demo/app.js","content":VALID_JS},
            {"action":"run_python","path":"guard_demo/test.py"},
            {"action":"browser_search","query":"gereksiz arama"},
            {"action":"browser_fetch","url":"https://example.invalid/404"},
            {"action":"browser_search","query":"gereksiz arama 2"},
            {"decision":"approve","score":96,"issues":[],"summary":"Tamam."},
            {"action":"respond","message":"Guard testi tamamlandı."},
        ]

        engine=TaskEngine(settings,FakeLLM(scripted),AuditLog(settings.paths.logs/"audit.jsonl"))
        engine.visual.llm=None
        # Workflow-guard regression is about action routing, not browser rendering.
        # Real validator/browser behavior is covered independently by test_core
        # and test_real_browser. Keeping these gates deterministic prevents a
        # Playwright helper lifecycle from making this routing test flaky.
        engine.web.validate=lambda project,prompt: {"pass":True,"score":100,"issues":[]}
        engine.visual.validate=lambda project,prompt: {"pass":True,"score":100,"issues":[]}
        engine.functional.validate=lambda project,prompt: {"pass":True,"score":100,"issues":[]}
        engine.quality.validate=lambda project,prompt: {"pass":True,"score":96,"issues":[],"web":{"pass":True},"visual":{"pass":True},"functional":{"pass":True}}
        tid=engine.create_task(PROMPT)
        row=self._wait(engine,tid)

        self.assertIsNotNone(row)
        self.assertEqual(row["status"],"completed",row)
        actions=[s["action"] for s in row["steps"]]

        # Drift actions must never execute as steps.
        self.assertNotIn("run_python",actions)
        self.assertNotIn("browser_search",actions)
        self.assertNotIn("browser_fetch",actions)

        # Exact deterministic validator chain must appear.
        chain=["validate_web","validate_visual","validate_functional","validate_quality"]
        positions=[actions.index(x) for x in chain]
        self.assertEqual(positions,sorted(positions),actions)
        self.assertIn("reviewer",actions)

        # Rebuilt core starts the deterministic pipeline as soon as the three
        # web files exist, so the model's drift actions are never executed at all.
        self.assertIn("validate_quality", actions)

    def test_internet_scope_detection_is_explicit(self):
        home=Path(tempfile.mkdtemp(prefix="turan_scope_"))
        settings=Settings(home)
        engine=TaskEngine(settings,FakeLLM([]),AuditLog(settings.paths.logs/"audit.jsonl"))

        self.assertFalse(engine._internet_requested("Profesyonel web uygulaması oluştur ve localStorage kullan.", {"project_type":"web"}))
        self.assertFalse(engine._internet_requested("Web validator çalıştır.", {"project_type":"web"}))
        self.assertTrue(engine._internet_requested("İnternetten güncel kaynakları araştır.", {"project_type":"research"}))
        self.assertTrue(engine._internet_requested("https://example.com sayfasını incele.", {"project_type":"web"}))


if __name__=="__main__":
    unittest.main()
