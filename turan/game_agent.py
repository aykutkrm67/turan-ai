from __future__ import annotations

import time
from pathlib import Path


class GameAgent:
    """Opt-in desktop/game input controller, disabled by default.

    It intentionally has no anti-cheat bypass, process injection, memory reading,
    hidden input or online-game automation helpers. It only emits normal visible
    keyboard/mouse events after an explicit allowlist check.
    """
    SAFE_KEYS = {"w","a","s","d","space","shift","ctrl","alt","esc","enter","tab","up","down","left","right","e","f","q","r","1","2","3","4","5"}

    def __init__(self, enabled: bool = False, allow_online: bool = False, allowed_processes=None):
        self.enabled = enabled
        self.allow_online = allow_online
        self.allowed_processes = {str(x).lower() for x in (allowed_processes or [])}
        self.session_process = None

    def start_session(self, process_name: str, *, online: bool = False):
        if not self.enabled:
            raise RuntimeError("Game Agent devre dışı.")
        pn = (process_name or "").lower().strip()
        if pn not in self.allowed_processes:
            raise RuntimeError("Oyun/process allowlist içinde değil.")
        if online and not self.allow_online:
            raise RuntimeError("Online oyun otomasyonu kapalı. Oyun kuralları/anti-cheat nedeniyle varsayılan olarak izin verilmez.")
        self.session_process = pn
        return {"ok": True, "process": pn, "online": online}

    def _pyautogui(self):
        if not self.session_process:
            raise RuntimeError("Aktif oyun oturumu yok.")
        try:
            import pyautogui
            pyautogui.FAILSAFE = True
            pyautogui.PAUSE = 0.04
            return pyautogui
        except Exception as exc:
            raise RuntimeError("pyautogui bulunamadı.") from exc

    def press(self, key: str, duration: float = 0.05):
        key = key.lower()
        if key not in self.SAFE_KEYS:
            raise RuntimeError("Bu tuşa Game Agent allowlist içinde izin yok.")
        p = self._pyautogui()
        p.keyDown(key); time.sleep(max(0.02, min(float(duration), 2.0))); p.keyUp(key)

    def move_mouse(self, dx: int, dy: int, duration: float = 0.1):
        p = self._pyautogui()
        p.moveRel(max(-700,min(700,int(dx))), max(-700,min(700,int(dy))), duration=max(0.02,min(float(duration),1.0)))

    def click(self, button: str = "left"):
        if button not in {"left","right"}:
            raise RuntimeError("Yalnızca left/right click izinli.")
        self._pyautogui().click(button=button)
