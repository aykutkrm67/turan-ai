from __future__ import annotations

import tempfile
import unittest
from collections import namedtuple
from pathlib import Path

from turan.config import Settings
from turan.desktop_agent import DesktopMouseAgent
from turan.task_engine import TaskEngine

Point = namedtuple("Point", "x y")
Size = namedtuple("Size", "width height")


class FakeGUI:
    FAILSAFE = False
    PAUSE = 0
    def __init__(self):
        self._pos = Point(40, 60)
        self.moves = []
    def size(self): return Size(1920, 1080)
    def position(self): return self._pos
    def moveTo(self, x, y, duration=0):
        self._pos = Point(int(x), int(y)); self.moves.append((int(x), int(y), float(duration)))
    def click(self, button="left"):
        raise AssertionError("V5 demo click atmamalı")


class DesktopMouseV5Tests(unittest.TestCase):
    def test_defaults_local_visible_mouse_on_but_click_off(self):
        s = Settings(Path(tempfile.mkdtemp(prefix="turan_mouse_cfg_")))
        self.assertTrue(s.get("features.desktop_control.enabled"))
        self.assertFalse(s.get("features.desktop_control.allow_click"))
        self.assertTrue(s.get("features.desktop_control.local_only"))
        self.assertFalse(s.get("features.game.enabled"))

    def test_visible_center_move_and_clamp(self):
        gui = FakeGUI(); a = DesktopMouseAgent(enabled=True, allow_click=False, backend=gui)
        row = a.demo_center(0.9)
        self.assertEqual(row["after"], {"x": 960, "y": 540})
        row2 = a.move_to(99999, -50, 0.01)
        self.assertEqual(row2["after"], {"x": 1918, "y": 1})
        self.assertGreaterEqual(row2["duration"], 0.15)

    def test_click_is_not_enabled_in_v5(self):
        a = DesktopMouseAgent(enabled=True, allow_click=False, backend=FakeGUI())
        with self.assertRaises(RuntimeError):
            a.click("left")

    def test_command_scope_and_targets(self):
        self.assertTrue(TaskEngine._mouse_control_requested("Fareyi ekranın ortasına yavaşça götür"))
        self.assertEqual(TaskEngine._mouse_demo_target("Fareyi ekranın ortasına götür"), (0.5, 0.5))
        self.assertEqual(TaskEngine._mouse_demo_target("Mouse'u sağ üste hareket ettir"), (0.82, 0.18))
        self.assertIsNone(TaskEngine._mouse_demo_target("Profesyonel web sitesi oluştur"))


if __name__ == "__main__":
    unittest.main()
