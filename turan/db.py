from __future__ import annotations

import sqlite3
import threading
from pathlib import Path


SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS tasks(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  prompt TEXT NOT NULL,
  project TEXT,
  status TEXT NOT NULL,
  phase TEXT,
  route TEXT,
  model TEXT,
  plan_json TEXT,
  review_json TEXT,
  result TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS steps(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id INTEGER NOT NULL,
  step_no INTEGER NOT NULL,
  action TEXT NOT NULL,
  detail TEXT,
  status TEXT NOT NULL,
  output TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_steps_task ON steps(task_id, step_no);
CREATE TABLE IF NOT EXISTS memories(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project TEXT,
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  content TEXT NOT NULL,
  tags TEXT,
  importance INTEGER NOT NULL DEFAULT 50,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_mem_project ON memories(project, importance);
CREATE TABLE IF NOT EXISTS approvals(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id INTEGER,
  kind TEXT NOT NULL,
  payload TEXT,
  status TEXT NOT NULL DEFAULT 'pending',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
"""


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        con = self.connect()
        try:
            con.executescript(SCHEMA)
            con.execute("UPDATE tasks SET status='interrupted', phase='resume' WHERE status IN ('running','queued','reviewing')")
            con.commit()
        finally:
            con.close()

    def connect(self):
        con = sqlite3.connect(self.path, timeout=20, check_same_thread=False)
        con.row_factory = sqlite3.Row
        return con

    def execute(self, sql: str, params=()):
        with self._lock:
            con = self.connect()
            try:
                cur = con.execute(sql, params)
                last = cur.lastrowid
                con.commit()
                return last
            finally:
                con.close()

    def query(self, sql: str, params=()) -> list[dict]:
        with self._lock:
            con = self.connect()
            try:
                return [dict(r) for r in con.execute(sql, params).fetchall()]
            finally:
                con.close()

    def one(self, sql: str, params=()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None
