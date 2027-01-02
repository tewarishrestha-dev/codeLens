import unittest
from unittest import mock

from backend.app.services import semantic_search


def chunk(file, name, line=1):
    return {"file": file, "name": name, "class": None, "line": line, "type": "function"}


def keyword(file, name="other", test=False, named=False):
    match = {"type": "function", "name": name, "class": None, "line": 1,
             "reason": "body", "relevance": 2}
    return {"file": file, "matches": [match], "score": 5, "named": named, "test": test}


class SemanticSearchTests(unittest.TestCase):
    def test_keyword_results_unchanged_when_model_unavailable(self):
        results = [keyword("a.py")]
        with mock.patch.object(semantic_search, "_get_model", return_value=None):
            found = semantic_search.semantic_matches(".", {}, "anything")
        self.assertEqual(semantic_search.merge_results(results, found), results)

    def test_meaning_only_file_is_added(self):
        merged = semantic_search.merge_results([keyword("a.py")], [chunk("b.py", "load")])
        self.assertIn("b.py", [r["file"] for r in merged])

    def test_file_found_by_both_ranks_first(self):
        merged = semantic_search.merge_results(
            [keyword("a.py"), keyword("b.py")], [chunk("b.py", "load")])
        self.assertEqual(merged[0]["file"], "b.py")
        self.assertEqual(merged[0]["matches"][0]["name"], "load")

    def test_named_file_stays_first_and_tests_stay_last(self):
        merged = semantic_search.merge_results(
            [keyword("named.py", named=True), keyword("tests/t.py", test=True)],
            [chunk("b.py", "load")])
        self.assertEqual([r["file"] for r in merged], ["named.py", "b.py", "tests/t.py"])


if __name__ == "__main__":
    unittest.main()
