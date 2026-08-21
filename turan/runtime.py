from __future__ import annotations

from .audit import AuditLog
from .config import Settings
from .llm import OllamaLLM
from .task_engine import TaskEngine


class Runtime:
    def __init__(self, home=None, llm=None):
        self.settings = Settings(home)
        self.audit = AuditLog(self.settings.paths.logs / "audit.jsonl", enabled=bool(self.settings.get("security.audit", True)))
        self.llm = llm or OllamaLLM(self.settings.get("models", {}), self.settings.get("performance", {}), settings=self.settings)
        self.engine = TaskEngine(self.settings, self.llm, self.audit)

    def health(self):
        out = {"version": self.settings.get("version"), "home": str(self.settings.home), "kill_switch": (self.settings.home / "KILL_SWITCH").exists()}
        try:
            import psutil
            out.update({"cpu":psutil.cpu_percent(interval=0.05),"ram":psutil.virtual_memory().percent,"disk_free_gb":round(psutil.disk_usage(str(self.settings.home.anchor or self.settings.home)).free/1024**3,1)})
        except Exception:
            pass
        try:
            intel = self.engine.desktop_operator.windows_intel
            out["os"] = intel.static_system()
            out["os_capabilities"] = intel.capabilities(
                prefer_uia=self.engine.desktop_operator.prefer_uia,
                backend=self.engine.desktop_operator.backend,
                vision=self.engine.desktop_operator.vision,
                browser=self.engine.desktop_operator.browser,
            )
        except Exception:
            pass
        return out
