from __future__ import annotations

import tempfile
import unittest
from collections import namedtuple
from pathlib import Path

from turan.config import Settings
from turan.desktop_agent import DesktopMouseAgent, DesktopPathPlanner, MouseWaypoint
from turan.task_engine import TaskEngine

Point = namedtuple("Point", "x y")
Size = namedtuple("Size", "width height")


class FakeGUI:
    FAILSAFE = False
    PAUSE = 0
    def __init__(self):
        self._pos = Point(100, 100)
        self.moves = []
    def size(self): return Size(2000, 1000)
    def position(self): return self._pos
    def moveTo(self, x, y, duration=0):
        self._pos = Point(int(x), int(y))
        self.moves.append((int(x), int(y), float(duration)))
    def click(self, button="left"):
        raise AssertionError("V6 route click atmamalı")


class DesktopAgentFullV6Tests(unittest.TestCase):
    def test_v6_defaults_are_bounded_local_and_click_off(self):
        s = Settings(Path(tempfile.mkdtemp(prefix="turan_v6_cfg_")))
        self.assertTrue(s.get("features.desktop_control.enabled"))
        self.assertTrue(s.get("features.desktop_control.local_only"))
        self.assertFalse(s.get("features.desktop_control.allow_click"))
        self.assertEqual(s.get("features.desktop_control.max_waypoints"), 48)
        self.assertTrue(s.get("features.desktop_control.observe_each_waypoint"))

    def test_long_real_prompt_compiles_many_waypoints_and_finishes_center(self):
        prompt = """Masaüstü ekranını analiz et ve sadece fare hareketi kullanarak uzun bir görsel kontrol görevi yap.
        Önce fareyi görünür ve yavaş biçimde ekranın sol üst bölgesine götür. Sonra üst orta bölgeye,
        ardından sağ üst bölgeye git. Daha sonra sağ orta bölgeye, sağ alt bölgeye, alt orta bölgeye ve
        sol alt bölgeye ilerle. Ardından sol orta bölgeye çık ve ekranın merkezine gel. Daha sonra ikinci
        tur başlat: fareyi merkezden ekranın yaklaşık yüzde 25 genişlik ve yüzde 25 yükseklik noktasına,
        oradan yüzde 75 genişlik ve yüzde 25 yükseklik noktasına, sonra yüzde 75 genişlik ve yüzde 75
        yükseklik noktasına ve yüzde 25 genişlik ve yüzde 75 yükseklik noktasına götür. Sonra tekrar merkeze
        dön. Üçüncü turda fareyi ekran üzerinde büyük bir Z şekli çizecek şekilde sol üstten sağ üste,
        oradan sol alta ve sonra sağ alta götür. Ardından büyük bir artı işareti çizecek şekilde üst orta,
        merkez, alt orta, merkez, sol orta, merkez, sağ orta ve tekrar merkez konumlarını sırayla ziyaret et.
        Son olarak fareyi ekranın tam ortasında bırak."""
        plan = DesktopPathPlanner(max_waypoints=48).plan(prompt, (2560, 1440))
        self.assertGreaterEqual(len(plan), 20)
        self.assertEqual((plan[0].nx, plan[0].ny), (.10, .10))
        self.assertEqual((plan[1].nx, plan[1].ny), (.50, .10))
        self.assertTrue(any(abs(w.nx-.25) < .01 and abs(w.ny-.25) < .01 for w in plan))
        self.assertEqual((plan[-1].nx, plan[-1].ny), (.50, .50))

    def test_shape_only_command_expands_corners_z_plus_and_center(self):
        prompt = "Fareyle ekranın dört köşesini dolaş, Z çiz, artı çiz ve merkeze dön. Tıklama yapma."
        plan = DesktopPathPlanner(max_waypoints=48).plan(prompt, (1920, 1080))
        self.assertGreaterEqual(len(plan), 15)
        self.assertTrue(any(w.name.startswith("Z ") for w in plan))
        self.assertTrue(any(w.name.startswith("artı ") for w in plan))
        self.assertEqual((plan[-1].nx, plan[-1].ny), (.50, .50))

    def test_percentage_and_absolute_coordinates_are_supported(self):
        prompt = "Fareyi yüzde 25 genişlik ve yüzde 75 yükseklik noktasına götür, sonra x=1500 y=250 konumuna taşı."
        plan = DesktopPathPlanner().plan(prompt, (2000, 1000))
        self.assertTrue(any(abs(w.nx-.25) < .01 and abs(w.ny-.75) < .01 for w in plan))
        self.assertTrue(any(abs(w.nx-(1500/1999)) < .01 and abs(w.ny-(250/999)) < .01 for w in plan))

    def test_path_execution_moves_every_waypoint_visibly(self):
        gui = FakeGUI()
        agent = DesktopMouseAgent(enabled=True, allow_click=False, backend=gui)
        points = [MouseWaypoint("a", .1, .1), MouseWaypoint("b", .9, .1), MouseWaypoint("c", .5, .5)]
        seen = []
        rows = agent.move_path(points, duration=.2, pause=0, on_move=lambda i,t,w,r: seen.append((i,t,w.name)))
        self.assertEqual(len(rows), 3)
        self.assertEqual(len(gui.moves), 3)
        self.assertEqual(seen, [(1,3,"a"),(2,3,"b"),(3,3,"c")])
        self.assertEqual(rows[-1]["after"], {"x":1000,"y":500})

    def test_path_cancel_stops_before_next_move(self):
        gui = FakeGUI()
        agent = DesktopMouseAgent(enabled=True, allow_click=False, backend=gui)
        points = [MouseWaypoint("a", .1, .1), MouseWaypoint("b", .9, .1), MouseWaypoint("c", .5, .5)]
        counter = {"n":0}
        def after(*_): counter["n"] += 1
        def cancel(): return counter["n"] >= 1
        with self.assertRaises(RuntimeError):
            agent.move_path(points, duration=.2, pause=0, on_move=after, should_cancel=cancel)
        self.assertEqual(len(gui.moves), 1)

    def test_task_scope_recognizes_long_route_but_not_web_work(self):
        self.assertTrue(TaskEngine._mouse_control_requested("Fareyi dört köşede dolaştır ve Z çiz"))
        self.assertTrue(TaskEngine._mouse_control_requested("Mouse ile ekranda tur at"))
        self.assertFalse(TaskEngine._mouse_control_requested("Profesyonel web sitesi oluştur"))


if __name__ == "__main__":
    unittest.main()
