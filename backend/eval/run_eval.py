"""Score CodeLens retrieval on questions with a known answer.

Usage (from the project root):
    python3 backend/eval/run_eval.py PATH_TO_CLONED_REPO [QUESTIONS.json] [--mode=keyword|meaning|hybrid] [--verbose]

No language model is involved: it only checks whether search puts the right
file and function into the context the model would receive.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.code_search import search_code  # noqa: E402
from app.services.semantic_search import hybrid_search, merge_results, semantic_matches  # noqa: E402
from app.services.context_builder import build_context  # noqa: E402
from app.services.repository_analyzer import analyze_repository  # noqa: E402


def main():
    repo = Path(sys.argv[1])
    verbose = "--verbose" in sys.argv
    args = [a for a in sys.argv[2:] if not a.startswith("--")]
    mode = next((a.split("=")[1] for a in sys.argv if a.startswith("--mode=")), "hybrid")
    name_of_set = args[0] if args else "flask_questions.json"
    spec = json.loads((Path(__file__).parent / name_of_set).read_text())
    searches = {
        "keyword": lambda q: search_code(data["code_analysis"], q, repo),
        "meaning": lambda q: merge_results([], semantic_matches(repo, data["code_analysis"], q)),
        "hybrid": lambda q: hybrid_search(data["code_analysis"], q, repo),
    }
    data = analyze_repository(repo)
    first = top5 = in_context = 0
    reciprocal = 0.0

    for question, path, name in spec["questions"]:
        defined = data["code_analysis"][path]
        names = [f["name"] for f in defined.get("functions", [])]
        names += [m["name"] for c in defined.get("classes", []) for m in c.get("methods", [])]
        assert name in names, f"bad test case: {name} is not in {path}"

        results = searches[mode](question)
        files = [r["file"] for r in results]
        rank = files.index(path) + 1 if path in files else None
        context = build_context(repo, data["code_analysis"], results, data["call_graph"])
        found = any(
            e["file"] == path and e["name"].split(".")[-1] == name
            for c in context for e in c["code"]
        )

        first += rank == 1
        top5 += bool(rank and rank <= 5)
        reciprocal += 1 / rank if rank else 0
        in_context += found

        if verbose:
            print(f"{'OK  ' if found else 'MISS'} rank={rank} {name}: {question}")

    total = len(spec["questions"])
    print(f"Right file ranked first : {first}/{total}")
    print(f"Right file in top 5     : {top5}/{total}")
    print(f"Right function reaches the model: {in_context}/{total}")
    print(f"Mean reciprocal rank    : {reciprocal / total:.2f}")


if __name__ == "__main__":
    main()
