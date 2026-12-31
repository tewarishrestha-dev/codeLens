from pathlib import Path
from .code_parser import parse_python_file
from .js_parser import parse_js_file

IGNORED_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}
JS_EXTENSIONS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}


def parse_repository(repo_path: Path):
    results = {}

    for file_path in repo_path.rglob("*"):
        if not file_path.is_file():
            continue

        if any(part in IGNORED_DIRS for part in file_path.parts):
            continue

        suffix = file_path.suffix.lower()
        relative_path = file_path.relative_to(repo_path).as_posix()

        if suffix == ".py":
            parser = parse_python_file
        elif suffix in JS_EXTENSIONS:
            parser = parse_js_file
        else:
            continue

        try:
            results[relative_path] = parser(file_path)
        except (SyntaxError, ValueError, RecursionError, OSError) as error:
            # One unreadable file must not fail the whole repository.
            print(f"Skipped {relative_path}: {type(error).__name__}")

    return results
