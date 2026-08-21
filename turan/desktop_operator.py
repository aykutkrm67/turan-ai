from __future__ import annotations

import json
import os
import re
import difflib
import shutil
import socket
import subprocess
import time
import urllib.parse
from pathlib import Path
from typing import Any

from .deep_research import DeepResearchEngine
from .system_doctor import SystemDoctor
from .software_agent import SoftwareAgent
from .autonomy_core import AutonomyResolver
from .mission_engine import MissionEngine
from .mission_controller2 import UnifiedMissionController
from .windows_intelligence import WindowsIntelligence


class OperatorError(RuntimeError):
    pass


class PyAutoGuiBackend:
    """Visible local desktop input backend. No hidden injection or shell."""

    def _p(self):
        try:
            import pyautogui
        except Exception as exc:
            raise OperatorError("PyAutoGUI bulunamadı.") from exc
        pyautogui.FAILSAFE = True
        return pyautogui

    def size(self):
        p = self._p(); s = p.size(); return int(s.width), int(s.height)

    def position(self):
        p = self._p(); q = p.position(); return int(q.x), int(q.y)

    def move_to(self, x: int, y: int, duration: float = 2.20):
        """Move the real Windows pointer slowly enough to be human-observable."""
        p = self._p()
        sx, sy = p.position()
        tx, ty = int(x), int(y)
        dist = ((tx - sx) ** 2 + (ty - sy) ** 2) ** 0.5
        total = max(1.10, min(float(duration), 5.0))
        steps = max(8, min(30, int(dist / 70) + 8))
        for i in range(1, steps + 1):
            t = i / steps
            e = t * t * (3.0 - 2.0 * t)
            nx = int(round(sx + (tx - sx) * e))
            ny = int(round(sy + (ty - sy) * e))
            p.moveTo(nx, ny, duration=max(.015, total / steps))

    def click(self, x: int | None = None, y: int | None = None, button: str = "left"):
        p = self._p(); p.click(x=x, y=y, button=button)

    def double_click(self, x: int | None = None, y: int | None = None, button: str = "left"):
        p = self._p(); p.doubleClick(x=x, y=y, interval=.12, button=button)

    def hotkey(self, *keys: str):
        self._p().hotkey(*keys)

    def press(self, key: str):
        self._p().press(key)

    def type_text(self, text: str):
        # Clipboard paste handles Turkish characters more reliably than write().
        try:
            import pyperclip
            old = None
            try: old = pyperclip.paste()
            except Exception: pass
            pyperclip.copy(str(text))
            self.hotkey("ctrl", "v")
            if old is not None:
                time.sleep(.05)
                try: pyperclip.copy(old)
                except Exception: pass
        except Exception:
            self._p().write(str(text), interval=.02)

    def scroll(self, amount: int):
        self._p().scroll(int(amount))

    def start_menu_open(self, name: str):
        self.press("win")
        time.sleep(.55)
        self.type_text(name)
        time.sleep(.85)
        self.press("enter")


class DesktopOperator:
    """Local natural-language desktop operator with bounded capabilities.

    Supported scope: visible desktop, common app launch, safe UI click/type,
    user Desktop/Documents/Downloads/workspace inspection, visible Google search,
    background web reading for summaries, and low-risk system diagnostics/fixes.

    Deliberately excluded: arbitrary shell/CMD/PowerShell, registry edits, UAC,
    admin escalation, driver/service changes, format/reset/uninstall, credential
    entry, security-control disabling, and unrestricted filesystem mutation.
    """

    ACTIONS = {
        "observe", "open_app", "open_path", "list_files", "find_files", "analyze_files",
        "read_text_file", "web_search", "web_research", "deep_research", "click_visual", "double_click_visual",
        "type_text", "hotkey", "wait", "system_diagnose", "system_doctor", "open_settings", "safe_fix", "ui_goal",
        "environment_scan", "software_prepare", "research_app_usage", "human_ui_goal",
        "visible_create_folder", "visible_vscode_write_file", "visible_notepad_write_file", "verify_text_file",
        "type_in_app", "verify_app_text",
    }
    HOTKEYS = {
        ("ctrl", "l"), ("ctrl", "t"), ("ctrl", "w"), ("ctrl", "f"), ("ctrl", "a"),
        ("ctrl", "c"), ("ctrl", "v"), ("ctrl", "n"), ("ctrl", "s"), ("ctrl", "o"),
        ("ctrl", "shift", "n"), ("alt", "f4"), ("win", "d"), ("alt", "tab"),
    }
    SAFE_PRESS_KEYS = {
        "enter", "tab", "esc", "escape", "space", "up", "down", "left", "right",
        "home", "end", "pageup", "pagedown", "backspace", "f5",
    }
    SAFE_TEXT_EXTS = {".txt", ".md", ".json", ".csv", ".py", ".js", ".html", ".css", ".log", ".ini", ".cfg", ".yaml", ".yml"}
    DANGEROUS_UI = (
        "format", "biçimlendir", "bicimlendir", "sıfırla", "sifirla", "reset this pc", "factory reset",
        "uninstall", "kaldır", "kaldir", "delete account", "hesabı sil", "hesabi sil", "antivirüs", "antivirus",
        "firewall kapat", "güvenlik duvarını kapat", "guvenlik duvarini kapat", "güvenliği kapat", "guvenligi kapat",
        "windows güvenliğini", "windows guvenligini", "disable security", "registry",
        "regedit", "uac", "administrator", "yönetici olarak", "yonetici olarak", "parola", "password", "pin gir",
    )

    APP_ALIASES = {
        "chrome": "Google Chrome", "google chrome": "Google Chrome", "crome": "Google Chrome", "krom": "Google Chrome",
        "edge": "Microsoft Edge", "microsoft edge": "Microsoft Edge",
        "notepad": "Not Defteri", "not defteri": "Not Defteri", "not defterini": "Not Defteri",
        "explorer": "Dosya Gezgini", "dosya gezgini": "Dosya Gezgini", "dosya gezginini": "Dosya Gezgini",
        "ayarlar": "Ayarlar", "settings": "Ayarlar", "hesap makinesi": "Hesap Makinesi", "calculator": "Hesap Makinesi",
        "steam": "Steam", "vscode": "Visual Studio Code", "visual studio code": "Visual Studio Code",
        "discord": "Discord", "spotify": "Spotify", "obs": "OBS Studio", "obs studio": "OBS Studio",
        "epic": "Epic Games Launcher", "epic games": "Epic Games Launcher", "epic games launcher": "Epic Games Launcher",
        "whatsapp": "WhatsApp", "kick": "Kick",
    }

    APP_PROCESS_NAMES = {
        "Google Chrome": {"chrome.exe"},
        "Microsoft Edge": {"msedge.exe"},
        "Steam": {"steam.exe", "steamwebhelper.exe"},
        "Discord": {"discord.exe", "update.exe"},
        "Spotify": {"spotify.exe"},
        "Visual Studio Code": {"code.exe"},
        "OBS Studio": {"obs64.exe"},
        "Epic Games Launcher": {"epicgameslauncher.exe"},
        "WhatsApp": {"whatsapp.exe"},
        "Not Defteri": {"notepad.exe"},
        "Dosya Gezgini": {"explorer.exe"},
    }

    def __init__(self, settings, llm, vision, browser, audit=None, workspace: Path | None = None, backend=None):
        self.settings = settings
        self.llm = llm
        self.vision = vision
        self.browser = browser
        self.audit = audit
        self.workspace = Path(workspace or getattr(settings, "workspace", Path.cwd())).resolve()
        self.backend = backend or PyAutoGuiBackend()
        self.max_actions = int(self._get("features.desktop_operator.max_actions", 32))
        self.max_ui_steps = int(self._get("features.desktop_operator.max_ui_steps", 10))
        self.visible_mode = bool(self._get("features.desktop_operator.visible_mode", True))
        self.mouse_duration = float(self._get("features.desktop_operator.mouse_duration", 2.20))
        self.visible_step_wait = float(self._get("features.desktop_operator.visible_step_wait", 1.10))
        self.visible_result_clicks = max(1, min(int(self._get("features.desktop_operator.visible_result_clicks", 1)), 2))
        self.hover_before_click = float(self._get("features.desktop_operator.hover_before_click", 0.65))
        self.prefer_uia = bool(self._get("features.desktop_operator.prefer_uia", True))
        self.require_click_verification = bool(self._get("features.desktop_operator.require_click_verification", True))
        self.app_focus_timeout = max(2.0, min(float(self._get("features.desktop_operator.app_focus_timeout", 8.0)), 20.0))
        self.browser_load_wait = max(1.0, min(float(self._get("features.desktop_operator.browser_load_wait", 3.0)), 10.0))
        self.deep_research = DeepResearchEngine(browser, llm, settings)
        self.system_doctor = SystemDoctor(settings, llm)
        self.software_agent = SoftwareAgent(settings)
        self.mission2 = UnifiedMissionController(settings, llm)
        self.windows_intel = WindowsIntelligence()

    def _get(self, key: str, default=None):
        try: return self.settings.get(key, default)
        except Exception: return default

    @staticmethod
    def _normalize_prompt(prompt: str) -> str:
        p = (prompt or "").lower().replace("’", "'")
        p = re.sub(r"\binternet\s+ten\b", "internetten", p)
        p = re.sub(r"\bgoogle\s+dan\b", "google dan", p)
        p = re.sub(r"\bgoogle\s+da\b", "google da", p)
        p = re.sub(r"\s+", " ", p).strip()
        return p

    @staticmethod
    def should_handle(prompt: str) -> bool:
        """Route natural local-computer requests to the visible operator.

        V16 intentionally accepts a broad user-session vocabulary. Turan is a
        local PC operator in this profile, so a natural imperative should not
        fall back to the project planner merely because the exact sentence was
        not pre-programmed. Critical/admin operations are still blocked later
        by policy and approval gates.
        """
        p = DesktopOperator._normalize_prompt(prompt)
        if not p:
            return False
        # Preserve the dedicated Builder/Project pipeline for pure software
        # creation prompts unless the user explicitly asks to drive a desktop
        # application (for example VS Code) visibly.
        dev_markers = (
            "web uygulaması oluştur", "web uygulamasi olustur", "site oluştur", "site olustur",
            "html", "css", "javascript", "responsive", "localstorage", "api yaz", "kodla",
            "proje oluştur", "proje olustur", "uygulama geliştir", "uygulama gelistir",
        )
        explicit_desktop_dev = any(x in p for x in ("visual studio code", "vscode", "masaüst", "masa ust", "not defteri", "pycharm", "terminali aç", "terminali ac"))
        if any(x in p for x in dev_markers) and not explicit_desktop_dev:
            return False
        strong = (
            "masaüst", "masa ust", "desktop", "bilgisayar", "windows", "ayarlar", "settings",
            "google chrome", "chrome", "edge", "steam", "vscode", "visual studio code",
            "program", "uygulama", "dosya", "klasör", "klasor", "indirilenler", "downloads",
            "internet", "google", "webden", "web'den", "tarayıcı", "tarayici",
            "mikrofon", "kamera", "wifi", "wi-fi", "bluetooth", "bildirim", "konum", "gizlilik",
            "cpu", "ram", "disk", "dns", "ağ", "ag", "sistem", "görev çubuğu", "gorev cubugu",
            "kurulu mu", "kuruluysa", "kurulu değilse", "kurulu degilse",
            "nasıl çalışıyor", "nasil calisiyor", "nasıl kullanılır", "nasil kullanilir",
        )
        if any(x in p for x in strong):
            return True

        # Broad visible-user-session imperatives. This captures instructions
        # such as "şuraya gir, bunu bul, seçeneği aç, sonra kaydet" without
        # requiring one hard-coded phrase per Windows screen/app.
        verbs = (
            " aç", "aç ", " ac", "ac ", "kapat", "başlat", "baslat", "çalıştır", "calistir",
            "bul", "ara", "araştır", "arastir", "incele", "kontrol et", "analiz et", "göster", "goster",
            "tıkla", "tikla", "seç", "sec", "gir", "yaz", "kaydet", "oluştur", "olustur",
            "değiştir", "degistir", "düzelt", "duzelt", "indir", "yükle", "yukle", "kur",
            "karşılaştır", "karsilastir", "özetle", "ozetle", "etkinleştir", "etkinlestir",
        )
        if any(v in p for v in verbs):
            # Avoid stealing a pure conversational request that merely uses a
            # verb metaphorically. Short/medium imperative PC-agent prompts are
            # expected to be handled here.
            return len(p) <= 4000
        return False

    @staticmethod
    def _extract_generic_app_name(prompt: str) -> str:
        raw = re.sub(r"\s+", " ", (prompt or "").strip())
        # Natural Turkish forms:
        # "WinRAR'ı aç", "masaüstünde WinRAR'ı bul ve aç",
        # "NVIDIA uygulamasını aç", "şu programı değil Discord'u aç".
        patterns = (
            r"(?i)^\s*(?:masa\s*üst(?:ü|u)(?:nde)?\s+)?(.+?)\s+(?:programını|programini|uygulamasını|uygulamasini)?\s*(?:bul(?:up)?\s*)?(?:ve\s*)?(?:aç|ac|başlat|baslat)\s*[.!?]*$",
            r"(?i)^\s*(.+?)['’](?:ı|i|u|ü|yi|yı|yu|yü|ni|nı|nu|nü)\s+(?:bul(?:up)?\s*)?(?:ve\s*)?(?:aç|ac|başlat|baslat)\s*[.!?]*$",
            r"(?i)^\s*(.+?)\s+(?:aç|ac|başlat|baslat)\s*[.!?]*$",
        )
        for pat in patterns:
            m = re.search(pat, raw)
            if not m:
                continue
            name = m.group(1).strip(" .,:;!?")
            name = re.sub(r"(?i)^(?:masa\s*üst(?:ü|u)(?:nde)?|desktop(?:ta|te)?|ekranda)\s+", "", name).strip()
            name = re.sub(r"(?i)\s+(?:programını|programini|uygulamasını|uygulamasini)$", "", name).strip()
            name = re.sub(r"(?i)['’](?:ı|i|u|ü|yi|yı|yu|yü|ni|nı|nu|nü)$", "", name).strip()
            if 1 < len(name) <= 100:
                return name
        return ""

    @staticmethod
    def _extract_software_name(prompt: str) -> str:
        raw = re.sub(r"\s+", " ", str(prompt or "").strip())
        # Natural local-first checks such as:
        # "VLC bilgisayarımda kurulu mu kontrol et. ... kurulu değilse ... indir"
        # The product name is the first phrase before the installed-state check.
        installed_patterns = (
            r"(?i)^\s*(.{2,100}?)\s+(?:bilgisayar(?:ımda|imda|da|de)|windows(?:'ta|ta|da)?)\s+kurulu\s+mu\b",
            r"(?i)^\s*(.{2,100}?)\s+kurulu\s+mu\b",
        )
        for pat in installed_patterns:
            m = re.search(pat, raw)
            if m:
                name = m.group(1).strip(" .,:;!?")
                name = re.sub(r"(?i)^(?:bana|bilgisayara|bilgisayarıma|bilgisayarima|windows'a|windowsa)\s+", "", name).strip()
                if 1 < len(name) <= 100:
                    return name
        patterns = (
            r"(?i)^\s*(.+?)\s+(?:programını|programini|uygulamasını|uygulamasini)\s+(?:bul(?:up)?\s*)?(?:ve\s*)?(?:indir|yükle|yukle|kur)(?:\s+ve\s+kur)?\s*[.!?]*$",
            r"(?i)^\s*(.+?)['’](?:ı|i|u|ü|yi|yı|yu|yü|ni|nı|nu|nü)\s+(?:bul(?:up)?\s*)?(?:ve\s*)?(?:indir|yükle|yukle|kur)(?:\s+ve\s+kur)?\s*[.!?]*$",
            r"(?i)^\s*(.+?)\s+(?:indir|yükle|yukle|kur)(?:\s+ve\s+kur)?\s*[.!?]*$",
        )
        for pat in patterns:
            m = re.search(pat, raw)
            if not m:
                continue
            name = m.group(1).strip(" .,:;!?")
            name = re.sub(r"(?i)^(?:bana|bilgisayara|bilgisayarıma|bilgisayarima|windows'a|windowsa)\s+", "", name).strip()
            name = re.sub(r"(?i)\s+(?:programını|programini|uygulamasını|uygulamasini)$", "", name).strip()
            name = re.sub(r"(?i)['’](?:ı|i|u|ü|yi|yı|yu|yü|ni|nı|nu|nü)$", "", name).strip()
            if 1 < len(name) <= 100:
                return name
        return ""

    @staticmethod
    def _extract_usage_app_name(prompt: str) -> str:
        raw = re.sub(r"\s+", " ", str(prompt or "").strip())
        patterns = (
            r"(?i)^\s*(.+?)\s+(?:programı|programi|uygulaması|uygulamasi)\s+nasıl\s+(?:çalışıyor|calisiyor|kullanılır|kullanilir)",
            r"(?i)^\s*(.+?)\s+nasıl\s+(?:çalışıyor|calisiyor|kullanılır|kullanilir)",
            r"(?i)^\s*(.+?)['’](?:ı|i|u|ü|yi|yı|yu|yü)\s+nasıl\s+(?:kullanırım|kullanirim|kullanacağım|kullanacagim)",
        )
        for pat in patterns:
            m = re.search(pat, raw)
            if m:
                name = m.group(1).strip(" .,:;!?")
                if 1 < len(name) <= 100:
                    return name
        return ""

    def allowed_roots(self) -> dict[str, Path]:
        home = Path.home()
        roots = {"workspace": self.workspace}
        candidates = {
            "desktop": home / "Desktop", "documents": home / "Documents", "downloads": home / "Downloads",
            "onedrive_desktop": home / "OneDrive" / "Desktop", "onedrive_documents": home / "OneDrive" / "Documents",
        }
        for k, p in candidates.items():
            if p.exists(): roots[k] = p.resolve()
        return roots

    def _root_alias(self, text: str | None) -> Path:
        key = (text or "desktop").strip().lower()
        aliases = {"masaüstü":"desktop", "masaustu":"desktop", "masa üstü":"desktop", "belgeler":"documents", "indirilenler":"downloads"}
        key = aliases.get(key, key)
        roots = self.allowed_roots()
        if key in roots: return roots[key]
        return roots.get("desktop", self.workspace)

    def _safe_path(self, raw: str) -> Path:
        raw = str(raw or "").strip().strip('"')
        alias_key = raw.lower()
        if alias_key in {"desktop","masaüstü","masaustu","masa üstü","documents","belgeler","downloads","indirilenler","workspace"}:
            return self._root_alias(alias_key)
        p = Path(raw).expanduser()
        if p.is_absolute():
            q = p.resolve()
            if any(q == r or r in q.parents for r in self.allowed_roots().values()): return q
            raise OperatorError("Dosya yolu izinli kullanıcı klasörleri dışında.")
        # Relative name: search allowed roots deterministically.
        for root in self.allowed_roots().values():
            q = (root / p).resolve()
            if q.exists() and (q == root or root in q.parents): return q
        raise OperatorError(f"Dosya/klasör bulunamadı: {raw}")

    @staticmethod
    def _looks_risky(text: str) -> bool:
        p = (text or "").lower()
        return any(x in p for x in DesktopOperator.DANGEROUS_UI)

    def _known_app_path(self, canonical: str) -> Path | None:
        if os.name != "nt": return None
        env = os.environ
        pf = Path(env.get("ProgramFiles", r"C:\Program Files"))
        pfx = Path(env.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
        local = Path(env.get("LOCALAPPDATA", str(Path.home() / "AppData/Local")))
        table = {
            "Google Chrome": [pf/"Google/Chrome/Application/chrome.exe", pfx/"Google/Chrome/Application/chrome.exe", local/"Google/Chrome/Application/chrome.exe"],
            "Microsoft Edge": [pf/"Microsoft/Edge/Application/msedge.exe", pfx/"Microsoft/Edge/Application/msedge.exe"],
            "Steam": [pfx/"Steam/steam.exe", pf/"Steam/steam.exe"],
            "Visual Studio Code": [local/"Programs/Microsoft VS Code/Code.exe", pf/"Microsoft VS Code/Code.exe"],
            "Discord": [local/"Discord/Update.exe"],
            "Spotify": [local/"Microsoft/WindowsApps/Spotify.exe", local/"Spotify/Spotify.exe"],
            "OBS Studio": [pf/"obs-studio/bin/64bit/obs64.exe", pfx/"obs-studio/bin/64bit/obs64.exe"],
            "Epic Games Launcher": [pfx/"Epic Games/Launcher/Portal/Binaries/Win64/EpicGamesLauncher.exe", pf/"Epic Games/Launcher/Portal/Binaries/Win64/EpicGamesLauncher.exe"],
            "WhatsApp": [local/"WhatsApp/WhatsApp.exe"],
            "Not Defteri": [Path(env.get("WINDIR", r"C:\Windows"))/"System32/notepad.exe"],
            "Dosya Gezgini": [Path(env.get("WINDIR", r"C:\Windows"))/"explorer.exe"],
        }
        for p in table.get(canonical, []):
            if p.exists(): return p.resolve()
        return None

    def _canonical_app(self, name: str) -> str:
        n = (name or "").strip().lower()
        for alias, canonical in sorted(self.APP_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
            if alias == n or alias in n: return canonical
        return (name or "").strip()[:80]

    def _app_catalog(self) -> list[dict]:
        """Build a read-only catalog of visible Desktop and Start-menu apps.

        This is what lets Turan understand arbitrary installed app names rather
        than only the hard-coded alias table. No registry writes or shell are
        used; only shortcut/file names are inspected.
        """
        roots: list[tuple[str, Path]] = []
        home = Path.home()
        roots += [("desktop", home / "Desktop"), ("desktop", home / "OneDrive" / "Desktop")]
        if os.name == "nt":
            public = Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop"
            appdata = Path(os.environ.get("APPDATA", str(home / "AppData/Roaming"))) / "Microsoft/Windows/Start Menu/Programs"
            programdata = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Microsoft/Windows/Start Menu/Programs"
            roots += [("desktop", public), ("start_menu", appdata), ("start_menu", programdata)]
        rows: list[dict] = []
        seen: set[tuple[str, str]] = set()
        for source, root in roots:
            if not root.exists():
                continue
            try:
                it = root.rglob("*")
                for item in it:
                    try:
                        if not item.is_file() or item.suffix.lower() not in {".lnk", ".url", ".exe"}:
                            continue
                        label = item.stem.strip()
                        norm = self._norm_label(label)
                        if len(norm) < 2:
                            continue
                        key = (source, norm)
                        if key in seen:
                            continue
                        seen.add(key)
                        rows.append({"label": label, "norm": norm, "path": str(item), "source": source})
                        if len(rows) >= 2500:
                            return rows
                    except Exception:
                        continue
            except Exception:
                continue
        return rows

    @staticmethod
    def _fuzzy_app_choice(requested: str, labels: list[str]) -> str:
        wanted = DesktopOperator._norm_label(requested)
        if not wanted or not labels:
            return ""
        scored = []
        wt = set(wanted.split())
        for label in labels:
            norm = DesktopOperator._norm_label(label)
            if not norm:
                continue
            if norm == wanted:
                return label
            lt = set(norm.split())
            token_score = (len(wt & lt) / max(1, len(wt | lt))) if (wt or lt) else 0.0
            seq = difflib.SequenceMatcher(None, wanted, norm).ratio()
            contains = 1.0 if wanted in norm or norm in wanted else 0.0
            score = max(seq, token_score * .90 + contains * .20)
            scored.append((score, label))
        scored.sort(key=lambda x: x[0], reverse=True)
        if not scored:
            return ""
        # Conservative enough to avoid opening a random similarly named app,
        # permissive enough for common spelling mistakes such as "crome".
        return scored[0][1] if scored[0][0] >= .62 else ""

    def _resolve_app_name(self, requested: str) -> dict:
        requested = (requested or "").strip()[:100]
        known = self._canonical_app(requested)
        # A real alias match should win immediately.
        if known != requested or self._norm_label(requested) in {self._norm_label(x) for x in self.APP_ALIASES}:
            return {"requested": requested, "name": known, "source": "alias", "catalog": None}
        catalog = self._app_catalog()
        choice = self._fuzzy_app_choice(requested, [r["label"] for r in catalog])
        if choice:
            row = next((r for r in catalog if r["label"] == choice), None)
            return {"requested": requested, "name": choice, "source": (row or {}).get("source", "catalog"), "catalog": row}
        return {"requested": requested, "name": requested, "source": "start_search", "catalog": None}

    def _foreground_handle(self) -> int:
        if os.name != "nt":
            return 0
        try:
            import ctypes
            return int(ctypes.windll.user32.GetForegroundWindow())
        except Exception:
            return 0

    def _wait_for_new_foreground(self, previous_hwnd: int, timeout: float | None = None) -> dict | None:
        if os.name != "nt" or not self.prefer_uia:
            return None
        deadline = time.time() + float(timeout or self.app_focus_timeout)
        while time.time() < deadline:
            try:
                from pywinauto import Desktop
                hwnd = self._foreground_handle()
                if hwnd and hwnd != int(previous_hwnd or 0):
                    win = Desktop(backend="uia").window(handle=hwnd)
                    cls = self._window_class(win).lower()
                    title = self._window_title(win)
                    rect = win.rectangle()
                    # Reject desktop/taskbar/shell surfaces. Accept a real new
                    # top-level application even if its title differs from the
                    # shortcut name (common for launchers and games).
                    if cls not in {"progman", "workerw", "shell_traywnd"} and rect.width() >= 160 and rect.height() >= 100 and title:
                        meta = self._window_meta(win)
                        meta["foreground"] = True
                        return meta
            except Exception:
                pass
            time.sleep(.18)
        return None

    @staticmethod
    def _norm_label(text: str) -> str:
        s = (text or "").lower().replace("ı", "i").replace("İ", "i")
        s = re.sub(r"[^a-z0-9çğıöşü ]+", " ", s)
        return re.sub(r"\s+", " ", s).strip()

    def _uia_window(self):
        if os.name != "nt" or not self.prefer_uia:
            return None
        try:
            import ctypes
            from pywinauto import Desktop
            hwnd = int(ctypes.windll.user32.GetForegroundWindow())
            if not hwnd:
                return None
            return Desktop(backend="uia").window(handle=hwnd)
        except Exception:
            return None

    def _uia_find_center(self, target: str, *, desktop_only: bool = False, control_types: tuple[str, ...] = ()) -> dict | None:
        if os.name != "nt" or not self.prefer_uia:
            return None
        try:
            from pywinauto import Desktop
        except Exception:
            return None
        wanted = self._norm_label(target)
        stop = {
            "windows", "masaustundeki", "masaustu", "uygulama", "uygulamasi",
            "kisayol", "simgesi", "arama", "sonucu", "sonuclarindaki", "normal",
            "baglantisi", "baslikli", "ilk", "adres", "cubugu",
        }
        tokens = [t for t in wanted.split() if len(t) >= 3 and t not in stop]
        try:
            desk = Desktop(backend="uia")
            roots = []
            if desktop_only:
                for w in desk.windows():
                    try:
                        cls = str(getattr(w.element_info, "class_name", "") or "")
                        title = str(w.window_text() or "")
                        if cls in {"Progman", "WorkerW"} or title == "Program Manager":
                            roots.append(w)
                    except Exception:
                        continue
            else:
                active = self._uia_window()
                if active is not None:
                    roots.append(active)
                if not roots:
                    roots = list(desk.windows())[:12]
            best = None
            best_score = -1
            for root in roots:
                try:
                    descendants = root.descendants()
                except Exception:
                    continue
                for el in descendants[:2500]:
                    try:
                        ctype = str(getattr(el.element_info, "control_type", "") or "")
                        if control_types and ctype not in control_types:
                            continue
                        name = str(el.window_text() or getattr(el.element_info, "name", "") or "")
                        if not name:
                            continue
                        n = self._norm_label(name)
                        if not n:
                            continue
                        score = 0
                        if wanted and (wanted in n or n in wanted):
                            score += 100
                        score += sum(12 for t in tokens if t in n)
                        if desktop_only and ctype == "ListItem":
                            score += 20
                        if ctype in {"Hyperlink", "Button", "Edit", "ListItem", "Text"}:
                            score += 4
                        if score <= best_score:
                            continue
                        rect = el.rectangle()
                        if rect.width() < 8 or rect.height() < 8:
                            continue
                        x = int((rect.left + rect.right) / 2)
                        y = int((rect.top + rect.bottom) / 2)
                        if x < 0 or y < 0:
                            continue
                        best = {"x": x, "y": y, "name": name, "control_type": ctype, "score": score, "method": "uia"}
                        best_score = score
                    except Exception:
                        continue
            if best and best_score >= (32 if tokens else 80):
                return best
        except Exception:
            return None
        return None

    def _uia_find_edit_center(self, *, search_box: bool = False) -> dict | None:
        if os.name != "nt" or not self.prefer_uia:
            return None
        active = self._uia_window()
        if active is None:
            return None
        preferred = ("ara", "search", "adres", "address", "omnibox")
        try:
            edits = active.descendants(control_type="Edit")
        except Exception:
            edits = []
        best = None
        for el in edits:
            try:
                name = str(el.window_text() or getattr(el.element_info, "name", "") or "")
                n = self._norm_label(name)
                rect = el.rectangle()
                if rect.width() < 80 or rect.height() < 15:
                    continue
                score = 0
                if any(k in n for k in preferred):
                    score += 50
                if search_box and rect.top > 70:
                    score += 20
                if not search_box and rect.top < 140:
                    score += 20
                if best is None or score > best["score"]:
                    best = {
                        "x": int((rect.left + rect.right) / 2),
                        "y": int((rect.top + rect.bottom) / 2),
                        "name": name,
                        "control_type": "Edit",
                        "score": score,
                        "method": "uia_edit",
                    }
            except Exception:
                continue
        return best

    @staticmethod
    def _window_handle(win) -> int:
        try:
            return int(getattr(win, "handle"))
        except Exception:
            try:
                return int(getattr(win.element_info, "handle", 0) or 0)
            except Exception:
                return 0

    @staticmethod
    def _window_title(win) -> str:
        try:
            return str(win.window_text() or "")
        except Exception:
            try:
                return str(getattr(win.element_info, "name", "") or "")
            except Exception:
                return ""

    @staticmethod
    def _window_class(win) -> str:
        try:
            return str(getattr(win.element_info, "class_name", "") or "")
        except Exception:
            return ""

    @staticmethod
    def _window_pid(win) -> int:
        try:
            return int(getattr(win.element_info, "process_id", 0) or 0)
        except Exception:
            try:
                return int(win.process_id())
            except Exception:
                return 0

    def _window_process_name(self, win) -> str:
        pid = self._window_pid(win)
        if not pid:
            return ""
        try:
            import psutil
            return str(psutil.Process(pid).name() or "").lower()
        except Exception:
            return ""

    def _window_matches_app(self, win, canonical: str) -> bool:
        title = self._norm_label(self._window_title(win))
        cls = self._window_class(win).lower()
        proc = self._window_process_name(win)
        expected = self.APP_PROCESS_NAMES.get(canonical, set())
        if proc and proc in expected:
            # Chrome owns several background/tool windows. Require either a
            # browser-style top window or a meaningful title.
            if canonical == "Google Chrome":
                return cls.startswith("chrome_widgetwin") or "google chrome" in title or bool(title)
            return True
        if canonical == "Google Chrome" and (cls.startswith("chrome_widgetwin") or "google chrome" in title):
            return True
        if canonical == "Microsoft Edge" and ("edge" in title or "chrome_widgetwin" in cls and proc == "msedge.exe"):
            return True
        c = self._norm_label(canonical)
        return bool(c and title and (c in title or title in c))

    def _window_meta(self, win) -> dict:
        try:
            rect = win.rectangle()
            rect_data = {"left": int(rect.left), "top": int(rect.top), "right": int(rect.right), "bottom": int(rect.bottom)}
        except Exception:
            rect_data = {}
        return {
            "handle": self._window_handle(win),
            "pid": self._window_pid(win),
            "process": self._window_process_name(win),
            "title": self._window_title(win),
            "class_name": self._window_class(win),
            "rect": rect_data,
        }

    def _find_app_window(self, canonical: str):
        if os.name != "nt" or not self.prefer_uia:
            return None
        try:
            from pywinauto import Desktop
            wins = Desktop(backend="uia").windows()
        except Exception:
            return None
        best = None
        best_score = -10**9
        for win in wins:
            try:
                if not self._window_matches_app(win, canonical):
                    continue
                title = self._window_title(win)
                rect = win.rectangle()
                if rect.width() < 120 or rect.height() < 80:
                    continue
                score = 0
                try:
                    if win.is_visible():
                        score += 40
                except Exception:
                    pass
                try:
                    if not win.is_minimized():
                        score += 30
                except Exception:
                    score += 10
                if title:
                    score += 20
                if canonical.lower() in title.lower():
                    score += 30
                if self._window_class(win).lower().startswith("chrome_widgetwin"):
                    score += 12
                if score > best_score:
                    best, best_score = win, score
            except Exception:
                continue
        return best

    def _foreground_matches(self, canonical: str) -> bool:
        if os.name != "nt":
            return True
        try:
            import ctypes
            from pywinauto import Desktop
            hwnd = int(ctypes.windll.user32.GetForegroundWindow())
            if not hwnd:
                return False
            win = Desktop(backend="uia").window(handle=hwnd)
            return self._window_matches_app(win, canonical)
        except Exception:
            return False

    def _activate_window(self, win, canonical: str) -> bool:
        if win is None:
            return False
        try:
            try:
                if win.is_minimized():
                    win.restore()
            except Exception:
                try:
                    win.restore()
                except Exception:
                    pass
            try:
                win.set_focus()
            except Exception:
                pass
            time.sleep(.25)
            if self._foreground_matches(canonical):
                return True

            # Windows sometimes rejects SetForegroundWindow from a background
            # process. A visible click on the target title area is a safe,
            # human-observable fallback.
            try:
                rect = win.rectangle()
                x = int((rect.left + rect.right) / 2)
                y = int(rect.top + min(18, max(8, rect.height() * .02)))
                self.backend.move_to(x, y, min(self.mouse_duration, .75))
                self.backend.click(x, y)
                time.sleep(.25)
            except Exception:
                pass
            return self._foreground_matches(canonical)
        except Exception:
            return False

    def _wait_for_app_foreground(self, canonical: str, timeout: float | None = None) -> dict | None:
        deadline = time.monotonic() + float(timeout or self.app_focus_timeout)
        last = None
        while time.monotonic() < deadline:
            win = self._find_app_window(canonical)
            if win is not None:
                last = win
                if self._activate_window(win, canonical):
                    meta = self._window_meta(win)
                    meta["foreground"] = True
                    return meta
            time.sleep(.20)
        if last is not None:
            meta = self._window_meta(last)
            meta["foreground"] = False
            return None
        return None

    def _process_running(self, canonical: str) -> bool:
        names = self.APP_PROCESS_NAMES.get(canonical, set())
        if not names:
            return True
        try:
            import psutil
            for proc in psutil.process_iter(["name"]):
                if str(proc.info.get("name") or "").lower() in names:
                    return True
        except Exception:
            return False
        return False

    def _visible_pointer_click(self, x: int, y: int, *, double: bool = False, method: str = "uia") -> dict:
        self.backend.move_to(int(x), int(y), self.mouse_duration)
        time.sleep(max(.35, self.hover_before_click))
        if double:
            self.backend.double_click(int(x), int(y))
        else:
            self.backend.click(int(x), int(y))
        time.sleep(.35)
        return {"ok": True, "x": int(x), "y": int(y), "double": bool(double), "method": method}

    def _visible_launch_app(self, canonical: str, out_dir: Path, requested: str = "") -> dict:
        trace = []
        previous_hwnd = self._foreground_handle()

        # CRITICAL V12 FIX: never press Win+D just because the process already
        # exists. Reuse and foreground the real top-level application window.
        existing = self._find_app_window(canonical)
        if existing is not None and self._activate_window(existing, canonical):
            meta = self._window_meta(existing)
            trace.append({"step": "activate_existing_window", "window": meta})
            return {
                "ok": True, "app": canonical, "method": "existing_window_visible",
                "reused_existing": True, "foreground": True, "trace": trace,
            }

        self.backend.hotkey("win", "d")
        time.sleep(max(.8, self.visible_step_wait))
        trace.append({"step": "show_desktop"})

        loc = self._uia_find_center(canonical, desktop_only=True, control_types=("ListItem",))
        if loc:
            row = self._visible_pointer_click(loc["x"], loc["y"], double=True, method="desktop_uia")
            row["locator"] = loc
            trace.append(row)
            ready = self._wait_for_app_foreground(canonical) or self._wait_for_new_foreground(previous_hwnd)
            if ready:
                return {
                    "ok": True, "app": canonical, "method": "desktop_uia_visible",
                    "reused_existing": False, "foreground": True,
                    "window": ready, "trace": trace,
                }
            trace.append({"step": "desktop_uia_window_not_ready"})

        try:
            row = self._click_visual(out_dir, f"Windows masaüstündeki {canonical} uygulama kısayol simgesi", True)
            trace.append(row)
            ready = self._wait_for_app_foreground(canonical) or self._wait_for_new_foreground(previous_hwnd)
            if ready:
                return {
                    "ok": True, "app": canonical, "method": "desktop_vision_visible",
                    "reused_existing": False, "foreground": True,
                    "window": ready, "trace": trace,
                }
            trace.append({"step": "desktop_vision_window_not_ready"})
        except Exception as exc:
            trace.append({"step": "desktop_icon_failed", "error": str(exc)})

        self.backend.press("win")
        time.sleep(.65)
        self.backend.type_text(canonical)
        time.sleep(1.0)
        loc = self._uia_find_center(canonical, control_types=("ListItem", "Text", "Button"))
        if loc:
            row = self._visible_pointer_click(loc["x"], loc["y"], double=False, method="start_uia")
            row["locator"] = loc
            trace.append(row)
        else:
            self.backend.press("enter")
            trace.append({"step": "start_menu_enter"})

        ready = self._wait_for_app_foreground(canonical) or self._wait_for_new_foreground(previous_hwnd)
        if ready:
            return {
                "ok": True, "app": canonical, "method": "start_menu_visible",
                "reused_existing": False, "foreground": True,
                "window": ready, "trace": trace,
            }
        raise OperatorError(
            f"{canonical} başlatma denendi fakat gerçek uygulama penceresi öne gelmedi. "
            "Process çalışıyor olsa bile görev başarılı sayılmadı."
        )

    def open_app(self, name: str, out_dir: Path | None = None) -> dict:
        requested = (name or "").strip()
        resolved = self._resolve_app_name(requested)
        canonical = str(resolved.get("name") or requested).strip()
        if not canonical or self._looks_risky(canonical):
            raise OperatorError("Uygulama adı güvenli değil.")
        if self.visible_mode and out_dir is not None:
            result = self._visible_launch_app(canonical, out_dir, requested=requested)
            result["resolution"] = resolved
            return result
        path = self._known_app_path(canonical)
        if path:
            proc = subprocess.Popen([str(path)], cwd=str(path.parent), shell=False)
            return {"ok": True, "app": canonical, "method": "direct", "pid": proc.pid, "path": str(path), "resolution": resolved}
        self.backend.start_menu_open(canonical)
        return {"ok": True, "app": canonical, "method": "start_menu_visible", "resolution": resolved}

    def _chrome_or_browser(self, url: str) -> dict:
        if not re.match(r"^https?://", url, re.I): raise OperatorError("Yalnızca http/https URL açılabilir.")
        chrome = self._known_app_path("Google Chrome")
        if chrome:
            proc = subprocess.Popen([str(chrome), url], cwd=str(chrome.parent), shell=False)
            return {"ok": True, "method": "chrome", "pid": proc.pid, "url": url}
        try:
            import webbrowser
            ok = bool(webbrowser.open(url, new=2))
            if ok: return {"ok": True, "method": "default_browser", "url": url}
        except Exception: pass
        # Last visible fallback: open Chrome via Start and navigate with Ctrl+L.
        self.backend.start_menu_open("Google Chrome"); time.sleep(1.2)
        self.backend.hotkey("ctrl", "l"); self.backend.type_text(url); self.backend.press("enter")
        return {"ok": True, "method": "visible_keyboard", "url": url}

    @staticmethod
    def _extract_search_query(prompt: str) -> str:
        p = (prompt or "").strip()
        # Prefer the explicit clause between Google/internet marker and the
        # research verb. This prevents long operator instructions (mouse speed,
        # click/scroll directions) from leaking into the actual Google query.
        patterns = (
            r"(?is)(?:google['’]?da|google\s+da|google['’]?dan|google\s+dan)\s+(.+?)\s+(?:araştır|arastir|ara|bak|bul)(?:[.!?,;]|$)",
            r"(?is)(?:internetten|internette|webden|web['’]?den)\s+(.+?)\s+(?:araştır|arastir|ara|bak|bul)(?:[.!?,;]|$)",
        )
        for pat in patterns:
            m = re.search(pat, p)
            if m:
                q = re.sub(r"\s+", " ", m.group(1)).strip(" .,:;-")
                if q:
                    return q[:500]
        q = re.sub(r"(?i)\b(?:google['’]?dan|google\s+dan|google['’]?da|google\s+da|internetten|internette|webden|web['’]?den)\b", " ", p)
        q = re.sub(r"(?i)\b(?:araştır|arastir|ara|bak|bul|özetle|ozetle|bana|lütfen|lutfen)\b", " ", q)
        q = re.split(r"(?i)(?:fareyi|mouse|arama sonuçlarından|arama sonuclarindan|sonuca fareyle|sayfayı incele|sayfayi incele|aşağı kaydır|asagi kaydir)", q, maxsplit=1)[0]
        q = re.sub(r"\s+", " ", q).strip(" .,:;-")
        return q[:500] or p[:500]

    def _decompose_visible_mission(self, prompt: str) -> list[dict]:
        """V18 universal mission planner.

        FAST only decomposes the objective. Execution remains visible and each
        UI milestone is independently verified by the persistent operator.
        Short compound requests are decomposed too, so "Paint aç, çiz ve
        kaydet" is not reduced to "Paint açıldı = completed".
        """
        deterministic = MissionEngine.visible_workspace_plan(prompt)
        if deterministic:
            return deterministic
        if not MissionEngine.needs_mission_controller(prompt):
            return []

        schema = (
            'Bir Windows bilgisayar operatörü için kullanıcı hedefini KÜÇÜK ve DOĞRULANABİLİR kilometre taşlarına böl. '
            'Bir programı açmak görevin sonu değilse sonraki kullanım adımlarını da üret. Bilmediğin program kullanımı için research_app_usage ekleyebilirsin. '
            'Web araştırması ayrı adım, uygulama açma ayrı adım, uygulama içindeki her önemli sonuç ayrı ui adımı olsun. '
            'Shell/CMD/PowerShell/registry/admin/UAC/parola/güvenlik kapatma/format/reset/uninstall yok. '
            'Yalnız JSON döndür: {"steps":[{'
            '"kind":"environment_scan|open_app|open_settings|web_research|deep_research|software_prepare|research_app_usage|open_path|find_files|analyze_files|ui|wait",'
            '"app":"","page":"","goal":"","success":"","query":"","path":"","root":"","seconds":1}]}. '
            'ui adımlarında goal ne yapılacağını, success ise ekranda hangi durum görülürse gerçekten tamamlandığını açıkça söylesin. '
            'Maksimum 16 adım. Kullanıcının istemediği fazladan işi ekleme.'
        )
        try:
            raw = self.llm.chat('fast', [{'role':'system','content':schema},{'role':'user','content':prompt}], json_mode=True)
            obj = self.llm.parse_json(raw)
            rows = list(obj.get('steps') or []) if isinstance(obj, dict) else []
        except Exception:
            rows = []

        actions: list[dict] = []
        for row in rows[:16]:
            if not isinstance(row, dict):
                continue
            kind = str(row.get('kind') or '').strip().lower()
            success = str(row.get('success') or '').strip()[:800]
            if kind == 'environment_scan':
                actions.append({'action':'environment_scan'})
            elif kind == 'open_app':
                app = str(row.get('app') or '').strip()[:120]
                if app and not self._looks_risky(app):
                    actions.append({'action':'open_app','name':app})
            elif kind == 'open_settings':
                page = str(row.get('page') or 'general').strip().lower()[:40]
                actions.append({'action':'open_settings','page':page})
            elif kind in {'web_research','deep_research'}:
                q = str(row.get('query') or '').strip()[:500]
                if q:
                    actions.append({'action':kind,'query':q})
            elif kind == 'software_prepare':
                app = str(row.get('app') or row.get('goal') or '').strip()[:120]
                if app and not self._looks_risky(app):
                    actions.append({'action':'software_prepare','name':app})
            elif kind == 'research_app_usage':
                app = str(row.get('app') or '').strip()[:120]
                q = str(row.get('goal') or prompt).strip()[:1800]
                if app:
                    actions.append({'action':'research_app_usage','name':app,'question':q})
            elif kind == 'open_path':
                path = str(row.get('path') or '').strip()[:500]
                if path:
                    actions.append({'action':'open_path','path':path})
            elif kind == 'find_files':
                q = str(row.get('query') or row.get('goal') or '').strip()[:300]
                if q:
                    actions.append({'action':'find_files','query':q})
            elif kind == 'analyze_files':
                root = str(row.get('root') or 'desktop').strip()[:40]
                actions.append({'action':'analyze_files','root':root})
            elif kind == 'wait':
                try:
                    sec = max(.2, min(float(row.get('seconds', 1)), 8.0))
                except Exception:
                    sec = 1.0
                actions.append({'action':'wait','seconds':sec})
            elif kind == 'ui':
                goal = str(row.get('goal') or '').strip()[:2200]
                goal = MissionEngine.goal_with_success(goal, success)[:3000]
                if goal and not self._looks_risky(goal):
                    actions.append({'action':'human_ui_goal','goal':goal})

        # FAST may occasionally emit unusable JSON. The fallback still tries to
        # map obvious clauses to real capabilities before falling back to UI.
        if len(actions) < 2:
            actions = []
            for clause in MissionEngine.fallback_clauses(prompt):
                cp = self._normalize_prompt(clause)
                if self._looks_risky(clause):
                    continue
                if any(x in cp for x in ("internetten", "internette", "google", "webden", "web'den")) and any(x in cp for x in ("ara", "araştır", "arastir", "bul", "incele", "karşılaştır", "karsilastir")):
                    actions.append({'action':'web_research','query':self._extract_search_query(clause)})
                    continue
                app = self._extract_generic_app_name(clause)
                if app:
                    actions.append({'action':'open_app','name':app})
                    continue
                actions.append({'action':'ui_goal','goal':clause})
        return actions[:18]

    def _visible_create_folder(self, root_name: str, folder_name: str) -> dict:
        folder_name = re.sub(r'[<>:"/\\|?*]+', '_', str(folder_name or '')).strip(' .')[:80]
        if not folder_name:
            raise OperatorError('Klasör adı boş.')
        root = self._root_alias(root_name)
        target = (root / folder_name).resolve()
        if root not in target.parents:
            raise OperatorError('Klasör yolu izinli kullanıcı alanı dışında.')
        if target.exists():
            if target.is_dir():
                return {'ok':True,'path':str(target),'already_existed':True,'verified':True}
            raise OperatorError('Aynı adda dosya var; klasör oluşturulmadı.')
        if os.name != 'nt':
            raise OperatorError('Görünür klasör oluşturma Windows gerektirir.')
        # Desktop is truly visible: show it, then use Explorer's standard New Folder hotkey.
        if self._norm_label(root_name) in {'desktop','masaustu','masa ustu'}:
            self.backend.hotkey('win','d')
            time.sleep(.55)
        else:
            os.startfile(str(root))  # type: ignore[attr-defined]
            time.sleep(1.0)
        self.backend.hotkey('ctrl','shift','n')
        time.sleep(.35)
        self.backend.type_text(folder_name)
        self.backend.press('enter')
        deadline = time.time() + 4.0
        while time.time() < deadline:
            if target.is_dir():
                return {'ok':True,'path':str(target),'already_existed':False,'verified':True,'method':'visible_explorer'}
            time.sleep(.15)
        raise OperatorError(f'Klasör görünür olarak oluşturuldu ama doğrulanamadı: {target}')

    def _save_dialog_filename_control(self) -> dict | None:
        if os.name != 'nt' or not self.prefer_uia:
            return None
        try:
            from pywinauto import Desktop
            desk = Desktop(backend='uia')
            hwnd = self._foreground_handle()
            win = desk.window(handle=hwnd) if hwnd else None
            roots = [win] if win is not None else list(desk.windows())[:12]
            candidates = []
            for root in roots:
                if root is None:
                    continue
                try:
                    title = self._norm_label(self._window_title(root))
                    edits = root.descendants(control_type='Edit')
                except Exception:
                    continue
                for el in edits:
                    try:
                        name = str(el.window_text() or getattr(el.element_info,'name','') or '')
                        aid = str(getattr(el.element_info,'automation_id','') or '')
                        rect = el.rectangle()
                        if rect.width() < 120 or rect.height() < 16:
                            continue
                        n = self._norm_label(name + ' ' + aid)
                        score = 0
                        if any(k in n for k in ('dosya adi','file name','filename','1001')): score += 100
                        if any(k in title for k in ('farkli kaydet','save as','kaydet')): score += 20
                        if rect.bottom > 300: score += 5
                        candidates.append((score, int((rect.left+rect.right)/2), int((rect.top+rect.bottom)/2), name, aid))
                    except Exception:
                        continue
            if not candidates:
                return None
            candidates.sort(reverse=True)
            score,x,y,name,aid = candidates[0]
            if score < 20:
                return None
            return {'x':x,'y':y,'name':name,'automation_id':aid,'score':score}
        except Exception:
            return None

    def _visible_notepad_write_file(self, root_name: str, folder: str, filename: str, content: str) -> dict:
        """Create/save a text file through visible Notepad interaction.

        This is the deterministic adapter for ordinary text-file missions.  It
        never asks the LLM to choose a random control from the currently active
        browser.  The visible UI path is followed by a disk/content verification
        gate, so a successful-looking Save dialog is not enough.
        """
        root = self._root_alias(root_name)
        folder = re.sub(r'[<>:"/\\|?*]+', '_', str(folder or '')).strip(' .')[:80]
        filename = re.sub(r'[<>:"/\\|?*]+', '_', str(filename or '')).strip(' .')[:100]
        text = str(content or '')[:12000]
        if not folder or not filename or not text:
            raise OperatorError('Notepad dosya görevi eksik.')
        if Path(filename).suffix.lower() not in {'.txt','.md','.json','.csv','.log','.ini','.cfg'}:
            raise OperatorError('Notepad dosya uzantısı güvenli metin listesinde değil.')
        target_dir = (root / folder).resolve()
        target = (target_dir / filename).resolve()
        if root not in target.parents:
            raise OperatorError('Dosya yolu izinli kullanıcı alanı dışında.')
        if not target_dir.is_dir():
            raise OperatorError(f'Hedef klasör yok: {target_dir}')
        if os.name != 'nt':
            raise OperatorError('Görünür Notepad dosya yazma Windows gerektirir.')

        # Open/focus the real Notepad window, then type into a fresh document.
        opened = self.open_app('Not Defteri', target_dir)
        if not opened.get('ok', True):
            raise OperatorError('Not Defteri açılamadı.')
        typed = self._type_in_app('Not Defteri', text, fresh_document=True)
        if not typed.get('verified'):
            raise OperatorError('Not Defteri içine yazılan metin doğrulanamadı.')

        # Save As is deliberately driven through the visible application.
        self.backend.hotkey('ctrl','shift','s')
        time.sleep(.8)
        ctl = self._save_dialog_filename_control()
        if ctl:
            self.backend.move_to(int(ctl['x']), int(ctl['y']), min(self.mouse_duration,.7))
            self.backend.click(int(ctl['x']), int(ctl['y']))
            time.sleep(.12)
            self.backend.hotkey('ctrl','a')
            self.backend.type_text(str(target))
        else:
            # In the standard Windows Save As dialog the filename field normally
            # owns focus.  This fallback stays visible and is still verified on disk.
            self.backend.hotkey('ctrl','a')
            self.backend.type_text(str(target))
        self.backend.press('enter')

        deadline = time.monotonic() + 6.0
        while time.monotonic() < deadline:
            try:
                if target.is_file():
                    data = target.read_text(encoding='utf-8', errors='replace')
                    if self._normalize_prompt(text) in self._normalize_prompt(data):
                        return {
                            'ok': True, 'verified': True, 'path': str(target),
                            'bytes': target.stat().st_size, 'content_verified': True,
                            'method': 'visible_notepad_save_as',
                        }
            except Exception:
                pass
            time.sleep(.18)
        raise OperatorError(f'Not Defteri kaydetti gibi göründü ama dosya/metin doğrulanamadı: {target}')

    def _visible_vscode_write_file(self, root_name: str, folder: str, filename: str, content: str) -> dict:
        root = self._root_alias(root_name)
        folder = re.sub(r'[<>:"/\\|?*]+', '_', str(folder or '')).strip(' .')[:80]
        filename = re.sub(r'[<>:"/\\|?*]+', '_', str(filename or '')).strip(' .')[:100]
        target_dir = (root / folder).resolve()
        target = (target_dir / filename).resolve()
        if root not in target.parents:
            raise OperatorError('Dosya yolu izinli kullanıcı alanı dışında.')
        if not target_dir.is_dir():
            raise OperatorError(f'Hedef klasör yok: {target_dir}')
        if target.exists():
            raise OperatorError('Hedef dosya zaten var; sessizce üzerine yazılmadı.')
        if not self._foreground_matches('Visual Studio Code'):
            meta = self._wait_for_app_foreground('Visual Studio Code', timeout=3.0)
            if not meta:
                self.open_app('Visual Studio Code', target_dir)
                time.sleep(.8)
        # New untitled editor -> type body -> Save As. All user-visible.
        self.backend.hotkey('ctrl','n')
        time.sleep(.45)
        self.backend.type_text(str(content)[:12000])
        time.sleep(.2)
        self.backend.hotkey('ctrl','s')
        time.sleep(.8)
        edit = self._save_dialog_filename_control()
        if edit:
            self.backend.move_to(edit['x'], edit['y'], min(self.mouse_duration, .8))
            time.sleep(.15)
            self.backend.click(edit['x'], edit['y'])
            self.backend.hotkey('ctrl','a')
        # Windows Save As accepts an absolute path in the file-name box.
        self.backend.type_text(str(target))
        self.backend.press('enter')
        deadline = time.time() + 6.0
        while time.time() < deadline:
            if target.is_file():
                return {'ok':True,'path':str(target),'verified':True,'bytes':target.stat().st_size,'method':'visible_vscode_save_as'}
            time.sleep(.2)
        raise OperatorError(f'VS Code dosyayı kaydetti gibi göründü ama dosya doğrulanamadı: {target}')

    def _verify_text_file(self, root_name: str, rel_path: str, contains: str = '') -> dict:
        root = self._root_alias(root_name)
        p = (root / str(rel_path or '')).resolve()
        if root not in p.parents:
            raise OperatorError('Doğrulama yolu izinli kullanıcı alanı dışında.')
        if not p.is_file():
            return {'ok':False,'verified':False,'path':str(p),'error':'Dosya yok'}
        text = p.read_text(encoding='utf-8', errors='replace')[:100000]
        wanted = str(contains or '')
        if wanted and wanted not in text:
            return {'ok':False,'verified':False,'path':str(p),'error':'Beklenen içerik bulunamadı','preview':text[:1000]}
        return {'ok':True,'verified':True,'path':str(p),'bytes':p.stat().st_size,'contains':wanted,'preview':text[:1000]}

    @staticmethod
    def _extract_requested_text(prompt: str) -> str:
        raw = str(prompt or "").strip()
        patterns = (
            r"`([^`]{1,4000})`",
            r'“([^”]{1,4000})”',
            r'"([^"\n]{1,4000})"',
            r"(?is)(?:aç|ac|başlat|baslat)\s*[,;:-]?\s*(.{1,4000}?)\s+(?:yaz|yazıp|yazip)\b",
        )
        for pat in patterns:
            m = re.search(pat, raw)
            if not m:
                continue
            text = re.sub(r"\s+", " ", m.group(1)).strip(" \t\r\n,.;:-")
            text = re.split(r"(?i)\s+(?:ve\s+)?(?:sonra\s+)?(?:yazının|yazinin|metnin|sonucu|ekrandaki\s+yazıyı|ekrandaki\s+yaziyi)\b", text, maxsplit=1)[0].strip()
            if text and len(text) <= 4000:
                return text
        return ""

    def _requested_app_from_prompt(self, prompt: str) -> str:
        """Resolve a user-named app using aliases *and* the live app catalog.

        This is deliberately generic.  Turan should not need a new hard-coded
        branch for Word, Paint, WinRAR or another installed application.
        """
        p = self._normalize_prompt(prompt)
        for alias, canonical in sorted(self.APP_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
            if self._normalize_prompt(alias) in p:
                return canonical
        raw = re.sub(r"\s+", " ", str(prompt or "").strip())
        patterns = (
            r"(?i)^\s*(?:lütfen\s+)?(.{1,120}?)['’]?(?:ı|i|u|ü|yi|yı|yu|yü|ni|nı|nu|nü)?\s+(?:uygulamasını|uygulamasini|programını|programini)?\s*(?:aç|ac|başlat|baslat)\b",
            r"(?i)^\s*(?:lütfen\s+)?(.{1,120}?)\s+(?:uygulamasını|uygulamasini|programını|programini)\s+(?:aç|ac|başlat|baslat)\b",
        )
        for pat in patterns:
            m = re.search(pat, raw)
            if not m:
                continue
            requested = m.group(1).strip(" \t\r\n,.;:-'’\"")
            requested = re.sub(r"(?i)^(?:masa\s*üst(?:ü|u)(?:nde)?|windows(?:ta|'ta)?|bilgisayarda)\s+", "", requested).strip()
            if requested and len(requested) <= 100:
                return str(self._resolve_app_name(requested).get("name") or requested)
        generic = self._extract_generic_app_name(prompt)
        if generic:
            return str(self._resolve_app_name(generic).get("name") or generic)
        return ""

    def _simple_app_text_task(self, prompt: str) -> dict | None:
        p = self._normalize_prompt(prompt)
        if not any(x in p for x in (" yaz", "yaz ")):
            return None
        if not any(x in p for x in (" aç", "aç ", " ac", "ac ", "başlat", "baslat")):
            return None
        # Keep code/file-save missions on their disk-verified pipelines.
        if any(x in p for x in ("visual studio code", "vscode", "dosya oluştur", "dosya olustur", "dosyaya", "kaydet", ".py", ".js", ".html", "kod yaz")):
            return None
        app = self._requested_app_from_prompt(prompt)
        if not app:
            return None
        # Browser address/search tasks have dedicated visible web routes.  A
        # generic editable-control action must not accidentally type into the
        # currently focused website just because Chrome was named.
        if app in {"Google Chrome", "Microsoft Edge"} and any(x in p for x in ("site", "adres", "url", "google", "ara", "internetten", "web")):
            return None
        text = self._extract_requested_text(prompt)
        if not text:
            return None
        return {"app": app, "text": text, "fresh_document": app == "Not Defteri"}

    def _focus_known_app(self, canonical: str) -> dict:
        if os.name != "nt":
            return {"ok": True, "app": canonical, "simulated_non_windows": True}
        try:
            if self._foreground_matches(canonical):
                state = self._active_window_controls(limit=20)
                return {"ok": True, "app": canonical, "window": state.get("window") or {}, "foreground": True}
        except Exception:
            pass
        try:
            win = self._find_app_window(canonical)
        except Exception:
            win = None
        if win is None:
            return {"ok": False, "app": canonical, "error": "Uygulama penceresi bulunamadı."}
        if not self._activate_window(win, canonical):
            return {"ok": False, "app": canonical, "error": "Uygulama penceresi ön plana getirilemedi."}
        ready = self._wait_for_app_foreground(canonical, timeout=4.0)
        return {"ok": bool(ready), "app": canonical, "window": ready or {}, "foreground": bool(ready)}

    @staticmethod
    def _control_text_blob(control: dict) -> str:
        state = dict(control.get("state") or {})
        return "\n".join(str(x or "") for x in (control.get("name"), control.get("help_text"), state.get("value")))

    def _editable_control(self, canonical: str) -> dict | None:
        focus = self._focus_known_app(canonical)
        if not focus.get("ok"):
            return None
        state = self._active_window_controls(limit=240)
        candidates = []
        for row in state.get("controls") or []:
            if str(row.get("type") or "") not in {"Edit", "Document"}:
                continue
            st = dict(row.get("state") or {})
            if st.get("enabled") is False:
                continue
            try:
                area = max(1, int(row.get("right", 0))-int(row.get("left", 0))) * max(1, int(row.get("bottom", 0))-int(row.get("top", 0)))
            except Exception:
                area = 1
            candidates.append((area, row))
        candidates.sort(key=lambda x: x[0], reverse=True)
        return dict(candidates[0][1]) if candidates else None

    def _verify_app_text(self, app: str, contains: str) -> dict:
        canonical = str(self._resolve_app_name(app).get("name") or app).strip()
        expected = str(contains or "").strip()
        if not canonical or not expected:
            return {"ok": False, "verified": False, "app": canonical, "contains": expected, "error": "Uygulama veya beklenen metin boş."}
        focus = self._focus_known_app(canonical)
        if not focus.get("ok"):
            return {"ok": False, "verified": False, "app": canonical, "contains": expected, "error": focus.get("error", "Pencere yok")}
        state = self._active_window_controls(limit=260)
        wanted = self._normalize_prompt(expected)
        evidence = []
        for row in state.get("controls") or []:
            blob = self._control_text_blob(row)
            if blob and wanted in self._normalize_prompt(blob):
                evidence.append({"id": row.get("id"), "type": row.get("type"), "name": str(row.get("name") or "")[:300], "value": str((row.get("state") or {}).get("value") or "")[:600]})
        if not evidence and os.name == "nt":
            try:
                win = self._find_app_window(canonical)
                for child in (win.descendants() if win is not None else []):
                    texts = []
                    for getter in ("window_text", "get_value"):
                        try:
                            value = getattr(child, getter)()
                            if value not in (None, ""):
                                texts.append(str(value))
                        except Exception:
                            pass
                    try:
                        texts.extend(str(x) for x in (child.texts() or []) if x)
                    except Exception:
                        pass
                    joined = "\n".join(texts)
                    if joined and wanted in self._normalize_prompt(joined):
                        evidence.append({"type": "uia_direct", "text": joined[:900]})
                        break
            except Exception:
                pass
        # Modern Windows 11 Notepad can expose a Document control while keeping
        # its text out of the generic UIA value/name fields. As a deterministic
        # local fallback, copy the focused document, inspect the clipboard, then
        # restore the user's previous clipboard. Content is not changed.
        if not evidence and os.name == "nt" and canonical == "Not Defteri":
            try:
                import pyperclip
                previous_clipboard = None
                try:
                    previous_clipboard = pyperclip.paste()
                except Exception:
                    pass
                target = self._editable_control(canonical)
                if target:
                    x, y = int(target.get("x") or 0), int(target.get("y") or 0)
                    if x > 0 and y > 0:
                        self.backend.move_to(x, y, min(self.mouse_duration, .65))
                        self.backend.click(x, y)
                        self.backend.hotkey("ctrl", "a")
                        self.backend.hotkey("ctrl", "c")
                        time.sleep(.12)
                        copied = str(pyperclip.paste() or "")
                        self.backend.press("right")
                        if copied and wanted in self._normalize_prompt(copied):
                            evidence.append({"type": "clipboard_readback", "text": copied[:900]})
                if previous_clipboard is not None:
                    try:
                        pyperclip.copy(previous_clipboard)
                    except Exception:
                        pass
            except Exception:
                pass
        verified = bool(evidence)
        return {"ok": verified, "verified": verified, "app": canonical, "contains": expected, "evidence": evidence[:8], "window": state.get("window") or focus.get("window") or {}, "mode": "v22_3_deterministic_app_text_verify", "error": "" if verified else "Beklenen metin Windows UI Automation ile doğrulanamadı."}

    def _type_in_app(self, app: str, text: str, *, fresh_document: bool = False) -> dict:
        canonical = str(self._resolve_app_name(app).get("name") or app).strip()
        if not canonical or self._looks_risky(canonical):
            raise OperatorError("Yazı hedefi güvenli değil.")
        expected = str(text or "")[:4000]
        if not expected:
            raise OperatorError("Yazılacak metin boş.")
        focus = self._focus_known_app(canonical)
        if not focus.get("ok"):
            raise OperatorError(str(focus.get("error") or f"{canonical} öne getirilemedi."))
        if fresh_document and canonical == "Not Defteri":
            self.backend.hotkey("ctrl", "n")
            time.sleep(.35)
            self._focus_known_app(canonical)
        target = self._editable_control(canonical)
        if not target:
            raise OperatorError(f"{canonical} içinde doğrulanabilir Edit/Document alanı bulunamadı.")
        x, y = int(target.get("x") or 0), int(target.get("y") or 0)
        if x <= 0 or y <= 0:
            raise OperatorError("Yazı alanı koordinatı geçersiz.")
        self.backend.move_to(x, y, self.mouse_duration)
        time.sleep(max(.1, min(self.hover_before_click, .45)))
        self.backend.click(x, y)
        time.sleep(.12)
        self.backend.type_text(expected)
        time.sleep(.35)
        verification = self._verify_app_text(canonical, expected)
        return {"ok": bool(verification.get("verified")), "verified": bool(verification.get("verified")), "app": canonical, "text": expected, "target": target, "verification": verification, "mode": "v22_3_visible_type_in_app", "input_actions": 2}

    def _deterministic_plan(self, prompt: str) -> list[dict]:
        p = self._normalize_prompt(prompt)
        actions: list[dict] = []

        # V22 READ-ONLY CONTRACT: observation/listing requests never enter the
        # interactive UI planner. The human_ui_goal executor will read real
        # top-level windows without touching mouse/keyboard.
        if self._is_read_only_goal(prompt):
            return [{"action":"human_ui_goal", "goal":prompt, "_verify":True, "_read_only":True}]

        simple_text = self._simple_app_text_task(prompt)
        if simple_text:
            app = simple_text["app"]; text = simple_text["text"]
            return [
                {"action":"open_app", "name":app, "_id":"A01", "_goal":f"{app} uygulamasını aç", "_success":f"{app} görünür ve ön planda", "_verify":True},
                {"action":"type_in_app", "app":app, "text":text, "fresh_document":bool(simple_text.get("fresh_document")), "_id":"A02", "_goal":f"{app} içine istenen metni yaz", "_success":f"{app} içinde '{text}' görünür", "_verify":True},
                {"action":"verify_app_text", "app":app, "contains":text, "_id":"A03", "_goal":"Yazının gerçekten ekranda olduğunu doğrula", "_success":f"'{text}' UI Automation kanıtında mevcut", "_verify":True},
            ]

        # V15.3 GOAL LOCK: explicit Windows setting changes are state goals, not app-launch goals.
        # Open the exact Settings page visibly, then keep operating until the requested state is verified.
        setting_page = None
        if any(x in p for x in ("mikrofon", "microphone")): setting_page = "microphone"
        elif any(x in p for x in ("kamera izni", "kamera eriş", "kamera eris", "webcam", "kamera gizlilik")): setting_page = "camera"
        elif any(x in p for x in ("bluetooth",)): setting_page = "bluetooth"
        elif any(x in p for x in ("wi-fi", "wifi")): setting_page = "wifi"
        elif any(x in p for x in ("bildirim", "notification")): setting_page = "notifications"
        elif any(x in p for x in ("konum izni", "location", "konum eriş", "konum eris")): setting_page = "location"
        elif any(x in p for x in ("başlangıç uygulama", "baslangic uygulama", "startup app")): setting_page = "startup"
        elif any(x in p for x in ("varsayılan uygulama", "varsayilan uygulama", "default app")): setting_page = "defaultapps"
        elif any(x in p for x in ("windows update", "güncelleme", "guncelleme")): setting_page = "update"
        elif any(x in p for x in ("depolama", "storage")) and "localstorage" not in p: setting_page = "storage"
        elif any(x in p for x in ("güç", "guc", "power", "uyku ayarı", "uyku ayari")): setting_page = "power"
        elif any(x in p for x in ("ekran", "display", "görüntü", "goruntu", "çözünürlük", "cozunurluk")): setting_page = "display"
        elif any(x in p for x in ("ses", "sound", "hoparlör", "hoparlor")): setting_page = "sound"
        elif any(x in p for x in ("ağ", "ag", "network", "ethernet")): setting_page = "network"
        elif any(x in p for x in ("uygulamalar", "apps features", "yüklü uygulama", "yuklu uygulama")): setting_page = "apps"
        explicit_settings_context = any(x in p for x in (
            "ayar", "settings", "gizlilik", "privacy", "erişim", "erisim", "izin",
            "mikrofon", "microphone", "kamera izni", "kamera eriş", "kamera eris", "webcam",
            "bluetooth", "wi-fi", "wifi", "bildirim", "notification", "konum izni", "location",
            "başlangıç uygulama", "baslangic uygulama", "varsayılan uygulama", "varsayilan uygulama",
            "windows update", "güncelleme ayarı", "guncelleme ayari", "depolama ayarı", "depolama ayari",
            "güç ayarı", "guc ayari", "ses ayarı", "ses ayari", "ekran ayarı", "ekran ayari",
            "ağ ayarı", "ag ayari", "network settings"
        ))
        setting_change = bool(setting_page) and explicit_settings_context and any(x in p for x in (
            "aç", "ac", "kapat", "etkinleştir", "etkinlestir", "devre dışı", "devre disi",
            "izin ver", "aktif", "pasif", "değiştir", "degistir", "düzelt", "duzelt", "ayar",
            "seç", "sec", "değer", "deger"
        ))
        if setting_change:
            actions.append({"action":"open_settings", "page":setting_page})
            actions.append({"action":"human_ui_goal", "goal":prompt})
            return actions

        software_name = self._extract_software_name(prompt)
        usage_app = self._extract_usage_app_name(prompt)
        install_intent = bool(software_name) and any(x in p for x in (
            "indir", "yükle", "yukle", " kur", "kur ", "kurulum", "kurulu değilse", "kurulu degilse", "kurulu mu"
        )) and not any(x in p for x in ("nasıl kur", "nasil kur", "kurulur"))
        usage_intent = bool(usage_app) and any(x in p for x in ("nasıl çalış", "nasil calis", "nasıl kullan", "nasil kullan"))
        local_first_intent = install_intent or usage_intent or any(x in p for x in (
            "bilgisayarda ara", "bilgisayarda bul", "bilgisayarımda ara", "bilgisayarimda ara",
            "bilgisayarımda bul", "bilgisayarimda bul", "masaüstünde ara", "masaustunde ara",
            "programı bul", "programi bul", "uygulamayı bul", "uygulamayi bul",
        ))
        if local_first_intent:
            actions.append({"action":"environment_scan"})

        if install_intent:
            actions.append({"action":"software_prepare", "name": software_name})
            return actions

        if usage_intent:
            actions.append({"action":"research_app_usage", "name": usage_app, "question": prompt})
            actions.append({"action":"open_app", "name": usage_app})
            return actions

        # V17 MISSION CONTROLLER: only genuinely long multi-step local UI jobs are
        # decomposed here. Known Google/system/settings routes below keep their fast
        # deterministic behavior. Exact visible VS Code/file missions use capability
        # milestones and do not depend on a giant one-shot ui_goal.
        text_file_mission = MissionEngine.visible_text_file_plan(prompt)
        if text_file_mission:
            return text_file_mission
        workspace_mission = MissionEngine.visible_workspace_plan(prompt)
        if workspace_mission:
            return workspace_mission
        # V18: short compound local missions are decomposed too. Proven pure
        # Google/system fast paths stay deterministic and do not spend a model
        # call. Mixed web + non-browser-app/file missions still use Mission Controller.
        webish = any(x in p for x in ("google", "internetten", "internette", "webden", "web'den", "http://", "https://"))
        systemish = any(x in p for x in ("cpu", "ram", "disk", "dns", "internet çalışmıyor", "internet calismiyor", "sistemi analiz", "sistemi kontrol", "bilgisayar neden", "bilgisayar niye"))
        nonbrowser_appish = any(alias in p and canonical not in {"Google Chrome", "Microsoft Edge"} for alias, canonical in self.APP_ALIASES.items())
        fileish = any(x in p for x in ("dosya", "klasör", "klasor", "downloads", "indirilenler"))
        mixed_web_local = webish and (nonbrowser_appish or fileish)
        if MissionEngine.needs_mission_controller(prompt) and ((not webish and not systemish) or mixed_web_local):
            mission = self._decompose_visible_mission(prompt)
            if len(mission) >= 2:
                return mission

        if any(x in p for x in ("ekranı analiz", "ekrani analiz", "masaüstünü analiz", "masaustunu analiz", "masa üstünü analiz")):
            actions.append({"action":"observe", "question":"Masaüstünü ve açık uygulamaları görev açısından analiz et."})
            actions.append({"action":"environment_scan"})

        open_verb = any(x in p for x in (" aç", "aç ", " ac", "ac ", "başlat", "baslat"))
        if open_verb:
            matched=False
            for alias, canonical in sorted(self.APP_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
                if alias in p and not any(a.get("action") == "open_app" and a.get("name") == canonical for a in actions):
                    actions.append({"action":"open_app", "name":canonical})
                    matched=True
                    break
            if not matched and len(p) <= 140:
                generic=self._extract_generic_app_name(prompt)
                if generic:
                    actions.append({"action":"open_app", "name":generic})

        web_source = any(x in p for x in ("google'dan", "google dan", "google'da", "google da", "internetten", "internette", "webden", "web'den", "google'de", "google de"))
        web_verb = any(x in p for x in ("ara", "araştır", "arastir", "bak", "bul", "fiyat", "liste", "karşılaştır", "karsilastir"))
        web_intent = web_source and web_verb
        if web_intent:
            q = self._extract_search_query(prompt)
            # V12: web_search/web_research owns Chrome activation. Keeping an
            # earlier open_app("Google Chrome") caused Chrome to open, then the
            # next action pressed Win+D again and minimized the exact window we
            # needed to type into.
            actions = [
                a for a in actions
                if not (a.get("action") == "open_app" and a.get("name") == "Google Chrome")
            ]
            deep = any(x in p for x in ("derin", "detaylı", "detayli", "çok kaynak", "cok kaynak", "kaynakları", "kaynaklari", "linkleri", "karşılaştır", "karsilastir"))
            act = "deep_research" if deep else ("web_research" if any(x in p for x in ("araştır", "arastir", "özet", "ozet")) else "web_search")
            actions.append({"action":act, "query":q})

        if any(x in p for x in ("dosyaları analiz", "dosyalari analiz", "dosyaları incele", "dosyalari incele")):
            root = "downloads" if "indirilen" in p else "documents" if "belge" in p else "desktop"
            actions.append({"action":"analyze_files", "root":root})

        if any(x in p for x in ("dosyayı bul", "dosyayi bul", "dosya bul")):
            m = re.search(r"(?i)(?:dosyayı|dosyayi|dosya)\s+bul\s*[: ]\s*([^,.;]+)", prompt)
            if m: actions.append({"action":"find_files", "query":m.group(1).strip()})

        if any(x in p for x in ("bilgisayar neden", "bilgisayar niye", "sistem neden", "sistem niye", "sistemi analiz", "sistemi kontrol", "bilgisayarı analiz", "bilgisayari analiz", "internet çalışmıyor", "internet calismiyor", "internet yavaş", "internet yavas")):
            actions.append({"action":"system_doctor", "issue":prompt})

        if any(x in p for x in ("ayar bozul", "ayarları düzelt", "ayarlari duzelt", "bilgisayarın ayarı", "bilgisayarin ayari")):
            actions.append({"action":"system_diagnose"})
            if any(x in p for x in ("internet", "dns", "ağ", "ag", "network")):
                actions += [{"action":"safe_fix", "fix":"dns"}, {"action":"open_settings", "page":"network"}]
            elif any(x in p for x in ("görev çubuğu", "gorev cubugu", "başlat menüsü", "baslat menusu", "explorer")):
                actions.append({"action":"safe_fix", "fix":"explorer"})
            elif any(x in p for x in ("ses", "sound")):
                actions.append({"action":"open_settings", "page":"sound"})
            elif any(x in p for x in ("ekran", "display", "görüntü", "goruntu")):
                actions.append({"action":"open_settings", "page":"display"})
            else:
                actions.append({"action":"open_settings", "page":"general"})

        # Short/simple compound commands keep the proven legacy path. Long jobs
        # were already atomized by Mission Controller above.
        compound = any(x in p for x in (" yaz", "yaz ", "kaydet", "oluştur", "olustur", "değiştir", "degistir", "seç", "sec", "tıkla", "tikla", "gir "))
        if actions and compound and not any(a.get("action") in {"ui_goal", "human_ui_goal", "deep_research", "web_research", "web_search"} for a in actions):
            actions.append({"action":"ui_goal", "goal":prompt})
        # Generic visible UI goal for explicit "... tıkla / şunu yap" instructions.
        if not actions and any(x in p for x in ("tıkla", "tikla", "seç", "sec", "şunu yap", "sunu yap")):
            actions.append({"action":"ui_goal", "goal":prompt})
        return actions

    def _planner_context(self, prompt: str, preflight: dict | None = None) -> dict:
        pre = dict(preflight or {})
        apps = list(pre.get("apps") or [])
        windows = list(pre.get("windows") or [])
        processes = list(pre.get("processes") or [])
        if "roots" in pre:
            roots = dict(pre.get("roots") or {})
        else:
            try: roots = {k: str(v) for k, v in self.allowed_roots().items()}
            except Exception: roots = {}
        intel0 = getattr(self, "windows_intel", None) or WindowsIntelligence()
        caps = dict(pre.get("capabilities") if "capabilities" in pre else intel0.capabilities(
            prefer_uia=bool(getattr(self, "prefer_uia", False)), backend=getattr(self, "backend", None),
            vision=getattr(self, "vision", None), browser=getattr(self, "browser", None)
        ))
        if "system" in pre:
            system = dict(pre.get("system") or {})
        else:
            try: system = dict(self._system_diagnose())
            except Exception: system = {}
        intel = getattr(self, "windows_intel", None) or WindowsIntelligence()
        return intel.compact_context(
            prompt, apps=apps, windows=windows, processes=processes, roots=roots,
            aliases=self.APP_ALIASES, capabilities=caps, system=system,
        )

    def _llm_plan(self, prompt: str, preflight: dict | None = None) -> list[dict]:
        schema = """Yalnızca JSON döndür: {\"actions\":[...]}.
İzinli actionlar:
observe(question), open_app(name), open_path(path), list_files(root), find_files(query), analyze_files(root), read_text_file(path),
web_search(query), web_research(query), deep_research(query), click_visual(target), double_click_visual(target), type_text(text), hotkey(keys), wait(seconds),
system_diagnose(), system_doctor(issue), open_settings(page=general|network|wifi|sound|microphone|camera|location|notifications|display|bluetooth|apps|startup|defaultapps|update|storage|power), safe_fix(fix=dns|explorer), ui_goal(goal),
environment_scan(), software_prepare(name), research_app_usage(name,question), human_ui_goal(goal), visible_create_folder(root,name), visible_vscode_write_file(root,folder,file,content), visible_notepad_write_file(root,folder,file,content), verify_text_file(root,path,contains),
type_in_app(app,text,fresh_document), verify_app_text(app,contains).
Kurallar: shell/cmd/powershell/registry/admin/UAC yok; dosya silme/taşıma/yazma yok; güvenlik kapatma yok; format/reset/uninstall yok.
Kurulum isteğinde software_prepare kullan; software_install planlama, onu yalnız TaskEngine kullanıcı onayından sonra ekler. Chrome/uygulama açmak için open_app kullan. Google araştırması için web_research kullan. Uygulama içi görünür iş için human_ui_goal kullan.
Maksimum 24 action. Bir uygulamayı açmak nihai hedef değilse devam adımlarını da üret. Kullanıcı istemediyse fazladan işlem yapma."""
        ctx = self._planner_context(prompt, preflight)
        grounding = (
            "\n\nWINDOWS INTELLIGENCE (yalnız gözlenen gerçek bağlam):\n"
            + json.dumps(ctx, ensure_ascii=False, default=str)[:14000]
            + "\nKurallar: target_candidates/available_apps/visible_windows dışında uygulama uydurma. "
              "contract.read_only=true ise hiçbir mouse/keyboard action üretme. "
              "contract.internet_allowed=false ise web action üretme. "
              "Mutasyon varsa son adım doğrulama olmalı. Uygulama içi görevde adı geçen hedefe kilitlen."
        )
        text = self.llm.chat("fast", [{"role":"system","content":schema+grounding},{"role":"user","content":prompt}], json_mode=True)
        obj = self.llm.parse_json(text)
        return list(obj.get("actions") or []) if isinstance(obj, dict) else []

    def _enforce_prompt_contract(self, prompt: str, actions: list[dict]) -> list[dict]:
        intel = getattr(self, "windows_intel", None) or WindowsIntelligence()
        contract = intel.contract(prompt)
        if contract.destructive:
            raise OperatorError("Bu görev Turan Windows Intelligence güvenli çalışma sözleşmesine göre yüksek riskli; otomatik uygulanmadı.")
        rows = [dict(x) for x in (actions or []) if isinstance(x, dict)]
        if not contract.internet_allowed:
            rows = [x for x in rows if str(x.get("action") or "") not in {"web_search", "web_research", "deep_research", "research_app_usage"}]
        if contract.read_only:
            safe = {"observe", "environment_scan", "list_files", "find_files", "analyze_files", "read_text_file", "system_diagnose", "human_ui_goal"}
            rows = [x for x in rows if str(x.get("action") or "") in safe]
            for x in rows:
                if str(x.get("action") or "") == "human_ui_goal":
                    x["_read_only"] = True
        # If the user explicitly named an application, tag UI goals with the
        # resolved target. The executor still verifies/focuses it independently.
        target = self._goal_target_app(prompt)
        if target:
            for x in rows:
                if str(x.get("action") or "") in {"human_ui_goal", "ui_goal"}:
                    x["_target_app"] = target
        return rows

    def plan(self, prompt: str, preflight: dict | None = None) -> list[dict]:
        """Turan 2.0 unified planning entrypoint.

        Proven single-purpose FAST routes remain deterministic and byte-for-byte
        compatible with the stable operator. Compound missions get the new
        preflight-aware Mission Controller.
        """
        deterministic = self.validate_plan(self._deterministic_plan(prompt))
        names = [str(x.get("action") or "") for x in deterministic]
        fast_single = len(deterministic) == 1 and names[0] in {
            "open_app", "web_search", "web_research", "deep_research",
            "analyze_files", "find_files", "system_doctor", "system_diagnose",
        }
        legacy_observe_route = bool(deterministic and names[0] == "observe")
        if fast_single or legacy_observe_route or (len(deterministic) == 1 and self._is_read_only_goal(prompt)):
            return self._enforce_prompt_contract(prompt, deterministic)
        if any(n in {"type_in_app", "verify_app_text"} for n in names):
            return self._enforce_prompt_contract(prompt, deterministic)

        if MissionEngine.needs_mission_controller(prompt):
            try:
                planned = self.mission2.plan(prompt, context=preflight, deterministic=deterministic)
                planned = self.validate_plan(planned)
            except Exception:
                planned = []
            if planned:
                return self._enforce_prompt_contract(prompt, planned)

        if deterministic:
            return self._enforce_prompt_contract(prompt, deterministic)

        # Non-compound legacy planning remains available for small requests and
        # old regression compatibility. Unknown/risky actions are filtered by
        # validate_plan before they can execute.
        try:
            llm_actions = self.validate_plan(self._llm_plan(prompt, preflight=preflight))
        except Exception:
            llm_actions = []
        if llm_actions:
            return self._enforce_prompt_contract(prompt, llm_actions)

        try:
            planned = self.mission2.plan(prompt, context=preflight, deterministic=[])
            planned = self.validate_plan(planned)
        except Exception:
            planned = []
        if planned:
            return self._enforce_prompt_contract(prompt, planned)
        return self._enforce_prompt_contract(prompt, [{"action":"human_ui_goal", "goal":prompt}])

    def validate_plan(self, actions: list[dict]) -> list[dict]:
        out = []
        for row in actions[: max(1, min(self.max_actions, 64))]:
            if not isinstance(row, dict): continue
            name = str(row.get("action") or "").strip()
            if name not in self.ACTIONS: continue
            a = dict(row); a["action"] = name
            if name in {"type_text"}:
                a["text"] = str(a.get("text") or "")[:4000]
            if name == "hotkey":
                keys = tuple(str(x).lower() for x in (a.get("keys") or []))
                if keys not in self.HOTKEYS: continue
                a["keys"] = list(keys)
            if name in {"click_visual", "double_click_visual", "ui_goal", "human_ui_goal"}:
                target = str(a.get("target") or a.get("goal") or "")
                if self._looks_risky(target): continue
            if name == "visible_create_folder":
                a["root"] = str(a.get("root") or "desktop")[:40]
                a["name"] = str(a.get("name") or "")[:80]
                if not a["name"]: continue
            if name == "visible_vscode_write_file":
                a["root"] = str(a.get("root") or "desktop")[:40]
                a["folder"] = str(a.get("folder") or "")[:80]
                a["file"] = str(a.get("file") or "")[:100]
                a["content"] = str(a.get("content") or "")[:12000]
                if not a["folder"] or not a["file"]: continue
            if name == "visible_notepad_write_file":
                a["root"] = str(a.get("root") or "desktop")[:40]
                a["folder"] = str(a.get("folder") or "")[:80]
                a["file"] = str(a.get("file") or "")[:100]
                a["content"] = str(a.get("content") or "")[:12000]
                if not a["folder"] or not a["file"] or not a["content"]: continue
            if name == "verify_text_file":
                a["root"] = str(a.get("root") or "desktop")[:40]
                a["path"] = str(a.get("path") or "")[:300]
                a["contains"] = str(a.get("contains") or "")[:1000]
                if not a["path"]: continue
            if name == "type_in_app":
                a["app"] = str(a.get("app") or "")[:120].strip()
                a["text"] = str(a.get("text") or "")[:4000]
                a["fresh_document"] = bool(a.get("fresh_document", False))
                if not a["app"] or not a["text"] or self._looks_risky(a["app"]): continue
            if name == "verify_app_text":
                a["app"] = str(a.get("app") or "")[:120].strip()
                a["contains"] = str(a.get("contains") or "")[:4000]
                if not a["app"] or not a["contains"] or self._looks_risky(a["app"]): continue
            if name == "software_prepare":
                a["name"] = str(a.get("name") or "")[:120]
                if not a["name"]: continue
            if name == "research_app_usage":
                a["name"] = str(a.get("name") or "")[:120]
                a["question"] = str(a.get("question") or "")[:2000]
                if not a["name"]: continue
            if name == "safe_fix" and str(a.get("fix")) not in {"dns", "explorer"}: continue
            if name == "system_doctor": a["issue"] = str(a.get("issue") or "")[:2000]
            if name == "deep_research": a["query"] = str(a.get("query") or "")[:500]
            out.append(a)
        return out

    def _screenshot(self, out_dir: Path, name: str, question: str) -> dict:
        out_dir.mkdir(parents=True, exist_ok=True)
        image = out_dir / name
        self.vision.screenshot(image)
        try: analysis = self.vision.analyze(image, question)
        except Exception as exc: analysis = {"ok":False, "error":str(exc)}
        return {"ok":True, "image":str(image), "analysis":analysis}

    def _locate(self, out_dir: Path, target: str, attempt: int = 1) -> dict:
        image = out_dir / f"locate_{int(time.time()*1000)}_{attempt}.png"
        self.vision.screenshot(image)
        prompt = (
            "Görüntüde verilen Windows veya web arayüzü hedefini bul. Hedef dışında insan, yüz, fotoğraf veya dekor seçme. "
            f"HEDEF: {target}\n"
            "Yalnız JSON döndür: {\"found\":true,\"x_pct\":50,\"y_pct\":50,\"confidence\":90,\"reason\":\"hedefi neden bu konumda gördün\"}. "
            "x_pct/y_pct tüm ekranın 0-100 koordinatıdır. Hedef metni/ikonu açıkça görünmüyorsa found=false."
        )
        raw = self.llm.chat("vision", [{"role":"user","content":prompt}], json_mode=True, images=[str(image)])
        obj = self.llm.parse_json(raw)
        return {"image": str(image), **obj}

    def _vision_locate_consensus(self, out_dir: Path, target: str) -> dict | None:
        a = self._locate(out_dir, target, 1)
        time.sleep(.18)
        b = self._locate(out_dir, target, 2)
        if not (a.get("found") and b.get("found")):
            return None
        try:
            ca, cb = int(a.get("confidence", 0)), int(b.get("confidence", 0))
            ax, ay = float(a.get("x_pct", 50)), float(a.get("y_pct", 50))
            bx, by = float(b.get("x_pct", 50)), float(b.get("y_pct", 50))
        except Exception:
            return None
        if min(ca, cb) < 72:
            return None
        if abs(ax - bx) > 8.0 or abs(ay - by) > 8.0:
            return None
        reasons = self._norm_label(str(a.get("reason", "")) + " " + str(b.get("reason", "")))
        target_tokens = [t for t in self._norm_label(target).split() if len(t) >= 4]
        if target_tokens and not any(t in reasons for t in target_tokens[:8]):
            return None
        return {
            "found": True,
            "confidence": min(ca, cb),
            "x_pct": (ax + bx) / 2,
            "y_pct": (ay + by) / 2,
            "reason": reasons,
            "frames": [a.get("image"), b.get("image")],
            "method": "vision_consensus",
        }

    def _active_window_rect(self) -> dict | None:
        win = self._uia_window()
        if win is None:
            return None
        try:
            rect = win.rectangle()
            return {
                "left": int(rect.left), "top": int(rect.top),
                "right": int(rect.right), "bottom": int(rect.bottom),
            }
        except Exception:
            return None

    def _uia_find_google_result(self, preferred_title: str = "") -> dict | None:
        """Find a real hyperlink inside the active Chrome page.

        This is deliberately narrower than generic vision targeting: only UIA
        Hyperlink controls in the active Chrome window are eligible, which
        prevents a person/image/decor item from being mistaken for a result.
        """
        if os.name != "nt" or not self.prefer_uia or not self._foreground_matches("Google Chrome"):
            return None
        active = self._uia_window()
        if active is None:
            return None
        try:
            links = active.descendants(control_type="Hyperlink")
        except Exception:
            return None

        wanted = self._norm_label(preferred_title)
        wanted_tokens = [t for t in wanted.split() if len(t) >= 3]
        excluded = (
            "google", "giris yap", "oturum ac", "images", "gorseller", "haberler",
            "videos", "videolar", "maps", "haritalar", "shopping", "alisveris",
            "araclar", "tools", "daha fazla", "more", "yardim", "help", "ayarlar",
            "ai modu", "tumu", "all", "yer siteleri", "web results", "search",
        )
        best = None
        best_score = -1
        first_safe = None
        for el in links[:1200]:
            try:
                name = str(el.window_text() or getattr(el.element_info, "name", "") or "").strip()
                n = self._norm_label(name)
                if len(n) < 4 or any(n == x or n.startswith(x + " ") for x in excluded):
                    continue
                rect = el.rectangle()
                if rect.width() < 24 or rect.height() < 10 or rect.top < 110:
                    continue
                if first_safe is None:
                    first_safe = {
                        "x": int((rect.left + rect.right) / 2),
                        "y": int((rect.top + rect.bottom) / 2),
                        "name": name,
                        "control_type": "Hyperlink",
                        "score": 10,
                        "method": "google_result_uia_first_organic",
                    }
                score = 10
                if wanted and (wanted in n or n in wanted):
                    score += 120
                score += sum(18 for t in wanted_tokens if t in n)
                # Organic result titles are normally wider, multi-word links.
                score += min(len(n.split()), 8)
                if rect.top < 900:
                    score += 5
                if score > best_score:
                    best_score = score
                    best = {
                        "x": int((rect.left + rect.right) / 2),
                        "y": int((rect.top + rect.bottom) / 2),
                        "name": name,
                        "control_type": "Hyperlink",
                        "score": score,
                        "method": "google_result_uia_strict",
                    }
            except Exception:
                continue

        if best is None:
            return first_safe
        if wanted_tokens and best_score < 28:
            return first_safe
        return best

    def _vision_locate_active_window(self, out_dir: Path, target: str) -> dict | None:
        """Locate a target only inside the active window, then map back to screen.

        Full-screen vision was the source of several short/wrong pointer moves:
        the model could select a desktop icon, portrait or decoration while the
        requested Google result lived inside Chrome. Cropping removes that
        ambiguity and is only a fallback when UI Automation cannot expose the
        control.
        """
        rect = self._active_window_rect()
        if not rect:
            return None
        try:
            from PIL import Image
            full = out_dir / f"active_full_{int(time.time()*1000)}.png"
            self.vision.screenshot(full)
            img = Image.open(full)
            left=max(0, rect["left"]); top=max(0, rect["top"])
            right=min(img.width, rect["right"]); bottom=min(img.height, rect["bottom"])
            if right-left < 200 or bottom-top < 120:
                return None
            crop = img.crop((left, top, right, bottom))
            cpath = out_dir / f"active_crop_{int(time.time()*1000)}.png"
            crop.save(cpath)
            prompt=(
                "Bu görüntü sadece aktif uygulama penceresinin kırpılmış halidir. "
                f"HEDEF: {target}. Yalnız gerçekten hedef metin/bağlantı görünüyorsa found=true de. "
                "İnsan, fotoğraf, reklam görseli, dekor veya benzer kelimeyi hedef sayma. "
                "Yalnız JSON: {\"found\":true,\"confidence\":0-100,\"x_pct\":0-100,\"y_pct\":0-100,\"reason\":\"...\"}."
            )
            text=self.llm.chat("vision", [{"role":"user","content":prompt}], json_mode=True, images=[str(cpath)])
            row=self.llm.parse_json(text)
            if not isinstance(row, dict) or not row.get("found") or int(row.get("confidence",0)) < 72:
                return None
            xp=max(1.0,min(99.0,float(row.get("x_pct",50))))
            yp=max(1.0,min(99.0,float(row.get("y_pct",50))))
            x=int(left + (right-left-1)*xp/100.0)
            y=int(top + (bottom-top-1)*yp/100.0)
            return {"found":True,"confidence":int(row.get("confidence",0)),"x":x,"y":y,"reason":str(row.get("reason") or ""),"method":"active_window_vision","image":str(cpath)}
        except Exception:
            return None

    def _click_visual(self, out_dir: Path, target: str, double: bool = False) -> dict:
        if self._looks_risky(target):
            raise OperatorError("Riskli UI hedefi otomatik tıklanmaz.")
        uia = self._uia_find_center(
            target,
            desktop_only=("masaüst" in target.lower() or "masaust" in target.lower()),
            control_types=("ListItem", "Hyperlink", "Button", "Text", "Edit"),
        )
        if uia:
            row = self._visible_pointer_click(uia["x"], uia["y"], double=double, method="uia")
            row.update({"target": target, "locator": uia})
            return row
        active_loc = self._vision_locate_active_window(out_dir, target)
        if active_loc:
            row = self._visible_pointer_click(active_loc["x"], active_loc["y"], double=double, method="active_window_vision")
            row.update({"target": target, "vision": active_loc})
            return row
        loc = self._vision_locate_consensus(out_dir, target)
        if not loc:
            raise OperatorError(f"Görsel hedef güvenle ve tutarlı biçimde bulunamadı: {target}")
        w, h = self.backend.size()
        x = int(max(2, min(98, float(loc.get("x_pct", 50)))) / 100 * (w - 1))
        y = int(max(2, min(98, float(loc.get("y_pct", 50)))) / 100 * (h - 1))
        row = self._visible_pointer_click(x, y, double=double, method="vision_consensus")
        row.update({"target": target, "vision": loc})
        return row

    def _focus_chrome_address_bar_visible(self, out_dir: Path) -> dict:
        if not self._foreground_matches("Google Chrome"):
            win = self._find_app_window("Google Chrome")
            if win is None or not self._activate_window(win, "Google Chrome"):
                raise OperatorError("Chrome penceresi önde değil; yanlış pencereye yazmamak için işlem durduruldu.")

        loc = self._uia_find_edit_center(search_box=False)
        if loc:
            row = self._visible_pointer_click(loc["x"], loc["y"], double=False, method="chrome_address_uia")
            row["locator"] = loc
            return row

        # UIA omnibox is not exposed on every Chrome build. Use the *active
        # Chrome window rectangle*, not global screen coordinates.
        rect = self._active_window_rect()
        if rect:
            width = max(200, rect["right"] - rect["left"])
            height = max(120, rect["bottom"] - rect["top"])
            x = int(rect["left"] + width * .50)
            y = int(rect["top"] + max(45, min(78, height * .065)))
            return self._visible_pointer_click(x, y, double=False, method="chrome_address_window_fallback")

        raise OperatorError("Chrome adres çubuğu güvenli şekilde konumlandırılamadı.")

    def _visible_google_search(self, query: str, out_dir: Path) -> dict:
        query = str(query or "").strip()
        if not query:
            raise OperatorError("Google arama sorgusu boş.")

        trace = []
        opened = self.open_app("Google Chrome", out_dir)
        trace.append({"open": opened})

        if not self._foreground_matches("Google Chrome"):
            win = self._find_app_window("Google Chrome")
            if win is None or not self._activate_window(win, "Google Chrome"):
                raise OperatorError("Chrome açıldı fakat ön plana getirilemedi.")

        # Preserve the user's currently open Chrome page. If Chrome was already
        # running, create a new tab instead of minimizing/reopening it.
        if bool(opened.get("reused_existing")):
            self.backend.hotkey("ctrl", "t")
            time.sleep(.45)
            trace.append({"step": "new_tab_for_existing_chrome"})

        addr = self._focus_chrome_address_bar_visible(out_dir)
        trace.append({"address_bar": addr})
        self.backend.hotkey("ctrl", "a")

        # Direct Google results URL is far more deterministic than guessing the
        # changing Google homepage search-box layout, while remaining fully
        # visible to the user (mouse -> address bar -> typed URL -> Enter).
        search_url = "https://www.google.com/search?q=" + urllib.parse.quote_plus(query)
        self.backend.type_text(search_url)
        self.backend.press("enter")
        time.sleep(self.browser_load_wait)

        if not self._foreground_matches("Google Chrome"):
            raise OperatorError("Google araması sırasında Chrome odağı kayboldu; yanlış pencereye tıklama yapılmadı.")

        try:
            shot = self._screenshot(
                out_dir,
                f"google_results_{int(time.time()*1000)}.png",
                "Google arama sonuç sayfası açıldı mı? Görünen ana sonuç başlıklarını kısa söyle.",
            )
            trace.append({"results_screen": shot})
        except Exception:
            pass

        return {"ok": True, "query": query, "url": search_url, "trace": trace}

    def _visible_click_search_results(self, out_dir: Path, results: list[dict]) -> list[dict]:
        if not self._foreground_matches("Google Chrome"):
            raise OperatorError("Google sonucu tıklanmadan önce Chrome ön planda değil.")

        trace = []
        candidates = [
            r for r in results
            if isinstance(r, dict) and r.get("title") and not r.get("error")
        ][:self.visible_result_clicks]
        if not candidates:
            candidates = [{"title": ""}]

        for idx, row in enumerate(candidates, 1):
            title = str(row.get("title") or "")
            before_title = ""
            active = self._uia_window()
            if active is not None:
                before_title = self._window_title(active)

            loc = self._uia_find_google_result(title)
            try:
                if loc:
                    clicked = self._visible_pointer_click(
                        loc["x"], loc["y"], double=False, method="google_result_uia_strict"
                    )
                    clicked["locator"] = loc
                    clicked["target"] = title or loc.get("name", "")
                else:
                    target = (
                        f"Google arama sonuçlarındaki '{title}' başlıklı normal organik sonuç bağlantısı"
                        if title else
                        "Google arama sonuçlarındaki ilk normal organik sonuç bağlantısı başlığı"
                    )
                    clicked = self._click_visual(out_dir, target, False)
            except Exception as exc:
                trace.append({"index": idx, "clicked": False, "title": title, "error": str(exc)})
                break

            time.sleep(self.browser_load_wait)
            after_title = ""
            active_after = self._uia_window()
            if active_after is not None:
                after_title = self._window_title(active_after)

            # If the exact same Google-results window/title remains, perform one
            # bounded retry at the already verified coordinate. Never wander to
            # a different visual target.
            if self.require_click_verification and before_title and after_title == before_title and loc:
                self._visible_pointer_click(loc["x"], loc["y"], double=False, method="google_result_uia_retry")
                time.sleep(self.browser_load_wait)
                active_after = self._uia_window()
                if active_after is not None:
                    after_title = self._window_title(active_after)
                if after_title == before_title:
                    still_there = self._uia_find_google_result(title)
                    if still_there is not None:
                        raise OperatorError(
                            "Google sonuç bağlantısına tıklama doğrulanamadı; "
                            "aynı sonuç sayfasında kaldı. Görev sahte completed yapılmadı."
                        )

            if not self._foreground_matches("Google Chrome"):
                raise OperatorError("Sonuç tıklamasından sonra Chrome odağı kayboldu.")

            shot = self._screenshot(
                out_dir,
                f"visible_result_{idx}_{int(time.time()*1000)}.png",
                "Açılan web sayfasını kısa analiz et; sayfa başlığı ve ana konuyu söyle. Hâlâ Google sonuçlarındaysak bunu açıkça belirt.",
            )
            trace.append({
                "index": idx, "clicked": True, "title": title,
                "click": clicked, "before_title": before_title,
                "after_title": after_title, "after": shot,
            })
            try:
                self.backend.scroll(-3)
                time.sleep(.85)
                self.backend.scroll(3)
                time.sleep(.55)
            except Exception:
                pass

            if idx < len(candidates):
                self.backend.hotkey("alt", "left")
                time.sleep(self.browser_load_wait)

        if not any(bool(x.get("clicked")) for x in trace):
            raise OperatorError("Google sonuçlarında doğrulanmış bir bağlantı tıklanamadı.")
        return trace

    def _visible_navigate_url(self, url: str) -> dict:
        """Visible fallback when Google result UI cannot be clicked reliably."""
        if not self._foreground_matches("Google Chrome"):
            win = self._find_app_window("Google Chrome")
            if win is None or not self._activate_window(win, "Google Chrome"):
                raise OperatorError("Chrome penceresi URL fallback için öne getirilemedi.")
        self.backend.hotkey("ctrl", "l")
        time.sleep(.15)
        self.backend.type_text(str(url)[:2000])
        self.backend.press("enter")
        time.sleep(self.browser_load_wait)
        return {"ok": True, "method": "visible_address_fallback", "url": str(url)}

    def _list_files(self, root: Path, query: str | None = None, limit: int = 120) -> list[dict]:
        rows=[]; q=(query or "").lower().strip()
        try:
            iterator = root.rglob("*") if q else root.iterdir()
            for p in iterator:
                try:
                    if p.name.startswith("."): continue
                    if q and q not in p.name.lower(): continue
                    st=p.stat()
                    rows.append({"name":p.name,"path":str(p),"type":"dir" if p.is_dir() else "file","size":0 if p.is_dir() else st.st_size,"modified":st.st_mtime})
                    if len(rows)>=limit: break
                except Exception: continue
        except Exception as exc: raise OperatorError(f"Dosya listesi okunamadı: {exc}") from exc
        return rows

    def _analyze_files(self, root: Path) -> dict:
        rows=self._list_files(root, limit=100)
        summary={"root":str(root),"count":len(rows),"files":sum(1 for r in rows if r["type"]=="file"),"dirs":sum(1 for r in rows if r["type"]=="dir"),"largest":sorted([r for r in rows if r["type"]=="file"],key=lambda r:r["size"],reverse=True)[:10],"items":rows[:60]}
        try:
            prompt="Aşağıdaki kullanıcı dosya listesini yalnızca düzen/isim/tür/boyut açısından kısa analiz et. İçerik veya hassas bilgi uydurma. JSON değil kısa Türkçe özet ver.\n"+json.dumps(summary,ensure_ascii=False)[:10000]
            summary["analysis"]=self.llm.chat("fast",[{"role":"user","content":prompt}])[:3000]
        except Exception: pass
        return summary

    def _system_diagnose(self) -> dict:
        out={"platform":os.name}
        try:
            import psutil
            out.update({"cpu":psutil.cpu_percent(interval=.15),"ram":psutil.virtual_memory().percent,"disk":psutil.disk_usage(str(Path.home().anchor or "/")).percent})
            out["network_ifaces"]={k:bool(v.isup) for k,v in psutil.net_if_stats().items()}
        except Exception as exc: out["metrics_error"]=str(exc)
        try: out["dns_google"]=socket.gethostbyname("www.google.com")
        except Exception as exc: out["dns_error"]=str(exc)
        return out

    def _open_settings(self, page: str) -> dict:
        page=(page or "general").lower()
        uri={
            "general":"ms-settings:",
            "network":"ms-settings:network-status",
            "wifi":"ms-settings:network-wifi",
            "sound":"ms-settings:sound",
            "microphone":"ms-settings:privacy-microphone",
            "camera":"ms-settings:privacy-webcam",
            "location":"ms-settings:privacy-location",
            "notifications":"ms-settings:notifications",
            "display":"ms-settings:display",
            "bluetooth":"ms-settings:bluetooth",
            "apps":"ms-settings:appsfeatures",
            "startup":"ms-settings:startupapps",
            "defaultapps":"ms-settings:defaultapps",
            "update":"ms-settings:windowsupdate",
            "storage":"ms-settings:storagesense",
            "power":"ms-settings:powersleep"
        }.get(page,"ms-settings:")
        if os.name == "nt":
            os.startfile(uri)  # type: ignore[attr-defined]
            return {"ok":True,"page":page,"uri":uri}
        return {"ok":False,"page":page,"error":"Windows Settings yalnızca Windows üzerinde açılır."}

    def _safe_fix(self, fix: str) -> dict:
        if os.name != "nt": return {"ok":False,"fix":fix,"error":"Windows gerekli."}
        if fix == "dns":
            cp=subprocess.run(["ipconfig","/flushdns"],capture_output=True,text=True,timeout=15,shell=False)
            return {"ok":cp.returncode==0,"fix":"dns","code":cp.returncode,"output":(cp.stdout or cp.stderr)[-3000:]}
        if fix == "explorer":
            try:
                import psutil
                killed=0
                for p in psutil.process_iter(["name"]):
                    if str(p.info.get("name") or "").lower()=="explorer.exe":
                        p.terminate(); killed+=1
                time.sleep(.8)
                subprocess.Popen([str(Path(os.environ.get("WINDIR",r"C:\Windows"))/"explorer.exe")],shell=False)
                return {"ok":True,"fix":"explorer","terminated":killed}
            except Exception as exc: return {"ok":False,"fix":"explorer","error":str(exc)}
        raise OperatorError("İzinli safe_fix değil.")

    def _environment_scan(self) -> dict:
        """Fast local-first scan: visible apps, user files, and top windows."""
        catalog = self._app_catalog()
        apps = []
        seen = set()
        for row in catalog:
            label = str(row.get("label") or row.get("name") or "").strip()
            if not label:
                continue
            key = self._norm_label(label)
            if key in seen:
                continue
            seen.add(key)
            apps.append({
                "name": label,
                "source": row.get("source", ""),
                "path": str(row.get("path") or "")[:500],
            })
            if len(apps) >= 180:
                break
        files = []
        for root_name in ("desktop", "downloads", "documents"):
            root = self.allowed_roots().get(root_name)
            if not root:
                continue
            try:
                rows = self._list_files(root, limit=30)
                for item in rows[:30]:
                    files.append({"root": root_name, **item})
            except Exception:
                pass
        windows = []
        if os.name == "nt" and self.prefer_uia:
            try:
                from pywinauto import Desktop
                for win in Desktop(backend="uia").windows()[:80]:
                    try:
                        title = self._window_title(win)
                        rect = win.rectangle()
                        if not title or rect.width() < 140 or rect.height() < 90:
                            continue
                        windows.append(self._window_meta(win))
                        if len(windows) >= 30:
                            break
                    except Exception:
                        continue
            except Exception:
                pass
        foreground = self._active_window_controls(limit=80) if os.name == "nt" and self.prefer_uia else {"ok": False, "controls": []}
        processes = []
        try:
            import psutil
            for proc in psutil.process_iter(["pid", "name", "memory_percent"]):
                try:
                    processes.append({
                        "pid": int(proc.info.get("pid") or 0),
                        "name": str(proc.info.get("name") or "")[:120],
                        "memory_percent": round(float(proc.info.get("memory_percent") or 0.0), 2),
                    })
                except Exception:
                    continue
            processes = sorted(processes, key=lambda r: r.get("memory_percent", 0), reverse=True)[:40]
        except Exception:
            processes = []
        system = self._system_diagnose()
        roots = {k: str(v) for k, v in self.allowed_roots().items()}
        capabilities = self.windows_intel.capabilities(
            prefer_uia=self.prefer_uia, backend=self.backend, vision=self.vision, browser=self.browser
        )
        intelligence = self.windows_intel.compact_context(
            "", apps=apps, windows=windows, processes=processes, roots=roots,
            aliases=self.APP_ALIASES, capabilities=capabilities, system=system,
        )
        return {
            "ok": True,
            "apps": apps,
            "app_count": len(apps),
            "files": files[:90],
            "windows": windows,
            "processes": processes,
            "foreground": foreground,
            "system": system,
            "roots": roots,
            "capabilities": capabilities,
            "windows_intelligence": intelligence,
            "perception_profile": "windows_intelligence_v23",
            "policy": "OS-grounded local-first: real apps/windows/processes/files -> bounded UI -> explicit web only",
        }

    @staticmethod
    def _is_read_only_goal(goal: str) -> bool:
        """Return True when the user asks only to observe/report visible state.

        V22 treats explicit no-interaction language as a hard contract. This
        path must never call the mouse/keyboard backend or web recovery.
        """
        p = DesktopOperator._normalize_prompt(goal)
        explicit_no_input = any(x in p for x in (
            "hiçbir şeye tıklama", "hicbir seye tiklama", "tıklamadan", "tiklamadan",
            "dokunmadan", "hiçbir şeye dokunma", "hicbir seye dokunma",
            "fareyi hareket ettirme", "mouse hareket ettirme", "fareyi oynatma",
            "klavyeyi kullanma", "klavye kullanma", "sadece gözlemle", "sadece gozlemle",
            "salt okunur", "read only", "read-only",
        ))
        observe_intent = any(x in p for x in (
            "gözlemle", "gozlemle", "listele", "isimlerini", "adlarını", "adlarini",
            "hangi uygulamalar", "açık uygulama", "acik uygulama", "açık pencere", "acik pencere",
            "raporla", "say", "göster", "goster", "analiz et", "incele",
        ))
        window_observe = any(x in p for x in (
            "açık uygulama", "acik uygulama", "açık pencere", "acik pencere",
            "visible window", "running window", "ön plandaki uygulama", "on plandaki uygulama",
        ))
        # Positive mutation verbs make a prompt interactive unless the user
        # explicitly prohibited input above (e.g. "tıklamadan listele").
        mutating = any(x in p for x in (
            " tıkla", " tikla", " çift tık", " cift tik", " yaz", "yaz ", " seç", " sec",
            " aç", " ac", " kapat", " değiştir", " degistir", " ayarla", " kaydet",
            " oluştur", " olustur", " sürükle", " surukle", " taşı", " tasi",
        ))
        return bool(observe_intent and (explicit_no_input or window_observe) and (explicit_no_input or not mutating))

    def _visible_windows_snapshot(self, limit: int = 40) -> dict:
        """Read-only snapshot of real top-level visible Windows UIA windows."""
        if os.name != "nt" or not self.prefer_uia:
            return {"ok": False, "windows": [], "reason": "Windows UI Automation unavailable"}
        try:
            from pywinauto import Desktop
        except Exception as exc:
            return {"ok": False, "windows": [], "reason": f"pywinauto unavailable: {exc}"}
        rows = []
        seen = set()
        fg = self._foreground_handle()
        try:
            wins = Desktop(backend="uia").windows()
        except Exception as exc:
            return {"ok": False, "windows": [], "reason": str(exc)}
        for win in wins:
            if len(rows) >= max(1, min(int(limit), 80)):
                break
            try:
                title = self._window_title(win).strip()
                cls = self._window_class(win).lower()
                if not title or cls in {"progman", "workerw", "shell_traywnd"}:
                    continue
                try:
                    if hasattr(win, "is_visible") and not win.is_visible():
                        continue
                except Exception:
                    pass
                rect = win.rectangle()
                if rect.width() < 120 or rect.height() < 70:
                    continue
                meta = self._window_meta(win)
                key = (int(meta.get("handle") or 0), title)
                if key in seen:
                    continue
                seen.add(key)
                meta["foreground"] = bool(fg and int(meta.get("handle") or 0) == int(fg))
                rows.append(meta)
            except Exception:
                continue
        return {"ok": bool(rows), "windows": rows, "count": len(rows), "read_only": True,
                "reason": "visible top-level UIA windows" if rows else "No visible top-level windows found"}

    def _read_only_window_report(self, goal: str) -> dict:
        """Fulfil observation/listing goals without any input side effects."""
        snap = self._visible_windows_snapshot(limit=50)
        windows = list(snap.get("windows") or [])
        names = []
        for row in windows:
            title = str(row.get("title") or "").strip()
            proc = str(row.get("process") or "").strip()
            label = title or proc
            if label and label not in names:
                names.append(label)
        satisfied = bool(snap.get("ok") and names)
        if satisfied:
            listed = "\n".join(f"- {name}" for name in names[:30])
            answer = (
                "FINAL RESULT\n"
                "Açık uygulamalar / pencereler:\n" + listed +
                "\n\nDoğrulama: ✅ Windows UI Automation ile doğrulandı."
                "\nFare/klavye kullanımı: 0"
            )
        else:
            answer = (
                "FINAL RESULT\n"
                "Açık uygulamalar / pencereler:\n- Tespit edilemedi"
                "\n\nDoğrulama: ⚠️ Pencere kanıtı üretilemedi."
                "\nFare/klavye kullanımı: 0"
            )
        verification = {
            "satisfied": satisfied,
            "confidence": 99 if satisfied else 0,
            "reason": "Gerçek üst seviye Windows UIA pencereleri salt-okunur olarak okundu." if satisfied else str(snap.get("reason") or "Pencere kanıtı yok."),
            "next_goal": "" if satisfied else "Açık pencereleri Windows UI Automation ile tekrar gözlemle.",
            "mode": "v22_read_only_window_evidence",
        }
        return {
            "ok": satisfied, "done": satisfied, "verified": satisfied,
            "mode": "v22_read_only_window_report", "read_only": True,
            "input_actions": 0, "windows": windows, "window_names": names,
            "answer": answer, "verification": verification,
            "error": "" if satisfied else verification["reason"],
        }

    def _active_window_controls(self, limit: int = 120) -> dict:
        """Return rich, visible UI Automation metadata for the foreground window.

        V16 keeps stable ids only for a single observation frame. Decisions may
        reference an id OR a text target; the latter is re-resolved every frame
        so stale control ids no longer terminate the task.
        """
        if os.name != "nt" or not self.prefer_uia:
            return {"ok": False, "controls": [], "reason": "UIA unavailable"}
        try:
            import ctypes
            from pywinauto import Desktop
            hwnd = int(ctypes.windll.user32.GetForegroundWindow())
            if not hwnd:
                return {"ok": False, "controls": [], "reason": "no foreground window"}
            win = Desktop(backend="uia").window(handle=hwnd)
            rows = []
            max_rows = max(30, min(int(limit), 260))
            for child in win.descendants():
                if len(rows) >= max_rows:
                    break
                try:
                    info = child.element_info
                    name = str(getattr(info, "name", "") or "").strip()
                    ctype = str(getattr(info, "control_type", "") or "").strip()
                    automation_id = str(getattr(info, "automation_id", "") or "").strip()
                    class_name = str(getattr(info, "class_name", "") or "").strip()
                    framework_id = str(getattr(info, "framework_id", "") or "").strip()
                    help_text = ""
                    try:
                        help_text = str(getattr(info, "help_text", "") or "").strip()
                    except Exception:
                        pass
                    if not name and not automation_id and ctype not in {"Edit", "Document", "ComboBox", "List", "Tree", "Pane"}:
                        continue
                    try:
                        if hasattr(child, "is_visible") and not child.is_visible():
                            continue
                    except Exception:
                        pass
                    rect = child.rectangle()
                    if rect.width() < 2 or rect.height() < 2:
                        continue
                    state = {}
                    try:
                        state["enabled"] = bool(child.is_enabled())
                    except Exception:
                        pass
                    try:
                        state["toggle_state"] = int(child.get_toggle_state())
                    except Exception:
                        try:
                            state["toggle_state"] = int(child.iface_toggle.CurrentToggleState)
                        except Exception:
                            pass
                    try:
                        val = child.get_value()
                        if val not in (None, ""):
                            state["value"] = str(val)[:500]
                    except Exception:
                        pass
                    try:
                        state["selected"] = bool(child.is_selected())
                    except Exception:
                        pass
                    try:
                        state["checked"] = bool(child.get_toggle_state())
                    except Exception:
                        pass
                    rows.append({
                        "id": len(rows),
                        "name": name[:320],
                        "type": ctype[:100],
                        "automation_id": automation_id[:220],
                        "class_name": class_name[:160],
                        "framework_id": framework_id[:80],
                        "help_text": help_text[:420],
                        "x": int((rect.left + rect.right) / 2),
                        "y": int((rect.top + rect.bottom) / 2),
                        "left": int(rect.left), "top": int(rect.top),
                        "right": int(rect.right), "bottom": int(rect.bottom),
                        "state": state,
                    })
                except Exception:
                    continue
            return {"ok": True, "window": self._window_meta(win), "controls": rows}
        except Exception as exc:
            return {"ok": False, "controls": [], "reason": str(exc)}

    @staticmethod
    def _control_fingerprint(state: dict) -> str:
        rows = state.get("controls") or []
        packed = "|".join(
            f"{r.get('type')}:{r.get('name')}:{r.get('left')}:{r.get('top')}:{json.dumps(r.get('state') or {}, sort_keys=True, ensure_ascii=False)}"
            for r in rows[:100]
        )
        win = state.get("window") or {}
        return f"{win.get('handle')}::{win.get('title')}::{packed}"

    @staticmethod
    def requires_goal_verification(prompt: str) -> bool:
        p = DesktopOperator._normalize_prompt(prompt)
        settings_subject = any(x in p for x in (
            "ayar", "mikrofon", "kamera", "wifi", "wi-fi", "bluetooth", "ses", "sound",
            "ekran", "görüntü", "goruntu", "bildirim", "konum", "izin", "gizlilik", "privacy",
            "başlangıç", "baslangic", "varsayılan", "varsayilan"
        ))
        change_verb = any(x in p for x in (
            " aç", "aç ", " ac", "ac ", "kapat", "etkinleştir", "etkinlestir", "devre dışı", "devre disi",
            "izin ver", "değiştir", "degistir", "düzelt", "duzelt", "seç", "sec", "tıkla", "tikla",
            "ayarla", "aktif", "pasif", "kaydet", "oluştur", "olustur", "yaz"
        ))
        compound_ui = any(x in p for x in (" tıkla", " tikla", " kaydet", " yaz", " oluştur", " olustur", " seç", " sec"))
        return bool((settings_subject and change_verb) or compound_ui or MissionEngine.needs_mission_controller(prompt))

    def verify_milestone(self, action: dict, result: dict, out_dir: Path) -> dict:
        """Turan 2.0 per-milestone verifier.

        Act and Verify are deliberately separate. A method returning ok=True is
        not automatically proof that the intended user-visible result exists.
        Strong local evidence wins; ambiguous UI goals use the existing FAST/UIA
        goal gate.
        """
        name = str(action.get("action") or "")
        goal = str(action.get("goal") or action.get("_goal") or action.get("_success") or "").strip()
        success = str(action.get("_success") or goal).strip()

        if not bool(action.get("_verify", True)):
            return {"satisfied": True, "confidence": 99, "reason": "Bu capability kendi veri sonucuyla doğrulanır.", "mode": "capability_self_evidence", "next_goal": ""}

        if name == "open_app":
            app = str(action.get("name") or "").strip()
            ok = bool(app) and self._foreground_matches(app)
            if not ok and app:
                try:
                    ok = self._find_app_window(app) is not None
                except Exception:
                    ok = False
            return {"satisfied": ok, "confidence": 99 if ok else 25, "reason": f"Uygulama pencere doğrulaması: {app}", "mode": "window_process_gate", "next_goal": "" if ok else f"{app} uygulamasını görünür şekilde aç ve ön plana getir."}

        if name == "open_settings":
            state = self._active_window_controls(limit=50)
            title = self._norm_label(str((state.get("window") or {}).get("title") or ""))
            ok = any(x in title for x in ("ayarlar", "settings"))
            return {"satisfied": ok, "confidence": 98 if ok else 20, "reason": f"Settings pencere başlığı: {title}", "mode": "settings_window_gate", "next_goal": "" if ok else success}

        if name == "visible_create_folder":
            path = Path(str(result.get("path") or "")) if result.get("path") else None
            ok = bool(path and path.exists() and path.is_dir())
            return {"satisfied": ok, "confidence": 100 if ok else 0, "reason": "Klasör disk üzerinde kontrol edildi.", "mode": "filesystem_gate", "next_goal": "" if ok else success}

        if name in {"visible_vscode_write_file", "visible_notepad_write_file", "verify_text_file"}:
            path = Path(str(result.get("path") or "")) if result.get("path") else None
            ok = bool(result.get("verified", False)) or bool(path and path.exists() and path.is_file())
            return {"satisfied": ok, "confidence": 100 if ok else 0, "reason": "Dosya disk üzerinde kontrol edildi.", "mode": "filesystem_gate", "next_goal": "" if ok else success}

        if name in {"type_in_app", "verify_app_text"}:
            verification = result.get("verification") if isinstance(result, dict) else None
            ok = bool(result.get("verified", False)) if isinstance(result, dict) else False
            if isinstance(verification, dict):
                ok = ok or bool(verification.get("verified", False))
            app = str(action.get("app") or result.get("app") or "") if isinstance(result, dict) else str(action.get("app") or "")
            wanted = str(action.get("contains") or action.get("text") or "")
            return {
                "satisfied": ok, "confidence": 100 if ok else 0,
                "reason": f"{app} içindeki beklenen metin Windows UI Automation ile doğrulandı." if ok else f"{app} içinde beklenen metin doğrulanamadı.",
                "mode": "v22_3_app_text_gate", "next_goal": "" if ok else (success or f"{app} içinde '{wanted}' metnini doğrula"),
            }

        if name == "human_ui_goal":
            verification = result.get("verification") if isinstance(result, dict) else None
            if isinstance(verification, dict) and verification.get("satisfied"):
                return {"satisfied": True, "confidence": int(verification.get("confidence", 90) or 90), "reason": str(verification.get("reason") or "Human UI goal doğrulandı."), "mode": "human_ui_internal_gate", "next_goal": ""}
            if bool(result.get("done")):
                check = self.verify_goal(goal or success, out_dir)
                check["mode"] = "human_ui_post_gate"
                return check
            return {"satisfied": False, "confidence": 10, "reason": str(result.get("error") or "Human UI hedefi done olmadı."), "mode": "human_ui_gate", "next_goal": goal or success}

        if name == "open_path":
            try:
                p = self._safe_path(str(action.get("path") or ""))
                ok = p.exists()
            except Exception:
                ok = False
            return {"satisfied": ok, "confidence": 95 if ok else 0, "reason": "İstenen kullanıcı yolu mevcut.", "mode": "path_gate", "next_goal": "" if ok else success}

        # Unknown visible milestone: inspect the current UI rather than trusting
        # the action return code. This is bounded by TaskEngine recovery limits.
        check = self.verify_goal(success or goal, out_dir)
        check["mode"] = "turan2_generic_milestone_gate"
        return check

    def verify_goal(self, goal: str, out_dir: Path) -> dict:
        """Independent completion gate with deterministic state evidence first.

        A window being open is never enough. For toggle-like Windows settings,
        V16 can prove the requested state directly from UI Automation without
        spending a model call. Ambiguous goals fall back to the FAST verifier.
        """
        state = self._active_window_controls(limit=200)
        controls = state.get("controls") or []
        deterministic = AutonomyResolver.deterministic_goal_evidence(goal, controls)
        if deterministic:
            deterministic["window"] = state.get("window")
            deterministic["control_count"] = len(controls)
            return deterministic

        screenshot = out_dir / f"goal_verify_{int(time.time()*1000)}.png"
        try:
            self.vision.screenshot(screenshot)
        except Exception:
            screenshot = None
        prompt = (
            "Bir Windows görev tamamlanma denetçisisin. Kullanıcının HEDEFİ gerçekten tamamlanmış mı karar ver. "
            "Bir pencerenin açılmış olması tek başına başarı değildir. Ayar değiştirme hedeflerinde ilgili ayarın istenen durumda olduğuna "
            "control name/automation_id/toggle_state/value/selected gibi kanıtlarla emin ol. Dosya/uygulama hedefinde görünür sonuç kanıtı ara. "
            "Emin değilsen satisfied=false. "
            "Yalnız JSON: {\"satisfied\":false,\"confidence\":0,\"reason\":\"\",\"next_goal\":\"hedefi tamamlamak için kısa sonraki UI hedefi\"}.\n"
            f"HEDEF: {goal}\n"
            f"PENCERE: {json.dumps(state.get('window') or {}, ensure_ascii=False)[:3000]}\n"
            f"KONTROLLER: {json.dumps(controls[:200], ensure_ascii=False)[:32000]}"
        )
        try:
            raw = self.llm.chat("fast", [{"role":"user","content":prompt}], json_mode=True)
            row = self.llm.parse_json(raw)
        except Exception as exc:
            row = {"satisfied": False, "confidence": 0, "reason": f"FAST verifier failed: {exc}", "next_goal": goal}
        satisfied = bool(row.get("satisfied")) and int(row.get("confidence", 0) or 0) >= 72
        row["satisfied"] = satisfied
        row["mode"] = "uia_fast_goal_gate"
        row["window"] = state.get("window")
        row["control_count"] = len(controls)
        if screenshot is not None:
            row["screenshot"] = str(screenshot)
        return row

    def verify_mission_goal(self, goal: str, out_dir: Path, completed: list[dict] | None = None) -> dict:
        """V18 final objective gate using action evidence + current user session.

        A compound mission is not considered complete merely because its plan
        ran out.  Strong deterministic action evidence is accepted first;
        otherwise FAST judges a compact local perception snapshot and a final
        screenshot analysis.  Uncertainty means satisfied=false.
        """
        completed = list(completed or [])[-20:]
        parsed = []
        for row in completed:
            action = dict(row.get("action") or {}) if isinstance(row, dict) else {}
            raw = str(row.get("result") or "") if isinstance(row, dict) else ""
            obj = None
            try:
                obj = json.loads(raw)
            except Exception:
                obj = None
            parsed.append({"action": action, "result": obj if isinstance(obj, dict) else raw[:1800]})

        pnorm = self._normalize_prompt(goal)
        # V22 exact read-only evidence. Never ask a model to reinterpret a
        # successful UIA window enumeration; that could drift into unrelated
        # recovery such as web/account help.
        if self._is_read_only_goal(goal):
            for item in parsed:
                action = item.get("action") or {}
                result = item.get("result")
                if str(action.get("action") or "") == "human_ui_goal" and isinstance(result, dict):
                    if result.get("mode") == "v22_read_only_window_report" and result.get("verified") and result.get("windows"):
                        return {"satisfied": True, "confidence": 99,
                                "reason": "Açık pencereler salt-okunur Windows UIA kanıtıyla doğrulandı.",
                                "next_goal": "", "mode": "v22_exact_read_only_evidence",
                                "windows": result.get("windows")[:30], "answer": result.get("answer", "")}
            return {"satisfied": False, "confidence": 0, "reason": "Salt-okunur pencere kanıtı üretilemedi.",
                    "next_goal": "Açık pencereleri Windows UI Automation ile tekrar gözlemle.",
                    "mode": "v22_exact_read_only_evidence"}
        # V22.3 exact local app-text evidence. A verified UIA text result is
        # stronger than asking a model to reinterpret the screen and prevents
        # local Notepad tasks from drifting into unrelated browser recovery.
        app_text_checks = [x for x in parsed if str((x.get("action") or {}).get("action")) in {"type_in_app", "verify_app_text"}]
        if app_text_checks:
            verified_rows = []
            for item in app_text_checks:
                result = item.get("result")
                if not isinstance(result, dict):
                    continue
                verification = result.get("verification") if isinstance(result.get("verification"), dict) else {}
                if result.get("verified") or verification.get("verified"):
                    verified_rows.append(item)
            if verified_rows and any(k in pnorm for k in ("yaz", "metin", "not defteri", "notepad")):
                return {"satisfied": True, "confidence": 100,
                        "reason": "Uygulama içindeki metin UI Automation ile birebir doğrulandı.",
                        "next_goal": "", "mode": "v22_3_exact_app_text_evidence"}

        # Exact filesystem verification is stronger than visual guessing.
        file_checks = [x for x in parsed if str((x.get("action") or {}).get("action")) == "verify_text_file"]
        if file_checks and any(isinstance(x.get("result"), dict) and x["result"].get("ok") and x["result"].get("verified", True) for x in file_checks):
            if any(k in pnorm for k in ("dosya", "kaydet", "oluştur", "olustur", ".py", ".txt", ".js", ".html")):
                return {"satisfied": True, "confidence": 99, "reason": "Dosya hedefi disk üzerinde verify_text_file ile doğrulandı.", "next_goal": "", "mode": "v18_exact_file_evidence"}

        install_checks = [x for x in parsed if str((x.get("action") or {}).get("action")) == "software_verify"]
        if install_checks and any(isinstance(x.get("result"), dict) and x["result"].get("installed") for x in install_checks):
            if any(k in pnorm for k in ("kur", "kurulum", "yükle", "yukle", "indir")) and not any(k in pnorm for k in ("aç", "ac", "kullan", "göster", "goster")):
                return {"satisfied": True, "confidence": 99, "reason": "Yazılım kurulumu paket kimliğiyle doğrulandı.", "next_goal": "", "mode": "v18_exact_install_evidence"}

        state = self._active_window_controls(limit=180)
        env = {}
        try:
            env = self._environment_scan()
        except Exception as exc:
            env = {"ok": False, "error": str(exc)}
        visual = {}
        image = out_dir / f"mission_verify_{int(time.time()*1000)}.png"
        try:
            self.vision.screenshot(image)
            visual = self.vision.analyze(image, "Görev sonundaki ekranda hangi uygulama, dosya, sayfa veya ayar sonucu görünür? Yalnız gözlenen kanıtı kısa yaz.")
        except Exception as exc:
            visual = {"ok": False, "error": str(exc)}

        evidence = {
            "completed": parsed[-14:],
            "window": state.get("window"),
            "controls": (state.get("controls") or [])[:100],
            "windows": (env.get("windows") or [])[:15],
            "files": (env.get("files") or [])[:45],
            "processes": (env.get("processes") or [])[:20],
            "visual": visual,
        }
        prompt = (
            "Bir Windows görev bitiş denetçisisin. Kullanıcının TÜM HEDEFİ tamamlandıysa true de. "
            "Sadece bir uygulamanın açılması, çok adımlı görevin tamamlandığı anlamına gelmez. "
            "Tamamlanan eylem kanıtları, açık pencere/UIA, dosya listesi ve son ekran kanıtını birlikte değerlendir. "
            "Emin değilsen satisfied=false ve next_goal alanında eksik olan TEK sonraki sonucu söyle. "
            "Yalnız JSON: {\"satisfied\":false,\"confidence\":0,\"reason\":\"\",\"next_goal\":\"\"}.\n"
            f"TÜM HEDEF: {goal}\n"
            f"KANIT: {json.dumps(evidence, ensure_ascii=False, default=str)[:42000]}"
        )
        try:
            raw = self.llm.chat("fast", [{"role": "user", "content": prompt}], json_mode=True)
            row = self.llm.parse_json(raw)
            if not isinstance(row, dict):
                row = {}
        except Exception as exc:
            row = {"satisfied": False, "confidence": 0, "reason": f"Mission verifier failed: {exc}", "next_goal": goal}
        try:
            confidence = int(row.get("confidence", 0) or 0)
        except Exception:
            confidence = 0
        row["satisfied"] = bool(row.get("satisfied")) and confidence >= 75
        row["confidence"] = confidence
        row["mode"] = "v18_mission_gate"
        row["image"] = str(image) if image.exists() else ""
        return row

    def _research_ui_goal(self, goal: str, window_title: str = "") -> str:
        """Bounded research fallback used only after visible UI progress stalls."""
        try:
            q = f"Windows 11 {window_title} {goal} nasıl yapılır official documentation"[:500]
            row = self.deep_research.research(q, limit=max(3, min(int(self._get("features.human_operator.research_sources", 5)), 8)))
            if not row.get("ok"):
                return ""
            summary = str(row.get("summary") or row.get("answer") or row.get("result") or "")
            if not summary:
                # Preserve useful source snippets without leaking huge context.
                summary = json.dumps(row.get("sources") or row, ensure_ascii=False, default=str)
            return summary[:9000]
        except Exception:
            return ""

    def _goal_target_app(self, goal: str) -> str:
        """Resolve an explicitly named application from a UI goal.

        The target is a *lock*, not a suggestion. If a goal names Notepad,
        VS Code, Settings, Chrome, etc. the generic UI loop must not silently
        operate on Turan's own Edge control panel merely because it currently
        has focus.
        """
        p = self._normalize_prompt(goal)
        for alias, canonical in sorted(self.APP_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
            if self._normalize_prompt(alias) in p:
                return canonical
        # Generic installed applications are discovered from the Start Menu /
        # desktop catalog. This turns target-lock into an OS capability rather
        # than a growing table of one-off application fixes.
        requested = self._requested_app_from_prompt(goal)
        return str(requested or "")

    def _goal_allows_research(self, goal: str) -> bool:
        p = self._normalize_prompt(goal)
        explicit = any(x in p for x in (
            "internetten", "internette", "webden", "web'den", "google",
            "araştır", "arastir", "kaynak bul", "resmi dokuman", "documentation",
        ))
        target = self._goal_target_app(goal)
        return bool(explicit or target in {"Google Chrome", "Microsoft Edge"})

    def _ensure_goal_target_window(self, goal: str, out_dir: Path) -> dict:
        target = self._goal_target_app(goal)
        if not target:
            return {"ok": True, "target_app": "", "locked": False}
        if self._foreground_matches(target):
            return {"ok": True, "target_app": target, "locked": True, "method": "already_foreground"}
        focus = self._focus_known_app(target)
        if focus.get("ok"):
            return {"ok": True, "target_app": target, "locked": True, "method": "focus_existing", "window": focus.get("window") or {}}
        opened = self.open_app(target, out_dir)
        ok = bool(opened.get("ok", True)) and self._foreground_matches(target)
        if not ok:
            ready = self._wait_for_app_foreground(target, timeout=5.0)
            ok = bool(ready)
        return {"ok": ok, "target_app": target, "locked": True, "method": "open_app", "result": opened}

    def _visible_control_action(self, target: dict, action: str, text: str = "") -> dict:
        """Perform one user-visible mouse/keyboard action on a resolved UIA control."""
        label = str(target.get("name") or target.get("automation_id") or target.get("type") or "hedef")
        if self._looks_risky(label) or (text and self._looks_risky(text)):
            raise OperatorError("Human Operator riskli UI kontrolü/metni seçti; durduruldu.")
        x, y = int(target.get("x", 0)), int(target.get("y", 0))
        if x <= 0 or y <= 0:
            raise OperatorError("Human Operator hedef kontrol koordinatını çözemedi.")
        self.backend.move_to(x, y, self.mouse_duration)
        time.sleep(max(.16, self.hover_before_click))
        if action == "double_click":
            self.backend.double_click(x, y)
        elif action == "click":
            self.backend.click(x, y)
        elif action == "type":
            self.backend.click(x, y)
            time.sleep(.12)
            self.backend.type_text(str(text)[:4000])
        else:
            raise OperatorError(f"Görünür kontrol eylemi desteklenmiyor: {action}")
        return {"target": label, "x": x, "y": y, "action": action}

    def _human_ui_goal(self, goal: str, out_dir: Path, knowledge: str = "") -> dict:
        """V16 persistent observe -> decide -> act -> verify user-session loop.

        Important differences from V15.x:
        * control_id is optional; text/intent is re-resolved every observation.
        * toggle-state goals can be executed and verified deterministically.
        * a missing/stale UIA control falls back to visible vision instead of
          immediately ending the task.
        * repeated no-progress triggers bounded web research, then the operator
          retries the original goal rather than returning a fake completion.
        """
        if self._looks_risky(goal):
            raise OperatorError("Bu UI hedefi otomatik operatör kapsamı dışında.")
        if self._is_read_only_goal(goal):
            return self._read_only_window_report(goal)
        trace = []
        target_lock = self._ensure_goal_target_window(goal, out_dir)
        if not target_lock.get("ok"):
            return {"ok": False, "done": False, "mode": "v22_4_target_lock_failed", "steps": trace,
                    "error": f"Hedef uygulama ön plana getirilemedi: {target_lock.get('target_app') or 'bilinmiyor'}"}
        target_app = str(target_lock.get("target_app") or "")
        research_allowed = self._goal_allows_research(goal)
        if target_app:
            trace.append({"step": 0, "target_lock": target_lock})
        max_steps = max(4, min(int(self._get("features.human_operator.max_steps", 30)), 40))
        max_seconds = max(15.0, min(float(self._get("features.human_operator.max_seconds", 75)), 180.0))
        deadline = time.monotonic() + max_seconds
        stagnant = 0
        research_rounds = 0
        notes = str(knowledge or "")[:9000]

        for step in range(1, max_steps + 1):
            if time.monotonic() >= deadline:
                return {"ok": False, "done": False, "mode": "v22_timeout", "steps": trace,
                        "error": f"Human UI goal {max_seconds:.0f}s zaman sınırına ulaştı; sahte completed yapılmadı."}
            before = self._active_window_controls(limit=220)
            controls = before.get("controls") or []
            window = before.get("window") or {}

            # V22.4 TARGET LOCK: an explicitly named local app owns the mission.
            # Never let the currently focused Turan/ChatGPT browser become the
            # accidental target just because it has a large UIA tree.
            if target_app and not self._foreground_matches(target_app):
                refocus = self._focus_known_app(target_app)
                if not refocus.get("ok"):
                    try:
                        opened = self.open_app(target_app, out_dir)
                        refocus = {"ok": bool(opened.get("ok", True)) and self._foreground_matches(target_app), "opened": opened}
                    except Exception as exc:
                        refocus = {"ok": False, "error": str(exc)}
                trace.append({"step": step, "decision": "target_refocus", "target_app": target_app, "result": refocus})
                if not refocus.get("ok"):
                    return {"ok": False, "done": False, "mode": "v22_4_target_lock_lost", "steps": trace,
                            "error": f"Hedef pencere kilidi kaybedildi: {target_app}"}
                stagnant = 0
                continue

            # Fast deterministic state path. This is especially important for
            # Windows Settings switches such as microphone, Wi-Fi and Bluetooth.
            direct = AutonomyResolver.direct_toggle_candidate(goal, controls)
            if direct and direct.get("already_satisfied"):
                check = AutonomyResolver.deterministic_goal_evidence(goal, controls) or {}
                trace.append({"step": step, "decision": "state_already_satisfied", "control": direct, "verification": check})
                return {"ok": True, "done": True, "mode": "v16_direct_state", "steps": trace, "verification": check}
            if direct and not direct.get("already_satisfied"):
                try:
                    actrow = self._visible_control_action(direct, "click")
                    trace.append({"step": step, "decision": "direct_toggle", "control": direct, "action_result": actrow})
                    time.sleep(float(self._get("features.human_operator.verify_wait", .55)))
                    after = self._active_window_controls(limit=220)
                    evidence = AutonomyResolver.deterministic_goal_evidence(goal, after.get("controls") or [])
                    trace[-1]["verification"] = evidence or {"satisfied": False}
                    if evidence:
                        return {"ok": True, "done": True, "mode": "v16_direct_state", "steps": trace, "verification": evidence}
                    stagnant = 0
                    continue
                except Exception as exc:
                    trace.append({"step": step, "direct_toggle_error": str(exc), "control": direct})

            # If UI Automation exposes nothing useful, do not hard-stop. Use
            # the visible Vision operator, then independently verify the goal.
            if not controls:
                try:
                    fallback = self._ui_goal(goal, out_dir)
                    trace.append({"step": step, "vision_fallback": fallback, "window": window})
                    check = self.verify_goal(goal, out_dir)
                    trace[-1]["verification"] = check
                    if check.get("satisfied"):
                        return {"ok": True, "done": True, "mode": "v16_vision_verified", "steps": trace, "verification": check}
                except Exception as exc:
                    trace.append({"step": step, "vision_fallback_error": str(exc), "window": window})
                stagnant += 1
            else:
                prompt = (
                    "Windows uygulamasını bir insan gibi, kullanıcının gözünün önünde kullanan yerel operatörsün. "
                    "Aktif pencerenin UI Automation kontrollerinden yalnızca BİR sonraki güvenli adımı seç. "
                    "control_id biliyorsan ver; bilmiyorsan target alanına kontrolün görünen adını yaz. control_id ZORUNLU DEĞİL. "
                    "Hedef gerçekten bittiyse done seç. Takıldıysan vision veya research seç. "
                    "Shell/CMD/PowerShell/registry/UAC/admin/güvenlik kapatma/format/reset/uninstall yok. "
                    "Parola, PIN, ödeme veya gizli bilgi yazma. Rastgele onay kutusu işaretleme. "
                    "Yalnız JSON: {\"action\":\"click|double_click|type|hotkey|wait|done|vision|research\","
                    "\"control_id\":null,\"target\":\"görünen kontrol adı\",\"text\":\"\",\"keys\":[],\"reason\":\"\"}.\n"
                    f"HEDEF: {goal}\n"
                    f"HEDEF UYGULAMA KİLİDİ: {target_app or 'yok'}; bu pencere dışında işlem yapma.\n"
                    f"WEB ARAŞTIRMA İZNİ: {'EVET' if research_allowed else 'HAYIR'}; HAYIR ise research seçme.\n"
                    f"ARAŞTIRMA NOTU: {notes[:9000]}\n"
                    f"PENCERE: {json.dumps(window, ensure_ascii=False)[:2600]}\n"
                    f"KONTROLLER: {json.dumps(controls[:180], ensure_ascii=False)[:30000]}"
                )
                try:
                    raw = self.llm.chat("fast", [{"role": "user", "content": prompt}], json_mode=True)
                    row = self.llm.parse_json(raw)
                    if not isinstance(row, dict):
                        row = {"action": "vision", "reason": "FAST non-dict"}
                except Exception as exc:
                    row = {"action": "vision", "reason": f"FAST JSON failed: {exc}"}
                act = str(row.get("action") or "").lower()
                frame = {"step": step, "decision": row, "window": window}
                trace.append(frame)

                if act == "done":
                    check = self.verify_goal(goal, out_dir)
                    frame["done_verification"] = check
                    if check.get("satisfied"):
                        return {"ok": True, "done": True, "mode": "v16_uia_fast", "steps": trace, "verification": check}
                    next_goal = str(check.get("next_goal") or "").strip()
                    if next_goal:
                        notes = (notes + "\nVerifier next goal: " + next_goal)[-9000:]
                    stagnant += 1
                    continue

                if act == "research":
                    if not research_allowed:
                        frame["research_blocked"] = "Yerel hedefte web araştırması açıkça istenmedi."
                        act = "vision"
                    elif research_rounds < 2:
                        research_rounds += 1
                        learned = self._research_ui_goal(goal, str(window.get("title") or ""))
                        frame["research"] = learned[:9000]
                        if learned:
                            notes = (notes + "\n" + learned)[-9000:]
                            stagnant = 0
                            continue
                    act = "vision"

                if act == "vision":
                    try:
                        vis = self._ui_goal(goal, out_dir)
                        frame["vision_action"] = vis
                        check = self.verify_goal(goal, out_dir)
                        frame["vision_verification"] = check
                        if check.get("satisfied"):
                            return {"ok": True, "done": True, "mode": "v16_uia_to_vision", "steps": trace, "verification": check}
                        stagnant = 0 if vis.get("ok") else stagnant + 1
                    except Exception as exc:
                        frame["vision_action_error"] = str(exc)
                        stagnant += 1
                elif act == "wait":
                    time.sleep(.7)
                    stagnant += 1
                elif act == "hotkey":
                    keys = tuple(str(x).lower() for x in (row.get("keys") or []))
                    if keys not in self.HOTKEYS:
                        frame["hotkey_error"] = "izinli olmayan hotkey"
                        stagnant += 1
                    else:
                        self.backend.hotkey(*keys)
                        time.sleep(float(self._get("features.human_operator.verify_wait", .55)))
                        after = self._active_window_controls(limit=220)
                        changed = self._control_fingerprint(before) != self._control_fingerprint(after)
                        frame["verified_change"] = changed
                        stagnant = 0 if changed else stagnant + 1
                elif act == "press":
                    key = str(row.get("key") or "").lower().strip()
                    if key == "escape": key = "esc"
                    if key not in self.SAFE_PRESS_KEYS:
                        frame["press_error"] = "izinli olmayan tek tuş"
                        stagnant += 1
                    else:
                        self.backend.press(key)
                        time.sleep(float(self._get("features.human_operator.verify_wait", .55)))
                        after = self._active_window_controls(limit=220)
                        changed = self._control_fingerprint(before) != self._control_fingerprint(after)
                        frame["verified_change"] = changed
                        stagnant = 0 if changed else stagnant + 1
                elif act == "scroll":
                    try:
                        amount = int(row.get("scroll", 0) or 0)
                    except Exception:
                        amount = 0
                    amount = max(-8, min(8, amount))
                    if amount == 0:
                        amount = -3
                    self.backend.scroll(amount)
                    time.sleep(.45)
                    frame["scroll_amount"] = amount
                    stagnant = 0
                elif act in {"click", "double_click", "type"}:
                    target = AutonomyResolver.resolve_control(goal, controls, row)
                    if target is None:
                        # This replaces the V15.x fatal "control_id üretmedi" path.
                        hint = str(row.get("target") or row.get("reason") or "").strip()
                        frame["control_resolve"] = "no_match"
                        if hint:
                            try:
                                vis = self._click_visual(out_dir, hint, act == "double_click")
                                frame["visual_recovery"] = vis
                                if act == "type":
                                    time.sleep(.12)
                                    self.backend.type_text(str(row.get("text") or "")[:4000])
                                time.sleep(float(self._get("features.human_operator.verify_wait", .55)))
                                after = self._active_window_controls(limit=220)
                                changed = self._control_fingerprint(before) != self._control_fingerprint(after)
                                frame["verified_change"] = changed
                                stagnant = 0 if changed else stagnant + 1
                            except Exception as exc:
                                frame["visual_recovery_error"] = str(exc)
                                stagnant += 1
                        else:
                            try:
                                vis = self._ui_goal(goal, out_dir)
                                frame["visual_recovery"] = vis
                                check = self.verify_goal(goal, out_dir)
                                frame["visual_recovery_verification"] = check
                                if check.get("satisfied"):
                                    return {"ok": True, "done": True, "mode": "v16_missing_id_vision", "steps": trace, "verification": check}
                                stagnant = 0 if vis.get("ok") else stagnant + 1
                            except Exception as exc:
                                frame["visual_recovery_error"] = str(exc)
                                stagnant += 1
                    else:
                        frame["resolved_control"] = target
                        try:
                            self._visible_control_action(target, act, str(row.get("text") or ""))
                            time.sleep(float(self._get("features.human_operator.verify_wait", .55)))
                            after = self._active_window_controls(limit=220)
                            changed = self._control_fingerprint(before) != self._control_fingerprint(after)
                            frame["verified_change"] = changed
                            if not changed and act in {"click", "double_click"}:
                                hint = str(target.get("name") or target.get("automation_id") or target.get("type") or "")
                                try:
                                    vis = self._click_visual(out_dir, hint, act == "double_click")
                                    frame["visual_retry"] = vis
                                    time.sleep(.35)
                                    after2 = self._active_window_controls(limit=220)
                                    changed = self._control_fingerprint(before) != self._control_fingerprint(after2)
                                    frame["verified_change_after_retry"] = changed
                                except Exception as exc:
                                    frame["visual_retry_error"] = str(exc)
                            stagnant = 0 if changed else stagnant + 1
                        except Exception as exc:
                            frame["action_error"] = str(exc)
                            stagnant += 1
                else:
                    frame["decision_error"] = f"bilinmeyen eylem: {act}"
                    stagnant += 1

            # Persistent recovery. The goal stays locked while the method of
            # reaching it changes.
            if stagnant >= 2 and research_rounds < 2 and research_allowed:
                research_rounds += 1
                learned = self._research_ui_goal(goal, str(window.get("title") or ""))
                trace.append({"step": step, "auto_research_round": research_rounds, "knowledge": learned[:9000]})
                if learned:
                    notes = (notes + "\n" + learned)[-9000:]
                stagnant = 0
            elif stagnant >= 2 and not research_allowed:
                trace.append({"step": step, "research_blocked": "Yerel UI hedefi web recovery kullanamaz."})

            # Cheap deterministic completion check every loop; full FAST gate
            # remains for explicit done/final verification.
            now_state = self._active_window_controls(limit=220)
            evidence = AutonomyResolver.deterministic_goal_evidence(goal, now_state.get("controls") or [])
            if evidence:
                trace.append({"step": step, "post_step_verification": evidence})
                return {"ok": True, "done": True, "mode": "v16_persistent", "steps": trace, "verification": evidence}

        final = self.verify_goal(goal, out_dir)
        if final.get("satisfied"):
            return {"ok": True, "done": True, "mode": "v16_final_gate", "steps": trace, "verification": final}
        return {
            "ok": False, "done": False, "mode": "v16_persistent", "steps": trace,
            "verification": final,
            "error": "FULL VISIBLE AUTONOMY maksimum adım sınırına ulaştı; hedef doğrulanamadı."
        }

    def _software_install_ui(self, app_name: str, out_dir: Path) -> dict:
        """Drive a visible installer wizard if one appears; otherwise no-op.

        UAC secure desktop is intentionally not automated. The user may need to
        press Yes there. Once the regular installer window appears, UIA/FAST
        handles Next/Install/Finish and rejects risky/optional-bundle targets.
        """
        if os.name != "nt" or not self.prefer_uia:
            return {"ok": True, "skipped": True, "reason": "UIA unavailable; verification will decide"}
        tokens = [t for t in self._norm_label(app_name).split() if len(t) >= 3]
        deadline = time.monotonic() + float(self._get("features.software_operator.installer_window_wait", 12))
        candidate = None
        while time.monotonic() < deadline:
            try:
                from pywinauto import Desktop
                for win in Desktop(backend="uia").windows():
                    try:
                        title = self._window_title(win)
                        nt = self._norm_label(title)
                        cls = self._window_class(win).lower()
                        rect = win.rectangle()
                        if not title or rect.width() < 220 or rect.height() < 120:
                            continue
                        if "turan ai" in nt or "google chrome" in nt or cls in {"progman", "workerw", "shell_traywnd"}:
                            continue
                        installer_word = any(x in nt for x in ("setup", "install", "installer", "kurulum", "yükleyici", "yukleyici"))
                        app_word = bool(tokens and any(t in nt for t in tokens[:5]))
                        if installer_word or app_word:
                            candidate = win
                            break
                    except Exception:
                        continue
                if candidate is not None:
                    break
            except Exception:
                pass
            time.sleep(.5)
        if candidate is None:
            return {"ok": True, "skipped": True, "reason": "Görünür installer penceresi bulunmadı; winget doğrulaması yapılacak."}
        try:
            title = self._window_title(candidate)
            # Generic activation does not require canonical app matching.
            try:
                if candidate.is_minimized(): candidate.restore()
            except Exception:
                pass
            try: candidate.set_focus()
            except Exception: pass
            try:
                rect = candidate.rectangle()
                self.backend.move_to(int((rect.left+rect.right)/2), int(rect.top+18), min(self.mouse_duration,.8))
                self.backend.click()
            except Exception:
                pass
            time.sleep(.4)
            goal = (
                f"{app_name} kurulumunu tamamla. Yalnız varsayılan güvenli kurulum seçeneklerini kullan. "
                "Next/İleri, Install/Kur ve Finish/Bitir gibi gerekli adımları görünür şekilde yap. "
                "Ek yazılım, reklam teklifi, tarayıcı eklentisi, varsayılan tarayıcı değiştirme, veri paylaşımı/telemetri gibi isteğe bağlı kutuları kabul etme. "
                "UAC güvenli masaüstü görünürse kullanıcı onayını bekle. Kurulum bittiyse done seç."
            )
            row = self._human_ui_goal(goal, out_dir)
            row["installer_window"] = title
            return row
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def _research_app_usage(self, app_name: str, question: str, out_dir: Path) -> dict:
        app = re.sub(r"\s+", " ", str(app_name or "")).strip()[:120]
        if not app:
            raise OperatorError("Araştırılacak uygulama adı boş.")
        q = f"{app} official documentation kullanım rehberi Windows {question}"[:500]
        visible = self._visible_google_search(q, out_dir)
        deep = self.deep_research.research(q, limit=int(self._get("features.browser.deep_research_sources", 8)))
        return {"ok": bool(deep.get("ok")), "app": app, "query": q, "visible": visible, **deep}

    def _software_prepare(self, name: str, out_dir: Path) -> dict:
        requested = re.sub(r"\s+", " ", str(name or "")).strip()[:120]
        if not requested:
            raise OperatorError("Program adı boş.")
        # Local-first. If the application already exists in Desktop/Start Menu
        # or at a known executable path, do not download it.
        catalog = self._app_catalog()
        choice = self._fuzzy_app_choice(requested, [r.get("label", "") for r in catalog])
        if choice:
            row = next((r for r in catalog if r.get("label") == choice), {})
            return {"ok": True, "name": requested, "already_installed": True, "resolved": {"name": choice, "source": row.get("source", "catalog"), "catalog": row}}
        canonical = self._canonical_app(requested)
        known_path = self._known_app_path(canonical)
        if known_path:
            return {"ok": True, "name": requested, "already_installed": True, "resolved": {"name": canonical, "source": "known_path", "path": str(known_path)}}
        # A previously downloaded installer is surfaced but never auto-executed.
        likely = []
        qn = self._norm_label(requested)
        for root_name in ("downloads", "desktop"):
            root = self.allowed_roots().get(root_name)
            if not root:
                continue
            try:
                for p in root.rglob("*"):
                    if not p.is_file() or p.suffix.lower() not in {".exe", ".msi", ".msix", ".appx"}:
                        continue
                    score = difflib.SequenceMatcher(None, qn, self._norm_label(p.stem)).ratio()
                    if score >= .62:
                        likely.append({"path": str(p.resolve()), "score": round(score, 3), "root": root_name})
            except Exception:
                pass
        likely.sort(key=lambda r: r["score"], reverse=True)
        # Human-visible web step: once the app is confirmed absent locally,
        # open Chrome and visibly search the official Windows download. WinGet
        # remains the trusted package source for automated installation.
        visible_lookup = None
        if bool(self._get("features.software_operator.visible_web_lookup", True)):
            try:
                visible_lookup = self._visible_google_search(f"{requested} official download Windows resmi site"[:500], out_dir)
            except Exception as exc:
                visible_lookup = {"ok": False, "error": str(exc)}
        prepared = self.software_agent.prepare(requested, out_dir / "software_downloads")
        if visible_lookup is not None:
            prepared["visible_web_lookup"] = visible_lookup
        if likely:
            prepared["local_installer_found"] = True
            prepared["installers"] = likely[:5]
            prepared["local_note"] = "Yerel kurulum dosyası da bulundu; otomatik çalıştırılmadı. Güvenli kurulum için doğrulanmış WinGet paketi tercih edilir."
        if prepared.get("research_required"):
            # Internet fallback: research official sources visibly, but never
            # auto-run an unverified executable from an arbitrary website.
            q = f"{requested} official download Windows resmi site"[:500]
            visible = self._visible_google_search(q, out_dir)
            deep = self.deep_research.research(q, limit=6)
            prepared["web_fallback"] = {"visible": visible, **deep}
            prepared["ok"] = bool(deep.get("ok"))
            prepared["note"] = "WinGet'te güvenli otomatik kurulum adayı doğrulanamadı. Resmi kaynaklar araştırıldı; rastgele EXE otomatik çalıştırılmadı."
        return prepared

    def _ui_goal(self, goal: str, out_dir: Path) -> dict:
        if self._looks_risky(goal): raise OperatorError("Bu UI hedefi otomatik operatör kapsamı dışında.")
        trace=[]
        for i in range(1, max(2, min(self.max_ui_steps, 16))+1):
            image=out_dir/f"ui_goal_{i:02d}.png"; self.vision.screenshot(image)
            prompt=(
                "Yerel Windows masaüstü operatörüsün. Sadece görünür UI ile güvenli bir sonraki tek adımı seç. "
                "Shell/CMD/PowerShell/registry/admin/UAC/format/reset/uninstall/güvenlik kapatma yok. "
                f"HEDEF: {goal}\n"
                "Yalnız JSON: {\"done\":false,\"action\":\"click|double_click|type|hotkey|press|scroll|wait|done\",\"target\":\"ekrandaki yazı/ikon\",\"x_pct\":50,\"y_pct\":50,\"confidence\":90,\"text\":\"\",\"keys\":[],\"key\":\"\",\"scroll\":0}."
            )
            text=self.llm.chat("vision",[{"role":"user","content":prompt}],json_mode=True,images=[str(image)])
            row=self.llm.parse_json(text); trace.append(row)
            if row.get("done") or row.get("action")=="done": return {"ok":True,"steps":trace,"done":True}
            act=str(row.get("action") or "")
            target=str(row.get("target") or "")
            if self._looks_risky(target): raise OperatorError("Vision riskli UI hedefi seçti; durduruldu.")
            conf=int(row.get("confidence",0))
            if act in {"click","double_click"}:
                if conf < 60: raise OperatorError("UI hedef güveni düşük; tıklama yapılmadı.")
                w,h=self.backend.size(); x=int(max(2,min(98,float(row.get("x_pct",50))))/100*(w-1)); y=int(max(2,min(98,float(row.get("y_pct",50))))/100*(h-1))
                self.backend.move_to(x,y,self.mouse_duration); time.sleep(.22)
                self.backend.double_click(x,y) if act=="double_click" else self.backend.click(x,y)
            elif act=="type": self.backend.type_text(str(row.get("text") or "")[:2000])
            elif act=="hotkey":
                keys=tuple(str(x).lower() for x in (row.get("keys") or []))
                if keys not in self.HOTKEYS: raise OperatorError("Vision izinli olmayan hotkey seçti.")
                self.backend.hotkey(*keys)
            elif act=="press":
                key=str(row.get("key") or "").lower().strip()
                if key == "escape": key = "esc"
                if key not in self.SAFE_PRESS_KEYS: raise OperatorError("Vision izinli olmayan tek tuş seçti.")
                self.backend.press(key)
            elif act=="scroll":
                try: amount=max(-8,min(8,int(row.get("scroll",0) or 0)))
                except Exception: amount=-3
                if amount == 0: amount=-3
                self.backend.scroll(amount)
            elif act=="wait": pass
            else: raise OperatorError(f"UI goal bilinmeyen adım: {act}")
            time.sleep(.7)
        return {"ok":False,"done":False,"steps":trace,"error":"UI goal maksimum adım sınırı"}

    def execute(self, action: dict, out_dir: Path) -> dict:
        name=str(action.get("action") or "")
        if name=="visible_create_folder": return self._visible_create_folder(str(action.get("root") or "desktop"), str(action.get("name") or ""))
        if name=="visible_vscode_write_file": return self._visible_vscode_write_file(str(action.get("root") or "desktop"), str(action.get("folder") or ""), str(action.get("file") or ""), str(action.get("content") or ""))
        if name=="visible_notepad_write_file": return self._visible_notepad_write_file(str(action.get("root") or "desktop"), str(action.get("folder") or ""), str(action.get("file") or ""), str(action.get("content") or ""))
        if name=="verify_text_file": return self._verify_text_file(str(action.get("root") or "desktop"), str(action.get("path") or ""), str(action.get("contains") or ""))
        if name=="type_in_app": return self._type_in_app(str(action.get("app") or ""), str(action.get("text") or ""), fresh_document=bool(action.get("fresh_document", False)))
        if name=="verify_app_text": return self._verify_app_text(str(action.get("app") or ""), str(action.get("contains") or ""))
        if name=="environment_scan": return self._environment_scan()
        if name=="software_prepare": return self._software_prepare(str(action.get("name") or ""), out_dir)
        if name=="software_install": return self.software_agent.install(dict(action.get("candidate") or {}))
        if name=="software_verify": return self.software_agent.verify_installed(dict(action.get("candidate") or {}))
        if name=="software_install_ui": return self._software_install_ui(str(action.get("name") or "program"), out_dir)
        if name=="research_app_usage": return self._research_app_usage(str(action.get("name") or ""), str(action.get("question") or ""), out_dir)
        if name=="human_ui_goal": return self._human_ui_goal(str(action.get("goal") or ""), out_dir, str(action.get("knowledge") or ""))
        if name=="observe": return self._screenshot(out_dir,f"observe_{int(time.time()*1000)}.png",str(action.get("question") or "Masaüstünü analiz et."))
        if name=="open_app": return self.open_app(str(action.get("name") or ""), out_dir)
        if name=="open_path":
            p=self._safe_path(str(action.get("path") or ""))
            if os.name=="nt": os.startfile(str(p))  # type: ignore[attr-defined]
            return {"ok":True,"path":str(p)}
        if name=="list_files":
            root=self._root_alias(str(action.get("root") or "desktop")); return {"ok":True,"root":str(root),"items":self._list_files(root)}
        if name=="find_files":
            q=str(action.get("query") or "").strip(); rows=[]
            for root in self.allowed_roots().values(): rows.extend(self._list_files(root,q,limit=max(1,80-len(rows))))
            return {"ok":True,"query":q,"items":rows[:80]}
        if name=="analyze_files": return {"ok":True,**self._analyze_files(self._root_alias(str(action.get("root") or "desktop")))}
        if name=="read_text_file":
            p=self._safe_path(str(action.get("path") or ""))
            if p.suffix.lower() not in self.SAFE_TEXT_EXTS or not p.is_file(): raise OperatorError("Bu dosya türü metin analizi için izinli değil.")
            return {"ok":True,"path":str(p),"text":p.read_text(encoding="utf-8",errors="replace")[:100000]}
        if name in {"web_search","web_research","deep_research"}:
            q=str(action.get("query") or "")[:500]
            visible=self._visible_google_search(q,out_dir)
            if name == "deep_research":
                deep = self.deep_research.research(q, limit=int(self._get("features.browser.deep_research_sources", 8)))
                results=[r for r in (deep.get("sources") or []) if isinstance(r,dict) and r.get("url")]
                visible_clicks=[]
                try:
                    click_rows=[{"title":r.get("title", ""),"url":r.get("url", "")} for r in results[:1]]
                    visible_clicks=self._visible_click_search_results(out_dir,click_rows) if click_rows else []
                except Exception as exc:
                    if results:
                        try:
                            nav=self._visible_navigate_url(results[0]["url"]); visible_clicks=[{"clicked":True,"fallback":nav,"title":results[0].get("title", "")}]
                        except Exception as nav_exc:
                            visible_clicks=[{"clicked":False,"error":str(exc),"fallback_error":str(nav_exc)}]
                return {"ok":bool(deep.get("ok")),"query":q,"visible":visible,"visible_result_clicks":visible_clicks,**deep}

            results=[]
            try: results=[{"title":r.title,"url":r.url,"snippet":r.snippet} for r in self.browser.search(q,limit=5)]
            except Exception as exc: results=[{"error":str(exc)}]
            visible_clicks=[]
            try:
                visible_clicks=self._visible_click_search_results(out_dir,results)
            except Exception as exc:
                first=next((r for r in results if isinstance(r,dict) and r.get("url") and not r.get("error")),None)
                if first:
                    try:
                        nav=self._visible_navigate_url(first["url"]); visible_clicks=[{"clicked":True,"fallback":nav,"title":first.get("title", "")}]
                    except Exception as nav_exc:
                        visible_clicks=[{"clicked":False,"error":str(exc),"fallback_error":str(nav_exc)}]
                else:
                    visible_clicks=[{"clicked":False,"error":str(exc)}]
            out={"ok":True,"query":q,"visible":visible,"visible_result_clicks":visible_clicks,"results":results}
            if name=="web_research" and results and not results[0].get("error"):
                try:
                    deep=self.deep_research.research(q, limit=min(6,int(self._get("features.browser.deep_research_sources",8))))
                    out["summary"]=deep.get("summary", "")
                    out["sources"]=deep.get("sources", [])
                except Exception as exc: out["summary_error"]=str(exc)
            return out
        if name=="system_doctor":
            row=self.system_doctor.handle(str(action.get("issue") or ""))
            # Open the recommended Settings page visibly where applicable.
            for act in row.get("actions", []):
                if isinstance(act,dict) and act.get("action")=="open_settings":
                    try: act["result"]=self._open_settings(str(act.get("page") or "general"))
                    except Exception as exc: act["result"]={"ok":False,"error":str(exc)}
            return row
        if name=="click_visual": return self._click_visual(out_dir,str(action.get("target") or ""),False)
        if name=="double_click_visual": return self._click_visual(out_dir,str(action.get("target") or ""),True)
        if name=="type_text": self.backend.type_text(str(action.get("text") or "")); return {"ok":True,"chars":len(str(action.get("text") or ""))}
        if name=="hotkey": self.backend.hotkey(*[str(x).lower() for x in action.get("keys") or []]); return {"ok":True,"keys":action.get("keys")}
        if name=="wait":
            sec=max(.1,min(float(action.get("seconds",1)),5.0)); time.sleep(sec); return {"ok":True,"seconds":sec}
        if name=="system_diagnose": return {"ok":True,**self._system_diagnose()}
        if name=="open_settings": return self._open_settings(str(action.get("page") or "general"))
        if name=="safe_fix": return self._safe_fix(str(action.get("fix") or ""))
        if name=="ui_goal": return self._human_ui_goal(str(action.get("goal") or ""),out_dir,str(action.get("knowledge") or ""))
        raise OperatorError(f"Bilinmeyen operator action: {name}")
