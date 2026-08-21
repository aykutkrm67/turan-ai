from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

from .mission_engine import MissionEngine
from .operator_bus import OperatorBus


class UnifiedMissionController:
    """Turan 2.0: objective -> typed, persistent, verifiable milestones."""

    def __init__(self, settings, llm):
        self.settings = settings
        self.llm = llm
        self.max_milestones = max(4, min(int(self._get("features.mission_controller2.max_milestones", 24)), 32))

    def _get(self, key: str, default=None):
        try:
            return self.settings.get(key, default)
        except Exception:
            return default

    @staticmethod
    def _compact_context(context: dict | None) -> dict:
        context = dict(context or {})
        fg = context.get("foreground") or {}
        apps = [str(x.get("name") or "") for x in (context.get("apps") or []) if isinstance(x, dict)][:100]
        files = [
            {"root": x.get("root"), "name": x.get("name"), "type": x.get("type")}
            for x in (context.get("files") or []) if isinstance(x, dict)
        ][:60]
        windows = [str(x.get("title") or "") for x in (context.get("windows") or []) if isinstance(x, dict)][:20]
        return {
            "installed_apps": apps,
            "visible_windows": windows,
            "foreground": (fg.get("window") or {}) if isinstance(fg, dict) else {},
            "files": files,
            "roots": context.get("roots") or {},
            "system": context.get("system") or {},
        }

    @staticmethod
    def _default_success(kind: str, row: dict, prompt: str) -> str:
        if kind == "open_app":
            return f"{row.get('app') or 'İstenen uygulama'} penceresi gerçekten açık ve önde."
        if kind == "open_settings":
            return "İstenen Windows Ayarları sayfası görünür ve erişilebilir."
        if kind in {"web_research", "deep_research"}:
            return "Araştırma sonuçları ve kullanılabilir kaynaklar elde edildi."
        if kind == "software_prepare":
            return "Programın yerelde kurulu olup olmadığı belirlendi; yoksa doğrulanmış kurulum adayı veya resmi kaynak bulundu."
        if kind == "research_app_usage":
            return "Uygulamanın istenen işlemi için kullanılabilir kullanım bilgisi ve kaynaklar bulundu."
        if kind == "find_files":
            return "İstenen dosya/klasör aramasının sonucu elde edildi."
        if kind == "analyze_files":
            return "İstenen kullanıcı klasörü analiz edildi ve sonuç üretildi."
        if kind == "ui":
            return str(row.get("success") or "Bu UI kilometre taşının görünür sonucu gerçekten oluştu.")
        if kind == "wait":
            return "Bekleme tamamlandı."
        return str(row.get("success") or "Kilometre taşı sonuç kanıtıyla tamamlandı.")

    @classmethod
    def _annotate(cls, actions: list[dict], prompt: str, source: str) -> list[dict]:
        out = []
        for idx, raw in enumerate(actions, 1):
            row = OperatorBus.sanitize(raw)
            if not row:
                continue
            row.setdefault("_id", f"M{idx:02d}")
            row.setdefault("_source", source)
            row.setdefault("_goal", str(row.get("goal") or row.get("name") or row.get("query") or prompt)[:2400])
            if not row.get("_success"):
                kind = "ui" if row.get("action") == "human_ui_goal" else str(row.get("action") or "")
                row["_success"] = cls._default_success(kind, row, prompt)[:1600]
            out.append(row)
        return out

    def _planner(self, prompt: str, context: dict | None) -> list[dict]:
        ctx = self._compact_context(context)
        system = (
            "Sen Turan 2.0 Mission Controller'sın. Kullanıcının bilgisayar hedefini küçük, sıralı, doğrulanabilir kilometre taşlarına böl. "
            "ÖNCE verilen yerel algı bağlamını kullan. Program zaten kuruluysa indirme planlama. Bir uygulamayı açmak nihai hedef değilse orada durma. "
            "Bilmediğin uygulama kullanımı için research_app_usage, sonra open_app ve ardından ui kilometre taşları üret. "
            "Web araştırması gerekiyorsa web_research/deep_research ayrı kilometre taşıdır. Program yoksa software_prepare kullan; KURULUM action'ı üretme, kullanıcı onayını TaskEngine yönetir. "
            "Windows/program içi etkileşimler için ui kullan ve success alanına gözle/Windows UIA ile doğrulanabilecek sonucu yaz. "
            "Dosya/klasör aramasında find_files/analyze_files kullan. Shell/CMD/PowerShell/registry/UAC/admin/parola/PIN/güvenlik kapatma/format/reset/uninstall üretme. "
            "Yalnız JSON: {\"milestones\":[{\"kind\":\"open_app|open_settings|web_research|deep_research|software_prepare|research_app_usage|open_path|find_files|analyze_files|ui|wait|system_doctor\","
            "\"app\":\"\",\"page\":\"\",\"goal\":\"\",\"success\":\"\",\"query\":\"\",\"path\":\"\",\"root\":\"\",\"seconds\":1}]}. "
            f"En fazla {self.max_milestones} kilometre taşı. Kullanıcının istemediği iş ekleme."
        )
        user = f"HEDEF: {prompt}\nYEREL ALGILAMA: {json.dumps(ctx, ensure_ascii=False, default=str)[:26000]}"
        try:
            raw = self.llm.chat("fast", [{"role": "system", "content": system}, {"role": "user", "content": user}], json_mode=True)
            obj = self.llm.parse_json(raw)
            rows = list(obj.get("milestones") or []) if isinstance(obj, dict) else []
        except Exception:
            rows = []

        actions = []
        for row in rows[: self.max_milestones]:
            if not isinstance(row, dict):
                continue
            kind = str(row.get("kind") or "").strip().lower()
            success = str(row.get("success") or self._default_success(kind, row, prompt)).strip()[:1600]
            action: dict[str, Any] | None = None
            if kind == "open_app":
                app = str(row.get("app") or row.get("goal") or "").strip()[:120]
                if app: action = {"action": "open_app", "name": app}
            elif kind == "open_settings":
                action = {"action": "open_settings", "page": str(row.get("page") or "general")[:40]}
            elif kind in {"web_research", "deep_research"}:
                q = str(row.get("query") or row.get("goal") or prompt).strip()[:500]
                if q: action = {"action": kind, "query": q}
            elif kind == "software_prepare":
                app = str(row.get("app") or row.get("goal") or "").strip()[:120]
                if app: action = {"action": "software_prepare", "name": app}
            elif kind == "research_app_usage":
                app = str(row.get("app") or "").strip()[:120]
                if app: action = {"action": "research_app_usage", "name": app, "question": str(row.get("goal") or prompt)[:2000]}
            elif kind == "open_path":
                path = str(row.get("path") or "").strip()[:500]
                if path: action = {"action": "open_path", "path": path}
            elif kind == "find_files":
                q = str(row.get("query") or row.get("goal") or "").strip()[:300]
                if q: action = {"action": "find_files", "query": q}
            elif kind == "analyze_files":
                action = {"action": "analyze_files", "root": str(row.get("root") or "desktop")[:40]}
            elif kind == "system_doctor":
                action = {"action": "system_doctor", "issue": str(row.get("goal") or prompt)[:2000]}
            elif kind == "wait":
                try: sec = max(.2, min(float(row.get("seconds", 1)), 8.0))
                except Exception: sec = 1.0
                action = {"action": "wait", "seconds": sec}
            elif kind == "ui":
                goal = str(row.get("goal") or "").strip()[:2600]
                if goal: action = {"action": "human_ui_goal", "goal": MissionEngine.goal_with_success(goal, success)[:3500]}
            if action:
                action["_success"] = success
                actions.append(action)
        return actions

    @staticmethod
    def _fallback(prompt: str) -> list[dict]:
        actions = []
        for clause in MissionEngine.fallback_clauses(prompt):
            n = MissionEngine.norm(clause)
            if OperatorBus.risky_text(clause):
                continue
            if any(x in n for x in ("google", "internet", "web")) and any(x in n for x in ("ara", "arastir", "bul", "incele", "karsilastir")):
                actions.append({"action": "web_research", "query": clause, "_success": "Araştırma sonucu ve kaynaklar elde edildi."})
            else:
                actions.append({"action": "human_ui_goal", "goal": clause, "_success": f"Şu görünür hedef gerçekten tamamlandı: {clause}"})
        if not actions and MissionEngine.is_actionable(prompt):
            actions = [{"action": "human_ui_goal", "goal": prompt, "_success": "Kullanıcının görünür bilgisayar hedefi gerçekten tamamlandı."}]
        return actions

    def plan(self, prompt: str, context: dict | None = None, deterministic: list[dict] | None = None) -> list[dict]:
        # Strong deterministic file missions win because they can be proved on disk.
        exact = MissionEngine.visible_workspace_plan(prompt)
        if exact:
            return self._annotate(exact, prompt, "turan2_exact")

        if MissionEngine.needs_mission_controller(prompt):
            actions = self._planner(prompt, context)
            if len(actions) < 2 and MissionEngine.action_hits(prompt) >= 2:
                actions = self._fallback(prompt)
            if actions:
                return self._annotate(actions, prompt, "turan2_fast")

        if deterministic:
            return self._annotate(deterministic, prompt, "turan2_deterministic")

        actions = self._planner(prompt, context)
        if not actions:
            actions = self._fallback(prompt)
        return self._annotate(actions, prompt, "turan2_fallback")

    @staticmethod
    def save_state(out_dir: Path, *, prompt: str, plan: list[dict], current: int, completed: list[dict], status: str, last_error: str = "") -> Path:
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "mission_state.json"
        temp = out_dir / "mission_state.tmp"
        data = {
            "version": "TURAN-2.0",
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "prompt": prompt,
            "status": status,
            "current_index": int(current),
            "plan": plan,
            "completed": completed[-60:],
            "last_error": str(last_error or "")[:5000],
        }
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        os.replace(temp, path)
        return path
