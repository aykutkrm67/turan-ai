from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from turan.mission_engine import MissionEngine
from turan.desktop_operator import DesktopOperator


class DummySettings:
    def get(self, key, default=None): return default

class DummyLLM:
    def chat(self,*a,**k): raise AssertionError('deterministic workspace mission should not need LLM')
    @staticmethod
    def parse_json(x): return {}

class DummyVision: pass
class DummyBrowser: pass


class MissionControllerV17Tests(unittest.TestCase):
    def test_exact_visible_vscode_task_decomposes_into_atomic_verified_steps(self):
        prompt = ('Masaüstünde yeni bir klasör oluştur. Adını Turan_Test koy. Visual Studio Code\'u aç. '
                  'Bu klasörün içinde test.py adında bir Python dosyası oluştur. Dosyaya ekrana "Turan V16 çalışıyor" '
                  'yazdıran kısa bir kod yaz. Kaydet ve dosyayı açık bırak. Her adımı fare ve klavye ile görünür şekilde yap '
                  've dosyanın gerçekten oluştuğunu doğrulamadan görevi tamamlanmış sayma.')
        plan = MissionEngine.visible_workspace_plan(prompt)
        self.assertEqual([x['action'] for x in plan], [
            'visible_create_folder','open_app','visible_vscode_write_file','verify_text_file'
        ])
        self.assertEqual(plan[0]['name'],'Turan_Test')
        self.assertEqual(plan[2]['file'],'test.py')
        self.assertIn('Turan V16 çalışıyor', plan[2]['content'])
        self.assertEqual(plan[3]['contains'],'Turan V16 çalışıyor')

    def test_desktop_operator_uses_atomic_plan_not_single_giant_ui_goal(self):
        op = object.__new__(DesktopOperator)
        op.llm = DummyLLM(); op.max_actions = 32
        op._get = lambda key,default=None: default
        op.validate_plan = DesktopOperator.validate_plan.__get__(op, DesktopOperator)
        prompt = ('Masaüstünde yeni bir klasör oluştur. Adını Turan_Test koy. Visual Studio Code\'u aç. '
                  'Bu klasörün içinde test.py adında bir Python dosyası oluştur. Dosyaya ekrana "Turan V16 çalışıyor" yazdıran kısa bir kod yaz. Kaydet.')
        plan = DesktopOperator._deterministic_plan(op, prompt)
        self.assertGreaterEqual(len(plan),4)
        self.assertNotEqual(plan[-1]['action'],'ui_goal')
        self.assertIn('verify_text_file',[x['action'] for x in plan])

    def test_compound_detection(self):
        self.assertTrue(MissionEngine.is_compound('VS Code aç. Dosya oluştur. Yaz ve kaydet. Sonra doğrula.'))
        self.assertFalse(MissionEngine.is_compound('Steam aç.'))

    def test_fallback_clauses(self):
        rows = MissionEngine.fallback_clauses('Ayarları aç. Ses bölümüne gir. Sonra çıkış cihazını seç.')
        self.assertGreaterEqual(len(rows),3)


if __name__ == '__main__':
    unittest.main()
