import tempfile
import unittest
from pathlib import Path

from app.services.repository_parser import parse_repository


class BadFileTests(unittest.TestCase):
    def test_broken_file_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "good.py").write_text("def ok():\n    pass\n")
            Path(tmp, "bad.py").write_text("1syntax_error\n")
            self.assertEqual(list(parse_repository(Path(tmp))), ["good.py"])


if __name__ == "__main__":
    unittest.main()
