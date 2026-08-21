from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path

from turan.audit import AuditLog
from turan.config import Settings
from turan.llm import FakeLLM
from turan.task_engine import TaskEngine
from tests.test_core import VALID_HTML, VALID_CSS, VALID_JS, PROMPT


class TaskEngineIntegration(unittest.TestCase):
    def test_planner_executor_reviewer_end_to_end(self):
        home=Path(tempfile.mkdtemp(prefix='turan_engine_'))
        settings=Settings(home)
        settings.set('security.approval_for_overwrite',False)
        plan={"project":"integration_demo","goal":PROMPT,"project_type":"web","steps":["build","validate","review"],"deliverables":["index.html","style.css","app.js"],"acceptance":["quality>=90"],"memory_candidates":[{"kind":"decision","title":"Tema","content":"Turkuaz koyu tema","importance":75}]}
        scripted=[
            plan,
            {"action":"write_file","path":"integration_demo/index.html","content":VALID_HTML},
            {"action":"write_file","path":"integration_demo/style.css","content":VALID_CSS},
            {"action":"write_file","path":"integration_demo/app.js","content":VALID_JS},
            {"decision":"approve","score":95,"issues":[],"summary":"İstekler karşılandı."},
        ]
        llm=FakeLLM(scripted)
        audit=AuditLog(settings.paths.logs/'audit.jsonl')
        engine=TaskEngine(settings,llm,audit)
        # Avoid consuming FakeLLM via optional screenshot vision review.
        engine.visual.llm=None
        # The deterministic web pipeline must combine the just-collected
        # structure/visual/functional evidence instead of launching all
        # validators a second time from QualityGate.validate.
        def redundant_quality_validate(*args, **kwargs):
            raise AssertionError("quality gate redundantly relaunched validators")
        engine.quality.validate = redundant_quality_validate
        tid=engine.create_task(PROMPT)
        self.assertTrue(engine.wait_task(tid, timeout=20), "Task worker did not fully return")
        row=engine.task(tid)
        self.assertIsNotNone(row)
        self.assertEqual(row['status'],'completed',row)
        self.assertIn('tamamlandı',row['result'])
        self.assertTrue((settings.workspace/'integration_demo'/'index.html').exists())
        self.assertTrue((settings.workspace/'integration_demo'/'.turan'/'FINAL_REPORT.md').exists())
        self.assertGreaterEqual(engine.memory.stats()['total'],2)
        actions=[s['action'] for s in row['steps']]
        self.assertIn('planner',actions);self.assertIn('reviewer',actions);self.assertIn('validate_quality',actions)


if __name__=='__main__':unittest.main()
