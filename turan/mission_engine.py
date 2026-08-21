from __future__ import annotations

import re
from pathlib import Path


class MissionEngine:
    """Mission decomposition helpers for the visible local computer operator.

    V18 treats a user request as an objective, not as a single click.  The
    class deliberately stays side-effect free.  It only detects compound
    objectives and provides deterministic plans for operations where a strong
    filesystem verification is available.
    """

    ACTION_VERBS = (
        "ac", "aç", "kapat", "bul", "ara", "arastir", "araştır", "gir",
        "tikla", "tıkla", "sec", "seç", "yaz", "kaydet", "olustur", "oluştur",
        "kontrol", "dogrula", "doğrula", "calistir", "çalıştır", "indir", "kur",
        "degistir", "değiştir", "duzelt", "düzelt", "incele", "analiz", "goster",
        "göster", "aktar", "yükle", "yukle", "karsilastir", "karşılaştır",
    )

    @staticmethod
    def norm(text: str) -> str:
        s = (text or "").lower().replace("ı", "i").replace("İ", "i")
        s = s.replace("ğ", "g").replace("ü", "u").replace("ş", "s").replace("ö", "o").replace("ç", "c")
        s = re.sub(r"\s+", " ", s).strip()
        return s

    @classmethod
    def action_hits(cls, prompt: str) -> int:
        p = " " + cls.norm(prompt) + " "
        hits = 0
        for verb in {cls.norm(v) for v in cls.ACTION_VERBS}:
            if re.search(rf"(?:^|\s){re.escape(verb)}(?:\s|$|[.,;!?])", p):
                hits += 1
        return hits

    @classmethod
    def is_actionable(cls, prompt: str) -> bool:
        return cls.action_hits(prompt) >= 1

    @classmethod
    def is_compound(cls, prompt: str) -> bool:
        p = cls.norm(prompt)
        hits = cls.action_hits(prompt)
        separators = sum(p.count(x) for x in (".", ";", " sonra ", " ardindan ", " ve ", " daha sonra ", " sonra da "))
        # V17 required very long prompts before decomposition.  V18 intentionally
        # decomposes even short requests such as "Paint aç, daire çiz ve kaydet".
        return hits >= 3 or (hits >= 2 and separators >= 1)

    @classmethod
    def needs_mission_controller(cls, prompt: str) -> bool:
        p = cls.norm(prompt)
        if not cls.is_actionable(prompt):
            return False
        multi_domain = sum(bool(x) for x in (
            any(k in p for k in ("google", "internet", "web", "site")),
            any(k in p for k in ("dosya", "klasor", "masaustu", "downloads", "indirilen")),
            any(k in p for k in ("ayar", "windows", "mikrofon", "wifi", "bluetooth", "ses")),
            any(k in p for k in ("program", "uygulama", "vscode", "visual studio", "chrome", "obs", "vlc", "steam")),
        ))
        return cls.is_compound(prompt) or multi_domain >= 2

    @staticmethod
    def _extract_folder(prompt: str) -> str:
        raw = re.sub(r"\s+", " ", prompt or "").strip()
        patterns = (
            r"(?i)ad[ıi]n[ıi]\s+([A-Za-z0-9_. -]{1,80}?)\s+koy",
            r"(?i)([A-Za-z0-9_.-]{1,80})\s+(?:ad[ıi]nda|adl[ıi])\s+(?:yeni\s+)?(?:bir\s+)?klas[oö]r",
            r"(?i)([A-Za-z0-9_. -]{1,80}?)\s+(?:ad[ıi]nda|adl[ıi])\s+(?:yeni\s+)?(?:bir\s+)?klas[oö]r",
            r"(?i)klas[oö]r(?:ün|un|in|i|ü|u)?\s+ad[ıi]\s+([A-Za-z0-9_. -]{1,80})",
        )
        for pat in patterns:
            m = re.search(pat, raw)
            if m:
                return m.group(1).strip(" .,:;!?")
        return ""

    @staticmethod
    def _extract_file(prompt: str) -> str:
        raw = re.sub(r"\s+", " ", prompt or "").strip()
        patterns = (
            r"(?i)([A-Za-z0-9_.+-]{1,80}\.(?:py|js|html|css|txt|md|json|csv))\s+ad[ıi]nda\s+(?:bir\s+)?(?:python\s+)?dosya",
            r"(?i)([A-Za-z0-9_.+-]{1,80}\.(?:py|js|html|css|txt|md|json|csv))\s+(?:dosyas[ıi]|dosya)",
            r"(?i)([A-Za-z0-9_.+-]{1,80}\.(?:py|js|html|css|txt|md|json|csv|log|ini|cfg))\s+(?:oluştur|olustur|yarat|aç|ac|yap)",
        )
        for pat in patterns:
            m = re.search(pat, raw)
            if m:
                return m.group(1).strip()
        return ""

    @staticmethod
    def _extract_print_text(prompt: str) -> str:
        raw = prompt or ""
        m = re.search(r'(?is)ekrana\s+["“](.+?)["”]\s+yazd[ıi]r', raw)
        if m:
            return m.group(1).strip()
        for m in re.finditer(r'["“](.{1,300}?)["”]', raw, flags=re.S):
            text = m.group(1).strip()
            if text:
                return text
        return ""


    @staticmethod
    def _extract_file_content(prompt: str) -> str:
        raw = re.sub(r"\s+", " ", prompt or "").strip()
        quoted = re.findall(r'["“](.{1,2000}?)["”]', raw, flags=re.S)
        if quoted:
            return quoted[-1].strip()
        # Scan every "içine ..." start independently. A lookahead is used so
        # the first clause (e.g. "içine test.txt oluştur") cannot swallow the
        # later payload clause ("içine V22.3 ... yaz").
        matches = re.findall(
            r"(?is)(?=(?:içine|icine|içerisine|icerisine|içerisinde|icerisinde)\s+(.{1,1200}?)\s+(?:yaz|ekle|kaydet)(?:\b|[.,;!?]))",
            raw,
        )
        for value in reversed(matches):
            text = value.strip(" .,:;!?")
            # If another payload marker sits inside the capture, keep only the
            # final clause after it.
            parts = re.split(r"(?i)\b(?:içine|icine|içerisine|icerisine)\b", text)
            text = parts[-1].strip(" .,:;!?")
            if text and not re.search(r"(?i)\b(?:oluştur|olustur)\b", text):
                return text[:4000]
        m = re.search(r"(?is)(?:dosyaya|dosyanın içine|dosyanin icine)\s+(.{1,1200}?)\s+(?:yaz|ekle|kaydet)", raw)
        return m.group(1).strip(" .,:;!?")[:4000] if m else ""

    @classmethod
    def visible_text_file_plan(cls, prompt: str) -> list[dict]:
        """Deterministic visible plan for ordinary text-file missions.

        V22.3 could still route a request such as "Desktop'ta X klasörü
        oluştur, test.txt oluştur ve içine ... yaz" into the generic UI agent.
        If Edge happened to be focused, the agent could then mistake Turan's own
        control panel for the target.  Text-file missions now have a closed,
        verifiable Windows path: create folder -> Notepad save -> disk verify.
        """
        p = cls.norm(prompt)
        if not any(x in p for x in ("dosya", ".txt", ".md", ".json", ".csv", "metin")):
            return []
        if not any(x in p for x in ("olustur", "yaz", "ekle", "kaydet")):
            return []
        # Preserve the existing VS Code specialist route when explicitly asked.
        if any(x in p for x in ("visual studio code", "vscode")):
            return []
        filename = cls._extract_file(prompt)
        if not filename:
            return []
        ext = Path(filename).suffix.lower()
        if ext not in {".txt", ".md", ".json", ".csv", ".log", ".ini", ".cfg"}:
            return []
        folder = cls._extract_folder(prompt) or "Turan_Work"
        content = cls._extract_file_content(prompt)
        if not content:
            return []
        root = "desktop" if any(x in p for x in ("masaustu", "desktop")) else "documents"
        rel = str(Path(folder) / filename)
        return [
            {"action": "visible_create_folder", "root": root, "name": folder},
            {"action": "visible_notepad_write_file", "root": root, "folder": folder, "file": filename, "content": content},
            {"action": "verify_text_file", "root": root, "path": rel, "contains": content},
        ]

    @classmethod
    def visible_workspace_plan(cls, prompt: str) -> list[dict]:
        """Strong deterministic plan for a common VS Code file mission.

        This remains intentionally specific because the last step can prove the
        result on disk instead of trusting a screenshot.
        """
        p = cls.norm(prompt)
        if not any(x in p for x in ("visual studio code", "vscode")):
            return []
        if not any(x in p for x in ("dosya", "python", ".py", "kod")):
            return []
        folder = cls._extract_folder(prompt)
        filename = cls._extract_file(prompt)
        if not filename:
            return []
        root = "desktop" if any(x in p for x in ("masaustu", "desktop")) else "documents"
        if not folder:
            folder = "Turan_Work"

        content = ""
        if filename.lower().endswith(".py"):
            msg = cls._extract_print_text(prompt)
            if msg:
                safe = msg.replace("\\", "\\\\").replace('"', '\\"')
                content = f'print("{safe}")\n'
        if not content:
            content = "# Turan visible mission\n"

        rel = str(Path(folder) / filename)
        return [
            {"action": "visible_create_folder", "root": root, "name": folder},
            {"action": "open_app", "name": "Visual Studio Code"},
            {"action": "visible_vscode_write_file", "root": root, "folder": folder, "file": filename, "content": content},
            {"action": "verify_text_file", "root": root, "path": rel, "contains": cls._extract_print_text(prompt)},
        ]

    @classmethod
    def fallback_clauses(cls, prompt: str) -> list[str]:
        raw = re.sub(r"\s+", " ", prompt or "").strip()
        parts = re.split(r"(?i)(?:[.;]+|\bsonra\b|\bard[ıi]ndan\b|\bdaha sonra\b|\bsonra da\b)", raw)
        out: list[str] = []
        for part in parts:
            part = part.strip(" ,")
            if len(part) < 4:
                continue
            # Preserve "ve" inside ordinary phrases; split only when both sides
            # look actionable, which avoids shredding app/product names.
            candidates = [part]
            m = re.search(r"(?i)\s+ve\s+", part)
            if m:
                left, right = part[:m.start()].strip(), part[m.end():].strip()
                if cls.is_actionable(left) and cls.is_actionable(right):
                    candidates = [left, right]
            for item in candidates:
                if item and item not in out:
                    out.append(item)
        return out[:14]

    @staticmethod
    def goal_with_success(goal: str, success: str = "") -> str:
        goal = re.sub(r"\s+", " ", str(goal or "")).strip()
        success = re.sub(r"\s+", " ", str(success or "")).strip()
        if success and success.lower() not in goal.lower():
            return f"{goal}. Başarı ölçütü: {success}. Hedef doğrulanmadan tamamlandı deme."
        return goal
