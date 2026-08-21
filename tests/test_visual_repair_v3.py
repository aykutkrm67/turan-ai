from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from turan.llm import FakeLLM
from turan.task_engine import TaskEngine
from turan.visual_repair import VisualRepairEngine


BASE_HTML = '''<!doctype html><html><head><link rel="stylesheet" href="style.css"></head><body><main id="app"><h1>Görevler</h1><input id="taskInput"><button id="addTask">Ekle</button></main><script src="app.js"></script></body></html>'''
BASE_CSS = '''body{margin:0;background:#07131b;color:#eef} main{max-width:1000px;margin:auto}'''
BASE_JS = '''document.querySelector('#addTask').addEventListener('click',()=>{const x=document.querySelector('#taskInput').value; localStorage.setItem('lastTask',x);});'''


def proposal(label: str) -> dict:
    html = BASE_HTML.replace('<main id="app">', f'<main id="app" data-visual="{label}">')
    css = BASE_CSS + f'\n/* {label} */\n@media(max-width:600px){{main{{padding:12px}}}}'
    return {"files": {"html": html, "css": css}}


class VisualRepairV3Regression(unittest.TestCase):
    def _project(self) -> Path:
        root = Path(tempfile.mkdtemp(prefix="turan_visual_v3_")) / "demo"
        root.mkdir(parents=True)
        (root / "index.html").write_text(BASE_HTML, encoding="utf-8")
        (root / "style.css").write_text(BASE_CSS, encoding="utf-8")
        (root / "app.js").write_text(BASE_JS, encoding="utf-8")
        return root

    def test_exact_73_73_62_regression_is_rejected_then_92_is_committed(self):
        root = self._project()
        failing = {
            "pass": False,
            "score": 73,
            "issues": ["İstenen istatistik kartları için yeterli görünür kart/panel yapısı yok"],
            "vision_issues": ["Arayüz fazla basit; tema ve bilgi hiyerarşisi güçlendirilmeli"],
            "screenshots": {},
        }
        llm = FakeLLM([proposal("same73"), proposal("worse62"), proposal("good92")])
        engine = VisualRepairEngine(llm, max_attempts=4, min_accept_score=75)

        def visual(temp_project: Path, _prompt: str) -> dict:
            html = (temp_project / "index.html").read_text(encoding="utf-8")
            if 'data-visual="same73"' in html:
                return {"pass": False, "score": 73, "issues": failing["issues"], "vision_issues": failing["vision_issues"]}
            if 'data-visual="worse62"' in html:
                return {"pass": False, "score": 62, "issues": [], "vision_issues": ["Görsel kalite geriledi"]}
            if 'data-visual="good92"' in html:
                return {"pass": True, "score": 92, "issues": [], "vision_issues": []}
            return failing

        guard = lambda _p, _prompt: {"pass": True, "score": 100, "issues": []}
        before_js = (root / "app.js").read_text(encoding="utf-8")
        out = engine.repair(root, "istatistik kartları ve Turan teması", failing, visual, guard, guard)

        self.assertTrue(out["success"], out)
        self.assertEqual([x["after_score"] for x in out["attempts"] if "after_score" in x], [73, 62, 92])
        self.assertFalse(out["attempts"][0]["accepted"])
        self.assertFalse(out["attempts"][1]["accepted"])
        self.assertTrue(out["attempts"][2]["accepted"])
        self.assertIn('data-visual="good92"', (root / "index.html").read_text(encoding="utf-8"))
        self.assertEqual((root / "app.js").read_text(encoding="utf-8"), before_js)
        self.assertTrue(out["js_unchanged"])

    def test_visual_candidate_that_breaks_functionality_is_never_committed(self):
        root = self._project()
        failing = {"pass": False, "score": 70, "issues": ["Kart/panel hiyerarşisi zayıf"], "screenshots": {}}
        llm = FakeLLM([proposal("breakfunc"), proposal("good90")])
        engine = VisualRepairEngine(llm, max_attempts=2, min_accept_score=75)

        def visual(temp_project: Path, _prompt: str) -> dict:
            html = (temp_project / "index.html").read_text(encoding="utf-8")
            if 'good90' in html:
                return {"pass": True, "score": 90, "issues": [], "vision_issues": []}
            return {"pass": True, "score": 95, "issues": [], "vision_issues": []}

        web_guard = lambda _p, _prompt: {"pass": True, "score": 100, "issues": []}
        calls = {"n": 0}
        def functional_guard(_p, _prompt):
            calls["n"] += 1
            if calls["n"] == 1:
                return {"pass": False, "score": 50, "issues": ["Görev ekleme akışı bozuldu"]}
            return {"pass": True, "score": 100, "issues": []}

        out = engine.repair(root, "profesyonel görünüm", failing, visual, web_guard, functional_guard)
        self.assertTrue(out["success"], out)
        self.assertFalse(out["attempts"][0]["accepted"])
        self.assertIn("çalışan yapı/işlevi bozdu", out["attempts"][0]["reason"])
        self.assertIn('data-visual="good90"', (root / "index.html").read_text(encoding="utf-8"))

    def test_task_engine_routes_visual_failure_to_visual_transaction(self):
        obj = TaskEngine.__new__(TaskEngine)
        class RepairStub:
            def clear(self, _task_id):
                pass
        obj.repair = RepairStub()

        class ValidatorStub:
            def __init__(self, rows):
                self.rows = list(rows)
            def validate(self, _project, _prompt):
                return self.rows.pop(0) if len(self.rows) > 1 else self.rows[0]

        obj.web = ValidatorStub([{"pass": True, "score": 100, "issues": []}])
        obj.visual = ValidatorStub([{"pass": False, "score": 73, "issues": ["kart eksik"]}])
        obj.functional = ValidatorStub([{"pass": True, "score": 100, "issues": []}])
        obj.quality = ValidatorStub([{"pass": True, "score": 94, "issues": []}])

        class VisualRepairStub:
            def repair(self, project_dir, prompt, failing, visual_fn, web_fn, functional_fn):
                return {"success": True, "targets": ["html", "css"], "result": {"pass": True, "score": 91, "issues": []}}
        class WebRepairStub:
            def repair(self, *args, **kwargs):
                raise AssertionError("Visual failure generic WebRepairEngine'e gitmemeli")
        obj.visual_repair = VisualRepairStub()
        obj.web_repair = WebRepairStub()

        steps = []
        obj._step = lambda task_id, step_no, action, detail, status, output: steps.append((action, status, output))
        project = self._project()
        state = {}
        step_no, ok, err = obj._run_web_pipeline(1, "görsel test", project, state, 0)
        self.assertTrue(ok, err)
        self.assertIn("visual_repair_transaction", [x[0] for x in steps])
        self.assertNotIn("repair_transaction", [x[0] for x in steps])
        self.assertEqual(state["validate_visual"]["score"], 91)


if __name__ == "__main__":
    unittest.main()
