from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any


DEFAULT_SETTINGS: dict[str, Any] = {
    "version": "TURAN-2.3-WINDOWS-INTELLIGENCE",
    "control_room": {"host": "127.0.0.1", "port": 8765, "remote_enabled": False, "token": ""},
    "models": {
        "fast": "qwen3:4b",
        "smart": "qwen3:8b",
        "code": "qwen2.5-coder:7b",
        "vision": "gemma3:4b",
        "reviewer": "qwen3:4b",
    },
    "performance": {
        "mode": "auto",
        "fast_keep_alive": "30m",
        "smart_keep_alive": "0",
        "vision_keep_alive": "90s",
        "code_keep_alive": "2m",
        "reviewer_keep_alive": "5m",
        "num_ctx": 4096,
        "observe_policy": "important",
        "brain_override": "",
        "strict_role_routing": True,
        "auto_brain_switch": True,
        "slow_threshold_seconds": 12.0,
        "model_list_ttl_seconds": 5.0,
    },
    "quality": {"threshold": 90, "reviewer_threshold": 85, "max_steps": 80, "max_reviewer_rounds": 3, "repair_attempts": 3, "visual_repair_attempts": 4, "visual_repair_min_score": 75, "builder_attempts": 2},
    "features": {
        "browser": {"enabled": True, "downloads": False, "max_bytes": 2_000_000, "deep_research_sources": 8},
        "vision": {"enabled": True, "camera_enabled": False, "camera_index": 0},
        "desktop_control": {"enabled": True, "allow_click": False, "local_only": True, "move_duration": 0.85, "waypoint_pause": 0.30, "observe_each_waypoint": True, "analyze_each_waypoint": False, "max_waypoints": 48},
        "windows_intelligence": {"enabled": True, "ground_every_task": True, "target_lock": True, "explicit_web_only": True, "verify_mutations": True},
        "desktop_operator": {"enabled": True, "local_only": True, "allow_click": True, "allow_keyboard": True, "allow_app_launch": True, "allow_visible_web": True, "visible_mode": True, "mouse_duration": 1.55, "visible_step_wait": 0.65, "visible_result_clicks": 2, "hover_before_click": 0.35, "prefer_uia": True, "require_click_verification": True, "max_actions": 48, "max_ui_steps": 18, "post_action_wait": 0.45},
        "human_operator": {"max_steps": 42, "max_seconds": 75, "verify_wait": 0.4, "goal_verify_rounds": 4, "research_sources": 5, "read_only_contract": True},
        "mission_controller2": {"enabled": True, "preflight_scan": True, "verify_each_milestone": True, "recovery_per_milestone": 2, "research_on_stall": True, "max_milestones": 24, "persist_state": True},
        "voice": {"enabled": False, "wake_word": "hey turan", "vosk_model": "models/vosk-model-small-tr-0.3"},
        "game": {"enabled": False, "allow_online": False, "allowed_processes": [], "tick_limit": 25},
        "system": {"enabled": False, "allowed_apps": {}},
        "system_doctor": {"enabled": True, "auto_low_risk_repairs": True},
        "virtualbox": {"enabled": False},
        "package_manager": {"enabled": False, "allowlist": {"virtualbox":"Oracle.VirtualBox","vscode":"Microsoft.VisualStudioCode","git":"Git.Git","python311":"Python.Python.3.11"}},
        "self_improvement": {"enabled": True, "auto_apply": False, "apply_on_explicit_command": True, "max_attempts": 3, "test_timeout": 180},
        "v20": {"enabled": True, "guardian_enabled": True, "guardian_stale_seconds": 120, "skill_promote_after": 3, "cpu_soft_limit": 92, "ram_soft_limit": 92, "evidence_reviewer": True, "failure_memory": True, "visual_memory": True, "resource_guard": True},
        "remote": {"enabled": False},
    },
    "security": {
        "workspace_only": True,
        "network_enabled": True,
        "approval_for_overwrite": True,
        "approval_for_system": True,
        "audit": True,
    },
}


@dataclass
class Paths:
    home: Path
    workspace: Path
    memory: Path
    logs: Path
    backups: Path
    candidates: Path
    config: Path
    assets: Path


class Settings:
    def __init__(self, home: Path | None = None):
        package_home = Path(__file__).resolve().parents[1]
        default = package_home if os.name == "nt" else Path.home() / ".turanai"
        self.home = Path(home or os.getenv("TURAN_HOME", str(default))).expanduser().resolve()
        self.paths = Paths(
            home=self.home,
            workspace=self.home / "workspace",
            memory=self.home / "memory",
            logs=self.home / "logs",
            backups=self.home / "backups",
            candidates=self.home / "candidates",
            config=self.home / "config",
            assets=self.home / "assets",
        )
        for p in self.paths.__dict__.values():
            Path(p).mkdir(parents=True, exist_ok=True)
        self.file = self.paths.config / "settings.json"
        self.data = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.file.exists():
            self.file.write_text(json.dumps(DEFAULT_SETTINGS, ensure_ascii=False, indent=2), encoding="utf-8")
            return json.loads(json.dumps(DEFAULT_SETTINGS))
        try:
            existing = json.loads(self.file.read_text(encoding="utf-8"))
        except Exception:
            existing = {}
        merged = json.loads(json.dumps(DEFAULT_SETTINGS))
        self._merge(merged, existing)
        # Build version is code-owned; preserve user preferences while applying
        # Turan 2.0 minimum capability floors so an old V11-V17 settings.json cannot
        # silently shrink the new mission loop back to the old limits.
        merged["version"] = DEFAULT_SETTINGS["version"]
        merged.setdefault("models", {}).setdefault("reviewer", DEFAULT_SETTINGS["models"]["reviewer"])
        merged.setdefault("performance", {})["strict_role_routing"] = True
        merged["performance"]["brain_override"] = ""
        features = merged.setdefault("features", {})
        wi = features.setdefault("windows_intelligence", {})
        wi["enabled"] = True
        wi["ground_every_task"] = True
        wi["target_lock"] = True
        wi["explicit_web_only"] = True
        wi["verify_mutations"] = True
        dop = features.setdefault("desktop_operator", {})
        dop["enabled"] = True
        dop["local_only"] = True
        dop["allow_click"] = True
        dop["allow_keyboard"] = True
        dop["allow_app_launch"] = True
        dop["allow_visible_web"] = True
        dop["visible_mode"] = True
        dop["max_actions"] = max(48, int(dop.get("max_actions", 48) or 48))
        dop["max_ui_steps"] = max(18, int(dop.get("max_ui_steps", 18) or 18))
        hop = features.setdefault("human_operator", {})
        hop["max_steps"] = max(36, int(hop.get("max_steps", 36) or 36))
        hop["max_seconds"] = max(15, min(int(hop.get("max_seconds", 75) or 75), 180))
        hop["read_only_contract"] = bool(hop.get("read_only_contract", True))
        hop["goal_verify_rounds"] = max(3, int(hop.get("goal_verify_rounds", 3) or 3))
        hop.setdefault("verify_wait", 0.4)
        hop.setdefault("research_sources", 5)
        mc = features.setdefault("mission_controller2", {})
        mc["enabled"] = True
        mc["preflight_scan"] = True
        mc["verify_each_milestone"] = True
        mc["recovery_per_milestone"] = max(1, min(int(mc.get("recovery_per_milestone", 2) or 2), 3))
        mc["research_on_stall"] = True
        mc["max_milestones"] = max(16, min(int(mc.get("max_milestones", 24) or 24), 32))
        mc["persist_state"] = True
        return merged

    @staticmethod
    def _merge(dst: dict, src: dict) -> None:
        for k, v in (src or {}).items():
            if isinstance(v, dict) and isinstance(dst.get(k), dict):
                Settings._merge(dst[k], v)
            else:
                dst[k] = v

    def save(self) -> None:
        self.file.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")

    def get(self, dotted: str, default=None):
        cur: Any = self.data
        for part in dotted.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def set(self, dotted: str, value: Any) -> None:
        parts = dotted.split(".")
        cur = self.data
        for part in parts[:-1]:
            cur = cur.setdefault(part, {})
        cur[parts[-1]] = value
        self.save()

    @property
    def workspace(self) -> Path:
        return self.paths.workspace.resolve()
