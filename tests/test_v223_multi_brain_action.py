from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from turan.config import Settings
from turan.desktop_operator import DesktopOperator
from turan.llm import LLMError, OllamaLLM
from turan.router import ModelRouter
from turan.multi_brain import compatibility_score, recommended_assignments


PROMPT = "Not Defteri'ni aç, `Turan AI final test başarılı` yaz, sonra ekrandaki yazıyı kontrol et. Yazı gerçekten görünüyorsa görevi completed olarak bitir; görünmüyorsa alternatif yöntem dene."

MODELS = [
    {"model":"qwen3:4b","size":2_500_000_000,"details":{"family":"qwen3","parameter_size":"4B"}},
    {"model":"qwen3:8b","size":5_200_000_000,"details":{"family":"qwen3","parameter_size":"8B"}},
    {"model":"qwen2.5-coder:7b","size":4_600_000_000,"details":{"family":"qwen2","parameter_size":"7B"}},
    {"model":"gemma3:4b","size":3_100_000_000,"details":{"family":"gemma3","parameter_size":"4B"}},
]

class FakeClient:
    def list(self): return {"models": MODELS}
    def chat(self, **kwargs): return {"message":{"content":"OK"}}

class SettingsSink:
    def __init__(self): self.values={}
    def set(self,k,v): self.values[k]=v

class NoLLM:
    def chat(self,*a,**k): raise AssertionError("deterministic app text path must not ask LLM")
    @staticmethod
    def parse_json(text): return {}

class BackendProbe:
    def __init__(self): self.events=[]
    def move_to(self,x,y,duration=.5): self.events.append(("move",x,y))
    def click(self,x=None,y=None,button="left"): self.events.append(("click",x,y,button))
    def hotkey(self,*keys): self.events.append(("hotkey",)+keys)
    def press(self,key): self.events.append(("press",key))
    def type_text(self,text): self.events.append(("type",text))

class V223MultiBrainActionTests(unittest.TestCase):
    def make_op(self):
        op=object.__new__(DesktopOperator)
        op.backend=BackendProbe(); op.llm=NoLLM(); op.prefer_uia=True
        op.mouse_duration=.1; op.hover_before_click=.01; op.max_actions=48
        op._get=lambda k,d=None:d
        return op

    def test_settings_enable_strict_five_role_router(self):
        with tempfile.TemporaryDirectory() as td:
            s=Settings(Path(td))
            self.assertEqual(s.get("version"),"TURAN-2.3-WINDOWS-INTELLIGENCE")
            self.assertTrue(s.get("performance.strict_role_routing"))
            self.assertEqual(s.get("models.fast"),"qwen3:4b")
            self.assertEqual(s.get("models.smart"),"qwen3:8b")
            self.assertEqual(s.get("models.code"),"qwen2.5-coder:7b")
            self.assertEqual(s.get("models.vision"),"gemma3:4b")
            self.assertEqual(s.get("models.reviewer"),"qwen3:4b")

    def test_router_keeps_windows_action_out_of_code_model(self):
        r=ModelRouter()
        self.assertEqual(r.classify(PROMPT),"fast")
        self.assertEqual(r.classify("Python kodumu debug et ve test yaz"),"code")
        self.assertEqual(r.classify("Bu mimariyi detaylı analiz et, kök nedenini bul"),"smart")

    def test_role_compatibility_separates_coder_from_ui(self):
        coder={"name":"qwen2.5-coder:7b","parameter_size":"7B","family":"qwen2"}
        general={"name":"qwen3:4b","parameter_size":"4B","family":"qwen3"}
        vision={"name":"gemma3:4b","parameter_size":"4B","family":"gemma3"}
        self.assertGreater(compatibility_score("code",coder),compatibility_score("fast",coder))
        self.assertGreaterEqual(compatibility_score("fast",general),70)
        self.assertGreaterEqual(compatibility_score("vision",vision),80)

    def test_recommended_assignments_match_specialists(self):
        installed=[]
        for m in MODELS:
            d=m["details"]
            installed.append({"name":m["model"],"size":m["size"],"family":d.get("family",""),"parameter_size":d.get("parameter_size","")})
        out=recommended_assignments(installed,{})
        self.assertEqual(out["fast"],"qwen3:4b")
        self.assertEqual(out["smart"],"qwen3:8b")
        self.assertEqual(out["code"],"qwen2.5-coder:7b")
        self.assertEqual(out["vision"],"gemma3:4b")
        self.assertIn(out["reviewer"],{"qwen3:4b","qwen3:8b"})

    def test_strict_role_lock_rejects_coder_as_ui_brain(self):
        sink=SettingsSink()
        llm=OllamaLLM(
            {"fast":"qwen3:4b","smart":"qwen3:8b","code":"qwen2.5-coder:7b","vision":"gemma3:4b","reviewer":"qwen3:4b"},
            {"strict_role_routing":True,"auto_brain_switch":True},settings=sink,client=FakeClient())
        with self.assertRaises(LLMError):
            llm.switch_route_model("fast","qwen2.5-coder:7b",persist=False)
        self.assertEqual(llm.switch_route_model("code","qwen2.5-coder:7b",persist=False),"qwen2.5-coder:7b")

    def test_exact_notepad_prompt_is_three_step_deterministic_plan(self):
        op=self.make_op()
        with patch.object(op,"_llm_plan",side_effect=AssertionError("LLM planner must not run")):
            plan=DesktopOperator.plan(op,PROMPT,preflight={})
        self.assertEqual([x["action"] for x in plan],["open_app","type_in_app","verify_app_text"])
        self.assertEqual(plan[1]["text"],"Turan AI final test başarılı")
        self.assertTrue(plan[1]["fresh_document"])
        self.assertTrue(all(x.get("_verify") for x in plan))
        self.assertFalse(any(x["action"] in {"web_search","web_research","human_ui_goal"} for x in plan))

    def test_new_app_text_actions_are_sanitized_and_dispatched(self):
        op=self.make_op()
        rows=DesktopOperator.validate_plan(op,[
            {"action":"type_in_app","app":"Not Defteri","text":"abc","fresh_document":True},
            {"action":"verify_app_text","app":"Not Defteri","contains":"abc"},
            {"action":"","app":"Not Defteri"},
        ])
        self.assertEqual([x["action"] for x in rows],["type_in_app","verify_app_text"])
        with patch.object(op,"_type_in_app",return_value={"ok":True,"verified":True}) as typed:
            out=DesktopOperator.execute(op,rows[0],Path(tempfile.gettempdir()))
        self.assertTrue(out["verified"]); typed.assert_called_once()
        with patch.object(op,"_verify_app_text",return_value={"ok":True,"verified":True}) as checked:
            out=DesktopOperator.execute(op,rows[1],Path(tempfile.gettempdir()))
        self.assertTrue(out["verified"]); checked.assert_called_once()

    def test_milestone_accepts_exact_app_text_evidence(self):
        op=self.make_op()
        row=DesktopOperator.verify_milestone(op,{"action":"verify_app_text","app":"Not Defteri","contains":"abc","_success":"abc görünür"},{"ok":True,"verified":True,"app":"Not Defteri"},Path(tempfile.gettempdir()))
        self.assertTrue(row["satisfied"])
        self.assertEqual(row["mode"],"v22_3_app_text_gate")

    def test_mission_accepts_exact_app_text_without_llm_or_web(self):
        op=self.make_op()
        completed=[{"action":{"action":"verify_app_text","app":"Not Defteri","contains":"Turan AI final test başarılı"},"result":json.dumps({"ok":True,"verified":True,"app":"Not Defteri"},ensure_ascii=False)}]
        row=DesktopOperator.verify_mission_goal(op,PROMPT,Path(tempfile.gettempdir()),completed)
        self.assertTrue(row["satisfied"])
        self.assertEqual(row["mode"],"v22_3_exact_app_text_evidence")
        self.assertEqual(row["confidence"],100)

    def test_robotic_panel_explains_what_each_brain_does_and_does_not_do(self):
        html=(Path(__file__).resolve().parents[1]/"assets"/"control_room_v4.html").read_text(encoding="utf-8")
        for token in ("LIVE NEURAL COMMAND FABRIC","5 UZMAN BEYİN","YAPAR","YAPMAZ","ROLE LOCK ACTIVE","UI BRAIN","SMART BRAIN","CODE BRAIN","VISION BRAIN","REVIEWER BRAIN"):
            # Role names are returned dynamically by the API/JS, so accept them
            # in either the panel asset or the role profile module.
            profile=(Path(__file__).resolve().parents[1]/"turan"/"multi_brain.py").read_text(encoding="utf-8")
            self.assertTrue(token in html or token in profile,token)
        self.assertIn("/api/brain/assign",html)
        self.assertIn("assignRecommendedRoles",html)


if __name__ == "__main__":
    unittest.main()

class _V223MissionState:
    def save_state(self, *args, **kwargs):
        out = Path(args[0] if args else kwargs.get("out_dir")) / "mission_state.json"
        out.write_text("{}", encoding="utf-8")
        return out


class _V223ActionDesktopOperator:
    def __init__(self, fail_type=False):
        self.mission2 = _V223MissionState()
        self.fail_type = fail_type
        self.calls = []
        self.research_calls = 0

    @staticmethod
    def should_handle(prompt): return True
    @staticmethod
    def _is_read_only_goal(prompt): return False
    @staticmethod
    def requires_goal_verification(prompt): return True

    def _deterministic_plan(self, prompt):
        return [
            {"action":"open_app", "name":"Not Defteri", "_id":"A01", "_success":"Not Defteri görünür", "_verify":True},
            {"action":"type_in_app", "app":"Not Defteri", "text":"Turan AI final test başarılı", "fresh_document":True, "_id":"A02", "_success":"Metin görünür", "_verify":True},
            {"action":"verify_app_text", "app":"Not Defteri", "contains":"Turan AI final test başarılı", "_id":"A03", "_success":"Metin doğrulandı", "_verify":True},
        ]

    @staticmethod
    def validate_plan(plan):
        return [dict(x) for x in plan if str(x.get("action") or "") in {"open_app","type_in_app","verify_app_text"}]

    def plan(self, prompt, preflight=None): return self._deterministic_plan(prompt)

    def execute(self, action, project_dir):
        name = str(action.get("action") or "")
        self.calls.append(name)
        if name == "environment_scan": return {"ok":True,"windows":[]}
        if name == "open_app": return {"ok":True,"verified":True,"app":"Not Defteri","window":{"title":"Not Defteri","process":"notepad.exe"}}
        if name == "type_in_app":
            if self.fail_type:
                return {"ok":False,"verified":False,"error":"simulated type failure"}
            return {"ok":True,"verified":True,"app":"Not Defteri","text":"Turan AI final test başarılı","input_actions":2}
        if name == "verify_app_text": return {"ok":True,"verified":True,"app":"Not Defteri","contains":"Turan AI final test başarılı"}
        if name == "observe": return {"ok":True,"summary":"Not Defteri görünür; metin mevcut"}
        raise AssertionError(f"unexpected action: {name}")

    @staticmethod
    def verify_milestone(action, result, out_dir):
        ok = bool(result.get("ok")) and bool(result.get("verified", True))
        return {"satisfied":ok,"confidence":99 if ok else 0,"reason":"deterministic UI evidence" if ok else "missing evidence","next_goal":"" if ok else str(action.get("_success") or "")}

    @staticmethod
    def verify_mission_goal(goal, out_dir, completed=None):
        return {"satisfied":True,"confidence":100,"reason":"exact Notepad text evidence","next_goal":"","mode":"v22_3_exact_app_text_evidence"}

    @staticmethod
    def verify_goal(goal, out_dir):
        return {"satisfied":True,"confidence":100,"reason":"exact Notepad text evidence","next_goal":""}

    def _research_ui_goal(self, *args, **kwargs):
        self.research_calls += 1
        raise AssertionError("V22.3 local Notepad task must never escape to web research")

    def _active_window_controls(self, *args, **kwargs):
        return {"window":{"title":"Not Defteri"},"controls":[]}


class V223TaskEngineIntegrationTests(unittest.TestCase):
    def _engine(self, operator):
        from turan.audit import AuditLog
        from turan.llm import FakeLLM
        from turan.task_engine import TaskEngine
        home = Path(tempfile.mkdtemp(prefix="turan_v223_engine_"))
        settings = Settings(home)
        engine = TaskEngine(settings, FakeLLM([]), AuditLog(settings.paths.logs / "audit.jsonl"))
        engine.desktop_operator = operator
        return engine

    def test_notepad_action_pipeline_completes_without_web_or_code_drift(self):
        op = _V223ActionDesktopOperator()
        engine = self._engine(op)
        tid = engine.create_task(PROMPT)
        self.assertTrue(engine.wait_task(tid, timeout=7), "V22.3 action worker did not return")
        row = engine.task(tid)
        self.assertEqual(row["status"], "completed", row)
        self.assertEqual(op.research_calls, 0)
        self.assertIn("open_app", op.calls)
        self.assertIn("type_in_app", op.calls)
        self.assertIn("verify_app_text", op.calls)
        actions = [x["action"] for x in row["steps"]]
        self.assertNotIn("operator_local_to_web_fallback", actions)
        self.assertFalse(any("research" in str(x).lower() for x in actions), actions)
        self.assertIn("operator_final_result", actions)
        self.assertIn("Windows Intelligence", row["result"])

    def test_notepad_local_failure_is_bounded_and_never_researched(self):
        op = _V223ActionDesktopOperator(fail_type=True)
        engine = self._engine(op)
        tid = engine.create_task(PROMPT)
        self.assertTrue(engine.wait_task(tid, timeout=7), "V22.3 failed action worker did not return")
        row = engine.task(tid)
        self.assertEqual(row["status"], "error", row)
        self.assertEqual(op.research_calls, 0)
        actions = [x["action"] for x in row["steps"]]
        self.assertNotIn("operator_local_to_web_fallback", actions)
        self.assertFalse(any("research" in str(x).lower() for x in actions), actions)
        # Initial type attempt + two closed local retries, then hard stop.
        self.assertEqual(op.calls.count("type_in_app"), 3, op.calls)
        self.assertIn("LOCAL_DETERMINISTIC_ACTION_FAILED", str(row.get("error") or ""))
