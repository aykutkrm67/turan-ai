from __future__ import annotations
import tempfile,time,unittest
from pathlib import Path
from turan.audit import AuditLog
from turan.config import Settings
from turan.llm import FakeLLM
from turan.task_engine import TaskEngine

class FakeLab:
    def __init__(self,report): self.report=report
    def improve_from_instruction(self,*args,**kwargs): return self.report

class SelfImproveTaskEngineV19Tests(unittest.TestCase):
    def _engine(self,report):
        home=Path(tempfile.mkdtemp(prefix='turan_si_engine_'))
        settings=Settings(home)
        engine=TaskEngine(settings,FakeLLM([]),AuditLog(settings.paths.logs/'audit.jsonl'))
        engine.self_lab=FakeLab(report)
        return engine
    def _wait(self,engine,tid):
        end=time.time()+5
        while time.time()<end:
            row=engine.task(tid)
            if row and row['status'] in {'completed','error','cancelled'}: return row
            time.sleep(.03)
        return engine.task(tid)
    def test_completed_only_after_live_pass(self):
        report={'ok':True,'promoted':True,'target':'turan/research_agent.py','research':{'ok':True,'query':'q','sources':[{'url':'https://docs.python.org','ok':True}]},'attempts':[{'attempt':1,'meta':{'relative_file':'turan/research_agent.py'},'tests':{'pass':True}}],'live_tests':{'pass':True,'tests':124}}
        engine=self._engine(report); row=self._wait(engine,engine.create_task('kendini geliştir internetten araştır kodunu düzenle'))
        self.assertEqual(row['status'],'completed',row); self.assertIn('completed:',row['result'])
    def test_failed_live_gate_never_completed(self):
        report={'ok':False,'promoted':False,'target':'turan/research_agent.py','research':{'ok':True,'query':'q','sources':[]},'attempts':[{'attempt':1,'meta':{},'tests':{'pass':False}}],'error':'candidate tests failed'}
        engine=self._engine(report); row=self._wait(engine,engine.create_task('kendini geliştir internetten araştır kodunu düzenle'))
        self.assertEqual(row['status'],'error',row); self.assertNotEqual(row.get('phase'),'completed')

if __name__=='__main__': unittest.main()
