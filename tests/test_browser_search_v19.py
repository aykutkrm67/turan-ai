from __future__ import annotations
import unittest
from turan.browser_agent import BrowserAgent

class BrowserSearchV19Tests(unittest.TestCase):
    def test_html_and_lite_result_parsers(self):
        html_doc='<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fdocs.python.org%2F3%2F">Python Docs</a>'
        rows=BrowserAgent._parse_search_html(html_doc,5)
        self.assertEqual(rows[0].url,'https://docs.python.org/3/')
        lite_doc='<a rel="nofollow" href="https://example.com/docs">Example Docs</a>'
        rows=BrowserAgent._parse_search_html(lite_doc,5)
        self.assertEqual(rows[0].url,'https://example.com/docs')

if __name__=='__main__': unittest.main()
