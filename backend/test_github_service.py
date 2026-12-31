import io
import tempfile
import unittest
import zipfile
from unittest import mock

from app.services import github_service as gs


class FakeResponse:
    def __init__(self, status, body=b""):
        self.status_code, self.body = status, body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def iter_content(self, chunk_size):
        yield self.body


def zipped():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("repo-x/main.py", "print(1)\n")
    return buffer.getvalue()


class GithubServiceTests(unittest.TestCase):
    def test_common_link_forms(self):
        for url in (
            "https://github.com/o/r", "https://github.com/o/r/", "https://github.com/o/r.git",
            "github.com/o/r", "git@github.com:o/r.git", " https://www.github.com/o/r?tab=readme ",
        ):
            self.assertEqual(gs.parse_github_url(url), ("o", "r", []), url)

    def test_rejects_other_links(self):
        for url in ("", "hello", "https://gitlab.com/o/r", "http://127.0.0.1/o/r",
                    "https://github.com/o", "https://github.com/o/.."):
            with self.assertRaises(gs.RepositoryError, msg=url):
                gs.parse_github_url(url)

    def _clone(self, url, responses):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(gs, "data_dir", return_value=gs.Path(tmp)), \
                mock.patch.object(gs.requests, "get", side_effect=responses) as get:
            path, name = gs.clone_repository(url)
            return name, (path / "main.py").exists(), [c.args[0] for c in get.call_args_list]

    def test_default_branch(self):
        name, found, urls = self._clone("https://github.com/o/r", [FakeResponse(200, zipped())])
        self.assertTrue(found)
        self.assertEqual(urls, ["https://github.com/o/r/archive/HEAD.zip"])

    def test_branch_with_slash(self):
        _, found, urls = self._clone(
            "https://github.com/o/r/tree/feature/login",
            [FakeResponse(404), FakeResponse(200, zipped())])
        self.assertTrue(found)
        self.assertTrue(urls[-1].endswith("/archive/feature/login.zip"))

    def test_missing_repository(self):
        with self.assertRaises(gs.RepositoryError) as caught:
            self._clone("https://github.com/o/r", [FakeResponse(404)])
        self.assertEqual(caught.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
