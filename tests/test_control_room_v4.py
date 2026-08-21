from __future__ import annotations

import unittest
from pathlib import Path


class ControlRoomV4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asset = Path(__file__).resolve().parents[1] / "assets" / "control_room_v4.html"
        cls.html = cls.asset.read_text(encoding="utf-8")

    def test_professional_navigation_views_exist(self):
        for name in ("overview", "tasks", "agents", "memory", "system"):
            self.assertIn(f'data-view="{name}"', self.html)
            self.assertIn(f'id="view-{name}"', self.html)

    def test_clickable_detail_drawer_and_live_timeline_exist(self):
        self.assertIn('id="drawer"', self.html)
        self.assertIn('id="liveDetail"', self.html)
        self.assertIn('class="step', self.html)
        self.assertIn('featureDetail', self.html)

    def test_panel_is_responsive_and_has_no_external_cdn(self):
        self.assertIn("@media(max-width:820px)", self.html)
        self.assertNotIn("cdn.", self.html.lower())
        self.assertNotIn("fonts.googleapis", self.html.lower())


    def test_completed_task_renders_final_result_card(self):
        self.assertIn('final-result', self.html)
        self.assertIn('FINAL RESULT', self.html)
        self.assertIn('t.result', self.html)

    def test_panel_has_command_center_tools(self):
        for token in ("KILL SWITCH", "Snapshot al", "Core self-test", "AUDIT LOG", "Görev Merkezi", "Ajanlar & Modeller"):
            self.assertIn(token, self.html)


if __name__ == "__main__":
    unittest.main()
