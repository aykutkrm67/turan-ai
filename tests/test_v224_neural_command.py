from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from turan.desktop_operator import DesktopOperator
from turan.mission_engine import MissionEngine
from turan.db import Database
from turan.task_engine import TaskEngine

FILE_PROMPT = "Masaüstünde TuranFinalTest adlı klasör oluştur, içine test.txt oluştur, içine V22.3 final doğrulama yaz ve dosyanın gerçekten oluştuğunu kontrol et."


class _NoLLM:
    def chat(self, *a, **k):
        raise AssertionError("deterministic text-file mission must not use the LLM planner")
    @staticmethod
    def parse_json(text): return {}


class _Backend:
    def move_to(self,*a,**k): pass
    def click(self,*a,**k): pass
    def hotkey(self,*a,**k): pass
    def press(self,*a,**k): pass
    def type_text(self,*a,**k): pass


class V224NeuralCommandTests(unittest.TestCase):
    def make_op(self):
        op = object.__new__(DesktopOperator)
        op.llm = _NoLLM(); op.backend = _Backend(); op.max_actions = 48
        op.prefer_uia = True; op.mouse_duration = .01; op.hover_before_click = .01
        op._get = lambda k, d=None: d
        return op

    def test_exact_reported_file_prompt_has_closed_visible_text_file_plan(self):
        plan = MissionEngine.visible_text_file_plan(FILE_PROMPT)
        self.assertEqual([x["action"] for x in plan], ["visible_create_folder", "visible_notepad_write_file", "verify_text_file"])
        self.assertEqual(plan[0]["name"], "TuranFinalTest")
        self.assertEqual(plan[1]["file"], "test.txt")
        self.assertEqual(plan[1]["content"], "V22.3 final doğrulama")
        self.assertEqual(plan[2]["contains"], "V22.3 final doğrulama")

    def test_exact_reported_file_prompt_never_falls_into_browser_human_ui(self):
        op = self.make_op()
        with patch.object(op, "_llm_plan", side_effect=AssertionError("LLM must not plan this mission")):
            plan = DesktopOperator.plan(op, FILE_PROMPT, preflight={})
        names = [x["action"] for x in plan]
        self.assertEqual(names, ["visible_create_folder", "visible_notepad_write_file", "verify_text_file"])
        self.assertFalse(any(x in names for x in ("human_ui_goal", "ui_goal", "web_search", "web_research", "deep_research")))

    def test_local_target_lock_detects_app_and_blocks_unrequested_web_research(self):
        op = self.make_op()
        self.assertEqual(DesktopOperator._goal_target_app(op, "Not Defteri'nde metni seç"), "Not Defteri")
        self.assertFalse(DesktopOperator._goal_allows_research(op, "Not Defteri'nde metni seç"))
        self.assertTrue(DesktopOperator._goal_allows_research(op, "Google Chrome ile internetten resmi dokümanı araştır"))

    def test_notepad_file_action_is_whitelisted_sanitized_and_dispatched(self):
        op = self.make_op()
        rows = DesktopOperator.validate_plan(op, [{"action":"visible_notepad_write_file","root":"desktop","folder":"X","file":"a.txt","content":"hello"}])
        self.assertEqual(len(rows), 1)
        with patch.object(op, "_visible_notepad_write_file", return_value={"ok":True,"verified":True,"path":"x"}) as fn:
            out = DesktopOperator.execute(op, rows[0], Path(tempfile.gettempdir()))
        self.assertTrue(out["verified"]); fn.assert_called_once()

    def test_task_compact_never_returns_step_output_blob(self):
        with tempfile.TemporaryDirectory() as td:
            db = Database(Path(td)/"turan.db")
            tid = db.execute(
                "INSERT INTO tasks(prompt,status,phase,route,model,result,error,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                ("demo","running","desktop_operator","fast","qwen3:4b","result",None,"",""),
            )
            db.execute(
                "INSERT INTO steps(task_id,step_no,action,detail,status,output,created_at) VALUES(?,?,?,?,?,?,?)",
                (tid,1,"operator_plan","safe detail","completed","X"*250000,""),
            )
            obj = object.__new__(TaskEngine); obj.db = db
            row = obj.task_compact(tid)
            self.assertEqual(row["id"], tid)
            self.assertNotIn("output", row["steps"][0])
            self.assertEqual(row["steps"][0]["detail"], "safe detail")

    def test_neural_panel_uses_compact_task_api_and_hides_raw_json_from_live_feed(self):
        html = (Path(__file__).resolve().parents[1]/"assets"/"control_room_v4.html").read_text(encoding="utf-8")
        for token in ("Akıllı Windows Komuta Merkezi", "MULTI-BRAIN SİSTEMİ", "CANLI OPERASYON", "SONUÇ ÖZETİ", "Ham JSON ve teknik debug yalnız burada tutulur", "WINDOWS INTELLIGENCE"):
            self.assertIn(token, html)
        self.assertIn("compact=1", html)
        self.assertIn("safeDetail", html)
        self.assertNotIn("s.output||", html)


if __name__ == "__main__":
    unittest.main()
