from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path

from turan.config import Settings
from turan.v20_core import (
    EvidenceReviewer,
    FailureMemory,
    SkillRegistry,
    SourceMemory,
    TaskGraph,
    TuranV20Core,
    VersionManager,
    VisualMemory,
)


class DummyAudit:
    def __init__(self): self.rows=[]
    def write(self,event,**kwargs): self.rows.append((event,kwargs))


class V20VerifiedAutonomyTests(unittest.TestCase):
    def setUp(self):
        self.home=Path(tempfile.mkdtemp(prefix='turan_v20_'))

    def test_task_graph_persists_and_evidence_reviewer_blocks_fake_completed(self):
        plan=[
            {'action':'open_app','name':'Demo','_id':'M01','_success':'Demo açık'},
            {'action':'human_ui_goal','goal':'Ayarı aç','_id':'M02','_success':'Ayar görünür'},
        ]
        g=TaskGraph(self.home/'graph.json','demo hedef',plan)
        g.mark_running_id('M01'); g.mark_success_id('M01',{'verified':True})
        review=EvidenceReviewer.review(graph=g,objective_verified=False,final_observation=True,completed_actions=1)
        self.assertEqual(review['decision'],'revise')
        self.assertFalse(g.summary()['all_completed'])
        g.finalize_verified({'verified':True,'type':'global'})
        review=EvidenceReviewer.review(graph=g,objective_verified=True,final_observation=True,completed_actions=2)
        self.assertEqual(review['decision'],'approve',review)
        self.assertTrue(json.loads((self.home/'graph.json').read_text(encoding='utf-8'))['all_completed'])

    def test_failure_memory_recalls_similar_failures(self):
        fm=FailureMemory(self.home/'memory'/'failures.jsonl')
        fm.remember('open_app','VLC programını aç','uygulama bulunamadı','software_prepare')
        rows=fm.recall('open_app','VLC programını aç',limit=3)
        self.assertTrue(rows)
        self.assertIn('software_prepare',rows[0]['alternative'])

    def test_declarative_skill_learns_only_after_repeated_success(self):
        reg=SkillRegistry(self.home/'skills'/'registry.json',promote_after=3)
        action={'action':'open_app','name':'Notepad'}
        self.assertIsNone(reg.record_success(action,'Notepad açık'))
        self.assertIsNone(reg.record_success(action,'Notepad açık'))
        skill=reg.record_success(action,'Notepad açık')
        self.assertIsNotNone(skill)
        self.assertFalse(skill['executable_code'])
        self.assertTrue(skill['safe'])
        self.assertEqual(reg.suggest(action)['kind'],'declarative_ui_skill')

    def test_visual_and_source_memory_are_persistent(self):
        vm=VisualMemory(self.home/'memory'/'visual.jsonl')
        vm.remember(action='open_app',goal='Chrome aç',observation={'window':{'title':'Chrome'},'summary':'Tarayıcı açık'})
        self.assertTrue(vm.recall('Chrome tarayıcı'))
        sm=SourceMemory(self.home/'memory'/'sources.jsonl')
        count=sm.remember_many('python docs',[{'title':'Python','url':'https://docs.python.org','ok':True}])
        self.assertEqual(count,1); self.assertEqual(sm.stats()['total'],1)

    def test_v20_status_exposes_guardian_resource_memory_skill_and_versioning(self):
        settings=Settings(self.home)
        core=TuranV20Core(self.home,audit=DummyAudit(),settings=settings)
        core.guardian.heartbeat(7,'unit-test')
        st=core.status()
        self.assertEqual(st['version'],'V20')
        self.assertEqual(st['guardian']['active'],1)
        self.assertIn('skills',st)
        self.assertIn('resources',st)
        self.assertIn(st['versioning']['mode'],{'git','snapshot'})
        core.guardian.finish(7)

    def test_version_manager_never_requires_git(self):
        st=VersionManager(self.home).status()
        self.assertIn('mode',st)
        self.assertIn(st['mode'],{'git','snapshot'})


if __name__=='__main__':
    unittest.main()

class _MissionState:
    def save_state(self,*args,**kwargs):
        out=Path(args[0] if args else kwargs.get('out_dir'))/'mission_state.json'
        out.write_text('{}',encoding='utf-8'); return out

class _FakeDesktopOperator:
    def __init__(self): self.mission2=_MissionState()
    def should_handle(self,prompt): return True
    def _deterministic_plan(self,prompt): return [{'action':'open_app','name':'Demo','_id':'M01','_success':'Demo açık','_verify':False}]
    def validate_plan(self,plan): return plan
    def plan(self,prompt,preflight=None): return self._deterministic_plan(prompt)
    def requires_goal_verification(self,prompt): return False
    def execute(self,action,project_dir):
        if action.get('action')=='environment_scan': return {'ok':True,'apps':[]}
        if action.get('action')=='open_app': return {'ok':True,'verified':True,'window':{'title':'Demo'}}
        if action.get('action')=='observe': return {'ok':True,'window':{'title':'Demo'},'summary':'Demo açık'}
        return {'ok':True}

class V20TaskEngineIntegration(unittest.TestCase):
    def test_desktop_task_completed_only_after_v20_reviewer_pass(self):
        from turan.audit import AuditLog
        from turan.llm import FakeLLM
        from turan.task_engine import TaskEngine
        home=Path(tempfile.mkdtemp(prefix='turan_v20_engine_'))
        settings=Settings(home)
        engine=TaskEngine(settings,FakeLLM([]),AuditLog(settings.paths.logs/'audit.jsonl'))
        engine.desktop_operator=_FakeDesktopOperator()
        tid=engine.create_task('Demo programını aç')
        deadline=time.time()+5
        row=None
        while time.time()<deadline:
            row=engine.task(tid)
            if row and row['status'] in {'completed','error','cancelled'}: break
            time.sleep(.03)
        self.assertEqual(row['status'],'completed',row)
        actions=[x['action'] for x in row['steps']]
        self.assertIn('v20_evidence_reviewer',actions)
        self.assertIn('Task Graph',row['result'])
        graph=home/'workspace'/f'desktop_operator_{tid}'/'task_graph_v20.json'
        self.assertTrue(graph.exists())
        self.assertTrue(json.loads(graph.read_text(encoding='utf-8'))['all_completed'])
