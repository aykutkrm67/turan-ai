from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _atomic_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, path)


def _norm(text: str) -> str:
    text = (text or "").lower().replace("ı", "i")
    text = re.sub(r"\b\d+\b", "#", text)
    return re.sub(r"\s+", " ", text).strip()


@dataclass
class GoalNode:
    id: str
    action: str
    goal: str
    success: str
    depends_on: list[str] = field(default_factory=list)
    status: str = "pending"
    attempts: int = 0
    evidence: list[dict] = field(default_factory=list)
    last_error: str = ""


class TaskGraph:
    """Persistent sequential/typed task graph for visible missions."""

    def __init__(self, path: Path, prompt: str, plan: list[dict]):
        self.path = Path(path)
        self.prompt = prompt
        self.nodes: list[GoalNode] = []
        previous = ""
        for idx, action in enumerate(plan, 1):
            node_id = str(action.get("_id") or f"M{idx:02d}")
            node = GoalNode(
                id=node_id,
                action=str(action.get("action") or "operator"),
                goal=str(action.get("_goal") or action.get("goal") or action.get("name") or action.get("query") or prompt)[:2400],
                success=str(action.get("_success") or "Kilometre taşı kanıtla tamamlandı.")[:1800],
                depends_on=[previous] if previous else [],
            )
            self.nodes.append(node)
            previous = node_id
        self.save()

    def node_for_index(self, index: int) -> GoalNode | None:
        return self.nodes[index] if 0 <= index < len(self.nodes) else None

    def node_for_id(self, node_id: str) -> GoalNode | None:
        wanted = str(node_id or "")
        return next((n for n in self.nodes if n.id == wanted), None)

    def ensure_action(self, action: dict, depends_on: str | None = None) -> GoalNode:
        node_id = str(action.get("_id") or f"D{len(self.nodes)+1:02d}")
        existing = self.node_for_id(node_id)
        if existing:
            return existing
        return self.append_recovery(action, depends_on=depends_on)

    def mark_running_id(self, node_id: str) -> None:
        n = self.node_for_id(node_id)
        if n:
            n.status = "running"; n.attempts += 1; self.save()

    def mark_success_id(self, node_id: str, evidence: dict | None = None) -> None:
        n = self.node_for_id(node_id)
        if n:
            n.status = "completed"; n.last_error = ""
            if evidence: n.evidence.append(dict(evidence))
            self.save()

    def mark_failure_id(self, node_id: str, error: str, evidence: dict | None = None) -> None:
        n = self.node_for_id(node_id)
        if n:
            n.status = "failed"; n.last_error = str(error or "")[:5000]
            if evidence: n.evidence.append(dict(evidence))
            self.save()

    def mark_running(self, index: int) -> None:
        n = self.node_for_index(index)
        if n:
            n.status = "running"
            n.attempts += 1
            self.save()

    def mark_success(self, index: int, evidence: dict | None = None) -> None:
        n = self.node_for_index(index)
        if n:
            n.status = "completed"
            n.last_error = ""
            if evidence:
                n.evidence.append(dict(evidence))
            self.save()

    def mark_failure(self, index: int, error: str, evidence: dict | None = None) -> None:
        n = self.node_for_index(index)
        if n:
            n.status = "failed"
            n.last_error = str(error or "")[:5000]
            if evidence:
                n.evidence.append(dict(evidence))
            self.save()

    def append_recovery(self, action: dict, depends_on: str | None = None) -> GoalNode:
        node_id = str(action.get("_id") or f"R{len(self.nodes)+1:02d}")
        node = GoalNode(
            id=node_id,
            action=str(action.get("action") or "human_ui_goal"),
            goal=str(action.get("_goal") or action.get("goal") or "Recovery")[:2400],
            success=str(action.get("_success") or "Recovery hedefi kanıtlandı.")[:1800],
            depends_on=[depends_on] if depends_on else [],
        )
        self.nodes.append(node)
        self.save()
        return node

    def finalize_verified(self, evidence: dict | None = None) -> None:
        for n in self.nodes:
            if n.status != "completed":
                n.status = "completed"
                n.last_error = ""
                n.evidence.append(dict(evidence or {"type": "global_objective_verifier", "verified": True}))
        self.save()

    def summary(self) -> dict:
        counts: dict[str, int] = {}
        for n in self.nodes:
            counts[n.status] = counts.get(n.status, 0) + 1
        return {
            "prompt": self.prompt,
            "counts": counts,
            "all_completed": bool(self.nodes) and all(n.status == "completed" for n in self.nodes if not n.id.startswith("R")),
            "nodes": [asdict(n) for n in self.nodes],
        }

    def save(self) -> None:
        _atomic_json(self.path, {"version": "V20", "updated_at": _now(), **self.summary()})


class FailureMemory:
    """Learns failed action/error signatures so recovery avoids blind repeats."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    @staticmethod
    def signature(action: str, goal: str, error: str) -> str:
        base = "|".join((_norm(action), _norm(goal)[:500], _norm(error)[:700]))
        return hashlib.sha256(base.encode("utf-8", errors="replace")).hexdigest()[:20]

    def _rows(self) -> list[dict]:
        if not self.path.exists():
            return []
        try:
            return [json.loads(x) for x in self.path.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
        except Exception:
            return []

    def remember(self, action: str, goal: str, error: str, alternative: str = "") -> dict:
        row = {
            "ts": _now(), "signature": self.signature(action, goal, error),
            "action": str(action)[:120], "goal": str(goal)[:1800], "error": str(error)[:3000],
            "alternative": str(alternative)[:3000],
        }
        with self._lock:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return row

    def recall(self, action: str, goal: str, limit: int = 5) -> list[dict]:
        a, g = _norm(action), set(_norm(goal).split())
        scored = []
        for row in self._rows()[-500:]:
            ra = _norm(str(row.get("action") or ""))
            rg = set(_norm(str(row.get("goal") or "")).split())
            score = (20 if ra == a else 0) + len(g & rg)
            if score:
                scored.append((score, row))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [r for _, r in scored[: max(1, min(int(limit), 10))]]

    def stats(self) -> dict:
        rows = self._rows()
        return {"total": len(rows), "recent": rows[-8:][::-1]}


class VisualMemory:
    """Stores non-sensitive UI state metadata and screenshot references."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def remember(self, *, action: str, goal: str, observation: dict | None = None, screenshot: str = "") -> None:
        obs = dict(observation or {})
        safe = {
            "ts": _now(), "action": str(action)[:120], "goal": str(goal)[:1600],
            "window": str(((obs.get("window") or {}) if isinstance(obs.get("window"), dict) else {}).get("title") or obs.get("title") or "")[:300],
            "summary": str(obs.get("summary") or obs.get("analysis") or obs.get("text") or "")[:2400],
            "screenshot": str(screenshot or obs.get("path") or "")[:1000],
        }
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(safe, ensure_ascii=False) + "\n")

    def recall(self, query: str, limit: int = 6) -> list[dict]:
        if not self.path.exists():
            return []
        q = set(_norm(query).split())
        rows = []
        for line in self.path.read_text(encoding="utf-8", errors="replace").splitlines()[-600:]:
            try: row = json.loads(line)
            except Exception: continue
            text = set(_norm(" ".join(map(str, row.values()))).split())
            score = len(q & text)
            if score or not q: rows.append((score, row))
        rows.sort(key=lambda x: x[0], reverse=True)
        return [r for _, r in rows[: max(1, min(int(limit), 12))]]

    def stats(self) -> dict:
        if not self.path.exists(): return {"total": 0}
        return {"total": sum(1 for x in self.path.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip())}


class SkillRegistry:
    """Declarative skill learning. Never writes executable code or shell commands."""

    def __init__(self, path: Path, promote_after: int = 3):
        self.path = Path(path)
        self.promote_after = max(2, min(int(promote_after), 8))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            _atomic_json(self.path, {"version": "V20", "skills": {}, "observations": {}})

    def _load(self) -> dict:
        try: return json.loads(self.path.read_text(encoding="utf-8"))
        except Exception: return {"version": "V20", "skills": {}, "observations": {}}

    @staticmethod
    def key(action: dict) -> str:
        kind = str(action.get("action") or "operator")
        target = str(action.get("name") or action.get("page") or action.get("root") or "")
        return re.sub(r"[^a-z0-9_.-]+", "_", _norm(kind + "_" + target))[:100] or "generic"

    def record_success(self, action: dict, success: str, evidence: dict | None = None) -> dict | None:
        data = self._load(); key = self.key(action)
        obs = data.setdefault("observations", {}).setdefault(key, {"count": 0, "action": str(action.get("action") or ""), "target": str(action.get("name") or action.get("page") or "")})
        obs["count"] = int(obs.get("count", 0)) + 1; obs["last_success"] = str(success)[:1400]; obs["updated_at"] = _now()
        skill = None
        if obs["count"] >= self.promote_after:
            skill = {
                "name": key, "kind": "declarative_ui_skill", "action": obs.get("action"), "target": obs.get("target"),
                "success_criterion": str(success)[:1400], "confidence": min(0.98, 0.65 + obs["count"] * 0.05),
                "uses": int((data.get("skills", {}).get(key) or {}).get("uses", 0)), "learned_at": _now(),
                "safe": True, "executable_code": False,
            }
            data.setdefault("skills", {})[key] = skill
        _atomic_json(self.path, data)
        return skill

    def suggest(self, action: dict) -> dict | None:
        data = self._load(); key = self.key(action); skill = (data.get("skills") or {}).get(key)
        if skill:
            skill = dict(skill); skill["uses"] = int(skill.get("uses", 0)) + 1
            data["skills"][key] = skill; _atomic_json(self.path, data)
            return skill
        return None

    def stats(self) -> dict:
        data = self._load()
        return {"skills": len(data.get("skills") or {}), "observations": len(data.get("observations") or {}), "items": list((data.get("skills") or {}).values())[:20]}


class SourceMemory:
    def __init__(self, path: Path):
        self.path = Path(path); self.path.parent.mkdir(parents=True, exist_ok=True)

    def remember_many(self, query: str, sources: list[dict]) -> int:
        count = 0
        with self.path.open("a", encoding="utf-8") as f:
            for row in sources[:20]:
                url = str(row.get("url") or "").strip()
                if not url: continue
                out = {"ts": _now(), "query": str(query)[:1200], "title": str(row.get("title") or "")[:300], "url": url[:2000], "ok": bool(row.get("ok", True))}
                f.write(json.dumps(out, ensure_ascii=False) + "\n"); count += 1
        return count

    def stats(self) -> dict:
        if not self.path.exists(): return {"total": 0}
        rows = [x for x in self.path.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
        return {"total": len(rows)}


class ResourceGuard:
    def __init__(self, cpu_soft: float = 92.0, ram_soft: float = 92.0):
        self.cpu_soft = float(cpu_soft); self.ram_soft = float(ram_soft)

    def snapshot(self) -> dict:
        row = {"ts": _now(), "cpu": None, "ram": None, "disk_free_gb": None, "throttle": False}
        try:
            import psutil
            row["cpu"] = float(psutil.cpu_percent(interval=0.03))
            row["ram"] = float(psutil.virtual_memory().percent)
            row["disk_free_gb"] = round(psutil.disk_usage(str(Path.home())).free / 1024**3, 2)
            row["throttle"] = row["cpu"] >= self.cpu_soft or row["ram"] >= self.ram_soft
        except Exception:
            pass
        return row


class GuardianWatchdog:
    """Daemon heartbeat guardian. Detects stalls but never bypasses user safety controls."""

    def __init__(self, state_path: Path, audit=None, stale_seconds: int = 120):
        self.state_path = Path(state_path); self.audit = audit; self.stale_seconds = max(30, int(stale_seconds))
        self._beats: dict[int, float] = {}; self._labels: dict[int, str] = {}; self._lock = threading.RLock(); self._started = False; self._stop = threading.Event()

    def start(self) -> None:
        with self._lock:
            if self._started: return
            self._stop.clear(); self._started = True
        threading.Thread(target=self._loop, name="TuranGuardianV20", daemon=True).start()

    def heartbeat(self, task_id: int, label: str = "") -> None:
        self.start()
        with self._lock:
            self._beats[int(task_id)] = time.time(); self._labels[int(task_id)] = str(label)[:300]
        self._persist()

    def finish(self, task_id: int) -> None:
        with self._lock:
            self._beats.pop(int(task_id), None); self._labels.pop(int(task_id), None)
            empty = not self._beats
        self._persist()
        if empty:
            self._stop.set()

    def status(self) -> dict:
        now = time.time(); rows = []
        with self._lock:
            for tid, ts in sorted(self._beats.items()):
                age = round(now - ts, 1)
                rows.append({"task_id": tid, "age_seconds": age, "stale": age > self.stale_seconds, "label": self._labels.get(tid, "")})
        return {"active": len(rows), "stale": sum(1 for r in rows if r["stale"]), "tasks": rows}

    def _persist(self) -> None:
        try: _atomic_json(self.state_path, {"version": "V20", "updated_at": _now(), **self.status()})
        except Exception: pass

    def _loop(self) -> None:
        warned: set[int] = set()
        while not self._stop.wait(2.0):
            st = self.status()
            for row in st["tasks"]:
                tid = int(row["task_id"])
                if row["stale"] and tid not in warned:
                    warned.add(tid)
                    if self.audit:
                        try: self.audit.write("guardian_stale", task_id=tid, age_seconds=row["age_seconds"], label=row["label"])
                        except Exception: pass
                if not row["stale"]: warned.discard(tid)
            self._persist()
        with self._lock:
            self._started = False


class EvidenceReviewer:
    """Independent deterministic final gate: executor cannot approve itself."""

    @staticmethod
    def review(*, graph: TaskGraph | None, objective_verified: bool, final_observation: bool, completed_actions: int, errors: list[str] | None = None) -> dict:
        issues = [str(x) for x in (errors or []) if str(x).strip()]
        graph_ok = True if graph is None else bool(graph.summary().get("all_completed"))
        if not graph_ok: issues.append("Task Graph üzerinde tamamlanmamış zorunlu kilometre taşı var.")
        if not objective_verified: issues.append("Nihai kullanıcı hedefi bağımsız doğrulayıcı tarafından kanıtlanmadı.")
        if not final_observation: issues.append("Görev sonu gözlemi alınamadı.")
        if completed_actions <= 0: issues.append("Kanıtlanmış başarılı eylem yok.")
        approved = not issues
        return {"decision": "approve" if approved else "revise", "score": 100 if approved else max(0, 70 - 10 * len(issues)), "issues": issues, "completed_actions": int(completed_actions), "graph_ok": graph_ok, "objective_verified": bool(objective_verified), "final_observation": bool(final_observation)}


class VersionManager:
    """Git-aware change sessions with snapshot fallback."""

    def __init__(self, home: Path):
        self.home = Path(home).resolve()

    def status(self) -> dict:
        git = shutil.which("git")
        repo = (self.home / ".git").exists()
        branch = ""
        if git and repo:
            try:
                cp = subprocess.run([git, "branch", "--show-current"], cwd=str(self.home), capture_output=True, text=True, timeout=5, shell=False)
                branch = (cp.stdout or "").strip()
            except Exception: pass
        return {"git_available": bool(git), "git_repo": repo, "branch": branch, "mode": "git" if git and repo else "snapshot"}


class TuranV20Core:
    def __init__(self, home: Path, memory=None, audit=None, settings=None):
        self.home = Path(home).resolve(); self.memory = memory; self.audit = audit; self.settings = settings
        mem = self.home / "memory"; run = self.home / "runtime"; skills = self.home / "skills"
        self.failure = FailureMemory(mem / "failure_memory.jsonl")
        self.visual = VisualMemory(mem / "visual_memory.jsonl")
        self.skills = SkillRegistry(skills / "registry.json", promote_after=int(self._get("features.v20.skill_promote_after", 3)))
        self.sources = SourceMemory(mem / "research_sources.jsonl")
        self.resources = ResourceGuard(float(self._get("features.v20.cpu_soft_limit", 92)), float(self._get("features.v20.ram_soft_limit", 92)))
        self.guardian = GuardianWatchdog(run / "guardian.json", audit=audit, stale_seconds=int(self._get("features.v20.guardian_stale_seconds", 120)))
        self.versioning = VersionManager(self.home)

    def _get(self, key: str, default=None):
        try: return self.settings.get(key, default) if self.settings else default
        except Exception: return default

    def new_graph(self, project_dir: Path, prompt: str, plan: list[dict]) -> TaskGraph:
        return TaskGraph(Path(project_dir) / "task_graph_v20.json", prompt, plan)

    def status(self) -> dict:
        return {
            "version": "V20", "guardian": self.guardian.status(), "resources": self.resources.snapshot(),
            "failure_memory": self.failure.stats(), "visual_memory": self.visual.stats(),
            "skills": self.skills.stats(), "research_sources": self.sources.stats(), "versioning": self.versioning.status(),
        }
