from __future__ import annotations
import tempfile
import unittest
from pathlib import Path

from turan.validators import VisualValidator, FunctionalValidator
from tests.test_core import VALID_HTML, VALID_CSS, VALID_JS, PROMPT


class RealBrowserRegression(unittest.TestCase):
    def test_real_browser_visual_and_functional(self):
        root=Path(tempfile.mkdtemp(prefix="turan_real_browser_"))
        (root/"index.html").write_text(VALID_HTML,encoding="utf-8")
        (root/"style.css").write_text(VALID_CSS,encoding="utf-8")
        (root/"app.js").write_text(VALID_JS,encoding="utf-8")

        visual=VisualValidator(llm=None).validate(root,PROMPT)
        functional=FunctionalValidator().validate(root,PROMPT)

        self.assertEqual(visual.get("mode"),"browser",visual)
        self.assertTrue(visual["pass"],visual)
        self.assertEqual(functional.get("mode"),"browser",functional)
        self.assertTrue(functional["pass"],functional)
        self.assertTrue(any("localStorage" in x for x in functional.get("evidence",[])),functional)


if __name__=="__main__":
    unittest.main()
