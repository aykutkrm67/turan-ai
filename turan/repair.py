from __future__ import annotations

import re
from collections import defaultdict


VALIDATORS = {"validate_web", "validate_visual", "validate_functional", "validate_quality"}


class RepairManager:
    """Single source of truth for all validator/repair routing."""
    def __init__(self, max_reads: int = 2):
        self.max_reads = max_reads
        self.state: dict[str, dict] = {}
        self.visual_hist: dict[str, dict] = {}
        self.duplicates = defaultdict(int)

    @staticmethod
    def file_type(path: str) -> str:
        p = (path or "").lower().replace("\\", "/")
        if p.endswith((".html", ".htm")): return "html"
        if p.endswith(".css"): return "css"
        if p.endswith(".js"): return "js"
        if p.endswith(".py"): return "py"
        return "other"

    @staticmethod
    def target_types(validator: str, error: str) -> set[str]:
        e = (error or "").lower()
        if validator == "validate_web":
            if any(x in e for x in ("responsive css", "@media", "media query", "css syntax")):
                return {"css"}
            if any(x in e for x in ("app.js", "javascript", "süslü parantez", "suslu parantez", "syntaxerror", "referenceerror")):
                return {"js"}
            if any(x in e for x in ("stylesheet bağlant", "stylesheet baglant", "style.css bağlant", "style.css baglant", "href")):
                return {"html"}
        if validator == "validate_functional":
            if any(x in e for x in ("button", "buton", "click", "input", "giriş alan", "giris alan", "event", "localstorage")):
                return {"html", "js"}
        return set()

    @staticmethod
    def visual_fingerprint(error: str) -> str:
        e = (error or "").lower()
        labels = []
        for label, terms in (
            ("empty", ("çok az görünür", "cok az gorunur", "too much empty", "aşırı boş", "asiri bos")),
            ("cards", ("kart/panel", "kart panel", "card/panel", "istatistik kart")),
            ("overflow", ("yatay taş", "yatay tas", "overflow")),
            ("contrast", ("kontrast", "contrast")),
            ("mobile", ("mobil", "mobile", "responsive")),
            ("layout", ("yerleşim", "yerlesim", "layout")),
        ):
            if any(t in e for t in terms): labels.append(label)
        if labels: return "|".join(sorted(set(labels)))
        e = re.sub(r"\d+(?:\.\d+)?", "#", e)
        return re.sub(r"\s+", " ", e)[:500]

    def arm(self, task_id: int, validator: str, error: str) -> str:
        key = str(task_id)
        targets = self.target_types(validator, error)
        full_redesign = False
        required = {}
        if validator == "validate_visual":
            fp = self.visual_fingerprint(error)
            prev = self.visual_hist.get(key, {})
            count = int(prev.get("count", 0)) + 1 if prev.get("fp") == fp else 1
            self.visual_hist[key] = {"fp": fp, "count": count}
            if count >= 2:
                full_redesign = True
                targets = {"html", "css"}
                required = {"html": False, "css": False}
        self.state[key] = {"pending": True, "validator": validator, "error": error[:3000], "targets": targets, "reads": 0, "full_redesign": full_redesign, "required": required}
        if full_redesign:
            return "FULL_VISUAL_REDESIGN: Aynı görsel hata tekrarlandı. En fazla iki okuma, sonra HTML + CSS ikisi de anlamlı biçimde değişmeli."
        if targets:
            return "TARGETED_REPAIR: Zorunlu dosya türü: " + "+".join(sorted(targets)).upper()
        return "REPAIR_GATE: En fazla iki okuma, sonra gerçek dosya değişikliği zorunlu."

    def before(self, task_id: int, action: dict) -> str | None:
        st = self.state.get(str(task_id))
        if not st or not st.get("pending"):
            return None
        name = action.get("action", "")
        if name in {"read_file", "list_files"}:
            st["reads"] += 1
            if st["reads"] <= self.max_reads:
                return None
            return "Repair inceleme limiti doldu. Artık doğru dosyada write_file yap."
        if name == "write_file":
            ftype = self.file_type(action.get("path", ""))
            if st.get("full_redesign"):
                if ftype not in {"html", "css"}:
                    return "Full visual redesign sırasında yalnızca HTML/CSS yazımı kabul edilir."
                return None
            targets = set(st.get("targets") or set())
            if targets and ftype not in targets:
                return f"Yanlış dosya türü bloklandı. Validator {','.join(sorted(targets)).upper()} düzeltmesi istiyor."
            return None
        if name in VALIDATORS or name == "respond":
            if st.get("full_redesign"):
                rem = [k.upper() for k,v in st.get("required", {}).items() if not v]
                if rem: return "Validator/respond öncesi full redesign eksik: " + ", ".join(rem)
            return "Aktif repair çözülmeden validator/respond tekrarına izin yok."
        return None

    def success_write(self, task_id: int, path: str):
        st = self.state.get(str(task_id))
        if not st: return
        ftype = self.file_type(path)
        if st.get("full_redesign"):
            if ftype in st["required"]: st["required"][ftype] = True
            st["reads"] = 0
            st["pending"] = not all(st["required"].values())
            return
        targets = set(st.get("targets") or set())
        if not targets or ftype in targets:
            st["pending"] = False
            st["reads"] = 0

    def duplicate(self, task_id: int, action: dict) -> str:
        key = (str(task_id), action.get("action"), action.get("path"), action.get("content"))
        self.duplicates[key] += 1
        count = self.duplicates[key]
        return f"DUPLICATE_REPAIR level={min(count,3)}: Aynı başarılı action tekrarlandı; farklı çözüm üret."

    def clear(self, task_id: int):
        self.state.pop(str(task_id), None)
