from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Capability:
    name: str
    risk: str = "low"
    visible: bool = True
    verify: bool = True


class OperatorBus:
    """Typed capability gate for Turan 2.0.

    The planner never gets arbitrary shell access. It can only request these
    user-session capabilities. Permanent/system-changing operations stay behind
    TaskEngine approval gates.
    """

    CAPABILITIES = {
        "environment_scan": Capability("environment_scan", verify=False),
        "observe": Capability("observe", verify=False),
        "open_app": Capability("open_app"),
        "open_settings": Capability("open_settings"),
        "open_path": Capability("open_path"),
        "find_files": Capability("find_files", verify=False),
        "analyze_files": Capability("analyze_files", verify=False),
        "web_research": Capability("web_research", verify=False),
        "deep_research": Capability("deep_research", verify=False),
        "software_prepare": Capability("software_prepare", risk="approval", verify=False),
        "research_app_usage": Capability("research_app_usage", verify=False),
        "human_ui_goal": Capability("human_ui_goal"),
        "wait": Capability("wait", verify=False),
        "visible_create_folder": Capability("visible_create_folder"),
        "visible_vscode_write_file": Capability("visible_vscode_write_file"),
        "verify_text_file": Capability("verify_text_file", verify=False),
        "system_doctor": Capability("system_doctor", verify=False),
    }

    BLOCKED_TEXT = (
        "uac bypass", "uac'yi geç", "uac yi gec", "parola gir", "password gir",
        "pin gir", "antivirüs kapat", "antivirus kapat", "güvenliği kapat",
        "guvenligi kapat", "firewall kapat", "format at", "factory reset",
        "reset this pc", "regedit", "registry sil", "administrator olarak cmd",
        "powershell unrestricted", "shell aç", "shell ac",
    )

    @staticmethod
    def norm(text: str) -> str:
        s = str(text or "").lower().replace("ı", "i")
        s = s.translate(str.maketrans("ğüşıöç", "gusioc"))
        return re.sub(r"\s+", " ", s).strip()

    @classmethod
    def risky_text(cls, text: str) -> bool:
        n = cls.norm(text)
        return any(cls.norm(x) in n for x in cls.BLOCKED_TEXT)

    @classmethod
    def allowed(cls, action: str) -> bool:
        return str(action or "") in cls.CAPABILITIES

    @classmethod
    def capability(cls, action: str) -> Capability | None:
        return cls.CAPABILITIES.get(str(action or ""))

    @classmethod
    def sanitize(cls, action: dict[str, Any]) -> dict[str, Any] | None:
        if not isinstance(action, dict):
            return None
        name = str(action.get("action") or "").strip()
        cap = cls.capability(name)
        if cap is None:
            return None
        row = dict(action)
        row["action"] = name
        combined = " ".join(str(row.get(k) or "") for k in ("goal", "success", "name", "query", "path"))
        if cls.risky_text(combined):
            return None
        row.setdefault("_risk", cap.risk)
        row.setdefault("_visible", cap.visible)
        row.setdefault("_verify", cap.verify)
        return row
