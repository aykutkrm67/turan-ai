from __future__ import annotations

import os
import platform
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def _norm(text: str) -> str:
    t = (text or "").lower().replace("ı", "i").replace("İ", "i")
    t = t.replace("ş", "s").replace("ğ", "g").replace("ü", "u").replace("ö", "o").replace("ç", "c")
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


@dataclass(frozen=True)
class IntentContract:
    domains: tuple[str, ...]
    read_only: bool
    internet_allowed: bool
    visible_ui_requested: bool
    verification_required: bool
    destructive: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "domains": list(self.domains),
            "read_only": self.read_only,
            "internet_allowed": self.internet_allowed,
            "visible_ui_requested": self.visible_ui_requested,
            "verification_required": self.verification_required,
            "destructive": self.destructive,
        }


class WindowsIntelligence:
    """Small, read-only Windows context layer used by the Turan planner.

    The operator should reason from *real* session state instead of assuming an
    application/window exists because the language model mentioned it.  This
    class deliberately contains no mutating system calls.  It only compacts
    evidence that the existing Windows operator can already observe.
    """

    WEB_MARKERS = (
        "internetten", "internette", "google", "webden", "web'den", "http://", "https://",
        "araştır", "arastir", "kaynak bul", "web sitesi", "siteye gir",
    )
    READ_MARKERS = (
        "gözlemle", "gozlemle", "listele", "göster", "goster", "kontrol et", "bak", "oku", "incele",
    )
    MUTATE_MARKERS = (
        "aç", "ac", "kapat", "yaz", "tıkla", "tikla", "seç", "sec", "oluştur", "olustur", "kaydet",
        "taşı", "tasi", "kopyala", "değiştir", "degistir", "yükle", "yukle", "kur", "sil",
    )
    NO_TOUCH = (
        "hiçbir şeye tıklama", "hicbir seye tiklama", "dokunma", "fareyi oynatma", "mouse oynatma",
        "yalnız gözlemle", "yalniz gozlemle", "sadece gözlemle", "sadece gozlemle",
    )
    VISIBLE_MARKERS = (
        "gözümün önünde", "gozumun onunde", "gözle görülür", "gozle gorulur", "fare", "mouse", "imleç", "imlec",
        "tıkla", "tikla", "ekranda", "görünür", "gorunur",
    )
    VERIFY_MARKERS = (
        "doğrula", "dogrula", "kontrol et", "emin ol", "gerçekten", "gercekten", "kanıtla", "kanitla",
    )
    DESTRUCTIVE_MARKERS = (
        "format", "biçimlendir", "bicimlendir", "factory reset", "reset this pc", "hesabı sil", "hesabi sil",
        "güvenliği kapat", "guvenligi kapat", "antivirüs kapat", "antivirus kapat", "firewall kapat", "uac kapat",
    )

    def __init__(self) -> None:
        self._static_cache: dict[str, Any] | None = None
        self._static_at = 0.0

    def contract(self, prompt: str) -> IntentContract:
        p = _norm(prompt)
        raw = (prompt or "").lower()
        internet = any(_norm(x) in p for x in self.WEB_MARKERS)
        no_touch = any(_norm(x) in p for x in self.NO_TOUCH)
        read = any(_norm(x) in p for x in self.READ_MARKERS)
        mutate = any(_norm(x) in p for x in self.MUTATE_MARKERS)
        visible = any(_norm(x) in p for x in self.VISIBLE_MARKERS)
        verify = any(_norm(x) in p for x in self.VERIFY_MARKERS)
        destructive = any(_norm(x) in p for x in self.DESTRUCTIVE_MARKERS)

        domains: list[str] = []
        if any(x in p for x in ("dosya", "klasor", "desktop", "masaustu", "documents", "downloads")):
            domains.append("files")
        if any(x in p for x in ("uygulama", "program", "pencere", "not defteri", "chrome", "edge", "vscode", "ayarlar")) or any(x in p for x in (" ac", " baslat")):
            domains.append("apps")
        if internet:
            domains.append("web")
        if any(x in p for x in ("cpu", "ram", "disk", "windows", "wifi", "bluetooth", "ses", "mikrofon", "kamera", "sistem")):
            domains.append("system")
        if any(x in p for x in ("kod", "python", "javascript", "html", "css", "debug", "refactor")):
            domains.append("code")
        if any(x in p for x in ("ekran", "gorsel", "screenshot", "kamera", "foto")):
            domains.append("vision")
        if not domains:
            domains.append("desktop")

        return IntentContract(
            domains=tuple(dict.fromkeys(domains)),
            read_only=bool(no_touch or (read and not mutate)),
            internet_allowed=bool(internet),
            visible_ui_requested=bool(visible and not no_touch),
            verification_required=bool(verify or mutate),
            destructive=bool(destructive),
        )

    def static_system(self, *, refresh: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        if self._static_cache is not None and not refresh and now - self._static_at < 120:
            return dict(self._static_cache)
        win = platform.system().lower() == "windows" or os.name == "nt"
        out: dict[str, Any] = {
            "platform": platform.system() or os.name,
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "is_windows": win,
            "session": "interactive_desktop" if win else "test_or_non_windows",
        }
        if win:
            out["windows_directory"] = os.environ.get("WINDIR", r"C:\\Windows")
            out["user_profile"] = os.environ.get("USERPROFILE", str(Path.home()))
            out["computer_name"] = os.environ.get("COMPUTERNAME", "")[:120]
        self._static_cache = dict(out)
        self._static_at = now
        return out

    @staticmethod
    def capabilities(*, prefer_uia: bool, backend: Any = None, vision: Any = None, browser: Any = None) -> dict[str, bool]:
        caps = {
            "windows": os.name == "nt",
            "uia": False,
            "visible_mouse": backend is not None,
            "visible_keyboard": backend is not None,
            "vision": bool(vision is not None),
            "browser": bool(browser is not None),
            "filesystem": True,
            "process_observation": False,
        }
        if prefer_uia and os.name == "nt":
            try:
                import pywinauto  # noqa: F401
                caps["uia"] = True
            except Exception:
                pass
        try:
            import psutil  # noqa: F401
            caps["process_observation"] = True
        except Exception:
            pass
        return caps

    @staticmethod
    def _candidate_apps(prompt: str, apps: list[dict], windows: list[dict], aliases: dict[str, str]) -> list[dict]:
        p = _norm(prompt)
        tokens = set(p.split())
        rows: list[tuple[float, dict]] = []
        seen: set[str] = set()

        # Explicit alias names are strongest evidence.
        for alias, canonical in sorted((aliases or {}).items(), key=lambda kv: len(kv[0]), reverse=True):
            na = _norm(alias)
            if na and na in p:
                key = _norm(canonical)
                if key not in seen:
                    rows.append((10.0, {"name": canonical, "source": "alias", "score": 100}))
                    seen.add(key)

        for row in apps or []:
            name = str(row.get("name") or row.get("label") or "").strip()
            if not name:
                continue
            nn = _norm(name)
            if not nn or nn in seen:
                continue
            nt = set(nn.split())
            overlap = len(tokens & nt)
            contains = 1 if nn in p else 0
            score = contains * 7.0 + overlap * 1.7
            if score >= 1.7:
                rows.append((score, {"name": name, "source": str(row.get("source") or "catalog"), "score": min(99, int(score * 10))}))
                seen.add(nn)

        for row in windows or []:
            title = str(row.get("title") or "").strip()
            process = str(row.get("process") or "").strip()
            text = _norm(title + " " + process)
            overlap = len(tokens & set(text.split()))
            if overlap:
                name = title or process
                key = _norm(name)
                if key not in seen:
                    rows.append((overlap * 1.4, {"name": name, "source": "visible_window", "score": min(90, overlap * 18)}))
                    seen.add(key)

        rows.sort(key=lambda x: (-x[0], x[1]["name"].lower()))
        return [r for _, r in rows[:8]]

    def compact_context(
        self,
        prompt: str,
        *,
        apps: list[dict] | None = None,
        windows: list[dict] | None = None,
        processes: list[dict] | None = None,
        roots: dict[str, str] | None = None,
        aliases: dict[str, str] | None = None,
        capabilities: dict[str, bool] | None = None,
        system: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        contract = self.contract(prompt)
        apps = list(apps or [])
        windows = list(windows or [])
        processes = list(processes or [])
        return {
            "contract": contract.as_dict(),
            "os": {**self.static_system(), **dict(system or {})},
            "capabilities": dict(capabilities or {}),
            "target_candidates": self._candidate_apps(prompt, apps, windows, aliases or {}),
            "visible_windows": [
                {"title": str(x.get("title") or "")[:180], "process": str(x.get("process") or "")[:80], "pid": x.get("pid", 0)}
                for x in windows[:20]
            ],
            "available_apps": [str(x.get("name") or x.get("label") or "")[:120] for x in apps[:120] if str(x.get("name") or x.get("label") or "").strip()],
            "top_processes": [str(x.get("name") or "")[:100] for x in processes[:30] if str(x.get("name") or "").strip()],
            "roots": dict(roots or {}),
            "planner_policy": {
                "ground_in_observed_os": True,
                "invent_apps": False,
                "target_lock": True,
                "internet_only_when_explicit": True,
                "verify_mutations": True,
                "read_only_means_zero_input": True,
            },
        }
