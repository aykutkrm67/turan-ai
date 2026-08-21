from __future__ import annotations

import difflib
import re
from typing import Any


class AutonomyResolver:
    """Pure helpers for visible user-session autonomy.

    This module never performs input itself. It only turns a natural-language
    goal plus UI Automation control metadata into conservative target/state
    decisions. Critical actions are still gated by DesktopOperator policy.
    """

    STOP = {
        "bilgisayar", "bilgisayarimda", "bilgisayarımda", "windows", "ayarlar", "ayar",
        "bolumunden", "bölümünden", "tekrar", "lutfen", "lütfen", "bana", "sonra",
        "gerekirse", "istiyorum", "istediğim", "istedigim", "kontrol", "et", "ve", "ile",
        "bir", "bu", "su", "şu", "icin", "için", "olarak", "ac", "aç", "kapat", "aktif",
        "pasif", "etkinlestir", "etkinleştir", "devre", "disi", "dışı", "degistir", "değiştir",
        "duzelt", "düzelt", "tikla", "tıkla", "sec", "seç", "bul", "ara", "gir", "goster",
        "göster", "yap", "uygula", "acik", "açık", "kapali", "kapalı", "olsun", "hale",
    }

    INTERACTIVE_TYPES = {
        "Button", "CheckBox", "RadioButton", "ToggleSwitch", "Switch", "Hyperlink", "ListItem",
        "TabItem", "MenuItem", "Edit", "ComboBox", "TreeItem", "Slider", "Spinner", "DataItem",
    }

    @staticmethod
    def norm(text: str) -> str:
        s = (text or "").lower().replace("İ", "i").replace("ı", "i")
        s = s.replace("ğ", "g").replace("ü", "u").replace("ş", "s").replace("ö", "o").replace("ç", "c")
        s = re.sub(r"[^a-z0-9+#._ -]+", " ", s)
        return re.sub(r"\s+", " ", s).strip()

    @classmethod
    def tokens(cls, text: str) -> list[str]:
        out = []
        for tok in cls.norm(text).split():
            if len(tok) < 3 or tok in {cls.norm(x) for x in cls.STOP}:
                continue
            if tok not in out:
                out.append(tok)
        return out[:16]

    @classmethod
    def desired_state(cls, goal: str) -> bool | None:
        p = f" {cls.norm(goal)} "
        off_terms = (
            " kapat ", " kapatsana ", " kapatir misin ", " kapatirmisin ", " kapali ", " pasif ",
            " devre disi ", " devredisi ", " disable ", " off ", " engelle ", " izin verme ",
            " erisimi kapat ", " erisimini kapat ",
        )
        on_terms = (
            " ac ", " acar misin ", " acarmisin ", " acsana ", " acik ", " aktif ",
            " etkinlestir ", " enable ", " on ", " izin ver ", " erisimi ac ",
            " erisimini ac ", " kullanima ac ",
        )
        if any(x in p for x in off_terms):
            return False
        if any(x in p for x in on_terms):
            return True
        return None

    @classmethod
    def control_text(cls, control: dict[str, Any]) -> str:
        fields = [
            control.get("name", ""), control.get("type", ""), control.get("automation_id", ""),
            control.get("help_text", ""), control.get("class_name", ""), control.get("value", ""),
        ]
        return " ".join(str(x or "") for x in fields)

    @classmethod
    def score_control(cls, goal: str, control: dict[str, Any], target_hint: str = "") -> float:
        label = cls.norm(cls.control_text(control))
        if not label:
            return -999.0
        goal_n = cls.norm(goal)
        hint_n = cls.norm(target_hint)
        goal_tokens = cls.tokens(goal)
        hint_tokens = cls.tokens(target_hint)
        score = 0.0
        name = cls.norm(str(control.get("name") or ""))
        ctype = str(control.get("type") or "")

        if hint_n:
            if hint_n == name:
                score += 180
            elif hint_n in label or name in hint_n:
                score += 110
            score += sum(24 for t in hint_tokens if t in label)
            score += 45 * difflib.SequenceMatcher(None, hint_n, name or label).ratio()

        # Goal tokens are weaker than an explicit target hint, but enough to
        # recover when the model omitted control_id.
        score += sum(17 for t in goal_tokens if t in label)
        if goal_n and name:
            if name in goal_n:
                score += 35
            score += 25 * difflib.SequenceMatcher(None, goal_n[:120], name[:120]).ratio()

        if ctype in cls.INTERACTIVE_TYPES:
            score += 12
        state = control.get("state") or {}
        if "toggle_state" in state:
            score += 24
        if "selected" in state:
            score += 7
        if state.get("enabled") is False:
            score -= 80
        if ctype in {"Text", "Document", "Pane", "Group"}:
            score -= 7
        return score

    @classmethod
    def resolve_control(cls, goal: str, controls: list[dict[str, Any]], decision: dict[str, Any] | None = None) -> dict[str, Any] | None:
        decision = decision or {}
        cid = decision.get("control_id", None)
        try:
            if cid is not None and str(cid).strip() != "":
                wanted = int(cid)
                row = next((c for c in controls if int(c.get("id", -1)) == wanted), None)
                if row is not None:
                    return row
        except Exception:
            pass

        hint = str(decision.get("target") or decision.get("control") or decision.get("label") or decision.get("reason") or "")
        ranked = sorted(
            ((cls.score_control(goal, c, hint), c) for c in controls),
            key=lambda pair: pair[0], reverse=True,
        )
        if not ranked:
            return None
        score, row = ranked[0]
        threshold = 48.0 if hint else 42.0
        return row if score >= threshold else None

    @classmethod
    def direct_toggle_candidate(cls, goal: str, controls: list[dict[str, Any]]) -> dict[str, Any] | None:
        desired = cls.desired_state(goal)
        if desired is None:
            return None
        candidates = []
        for c in controls:
            state = c.get("state") or {}
            if "toggle_state" not in state:
                continue
            score = cls.score_control(goal, c, "")
            if score >= 42:
                candidates.append((score, c))
        if not candidates:
            return None
        candidates.sort(key=lambda pair: pair[0], reverse=True)
        row = dict(candidates[0][1])
        state = row.get("state") or {}
        current = bool(int(state.get("toggle_state", 0)))
        row["desired_state"] = desired
        row["current_state"] = current
        row["already_satisfied"] = current == desired
        row["match_score"] = round(float(candidates[0][0]), 2)
        return row

    @classmethod
    def deterministic_goal_evidence(cls, goal: str, controls: list[dict[str, Any]]) -> dict[str, Any] | None:
        cand = cls.direct_toggle_candidate(goal, controls)
        if cand and cand.get("already_satisfied"):
            return {
                "satisfied": True,
                "confidence": 99,
                "reason": f"UI Automation toggle durumu hedefle eşleşiyor: {cand.get('name')}",
                "next_goal": "",
                "evidence": cand,
                "mode": "deterministic_toggle_gate",
            }
        return None
