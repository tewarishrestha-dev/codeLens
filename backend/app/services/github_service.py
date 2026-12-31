import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import requests

from .repository_store import data_dir

MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024
MAX_UNPACKED_BYTES = 300 * 1024 * 1024
MAX_FILES = 20000
TIMEOUT = (10, 60)  # (connect, read) seconds

_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")


class RepositoryError(Exception):
    """A repository could not be loaded; the message is safe to show users."""

    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.status_code = status_code


def parse_github_url(url: str):
    """Return (owner, repo, ref_parts) for the common forms of a GitHub link."""
    text = (url or "").strip()
    text = re.sub(r"^git@github\.com:", "https://github.com/", text)

    if "://" not in text:
        text = "https://" + text

    try:
        parts = urlsplit(text)
        host = (parts.hostname or "").lower()
    except ValueError:
        host = ""

    if host not in ("github.com", "www.github.com"):
        raise RepositoryError("Enter a GitHub link, like https://github.com/owner/repo.")

    segments = [unquote(s) for s in parts.path.split("/") if s]

    if len(segments) < 2:
        raise RepositoryError("That link has no repository name. Use https://github.com/owner/repo.")

    owner, repo = segments[0], segments[1]

    if repo.endswith(".git"):
        repo = repo[:-4]

    if not all(_NAME_RE.match(n) and n not in (".", "..") for n in (owner, repo)):
        raise RepositoryError("That owner or repository name is not valid.")

    ref_parts = []

    if len(segments) > 3 and segments[2] in ("tree", "blob", "commit"):
        ref_parts = segments[3:]

    return owner, repo, ref_parts


def _candidate_refs(ref_parts):
    """Branch names may contain '/', so try the longer prefixes of the path too."""
    if not ref_parts:
        return ["HEAD"]  # the repository's default branch, whatever its name

    return ["/".join(ref_parts[:n]) for n in range(1, min(len(ref_parts), 4) + 1)]


def _download(url, destination):
    """Save url to destination. Returns False if GitHub answers 404."""
    try:
        with requests.get(url, stream=True, timeout=TIMEOUT) as response:
            if response.status_code == 404:
                return False

            if response.status_code == 429:
                raise RepositoryError("GitHub is rate limiting requests. Try again in a few minutes.", 429)

            if response.status_code != 200:
                raise RepositoryError(f"GitHub returned an error (HTTP {response.status_code}).", 502)

            size = 0

            with open(destination, "wb") as output:
                for chunk in response.iter_content(chunk_size=65536):
                    size += len(chunk)

                    if size > MAX_DOWNLOAD_BYTES:
                        raise RepositoryError("This repository is too large (over 50 MB zipped).", 413)

                    output.write(chunk)
    except requests.exceptions.Timeout:
        raise RepositoryError("GitHub took too long to respond. Try again.", 504)
    except requests.exceptions.RequestException:
        raise RepositoryError("Could not reach GitHub. Check the connection and try again.", 502)

    return True


def _unpack(zip_path, target):
    try:
        with zipfile.ZipFile(zip_path) as archive:
            infos = archive.infolist()

            if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_UNPACKED_BYTES:
                raise RepositoryError("This repository is too large to analyse.", 413)

            archive.extractall(target)
    except (zipfile.BadZipFile, OSError):
        raise RepositoryError("The downloaded repository could not be unpacked.", 502)


def clone_repository(url: str):
    owner, repo, ref_parts = parse_github_url(url)

    storage_dir = data_dir()
    storage_dir.mkdir(parents=True, exist_ok=True)
    temp_dir = Path(tempfile.mkdtemp(dir=str(storage_dir)))
    zip_path = temp_dir / "repo.zip"

    try:
        for ref in _candidate_refs(ref_parts):
            archive_url = f"https://github.com/{owner}/{repo}/archive/{quote(ref)}.zip"

            if _download(archive_url, zip_path):
                break
        else:
            raise RepositoryError(
                "Repository or branch not found. It may be private, renamed or empty.", 404
            )

        _unpack(zip_path, temp_dir)
        zip_path.unlink()
        extracted = next((p for p in temp_dir.iterdir() if p.is_dir()), None)

        if extracted is None:
            raise RepositoryError("This repository is empty.", 422)
    except BaseException:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise

    return extracted, repo
