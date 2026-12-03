import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import mask

APP_JS = Path(__file__).resolve().parents[1] / "static" / "app.js"


def _app_js_int(name):
    text = APP_JS.read_text(encoding="utf-8")
    match = re.search(r"\bvar\s+{}\s*=\s*(\d+)\s*;".format(name), text)
    if match is None:
        raise AssertionError("static/app.js has no 'var {} = <int>;'".format(name))
    return int(match.group(1))


class GeometryTests(unittest.TestCase):
    def test_app_js_cols_matches_mask(self):
        self.assertEqual(_app_js_int("COLS"), mask.COLS)

    def test_app_js_rows_matches_mask(self):
        self.assertEqual(_app_js_int("ROWS"), mask.ROWS)


if __name__ == "__main__":
    unittest.main()
