from pathlib import Path
import os
from fastapi import FastAPI, UploadFile, File, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from backend.app.models.github import GitHubRequest
from backend.app.models.repository import Repository
from backend.app.services.github_service import clone_repository, RepositoryError
from backend.app.services.repository_scanner import scan_repository
from backend.app.services.zip_service import extract_zip
from backend.app.services.file_reader import read_file
from backend.app.services.repository_store import save_repository
from backend.app.services.repository_store import get_repository
from backend.app.services.repository_store import list_repositories
from backend.app.services.repository_store import delete_repository
from backend.app.services.repository_store import RepositoryFilesMissing
from backend.app.services.repository_store import data_dir
from backend.app.services.repository_analyzer import analyze_repository
from backend.app.services.call_analyzer import build_execution_flow
from backend.app.services.code_search import search_code
from backend.app.services.context_builder import (
    build_context,
    build_project_context
)
from backend.app.services.llm_service import ask_llm, summarize_project, get_llm_status
import tempfile

# CORS: comma-separated list of allowed frontend origins.
# Unset -> local Vite dev server only. Wildcards are not used.
_DEFAULT_CORS_ORIGINS = "http://localhost:5173"


def _parse_cors_origins(raw: str) -> list[str]:
    """Split, trim, and drop empty entries from a comma-separated origin list."""
    origins = []
    for part in (raw or "").split(","):
        origin = part.strip()
        if origin:
            origins.append(origin)
    return origins or [_DEFAULT_CORS_ORIGINS]


CORS_ORIGINS = _parse_cors_origins(
    os.environ.get("CODELENS_CORS_ORIGINS", _DEFAULT_CORS_ORIGINS)
)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def load_repository_or_404(repository_id: str):
    """Resolve a workspace, translating store errors to HTTP responses.

    - Unknown id -> 404
    - Known id whose files were deleted -> 410 Gone (never serve stale
      workspaces as if they were usable)
    """
    try:
        repository = get_repository(repository_id)
    except RepositoryFilesMissing:
        raise HTTPException(
            status_code=410,
            detail="Repository files are missing on disk. Remove this workspace and re-analyze the project.",
        )

    if repository is None:
        raise HTTPException(status_code=404, detail="Repository not found")

    return repository


@app.get("/")
def home():
    return {"message": "CodeLens API is running"}


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "llm": get_llm_status()
    }


@app.get("/llm/status")
def llm_status():
    return get_llm_status()


def _extract_llm_options(request: Request) -> dict:
    options = {}
    provider = request.headers.get("x-llm-provider")
    if provider:
        options["provider"] = provider
    api_key = request.headers.get("x-api-key")
    if api_key:
        options["api_key"] = api_key
    model = request.headers.get("x-llm-model")
    if model:
        options["model"] = model
    return options


@app.post("/analyze/github")
def analyze_github(request: GitHubRequest):
    try:
        repo_path, repo_name = clone_repository(request.url)
    except RepositoryError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))

    try:
        analysis = analyze_repository(repo_path)
    except Exception as e:
        print("ANALYSIS ERROR:", repr(e))
        raise HTTPException(
            status_code=422,
            detail="The repository downloaded, but its code could not be analysed."
        )

    if not analysis["code_analysis"]:
        raise HTTPException(
            status_code=422,
            detail="No Python or JavaScript/TypeScript files found. CodeLens supports only these for now."
        )

    analysis["tree"]["name"] = repo_name

    repository_id = save_repository(
        str(repo_path),
        repo_name,
        analysis["tree"],
        analysis["code_analysis"],
        analysis["dependencies"],
        analysis["call_graph"],
        analysis["entry_points"],
        analysis["architecture"]
    )

    return {
        "repository_id": repository_id,
        "name": repo_name,
        "tree": analysis["tree"],
        "dependencies": analysis["dependencies"],
        "entry_points": analysis["entry_points"],
        "architecture": analysis["architecture"],
        "directories": analysis["architecture"]["directories"],
        
    }

@app.post("/analyze/zip")
def analyze_zip(file: UploadFile = File(...)):
    repo_name = Path(file.filename).stem
    temp_dir = data_dir()
    temp_dir.mkdir(parents=True, exist_ok=True)
    temp_file = temp_dir / f"{repo_name}.zip"

    temp_file.write_bytes(file.file.read())

    repo_path = extract_zip(temp_file)
    temp_file.unlink()

    analysis = analyze_repository(repo_path)
    analysis["tree"]["name"] = repo_name

    repository_id = save_repository(
        str(repo_path),
        repo_name,
        analysis["tree"],
        analysis["code_analysis"],
        analysis["dependencies"],
        analysis["call_graph"],
        analysis["entry_points"],
        analysis["architecture"]
    )

    return {
        "repository_id": repository_id,
        "name": repo_name,
        "tree": analysis["tree"],
        "dependencies": analysis["dependencies"],
        "entry_points": analysis["entry_points"],
        "architecture": analysis["architecture"],
        "directories": analysis["architecture"]["directories"],
    }

@app.get("/file")
def get_file(repository_id: str, file_path: str):

    repository = load_repository_or_404(repository_id)

    try:
        content = read_file(
            Path(repository["path"]),
            file_path
        )

        return {"content": content}

    except ValueError as e:
        raise HTTPException(
            status_code=403,
            detail=str(e)
        )

    except Exception as e:
        print("FILE ERROR:", repr(e))
        raise HTTPException(
            status_code=500,
            detail=str(e)
        )

@app.get("/repositories")
def get_repositories():
    return {"repositories": list_repositories()}


@app.delete("/repository/{repository_id}")
def remove_repository(repository_id: str):
    removed = delete_repository(repository_id)

    if not removed:
        raise HTTPException(status_code=404, detail="Repository not found")

    return {"repository_id": repository_id, "removed": True}


@app.get("/repository/{repository_id}")
def get_repository_info(repository_id: str):
    repository = load_repository_or_404(repository_id)

    return {
        "repository_id": repository_id,
        "name": repository["name"],
        "path": repository["path"],
        "tree": repository["tree"],
        "dependencies": repository["dependencies"],
        "entry_points": repository["entry_points"],
        "architecture": repository["architecture"],
    }


@app.get("/repository/{repository_id}/dependencies")
def get_dependencies(repository_id: str):
    repository = load_repository_or_404(repository_id)

    return {
        "repository_id": repository_id,
        "dependencies": repository["dependencies"]
    }


@app.get("/repository/{repository_id}/file-analysis")
def get_file_analysis(repository_id: str, file_path: str):
    repository = load_repository_or_404(repository_id)

    # null for files that are not analysed (README, config and so on)
    return {
        "repository_id": repository_id,
        "analysis": repository["code_analysis"].get(file_path)
    }


@app.get("/repository/{repository_id}/call-graph")
def get_call_graph(repository_id: str, file_path: str | None = None):
    repository = load_repository_or_404(repository_id)
    call_graph = repository["call_graph"]

    # The full graph can exceed 100 MB, so the UI asks for one file at a time.
    if file_path is not None:
        call_graph = {file_path: call_graph.get(file_path, {})}

    return {
        "repository_id": repository_id,
        "call_graph": call_graph
    }


@app.get("/repository/{repository_id}/flow")
def get_execution_flow(repository_id: str, entry_point: str):
    repository = load_repository_or_404(repository_id)

    flow = build_execution_flow(
        repository["call_graph"],
        entry_point
    )

    return {
        "entry_point": entry_point,
        "steps": flow
    }


@app.get("/repository/{repository_id}/search")
def search_repository(
    repository_id: str,
    query: str
):
    repository = load_repository_or_404(repository_id)

    if not query.strip():
        return {"results": []}

    results = search_code(
        repository["code_analysis"],
        query
    )

    return {
        "query": query,
        "results": results
    }

@app.get("/repository/{repository_id}/context")
def get_context(
    repository_id: str,
    query: str
):
    repository = load_repository_or_404(repository_id)

    if not query.strip():
        return {"context": []}
    
    print("FILES ANALYZED:", len(repository["code_analysis"]))
    print("RUN_COMMAND MATCHES:", [
        (path, f["name"], f["line"])
        for path, data in repository["code_analysis"].items()
        for f in data.get("functions", [])
        if "run_command" in f["name"].lower()
    ])

    search_results = search_code(
        repository["code_analysis"],
        query,
        repository["path"]
    )

    context = build_context(
    repository["path"],
    repository["code_analysis"],
    search_results,
    repository["call_graph"]
    )
    return {
        "query": query,
        "context": context
    }

@app.get("/repository/{repository_id}/ask")
def ask_codebase(
    repository_id: str,
    question: str,
    request: Request
):
    repository = load_repository_or_404(repository_id)

    if not question.strip():
        return {"answer": ""}

    search_results = search_code(
        repository["code_analysis"],
        question,
        repository["path"]
    )

    context = build_context(
        repository["path"],
        repository["code_analysis"],
        search_results,
        repository["call_graph"]
    )

    answer = ask_llm(
        question,
        context,
        options=_extract_llm_options(request)
    )

    return {
        "question": question,
        "answer": answer,
        "context": context
    }


@app.get("/repository/{repository_id}/summary")
def summarize_codebase(
    repository_id: str,
    request: Request
):
    repository = load_repository_or_404(repository_id)

    project_context = build_project_context(repository)

    summary = summarize_project(
        project_context,
        options=_extract_llm_options(request)
    )

    return {
        "summary": summary
    }