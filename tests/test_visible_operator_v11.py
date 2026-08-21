import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from turan.desktop_operator import DesktopOperator, OperatorError
from turan.llm import FakeLLM


class SettingsStub:
    def __init__(self, root):
        self.home = Path(root)
        self.workspace = self.home / "workspace"
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.data = {
            "features.desktop_operator.max_actions": 32,
            "features.desktop_operator.max_ui_steps": 12,
            "features.desktop_operator.visible_mode": True,
            "features.desktop_operator.mouse_duration": 2.20,
            "features.desktop_operator.visible_step_wait": 0.01,
            "features.desktop_operator.visible_result_clicks": 2,
            "features.desktop_operator.hover_before_click": 0.01,
            "features.desktop_operator.prefer_uia": True,
            "features.desktop_operator.require_click_verification": True,
        }
    def get(self, k, d=None):
        return self.data.get(k, d)


class BackendStub:
    def __init__(self):
        self.events = []
    def size(self):
        return (1920, 1080)
    def position(self):
        return (100, 100)
    def move_to(self, x, y, duration=.5):
        self.events.append(("move", x, y, duration))
    def click(self, x=None, y=None, button="left"):
        self.events.append(("click", x, y, button))
    def double_click(self, x=None, y=None, button="left"):
        self.events.append(("double", x, y, button))
    def hotkey(self, *keys):
        self.events.append(("hotkey",) + keys)
    def press(self, key):
        self.events.append(("press", key))
    def type_text(self, text):
        self.events.append(("type", text))
    def scroll(self, amount):
        self.events.append(("scroll", amount))


class VisionStub:
    def screenshot(self, out):
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_bytes(b"x")
        return Path(out)
    def analyze(self, image, q):
        return {"summary": "desktop", "confidence": 95}


class BrowserStub:
    def search(self, q, limit=5):
        return []
    def fetch(self, url):
        return {"text": "x"}


class V10Tests(unittest.TestCase):
    def make(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        st = SettingsStub(td.name)
        be = BackendStub()
        op = DesktopOperator(st, FakeLLM(), VisionStub(), BrowserStub(), None, workspace=st.workspace, backend=be)
        return op, be, st

    def test_uia_click_preferred_over_vision(self):
        op, be, st = self.make()
        op._uia_find_center = lambda *a, **k: {"x": 640, "y": 320, "name": "Steam", "control_type": "ListItem", "method": "uia"}
        op._vision_locate_consensus = lambda *a, **k: (_ for _ in ()).throw(AssertionError("vision should not run"))
        with patch("turan.desktop_operator.time.sleep", lambda *_: None):
            row = op._click_visual(st.workspace, "Steam", True)
        self.assertEqual(row["method"], "uia")
        self.assertIn(("move", 640, 320, 2.2), be.events)
        self.assertTrue(any(x[0] == "double" for x in be.events))

    def test_visible_launch_uses_desktop_uia_and_verifies_foreground_window(self):
        op, be, st = self.make()
        op._find_app_window = lambda canonical: None
        op._uia_find_center = lambda *a, **k: {"x": 300, "y": 220, "name": "Google Chrome", "control_type": "ListItem", "method": "uia"}
        op._wait_for_app_foreground = lambda canonical, timeout=None: {"title": "Google Chrome", "foreground": True}
        with patch("turan.desktop_operator.time.sleep", lambda *_: None):
            row = op._visible_launch_app("Google Chrome", st.workspace)
        self.assertEqual(row["method"], "desktop_uia_visible")
        self.assertIn(("hotkey", "win", "d"), be.events)
        self.assertTrue(any(x[0] == "double" for x in be.events))

    def test_google_result_uses_strict_uia_coordinates(self):
        op, be, st = self.make()
        op._foreground_matches = lambda canonical: True
        op._uia_find_google_result = lambda title="": {"x": 420, "y": 260, "name": title, "control_type": "Hyperlink", "method": "google_result_uia_strict"}
        op._uia_window = lambda: None
        op._screenshot = lambda *a, **k: {"ok": True, "analysis": {"summary": "page"}}
        with patch("turan.desktop_operator.time.sleep", lambda *_: None):
            rows = op._visible_click_search_results(st.workspace, [{"title": "RTX 5070 Fiyatları", "url": "https://example.com"}])
        self.assertTrue(rows[0]["clicked"])
        self.assertEqual(rows[0]["click"]["method"], "google_result_uia_strict")
        self.assertIn(("move", 420, 260, 2.2), be.events)
        self.assertTrue(any(x[0] == "click" for x in be.events))

    def test_vision_consensus_rejects_far_apart_coordinates(self):
        op, be, st = self.make()
        seq = iter([
            {"found": True, "x_pct": 10, "y_pct": 10, "confidence": 95, "reason": "Steam simgesi"},
            {"found": True, "x_pct": 80, "y_pct": 80, "confidence": 95, "reason": "Steam simgesi"},
        ])
        op._locate = lambda *a, **k: next(seq)
        with patch("turan.desktop_operator.time.sleep", lambda *_: None):
            self.assertIsNone(op._vision_locate_consensus(st.workspace, "Steam simgesi"))

    def test_vision_consensus_rejects_unrelated_person_reason(self):
        op, be, st = self.make()
        seq = iter([
            {"found": True, "x_pct": 50, "y_pct": 50, "confidence": 95, "reason": "beyaz gömlekli kişi"},
            {"found": True, "x_pct": 51, "y_pct": 50, "confidence": 95, "reason": "beyaz gömlekli kişi"},
        ])
        op._locate = lambda *a, **k: next(seq)
        with patch("turan.desktop_operator.time.sleep", lambda *_: None):
            self.assertIsNone(op._vision_locate_consensus(st.workspace, "Google sonucu RTX 5070"))

    def test_click_visual_refuses_unreliable_target(self):
        op, be, st = self.make()
        op._uia_find_center = lambda *a, **k: None
        op._vision_locate_consensus = lambda *a, **k: None
        with self.assertRaises(OperatorError):
            op._click_visual(st.workspace, "Google sonucu", False)
        self.assertFalse(any(x[0] in {"click", "double"} for x in be.events))


if __name__ == "__main__":
    unittest.main()


class _NeverLLM:
    def chat(self, *a, **k):
        raise AssertionError("FAST ROUTE should not call LLM planner")
    def parse_json(self, text):
        raise AssertionError("FAST ROUTE should not parse LLM JSON")


class TestVisibleOperatorV11FastRoute(unittest.TestCase):
    def _op(self):
        class S:
            workspace = Path(tempfile.gettempdir()) / "turan_v11_fast"
            def get(self, key, default=None): return default
        class V: pass
        class B: pass
        return DesktopOperator(S(), _NeverLLM(), V(), B(), workspace=S.workspace, backend=None)

    def test_long_google_prompt_does_not_call_llm(self):
        op=self._op()
        prompt=("Google Chrome'u masaüstünden fareyle aç. Google'da RTX 5070 fiyatlarını araştır. "
                "Fareyi yavaş ve görünür şekilde hareket ettir. Arama sonuçlarından normal bir sonuca fareyle git ve tıkla. "
                "Açılan sayfayı incele, biraz aşağı kaydır ve kısa bir özet çıkar.")
        plan=op.plan(prompt)
        self.assertEqual(plan[0]["action"], "web_research")
        self.assertEqual(plan[0]["query"], "RTX 5070 fiyatlarını")
        self.assertFalse(any(x.get("action") == "open_app" and x.get("name") == "Google Chrome" for x in plan))

    def test_steam_short_command_fast_route(self):
        op=self._op(); self.assertEqual(op.plan("Steam'i aç."), [{"action":"open_app","name":"Steam"}])
