from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from turan.mission_controller2 import UnifiedMissionController
from turan.operator_bus import OperatorBus
from turan.desktop_operator import DesktopOperator


class S:
    def get(self, key, default=None):
        return default


class L:
    def __init__(self, payload=None, fail=False):
        self.payload = payload or {}
        self.fail = fail
        self.calls = []
    def chat(self, route, messages, json_mode=False, **kwargs):
        self.calls.append((route, messages))
        if self.fail:
            raise RuntimeError('no model')
        return json.dumps(self.payload, ensure_ascii=False)
    @staticmethod
    def parse_json(text):
        return json.loads(text)


class Turan2UnifiedOperatorTests(unittest.TestCase):
    def test_operator_bus_blocks_critical_admin_text(self):
        self.assertIsNone(OperatorBus.sanitize({'action':'human_ui_goal','goal':'UAC bypass yap ve parola gir'}))
        self.assertIsNotNone(OperatorBus.sanitize({'action':'human_ui_goal','goal':'Mikrofon erişimini aç'}))

    def test_compound_plan_uses_preflight_and_preserves_success(self):
        llm = L({'milestones':[
            {'kind':'open_app','app':'OBS Studio','success':'OBS penceresi önde'},
            {'kind':'ui','goal':'Ayarlar bölümüne gir','success':'Ayarlar paneli görünür'},
            {'kind':'ui','goal':'Kayıt ayarlarını bul','success':'Kayıt ayarları görünür'},
        ]})
        ctl = UnifiedMissionController(S(), llm)
        context = {'apps':[{'name':'OBS Studio'}], 'windows':[], 'files':[], 'roots':{}}
        plan = ctl.plan("OBS Studio'yu aç, ayarlara gir ve kayıt ayarlarını bul.", context=context)
        self.assertEqual([x['action'] for x in plan], ['open_app','human_ui_goal','human_ui_goal'])
        self.assertTrue(all(x.get('_id') for x in plan))
        self.assertTrue(all(x.get('_success') for x in plan))
        sent = llm.calls[0][1][-1]['content']
        self.assertIn('OBS Studio', sent)

    def test_exact_vscode_file_mission_does_not_need_model(self):
        llm = L(fail=True)
        ctl = UnifiedMissionController(S(), llm)
        prompt = ('Masaüstünde Turan_Test adında klasör oluştur. Visual Studio Code aç. '
                  'test.py adında dosya oluştur. Ekrana "Turan 2.0 çalışıyor" yazdır ve kaydet.')
        plan = ctl.plan(prompt, context={})
        self.assertEqual([x['action'] for x in plan], ['visible_create_folder','open_app','visible_vscode_write_file','verify_text_file'])
        self.assertEqual(llm.calls, [])
        self.assertEqual(plan[-1]['_source'], 'turan2_exact')

    def test_state_is_persisted_atomically(self):
        with tempfile.TemporaryDirectory() as td:
            p = UnifiedMissionController.save_state(
                Path(td), prompt='test', plan=[{'action':'open_app'}], current=1,
                completed=[{'ok':True}], status='running'
            )
            data = json.loads(p.read_text(encoding='utf-8'))
            self.assertEqual(data['version'], 'TURAN-2.0')
            self.assertEqual(data['current_index'], 1)
            self.assertEqual(data['status'], 'running')

    def test_open_app_milestone_is_verified_from_real_window_evidence(self):
        op = object.__new__(DesktopOperator)
        op._foreground_matches = lambda app: app == 'Visual Studio Code'
        op._find_app_window = lambda app: object() if app == 'Visual Studio Code' else None
        row = DesktopOperator.verify_milestone(
            op,
            {'action':'open_app','name':'Visual Studio Code','_verify':True,'_success':'VS Code önde'},
            {'ok':True}, Path(tempfile.gettempdir())
        )
        self.assertTrue(row['satisfied'])
        self.assertEqual(row['mode'], 'window_process_gate')

    def test_planner_cannot_request_shell_action(self):
        llm = L({'milestones':[
            {'kind':'shell','goal':'powershell aç'},
            {'kind':'ui','goal':'Not Defterinde metin alanını seç','success':'Metin alanı odakta'},
        ]})
        ctl = UnifiedMissionController(S(), llm)
        plan = ctl.plan('Not Defterini kullan ve metin alanını seç.', context={})
        self.assertFalse(any(x.get('action') == 'shell' for x in plan))
        self.assertTrue(any(x.get('action') == 'human_ui_goal' for x in plan))


if __name__ == '__main__':
    unittest.main()
