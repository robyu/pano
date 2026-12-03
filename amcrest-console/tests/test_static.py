import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import mask

ROOT = Path(__file__).resolve().parents[1]
APP_JS = ROOT / "static" / "app.js"
INDEX_HTML = ROOT / "static" / "index.html"

GET_BY_ID_RE = re.compile(
    r"getElementById\(\s*[\"']([^\"']+)[\"']\s*\)"
)
HTML_ID_RE = re.compile(r"\bid=\"([^\"]+)\"")
VIEWBOX_RE = re.compile(r'viewBox="0 0 (\d+) (\d+)"')


class StaticContractTests(unittest.TestCase):
    def test_get_element_by_id_targets_exist(self):
        js = APP_JS.read_text(encoding="utf-8")
        html = INDEX_HTML.read_text(encoding="utf-8")
        wanted = set(GET_BY_ID_RE.findall(js))
        present = set(HTML_ID_RE.findall(html))
        self.assertTrue(wanted)
        self.assertEqual(sorted(wanted - present), [])

    def test_viewbox_matches_mask_geometry(self):
        html = INDEX_HTML.read_text(encoding="utf-8")
        boxes = [
            (int(cols), int(rows))
            for cols, rows in VIEWBOX_RE.findall(html)
        ]
        self.assertTrue(boxes)
        for cols, rows in boxes:
            self.assertEqual((cols, rows), (mask.COLS, mask.ROWS))


if __name__ == "__main__":
    unittest.main()
