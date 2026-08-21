from __future__ import annotations

import json
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from .web_repair import WebRepairEngine


class VisualRepairEngine:
    """Transactional, screenshot-aware repair for visual-only web failures.

    Visual fixes are intentionally limited to HTML + CSS. JavaScript is treated as
    read-only context so a visual refinement cannot accidentally break working task
    logic. Every candidate is tested in a temporary copy and must preserve the web
    and functional validators before it can be committed.
    """

    def __init__(self, llm, max_attempts: int = 4, min_accept_score: int = 75):
        self.llm = llm
        self.max_attempts = max(1, int(max_attempts))
        self.min_accept_score = max(65, int(min_accept_score))

    @staticmethod
    def _issue_strings(result: dict | None) -> list[str]:
        out: list[str] = []
        for key in ("issues", "vision_issues"):
            rows = (result or {}).get(key, [])
            if isinstance(rows, list):
                out.extend(str(x).strip() for x in rows if str(x).strip())
        seen = set()
        clean = []
        for row in out:
            k = row.lower()
            if k not in seen:
                seen.add(k)
                clean.append(row)
        return clean

    @staticmethod
    def _hard_issue_count(result: dict | None) -> int:
        rows = (result or {}).get("issues", [])
        return len(rows) if isinstance(rows, list) else 0

    @staticmethod
    def _score(result: dict | None) -> int:
        try:
            return int((result or {}).get("score", 0))
        except Exception:
            return 0

    @staticmethod
    def _extract_files(obj: dict) -> dict[str, str]:
        raw = obj.get("files") if isinstance(obj.get("files"), dict) else obj
        out = {}
        for key in ("html", "css"):
            value = raw.get(key) if isinstance(raw, dict) else None
            if isinstance(value, str) and value.strip():
                out[key] = value
        return out

    @staticmethod
    def _desktop_shot(result: dict | None) -> Path | None:
        shots = (result or {}).get("screenshots")
        if not isinstance(shots, dict):
            return None
        raw = shots.get("desktop")
        if not isinstance(raw, str) or not raw.strip():
            return None
        p = Path(raw)
        return p if p.exists() and p.is_file() else None

    def _vision_brief(self, prompt: str, failing_result: dict, screenshot: Path | None) -> dict[str, Any]:
        if screenshot is None:
            return {}
        issues = self._issue_strings(failing_result)
        metrics = failing_result.get("metrics") if isinstance(failing_result.get("metrics"), dict) else {}
        system = (
            "Sen Turan Visual Repair tasarım denetçisisin. Ekran görüntüsünü yalnızca verilen kullanıcı görevi ve "
            "validator sorunlarına göre değerlendir. Kullanıcının istemediği özellikleri uydurma. Sadece JSON döndür."
        )
        user = (
            f"KULLANICI GÖREVİ:\n{prompt[:5000]}\n\n"
            f"MEVCUT VISUAL SCORE: {self._score(failing_result)}\n"
            "VALIDATOR ISSUES:\n- " + "\n- ".join(issues or ["Görsel kalite iyileştirmesi gerekli"]) + "\n\n"
            f"METRİKLER: {json.dumps(metrics, ensure_ascii=False, default=str)[:5000]}\n\n"
            "ŞEMA: {\"diagnosis\":[...],\"changes\":[...],\"preserve\":[...],\"layout_plan\":\"...\"}"
        )
        try:
            text = self.llm.chat(
                "vision",
                [{"role": "system", "content": system}, {"role": "user", "content": user}],
                json_mode=True,
                images=[str(screenshot)],
            )
            obj = self.llm.parse_json(text)
            return obj if isinstance(obj, dict) else {}
        except Exception as exc:
            return {"diagnosis": [f"Vision brief alınamadı: {type(exc).__name__}: {exc}"]}

    def _ask_design(
        self,
        prompt: str,
        files: dict[str, str],
        failing_result: dict,
        vision_brief: dict[str, Any],
        feedback: str,
    ) -> dict[str, str]:
        issues = self._issue_strings(failing_result)
        system = (
            "Sen Turan Visual Repair kod motorusun. Bu görev SADECE görsel/yerleşim iyileştirmesidir. "
            "Sadece HTML ve CSS üret; JavaScript üretme, değiştirme veya yeniden yazma. Sadece JSON döndür. "
            "index.html ve CSS dosyasının TAM içeriğini döndür. Markdown, açıklama, üç nokta ve kısmi kod kullanma. "
            "Mevcut işlevleri, form alanlarını, ID/name/data-* işaretlerini, script bağlantısını ve JS'nin kullandığı DOM hedeflerini koru. "
            "Gerekirse yeni görünür wrapper/kart/panel/class ekleyebilirsin ama çalışan kontrolleri kaldırma. "
            "Responsive görünümde yatay taşma üretme. Tasarım istekte belirtilen tema ve vurgu rengini gerçekten görünür kıl."
        )
        user = (
            f"KULLANICI GÖREVİ:\n{prompt[:7000]}\n\n"
            f"MEVCUT VISUAL SCORE: {self._score(failing_result)}\n"
            "GERÇEK VISUAL ISSUES:\n- " + "\n- ".join(issues or ["Görsel kalite iyileştirmesi gerekli"]) + "\n\n"
            f"VISION BRIEF:\n{json.dumps(vision_brief, ensure_ascii=False, default=str)[:8000]}\n\n"
            f"ÖNCEKİ DENEME GERİ BİLDİRİMİ:\n{feedback or 'Yok'}\n\n"
            "MEVCUT HTML:\n" + files["html"][:80000] + "\n\n"
            "MEVCUT CSS:\n" + files["css"][:80000] + "\n\n"
            "READ-ONLY JS, SADECE DOM UYUMLULUĞU İÇİN:\n" + files["js"][:60000] + "\n\n"
            "ÇIKTI ŞEMASI: {\"files\":{\"html\":\"TAM index.html\",\"css\":\"TAM CSS\"}}"
        )
        text = self.llm.chat(
            "code",
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            json_mode=True,
        )
        return self._extract_files(self.llm.parse_json(text))

    def repair(
        self,
        project_dir: Path,
        prompt: str,
        failing_result: dict,
        validate_visual_fn: Callable[[Path, str], dict],
        validate_web_fn: Callable[[Path, str], dict],
        validate_functional_fn: Callable[[Path, str], dict],
    ) -> dict:
        project_dir = Path(project_dir)
        real = WebRepairEngine._web_files(project_dir)
        rel = {k: real[k].relative_to(project_dir) for k in ("html", "css", "js")}
        current = {k: real[k].read_text(encoding="utf-8", errors="replace") for k in ("html", "css", "js")}
        original = dict(current)
        baseline = dict(failing_result or {})
        screenshot = self._desktop_shot(failing_result)
        vision_brief = self._vision_brief(prompt, failing_result, screenshot)
        feedback = ""
        attempts: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()

        baseline_score = self._score(baseline)
        accept_score = max(self.min_accept_score, baseline_score + 3)

        with tempfile.TemporaryDirectory(prefix="turan_visual_repair_") as td:
            temp_project = Path(td) / "project"
            shutil.copytree(project_dir, temp_project, dirs_exist_ok=True)

            for attempt in range(1, self.max_attempts + 1):
                try:
                    proposal = self._ask_design(prompt, current, baseline, vision_brief, feedback)
                except Exception as exc:
                    feedback = f"Visual repair modeli geçerli JSON üretemedi: {type(exc).__name__}: {exc}"
                    attempts.append({"attempt": attempt, "accepted": False, "reason": feedback})
                    continue

                if "html" not in proposal or "css" not in proposal:
                    feedback = "Visual repair tam HTML + CSS üretmedi. İki dosyanın da tam içeriğini döndür."
                    attempts.append({"attempt": attempt, "accepted": False, "reason": feedback})
                    continue

                signature = (proposal["html"], proposal["css"])
                if signature in seen or (proposal["html"] == current["html"] and proposal["css"] == current["css"]):
                    feedback = "Aynı/özdeş görsel aday tekrarlandı. Farklı layout ve stil çözümü üret."
                    attempts.append({"attempt": attempt, "accepted": False, "reason": feedback})
                    seen.add(signature)
                    continue
                seen.add(signature)

                # Reset from the latest accepted working base. JS is always read-only.
                for kind in ("html", "css", "js"):
                    tp = temp_project / rel[kind]
                    tp.parent.mkdir(parents=True, exist_ok=True)
                    tp.write_text(current[kind], encoding="utf-8")
                (temp_project / rel["html"]).write_text(proposal["html"], encoding="utf-8")
                (temp_project / rel["css"]).write_text(proposal["css"], encoding="utf-8")

                # Protect already-working structure and behavior before visual scoring.
                try:
                    web_guard = validate_web_fn(temp_project, prompt)
                    functional_guard = validate_functional_fn(temp_project, prompt)
                except Exception as exc:
                    feedback = f"Koruma validatorı hata verdi: {type(exc).__name__}: {exc}"
                    attempts.append({"attempt": attempt, "accepted": False, "reason": feedback})
                    continue

                if not web_guard.get("pass") or not functional_guard.get("pass"):
                    feedback = (
                        "Aday görünümü düzeltirken çalışan yapı/işlevi bozdu; reddedildi. "
                        f"web_issues={web_guard.get('issues', [])}; functional_issues={functional_guard.get('issues', [])}. "
                        "DOM ID/name/script bağlantılarını koruyarak farklı HTML+CSS üret."
                    )
                    attempts.append({
                        "attempt": attempt,
                        "accepted": False,
                        "reason": feedback,
                        "web_guard": web_guard,
                        "functional_guard": functional_guard,
                    })
                    continue

                try:
                    candidate = validate_visual_fn(temp_project, prompt)
                except Exception as exc:
                    feedback = f"Visual validator adayda hata verdi: {type(exc).__name__}: {exc}"
                    attempts.append({"attempt": attempt, "accepted": False, "reason": feedback})
                    continue

                before_score = self._score(baseline)
                after_score = self._score(candidate)
                before_hard = self._hard_issue_count(baseline)
                after_hard = self._hard_issue_count(candidate)
                score_improved = after_score >= before_score + 3
                hard_improved = after_hard < before_hard and after_score >= before_score
                improved = score_improved or hard_improved
                passed = bool(candidate.get("pass")) and after_score >= accept_score

                attempts.append({
                    "attempt": attempt,
                    "accepted": bool(passed),
                    "working_improvement": bool(improved),
                    "before_score": before_score,
                    "after_score": after_score,
                    "before_issues": self._issue_strings(baseline),
                    "after_issues": self._issue_strings(candidate),
                    "web_guard_pass": bool(web_guard.get("pass")),
                    "functional_guard_pass": bool(functional_guard.get("pass")),
                })

                if not improved and not passed:
                    feedback = (
                        f"Aday görsel olarak iyileşmedi ve reddedildi. Önce={before_score}, sonra={after_score}. "
                        f"Önce issues={self._issue_strings(baseline)}; sonra issues={self._issue_strings(candidate)}. "
                        "Daha belirgin layout, kart/panel hiyerarşisi, tema ve responsive düzen üret."
                    )
                    continue

                # Keep an improving candidate only in the temporary working base.
                current["html"] = proposal["html"]
                current["css"] = proposal["css"]
                baseline = candidate
                feedback = (
                    f"Önceki aday iyileştirdi (score {after_score}) fakat hedef en az {accept_score}. "
                    "Kalan visual issues listesini çöz ve tasarımı belirgin biçimde güçlendir."
                )

                if passed:
                    stamp = time.strftime("%Y%m%d_%H%M%S")
                    backup_dir = project_dir / ".turan" / "visual_repair_backups" / stamp
                    backup_dir.mkdir(parents=True, exist_ok=True)
                    for kind in ("html", "css"):
                        rp = project_dir / rel[kind]
                        bp = backup_dir / rel[kind]
                        bp.parent.mkdir(parents=True, exist_ok=True)
                        bp.write_text(original[kind], encoding="utf-8")
                        rp.write_text(current[kind], encoding="utf-8")
                    return {
                        "success": True,
                        "targets": ["html", "css"],
                        "attempts": attempts,
                        "result": candidate,
                        "backup": str(backup_dir),
                        "accept_score": accept_score,
                        "js_unchanged": (project_dir / rel["js"]).read_text(encoding="utf-8", errors="replace") == original["js"],
                        "vision_brief": vision_brief,
                    }

        return {
            "success": False,
            "targets": ["html", "css"],
            "attempts": attempts,
            "result": baseline,
            "issues": self._issue_strings(baseline),
            "accept_score": accept_score,
            "error": (
                f"Visual repair {self.max_attempts} denemede hedefi geçemedi; gerçek HTML/CSS ve JS bozulmadan korundu."
            ),
            "vision_brief": vision_brief,
        }
