import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from turan.desktop_operator import DesktopOperator
from turan.llm import FakeLLM


class SettingsStub:
    def __init__(self, root):
        self.home = Path(root)
        self.workspace = self.home / 'workspace'
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.data = {
            'features.desktop_operator.max_actions': 32,
            'features.desktop_operator.max_ui_steps': 12,
            'features.desktop_operator.visible_mode': True,
            'features.desktop_operator.mouse_duration': 2.2,
            'features.desktop_operator.visible_step_wait': 0.01,
            'features.desktop_operator.visible_result_clicks': 1,
            'features.desktop_operator.hover_before_click': 0.01,
            'features.desktop_operator.prefer_uia': True,
            'features.desktop_operator.require_click_verification': True,
            'features.desktop_operator.app_focus_timeout': 0.01,
            'features.desktop_operator.browser_load_wait': 0.01,
        }
    def get(self, key, default=None): return self.data.get(key, default)


class BackendStub:
    def __init__(self): self.events=[]
    def size(self): return (1920,1080)
    def position(self): return (100,100)
    def move_to(self,x,y,duration=.5): self.events.append(('move',x,y,duration))
    def click(self,x=None,y=None,button='left'): self.events.append(('click',x,y,button))
    def double_click(self,x=None,y=None,button='left'): self.events.append(('double',x,y,button))
    def hotkey(self,*keys): self.events.append(('hotkey',)+keys)
    def press(self,key): self.events.append(('press',key))
    def type_text(self,text): self.events.append(('type',text))
    def scroll(self,amount): self.events.append(('scroll',amount))


class VisionStub:
    def screenshot(self,out):
        from PIL import Image
        p=Path(out); p.parent.mkdir(parents=True,exist_ok=True)
        Image.new('RGB',(1920,1080),'white').save(p)
        return p
    def analyze(self,image,q): return {'summary':'ok','confidence':95}


class BrowserStub:
    def search(self,q,limit=5): return []
    def fetch(self,url): return {'text':'x'}


class UniversalOperatorV13Tests(unittest.TestCase):
    def make(self):
        td=tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup)
        st=SettingsStub(td.name); be=BackendStub()
        op=DesktopOperator(st,FakeLLM(),VisionStub(),BrowserStub(),None,workspace=st.workspace,backend=be)
        return op,be,st

    def test_extracts_arbitrary_app_from_desktop_phrase(self):
        self.assertEqual(DesktopOperator._extract_generic_app_name("Masaüstünde WinRAR'ı bul ve aç."), 'WinRAR')
        self.assertEqual(DesktopOperator._extract_generic_app_name("NVIDIA App uygulamasını aç."), 'NVIDIA App')
        self.assertEqual(DesktopOperator._extract_generic_app_name("Wallpaper Engine aç."), 'Wallpaper Engine')

    def test_generic_desktop_open_routes_operator(self):
        self.assertTrue(DesktopOperator.should_handle("Masaüstünde Wallpaper Engine'i bul ve aç."))
        self.assertTrue(DesktopOperator.should_handle("NVIDIA App'i aç."))

    def test_fuzzy_catalog_resolves_typo(self):
        choice=DesktopOperator._fuzzy_app_choice('wallpaper engne',['Steam','Wallpaper Engine','Discord'])
        self.assertEqual(choice,'Wallpaper Engine')

    def test_resolver_prefers_catalog_for_unknown_app(self):
        op,_,_=self.make()
        op._app_catalog=lambda:[{'label':'Wallpaper Engine','norm':'wallpaper engine','path':'X.lnk','source':'desktop'}]
        row=op._resolve_app_name('Wallpaper Engne')
        self.assertEqual(row['name'],'Wallpaper Engine')
        self.assertEqual(row['source'],'desktop')

    def test_unknown_short_app_becomes_open_action(self):
        op,_,_=self.make()
        plan=op._deterministic_plan("Wallpaper Engine'i aç.")
        self.assertEqual(plan,[{'action':'open_app','name':'Wallpaper Engine'}])

    def test_google_combined_still_single_action(self):
        op,_,_=self.make()
        plan=op.plan("Google Chrome'u aç. Google'da RTX 5070 fiyatlarını araştır.")
        self.assertEqual(plan,[{'action':'web_research','query':'RTX 5070 fiyatlarını'}])

    def test_active_window_vision_precedes_fullscreen_fallback(self):
        op,be,st=self.make()
        op._uia_find_center=lambda *a,**k: None
        op._vision_locate_active_window=lambda *a,**k:{'x':700,'y':400,'confidence':90,'method':'active_window_vision'}
        op._vision_locate_consensus=lambda *a,**k: (_ for _ in ()).throw(AssertionError('full screen fallback should not run'))
        with patch('turan.desktop_operator.time.sleep',lambda *_:None):
            row=op._click_visual(st.workspace,'RTX 5070 Fiyatları',False)
        self.assertEqual(row['method'],'active_window_vision')
        self.assertTrue(any(e[0]=='click' and e[1]==700 and e[2]==400 for e in be.events))


if __name__=='__main__': unittest.main()
