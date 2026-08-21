from __future__ import annotations
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from turan.desktop_operator import DesktopOperator


class FakeLLM:
    def __init__(self, rows):
        self.rows = list(rows)
    def chat(self, *args, **kwargs):
        return self.rows.pop(0)
    @staticmethod
    def parse_json(text):
        import json
        return json.loads(text)


class FakeVision:
    def screenshot(self, path):
        Path(path).write_bytes(b"fake")


class GoalLockV153Tests(unittest.TestCase):
    def test_microphone_request_is_state_goal_not_just_settings_launch(self):
        op = object.__new__(DesktopOperator)
        prompt = "bilgisayarımda mikrofonu kapatmıştım tekrar açarmısın nasıl açıyoruz ayarlar bölümünden aç"
        plan = DesktopOperator._deterministic_plan(op, prompt)
        self.assertEqual(plan[0], {"action": "open_settings", "page": "microphone"})
        self.assertEqual(plan[1]["action"], "human_ui_goal")
        self.assertEqual(plan[1]["goal"], prompt)

    def test_settings_change_requires_goal_verification(self):
        self.assertTrue(DesktopOperator.requires_goal_verification("Mikrofon erişimini ayarlardan aç."))
        self.assertTrue(DesktopOperator.requires_goal_verification("Bluetooth'u kapat."))
        self.assertFalse(DesktopOperator.requires_goal_verification("Google'da RTX 5070 fiyatlarını araştır."))

    def test_goal_verifier_rejects_uncertain_completion(self):
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup)
        op = object.__new__(DesktopOperator)
        op.prefer_uia = True
        op.llm = FakeLLM(['{"satisfied":true,"confidence":55,"reason":"emin değilim","next_goal":"Mikrofon erişimini kontrol et"}'])
        op.vision = FakeVision()
        op._active_window_controls = lambda limit=160: {
            "ok": True,
            "window": {"title": "Ayarlar"},
            "controls": [{"id":0,"name":"Mikrofon erişimi","type":"Button","state":{}}],
        }
        row = DesktopOperator.verify_goal(op, "Mikrofon erişimini aç", Path(td.name))
        self.assertFalse(row["satisfied"])
        self.assertEqual(row["mode"], "uia_fast_goal_gate")

    def test_goal_verifier_accepts_high_confidence_state_evidence(self):
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup)
        op = object.__new__(DesktopOperator)
        op.prefer_uia = True
        op.llm = FakeLLM(['{"satisfied":true,"confidence":94,"reason":"Mikrofon erişimi açık","next_goal":""}'])
        op.vision = FakeVision()
        op._active_window_controls = lambda limit=160: {
            "ok": True,
            "window": {"title": "Mikrofon - Ayarlar"},
            "controls": [{"id":0,"name":"Mikrofon erişimi","type":"Button","state":{"toggle_state":1,"enabled":True}}],
        }
        row = DesktopOperator.verify_goal(op, "Mikrofon erişimini aç", Path(td.name))
        self.assertTrue(row["satisfied"])
        self.assertGreaterEqual(row["confidence"], 72)


if __name__ == "__main__":
    unittest.main()
