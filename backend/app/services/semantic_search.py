"""Meaning-based search, combined with the keyword search.

Each function, method and class is turned into a short text and embedded with a
small local model (no API key, runs on CPU). A question is matched against those
vectors, and the result is merged with the keyword ranking.

If the model cannot be loaded, CodeLens silently falls back to keyword search.

Environment variables:
    CODELENS_SEMANTIC=0          turn meaning-based search off
    CODELENS_EMBED_MODEL_DIR     folder with an already downloaded model
    CODELENS_INDEX_WAIT          seconds a question waits for indexing (default 20)

A large repository is indexed in the background: until it is ready, questions
are answered with keyword search only.
"""
import logging
import os
import threading
from pathlib import Path

from .code_search import _is_test_file, search_code
from .file_reader import read_file

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
MAX_CHUNKS = 6000        # keeps indexing time bounded on very large repositories
CHUNK_LINES = 30
TOP_CHUNKS = 30
RRF_K = 60               # standard constant for reciprocal rank fusion
SEMANTIC_MATCHES_PER_FILE = 3
MAX_CACHED_REPOS = 4

logger = logging.getLogger(__name__)
_model = None
_model_failed = False
_indexes = {}
_building = {}
_lock = threading.Lock()


def _get_model():
    global _model, _model_failed

    if os.getenv("CODELENS_SEMANTIC", "1") == "0" or _model_failed:
        return None

    if _model is None:
        try:
            from fastembed import TextEmbedding

            options = {}
            local = os.getenv("CODELENS_EMBED_MODEL_DIR")
            if local:
                options["specific_model_path"] = local
            _model = TextEmbedding(MODEL_NAME, **options)
        except Exception as error:
            logger.warning("Meaning-based search unavailable: %s", error)
            _model_failed = True

    return _model


def _embed(model, texts):
    import numpy as np

    vectors = np.array(list(model.embed(texts, batch_size=32)), dtype="float32")
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.maximum(norms, 1e-12)


def _chunks(repo_path, code_analysis):
    chunks = []

    for file_path, data in code_analysis.items():
        if _is_test_file(file_path):
            continue

        definitions = [(f["name"], None, f["line"], "function") for f in data.get("functions", [])]
        for cls in data.get("classes", []):
            definitions.append((cls["name"], None, cls["line"], "class"))
            definitions += [(m["name"], cls["name"], m["line"], "method") for m in cls.get("methods", [])]

        try:
            lines = read_file(Path(repo_path), file_path).splitlines()
        except Exception:
            continue

        for name, class_name, line, kind in definitions:
            label = f"{class_name}.{name}" if class_name else name
            body = "\n".join(lines[line - 1:line - 1 + CHUNK_LINES])
            words = label.replace("_", " ").replace(".", " ")
            chunks.append({
                "file": file_path, "name": name, "class": class_name,
                "line": line, "type": kind,
                "text": f"{words}\n{file_path}\n{body}",
            })

    return chunks[:MAX_CHUNKS]


def _build(model, key, repo_path, code_analysis):
    try:
        chunks = _chunks(repo_path, code_analysis)
        vectors = _embed(model, [c["text"] for c in chunks]) if chunks else None

        with _lock:
            while len(_indexes) >= MAX_CACHED_REPOS:
                _indexes.pop(next(iter(_indexes)))
            _indexes[key] = (code_analysis, chunks, vectors)
    except Exception as error:
        logger.warning("Indexing for meaning-based search failed: %s", error)
    finally:
        with _lock:
            _building.pop(key, None)


def _index(model, repo_path, code_analysis):
    """Return (chunks, vectors), or None while the index is still being built."""
    key = str(repo_path)

    with _lock:
        cached = _indexes.get(key)
        # A re-analysed repository is a new dictionary, so its index is rebuilt.
        if cached and cached[0] is code_analysis:
            return cached[1], cached[2]

        worker = _building.get(key)
        started = worker is None
        if started:
            worker = threading.Thread(
                target=_build, args=(model, key, repo_path, code_analysis), daemon=True)
            _building[key] = worker
            worker.start()

    # Only the question that starts the indexing waits; later ones do not.
    if started:
        worker.join(float(os.getenv("CODELENS_INDEX_WAIT", "20")))

    with _lock:
        cached = _indexes.get(key)
    if cached and cached[0] is code_analysis:
        return cached[1], cached[2]
    return None


def semantic_matches(repo_path, code_analysis, query):
    """Best matching definitions, most similar first. Empty if unavailable."""
    model = _get_model()
    if model is None:
        return []

    try:
        index = _index(model, repo_path, code_analysis)
        if index is None:
            return []
        chunks, vectors = index
        if not chunks:
            return []
        scores = vectors @ _embed(model, [query])[0]
    except Exception as error:
        logger.warning("Meaning-based search failed: %s", error)
        return []

    order = scores.argsort()[::-1][:TOP_CHUNKS]
    return [chunks[i] for i in order]


def merge_results(keyword_results, found):
    """Merge two file rankings with reciprocal rank fusion."""
    if not found:
        return keyword_results

    files = {result["file"]: dict(result) for result in keyword_results}
    scores = {r["file"]: 1 / (RRF_K + rank) for rank, r in enumerate(keyword_results, 1)}

    by_file = {}
    for chunk in found:
        by_file.setdefault(chunk["file"], []).append(chunk)

    for rank, (file_path, chunks) in enumerate(by_file.items(), 1):
        scores[file_path] = scores.get(file_path, 0) + 1 / (RRF_K + rank)
        result = files.setdefault(file_path, {
            "file": file_path, "matches": [], "score": 0,
            "named": False, "test": False,
        })

        extra = []
        for position, chunk in enumerate(chunks[:SEMANTIC_MATCHES_PER_FILE]):
            extra.append({
                "type": chunk["type"], "name": chunk["name"], "class": chunk["class"],
                "line": chunk["line"], "reason": "meaning",
                # Above body-keyword hits, below definitions named in the question.
                "relevance": 100 - position,
            })

        present = {(m.get("class"), m["name"]) for m in extra}
        result["matches"] = extra + [
            m for m in result["matches"]
            if (m.get("class"), m["name"]) not in present or m.get("relevance", 0) >= 100
        ]

    return sorted(
        files.values(),
        key=lambda r: (not r["named"], r["test"], -scores[r["file"]], r["file"]),
    )


def hybrid_search(code_analysis, query, repo_path):
    keyword_results = search_code(code_analysis, query, repo_path)
    return merge_results(keyword_results, semantic_matches(repo_path, code_analysis, query))
