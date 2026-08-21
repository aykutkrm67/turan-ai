from __future__ import annotations

import json
import secrets
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .runtime import Runtime


FALLBACK_HTML = "<!doctype html><meta charset='utf-8'><title>Turan AI</title><body style='background:#071017;color:#eaf7fa;font:16px Segoe UI;padding:30px'><h1>Turan AI Command Center</h1><p>Panel asset bulunamadı. Core self-test çalıştır.</p></body>"


class Handler(BaseHTTPRequestHandler):
    runtime: Runtime = None

    def _remote_enabled(self):
        r = self.runtime
        return bool(r.settings.get("control_room.remote_enabled", False) or r.settings.get("features.remote.enabled", False))

    def _authorized(self):
        if not self._remote_enabled():
            return self.client_address[0] in {"127.0.0.1", "::1"}
        token = str(self.runtime.settings.get("control_room.token", "") or "")
        p = urlparse(self.path)
        provided = (parse_qs(p.query).get("token") or [""])[0]
        if not provided:
            provided = self.headers.get("X-Turan-Token", "")
        if not provided:
            cookie = self.headers.get("Cookie", "")
            for part in cookie.split(";"):
                k, sep, v = part.strip().partition("=")
                if sep and k == "turan_token":
                    provided = v
                    break
        return bool(token and secrets.compare_digest(str(provided), token))

    def log_message(self, fmt, *args):
        return

    def _json(self, obj, status=200):
        raw = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _body(self):
        n = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    def _panel_html(self) -> bytes:
        p = self.runtime.settings.paths.assets / "control_room_v4.html"
        text = p.read_text(encoding="utf-8") if p.exists() else FALLBACK_HTML
        return text.encode("utf-8")

    def _audit_tail(self, limit: int) -> list[dict]:
        path = self.runtime.settings.paths.logs / "audit.jsonl"
        if not path.exists():
            return []
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-max(1, min(300, limit)):]
            out = []
            for line in lines:
                try:
                    obj = json.loads(line)
                    out.append(obj if isinstance(obj, dict) else {"event": "raw", "value": obj})
                except Exception:
                    out.append({"event": "raw", "value": line[:2000]})
            return list(reversed(out))
        except Exception:
            return []

    def do_GET(self):
        p = urlparse(self.path)
        if not self._authorized():
            self._json({"error": "unauthorized"}, 401)
            return
        if p.path == "/":
            raw = self._panel_html()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            if self._remote_enabled() and parse_qs(p.query).get("token"):
                self.send_header("Set-Cookie", "turan_token=" + parse_qs(p.query)["token"][0] + "; HttpOnly; SameSite=Strict")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        try:
            r = self.runtime
            if p.path == "/api/dashboard":
                s = r.settings
                tasks = r.engine.list_task_summaries(100) if hasattr(r.engine, "list_task_summaries") else r.engine.list_tasks(100)
                features = {k: bool(v.get("enabled", False)) for k, v in s.get("features", {}).items() if isinstance(v, dict)}
                status_counts = {}
                for t in tasks:
                    status_counts[t.get("status", "unknown")] = status_counts.get(t.get("status", "unknown"), 0) + 1
                self._json({
                    "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "version": s.get("version"),
                    "health": r.health(),
                    "quality": s.get("quality.threshold", 90),
                    "models": s.get("models", {}),
                    "performance": s.get("performance", {}),
                    "brain": r.llm.status(refresh=False) if hasattr(r.llm, "status") else {},
                    "features": features,
                    "security": s.get("security", {}),
                    "memory": r.engine.memory.stats(),
                    "tasks": tasks,
                    "status_counts": status_counts,
                    "workspace": str(s.workspace),
                    "v20": r.engine.v20.status() if hasattr(r.engine, "v20") else {},
                })
                return
            if p.path == "/api/task":
                q = parse_qs(p.query)
                tid = int(q.get("id", ["0"])[0])
                compact = str((q.get("compact") or ["0"])[0]).lower() in {"1","true","yes"}
                obj = r.engine.task_compact(tid) if compact and hasattr(r.engine, "task_compact") else r.engine.task(tid)
                self._json(obj or {"error": "not found"}, 200 if obj else 404)
                return
            if p.path == "/api/memory":
                q = parse_qs(p.query)
                limit = max(1, min(100, int(q.get("limit", ["40"])[0])))
                project = (q.get("project") or [None])[0]
                self._json({"items": r.engine.memory.recall("", project=project, limit=limit)})
                return
            if p.path == "/api/logs":
                q = parse_qs(p.query)
                limit = max(1, min(300, int(q.get("limit", ["80"])[0])))
                self._json({"items": self._audit_tail(limit)})
                return
            if p.path == "/api/v20":
                self._json(r.engine.v20.status() if hasattr(r.engine, "v20") else {"error": "V20 core unavailable"})
                return
            if p.path == "/api/models":
                self._json(r.llm.status(refresh=True) if hasattr(r.llm, "status") else {"error": "Brain switch unavailable"})
                return
            self._json({"error": "not found"}, 404)
        except Exception as e:
            self._json({"error": str(e)}, 500)

    def do_POST(self):
        if not self._authorized():
            self._json({"error": "unauthorized"}, 401)
            return
        try:
            body = self._body()
            r = self.runtime
            if self.path == "/api/task":
                if (r.settings.home / "KILL_SWITCH").exists():
                    raise RuntimeError("Kill-switch aktif.")
                tid = r.engine.create_task(str(body.get("prompt", "")))
                self._json({"ok": True, "task_id": tid})
                return
            if self.path == "/api/approve":
                r.engine.approve(int(body.get("task_id")), bool(body.get("approved")))
                self._json({"ok": True})
                return
            if self.path == "/api/resume":
                r.engine.resume_task(int(body.get("task_id")))
                self._json({"ok": True})
                return
            if self.path == "/api/cancel":
                r.engine.cancel_task(int(body.get("task_id")))
                self._json({"ok": True})
                return
            if self.path == "/api/kill":
                f = r.settings.home / "KILL_SWITCH"
                if f.exists():
                    f.unlink()
                else:
                    f.write_text("TURAN KILL SWITCH\n", encoding="utf-8")
                self._json({"ok": True, "active": f.exists()})
                return
            if self.path == "/api/brain":
                if not hasattr(r.llm, "set_brain"):
                    raise RuntimeError("Brain switch bu LLM üzerinde kullanılamıyor.")
                model = str(body.get("model", "") or "").strip()
                selected = r.llm.set_brain(model, persist=True)
                self._json({"ok": True, "model": selected, "brain": r.llm.status(refresh=False)})
                return
            if self.path == "/api/model":
                if not hasattr(r.llm, "switch_route_model"):
                    raise RuntimeError("Model route switch kullanılamıyor.")
                route = str(body.get("route", "") or "").strip().lower()
                model = str(body.get("model", "") or "").strip()
                selected = r.llm.switch_route_model(route, model, persist=True)
                self._json({"ok": True, "route": route, "model": selected, "brain": r.llm.status(refresh=False)})
                return
            if self.path == "/api/brain/assign":
                if not hasattr(r.llm, "assign_recommended_roles"):
                    raise RuntimeError("Multi-Brain otomatik rol dağıtımı kullanılamıyor.")
                mapping = r.llm.assign_recommended_roles(persist=True)
                self._json({"ok": True, "mapping": mapping, "brain": r.llm.status(refresh=False)})
                return
            if self.path == "/api/brain/auto":
                if not hasattr(r.llm, "set_auto_brain_switch"):
                    raise RuntimeError("Auto brain switch kullanılamıyor.")
                enabled = bool(body.get("enabled", True))
                value = r.llm.set_auto_brain_switch(enabled, persist=True)
                self._json({"ok": True, "enabled": value, "brain": r.llm.status(refresh=False)})
                return
            if self.path == "/api/brain/reset-runtime":
                if hasattr(r.llm, "reset_runtime_overrides"):
                    r.llm.reset_runtime_overrides()
                self._json({"ok": True, "brain": r.llm.status(refresh=False) if hasattr(r.llm, "status") else {}})
                return
            if self.path == "/api/performance":
                mode = str(body.get("mode", "auto") or "auto").lower()
                if mode not in {"auto", "fast", "smart"}:
                    raise ValueError("Geçersiz performans modu.")
                r.settings.set("performance.mode", mode)
                # Apply immediately for the current Ollama wrapper.
                if hasattr(r.llm, "mode"):
                    r.llm.mode = mode
                self._json({"ok": True, "mode": mode})
                return
            if self.path == "/api/backup":
                self._json({"ok": True, "path": str(r.engine.backup.snapshot("control_room"))})
                return
            if self.path == "/api/selftest":
                import subprocess
                cp = subprocess.run(
                    [sys.executable, "-m", "unittest", "discover", "-s", str(r.settings.home / "tests"), "-v"],
                    cwd=str(r.settings.home), capture_output=True, text=True, timeout=180, shell=False,
                )
                self._json({"ok": cp.returncode == 0, "output": ((cp.stdout or "") + "\n" + (cp.stderr or ""))[-30000:]}, 200 if cp.returncode == 0 else 500)
                return
            self._json({"error": "not found"}, 404)
        except Exception as e:
            self._json({"error": str(e)}, 500)


class TuranHTTPServer(ThreadingHTTPServer):
    # The browser polls while task workers are busy. Keep request handling
    # independent and give short bursts enough queue room instead of dropping
    # the second-task refresh with a browser-level "Failed to fetch".
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64


def serve(home=None, open_browser=True):
    rt = Runtime(home)
    Handler.runtime = rt
    s = rt.settings
    remote = bool(s.get("control_room.remote_enabled", False) or s.get("features.remote.enabled", False))
    if remote and not s.get("control_room.token", ""):
        s.set("control_room.token", secrets.token_urlsafe(32))
    host = "0.0.0.0" if remote else str(s.get("control_room.host", "127.0.0.1"))
    port = int(s.get("control_room.port", 8765))
    server = TuranHTTPServer((host, port), Handler)
    url = f"http://127.0.0.1:{port}/"
    if open_browser:
        threading.Timer(0.7, lambda: webbrowser.open(url)).start()
    print(f"TURAN AI Command Center: {url}")
    print(f"Home: {s.home}")
    print("CTRL+C ile kapat.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    serve()
