from __future__ import annotations

import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from turan.control_room import Handler, TuranHTTPServer
from turan.db import Database


class _Settings:
    def __init__(self, root: Path):
        self.home = root
        self.workspace = root / 'workspace'
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.paths = type('P', (), {
            'assets': root / 'assets',
            'logs': root / 'logs',
        })()
        self.paths.logs.mkdir(parents=True, exist_ok=True)
        self._d = {
            'version': 'TEST-V22.3.1',
            'models': {}, 'performance': {'mode': 'auto'}, 'features': {},
            'security': {}, 'quality.threshold': 90,
        }
    def get(self, key, default=None):
        if key == 'quality.threshold': return 90
        return self._d.get(key, default)


class _Memory:
    def stats(self): return {'total': 0, 'by_kind': []}
    def recall(self, *a, **k): return []


class _Engine:
    def __init__(self):
        self.memory = _Memory()
        self.v20 = type('V20', (), {'status': lambda self: {}})()
    def list_task_summaries(self, limit=100):
        huge = 'X' * 500_000
        # The summary API intentionally does not include huge payloads.
        return [
            {'id': 2, 'prompt': 'ikinci görev', 'project': 'p2', 'status': 'running', 'phase': 'desktop_operator', 'route': 'fast', 'model': 'qwen3:4b', 'error': None, 'created_at': '', 'updated_at': ''},
            {'id': 1, 'prompt': 'ilk görev', 'project': 'p1', 'status': 'completed', 'phase': 'completed', 'route': 'fast', 'model': 'qwen3:4b', 'error': None, 'created_at': '', 'updated_at': ''},
        ]
    def task(self, tid): return {'id': tid, 'status': 'running', 'steps': []}


class _LLM:
    def status(self, refresh=False): return {'installed_count': 5}


class _Runtime:
    def __init__(self, root: Path):
        self.settings = _Settings(root)
        self.engine = _Engine()
        self.llm = _LLM()
    def health(self): return {'version': 'TEST-V22.3.1', 'cpu': 1, 'ram': 2, 'kill_switch': False}


class V2231PanelStabilityTests(unittest.TestCase):
    def test_task_summary_query_drops_large_blobs(self):
        with tempfile.TemporaryDirectory() as td:
            db = Database(Path(td) / 'turan.db')
            huge = 'Z' * 250_000
            tid = db.execute(
                "INSERT INTO tasks(prompt,status,phase,route,model,plan_json,review_json,result,error,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                ('demo', 'running', 'x', 'fast', 'm', huge, huge, huge, None, '', ''),
            )
            # Reuse the production implementation without constructing the full engine.
            from turan.task_engine import TaskEngine
            obj = object.__new__(TaskEngine); obj.db = db
            rows = obj.list_task_summaries(10)
            self.assertEqual(rows[0]['id'], tid)
            self.assertNotIn('plan_json', rows[0])
            self.assertNotIn('review_json', rows[0])
            self.assertNotIn('result', rows[0])

    def test_panel_prevents_overlapping_refreshes_and_has_fetch_timeout(self):
        html = (Path(__file__).resolve().parents[1] / 'assets' / 'control_room_v4.html').read_text(encoding='utf-8')
        self.assertIn('let refreshBusy=false', html)
        self.assertIn('if(refreshBusy)return', html)
        self.assertIn('AbortController', html)
        self.assertIn("setTimeout(()=>ctl.abort(),8000)", html)
        self.assertIn("if(!document.hidden)refresh()", html)
        self.assertIn('2500', html)

    def test_http_server_queue_and_daemon_threads_are_hardened(self):
        self.assertTrue(TuranHTTPServer.daemon_threads)
        self.assertGreaterEqual(TuranHTTPServer.request_queue_size, 32)

    def test_dashboard_stays_reachable_with_two_tasks_and_request_burst(self):
        with tempfile.TemporaryDirectory() as td:
            Handler.runtime = _Runtime(Path(td))
            server = TuranHTTPServer(('127.0.0.1', 0), Handler)
            th = threading.Thread(target=server.serve_forever, daemon=True)
            th.start()
            port = server.server_address[1]
            results = []
            lock = threading.Lock()
            def one():
                try:
                    c = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
                    c.request('GET', '/api/dashboard')
                    r = c.getresponse(); body = r.read(); c.close()
                    obj = json.loads(body.decode('utf-8'))
                    ok = r.status == 200 and len(obj.get('tasks', [])) == 2 and 'plan_json' not in obj['tasks'][0]
                except Exception:
                    ok = False
                with lock: results.append(ok)
            workers = [threading.Thread(target=one) for _ in range(24)]
            for w in workers: w.start()
            for w in workers: w.join(5)
            server.shutdown(); server.server_close(); th.join(3)
            self.assertEqual(len(results), 24)
            self.assertTrue(all(results), results)


if __name__ == '__main__':
    unittest.main()
