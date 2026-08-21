from __future__ import annotations

import os
import subprocess
from pathlib import Path


class SystemAgent:
    """Controlled app launcher. No arbitrary shell/cmd/powershell execution."""
    def __init__(self, enabled: bool = False, allowed_apps: dict | None = None):
        self.enabled = enabled
        self.allowed_apps = dict(allowed_apps or {})
        self.started: dict[int, str] = {}

    def start_app(self, alias: str):
        if not self.enabled:
            raise RuntimeError("System Agent devre dışı.")
        path = self.allowed_apps.get(alias)
        if not path:
            raise RuntimeError("Uygulama allowlist içinde değil.")
        p = Path(path).expanduser().resolve()
        if not p.exists() or p.suffix.lower() not in {".exe", ".com"}:
            raise RuntimeError("Allowlist uygulama yolu geçersiz.")
        proc = subprocess.Popen([str(p)], cwd=str(p.parent), shell=False)
        self.started[proc.pid] = alias
        return {"pid": proc.pid, "alias": alias}

    def stop_started(self, pid: int):
        if int(pid) not in self.started:
            raise RuntimeError("Turan tarafından bu oturumda başlatılmamış process durdurulamaz.")
        try:
            import psutil
            p = psutil.Process(int(pid)); p.terminate(); p.wait(timeout=5)
        except Exception as exc:
            raise RuntimeError(f"Process durdurulamadı: {exc}") from exc
        self.started.pop(int(pid), None)
        return {"ok": True}
