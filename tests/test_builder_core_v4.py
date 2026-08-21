from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from turan.builder_core import BuilderCore, RequirementContract
from turan.validators import FunctionalValidator, WebValidator


class RepeatLLM:
    def __init__(self, files):
        self.files = files
    def chat(self, *args, **kwargs):
        return json.dumps({"files": self.files}, ensure_ascii=False)
    def parse_json(self, text):
        return json.loads(text)


class BuilderCoreV4Tests(unittest.TestCase):
    PROMPT = (
        "Profesyonel Türkçe proje ve görev yönetim web uygulaması oluştur. "
        "Görev ekle, görev sil, Bekliyor / Devam Ediyor / Tamamlandı durumları, "
        "öncelik, arama, localStorage, modern istatistik kartları ve responsive mobil tasarım olsun."
    )

    def test_requirement_contract_detects_recurring_requirements(self):
        c = RequirementContract.from_prompt(self.PROMPT)
        self.assertTrue(c.responsive)
        self.assertTrue(c.local_storage)
        self.assertTrue(c.search)
        self.assertTrue(c.task_add)
        self.assertTrue(c.task_delete)
        self.assertTrue(c.stats_cards)
        self.assertTrue(c.statuses)
        self.assertTrue(c.priority)

    def test_requirement_contract_does_not_invent_responsive(self):
        c = RequirementContract.from_prompt("Basit bir HTML sayfası oluştur")
        self.assertFalse(c.responsive)
        self.assertFalse(c.local_storage)
        self.assertFalse(c.task_add)

    def test_deterministic_task_manager_fallback_passes_web_and_functional(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "project"
            root.mkdir()
            files = BuilderCore._task_manager_fallback()
            BuilderCore._normalize_root(root, files)
            w = WebValidator().validate(root, self.PROMPT)
            f = FunctionalValidator().validate(root, self.PROMPT)
            self.assertTrue(w["pass"], w)
            self.assertTrue(f["pass"], f)
            self.assertIn("@media", (root / "styles.css").read_text(encoding="utf-8"))
            self.assertIn("localStorage", (root / "app.js").read_text(encoding="utf-8"))

    def test_preflight_breaks_same_bad_draft_cycle_with_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "project"
            root.mkdir()
            bad = {
                "html": "<html><head><link rel='stylesheet' href='styles.css'></head><body><h1>Görevler</h1><script src='app.js'></script></body></html>",
                "css": "body{background:#111;color:white}",
                "js": "const tasks=[];",
            }
            BuilderCore._normalize_root(root, bad)
            engine = BuilderCore(RepeatLLM(bad), max_attempts=1)
            result = engine.preflight(root, self.PROMPT)
            self.assertTrue(result["success"], result)
            self.assertEqual(result["mode"], "deterministic_task_manager")
            self.assertTrue(result["final"]["web"]["pass"], result)
            self.assertTrue(result["final"]["functional"]["pass"], result)

    def test_split_asset_layout_is_normalized_to_canonical_root(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "project"
            (root / "src" / "css").mkdir(parents=True)
            (root / "src" / "js").mkdir(parents=True)
            (root / "index.html").write_text("<html><link rel='stylesheet' href='styles.css'><body><form><input><button>Görev Ekle</button></form><script src='app.js'></script></body></html>", encoding="utf-8")
            (root / "src" / "css" / "styles.css").write_text("@media(max-width:600px){body{margin:0}}", encoding="utf-8")
            (root / "src" / "js" / "app.js").write_text("document.querySelector('button').addEventListener('click',()=>{}); localStorage.setItem('x','1');", encoding="utf-8")
            found = BuilderCore._find_files(root)
            contents = BuilderCore._read(found)
            BuilderCore._normalize_root(root, contents)
            self.assertTrue((root / "styles.css").exists())
            self.assertTrue((root / "app.js").exists())


if __name__ == "__main__":
    unittest.main()
