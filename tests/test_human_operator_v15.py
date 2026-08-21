from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from turan.desktop_operator import DesktopOperator
from turan.software_agent import SoftwareAgent
from turan.llm import FakeLLM


class Settings:
    def __init__(self, root):
        self.home=Path(root); self.workspace=self.home/'workspace'; self.workspace.mkdir(parents=True,exist_ok=True)
        self.data={
            'features.desktop_operator.max_actions':48,
            'features.desktop_operator.max_ui_steps':16,
            'features.desktop_operator.visible_mode':True,
            'features.desktop_operator.mouse_duration':.01,
            'features.desktop_operator.visible_step_wait':.01,
            'features.desktop_operator.visible_result_clicks':1,
            'features.desktop_operator.hover_before_click':.01,
            'features.desktop_operator.prefer_uia':True,
            'features.desktop_operator.require_click_verification':True,
            'features.desktop_operator.app_focus_timeout':.05,
            'features.desktop_operator.browser_load_wait':.01,
            'features.browser.deep_research_sources':6,
            'features.human_operator.max_steps':4,
            'features.human_operator.verify_wait':.01,
            'features.software_operator.enabled':True,
            'features.software_operator.download_before_install':True,
            'features.software_operator.verify_timeout':1,
        }
    def get(self,key,default=None): return self.data.get(key,default)

class Backend:
    def size(self): return (1920,1080)
    def position(self): return (1,1)
    def move_to(self,*a,**k): pass
    def click(self,*a,**k): pass
    def double_click(self,*a,**k): pass
    def hotkey(self,*a,**k): pass
    def press(self,*a,**k): pass
    def type_text(self,*a,**k): pass
    def scroll(self,*a,**k): pass

class Vision:
    def screenshot(self,p):
        from PIL import Image
        p=Path(p); p.parent.mkdir(parents=True,exist_ok=True); Image.new('RGB',(100,100),'white').save(p); return p
    def analyze(self,*a,**k): return {'ok':True}

class Browser:
    def search(self,*a,**k): return []
    def fetch(self,*a,**k): return {'text':'x'}

class V15Tests(unittest.TestCase):
    def make(self):
        td=tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup)
        st=Settings(td.name)
        return DesktopOperator(st,FakeLLM(),Vision(),Browser(),None,workspace=st.workspace,backend=Backend()), st

    def test_download_prompt_routes_human_operator(self):
        self.assertTrue(DesktopOperator.should_handle('VLC indir ve kur.'))
        self.assertTrue(DesktopOperator.should_handle("7-Zip'i indir."))

    def test_extract_software_name(self):
        self.assertEqual(DesktopOperator._extract_software_name('VLC indir ve kur.'),'VLC')
        self.assertEqual(DesktopOperator._extract_software_name("7-Zip'i indir ve kur."),'7-Zip')
        self.assertEqual(DesktopOperator._extract_software_name('bana OBS Studio programını indir.'),'OBS Studio')

    def test_install_plan_is_local_first_then_prepare(self):
        op,_=self.make()
        plan=op._deterministic_plan('VLC indir ve kur.')
        self.assertEqual([x['action'] for x in plan],['environment_scan','software_prepare'])
        self.assertEqual(plan[1]['name'],'VLC')

    def test_usage_prompt_researches_then_opens(self):
        op,_=self.make()
        plan=op._deterministic_plan('OBS Studio nasıl çalışıyor?')
        self.assertEqual(plan[0]['action'],'environment_scan')
        self.assertEqual(plan[1]['action'],'research_app_usage')
        self.assertEqual(plan[2],{'action':'open_app','name':'OBS Studio'})

    def test_compound_app_still_routes_legacy_ui_goal(self):
        op,_=self.make()
        plan=op._deterministic_plan("Visual Studio Code'u aç ve yeni dosya oluştur içine test yaz ve kaydet")
        self.assertTrue(any(x['action']=='ui_goal' for x in plan))

    def test_ui_goal_execute_uses_human_uia_loop(self):
        op,st=self.make()
        with patch.object(op,'_human_ui_goal',return_value={'ok':True,'mode':'uia_fast'}) as h:
            row=op.execute({'action':'ui_goal','goal':'bir butona tıkla'},st.workspace)
        self.assertTrue(row['ok']); h.assert_called_once()

    def test_direct_software_install_cannot_be_llm_planned(self):
        op,_=self.make()
        rows=op.validate_plan([{'action':'software_install','candidate':{'source':'winget','package_id':'VideoLAN.VLC'}}])
        self.assertEqual(rows,[])

    def test_already_installed_is_detected_before_download(self):
        op,st=self.make()
        op._app_catalog=lambda:[{'label':'Wallpaper Engine','source':'desktop','path':'X.lnk'}]
        with patch.object(op.software_agent,'prepare',side_effect=AssertionError('should not download')):
            row=op._software_prepare('Wallpaper Engne',st.workspace)
        self.assertTrue(row['already_installed'])
        self.assertEqual(row['resolved']['name'],'Wallpaper Engine')

    def test_winget_table_parser_prefers_requested_product(self):
        sample='''Name                         Id                       Version   Source\n-----------------------------------------------------------------------\nVLC media player             VideoLAN.VLC             3.0.21    winget\nVLC UWP                      VideoLAN.VLC.UWP         3.2.1     winget\n'''
        a=SoftwareAgent().parse_search_output(sample,'VLC')
        self.assertGreaterEqual(len(a),2)
        self.assertEqual(a[0]['id'],'VideoLAN.VLC')

    def test_ambiguous_or_unknown_web_fallback_is_bounded(self):
        op,st=self.make()
        op._app_catalog=lambda:[]
        with patch.object(op,'_known_app_path',return_value=None), \
             patch.object(op.software_agent,'prepare',return_value={'ok':False,'name':'MysteryApp','research_required':True}), \
             patch.object(op,'_visible_google_search',return_value={'ok':True,'query':'x'}), \
             patch.object(op.deep_research,'research',return_value={'ok':True,'summary':'official sources','sources':[{'url':'https://example.com'}]}):
            row=op._software_prepare('MysteryApp',st.workspace)
        self.assertTrue(row['research_required'])
        self.assertIn('web_fallback',row)
        self.assertNotIn('candidate',row)

    def test_exact_user_compound_vlc_prompt_routes_human_operator(self):
        prompt=("VLC bilgisayarımda kurulu mu kontrol et. Önce bilgisayarımda ara. "
                "Kuruluysa görünür şekilde aç. Kurulu değilse internette güvenilir kaynaktan araştır ve indir. "
                "Kuruluma başlamadan önce bana onay sor. Ben onay verirsem görünür şekilde kur, kurulduğunu doğrula ve VLC'yi aç.")
        self.assertTrue(DesktopOperator.should_handle(prompt))
        self.assertEqual(DesktopOperator._extract_software_name(prompt),'VLC')

    def test_exact_user_compound_vlc_plan_is_software_flow(self):
        op,_=self.make()
        prompt=("VLC bilgisayarımda kurulu mu kontrol et. Önce bilgisayarımda ara. "
                "Kuruluysa görünür şekilde aç. Kurulu değilse internette güvenilir kaynaktan araştır ve indir. "
                "Kuruluma başlamadan önce bana onay sor. Ben onay verirsem görünür şekilde kur, kurulduğunu doğrula ve VLC'yi aç.")
        plan=op._deterministic_plan(prompt)
        self.assertEqual([x['action'] for x in plan],['environment_scan','software_prepare'])
        self.assertEqual(plan[-1]['name'],'VLC')

    def test_missing_app_preparation_has_visible_web_lookup(self):
        op,st=self.make()
        op._app_catalog=lambda:[]
        with patch.object(op,'_known_app_path',return_value=None), \
             patch.object(op,'_visible_google_search',return_value={'ok':True,'query':'VLC official'}), \
             patch.object(op.software_agent,'prepare',return_value={'ok':True,'name':'VLC','candidate':{'source':'winget','package_id':'VideoLAN.VLC'},'approval_required':True}):
            row=op._software_prepare('VLC',st.workspace)
        self.assertTrue(row['visible_web_lookup']['ok'])
        self.assertTrue(row['approval_required'])


if __name__=='__main__': unittest.main()
