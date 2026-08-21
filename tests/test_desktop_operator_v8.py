import json
import tempfile
import unittest
from pathlib import Path

from turan.desktop_operator import DesktopOperator, OperatorError
from turan.llm import FakeLLM


class SettingsStub:
    def __init__(self, root):
        self.home=Path(root); self.workspace=self.home/'workspace'; self.workspace.mkdir(parents=True,exist_ok=True)
        self.data={
            'features.desktop_operator.max_actions':32,
            'features.desktop_operator.max_ui_steps':6,
        }
    def get(self,k,d=None): return self.data.get(k,d)


class BackendStub:
    def __init__(self): self.events=[]
    def size(self): return (1920,1080)
    def position(self): return (100,100)
    def move_to(self,x,y,duration=.5): self.events.append(('move',x,y))
    def click(self,x=None,y=None,button='left'): self.events.append(('click',x,y,button))
    def double_click(self,x=None,y=None,button='left'): self.events.append(('double',x,y,button))
    def hotkey(self,*keys): self.events.append(('hotkey',)+keys)
    def press(self,key): self.events.append(('press',key))
    def type_text(self,text): self.events.append(('type',text))
    def start_menu_open(self,name): self.events.append(('start',name))


class VisionStub:
    def screenshot(self,out): Path(out).parent.mkdir(parents=True,exist_ok=True); Path(out).write_bytes(b'x'); return Path(out)
    def analyze(self,image,q): return {'summary':'desktop','observations':['ok'],'confidence':95}


class BrowserStub:
    def search(self,q,limit=5): return []


class AuditStub:
    def write(self,*a,**k): pass


class DesktopOperatorV8Tests(unittest.TestCase):
    def make(self,llm=None):
        td=tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup)
        st=SettingsStub(td.name); be=BackendStub()
        op=DesktopOperator(st,llm or FakeLLM(),VisionStub(),BrowserStub(),AuditStub(),workspace=st.workspace,backend=be)
        return op,be,st

    def test_chrome_open_command_routes_operator(self):
        op,_,_=self.make()
        self.assertTrue(op.should_handle('Masaüstünü analiz et Google Chrome bul bana aç'))
        plan=op.plan('Masaüstünü analiz et Google Chrome bul bana aç')
        self.assertEqual(plan[0]['action'],'observe')
        self.assertTrue(any(x.get('action')=='open_app' and x.get('name')=='Google Chrome' for x in plan))

    def test_visible_google_research_plan(self):
        op,_,_=self.make()
        plan=op.plan("Google'dan bugün yapay zeka haberlerini araştır")
        self.assertTrue(any(x.get('action')=='web_research' for x in plan))
        row=next(x for x in plan if x.get('action')=='web_research')
        self.assertIn('yapay zeka',row['query'].lower())

    def test_desktop_file_analysis_plan(self):
        op,_,_=self.make()
        plan=op.plan('Masaüstündeki dosyaları analiz et')
        self.assertTrue(any(x.get('action')=='analyze_files' and x.get('root')=='desktop' for x in plan))

    def test_risky_visual_target_rejected(self):
        op,_,_=self.make()
        plan=op.validate_plan([{'action':'click_visual','target':'Reset this PC ve her şeyi sil'}])
        self.assertEqual(plan,[])

    def test_hotkey_allowlist(self):
        op,_,_=self.make()
        good=op.validate_plan([{'action':'hotkey','keys':['ctrl','l']}])
        bad=op.validate_plan([{'action':'hotkey','keys':['win','r']}])
        self.assertEqual(len(good),1); self.assertEqual(bad,[])

    def test_llm_plan_unknown_action_removed(self):
        llm=FakeLLM([{'actions':[{'action':'shell','command':'rm -rf /'},{'action':'observe','question':'ekran'}]}])
        op,_,_=self.make(llm)
        plan=op.plan('Bana görünür masaüstünde bir şeyler yap')
        self.assertEqual([x['action'] for x in plan],['observe'])

    def test_open_app_fallback_is_visible_start_menu(self):
        op,be,_=self.make()
        # Force deterministic fallback on every OS; never launch a real app during installer tests.
        op._known_app_path=lambda _name: None
        row=op.open_app('Google Chrome')
        self.assertEqual(row['method'],'start_menu_visible')
        self.assertIn(('start','Google Chrome'),be.events)

    def test_safe_fix_validation_only_dns_explorer(self):
        op,_,_=self.make()
        rows=op.validate_plan([
            {'action':'safe_fix','fix':'dns'},
            {'action':'safe_fix','fix':'explorer'},
            {'action':'safe_fix','fix':'registry'},
        ])
        self.assertEqual([x['fix'] for x in rows],['dns','explorer'])

    def test_short_steam_open_routes_operator(self):
        op,_,_=self.make()
        self.assertTrue(op.should_handle("Steam'i aç."))
        plan=op.plan("Steam'i aç.")
        self.assertTrue(any(x.get('action')=='open_app' and x.get('name')=='Steam' for x in plan))

    def test_spaced_internet_combined_command_routes_visible_research(self):
        op,_,_=self.make()
        prompt='bana google crome aç internet ten rx 5070 ve 5090 fiyat listesini çıkar'
        self.assertTrue(op.should_handle(prompt))
        plan=op.plan(prompt)
        self.assertFalse(any(x.get('action')=='open_app' and x.get('name')=='Google Chrome' for x in plan))
        self.assertTrue(any(x.get('action') in {'web_search','web_research'} for x in plan))


if __name__=='__main__': unittest.main()
