from __future__ import annotations
import tempfile
import unittest
from pathlib import Path
from turan.llm import FakeLLM
from turan.self_improve import SelfImprovementLab

class R:
    def __init__(self,title,url): self.title=title; self.url=url

class FakeBrowser:
    def search(self,query,limit=4): return [R('Python docs','https://docs.python.org/3/library/json.html')]
    def fetch(self,url): return {'url':url,'text':'Use explicit validation and deterministic error handling.'}

class NoResultBrowser:
    def search(self,query,limit=4): return []
    def fetch(self,url): raise RuntimeError('should not fetch')

class FastLab(SelfImprovementLab):
    @staticmethod
    def _run_regression(project_home: Path, timeout: int=180) -> dict:
        return {'pass':True,'returncode':0,'tests':99,'files':20,'seconds':0.01,'output':'OK'}

class SelfImproveV19Tests(unittest.TestCase):
    def _home(self):
        home=Path(tempfile.mkdtemp(prefix='turan_self_v19_'))
        (home/'turan').mkdir(); (home/'tests').mkdir(); (home/'backups').mkdir()
        (home/'turan'/'research_agent.py').write_text('def value():\n    return 1\n',encoding='utf-8')
        return home

    def test_research_candidate_test_promote_then_live_verify(self):
        home=self._home()
        llm=FakeLLM([{'file':'turan/research_agent.py','reason':'research','research_query':'docs'}, 'def value():\n    return 2\n'])
        lab=FastLab(home,llm=llm,browser=FakeBrowser(),enabled=True)
        out=lab.improve_from_instruction('kendini geliştir internetten araştır kodunu düzenle',explicit_apply=True,max_attempts=2,test_timeout=30)
        self.assertTrue(out['ok'],out); self.assertTrue(out['promoted']); self.assertTrue(out['live_tests']['pass'])
        self.assertIn('return 2',(home/'turan'/'research_agent.py').read_text(encoding='utf-8'))
        self.assertTrue(out['research']['sources'])

    def test_failed_candidates_never_promote(self):
        home=self._home()
        llm=FakeLLM([{'file':'turan/research_agent.py','reason':'research','research_query':'docs'}, 'def value(:\n    return 2\n', 'def value(:\n    return 3\n'])
        lab=FastLab(home,llm=llm,browser=FakeBrowser(),enabled=True)
        out=lab.improve_from_instruction('kendini geliştir internetten araştır',explicit_apply=True,max_attempts=2,test_timeout=30)
        self.assertFalse(out['ok']); self.assertFalse(out['promoted'])
        self.assertIn('return 1',(home/'turan'/'research_agent.py').read_text(encoding='utf-8'))

    def test_no_web_research_means_no_apply_and_no_completed(self):
        home=self._home()
        llm=FakeLLM([{'file':'turan/research_agent.py','reason':'research','research_query':'docs'}])
        lab=FastLab(home,llm=llm,browser=NoResultBrowser(),enabled=True)
        out=lab.improve_from_instruction('kendini geliştir internetten araştır',explicit_apply=True,max_attempts=2,test_timeout=30)
        self.assertFalse(out['ok']); self.assertFalse(out['promoted']); self.assertEqual(out['attempts'],[])
        self.assertIn('return 1',(home/'turan'/'research_agent.py').read_text(encoding='utf-8'))

    def test_security_critical_file_is_protected(self):
        home=self._home(); (home/'turan'/'policy.py').write_text('x=1\n',encoding='utf-8')
        lab=FastLab(home,llm=FakeLLM([]),browser=FakeBrowser(),enabled=True)
        with self.assertRaises(RuntimeError): lab.propose_file_rewrite('turan/policy.py','değiştir')

if __name__=='__main__': unittest.main()
