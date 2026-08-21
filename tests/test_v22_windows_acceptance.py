from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from turan.desktop_operator import DesktopOperator


PROMPT = "Masaüstündeki açık uygulamaları gözlemle, isimlerini listele ve hiçbir şeye tıklamadan sonucu doğrula."


class ExplodingBackend:
    def __getattr__(self, name):
        def boom(*args, **kwargs):
            raise AssertionError(f"read-only path touched input backend: {name}")
        return boom


class NoLLM:
    def chat(self, *args, **kwargs):
        raise AssertionError("read-only window evidence must not need an LLM")

    @staticmethod
    def parse_json(text):
        return {}


class V22WindowsAcceptanceTests(unittest.TestCase):
    def make_op(self):
        op = object.__new__(DesktopOperator)
        op.backend = ExplodingBackend()
        op.llm = NoLLM()
        op.prefer_uia = True
        op._get = lambda key, default=None: default
        return op

    def test_exact_windows_acceptance_prompt_is_read_only(self):
        self.assertTrue(DesktopOperator._is_read_only_goal(PROMPT))
        self.assertTrue(DesktopOperator._is_read_only_goal("Açık pencereleri listele"))
        self.assertFalse(DesktopOperator._is_read_only_goal("Chrome'u aç ve ilk sonuca tıkla"))
        self.assertFalse(DesktopOperator._is_read_only_goal("Mikrofon erişimini aç"))

    def test_read_only_prompt_gets_single_deterministic_goal(self):
        op = self.make_op()
        plan = DesktopOperator._deterministic_plan(op, PROMPT)
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]["action"], "human_ui_goal")
        self.assertTrue(plan[0].get("_read_only"))
        self.assertTrue(plan[0].get("_verify"))

    def test_human_ui_goal_short_circuits_to_read_only_report(self):
        op = self.make_op()
        expected = {"ok": True, "done": True, "mode": "v22_read_only_window_report"}
        with patch.object(op, "_read_only_window_report", return_value=expected) as report:
            row = DesktopOperator._human_ui_goal(op, PROMPT, Path(tempfile.gettempdir()))
        self.assertEqual(row, expected)
        report.assert_called_once_with(PROMPT)

    def test_read_only_report_lists_real_window_evidence_without_input(self):
        op = self.make_op()
        op._visible_windows_snapshot = lambda limit=40: {
            "ok": True,
            "windows": [
                {"handle": 1, "title": "Turan AI V22", "process": "msedge.exe", "foreground": True},
                {"handle": 2, "title": "Komut İstemi", "process": "cmd.exe", "foreground": False},
            ],
            "count": 2,
            "read_only": True,
        }
        row = DesktopOperator._read_only_window_report(op, PROMPT)
        self.assertTrue(row["ok"])
        self.assertTrue(row["verified"])
        self.assertEqual(row["input_actions"], 0)
        self.assertEqual(row["window_names"], ["Turan AI V22", "Komut İstemi"])
        self.assertIn("FINAL RESULT", row["answer"])
        self.assertIn("\n- Turan AI V22", row["answer"])
        self.assertIn("\n- Komut İstemi", row["answer"])
        self.assertIn("Fare/klavye kullanımı: 0", row["answer"])
        self.assertTrue(row["verification"]["satisfied"])

    def test_read_only_report_fails_cleanly_when_no_windows(self):
        op = self.make_op()
        op._visible_windows_snapshot = lambda limit=40: {
            "ok": False, "windows": [], "count": 0, "read_only": True,
            "reason": "No visible top-level windows found",
        }
        row = DesktopOperator._read_only_window_report(op, PROMPT)
        self.assertFalse(row["ok"])
        self.assertFalse(row["done"])
        self.assertFalse(row["verification"]["satisfied"])
        self.assertEqual(row["input_actions"], 0)

    def test_mission_verifier_accepts_exact_read_only_evidence_without_llm(self):
        op = self.make_op()
        completed = [{
            "action": {"action": "human_ui_goal", "goal": PROMPT},
            "result": json.dumps({
                "ok": True,
                "done": True,
                "verified": True,
                "mode": "v22_read_only_window_report",
                "windows": [{"title": "Turan AI V22"}],
                "answer": "Açık görünür pencereler: Turan AI V22",
            }, ensure_ascii=False),
        }]
        row = DesktopOperator.verify_mission_goal(op, PROMPT, Path(tempfile.gettempdir()), completed)
        self.assertTrue(row["satisfied"])
        self.assertEqual(row["mode"], "v22_exact_read_only_evidence")
        self.assertEqual(row["confidence"], 99)


    def test_regression_runner_isolates_each_test_file(self):
        root = Path(__file__).resolve().parents[1]
        reg = (root / "turan" / "regression.py").read_text(encoding="utf-8")
        self.assertIn("for test_file in test_files", reg)
        self.assertIn("[module]", reg)
        self.assertIn("shutil.rmtree(isolated_home", reg)
        self.assertNotIn('"main_suite"', reg)

    def test_pywinauto_is_packaged_as_windows_core_dependency(self):
        root = Path(__file__).resolve().parents[1]
        core = (root / "requirements-core.txt").read_text(encoding="utf-8").lower()
        optional = (root / "requirements-optional.txt").read_text(encoding="utf-8").lower()
        self.assertIn("pywinauto", core)
        self.assertIn("platform_system", core)
        self.assertNotIn("pywinauto", optional)


if __name__ == "__main__":
    unittest.main()

class _MissionState:
    def save_state(self, *args, **kwargs):
        out = Path(args[0] if args else kwargs.get("out_dir")) / "mission_state.json"
        out.write_text("{}", encoding="utf-8")
        return out


class _ReadOnlyDesktopOperator:
    def __init__(self):
        self.mission2 = _MissionState()

    @staticmethod
    def should_handle(prompt): return True
    @staticmethod
    def _is_read_only_goal(prompt): return True
    @staticmethod
    def requires_goal_verification(prompt): return True

    def _deterministic_plan(self, prompt):
        return [{"action":"human_ui_goal", "goal":prompt, "_id":"M01", "_success":"Açık pencereler listelendi", "_verify":True, "_read_only":True}]

    @staticmethod
    def validate_plan(plan): return plan
    def plan(self, prompt, preflight=None): return self._deterministic_plan(prompt)

    def execute(self, action, project_dir):
        name = action.get("action")
        if name == "environment_scan":
            return {"ok":True, "windows":[{"title":"Turan AI V22"}]}
        if name == "human_ui_goal":
            return {"ok":True, "done":True, "verified":True, "mode":"v22_read_only_window_report", "input_actions":0,
                    "windows":[{"title":"Turan AI V22"},{"title":"Komut İstemi"}],
                    "answer":"Açık görünür pencereler: Turan AI V22; Komut İstemi",
                    "verification":{"satisfied":True,"confidence":99,"reason":"UIA evidence","next_goal":""}}
        if name == "observe":
            return {"ok":True, "summary":"Turan AI V22 görünür"}
        return {"ok":True}

    @staticmethod
    def verify_milestone(action, result, out_dir):
        return dict(result.get("verification") or {"satisfied":False})

    @staticmethod
    def verify_mission_goal(goal, out_dir, completed=None):
        return {"satisfied":True,"confidence":99,"reason":"read-only UIA evidence","next_goal":"","mode":"v22_exact_read_only_evidence"}

    @staticmethod
    def verify_goal(goal, out_dir):
        return {"satisfied":True,"confidence":99,"reason":"read-only UIA evidence","next_goal":""}


class V22TaskEngineAcceptanceIntegration(unittest.TestCase):
    def test_read_only_windows_task_completes_with_answer_and_no_recovery(self):
        import time
        from turan.audit import AuditLog
        from turan.config import Settings
        from turan.llm import FakeLLM
        from turan.task_engine import TaskEngine

        home = Path(tempfile.mkdtemp(prefix="turan_v22_engine_"))
        settings = Settings(home)
        engine = TaskEngine(settings, FakeLLM([]), AuditLog(settings.paths.logs / "audit.jsonl"))
        engine.desktop_operator = _ReadOnlyDesktopOperator()
        tid = engine.create_task(PROMPT)
        self.assertTrue(engine.wait_task(tid, timeout=5), "Read-only worker did not fully return")
        row = engine.task(tid)
        self.assertEqual(row["status"], "completed", row)
        self.assertIn("Turan AI V22", row["result"])
        self.assertIn("Komut İstemi", row["result"])
        self.assertIn("FINAL RESULT", row["result"])
        self.assertIn("\n- Turan AI V22", row["result"])
        actions = [x["action"] for x in row["steps"]]
        self.assertIn("operator_final_result", actions)
        self.assertEqual(row["steps"][-1]["action"], "operator_final_result")
        self.assertNotIn("operator_milestone_recover 1/2", actions)
        self.assertNotIn("v20_failure_memory", actions)
