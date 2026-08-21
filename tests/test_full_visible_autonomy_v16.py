from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from turan.autonomy_core import AutonomyResolver
from turan.desktop_operator import DesktopOperator, OperatorError


class FakeBackend:
    def __init__(self):
        self.moves=[]; self.clicks=[]; self.typed=[]
    def move_to(self,x,y,duration=0): self.moves.append((x,y,duration))
    def click(self,x=None,y=None,button='left'): self.clicks.append((x,y,button))
    def double_click(self,x=None,y=None,button='left'): self.clicks.append((x,y,'double'))
    def type_text(self,text): self.typed.append(text)
    def hotkey(self,*keys): pass
    def press(self,key): pass
    def size(self): return (1920,1080)


class NoLLM:
    def chat(self,*a,**k):
        raise AssertionError('LLM should not be needed for deterministic state test')
    @staticmethod
    def parse_json(text): return {}


class DummyVision:
    def screenshot(self,path): Path(path).write_bytes(b'fake')


class V16ResolverTests(unittest.TestCase):
    def test_missing_control_id_resolves_by_text_target(self):
        controls=[
            {'id':0,'name':'Başka seçenek','type':'Button','state':{'enabled':True}},
            {'id':1,'name':'Mikrofon erişimi','type':'Button','state':{'enabled':True,'toggle_state':0}},
        ]
        row=AutonomyResolver.resolve_control('Mikrofon erişimini aç', controls, {'action':'click','target':'Mikrofon erişimi'})
        self.assertIsNotNone(row)
        self.assertEqual(row['id'],1)

    def test_microphone_open_desired_state_parsed(self):
        self.assertTrue(AutonomyResolver.desired_state('bilgisayar ayarlarına gir mikrofonu tekrar aç'))
        self.assertFalse(AutonomyResolver.desired_state("Bluetooth'u kapat"))

    def test_direct_toggle_candidate_prefers_matching_control(self):
        controls=[
            {'id':0,'name':'Kamera erişimi','type':'Button','state':{'enabled':True,'toggle_state':0}},
            {'id':1,'name':'Mikrofon erişimi','type':'Button','state':{'enabled':True,'toggle_state':0}},
        ]
        row=AutonomyResolver.direct_toggle_candidate('Mikrofon erişimini aç', controls)
        self.assertEqual(row['id'],1)
        self.assertFalse(row['already_satisfied'])

    def test_deterministic_goal_evidence_accepts_open_toggle(self):
        controls=[{'id':0,'name':'Mikrofon erişimi','type':'Button','state':{'enabled':True,'toggle_state':1}}]
        ev=AutonomyResolver.deterministic_goal_evidence('Mikrofon erişimini aç', controls)
        self.assertTrue(ev['satisfied'])
        self.assertEqual(ev['mode'],'deterministic_toggle_gate')

    def test_human_loop_clicks_toggle_and_verifies_without_llm(self):
        td=tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup)
        op=object.__new__(DesktopOperator)
        op.backend=FakeBackend(); op.mouse_duration=0; op.hover_before_click=0
        op.llm=NoLLM(); op.vision=DummyVision(); op.prefer_uia=True
        op._get=lambda key,default=None: {'features.human_operator.max_steps':4,'features.human_operator.verify_wait':0}.get(key,default)
        state={'on':False}
        def controls(limit=120):
            return {'ok':True,'window':{'title':'Mikrofon - Ayarlar'},'controls':[
                {'id':0,'name':'Mikrofon erişimi','type':'Button','x':500,'y':300,'left':450,'top':280,'right':550,'bottom':320,'state':{'enabled':True,'toggle_state':1 if state['on'] else 0}}
            ]}
        op._active_window_controls=controls
        old_click=op.backend.click
        def click(*args,**kwargs):
            old_click(*args,**kwargs); state['on']=True
        op.backend.click=click
        row=DesktopOperator._human_ui_goal(op,'Mikrofon erişimini aç',Path(td.name))
        self.assertTrue(row['ok'])
        self.assertTrue(state['on'])
        self.assertTrue(op.backend.clicks)

    def test_pure_web_builder_prompt_stays_out_of_desktop_operator(self):
        prompt='Profesyonel Türkçe görev takip web uygulaması oluştur. localStorage ve responsive tasarım olsun.'
        self.assertFalse(DesktopOperator.should_handle(prompt))

    def test_natural_pc_imperative_routes_to_visible_operator(self):
        self.assertTrue(DesktopOperator.should_handle('şuraya gir bu seçeneği bul ve aç sonra kaydet'))

    def test_risky_security_disable_still_rejected(self):
        op=object.__new__(DesktopOperator)
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(OperatorError):
                DesktopOperator._human_ui_goal(op,'Windows güvenliğini kapat',Path(td))


if __name__=='__main__':
    unittest.main()
