from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from turan.audit import AuditLog
from turan.config import Settings
from turan.llm import FakeLLM
from turan.task_engine import TaskEngine
from turan.validators import WebValidator
from turan.web_repair import WebRepairEngine
from tests.test_core import VALID_HTML, VALID_CSS, VALID_JS, PROMPT


BROKEN_HTML = '''<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="style.css"><title>Turan</title></head><body><main><section class="stats"><article class="stat">Toplam</article></section><h1>Görevler</h1></main><script src="app.js"></script></body></html>'''
BROKEN_CSS = '''*{box-sizing:border-box}body{margin:0;background:#07131b;color:#eef}.stats{display:grid;grid-template-columns:repeat(4,1fr)}'''
BROKEN_JS = '''const tasks=[]; function save(){ localStorage.setItem('tasks',JSON.stringify(tasks)); } function render(){ console.log(tasks); '''


class RebuiltRepairRegression(unittest.TestCase):
    def test_issue_scope_ignores_files_metadata(self):
        result = {
            "pass": False,
            "score": 88,
            "issues": ["Responsive CSS (@media) eksik"],
            "files": {"index": "index.html", "css": "styles.css", "js": "app.js"},
        }
        self.assertEqual(WebRepairEngine.target_types("validate_web", result), {"css"})

    def test_identical_broken_candidate_is_rejected_then_fixed(self):
        root = Path(tempfile.mkdtemp(prefix="turan_tx_repair_")) / "demo"
        root.mkdir(parents=True)
        (root / "index.html").write_text(BROKEN_HTML, encoding="utf-8")
        (root / "style.css").write_text(BROKEN_CSS, encoding="utf-8")
        (root / "app.js").write_text(BROKEN_JS, encoding="utf-8")
        validator = WebValidator()
        failing = validator.validate(root, PROMPT)
        self.assertFalse(failing["pass"])

        llm = FakeLLM([
            {"files": {"html": BROKEN_HTML, "css": BROKEN_CSS, "js": BROKEN_JS}},
            {"files": {"html": VALID_HTML, "css": VALID_CSS, "js": VALID_JS}},
        ])
        repair = WebRepairEngine(llm, max_attempts=3)
        out = repair.repair(root, PROMPT, "validate_web", failing, validator.validate)
        self.assertTrue(out["success"], out)
        self.assertGreaterEqual(len(out["attempts"]), 2)
        self.assertFalse(out["attempts"][0]["accepted"])
        self.assertTrue(validator.validate(root, PROMPT)["pass"])

    def test_exact_bad_html_css_js_task_repairs_transactionally_and_completes(self):
        home = Path(tempfile.mkdtemp(prefix="turan_rebuilt_engine_"))
        settings = Settings(home)
        settings.set("security.approval_for_overwrite", False)
        plan = {
            "project": "real_bug_demo",
            "goal": PROMPT,
            "project_type": "web",
            "steps": ["build", "validate", "review"],
            "deliverables": ["index.html", "style.css", "app.js"],
            "acceptance": ["quality>=90"],
            "memory_candidates": [],
        }
        scripted = [
            plan,
            {"action": "write_file", "path": "real_bug_demo/index.html", "content": BROKEN_HTML},
            {"action": "write_file", "path": "real_bug_demo/style.css", "content": BROKEN_CSS},
            {"action": "write_file", "path": "real_bug_demo/app.js", "content": BROKEN_JS},
            {"files": {"html": VALID_HTML, "css": VALID_CSS, "js": VALID_JS}},
            {"decision": "approve", "score": 96, "issues": [], "summary": "Transactional repair sonrası tüm kontroller geçti."},
        ]
        engine = TaskEngine(settings, FakeLLM(scripted), AuditLog(settings.paths.logs / "audit.jsonl"))
        engine.visual.llm = None
        tid = engine.create_task(PROMPT)
        deadline = time.time() + 30
        row = None
        while time.time() < deadline:
            row = engine.task(tid)
            if row and row["status"] in {"completed", "error", "cancelled"}:
                break
            time.sleep(.05)

        self.assertIsNotNone(row)
        self.assertEqual(row["status"], "completed", row)
        actions = [s["action"] for s in row["steps"]]
        self.assertIn("builder_preflight", actions)
        self.assertNotIn("browser_search", actions)
        self.assertNotIn("browser_fetch", actions)
        self.assertFalse(any("DUPLICATE_REPAIR" in str(s.get("output") or "") for s in row["steps"]))
        self.assertTrue(WebValidator().validate(settings.workspace / "real_bug_demo", PROMPT)["pass"])
        qsteps = [s for s in row["steps"] if s["action"] == "validate_quality"]
        self.assertTrue(qsteps)
        self.assertIn("Reviewer=approve", row["result"])


if __name__ == "__main__":
    unittest.main()
