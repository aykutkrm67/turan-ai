from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from turan.desktop_operator import DesktopOperator
from turan.mission_engine import MissionEngine


class DummyLLM:
    def __init__(self, obj=None):
        self.obj = obj or {}
    def chat(self, *args, **kwargs):
        return json.dumps(self.obj, ensure_ascii=False)
    @staticmethod
    def parse_json(text):
        return json.loads(text)


class FullComputerOperatorV18Tests(unittest.TestCase):
    def test_short_compound_request_uses_mission_controller(self):
        self.assertTrue(MissionEngine.is_compound('Paint aç, kırmızı bir daire çiz ve dosyayı kaydet.'))
        self.assertTrue(MissionEngine.needs_mission_controller('Paint aç, kırmızı bir daire çiz ve dosyayı kaydet.'))

    def test_mixed_web_and_app_request_is_mission_even_if_short(self):
        self.assertTrue(MissionEngine.needs_mission_controller("OBS kullanımını internette araştır, OBS'yi aç ve kayıt ayarlarını bul."))

    def test_fast_decomposer_preserves_success_criterion(self):
        op = object.__new__(DesktopOperator)
        op.llm = DummyLLM({
            'steps': [
                {'kind':'open_app','app':'Paint','success':'Paint penceresi önde'},
                {'kind':'ui','goal':'Kırmızı bir daire çiz','success':'Tuvalde kırmızı daire görünür'},
                {'kind':'ui','goal':'Dosyayı kaydet','success':'Kaydetme tamamlanmış ve belge adı görünür'},
            ]
        })
        op._get = lambda key, default=None: default
        op.max_actions = 48
        plan = DesktopOperator._decompose_visible_mission(op, 'Paint aç, kırmızı bir daire çiz ve dosyayı kaydet.')
        self.assertEqual(plan[0]['action'], 'open_app')
        self.assertEqual(plan[1]['action'], 'human_ui_goal')
        self.assertIn('Başarı ölçütü', plan[1]['goal'])
        self.assertIn('kırmızı daire', plan[1]['goal'].lower())
        self.assertEqual(len(plan), 3)

    def test_press_and_scroll_are_available_to_visible_operator(self):
        self.assertIn('enter', DesktopOperator.SAFE_PRESS_KEYS)
        self.assertIn('tab', DesktopOperator.SAFE_PRESS_KEYS)
        self.assertIn('esc', DesktopOperator.SAFE_PRESS_KEYS)

    def test_compound_goals_require_completion_verification(self):
        self.assertTrue(DesktopOperator.requires_goal_verification('Not Defteri aç, bir metin yaz ve masaüstüne kaydet.'))

    def test_exact_file_evidence_can_close_mission(self):
        op = object.__new__(DesktopOperator)
        completed = [{
            'action': {'action':'verify_text_file','path':'Turan_Test/test.py'},
            'result': json.dumps({'ok':True,'verified':True,'path':'C:/Users/Test/Desktop/Turan_Test/test.py'})
        }]
        with tempfile.TemporaryDirectory() as td:
            row = DesktopOperator.verify_mission_goal(
                op,
                'Masaüstünde test.py dosyası oluştur, kodu yaz ve kaydet.',
                Path(td),
                completed,
            )
        self.assertTrue(row['satisfied'])
        self.assertEqual(row['mode'], 'v18_exact_file_evidence')

    def test_vscode_deterministic_file_plan_still_has_disk_verifier(self):
        prompt = ('Masaüstünde Turan_Test adında klasör oluştur. Visual Studio Code aç. '
                  'test.py adında dosya oluştur. Ekrana "V18 tamam" yazdır ve kaydet.')
        plan = MissionEngine.visible_workspace_plan(prompt)
        self.assertEqual(plan[-1]['action'], 'verify_text_file')
        self.assertEqual(plan[-1]['contains'], 'V18 tamam')


if __name__ == '__main__':
    unittest.main()
