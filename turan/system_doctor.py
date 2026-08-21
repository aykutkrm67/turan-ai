from __future__ import annotations

import os
import socket
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Any


class SystemDoctor:
    """Bounded Windows health diagnostics and reversible low-risk repairs."""

    def __init__(self, settings=None, llm=None):
        self.settings = settings
        self.llm = llm

    @staticmethod
    def _internet_probe() -> dict[str, Any]:
        try:
            req = urllib.request.Request("https://www.google.com/generate_204", headers={"User-Agent": "TuranAI/SystemDoctor"})
            t0 = time.time()
            with urllib.request.urlopen(req, timeout=5) as r:
                code = int(getattr(r, "status", 200))
            return {"ok": code in {200, 204}, "status": code, "latency_ms": round((time.time() - t0) * 1000)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def diagnose(self) -> dict[str, Any]:
        out: dict[str, Any] = {"platform": os.name, "checks": {}, "recommendations": []}
        try:
            import psutil
            vm = psutil.virtual_memory()
            root = Path.home().anchor or str(Path.home())
            disk = psutil.disk_usage(root)
            out["checks"].update({
                "cpu_percent": psutil.cpu_percent(interval=.20),
                "ram_percent": vm.percent,
                "ram_available_gb": round(vm.available / 1024**3, 2),
                "disk_percent": disk.percent,
                "disk_free_gb": round(disk.free / 1024**3, 1),
            })
            procs = []
            for p in psutil.process_iter(["pid", "name", "memory_info", "cpu_percent"]):
                try:
                    rss = int((p.info.get("memory_info") or object()).rss)
                    procs.append({"pid": p.info.get("pid"), "name": p.info.get("name"), "ram_mb": round(rss/1024**2, 1)})
                except Exception:
                    continue
            out["top_memory"] = sorted(procs, key=lambda x: x["ram_mb"], reverse=True)[:8]
            out["network_ifaces"] = {k: bool(v.isup) for k, v in psutil.net_if_stats().items()}
        except Exception as exc:
            out["checks"]["metrics_error"] = str(exc)

        try:
            out["checks"]["dns_google"] = socket.gethostbyname("www.google.com")
            out["checks"]["dns_ok"] = True
        except Exception as exc:
            out["checks"]["dns_ok"] = False
            out["checks"]["dns_error"] = str(exc)
        out["checks"]["internet"] = self._internet_probe()

        c = out["checks"]
        if float(c.get("ram_percent", 0) or 0) >= 85:
            out["recommendations"].append("RAM kullanımı yüksek; büyük modelleri ve gereksiz uygulamaları aynı anda çalıştırma.")
        if float(c.get("disk_free_gb", 999) or 999) < 15:
            out["recommendations"].append("Sistem diskinde boş alan düşük; Depolama ayarını incele.")
        if c.get("dns_ok") is False:
            out["recommendations"].append("DNS çözümleme başarısız; güvenli DNS önbelleği temizliği uygulanabilir.")
        if not (c.get("internet") or {}).get("ok", False):
            out["recommendations"].append("İnternet erişim testi başarısız; Ağ ayarını açıp bağlantıyı kontrol et.")
        return out

    @staticmethod
    def flush_dns() -> dict[str, Any]:
        if os.name != "nt":
            return {"ok": False, "error": "Windows gerekli."}
        cp = subprocess.run(["ipconfig", "/flushdns"], capture_output=True, text=True, timeout=15, shell=False)
        return {"ok": cp.returncode == 0, "code": cp.returncode, "output": (cp.stdout or cp.stderr)[-4000:]}

    @staticmethod
    def restart_explorer() -> dict[str, Any]:
        if os.name != "nt":
            return {"ok": False, "error": "Windows gerekli."}
        try:
            import psutil
            killed = 0
            for p in psutil.process_iter(["name"]):
                if str(p.info.get("name") or "").lower() == "explorer.exe":
                    p.terminate(); killed += 1
            time.sleep(.8)
            subprocess.Popen([str(Path(os.environ.get("WINDIR", r"C:\Windows")) / "explorer.exe")], shell=False)
            return {"ok": True, "terminated": killed}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def handle(self, issue: str) -> dict[str, Any]:
        text = str(issue or "").lower()
        diag = self.diagnose()
        actions: list[dict[str, Any]] = []
        # Only low-risk, reversible actions are automatic.
        if any(x in text for x in ("internet", "dns", "ağ", "ag", "network")):
            if diag.get("checks", {}).get("dns_ok") is False:
                actions.append({"action": "flush_dns", "result": self.flush_dns()})
            actions.append({"action": "open_settings", "page": "network"})
        elif any(x in text for x in ("görev çubuğu", "gorev cubugu", "başlat", "baslat", "explorer", "masaüstü don", "masaustu don")):
            actions.append({"action": "restart_explorer", "result": self.restart_explorer()})
        elif any(x in text for x in ("ses", "sound", "mikrofon", "hoparlör", "hoparlor")):
            actions.append({"action": "open_settings", "page": "sound"})
        elif any(x in text for x in ("ekran", "display", "çözünürlük", "cozunurluk", "parlaklık", "parlaklik")):
            actions.append({"action": "open_settings", "page": "display"})
        elif any(x in text for x in ("depolama", "disk", "alan", "storage")):
            actions.append({"action": "open_settings", "page": "storage"})
        elif any(x in text for x in ("güncelleme", "guncelleme", "windows update", "update")):
            actions.append({"action": "open_settings", "page": "update"})
        else:
            actions.append({"action": "report_only"})
        return {"ok": True, "diagnostics": diag, "actions": actions}
