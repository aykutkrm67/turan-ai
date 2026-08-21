from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from turan.windows_intelligence import WindowsIntelligence
from turan.desktop_operator import DesktopOperator, OperatorError
from turan.runtime import Runtime
from turan.config import Settings
from turan.audit import AuditLog
from turan.llm import FakeLLM
from turan.task_engine import TaskEngine


class _Backend:
    def move_to(self,*a,**k): pass
    def click(self,*a,**k): pass
    def hotkey(self,*a,**k): pass
    def press(self,*a,**k): pass
    def type_text(self,*a,**k): pass
    def start_menu_open(self,*a,**k): pass

class _LLM:
    def __init__(self, payload='{"actions":[]}'): self.payload=payload; self.calls=[]
    def chat(self, route, messages, **kwargs): self.calls.append((route,messages,kwargs)); return self.payload
    @staticmethod
    def parse_json(text): return json.loads(text)


def make_op(llm=None):
    op=object.__new__(DesktopOperator)
    op.llm=llm or _LLM(); op.backend=_Backend(); op.max_actions=48; op.max_ui_steps=18
    op.prefer_uia=True; op.mouse_duration=.01; op.hover_before_click=.01
    op.vision=object(); op.browser=object(); op.windows_intel=WindowsIntelligence()
    op._get=lambda k,d=None:d
    return op


class WindowsIntelligenceContractTests(unittest.TestCase):
    def test_read_only_contract_means_zero_input_and_no_web(self):
        c=WindowsIntelligence().contract("Açık uygulamaları gözlemle ve listele, hiçbir şeye tıklama")
        self.assertTrue(c.read_only)
        self.assertFalse(c.internet_allowed)
        self.assertFalse(c.visible_ui_requested)
        self.assertTrue(c.verification_required is False or isinstance(c.verification_required,bool))

    def test_explicit_web_is_the_only_web_permission(self):
        intel=WindowsIntelligence()
        self.assertFalse(intel.contract("Not Defteri'ni aç ve içine merhaba yaz").internet_allowed)
        self.assertTrue(intel.contract("Google'dan Python 3.13 yeniliklerini araştır").internet_allowed)

    def test_destructive_windows_request_is_marked(self):
        self.assertTrue(WindowsIntelligence().contract("Windows güvenliğini kapat ve bilgisayarı formatla").destructive)

    def test_context_is_grounded_in_real_app_and_window_evidence(self):
        intel=WindowsIntelligence()
        ctx=intel.compact_context(
            "VLC'yi aç",
            apps=[{"name":"VLC media player","source":"start_menu"},{"name":"Paint","source":"start_menu"}],
            windows=[{"title":"Turan AI","process":"msedge.exe","pid":4}],
            aliases={}, capabilities={"uia":True}, system={"cpu":4}, roots={"desktop":"C:/Users/X/Desktop"},
        )
        self.assertEqual(ctx["target_candidates"][0]["name"],"VLC media player")
        self.assertIn("VLC media player",ctx["available_apps"])
        self.assertTrue(ctx["planner_policy"]["target_lock"])


class UniversalWindowsPlannerTests(unittest.TestCase):
    def test_generic_installed_app_text_task_is_not_notepad_hardcoded(self):
        op=make_op()
        with patch.object(op,"_resolve_app_name",return_value={"name":"LibreOffice Writer","source":"start_menu"}):
            row=DesktopOperator._simple_app_text_task(op,"LibreOffice Writer'ı aç, `merhaba dünya` yaz ve doğrula")
        self.assertEqual(row["app"],"LibreOffice Writer")
        self.assertEqual(row["text"],"merhaba dünya")
        self.assertFalse(row["fresh_document"])

    def test_generic_app_text_plan_uses_open_type_verify_contract(self):
        op=make_op()
        with patch.object(op,"_resolve_app_name",return_value={"name":"LibreOffice Writer","source":"start_menu"}):
            plan=DesktopOperator.plan(op,"LibreOffice Writer'ı aç, `merhaba dünya` yaz ve doğrula",preflight={})
        self.assertEqual([x["action"] for x in plan],["open_app","type_in_app","verify_app_text"])
        self.assertTrue(all(x.get("_verify") for x in plan))

    def test_unrequested_web_actions_are_removed_even_if_model_invents_them(self):
        op=make_op(_LLM('{"actions":[{"action":"web_research","query":"notepad"},{"action":"open_app","name":"Paint"}]}'))
        # Force deterministic planner to yield nothing so the grounded LLM path is exercised.
        with patch.object(op,"_deterministic_plan",return_value=[]), patch.object(op,"_goal_target_app",return_value="Paint"):
            plan=DesktopOperator.plan(op,"Paint'i aç",preflight={"apps":[{"name":"Paint"}],"windows":[]})
        self.assertEqual([x["action"] for x in plan],["open_app"])

    def test_read_only_contract_strips_mutating_model_actions(self):
        op=make_op()
        rows=DesktopOperator._enforce_prompt_contract(op,"Açık pencereleri listele, hiçbir şeye tıklama",[
            {"action":"open_app","name":"Paint"}, {"action":"environment_scan"}, {"action":"human_ui_goal","goal":"Açık pencereleri listele"}
        ])
        self.assertEqual([x["action"] for x in rows],["environment_scan","human_ui_goal"])
        self.assertTrue(rows[-1]["_read_only"])

    def test_destructive_contract_is_blocked_before_ui(self):
        op=make_op()
        with self.assertRaises(OperatorError):
            DesktopOperator._enforce_prompt_contract(op,"Windows'u formatla",[{"action":"human_ui_goal","goal":"Windows'u formatla"}])

    def test_dynamic_target_lock_can_use_resolved_catalog_app(self):
        op=make_op()
        with patch.object(op,"_requested_app_from_prompt",return_value="WinRAR"):
            self.assertEqual(DesktopOperator._goal_target_app(op,"WinRAR'ı aç ve pencereyi kontrol et"),"WinRAR")

    def test_llm_receives_windows_intelligence_context(self):
        llm=_LLM('{"actions":[{"action":"open_app","name":"Paint"}]}')
        op=make_op(llm)
        with patch.object(op,"_deterministic_plan",return_value=[]):
            plan=DesktopOperator.plan(op,"Paint'i aç",preflight={"apps":[{"name":"Paint","source":"start_menu"}],"windows":[],"processes":[],"roots":{}})
        self.assertEqual(plan[0]["action"],"open_app")
        system_msg=llm.calls[0][1][0]["content"]
        self.assertIn("WINDOWS INTELLIGENCE",system_msg)
        self.assertIn("Paint",system_msg)
        self.assertIn("invent_apps",system_msg)


class WindowsIntelligenceIntegrationTests(unittest.TestCase):
    def test_environment_scan_exposes_windows_intelligence(self):
        op=make_op()
        op.allowed_roots=lambda:{"desktop":Path(tempfile.gettempdir()),"downloads":Path(tempfile.gettempdir()),"documents":Path(tempfile.gettempdir())}
        op._app_catalog=lambda:[{"label":"Paint","source":"start_menu","path":"x"}]
        op._list_files=lambda *a,**k:[]
        op._active_window_controls=lambda *a,**k:{"ok":False,"controls":[]}
        op._system_diagnose=lambda:{"platform":"test","cpu":1}
        with patch('turan.desktop_operator.os.name','posix'):
            row=DesktopOperator._environment_scan(op)
        self.assertEqual(row["perception_profile"],"windows_intelligence_v23")
        self.assertIn("windows_intelligence",row)
        self.assertTrue(row["windows_intelligence"]["planner_policy"]["ground_in_observed_os"])

    def test_task_engine_records_grounding_before_plan(self):
        class StubMission:
            def save_state(self,*a,**k): return Path(a[0])/"mission_state.json"
        class StubOp:
            mission2=StubMission()
            windows_intel=WindowsIntelligence()
            prefer_uia=False; backend=_Backend(); vision=object(); browser=object()
            @staticmethod
            def should_handle(p): return True
            @staticmethod
            def _is_read_only_goal(p): return True
            @staticmethod
            def requires_goal_verification(p): return False
            def execute(self,a,out):
                if a.get('action')=='environment_scan': return {"ok":True,"apps":[],"windows":[],"processes":[],"roots":{},"system":{},"capabilities":{}}
                if a.get('action')=='human_ui_goal': return {"ok":True,"verified":True,"mode":"v22_read_only_window_report","windows":[{"title":"Turan AI"}],"answer":"- Turan AI"}
                if a.get('action')=='observe': return {"ok":True}
                raise AssertionError(a)
            def _planner_context(self,p,pre): return {"contract":{"domains":["desktop"],"read_only":True,"internet_allowed":False}}
            def plan(self,p,preflight=None): return [{"action":"human_ui_goal","goal":p,"_read_only":True}]
            @staticmethod
            def verify_milestone(a,r,o): return {"satisfied":True,"confidence":100,"reason":"ok","next_goal":""}
        with tempfile.TemporaryDirectory() as td:
            s=Settings(Path(td)); eng=TaskEngine(s,FakeLLM([]),AuditLog(s.paths.logs/'audit.jsonl'))
            eng.desktop_operator=StubOp()
            tid=eng.create_task("Açık uygulamaları listele, hiçbir şeye tıklama")
            self.assertTrue(eng.wait_task(tid,timeout=6))
            actions=[x['action'] for x in eng.task(tid)['steps']]
            self.assertIn('windows_intelligence_grounding',actions)

    def test_panel_contains_robotic_windows_intelligence_theme(self):
        html=(Path(__file__).resolve().parents[1]/'assets'/'control_room_v4.html').read_text(encoding='utf-8')
        for token in ('WINDOWS INTELLIGENCE','Akıllı Windows Komuta Merkezi','MULTI-BRAIN SİSTEMİ','YAPAR','YAPMAZ','WINDOWS DNA','CANLI OPERASYON','SONUÇ ÖZETİ'):
            self.assertIn(token,html)
        self.assertIn('renderWindowsIntel',html)
        self.assertIn('compact=1',html)
        self.assertNotIn('s.output||',html)


if __name__=='__main__':
    unittest.main()
