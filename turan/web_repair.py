from __future__ import annotations

import json
import shutil
import tempfile
import time
from pathlib import Path
from typing import Callable, Any


class WebRepairEngine:
    """Transactional repair engine for local web projects.

    Repairs happen in a temporary project copy. The real project is changed only
    when the requested validator passes. This removes the old model-driven
    write/duplicate/repair loop entirely.
    """

    def __init__(self, llm, max_attempts: int = 3):
        self.llm = llm
        self.max_attempts = max(1, int(max_attempts))

    @staticmethod
    def _issue_strings(result: dict | None) -> list[str]:
        out: list[str] = []

        def walk(obj: Any):
            if isinstance(obj, dict):
                for key, value in obj.items():
                    if key in {"issues", "vision_issues"} and isinstance(value, list):
                        out.extend(str(x) for x in value if str(x).strip())
                    elif isinstance(value, (dict, list)):
                        walk(value)
            elif isinstance(obj, list):
                for value in obj:
                    walk(value)

        walk(result or {})
        # Stable de-duplication.
        seen = set()
        clean = []
        for row in out:
            key = row.strip().lower()
            if key and key not in seen:
                seen.add(key)
                clean.append(row.strip())
        return clean

    @classmethod
    def target_types(cls, validator_name: str, result: dict | None) -> set[str]:
        """Map only actual issue strings to file types; metadata is ignored."""
        issues = " ; ".join(cls._issue_strings(result)).lower()
        targets: set[str] = set()

        css_terms = (
            "responsive css", "@media", "media query", "css syntax", "yatay taş",
            "yatay tas", "overflow", "kontrast", "contrast", "mobil", "mobile",
        )
        js_terms = (
            "app.js", "javascript", "syntaxerror", "referenceerror", "localstorage",
            "event", "click", "silme davran", "arama/filtre işlev", "arama/filtre islev",
            "süslü parantez", "suslu parantez", "normal parantez",
        )
        html_terms = (
            "index.html", "stylesheet bağlant", "stylesheet baglant", "app.js bağlant",
            "app.js baglant", "formu/button-input", "form/button-input", "dom yapısı",
            "dom yapisi", "kart/panel", "istatistik kart", "görünür içerik",
            "gorunur icerik", "input akışı", "input akisi",
        )

        if any(term in issues for term in css_terms):
            targets.add("css")
        if any(term in issues for term in js_terms):
            targets.add("js")
        if any(term in issues for term in html_terms):
            targets.add("html")

        name = (validator_name or "").lower()
        if not targets:
            if name == "validate_visual":
                targets = {"html", "css"}
            elif name == "validate_functional":
                targets = {"html", "js"}
            elif name in {"validate_quality", "reviewer"}:
                targets = {"html", "css", "js"}
            else:
                targets = {"html", "css", "js"}
        return targets

    @staticmethod
    def _web_files(project_dir: Path) -> dict[str, Path]:
        project_dir = Path(project_dir)
        candidates = [project_dir, project_dir / "src", project_dir / "web", project_dir / "frontend", project_dir / "public", project_dir / "app"]
        for root in candidates:
            if not root.exists():
                continue
            index = root / "index.html"
            css = root / "style.css"
            if not css.exists():
                css = root / "styles.css"
            js = root / "app.js"
            if index.exists() and css.exists() and js.exists():
                return {"root": root, "html": index, "css": css, "js": js}

        # Common generated layout: index at project root, assets in src/css + src/js.
        index = project_dir / "index.html"
        css_candidates = list(project_dir.glob("src/css/*.css")) + list(project_dir.rglob("style.css")) + list(project_dir.rglob("styles.css"))
        js_candidates = list(project_dir.glob("src/js/app.js")) + list(project_dir.rglob("app.js"))
        if index.exists() and css_candidates and js_candidates:
            return {"root": project_dir, "html": index, "css": css_candidates[0], "js": js_candidates[0]}

        raise FileNotFoundError("index.html + CSS + app.js birlikte bulunamadı")

    @staticmethod
    def _score(result: dict | None) -> int:
        try:
            return int((result or {}).get("score", 0))
        except Exception:
            return 0

    @classmethod
    def _metric(cls, result: dict | None) -> tuple[int, int, int]:
        # pass first, then fewer issues, then higher score.
        passed = 1 if bool((result or {}).get("pass")) else 0
        issue_count = len(cls._issue_strings(result))
        score = cls._score(result)
        return (passed, -issue_count, score)

    @staticmethod
    def _extract_files(obj: dict) -> dict[str, str]:
        raw = obj.get("files") if isinstance(obj.get("files"), dict) else obj
        out = {}
        for key in ("html", "css", "js"):
            value = raw.get(key) if isinstance(raw, dict) else None
            if isinstance(value, str) and value.strip():
                out[key] = value
        return out

    def _ask(self, prompt: str, targets: set[str], files: dict[str, str], issues: list[str], feedback: str) -> dict[str, str]:
        wanted = ", ".join(sorted(targets))
        system = (
            "Sen Turan Transactional Web Repair motorusun. Sadece JSON döndür. "
            "Kısmi kod, açıklama, markdown veya üç nokta kullanma. İstenen her anahtar için dosyanın TAM içeriğini üret. "
            "Kullanıcının mevcut işlevlerini koru; sadece validator sorunlarını gerçekten çöz. "
            "Aynı bozuk içeriği tekrar etme."
        )
        user = (
            f"KULLANICI GÖREVİ:\n{prompt[:7000]}\n\n"
            f"DÜZELTİLECEK TÜRLER: {wanted}\n"
            f"GERÇEK VALIDATOR ISSUES:\n- " + "\n- ".join(issues or ["Kalite/Reviewer iyileştirmesi gerekli"]) + "\n\n"
            f"ÖNCEKİ DENEME GERİ BİLDİRİMİ:\n{feedback or 'Yok'}\n\n"
            "MEVCUT DOSYALAR:\n"
            f"--- HTML ---\n{files['html'][:70000]}\n"
            f"--- CSS ---\n{files['css'][:70000]}\n"
            f"--- JS ---\n{files['js'][:70000]}\n\n"
            "ÇIKTI ŞEMASI: {\"files\":{"
            + ",".join(f'\"{x}\":\"TAM DOSYA İÇERİĞİ\"' for x in sorted(targets))
            + "}}"
        )
        text = self.llm.chat("code", [{"role": "system", "content": system}, {"role": "user", "content": user}], json_mode=True)
        return self._extract_files(self.llm.parse_json(text))

    def repair(
        self,
        project_dir: Path,
        prompt: str,
        validator_name: str,
        failing_result: dict,
        validate_fn: Callable[[Path, str], dict],
    ) -> dict:
        project_dir = Path(project_dir)
        issues = self._issue_strings(failing_result)
        targets = self.target_types(validator_name, failing_result)
        real = self._web_files(project_dir)
        rel = {k: p.relative_to(project_dir) for k, p in real.items() if k in {"html", "css", "js"}}
        current = {k: real[k].read_text(encoding="utf-8", errors="replace") for k in ("html", "css", "js")}
        original_current = dict(current)
        baseline = failing_result
        feedback = ""
        attempts_log = []
        seen = set()

        with tempfile.TemporaryDirectory(prefix="turan_web_repair_") as td:
            temp_project = Path(td) / "project"
            shutil.copytree(project_dir, temp_project, dirs_exist_ok=True)

            for attempt in range(1, self.max_attempts + 1):
                try:
                    proposal = self._ask(prompt, targets, current, issues, feedback)
                except Exception as exc:
                    feedback = f"Repair modeli geçerli JSON üretemedi: {type(exc).__name__}: {exc}"
                    attempts_log.append({"attempt": attempt, "accepted": False, "reason": feedback})
                    continue

                missing = sorted(t for t in targets if t not in proposal)
                if missing:
                    feedback = "Eksik tam dosya anahtarları: " + ", ".join(missing)
                    attempts_log.append({"attempt": attempt, "accepted": False, "reason": feedback})
                    continue

                signature = tuple((t, proposal[t]) for t in sorted(targets))
                if signature in seen or all(proposal[t] == current[t] for t in targets):
                    feedback = "Aynı/özdeş içerik tekrarlandı. Validator sorunlarını çözen FARKLI tam dosyalar üret."
                    attempts_log.append({"attempt": attempt, "accepted": False, "reason": feedback})
                    seen.add(signature)
                    continue
                seen.add(signature)

                # Reset temp files to current accepted working state, then apply proposal.
                for kind in ("html", "css", "js"):
                    tp = temp_project / rel[kind]
                    tp.parent.mkdir(parents=True, exist_ok=True)
                    tp.write_text(current[kind], encoding="utf-8")
                for kind in targets:
                    (temp_project / rel[kind]).write_text(proposal[kind], encoding="utf-8")

                try:
                    candidate_result = validate_fn(temp_project, prompt)
                except Exception as exc:
                    feedback = f"Aday validator çalışırken hata verdi: {type(exc).__name__}: {exc}"
                    attempts_log.append({"attempt": attempt, "accepted": False, "reason": feedback})
                    continue

                before_metric = self._metric(baseline)
                after_metric = self._metric(candidate_result)
                improved = after_metric > before_metric
                attempts_log.append({
                    "attempt": attempt,
                    "accepted": bool(improved),
                    "before_score": self._score(baseline),
                    "after_score": self._score(candidate_result),
                    "before_issues": self._issue_strings(baseline),
                    "after_issues": self._issue_strings(candidate_result),
                })

                if not improved:
                    feedback = (
                        "Aday validator sonucunu iyileştirmedi. "
                        f"Önce: score={self._score(baseline)} issues={self._issue_strings(baseline)}; "
                        f"Sonra: score={self._score(candidate_result)} issues={self._issue_strings(candidate_result)}. "
                        "Farklı çözüm üret."
                    )
                    continue

                # Keep the improved candidate as the new working base.
                for kind in targets:
                    current[kind] = proposal[kind]
                baseline = candidate_result
                issues = self._issue_strings(candidate_result)
                feedback = "Önceki aday iyileştirdi fakat validator henüz geçmedi; kalan issues listesini çöz."

                if candidate_result.get("pass"):
                    stamp = time.strftime("%Y%m%d_%H%M%S")
                    backup_dir = project_dir / ".turan" / "repair_backups" / stamp
                    backup_dir.mkdir(parents=True, exist_ok=True)
                    for kind in targets:
                        rp = project_dir / rel[kind]
                        bp = backup_dir / rel[kind]
                        bp.parent.mkdir(parents=True, exist_ok=True)
                        bp.write_text(original_current[kind], encoding="utf-8")
                        rp.write_text(current[kind], encoding="utf-8")
                    return {
                        "success": True,
                        "targets": sorted(targets),
                        "attempts": attempts_log,
                        "result": candidate_result,
                        "backup": str(backup_dir),
                    }

        return {
            "success": False,
            "targets": sorted(targets),
            "attempts": attempts_log,
            "result": baseline,
            "issues": self._issue_strings(baseline),
            "error": f"Transactional repair {self.max_attempts} denemede validatorı geçiremedi; gerçek dosyalar bozulmadan korundu.",
        }
