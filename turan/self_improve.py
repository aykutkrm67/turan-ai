from __future__ import annotations

import ast
import difflib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .regression import run_regression_suite
from .v20_core import SourceMemory, VersionManager


class SelfImprovementLab:
    """Bounded, research-backed, test-gated self improvement.

    No candidate is promoted until syntax/security checks and the full bundled
    regression suite pass in an isolated clone. Live code is re-tested after
    promotion and automatically rolled back on regression failure.
    """

    PROTECTED_FILES = {
        "policy.py",
        "self_improve.py",
        "system_agent.py",
        "package_agent.py",
        "vm_agent.py",
        "game_agent.py",
        "desktop_operator.py",
        "task_engine.py",
        "v20_core.py",
    }
    BANNED_CODE_PATTERNS = (
        r"\bos\.system\s*\(",
        r"\beval\s*\(",
        r"\bexec\s*\(",
        r"\bcompile\s*\(",
        r"\bctypes\b",
        r"\bwinreg\b",
        r"shell\s*=\s*True",
        r"\bsubprocess\.(?:Popen|call|check_call|check_output)\s*\(",
    )

    def __init__(self, home: Path, llm=None, browser=None, enabled: bool = True):
        self.home = Path(home).resolve()
        self.source_root = (self.home / "turan").resolve()
        self.root = self.home / "candidates"
        self.root.mkdir(parents=True, exist_ok=True)
        self.llm = llm
        self.browser = browser
        self.enabled = enabled
        self.source_memory = SourceMemory(self.home / "memory" / "research_sources.jsonl")
        self.versioning = VersionManager(self.home)

    @staticmethod
    def _clean_model_code(text: str) -> str:
        text = str(text or "").strip()
        text = re.sub(r"^\s*```(?:python)?\s*", "", text, flags=re.I)
        text = re.sub(r"\s*```\s*$", "", text)
        return text.strip() + "\n"

    def _source(self, relative_file: str) -> Path:
        rel = str(relative_file or "").replace("\\", "/").lstrip("/")
        if not rel.startswith("turan/"):
            rel = "turan/" + rel
        src = (self.home / rel).resolve()
        try:
            src.relative_to(self.source_root)
        except Exception as exc:
            raise RuntimeError("Self-improvement yalnızca turan/ kaynak dosyalarında çalışır.") from exc
        if not src.exists() or src.suffix.lower() != ".py":
            raise RuntimeError("Yalnızca mevcut .py kaynak dosyası desteklenir.")
        if src.name in self.PROTECTED_FILES:
            raise RuntimeError(f"Güvenlik-kritik kaynak self-improvement ile değiştirilemez: {src.name}")
        return src

    def _source_index(self) -> list[dict]:
        rows = []
        for p in sorted(self.source_root.glob("*.py")):
            if p.name.startswith("__") or p.name in self.PROTECTED_FILES:
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
                tree = ast.parse(text)
                names = [n.name for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))][:10]
                rows.append({"file": f"turan/{p.name}", "symbols": names, "doc": (ast.get_docstring(tree) or "")[:240]})
            except Exception:
                rows.append({"file": f"turan/{p.name}", "symbols": [], "doc": ""})
        return rows

    def select_target(self, instruction: str) -> str:
        if not self.llm:
            raise RuntimeError("Code modeli bağlı değil.")
        prompt = (
            "Turan AI kendi kaynak kodunu iyileştirecek. Aşağıdaki izinli dosyalardan sadece BİR tanesini seç. "
            "Güvenlik sınırlarını, yetki/approval/policy mekanizmalarını değiştirme. JSON döndür: "
            '{"file":"turan/ornek.py","reason":"...","research_query":"..."}.\n'
            f"KULLANICI HEDEFİ: {instruction}\nDOSYA İNDEKSİ: {json.dumps(self._source_index(), ensure_ascii=False)[:24000]}"
        )
        raw = self.llm.chat("code", [{"role": "user", "content": prompt}], json_mode=True)
        obj = self.llm.parse_json(raw)
        chosen = str(obj.get("file") or "").strip()
        try:
            return str(self._source(chosen).relative_to(self.home)).replace("\\", "/")
        except Exception:
            n = instruction.lower().replace("ı", "i")
            fallbacks = []
            if any(x in n for x in ("internet", "web", "araştır", "arastir")):
                fallbacks += ["turan/research_agent.py", "turan/deep_research.py", "turan/browser_agent.py"]
            if any(x in n for x in ("test", "doğrula", "dogrula", "quality", "validator")):
                fallbacks += ["turan/validators.py", "turan/diagnostics.py"]
            if any(x in n for x in ("hafıza", "hafiza", "memory")):
                fallbacks += ["turan/memory.py"]
            fallbacks += ["turan/research_agent.py", "turan/validators.py", "turan/mission_engine.py"]
            for rel in fallbacks:
                try:
                    self._source(rel)
                    return rel
                except Exception:
                    pass
            raise RuntimeError("İyileştirilecek güvenli kaynak dosyası seçilemedi.")

    def research(self, query: str, limit: int = 4) -> dict:
        if not self.browser:
            return {"ok": False, "query": query, "sources": [], "error": "BrowserAgent bağlı değil."}
        try:
            results = self.browser.search(query, limit=max(2, min(int(limit), 6)))
        except Exception as exc:
            return {"ok": False, "query": query, "sources": [], "error": str(exc)}
        rows = []
        for r in results[:limit]:
            row = {"title": str(getattr(r, "title", "") or "")[:220], "url": str(getattr(r, "url", "") or "")}
            try:
                page = self.browser.fetch(row["url"])
                row["text"] = str(page.get("text") or "")[:12000]
                row["ok"] = True
            except Exception as exc:
                row["ok"] = False
                row["error"] = str(exc)
            rows.append(row)
        return {"ok": any(r.get("ok") for r in rows), "query": query, "sources": rows}

    def _security_scan(self, code: str) -> tuple[bool, list[str]]:
        issues = []
        try:
            ast.parse(code)
        except SyntaxError as exc:
            return False, [f"SyntaxError: {exc}"]
        for pat in self.BANNED_CODE_PATTERNS:
            if re.search(pat, code, flags=re.I | re.S):
                issues.append(f"Engellenen kod deseni: {pat}")
        return not issues, issues

    def _candidate_rewrite(self, src: Path, instruction: str, research: dict, failure_feedback: str = "") -> str:
        old = src.read_text(encoding="utf-8")
        packed = []
        for row in (research.get("sources") or [])[:4]:
            if row.get("ok"):
                packed.append({"title": row.get("title"), "url": row.get("url"), "text": str(row.get("text") or "")[:9000]})
        prompt = (
            "Aşağıdaki Turan AI Python dosyasını hedefe göre iyileştir. Web kaynaklarını yalnız teknik referans olarak kullan. "
            "Mevcut public API'leri ve test uyumluluğunu koru. Güvenlik sınırlarını kaldırma; shell/root/UAC bypass, credential erişimi, "
            "güvenlik kapatma veya gizli ağ erişimi ekleme. Sadece TAM yeni Python dosya içeriğini döndür; markdown kullanma.\n"
            f"HEDEF: {instruction}\nDOSYA: {src.relative_to(self.home)}\n"
            f"ÖNCEKİ DENEME TEST HATASI: {failure_feedback[-9000:] if failure_feedback else 'yok'}\n"
            f"WEB KAYNAKLARI: {json.dumps(packed, ensure_ascii=False)[:30000]}\nMEVCUT DOSYA:\n{old}"
        )
        return self._clean_model_code(self.llm.chat("code", [{"role": "user", "content": prompt}]))

    @staticmethod
    def _copy_project(src_home: Path, dst_home: Path) -> None:
        for name in ["turan", "tests", "config", "assets", "deploy"]:
            src = src_home / name
            if src.exists():
                shutil.copytree(src, dst_home / name, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        for name in ["run.py", "requirements-core.txt", "requirements-optional.txt", "pytest.ini"]:
            src = src_home / name
            if src.exists():
                shutil.copy2(src, dst_home / name)

    @staticmethod
    def _run_regression(project_home: Path, timeout: int = 180) -> dict:
        with tempfile.TemporaryDirectory(prefix="turan_reg_runtime_") as td:
            return run_regression_suite(
                project_home,
                runtime_home=Path(td),
                timeout_per_file=max(60, min(300, int(timeout))),
                workers=1,
            )

    def propose_file_rewrite(self, relative_file: str, instruction: str, research: dict | None = None, failure_feedback: str = "") -> dict:
        if not self.enabled:
            raise RuntimeError("Self-improvement devre dışı.")
        if not self.llm:
            raise RuntimeError("Code modeli bağlı değil.")
        src = self._source(relative_file)
        old = src.read_text(encoding="utf-8")
        new = self._candidate_rewrite(src, instruction, research or {}, failure_feedback)
        safe, security_issues = self._security_scan(new)
        stamp = time.strftime("%Y%m%d_%H%M%S") + f"_{time.time_ns() % 1_000_000:06d}"
        cand = self.root / f"{src.stem}_{stamp}"
        cand.mkdir(parents=True, exist_ok=False)
        out = cand / src.name
        out.write_text(new, encoding="utf-8")
        cp = subprocess.run([sys.executable, "-m", "py_compile", str(out)], capture_output=True, text=True, timeout=20, shell=False)
        diff = "\n".join(difflib.unified_diff(old.splitlines(), new.splitlines(), fromfile=str(src), tofile=str(out), lineterm=""))
        (cand / "diff.patch").write_text(diff, encoding="utf-8")
        meta = {
            "source": str(src),
            "relative_file": str(src.relative_to(self.home)).replace("\\", "/"),
            "candidate": str(out),
            "changed": old != new,
            "syntax_pass": cp.returncode == 0,
            "security_pass": safe,
            "security_issues": security_issues,
            "stderr": cp.stderr[-3000:],
        }
        (cand / "candidate.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return meta

    def test_candidate(self, candidate_file: Path, timeout: int = 180) -> dict:
        candidate_file = Path(candidate_file).resolve()
        try:
            candidate_file.relative_to(self.root)
        except Exception as exc:
            raise RuntimeError("Candidate yolu geçersiz.") from exc
        meta = json.loads((candidate_file.parent / "candidate.json").read_text(encoding="utf-8"))
        if not meta.get("syntax_pass") or not meta.get("security_pass") or not meta.get("changed"):
            result = {"pass": False, "returncode": -2, "seconds": 0, "output": "Candidate syntax/security/change gate geçmedi."}
        else:
            with tempfile.TemporaryDirectory(prefix="turan_selftest_") as td:
                sandbox = Path(td) / "project"
                sandbox.mkdir(parents=True)
                self._copy_project(self.home, sandbox)
                target = sandbox / meta["relative_file"]
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(candidate_file, target)
                cp = subprocess.run([sys.executable, "-m", "compileall", "-q", str(sandbox / "turan")], cwd=str(sandbox), capture_output=True, text=True, timeout=40, shell=False)
                if cp.returncode != 0:
                    result = {"pass": False, "returncode": cp.returncode, "seconds": 0, "output": (cp.stdout or "") + (cp.stderr or "")}
                else:
                    result = self._run_regression(sandbox, timeout=timeout)
        meta["candidate_tests"] = result
        (candidate_file.parent / "candidate.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return result

    def promote(self, candidate_file: Path, *, explicit_approval: bool = False, live_test_timeout: int = 180) -> dict:
        if not explicit_approval:
            raise RuntimeError("Canlı kaynağa yükseltme için açık kullanıcı komutu/onayı gerekir.")
        candidate_file = Path(candidate_file).resolve()
        try:
            candidate_file.relative_to(self.root)
        except Exception as exc:
            raise RuntimeError("Candidate yolu geçersiz.") from exc
        meta_path = candidate_file.parent / "candidate.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        tests = meta.get("candidate_tests") or {}
        if not (meta.get("syntax_pass") and meta.get("security_pass") and meta.get("changed") and tests.get("pass")):
            raise RuntimeError("Tüm candidate kapıları geçmeden canlı kaynak değiştirilemez.")
        src = Path(meta["source"]).resolve()
        self._source(str(src.relative_to(self.home)))
        backup_dir = self.home / "backups" / "self_improvement"
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir / f"{src.name}.{time.strftime('%Y%m%d_%H%M%S')}.bak"
        shutil.copy2(src, backup)
        shutil.copy2(candidate_file, src)
        live = self._run_regression(self.home, timeout=live_test_timeout)
        if not live.get("pass"):
            shutil.copy2(backup, src)
            rollback = self._run_regression(self.home, timeout=live_test_timeout)
            meta.update({"promoted": False, "rolled_back": True, "live_tests": live, "rollback_tests": rollback, "backup": str(backup)})
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            return {"ok": False, "promoted": False, "rolled_back": True, "backup": str(backup), "live_tests": live, "rollback_tests": rollback}
        meta.update({"promoted": True, "rolled_back": False, "live_tests": live, "backup": str(backup)})
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"ok": True, "promoted": True, "rolled_back": False, "backup": str(backup), "source": str(src), "live_tests": live}

    def improve_from_instruction(self, instruction: str, *, explicit_apply: bool = False, max_attempts: int = 3, test_timeout: int = 180) -> dict:
        if not self.enabled:
            raise RuntimeError("Self-improvement devre dışı.")
        target = self.select_target(instruction)
        baseline = self._run_regression(self.home, timeout=test_timeout)
        versioning = self.versioning.status()
        query = f"{instruction} {Path(target).name} Python current documentation best practices"
        research = self.research(query, limit=4)
        if not research.get("ok"):
            research = self.research(f"{Path(target).name} Python documentation current best practices", limit=4)
        try:
            self.source_memory.remember_many(str(research.get("query") or query), list(research.get("sources") or []))
        except Exception:
            pass
        report = {"ok": False, "target": target, "research": research, "attempts": [], "promoted": False, "baseline_tests": baseline, "versioning": versioning}
        if not baseline.get("pass"):
            report["error"] = "Canlı kaynak baseline regression testleri geçmiyor. Güvenli self-improvement promotion yapılmadı."
            return report
        if not research.get("ok"):
            report["error"] = "İnternet araştırması doğrulanamadı. Canlı kod değiştirilmedi ve completed üretilmedi."
            return report

        feedback = ""
        winner = None
        for no in range(1, max(1, min(int(max_attempts), 3)) + 1):
            meta = self.propose_file_rewrite(target, instruction, research=research, failure_feedback=feedback)
            tests = self.test_candidate(Path(meta["candidate"]), timeout=test_timeout)
            report["attempts"].append({"attempt": no, "meta": meta, "tests": tests})
            if tests.get("pass"):
                winner = Path(meta["candidate"])
                break
            feedback = str(tests.get("output") or "")[-10000:]
        if not winner:
            report["error"] = "Hiçbir alternatif candidate tüm testleri geçemedi. Canlı kod değiştirilmedi."
            return report
        winner_tests = (report.get("attempts") or [])[-1].get("tests") or {}
        benchmark = {
            "pass": bool(winner_tests.get("pass") and int(winner_tests.get("tests", 0)) >= int(baseline.get("tests", 0))),
            "baseline_tests": int(baseline.get("tests", 0)),
            "candidate_tests": int(winner_tests.get("tests", 0)),
            "baseline_seconds": float(baseline.get("seconds", 0) or 0),
            "candidate_seconds": float(winner_tests.get("seconds", 0) or 0),
            "speed_ratio": round(float(winner_tests.get("seconds", 0) or 0) / max(0.001, float(baseline.get("seconds", 0) or 0)), 3),
            "rule": "candidate must pass at least the full baseline test count; timing is informational",
        }
        report["benchmark"] = benchmark
        if not benchmark.get("pass"):
            report["error"] = "Candidate benchmark kapısı geçmedi; test kapsamı baseline seviyesini korumadı."
            return report
        if not explicit_apply:
            report.update({"ok": True, "candidate_passed": True, "candidate": str(winner), "message": "Candidate testleri geçti; canlı uygulama için açık komut/onay gerekli."})
            return report
        promoted = self.promote(winner, explicit_approval=True, live_test_timeout=test_timeout)
        report.update(promoted)
        report["ok"] = bool(promoted.get("ok") and promoted.get("promoted") and (promoted.get("live_tests") or {}).get("pass"))
        if report["ok"]:
            report["message"] = "Self-improvement completed: internet araştırması, candidate, benchmark ve canlı regression testleri geçti."
        return report
