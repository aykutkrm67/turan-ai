from __future__ import annotations

import json
import re
import time
from collections import Counter
from pathlib import Path

from .db import Database


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def tokens(text: str) -> set[str]:
    return {x for x in re.findall(r"[a-zA-Z0-9_çğıöşüÇĞİÖŞÜ]+", (text or "").lower()) if len(x) >= 3}


class MemoryStore:
    def __init__(self, db: Database):
        self.db = db

    def remember(self, project: str, kind: str, title: str, content: str, tags=None, importance: int = 50) -> int:
        ts = now()
        return self.db.execute(
            "INSERT INTO memories(project,kind,title,content,tags,importance,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (project or "default", kind or "note", title[:180], content[:12000], json.dumps(tags or [], ensure_ascii=False), max(0, min(100, int(importance))), ts, ts),
        )

    def recall(self, query: str, project: str | None = None, limit: int = 8) -> list[dict]:
        if project:
            rows = self.db.query("SELECT * FROM memories WHERE project=? ORDER BY importance DESC, id DESC LIMIT 120", (project,))
        else:
            rows = self.db.query("SELECT * FROM memories ORDER BY importance DESC, id DESC LIMIT 180")
        q = tokens(query)
        scored = []
        for r in rows:
            rt = tokens(" ".join([r.get("title", ""), r.get("content", ""), r.get("tags", "")]))
            overlap = len(q & rt)
            score = overlap * 10 + int(r.get("importance", 50)) / 10
            if overlap or not q:
                scored.append((score, r))
        scored.sort(key=lambda x: (x[0], x[1].get("id", 0)), reverse=True)
        return [r for _, r in scored[:limit]]

    def stats(self) -> dict:
        total = self.db.one("SELECT COUNT(*) c FROM memories") or {"c": 0}
        by_kind = self.db.query("SELECT kind,COUNT(*) c FROM memories GROUP BY kind ORDER BY c DESC")
        return {"total": int(total["c"]), "by_kind": by_kind}

    def compact(self, max_notes: int = 500) -> dict:
        total = int((self.db.one("SELECT COUNT(*) c FROM memories") or {"c":0})["c"])
        if total <= max_notes:
            return {"removed": 0, "remaining": total}
        # Keep high-importance and recent notes; delete only low importance overflow.
        remove = total - max_notes
        ids = self.db.query("SELECT id FROM memories WHERE importance < 35 ORDER BY id ASC LIMIT ?", (remove,))
        for r in ids:
            self.db.execute("DELETE FROM memories WHERE id=?", (r["id"],))
        remaining = int((self.db.one("SELECT COUNT(*) c FROM memories") or {"c":0})["c"])
        return {"removed": len(ids), "remaining": remaining}
