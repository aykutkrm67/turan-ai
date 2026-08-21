from __future__ import annotations

import json
import time
from pathlib import Path


def stamp():
    return time.strftime("%Y-%m-%d %H:%M:%S")


class ProjectJournal:
    def __init__(self, project_dir: Path):
        self.root = Path(project_dir) / ".turan"
        self.root.mkdir(parents=True, exist_ok=True)
        self.plan_file = self.root / "plan.json"
        self.journal_file = self.root / "journal.jsonl"
        self.report_file = self.root / "FINAL_REPORT.md"

    def start(self, goal: str, plan: dict):
        data = {"goal": goal, "plan": plan, "phases": {"plan":"completed","build":"pending","verify":"pending","refine":"pending","final_review":"pending"}, "updated_at": stamp()}
        self.plan_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        self.event("plan", data)
        return data

    def phase(self, name: str, status: str, summary: str = ""):
        data = json.loads(self.plan_file.read_text(encoding="utf-8")) if self.plan_file.exists() else {"phases":{}}
        data.setdefault("phases", {})[name] = status
        data["updated_at"] = stamp()
        self.plan_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        self.event("phase", {"name": name, "status": status, "summary": summary})

    def event(self, kind: str, payload: dict):
        with self.journal_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": stamp(), "kind": kind, "payload": payload}, ensure_ascii=False, default=str) + "\n")

    def report(self, summary: str, validation: dict, review: dict, files: list[str]):
        lines = ["# Turan Project Final Report", "", f"Generated: {stamp()}", "", "## Summary", summary, "", "## Validation", "```json", json.dumps(validation, ensure_ascii=False, indent=2), "```", "", "## Reviewer", "```json", json.dumps(review, ensure_ascii=False, indent=2), "```", "", "## Files"]
        lines += [f"- {x}" for x in files]
        self.report_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.phase("final_review", "completed", summary)
        return self.report_file
