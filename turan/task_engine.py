from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from .autopilot import ProjectJournal
from .backup import BackupManager
from .browser_agent import BrowserAgent
from .builder_core import BuilderCore
from .db import Database
from .desktop_agent import DesktopMouseAgent, DesktopPathPlanner
from .desktop_operator import DesktopOperator
from .game_agent import GameAgent
from .game_pilot import GamePilot
from .memory import MemoryStore
from .mission_engine import MissionEngine
from .research_agent import ResearchAgent
from .multiagent import MultiAgent
from .policy import Policy, SecurityError
from .package_agent import PackageAgent
from .repair import RepairManager
from .router import ModelRouter
from .self_improve import SelfImprovementLab
from .system_agent import SystemAgent
from .validators import FunctionalValidator, QualityGate, VisualValidator, WebValidator
from .vision_agent import VisionAgent
from .voice_agent import VoiceAgent
from .vm_agent import VirtualBoxAgent
from .web_repair import WebRepairEngine
from .visual_repair import VisualRepairEngine
from .v20_core import TuranV20Core, EvidenceReviewer


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def slug(text: str, default="project") -> str:
    s = re.sub(r"[^a-zA-Z0-9_\-çğıöşüÇĞİÖŞÜ]+", "_", (text or "").strip()).strip("_")
    return s[:80] or default


EXECUTOR_SYSTEM = r"""Sen Turan Executor'sın. Her tur SADECE tek JSON nesnesi döndür. JSON dışında metin yazma.

ACTIONLAR:
{"action":"make_directory","path":"proje/alt"}
{"action":"write_file","path":"proje/dosya.ext","content":"..."}
{"action":"read_file","path":"proje/dosya.ext"}
{"action":"list_files","path":"proje"}
{"action":"run_python","path":"proje/test.py"}
{"action":"validate_web","path":"proje"}
{"action":"validate_visual","path":"proje"}
{"action":"validate_functional","path":"proje"}
{"action":"validate_quality","path":"proje"}
{"action":"memory_remember","project":"proje","kind":"decision|lesson|result|constraint|checkpoint|note","title":"...","content":"...","importance":70,"tags":[]}
{"action":"memory_recall","project":"proje","query":"..."}
{"action":"browser_search","query":"..."}
{"action":"browser_fetch","url":"https://..."}
{"action":"research","query":"..."}
{"action":"vision_screenshot","path":"proje/screenshot.png","question":"..."}
{"action":"vision_camera","path":"proje/camera.png","question":"..."}
{"action":"desktop_observe","path":"proje/desktop.png","question":"Ekranda ne var?"}
{"action":"mouse_move_abs","x":960,"y":540,"duration":0.8}
{"action":"mouse_move_rel","dx":150,"dy":0,"duration":0.6}
{"action":"mouse_demo_center","duration":0.9}
{"action":"voice_speak","text":"..."}
{"action":"voice_listen"}
{"action":"system_start_app","alias":"izinli_alias"}
{"action":"vm_list"}
{"action":"vm_start","name":"VM adi"}
{"action":"vm_power","name":"VM adi"}
{"action":"vm_snapshot","name":"VM adi","label":"before_test"}
{"action":"vm_restore","name":"VM adi","label":"before_test"}
{"action":"package_install","alias":"virtualbox"}
{"action":"game_start","process":"izinli.exe","online":false}
{"action":"game_press","key":"w","duration":0.2}
{"action":"game_mouse","dx":100,"dy":0,"duration":0.1}
{"action":"game_click","button":"left"}
{"action":"game_autopilot","process":"izinli.exe","goal":"oyun hedefi","online":false,"ticks":10}
{"action":"snapshot","label":"before_change"}
{"action":"respond","message":"..."}

KURALLAR:
- Tüm proje dosyaları yalnızca workspace içinde.
- Shell/CMD/PowerShell/registry/root yok. System/Game yalnızca host allowlist ve feature flag izin verirse çalışır.
- Desktop mouse yalnızca kullanıcı açıkça fare/mouse/imleç hareketi istediğinde çalışır; görünür normal OS girdisi kullanır. Click varsayılan kapalıdır.
- Bir action başarılı olduysa aynısını gereksiz tekrar etme.
- Validator hata mesajı hangi dosya türünü işaret ediyorsa Repair Manager o tür dışında write_file'i bloklar. Bu kuralı aşmaya çalışma.
- Repair sırasında en fazla iki read/list yap, sonra gerçek farklı write_file yap.
- Responsive CSS/@media hatası CSS dosyasında çözülür. JS syntax/app.js hatası JS'de çözülür. Stylesheet href/link hatası HTML'de çözülür.
- Aynı görsel hata ikinci kez gelirse HTML + CSS birlikte ciddi redesign gerekir.
- Web projelerinde run_python uydurma. validate_web -> validate_visual -> validate_functional -> validate_quality zincirini geçir.
- Kullanıcı açıkça internet araştırması istemediyse browser_search/browser_fetch/research kullanma. Yerel web projesinde dosyalar hazırsa doğrudan validator zincirine geç.
- browser_search boş sonuç döndürürse browser_fetch çağırma; validator veya yerel görev akışına dön.
- Quality Gate >= eşik ve Reviewer approve olmadan respond ile tamamlamaya çalışma.
- Python projesinde run_python ile doğrula.
- Kullanıcının istemediği CPU/RAM/model kartı vb. özellikleri ekleme.
"""


class TaskEngine:
    ALLOWED_IMPORTS = {"math","statistics","random","datetime","collections","itertools","functools","decimal","fractions","json","re","string"}
    BLOCKED_CALLS = {"open","eval","exec","compile","__import__","input","breakpoint","globals","locals","vars","getattr","setattr","delattr"}
    BLOCKED_ATTRS = {"system","popen","remove","unlink","rmdir","mkdir","write_text","write_bytes","open","connect","urlopen","request","run","popen","kill","terminate","chmod","chown","rename","replace"}

    def __init__(self, settings, llm, audit):
        self.settings = settings
        self.home = settings.home
        self.policy = Policy(settings.workspace)
        self.db = Database(settings.paths.memory / "turan.db")
        self.memory = MemoryStore(self.db)
        self.llm = llm
        self.audit = audit
        self.router = ModelRouter()
        self.multi = MultiAgent(llm, self.memory)
        self.repair = RepairManager(max_reads=2)
        self.web_repair = WebRepairEngine(llm, max_attempts=int(settings.get("quality.repair_attempts", 3)))
        self.visual_repair = VisualRepairEngine(llm, max_attempts=int(settings.get("quality.visual_repair_attempts", 4)), min_accept_score=int(settings.get("quality.visual_repair_min_score", 75)))
        self.builder = BuilderCore(llm, max_attempts=int(settings.get("quality.builder_attempts", 2)))
        self.web = WebValidator()
        self.visual = VisualValidator(llm, vision_model_enabled=True)
        self.functional = FunctionalValidator()
        self.quality = QualityGate(self.web, self.visual, self.functional, threshold=int(settings.get("quality.threshold", 90)))
        self.browser = BrowserAgent(self.policy, enabled=bool(settings.get("features.browser.enabled", True)), max_bytes=int(settings.get("features.browser.max_bytes", 2_000_000)))
        self.researcher = ResearchAgent(self.browser, llm)
        self.vision = VisionAgent(llm, enabled=bool(settings.get("features.vision.enabled", True)), camera_enabled=bool(settings.get("features.vision.camera_enabled", False)), camera_index=int(settings.get("features.vision.camera_index", 0)))
        self.desktop = DesktopMouseAgent(enabled=bool(settings.get("features.desktop_control.enabled", True)), allow_click=bool(settings.get("features.desktop_control.allow_click", False)))
        self.desktop_planner = DesktopPathPlanner(max_waypoints=int(settings.get("features.desktop_control.max_waypoints", 48)))
        self.desktop_operator = DesktopOperator(settings, llm, self.vision, self.browser, audit, workspace=self.policy.workspace)
        self.voice = VoiceAgent(settings.home / str(settings.get("features.voice.vosk_model", "models/vosk-model-small-tr-0.3")), wake_word=str(settings.get("features.voice.wake_word", "hey turan")), enabled=bool(settings.get("features.voice.enabled", False)))
        self.system = SystemAgent(enabled=bool(settings.get("features.system.enabled", False)), allowed_apps=settings.get("features.system.allowed_apps", {}))
        self.vm = VirtualBoxAgent(enabled=bool(settings.get("features.virtualbox.enabled", False)))
        self.packages = PackageAgent(enabled=bool(settings.get("features.package_manager.enabled", False)), allowlist=settings.get("features.package_manager.allowlist", {}))
        self.game = GameAgent(enabled=bool(settings.get("features.game.enabled", False)), allow_online=bool(settings.get("features.game.allow_online", False)), allowed_processes=settings.get("features.game.allowed_processes", []))
        self.game_pilot = GamePilot(self.game, self.vision, llm, settings.workspace, tick_limit=int(settings.get("features.game.tick_limit", 25)))
        self.backup = BackupManager(self.home)
        self.self_lab = SelfImprovementLab(self.home, llm, browser=self.browser, enabled=bool(settings.get("features.self_improvement.enabled", True)))
        self.v20 = TuranV20Core(self.home, memory=self.memory, audit=self.audit, settings=self.settings)
        self._threads: dict[int, threading.Thread] = {}
        self._done_events: dict[int, threading.Event] = {}
        self._cancel: set[int] = set()
        self._approval_events: dict[int, threading.Event] = {}
        self._approval_decision: dict[int, bool] = {}
        self._owned: dict[int, set[Path]] = {}
        self._resume_interrupted()

    @staticmethod
    def _self_improvement_requested(prompt: str) -> bool:
        p = (prompt or "").lower().replace("ı", "i").replace("İ", "i")
        phrases = (
            "kendini geliştir", "kendini gelistir", "kendi kodunu geliştir", "kendi kodunu gelistir",
            "kodunu düzenle", "kodunu duzenle", "kodunu düzelt", "kodunu duzelt",
            "self improve", "self-improve",
        )
        return any(x in p for x in phrases)

    def _run_self_improvement_task(self, task_id: int, prompt: str) -> bool:
        if not self._self_improvement_requested(prompt):
            return False
        if not bool(self.settings.get("features.self_improvement.enabled", True)):
            raise RuntimeError("Self-improvement devre dışı.")
        self._set(task_id, status="running", phase="self_improvement", project="turan_core", error=None)
        self.audit.write("self_improvement_start", task_id=task_id, prompt=prompt[:2000])
        no = 1
        self._step(task_id, no, "self_improvement_gate", "turan_core", "completed", "Açık kullanıcı komutu algılandı. Test geçmeden apply/completed yok; güvenlik-kritik kaynaklar korumalı.")
        report = self.self_lab.improve_from_instruction(
            prompt,
            explicit_apply=bool(self.settings.get("features.self_improvement.apply_on_explicit_command", True)),
            max_attempts=int(self.settings.get("features.self_improvement.max_attempts", 3)),
            test_timeout=int(self.settings.get("features.self_improvement.test_timeout", 180)),
        )
        no += 1
        research = report.get("research") or {}
        self._step(task_id, no, "self_improvement_research", str(research.get("query") or prompt)[:900], "completed" if research.get("ok") else "error", json.dumps(research, ensure_ascii=False, default=str)[:16000])
        for row in report.get("attempts") or []:
            no += 1
            tests = row.get("tests") or {}
            meta = row.get("meta") or {}
            self._step(task_id, no, f"self_improvement_candidate_{row.get('attempt')}", str(meta.get("relative_file") or report.get("target") or "")[:900], "completed" if tests.get("pass") else "error", json.dumps({"meta": meta, "tests": tests}, ensure_ascii=False, default=str)[:16000])
        source_urls = [str(x.get("url") or "") for x in (research.get("sources") or []) if x.get("url")][:8]
        try:
            self.v20.sources.remember_many(str(research.get("query") or prompt), list(research.get("sources") or []))
        except Exception:
            pass
        self.memory.remember(
            "turan_core", "lesson", "Self-improvement araştırma ve test sonucu",
            json.dumps({"target": report.get("target"), "sources": source_urls, "ok": report.get("ok"), "message": report.get("message"), "error": report.get("error")}, ensure_ascii=False),
            ["self-improvement", "research", "regression"], 90,
        )
        if not (report.get("ok") and report.get("promoted") and (report.get("live_tests") or {}).get("pass")):
            raise RuntimeError(str(report.get("error") or report.get("message") or "Self-improvement tüm test kapılarını geçemedi; canlı kod değiştirilmedi."))
        no += 1
        self._step(task_id, no, "self_improvement_live_verify", str(report.get("target") or "turan_core"), "completed", json.dumps(report.get("live_tests") or {}, ensure_ascii=False, default=str)[:16000])
        benchmark = report.get("benchmark") or {}
        versioning = report.get("versioning") or self.v20.versioning.status()
        result = f"completed: Self-improvement başarıyla uygulandı; internet araştırması, candidate, benchmark ve canlı regression testleri geçti. Hedef: {report.get('target')}. Versioning: {versioning.get('mode')}."
        self.memory.remember("turan_core", "result", "Self-improvement completed", result, ["completed", "self-improvement"], 95)
        self._set(task_id, status="completed", phase="completed", result=result, error=None)
        self.audit.write("task_complete", task_id=task_id, result=result[:2000])
        return True

    def _resume_interrupted(self):
        # Resume is conservative: tasks become available for explicit resume; no surprise auto-run.
        pass

    def create_task(self, prompt: str) -> int:
        prompt = re.sub(r"\s+", " ", (prompt or "").strip())
        if not prompt: raise ValueError("Görev boş olamaz.")
        if len(prompt) > 12000: raise ValueError("Görev çok uzun.")
        route = self.router.classify(prompt)
        ts = now()
        task_id = self.db.execute("INSERT INTO tasks(prompt,status,phase,route,model,created_at,updated_at) VALUES(?,?,?,?,?,?,?)", (prompt,"queued","planner",route,self.llm.model(route),ts,ts))
        done = threading.Event()
        self._done_events[task_id] = done
        t = threading.Thread(target=self._thread_entry, args=(task_id, prompt, done), daemon=True, name=f"TuranTask-{task_id}")
        self._threads[task_id] = t
        t.start()
        return task_id

    def resume_task(self, task_id: int):
        row = self.db.one("SELECT * FROM tasks WHERE id=?", (int(task_id),))
        if not row: raise ValueError("Görev bulunamadı.")
        if row["status"] not in {"interrupted","error","cancelled"}: raise ValueError("Bu görev resume edilemez.")
        self.db.execute("UPDATE tasks SET status='queued',phase='planner',error=NULL,updated_at=? WHERE id=?", (now(),task_id))
        done = threading.Event()
        self._done_events[task_id] = done
        t = threading.Thread(target=self._thread_entry, args=(task_id, row["prompt"], done), daemon=True, name=f"TuranResume-{task_id}")
        self._threads[task_id] = t; t.start()

    def _thread_entry(self, task_id: int, prompt: str, done: threading.Event) -> None:
        try:
            self._run(task_id, prompt)
        finally:
            done.set()

    def wait_task(self, task_id: int, timeout: float | None = None) -> bool:
        """Wait until the worker has fully returned, not merely published a DB status."""
        ev = self._done_events.get(int(task_id))
        if ev is None:
            t = self._threads.get(int(task_id))
            if t is None:
                return True
            t.join(timeout=timeout)
            return not t.is_alive()
        return bool(ev.wait(timeout=timeout))

    def cancel_task(self, task_id: int):
        self._cancel.add(int(task_id))
        self.db.execute("UPDATE tasks SET status='cancelled',updated_at=? WHERE id=?", (now(),int(task_id)))
        ev = self._approval_events.get(int(task_id))
        if ev: ev.set()

    def approve(self, task_id: int, approved: bool):
        self._approval_decision[int(task_id)] = bool(approved)
        ev = self._approval_events.get(int(task_id))
        if ev: ev.set()

    def list_tasks(self, limit=50):
        return self.db.query("SELECT * FROM tasks ORDER BY id DESC LIMIT ?", (int(limit),))

    def list_task_summaries(self, limit=50):
        """Lightweight rows for the live control panel.

        Never ship plan/review/result blobs on the 2-second dashboard poll.
        Full task details stay available through ``task(id)``. This keeps the
        HTTP control room responsive while a second or later task is actively
        producing large evidence payloads.
        """
        rows = self.db.query(
            "SELECT id,prompt,project,status,phase,route,model,error,created_at,updated_at "
            "FROM tasks ORDER BY id DESC LIMIT ?",
            (int(limit),),
        )
        for row in rows:
            # The card only needs a short diagnostic hint. A giant traceback
            # should never inflate the dashboard response.
            if row.get("error"):
                row["error"] = str(row["error"])[:1200]
        return rows

    def task(self, task_id: int):
        row = self.db.one("SELECT * FROM tasks WHERE id=?", (int(task_id),))
        if not row: return None
        row["steps"] = self.db.query("SELECT * FROM steps WHERE task_id=? ORDER BY step_no,id", (int(task_id),))
        return row

    def task_compact(self, task_id: int):
        """Small task payload for the live panel.

        V22.4 never ships raw model/vision JSON on the polling path.  The full
        forensic payload remains available through ``task()`` and the Logs view,
        while the command-center timeline receives only human-scale metadata.
        """
        row = self.db.one(
            "SELECT id,prompt,project,status,phase,route,model,error,result,created_at,updated_at "
            "FROM tasks WHERE id=?", (int(task_id),)
        )
        if not row:
            return None
        if row.get("error"):
            row["error"] = str(row["error"])[:1800]
        if row.get("result"):
            row["result"] = str(row["result"])[:12000]
        row["steps"] = self.db.query(
            "SELECT id,step_no,action,detail,status,created_at FROM steps "
            "WHERE task_id=? ORDER BY step_no,id", (int(task_id),)
        )
        return row

    def _set(self, task_id: int, **fields):
        if not fields: return
        fields["updated_at"] = now()
        sql = "UPDATE tasks SET " + ",".join(f"{k}=?" for k in fields) + " WHERE id=?"
        self.db.execute(sql, tuple(fields.values()) + (int(task_id),))

    def _step(self, task_id: int, no: int, action: str, detail: str, status: str, output: str):
        self.db.execute("INSERT INTO steps(task_id,step_no,action,detail,status,output,created_at) VALUES(?,?,?,?,?,?,?)", (task_id,no,action,detail[:1000],status,output[:12000],now()))
        self.audit.write("task_step", task_id=task_id, step=no, action=action, status=status, output=output[:1500])

    @staticmethod
    def _is_web(prompt: str, plan: dict) -> bool:
        if str(plan.get("project_type", "")).lower() == "web": return True
        p = prompt.lower()
        return any(x in p for x in ("web", "html", "css", "javascript", "responsive", "arayüz", "arayuz", "dashboard"))

    def _approval(self, task_id: int, reason: str) -> bool:
        ev = threading.Event(); self._approval_events[task_id] = ev
        self._approval_decision.pop(task_id, None)
        self._set(task_id, status="approval_required", phase="approval", error=reason)
        self.audit.write("approval_required", task_id=task_id, reason=reason)
        ev.wait(timeout=3600 * 6)
        approved = bool(self._approval_decision.pop(task_id, False))
        self._approval_events.pop(task_id, None)
        if task_id in self._cancel: return False
        self._set(task_id, status="running", phase="executor", error=None if approved else "Onay reddedildi.")
        return approved

    def _validate_python(self, path: Path):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name.split(".")[0] for a in node.names] if isinstance(node, ast.Import) else [str(node.module or "").split(".")[0]]
                for n in names:
                    if n not in self.ALLOWED_IMPORTS: raise SecurityError(f"Python import engellendi: {n}")
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id in self.BLOCKED_CALLS: raise SecurityError(f"Python çağrısı engellendi: {node.func.id}")
                if isinstance(node.func, ast.Attribute) and node.func.attr in self.BLOCKED_ATTRS: raise SecurityError(f"Python attribute engellendi: {node.func.attr}")

    def _run_desktop_operator_task(self, task_id: int, prompt: str) -> bool:
        if not self.desktop_operator.should_handle(prompt):
            return False
        if bool(self.settings.get("control_room.remote_enabled", False)) or bool(self.settings.get("features.remote.enabled", False)):
            raise RuntimeError("Desktop Operator remote modda kapalıdır.")
        if not bool(self.settings.get("features.desktop_operator.enabled", True)):
            raise RuntimeError("Desktop Operator devre dışı.")

        project_name = f"desktop_operator_{task_id}"
        project_dir = self.policy.path(project_name)
        project_dir.mkdir(parents=True, exist_ok=True)
        self._set(task_id, project=project_name, phase="desktop_operator")
        no = 0
        preflight = {}
        if bool(self.settings.get("features.mission_controller2.preflight_scan", True)):
            try:
                preflight = self.desktop_operator.execute({"action":"environment_scan"}, project_dir)
                no += 1
                self._step(task_id, no, "operator_preflight_perception", project_name, "completed", json.dumps(preflight, ensure_ascii=False, default=str)[:16000])
            except Exception as exc:
                no += 1
                self._step(task_id, no, "operator_preflight_perception", project_name, "error", str(exc))
                preflight = {}
        try:
            os_ctx = self.desktop_operator._planner_context(prompt, preflight)
            no += 1
            contract = dict(os_ctx.get("contract") or {})
            detail = "domains=" + ",".join(contract.get("domains") or []) + "; read_only=" + str(bool(contract.get("read_only"))) + "; web=" + str(bool(contract.get("internet_allowed")))
            self._step(task_id, no, "windows_intelligence_grounding", detail, "completed", json.dumps(os_ctx, ensure_ascii=False, default=str)[:16000])
        except Exception as exc:
            no += 1
            self._step(task_id, no, "windows_intelligence_grounding", project_name, "error", str(exc))
        plan = self.desktop_operator.plan(prompt, preflight=preflight)
        deterministic_operator = bool(self.desktop_operator.validate_plan(self.desktop_operator._deterministic_plan(prompt)))
        graph = self.v20.new_graph(project_dir, prompt, plan) if bool(self.settings.get("features.v20.enabled", True)) else None
        self.v20.guardian.heartbeat(task_id, "desktop_operator_plan")
        no += 1
        self._step(task_id, no, "operator_plan", project_name, "completed", json.dumps({"actions":plan, "task_graph": graph.summary() if graph else {}}, ensure_ascii=False)[:16000])
        completed = []
        read_only_answer = ""
        recovery_rounds: dict[int, int] = {}
        milestone_verify_failures: dict[str, int] = {}
        replan_rounds = 0
        try:
            state_path = self.desktop_operator.mission2.save_state(project_dir, prompt=prompt, plan=plan, current=0, completed=completed, status="running")
            no += 1
            self._step(task_id, no, "mission_state_persist", str(state_path), "completed", "Turan 2.0 görev durumu diske yazıldı.")
        except Exception as exc:
            no += 1
            self._step(task_id, no, "mission_state_persist", project_name, "error", str(exc))
        i = 0
        while i < len(plan):
            if task_id in self._cancel:
                raise RuntimeError("Görev kullanıcı tarafından durduruldu.")
            if (self.home / "KILL_SWITCH").exists():
                raise RuntimeError("Turan kill-switch aktif.")
            action = plan[i]
            name = str(action.get("action") or "operator")
            node_id = str(action.get("_id") or f"D{i+1:02d}")
            if graph:
                graph.ensure_action(action)
                graph.mark_running_id(node_id)
            self.v20.guardian.heartbeat(task_id, f"{node_id}:{name}")
            try:
                skill_hint = self.v20.skills.suggest(action) if bool(self.settings.get("features.v20.enabled", True)) else None
            except Exception:
                skill_hint = None
            if skill_hint:
                no += 1
                self._step(task_id, no, "v20_skill_recall", node_id, "completed", json.dumps(skill_hint, ensure_ascii=False)[:8000])
            if bool(self.settings.get("features.v20.resource_guard", True)):
                resource_state = self.v20.resources.snapshot()
                if resource_state.get("throttle"):
                    no += 1
                    self._step(task_id, no, "v20_resource_guard", node_id, "completed", json.dumps(resource_state, ensure_ascii=False))
                    time.sleep(0.35)
            no += 1
            try:
                result = self.desktop_operator.execute(action, project_dir)
                status = "completed" if result.get("ok", True) else "error"
                output = json.dumps(result, ensure_ascii=False, default=str)[:16000]
            except Exception as exc:
                status = "error"
                output = f"{type(exc).__name__}: {exc}"
            self._step(task_id, no, f"operator_{name} {i+1}/{len(plan)}", str(action)[:900], status, output)

            # TURAN 2.0: Act is not Verify. Every visible milestone carrying
            # _verify must independently prove its success criterion before the
            # mission is allowed to advance.
            if status == "completed" and bool(action.get("_verify", False)) and bool(self.settings.get("features.mission_controller2.verify_each_milestone", True)):
                no += 1
                try:
                    milestone_check = self.desktop_operator.verify_milestone(action, result if isinstance(result, dict) else {}, project_dir)
                except Exception as exc:
                    milestone_check = {"satisfied": False, "confidence": 0, "reason": f"Milestone verifier error: {exc}", "next_goal": str(action.get("_success") or action.get("goal") or prompt)}
                m_ok = bool(milestone_check.get("satisfied"))
                self._step(task_id, no, f"milestone_verify {action.get('_id') or i+1}", str(action.get("_success") or action.get("_goal") or name)[:900], "completed" if m_ok else "error", json.dumps(milestone_check, ensure_ascii=False, default=str)[:16000])
                if not m_ok:
                    mid = str(action.get("_id") or f"idx{i}")
                    used = int(milestone_verify_failures.get(mid, 0))
                    max_recovery = max(1, min(int(self.settings.get("features.mission_controller2.recovery_per_milestone", 2)), 3))
                    if used < max_recovery:
                        milestone_verify_failures[mid] = used + 1
                        next_goal = str(milestone_check.get("next_goal") or action.get("goal") or action.get("_success") or prompt).strip()[:3000]
                        success = str(action.get("_success") or next_goal).strip()[:1600]
                        knowledge = ""
                        # V22.3: deterministic local app/text milestones never
                        # escape to web research. Their recovery must stay inside
                        # Windows UIA / visible input so Edge/Copilot cannot hijack
                        # a Notepad-style task.
                        local_deterministic = name in {"open_app", "type_in_app", "verify_app_text", "visible_notepad_write_file", "visible_create_folder", "verify_text_file"}
                        if (not local_deterministic) and bool(self.settings.get("features.mission_controller2.research_on_stall", True)):
                            try:
                                active = self.desktop_operator._active_window_controls(limit=24)
                                title = str((active.get("window") or {}).get("title") or "")
                                knowledge = self.desktop_operator._research_ui_goal(next_goal, title)
                            except Exception:
                                knowledge = ""
                        if local_deterministic:
                            # V22.3: retry the same closed-vocabulary Windows action.
                            # Never replace a Notepad/local action with the generic
                            # human_ui_goal planner, because that can re-target the
                            # currently focused browser and recreate the V22.2 drift.
                            recovery = dict(action)
                            recovery["_id"] = f"{mid}R{used+1}"
                            recovery["_source"] = "v22_3_local_deterministic_retry"
                            recovery["_goal"] = next_goal
                            recovery["_success"] = success
                            recovery["_verify"] = True
                        else:
                            recovery = {
                                "action": "human_ui_goal",
                                "goal": MissionEngine.goal_with_success(next_goal, success)[:3500],
                                "knowledge": knowledge[:10000],
                                "_id": f"{mid}R{used+1}",
                                "_source": "turan2_milestone_recovery",
                                "_goal": next_goal,
                                "_success": success,
                                "_verify": True,
                                "_risk": "low",
                                "_visible": True,
                            }
                        plan.insert(i + 1, recovery)
                        no += 1
                        self._step(task_id, no, f"milestone_recovery_plan {mid} {used+1}/{max_recovery}", next_goal[:900], "completed", json.dumps(recovery, ensure_ascii=False, default=str)[:12000])
                        try:
                            self.desktop_operator.mission2.save_state(project_dir, prompt=prompt, plan=plan, current=i+1, completed=completed, status="recovering", last_error=str(milestone_check.get("reason") or "not verified"))
                        except Exception:
                            pass
                        i += 1
                        continue
                    status = "error"
                    output = "MILESTONE_NOT_VERIFIED: " + str(milestone_check.get("reason") or "hedef kanıtlanamadı")

            if status == "completed":
                if graph:
                    graph.mark_success_id(node_id, {"type": "action_result", "verified": bool(action.get("_verify", False)) or bool((result or {}).get("verified", False)) if isinstance(result, dict) else False, "action": name})
                try:
                    learned_skill = self.v20.skills.record_success(action, str(action.get("_success") or name), result if isinstance(result, dict) else {})
                    if learned_skill:
                        no += 1
                        self._step(task_id, no, "v20_skill_learned", learned_skill.get("name", "skill"), "completed", json.dumps(learned_skill, ensure_ascii=False)[:8000])
                except Exception:
                    pass
                # V15 SOFTWARE FLOW: discovery/download is separate from install.
                # Only TaskEngine may add software_install, and only after the
                # user explicitly presses Onayla in Control Room.
                if name == "software_prepare" and isinstance(result, dict):
                    if result.get("already_installed"):
                        app_name = str(result.get("resolved", {}).get("name") or result.get("name") or "")
                        if app_name:
                            plan.insert(i + 1, {"action": "open_app", "name": app_name})
                    elif result.get("approval_required") and isinstance(result.get("candidate"), dict):
                        reason = str(result.get("approval_reason") or "Program kuruluma hazır. Kurulumu başlatayım mı?")[:4000]
                        if not self._approval(task_id, reason):
                            no += 1
                            self._step(task_id, no, "software_install_approval", reason, "completed", "Kullanıcı kurulumu onaylamadı. İndirme/araştırma sonucu korundu; kurulum yapılmadı.")
                            final = "Program bulundu/hazırlandı ancak kurulum kullanıcı tarafından onaylanmadı. Sistem değişikliği yapılmadı."
                            self._set(task_id, status="completed", phase="completed", result=final, error=None)
                            return True
                        plan.insert(i + 1, {
                            "action": "software_install",
                            "candidate": result.get("candidate"),
                            "name": str(result.get("name") or ""),
                        })
                        no += 1
                        self._step(task_id, no, "software_install_approval", reason, "completed", "Kullanıcı kurulumu onayladı.")
                elif name == "software_install" and isinstance(result, dict) and result.get("ok"):
                    app_name = str(action.get("name") or "").strip()
                    cand = dict(action.get("candidate") or {})
                    # Visible installer UI first, then exact package verification.
                    plan.insert(i + 1, {"action": "software_install_ui", "name": app_name or str(cand.get("name") or "program")})
                    plan.insert(i + 2, {"action": "software_verify", "candidate": cand, "name": app_name})
                elif name == "software_verify" and isinstance(result, dict) and result.get("ok") and result.get("installed"):
                    app_name = str(action.get("name") or "").strip()
                    if app_name:
                        plan.insert(i + 1, {"action": "open_app", "name": app_name})
                completed.append({"action":action,"result":output[:4000]})
                if isinstance(result, dict) and result.get("mode") == "v22_read_only_window_report" and result.get("verified"):
                    names = [str(x).strip() for x in (result.get("window_names") or []) if str(x).strip()]
                    if not names:
                        names = [str((x or {}).get("title") or (x or {}).get("process") or "").strip() for x in (result.get("windows") or []) if isinstance(x, dict)]
                        names = [x for x in names if x]
                    if names:
                        read_only_answer = (
                            "FINAL RESULT\nAçık uygulamalar / pencereler:\n" +
                            "\n".join(f"- {name}" for name in names[:30]) +
                            "\n\nDoğrulama: ✅ Windows UI Automation ile doğrulandı."
                            "\nFare/klavye kullanımı: 0"
                        )[:6000]
                    else:
                        read_only_answer = str(result.get("answer") or "").strip()[:6000]
                # Visible actions get a post-action screenshot so the user can
                # inspect the exact state from Control Room as well as live.
                # Speed policy: native UIA/app/web actions already verify their own result.
                # Vision is reserved for actions that genuinely need visual confirmation.
                observe_policy = str(self.settings.get("performance.observe_policy", "important") or "important").lower()
                observe_names = {"ui_goal", "human_ui_goal", "open_settings", "safe_fix", "system_doctor", "software_prepare", "software_install", "software_install_ui", "software_verify", "visible_create_folder", "visible_vscode_write_file", "visible_notepad_write_file", "verify_text_file", "type_in_app", "verify_app_text"}
                if observe_policy == "all":
                    observe_names |= {"open_app","open_path","web_search","web_research","deep_research","click_visual","double_click_visual","type_text","hotkey"}
                if name in observe_names:
                    time.sleep(float(self.settings.get("features.desktop_operator.post_action_wait", 0.35)))
                    no += 1
                    try:
                        obs = self.desktop_operator.execute({"action":"observe","question":f"{name} işleminden sonraki masaüstünü kısa analiz et."}, project_dir)
                        self._step(task_id, no, f"operator_observe_after {i+1}/{len(plan)}", name, "completed", json.dumps(obs, ensure_ascii=False, default=str)[:12000])
                    except Exception as exc:
                        self._step(task_id, no, f"operator_observe_after {i+1}/{len(plan)}", name, "error", str(exc))
                try:
                    self.desktop_operator.mission2.save_state(project_dir, prompt=prompt, plan=plan, current=i+1, completed=completed, status="running")
                except Exception:
                    pass
                i += 1
                continue

            if graph:
                graph.mark_failure_id(node_id, output, {"type": "executor_error", "action": name})
            try:
                previous_failures = self.v20.failure.recall(name, str(action.get("goal") or action.get("_goal") or prompt), limit=4)
                self.v20.failure.remember(name, str(action.get("goal") or action.get("_goal") or prompt), output, alternative="bounded recovery/replan")
                if previous_failures:
                    no += 1
                    self._step(task_id, no, "v20_failure_memory", node_id, "completed", json.dumps(previous_failures, ensure_ascii=False)[:9000])
            except Exception:
                previous_failures = []
            try:
                self.desktop_operator.mission2.save_state(project_dir, prompt=prompt, plan=plan, current=i, completed=completed, status="recovering", last_error=output)
            except Exception:
                pass

            # V22.3 closed local-action recovery. An explicit local app/text
            # mission gets at most two retries of the SAME validated action.
            # It never turns into web research, generic UI planning, or a CODE
            # model request. This keeps focus on the requested Windows app.
            local_action = name in {"open_app", "type_in_app", "verify_app_text", "visible_notepad_write_file", "visible_create_folder", "verify_text_file"} and any(
                str(x.get("action") or "") in {"type_in_app", "verify_app_text", "visible_notepad_write_file", "verify_text_file"} for x in plan
            )
            if local_action:
                used = int(recovery_rounds.get(i, 0))
                if used < 2:
                    recovery_rounds[i] = used + 1
                    retry = dict(action)
                    retry["_id"] = f"{node_id}E{used+1}"
                    retry["_source"] = "v22_3_local_executor_retry"
                    plan = plan[:i] + [retry] + plan[i+1:]
                    no += 1
                    self._step(
                        task_id, no, f"operator_local_retry {used+1}/2", name, "completed",
                        "V22.3 local action aynı doğrulanmış hedefte yeniden deneniyor; web/SMART recovery kapalı."
                    )
                    continue
                raise RuntimeError("LOCAL_DETERMINISTIC_ACTION_FAILED: " + output)

            # V15 local-first fallback: if a requested application could not
            # be launched after Desktop/Start-menu resolution, search/download
            # a verified package instead of ending with "app not found".
            if name == "open_app":
                app_name = str(action.get("name") or "").strip()
                built_in_local = app_name in {"Not Defteri", "Hesap Makinesi", "Ayarlar", "Dosya Gezgini"}
                deterministic_local_task = any(str(x.get("action") or "") in {"type_in_app", "verify_app_text", "visible_notepad_write_file", "verify_text_file"} for x in plan)
                if built_in_local or deterministic_local_task:
                    raise RuntimeError("LOCAL_APP_OPEN_FAILED: " + output)
                if app_name and not any(x.get("action") == "software_prepare" and x.get("name") == app_name for x in plan[i+1:]):
                    plan = plan[:i] + [{"action": "software_prepare", "name": app_name}] + plan[i+1:]
                    no += 1
                    self._step(task_id, no, "operator_local_to_web_fallback", app_name, "completed", "Uygulama yerelde açılamadı; doğrulanmış yazılım arama/indirme akışına geçildi.")
                    continue

            # V18 per-milestone recovery. Recovery belongs to the failing
            # atomic goal, not to the entire mission. V17 accidentally retried
            # the original giant prompt and exhausted a single global counter.
            if name in {"human_ui_goal", "ui_goal"}:
                step_goal = str(action.get("goal") or prompt).strip()[:4000]
                if self.desktop_operator._is_read_only_goal(step_goal):
                    raise RuntimeError("READ_ONLY_OBSERVATION_FAILED: " + output)
                used = int(recovery_rounds.get(i, 0))
                if used < 2:
                    recovery_rounds[i] = used + 1
                    learned = ""
                    if self.desktop_operator._goal_allows_research(step_goal):
                        try:
                            active = self.desktop_operator._active_window_controls(limit=20)
                            title = str((active.get("window") or {}).get("title") or "")
                            learned = self.desktop_operator._research_ui_goal(step_goal, title)
                        except Exception:
                            learned = ""
                    plan = plan[:i] + [{"action": "human_ui_goal", "goal": step_goal, "knowledge": learned}] + plan[i+1:]
                    no += 1
                    self._step(
                        task_id, no, f"operator_milestone_recover {used+1}/2", step_goal[:900], "completed",
                        ("Aynı atomik hedef korunarak UIA -> Vision ile yeniden denenecek. " +
                         ("Açıkça istenen web araştırma notu: " + learned[:7000] if learned else "Yerel görevde web recovery kapalı."))
                    )
                    continue

            # Known app/web/file/system actions stay deterministic. They do not
            # fall into the large SMART planner after exhausting their bounded
            # visible/local fallbacks.
            if deterministic_operator:
                raise RuntimeError("DESKTOP_OPERATOR_FAILED_DETERMINISTIC: " + output)

            # Unknown UI goals may use at most two bounded SMART replans. The
            # replacement plan is still passed through the strict validator.
            if replan_rounds >= 2:
                raise RuntimeError("DESKTOP_OPERATOR_FAILED: " + output)
            replan_rounds += 1
            try:
                recovery_prompt = (
                    prompt + "\n\nÖNCEKİ ADIM BAŞARISIZ: " + output +
                    "\nTamamlananlar: " + json.dumps(completed[-5:], ensure_ascii=False)[:6000] +
                    "\nGeçmiş başarısız yöntemler: " + json.dumps(previous_failures[-4:], ensure_ascii=False)[:5000] +
                    "\nAynı hatalı adımı tekrarlamadan güvenli alternatif plan üret."
                )
                new_plan = self.desktop_operator._llm_plan(recovery_prompt)
                new_plan = self.desktop_operator.validate_plan(new_plan)
            except Exception:
                new_plan = []
            if not new_plan:
                raise RuntimeError("DESKTOP_OPERATOR_FAILED: " + output)
            plan = plan[:i] + new_plan

        # V18 OBJECTIVE LOCK: the plan ending is not proof that the user's
        # objective ended. Compound missions use richer mission evidence; simple
        # state/UI goals keep the cheaper V16 verifier.
        mission_mode = MissionEngine.needs_mission_controller(prompt)
        objective_verified = not (mission_mode or self.desktop_operator.requires_goal_verification(prompt))
        if mission_mode or self.desktop_operator.requires_goal_verification(prompt):
            verify_rounds = max(1, min(int(self.settings.get("features.human_operator.goal_verify_rounds", 3)), 4))
            verified = False
            last_verify = {}
            for vr in range(1, verify_rounds + 1):
                no += 1
                if mission_mode:
                    last_verify = self.desktop_operator.verify_mission_goal(prompt, project_dir, completed)
                    verify_name = f"operator_mission_verify {vr}/{verify_rounds}"
                else:
                    last_verify = self.desktop_operator.verify_goal(prompt, project_dir)
                    verify_name = f"operator_goal_verify {vr}/{verify_rounds}"
                self._step(task_id, no, verify_name, project_name, "completed", json.dumps(last_verify, ensure_ascii=False, default=str)[:16000])
                if last_verify.get("satisfied"):
                    verified = True
                    break

                next_goal = str(last_verify.get("next_goal") or "").strip()[:3000]
                if not next_goal:
                    break
                # Continue only the missing visible result. The original mission
                # is still used by the independent final verifier afterwards.
                no += 1
                try:
                    continuation = self.desktop_operator.execute({"action":"human_ui_goal","goal":next_goal}, project_dir)
                    cstatus = "completed" if continuation.get("ok", True) else "error"
                    self._step(task_id, no, f"operator_objective_continue {vr}/{verify_rounds}", next_goal[:900], cstatus, json.dumps(continuation, ensure_ascii=False, default=str)[:16000])
                    if cstatus == "completed":
                        completed.append({"action":{"action":"human_ui_goal","goal":next_goal}, "result":json.dumps(continuation, ensure_ascii=False, default=str)[:4000]})
                    else:
                        break
                except Exception as exc:
                    self._step(task_id, no, f"operator_objective_continue {vr}/{verify_rounds}", next_goal[:900], "error", f"{type(exc).__name__}: {exc}")
                    break

            if not verified:
                no += 1
                if mission_mode:
                    last_verify = self.desktop_operator.verify_mission_goal(prompt, project_dir, completed)
                    final_name = "operator_mission_verify_final"
                else:
                    last_verify = self.desktop_operator.verify_goal(prompt, project_dir)
                    final_name = "operator_goal_verify_final"
                self._step(task_id, no, final_name, project_name, "completed", json.dumps(last_verify, ensure_ascii=False, default=str)[:16000])
                verified = bool(last_verify.get("satisfied"))
            if not verified:
                raise RuntimeError("OBJECTIVE_NOT_VERIFIED: Turan tüm hedefin tamamlandığını kanıtlayamadı; sahte completed yapılmadı. " + str(last_verify.get("reason") or ""))
            objective_verified = True
            if graph:
                graph.finalize_verified({"type": "global_objective_verifier", "verified": True, "reason": str(last_verify.get("reason") or "")[:1200]})

        no += 1
        final_observation_ok = False
        try:
            final_obs = self.desktop_operator.execute({"action":"observe","question":"Görev sonundaki masaüstünü ve açık uygulamaları kısa analiz et."}, project_dir)
            final_observation_ok = bool(final_obs.get("ok", True)) if isinstance(final_obs, dict) else True
            self._step(task_id, no, "operator_final_observe", project_name, "completed" if final_observation_ok else "error", json.dumps(final_obs, ensure_ascii=False, default=str)[:12000])
            if bool(self.settings.get("features.v20.visual_memory", True)) and isinstance(final_obs, dict):
                self.v20.visual.remember(action="final_observe", goal=prompt, observation=final_obs, screenshot=str(final_obs.get("path") or ""))
        except Exception as exc:
            final_obs = {"ok": False, "error": str(exc)}
            self._step(task_id, no, "operator_final_observe", project_name, "error", str(exc))

        if graph and objective_verified:
            graph.finalize_verified({"type": "final_objective", "verified": True})
        v20_review = EvidenceReviewer.review(graph=graph, objective_verified=objective_verified, final_observation=final_observation_ok, completed_actions=len(completed), errors=[])
        no += 1
        self._step(task_id, no, "v20_evidence_reviewer", project_name, "completed" if v20_review.get("decision") == "approve" else "error", json.dumps(v20_review, ensure_ascii=False)[:12000])
        if bool(self.settings.get("features.v20.evidence_reviewer", True)) and v20_review.get("decision") != "approve":
            raise RuntimeError("V20_EVIDENCE_REVIEW_FAILED: " + "; ".join(v20_review.get("issues") or []))

        result = read_only_answer or f"FINAL RESULT\n- Turan Windows Intelligence görevi tamamlandı.\n- {len(completed)} doğrulanmış/güvenli eylem uygulandı.\n- Task Graph + bağımsız Evidence Reviewer: PASS.\n- Mission state, audit ve failure/visual memory kayıtları korundu."
        no += 1
        self._step(task_id, no, "operator_final_result", project_name, "completed", result)
        try:
            self.desktop_operator.mission2.save_state(project_dir, prompt=prompt, plan=plan, current=len(plan), completed=completed, status="completed")
        except Exception:
            pass
        self.memory.remember(project_name, "result", "Turan Windows Intelligence Operator sonucu", result, ["desktop","operator","mission2","v20","v21","v22","windows-intelligence","verified"], 90)
        self._set(task_id, status="completed", phase="completed", result=result, error=None)
        self.v20.guardian.finish(task_id)
        self.audit.write("desktop_operator_complete", task_id=task_id, actions=len(completed), result=result)
        return True

    @staticmethod
    def _mouse_control_requested(prompt: str) -> bool:
        p = (prompt or "").lower()
        subject = any(x in p for x in ("fare", "mouse", "imleç", "imlec", "cursor"))
        verb = any(x in p for x in (
            "hareket", "götür", "gotur", "getir", "taşı", "tasi", "oynat",
            "merkez", "orta", "sağa", "saga", "sola", "yukarı", "yukari",
            "aşağı", "asagi", "dolaş", "dolas", "çiz", "ciz", "tur at",
            "köşe", "kose", "zikzak", "çember", "cember", "daire"
        ))
        return subject and verb

    @staticmethod
    def _mouse_demo_target(prompt: str) -> tuple[float, float] | None:
        """V5 compatibility helper; V6 executes the complete path instead."""
        p = (prompt or "").lower()
        if not TaskEngine._mouse_control_requested(prompt):
            return None
        if any(x in p for x in ("sağ üst", "sag ust", "sağ-üst", "sag-ust")):
            return (0.82, 0.18)
        if any(x in p for x in ("sol üst", "sol ust", "sol-üst", "sol-ust")):
            return (0.18, 0.18)
        if any(x in p for x in ("sağ alt", "sag alt", "sağ-alt", "sag-alt")):
            return (0.82, 0.82)
        if any(x in p for x in ("sol alt", "sol-alt")):
            return (0.18, 0.82)
        if any(x in p for x in ("orta", "merkez", "center")):
            return (0.50, 0.50)
        return None

    def _mouse_path(self, prompt: str):
        state = self.desktop.state()
        return self.desktop_planner.plan(prompt, (state.width, state.height))

    def _run_desktop_path_task(self, task_id: int, prompt: str) -> bool:
        if not self._mouse_control_requested(prompt):
            return False
        if bool(self.settings.get("control_room.remote_enabled", False)) or bool(self.settings.get("features.remote.enabled", False)):
            raise RuntimeError("Desktop mouse kontrolü remote modda kapalıdır.")

        state = self.desktop.state()
        waypoints = self.desktop_planner.plan(prompt, (state.width, state.height))
        if not waypoints:
            return False

        project_name = f"desktop_mouse_{task_id}"
        project_dir = self.policy.path(project_name)
        project_dir.mkdir(parents=True, exist_ok=True)
        self._set(task_id, project=project_name, phase="desktop_control")
        no = 0

        before_img = project_dir / "before.png"
        try:
            self.vision.screenshot(before_img)
            before_analysis = self.vision.analyze(before_img, "Masaüstünü kısa ve genel biçimde tarif et. Kişi kimliği çıkarma.")
        except Exception as exc:
            before_analysis = {"ok": False, "error": str(exc)}
        no += 1
        self._step(
            task_id, no, "desktop_observe", str(before_img.relative_to(self.policy.workspace)), "completed",
            json.dumps({
                "cursor": state.__dict__,
                "vision": before_analysis,
                "route": [{"name": w.name, "nx": w.nx, "ny": w.ny, "source": w.source} for w in waypoints],
                "waypoints": len(waypoints),
            }, ensure_ascii=False, default=str)[:12000],
        )

        duration = float(self.settings.get("features.desktop_control.move_duration", 0.85))
        pause = float(self.settings.get("features.desktop_control.waypoint_pause", 0.30))
        observe_each = bool(self.settings.get("features.desktop_control.observe_each_waypoint", True))
        analyze_each = bool(self.settings.get("features.desktop_control.analyze_each_waypoint", True))
        rows = []

        def cancelled():
            return task_id in self._cancel or (self.home / "KILL_SWITCH").exists()

        def after_move(index, total, waypoint, row):
            nonlocal no
            rows.append(row)
            no += 1
            self._step(
                task_id, no, f"mouse_move_visible {index}/{total}",
                f"{waypoint.name} nx={waypoint.nx:.2f},ny={waypoint.ny:.2f}", "completed",
                json.dumps(row, ensure_ascii=False)[:12000],
            )
            if not observe_each:
                return
            img = project_dir / f"waypoint_{index:02d}.png"
            try:
                self.vision.screenshot(img)
                if analyze_each:
                    analysis = self.vision.analyze(
                        img,
                        f"Fare rota adımı {index}/{total} sonrasında masaüstünü çok kısa tarif et. Kişi kimliği çıkarma.",
                    )
                else:
                    analysis = {"ok": True, "captured": True}
            except Exception as exc:
                analysis = {"ok": False, "error": str(exc)}
            no += 1
            self._step(
                task_id, no, f"desktop_observe_after {index}/{total}",
                str(img.relative_to(self.policy.workspace)), "completed",
                json.dumps({"waypoint": waypoint.name, "vision": analysis}, ensure_ascii=False, default=str)[:12000],
            )

        self.desktop.move_path(
            waypoints, duration=duration, pause=pause, on_move=after_move, should_cancel=cancelled
        )

        final_img = project_dir / "final.png"
        try:
            self.vision.screenshot(final_img)
            final_analysis = self.vision.analyze(final_img, "Fare rotası tamamlandı. Masaüstünü çok kısa tarif et; kişi kimliği çıkarma.")
        except Exception as exc:
            final_analysis = {"ok": False, "error": str(exc)}
        no += 1
        self._step(
            task_id, no, "desktop_observe_final", str(final_img.relative_to(self.policy.workspace)), "completed",
            json.dumps({"vision": final_analysis}, ensure_ascii=False, default=str)[:12000],
        )

        final_state = self.desktop.state()
        result = (
            f"Masaüstü görüldü ve {len(waypoints)} adımlı görünür fare rotası tamamlandı. "
            f"Son konum: ({final_state.x}, {final_state.y}). Tıklama ve klavye girdisi yapılmadı."
        )
        self.memory.remember(project_name, "result", "Desktop mouse full route", result, ["vision", "mouse", "local", "waypoints"], 75)
        self._set(task_id, status="completed", phase="completed", result=result, error=None)
        self.audit.write("desktop_mouse_full_route", task_id=task_id, waypoints=len(waypoints), result=result)
        return True

    def _run_mouse_demo_task(self, task_id: int, prompt: str) -> bool:
        """Backward-compatible alias now backed by the V6 full path engine."""
        return self._run_desktop_path_task(task_id, prompt)

    @staticmethod
    def _internet_requested(prompt: str, plan: dict | None = None) -> bool:
        """Only explicit research/browsing intent enables Internet actions."""
        p = (prompt or "").lower()
        if (plan or {}).get("project_type") == "research":
            return True
        explicit = (
            "internetten", "internet üzerinden", "internet uzerinden",
            "webden araştır", "webden arastir", "web'den araştır", "web'den arastir",
            "internette araştır", "internette arastir",
            "güncel bilgi", "guncel bilgi", "güncel kaynak", "guncel kaynak",
            "kaynak bul", "kaynakları bul", "kaynaklari bul",
            "siteye gir", "web sitesine gir", "tarayıcıyla", "tarayiciyla",
            "browser ile", "browser kullan", "internetten bak",
            "http://", "https://",
        )
        return any(term in p for term in explicit)

    @staticmethod
    def _web_root_ready(project_dir: Path) -> bool:
        project_dir = Path(project_dir)
        for root in (project_dir, project_dir / "src", project_dir / "web", project_dir / "frontend", project_dir / "public", project_dir / "app"):
            if not root.exists():
                continue
            if (root / "index.html").exists() and ((root / "style.css").exists() or (root / "styles.css").exists()) and (root / "app.js").exists():
                return True
        # Common generated split-assets layout.
        return bool(
            (project_dir / "index.html").exists()
            and (list(project_dir.glob("src/css/*.css")) or list(project_dir.rglob("style.css")) or list(project_dir.rglob("styles.css")))
            and (list(project_dir.glob("src/js/app.js")) or list(project_dir.rglob("app.js")))
        )

    @staticmethod
    def _next_web_validator(validation_state: dict) -> str | None:
        order = ("validate_web", "validate_visual", "validate_functional", "validate_quality")
        for name in order:
            row = validation_state.get(name)
            if not isinstance(row, dict) or not row.get("pass"):
                return name
        return None

    def _guard_web_workflow(self, action: dict, prompt: str, plan: dict, project_dir: Path, validation_state: dict, task_id: int) -> tuple[dict, str | None]:
        """
        Deterministic guard for local web builds.

        If Internet wasn't explicitly requested, model drift into browser/research
        or fake run_python is replaced by the next required validator once the
        web files exist. This prevents browser_search -> browser_fetch 404 loops.
        """
        name = str((action or {}).get("action", "")).strip()
        internet_ok = self._internet_requested(prompt, plan)
        local_drift = {"browser_search", "browser_fetch", "research", "run_python"}

        # If a repair is active, never jump validators around it.
        repair_state = self.repair.state.get(str(task_id), {})
        repair_pending = bool(repair_state.get("pending"))

        if name in {"browser_search", "browser_fetch", "research"} and not internet_ok:
            if self._web_root_ready(project_dir) and not repair_pending:
                nxt = self._next_web_validator(validation_state)
                if nxt:
                    return {"action": nxt, "path": project_dir.name}, (
                        f"WORKFLOW_GUARD: {name} engellendi; kullanıcı internet araştırması istemedi. "
                        f"Yerel web akışı {nxt} ile devam ediyor."
                    )
            return {"action": "list_files", "path": project_dir.name}, (
                f"WORKFLOW_GUARD: {name} engellendi; kullanıcı internet araştırması istemedi."
            )

        if name == "run_python" and self._web_root_ready(project_dir):
            if not repair_pending:
                nxt = self._next_web_validator(validation_state)
                if nxt:
                    return {"action": nxt, "path": project_dir.name}, (
                        f"WORKFLOW_GUARD: web görevinde run_python kullanılmaz; {nxt} çalıştırılıyor."
                    )
            return {"action": "list_files", "path": project_dir.name}, (
                "WORKFLOW_GUARD: web görevinde run_python engellendi."
            )

        return action, None

    def _validator_call(self, name: str, project_dir: Path, prompt: str) -> dict:
        if name == "validate_web":
            return self.web.validate(project_dir, prompt)
        if name == "validate_visual":
            return self.visual.validate(project_dir, prompt)
        if name == "validate_functional":
            return self.functional.validate(project_dir, prompt)
        if name == "validate_quality":
            return self.quality.validate(project_dir, prompt)
        raise ValueError(f"Bilinmeyen validator: {name}")

    def _run_web_pipeline(self, task_id: int, prompt: str, project_dir: Path, validation_state: dict, step_no: int) -> tuple[int, bool, str | None]:
        """Deterministic validator + transactional repair pipeline.

        The Executor no longer drives repair steps. A failed validator is repaired
        in a temporary copy and committed only after that same validator passes.
        """
        self.repair.clear(task_id)
        for name in ("validate_web", "validate_visual", "validate_functional", "validate_quality"):
            if (
                name == "validate_quality"
                and hasattr(self.quality, "combine")
                and all(validation_state.get(k) for k in ("validate_web", "validate_visual", "validate_functional"))
            ):
                # Reuse the exact evidence collected in this pipeline pass. This
                # avoids launching Chromium two extra times just to compute the
                # weighted quality score, eliminating a recurrent Windows hang.
                result = self.quality.combine(
                    validation_state["validate_web"],
                    validation_state["validate_visual"],
                    validation_state["validate_functional"],
                )
            else:
                result = self._validator_call(name, project_dir, prompt)
            validation_state[name] = result
            step_no += 1
            self._step(
                task_id, step_no, name, project_dir.name,
                "completed" if result.get("pass") else "error",
                json.dumps(result, ensure_ascii=False, default=str)[:12000],
            )
            if result.get("pass"):
                continue

            if name == "validate_visual":
                repair = self.visual_repair.repair(
                    project_dir,
                    prompt,
                    result,
                    lambda temp_project, p: self.visual.validate(temp_project, p),
                    lambda temp_project, p: self.web.validate(temp_project, p),
                    lambda temp_project, p: self.functional.validate(temp_project, p),
                )
                repair_action = "visual_repair_transaction"
            else:
                repair = self.web_repair.repair(
                    project_dir,
                    prompt,
                    name,
                    result,
                    lambda temp_project, p: self._validator_call(name, temp_project, p),
                )
                repair_action = "repair_transaction"
            step_no += 1
            self._step(
                task_id, step_no, repair_action, "+".join(repair.get("targets") or []),
                "completed" if repair.get("success") else "error",
                json.dumps(repair, ensure_ascii=False, default=str)[:12000],
            )
            if not repair.get("success"):
                return step_no, False, str(repair.get("error") or f"{name} repair başarısız")

            result = repair.get("result") or self._validator_call(name, project_dir, prompt)
            validation_state[name] = result
            step_no += 1
            self._step(
                task_id, step_no, name, project_dir.name, "completed",
                "AFTER_TRANSACTIONAL_REPAIR\n" + json.dumps(result, ensure_ascii=False, default=str)[:11000],
            )

        return step_no, True, None

    def _complete_web_task(self, task_id: int, project_dir: Path, journal: ProjectJournal, validation_state: dict, review: dict) -> str:
        q = validation_state.get("validate_quality", {})
        result = f"Web projesi tamamlandı. Quality={q.get('score', 0)}/100, Reviewer=approve."
        files = [str(p.relative_to(project_dir)) for p in project_dir.rglob("*") if p.is_file() and ".turan" not in p.parts][:200]
        journal.report(result, q, review, files)
        self.memory.remember(project_dir.name, "result", "Görev sonucu", result, ["completed"], 80)
        self._set(task_id, status="completed", phase="completed", result=result, error=None)
        self.audit.write("task_complete", task_id=task_id, result=result[:2000])
        return result

    def _execute_action(self, task_id: int, action: dict, prompt: str, project_dir: Path, validation_state: dict) -> tuple[str,str]:
        name = str(action.get("action", "")).strip()
        gate = self.repair.before(task_id, action)
        if gate:
            return "blocked", gate

        if name == "make_directory":
            p = self.policy.path(action.get("path", "")); p.mkdir(parents=True, exist_ok=True); return "completed", f"Klasör hazır: {p.relative_to(self.policy.workspace)}"

        if name == "write_file":
            p = self.policy.path(action.get("path", "")); content = str(action.get("content", ""))
            if len(content) > 500_000: return "error", "Dosya içeriği çok büyük."
            sig = hashlib.sha256((str(p)+"\0"+content).encode("utf-8")).hexdigest()
            owned = self._owned.setdefault(task_id, set())
            if p.exists() and p not in owned and bool(self.settings.get("security.approval_for_overwrite", True)):
                if not self._approval(task_id, f"Mevcut dosya üzerine yazma onayı: {p}"):
                    return "blocked", "Kullanıcı overwrite onayı vermedi."
            # Per-task duplicate across successful writes.
            key = (task_id, sig)
            if not hasattr(self, "_success_sigs"): self._success_sigs = set()
            if key in self._success_sigs:
                return "blocked", self.repair.duplicate(task_id, action)
            p.parent.mkdir(parents=True, exist_ok=True); p.write_text(content, encoding="utf-8")
            owned.add(p); self._success_sigs.add(key); self.repair.success_write(task_id, str(p))
            return "completed", f"Yazıldı: {p.relative_to(self.policy.workspace)} sha256={hashlib.sha256(content.encode()).hexdigest()[:16]}"

        if name == "read_file":
            p = self.policy.path(action.get("path", ""));
            if not p.exists() or not p.is_file(): return "error", "Dosya bulunamadı."
            text = p.read_text(encoding="utf-8", errors="replace")
            return "completed", text[:80_000]

        if name == "list_files":
            p = self.policy.path(action.get("path", ""));
            if not p.exists() or not p.is_dir(): return "error", "Klasör bulunamadı."
            rows = [str(x.relative_to(self.policy.workspace)) + ("/" if x.is_dir() else "") for x in sorted(p.iterdir())[:300]]
            return "completed", "\n".join(rows)

        if name == "run_python":
            p = self.policy.path(action.get("path", ""));
            if p.suffix.lower() != ".py" or not p.exists(): return "error", "Python dosyası bulunamadı."
            self._validate_python(p)
            cp = subprocess.run([sys.executable,"-I",str(p)], cwd=str(p.parent), capture_output=True, text=True, timeout=15, shell=False)
            out = ((cp.stdout or "") + ("\n" + cp.stderr if cp.stderr else "")).strip()
            return ("completed" if cp.returncode == 0 else "error"), f"exit={cp.returncode}\n{out[:12000]}"

        if name.startswith("validate_"):
            target = self.policy.path(action.get("path") or str(project_dir.relative_to(self.policy.workspace)))
            if name == "validate_web": result = self.web.validate(target,prompt)
            elif name == "validate_visual": result = self.visual.validate(target,prompt)
            elif name == "validate_functional": result = self.functional.validate(target,prompt)
            else: result = self.quality.validate(target,prompt)
            validation_state[name] = result
            if result.get("pass"):
                return "completed", json.dumps(result, ensure_ascii=False, default=str)[:12000]
            msg = json.dumps(result, ensure_ascii=False, default=str)
            hint = self.repair.arm(task_id, name, msg)
            return "error", msg[:9000] + "\n" + hint

        if name == "memory_remember":
            mid = self.memory.remember(str(action.get("project") or project_dir.name), str(action.get("kind") or "note"), str(action.get("title") or "Not"), str(action.get("content") or ""), action.get("tags") or [], int(action.get("importance",50)))
            return "completed", f"MEMORY SAVED id={mid}"

        if name == "memory_recall":
            rows = self.memory.recall(str(action.get("query") or prompt), str(action.get("project") or project_dir.name), limit=8)
            return "completed", json.dumps(rows, ensure_ascii=False)[:12000]

        if name == "browser_search":
            if not self._internet_requested(prompt):
                return "blocked", "INTERNET_SCOPE_BLOCK: Kullanıcı bu görevde internet araştırması istemedi."
            rows = [r.__dict__ for r in self.browser.search(str(action.get("query") or prompt), limit=5)]
            validation_state["_browser_urls"] = [str(r.get("url") or "") for r in rows if r.get("url")]
            if not rows:
                validation_state["_browser_search_empty"] = True
                return "completed", "[]\nNO_RESULTS: Arama boş döndü. browser_fetch çağırma; başka yerel adıma veya validatora geç."
            validation_state["_browser_search_empty"] = False
            return "completed", json.dumps(rows, ensure_ascii=False)

        if name == "browser_fetch":
            if not self._internet_requested(prompt):
                return "blocked", "INTERNET_SCOPE_BLOCK: Kullanıcı bu görevde internet araştırması istemedi."
            url = str(action.get("url") or "").strip()
            if validation_state.get("_browser_search_empty") and "http://" not in prompt.lower() and "https://" not in prompt.lower():
                return "blocked", "NO_RESULT_FETCH_BLOCK: Son browser_search boştu; browser_fetch çağrılamaz."
            known = set(validation_state.get("_browser_urls") or [])
            if known and url not in known and url not in prompt:
                return "blocked", "FETCH_URL_BLOCK: URL son arama sonucundan veya kullanıcı görevinden gelmiyor."
            row = self.browser.fetch(url)
            return "completed", json.dumps(row, ensure_ascii=False)[:12000]

        if name == "research":
            if not self._internet_requested(prompt):
                return "blocked", "INTERNET_SCOPE_BLOCK: Kullanıcı bu görevde internet araştırması istemedi."
            row = self.researcher.research(str(action.get("query") or prompt), limit=4)
            return "completed", json.dumps(row, ensure_ascii=False)[:12000]

        if name in {"vision_screenshot","vision_camera"}:
            # Image output lives in workspace but Policy.SAFE_EXTENSIONS is text/code focused, so image path is checked by containment directly.
            raw = (self.policy.workspace / str(action.get("path") or f"{project_dir.name}/capture.png")).resolve()
            raw.relative_to(self.policy.workspace)
            question = str(action.get("question") or prompt)
            img = self.vision.screenshot(raw) if name == "vision_screenshot" else self.vision.camera_frame(raw)
            result = self.vision.analyze(img,question); return "completed", json.dumps(result, ensure_ascii=False)

        if name == "desktop_observe":
            raw = (self.policy.workspace / str(action.get("path") or f"{project_dir.name}/desktop.png")).resolve()
            raw.relative_to(self.policy.workspace)
            img = self.vision.screenshot(raw)
            result = self.vision.analyze(img, str(action.get("question") or prompt))
            state = self.desktop.state()
            return "completed", json.dumps({"vision": result, "cursor": state.__dict__}, ensure_ascii=False, default=str)

        if name in {"mouse_move_abs", "mouse_move_rel", "mouse_demo_center"}:
            if not self._mouse_control_requested(prompt):
                return "blocked", "MOUSE_SCOPE_BLOCK: Kullanıcı açıkça fare/mouse/imleç hareketi istemedi."
            if bool(self.settings.get("control_room.remote_enabled", False)) or bool(self.settings.get("features.remote.enabled", False)):
                return "blocked", "MOUSE_REMOTE_BLOCK: Desktop mouse kontrolü yalnızca local modda çalışır."
            if name == "mouse_move_abs":
                row = self.desktop.move_to(int(action.get("x", 0)), int(action.get("y", 0)), float(action.get("duration", 0.8)))
            elif name == "mouse_move_rel":
                row = self.desktop.move_relative(int(action.get("dx", 0)), int(action.get("dy", 0)), float(action.get("duration", 0.6)))
            else:
                row = self.desktop.demo_center(float(action.get("duration", 0.9)))
            return "completed", json.dumps(row, ensure_ascii=False)

        if name == "voice_speak":
            self.voice.speak(str(action.get("text") or "")); return "completed", "Seslendirildi."
        if name == "voice_listen":
            return "completed", self.voice.listen_once(timeout=12.0)

        if name == "system_start_app":
            # V15.2 compatibility bridge: app launching belongs to the visible
            # Human/Desktop Operator. SystemAgent is intentionally disabled in
            # this profile, so never dead-end an app request there.
            app_name = str(action.get("alias") or action.get("name") or "").strip()
            if bool(self.settings.get("features.desktop_operator.enabled", True)) and app_name:
                result = self.desktop_operator.execute({"action": "open_app", "name": app_name}, project_dir)
                return ("completed" if result.get("ok", True) else "error"), json.dumps(result, ensure_ascii=False, default=str)[:12000]
            return "blocked", "Uygulama başlatma için Desktop Operator kapalı veya uygulama adı boş."

        if name == "package_install":
            if not self._approval(task_id, "Allowlisted package kurulum onayı: "+str(action.get("alias", ""))): return "blocked", "Paket kurulumu onaylanmadı."
            return "completed", self.packages.install(str(action.get("alias") or ""))

        if name == "vm_list":
            return "completed", self.vm.list_vms()
        if name in {"vm_start","vm_power","vm_snapshot","vm_restore"}:
            if bool(self.settings.get("security.approval_for_system", True)) and not self._approval(task_id, "VirtualBox işlemi onayı: "+name+" "+str(action.get("name", ""))): return "blocked", "VM işlemi onaylanmadı."
            vmname=str(action.get("name") or "")
            if name=="vm_start": out=self.vm.start(vmname)
            elif name=="vm_power": out=self.vm.acpi_power(vmname)
            elif name=="vm_snapshot": out=self.vm.snapshot(vmname,str(action.get("label") or "turan_snapshot"))
            else: out=self.vm.restore(vmname,str(action.get("label") or "turan_snapshot"))
            return "completed", out

        if name == "game_start":
            return "completed", json.dumps(self.game.start_session(str(action.get("process") or ""), online=bool(action.get("online",False))), ensure_ascii=False)
        if name == "game_press":
            self.game.press(str(action.get("key") or ""), float(action.get("duration",0.05))); return "completed", "Game key gönderildi."
        if name == "game_mouse":
            self.game.move_mouse(int(action.get("dx",0)), int(action.get("dy",0)), float(action.get("duration",0.1))); return "completed", "Game mouse hareketi gönderildi."
        if name == "game_click":
            self.game.click(str(action.get("button") or "left")); return "completed", "Game click gönderildi."
        if name == "game_autopilot":
            row = self.game_pilot.run(str(action.get("goal") or prompt), str(action.get("process") or ""), online=bool(action.get("online",False)), ticks=int(action.get("ticks",10))); return "completed", json.dumps(row, ensure_ascii=False)[:12000]

        if name == "snapshot":
            p = self.backup.snapshot(slug(str(action.get("label") or "task"))); return "completed", f"Snapshot: {p}"

        if name == "respond":
            return "respond", str(action.get("message") or "Görev tamamlandı.")

        return "error", f"Bilinmeyen action: {name}"

    def _run(self, task_id: int, prompt: str):
        self._set(task_id,status="running",phase="planner",error=None)
        self.audit.write("task_start",task_id=task_id,prompt=prompt[:2000])
        step_no = 0
        try:
            if self._run_self_improvement_task(task_id, prompt):
                return
            if self.desktop_operator.should_handle(prompt):
                if self._run_desktop_operator_task(task_id, prompt):
                    return
            if self._mouse_control_requested(prompt):
                if self._run_desktop_path_task(task_id, prompt):
                    return
            plan = self.multi.plan(prompt)
            project_name = slug(str(plan.get("project") or "turan_project"))
            project_dir = self.policy.path(project_name)
            project_dir.mkdir(parents=True, exist_ok=True)
            self._owned[task_id] = set()
            journal = ProjectJournal(project_dir); journal.start(prompt,plan)
            self._set(task_id,project=project_name,phase="executor",plan_json=json.dumps(plan,ensure_ascii=False))
            step_no += 1; self._step(task_id,step_no,"planner",project_name,"completed",json.dumps(plan,ensure_ascii=False)[:12000])
            for mem in plan.get("memory_candidates",[])[:6]:
                if isinstance(mem,dict) and mem.get("content"):
                    self.memory.remember(project_name,str(mem.get("kind","decision")),str(mem.get("title","Planner kararı")),str(mem.get("content")),mem.get("tags") or [],int(mem.get("importance",65)))
            journal.phase("build","running")

            web_task = self._is_web(prompt,plan)
            internet_requested = self._internet_requested(prompt, plan)
            validation_state = {"_internet_requested": internet_requested}
            scope_note = (
                "INTERNET_SCOPE: AÇIK. Kullanıcı açıkça internet araştırması istedi."
                if internet_requested else
                "INTERNET_SCOPE: KAPALI. browser_search/browser_fetch/research kullanma; yerel görev akışında kal."
            )
            messages = [{"role":"system","content":EXECUTOR_SYSTEM},{"role":"user","content":f"KULLANICI GÖREVİ: {prompt}\nPLANNER: {json.dumps(plan,ensure_ascii=False)}\nPROJE KLASÖRÜ: {project_name}\n{scope_note}"}]
            last_quality_pass = False
            reviewer_approved = False
            reviewer_rounds = 0
            max_steps = int(self.settings.get("quality.max_steps",80))
            max_review = int(self.settings.get("quality.max_reviewer_rounds",3))

            for _ in range(max_steps):
                if task_id in self._cancel: raise RuntimeError("Görev kullanıcı tarafından durduruldu.")
                if (self.home / "KILL_SWITCH").exists(): raise RuntimeError("Turan kill-switch aktif.")
                route = "code" if web_task or plan.get("project_type") in {"python","web"} else self.router.classify(prompt)
                text = self.llm.chat(route,messages,json_mode=True)
                try:
                    action = self.llm.parse_json(text)
                except Exception as exc:
                    messages.append({"role":"user","content":"OBSERVATION: Geçerli tek JSON action üret. Hata: "+str(exc)})
                    continue
                original_action = dict(action)
                guard_note = None
                if web_task:
                    action, guard_note = self._guard_web_workflow(
                        action, prompt, plan, project_dir, validation_state, task_id
                    )
                name = str(action.get("action", ""))
                detail = str(action.get("path") or action.get("query") or action.get("url") or action.get("message") or "")[:900]
                step_no += 1
                try:
                    status, output = self._execute_action(task_id,action,prompt,project_dir,validation_state)
                    if guard_note:
                        output = guard_note + "\n" + output
                except Exception as exc:
                    status, output = "error", f"{type(exc).__name__}: {exc}"
                self._step(task_id,step_no,name,detail,status,output)
                messages.append({"role":"assistant","content":json.dumps(action,ensure_ascii=False)})
                messages.append({"role":"user","content":"OBSERVATION: "+output[:12000]})

                # Once the three core web files exist, leave repair/validation
                # control to the deterministic transactional pipeline. This is
                # the hard stop for duplicate write/repair hamster wheels.
                if web_task and status == "completed" and name == "write_file" and self._web_root_ready(project_dir) and not validation_state.get("_auto_pipeline_done"):
                    validation_state["_auto_pipeline_done"] = True
                    journal.phase("build", "running", "Builder Requirement Contract preflight")
                    build_report = self.builder.preflight(project_dir, prompt)
                    validation_state["builder_preflight"] = build_report
                    step_no += 1
                    self._step(
                        task_id, step_no, "builder_preflight", project_name,
                        "completed" if build_report.get("success") else "error",
                        json.dumps(build_report, ensure_ascii=False, default=str)[:16000],
                    )
                    if not build_report.get("success"):
                        raise RuntimeError("BUILDER_CONTRACT_FAILED: " + str(build_report.get("error") or build_report))
                    journal.phase("build", "completed", f"Builder preflight: {build_report.get('mode')}")
                    journal.phase("verify", "running", "Deterministic web pipeline")
                    step_no, pipeline_ok, pipeline_error = self._run_web_pipeline(task_id, prompt, project_dir, validation_state, step_no)
                    if not pipeline_ok:
                        raise RuntimeError("WEB_PIPELINE_REPAIR_FAILED: " + str(pipeline_error or "Bilinmeyen hata"))

                    q = validation_state.get("validate_quality", {})
                    journal.phase("verify", "completed", f"Quality {q.get('score')}")
                    for review_round in range(max_review):
                        summary = self._project_summary(project_dir)
                        review = self.multi.review(prompt, plan, q, summary)
                        reviewer_rounds += 1
                        self._set(task_id, phase="reviewing", review_json=json.dumps(review, ensure_ascii=False))
                        step_no += 1
                        self._step(task_id, step_no, "reviewer", project_name, "completed", json.dumps(review, ensure_ascii=False))
                        if review.get("decision") == "approve" and int(review.get("score", 0)) >= int(self.settings.get("quality.reviewer_threshold", 85)):
                            reviewer_approved = True
                            journal.phase("refine", "completed", "Reviewer approve")
                            self._complete_web_task(task_id, project_dir, journal, validation_state, review)
                            return

                        reviewer_approved = False
                        reviewer_issues = [str(x) for x in (review.get("issues") or []) if str(x).strip()]
                        if not reviewer_issues and review.get("summary"):
                            reviewer_issues = [str(review.get("summary"))]
                        synthetic = {"pass": False, "score": int(review.get("score", 0)), "issues": reviewer_issues or ["Reviewer kalite iyileştirmesi istedi"]}
                        repair = self.web_repair.repair(
                            project_dir, prompt, "reviewer", synthetic,
                            lambda temp_project, p: self.quality.validate(temp_project, p),
                        )
                        step_no += 1
                        self._step(task_id, step_no, "reviewer_repair_transaction", "+".join(repair.get("targets") or []), "completed" if repair.get("success") else "error", json.dumps(repair, ensure_ascii=False, default=str)[:12000])
                        if not repair.get("success"):
                            raise RuntimeError("REVIEWER_REPAIR_FAILED: " + str(repair.get("error") or reviewer_issues))
                        step_no, pipeline_ok, pipeline_error = self._run_web_pipeline(task_id, prompt, project_dir, validation_state, step_no)
                        if not pipeline_ok:
                            raise RuntimeError("REVIEWER_REVALIDATION_FAILED: " + str(pipeline_error))
                        q = validation_state.get("validate_quality", {})

                    raise RuntimeError("Reviewer maksimum revizyon turuna ulaştı.")

                if name == "validate_quality" and status == "completed":
                    q = validation_state.get("validate_quality",{})
                    last_quality_pass = bool(q.get("pass"))
                    if last_quality_pass:
                        journal.phase("verify","completed",f"Quality {q.get('score')}")
                        summary = self._project_summary(project_dir)
                        review = self.multi.review(prompt,plan,q,summary)
                        reviewer_rounds += 1
                        self._set(task_id,phase="reviewing",review_json=json.dumps(review,ensure_ascii=False))
                        step_no += 1; self._step(task_id,step_no,"reviewer",project_name,"completed",json.dumps(review,ensure_ascii=False))
                        if review.get("decision") == "approve" and int(review.get("score",0)) >= int(self.settings.get("quality.reviewer_threshold",85)):
                            reviewer_approved = True
                            journal.phase("refine","completed","Reviewer approve")
                            messages.append({"role":"user","content":"OBSERVATION: REVIEWER APPROVE. Artık respond ile tamamlayabilirsin."})
                        else:
                            reviewer_approved = False
                            issues = "; ".join(map(str,review.get("issues",[]))) or review.get("summary","")
                            hint = self.repair.arm(task_id,"validate_quality","Reviewer revise: "+issues)
                            journal.phase("refine","running","Reviewer revise")
                            messages.append({"role":"user","content":"OBSERVATION: REVIEWER REVISE: "+issues+"\n"+hint})
                            if reviewer_rounds >= max_review:
                                raise RuntimeError("Reviewer maksimum revizyon turuna ulaştı.")

                if status == "respond":
                    if web_task and not (last_quality_pass and reviewer_approved):
                        messages.append({"role":"user","content":"OBSERVATION: Web görevi Quality Gate + Reviewer approve olmadan tamamlanamaz. Validator zincirine devam et."})
                        continue
                    result = output
                    files = [str(p.relative_to(project_dir)) for p in project_dir.rglob("*") if p.is_file() and ".turan" not in p.parts][:200]
                    final_validation = validation_state.get("validate_quality",validation_state)
                    review = json.loads((self.db.one("SELECT review_json FROM tasks WHERE id=?",(task_id,)) or {}).get("review_json") or "{}")
                    journal.report(result,final_validation,review,files)
                    self.memory.remember(project_name,"result","Görev sonucu",result,["completed"],80)
                    self._set(task_id,status="completed",phase="completed",result=result,error=None)
                    self.audit.write("task_complete",task_id=task_id,result=result[:2000])
                    return

            raise RuntimeError(f"MAX_STEPS ({max_steps}) aşıldı.")
        except Exception as exc:
            status = "cancelled" if task_id in self._cancel else "error"
            self._set(task_id,status=status,phase="stopped",error=str(exc))
            self.audit.write("task_error",task_id=task_id,error=str(exc))

    @staticmethod
    def _project_summary(project_dir: Path) -> str:
        rows=[]
        for p in sorted(project_dir.rglob("*")):
            if p.is_file() and ".turan" not in p.parts:
                try:
                    rel=p.relative_to(project_dir); text=p.read_text(encoding="utf-8",errors="replace")
                    rows.append(f"FILE {rel} ({len(text)} chars)\n{text[:2500]}")
                except Exception: pass
        return "\n\n".join(rows)[:15000]
