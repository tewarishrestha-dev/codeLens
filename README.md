# CodeLens

Paste a GitHub link and explore the codebase: file tree, functions and classes,
call relationships, and questions answered with `[file:line]` citations.

![Code explorer](docs/explorer.png)

## What it does

- Loads a public GitHub repository (or a `.zip`) and analyses Python, JavaScript and TypeScript
- Shows entry points, per-file functions and classes, dependencies and call graphs
- Answers questions using only the code it retrieved, and marks claims whose citations it cannot verify
- Works with a local model (Ollama) or a Gemini, Groq or OpenAI key

## How a question is answered

1. **Keyword search** over names and function bodies.
2. **Meaning search** with a small local embedding model (`all-MiniLM-L6-v2`).
3. The two rankings are merged with reciprocal rank fusion.
4. The top files and their related calls are sent to the language model.
5. Each citation in the reply is checked against the code that was sent.

## Retrieval results

Does the function that answers the question reach the model?

| Question set | Keyword only | Keyword + meaning |
|---|---|---|
| Flask 3.1.0 (20 questions) | 15/20 | 19/20 |
| Requests 2.32.3 (12 questions) | 12/12 | 12/12 |

These measure retrieval only, not the quality of the written answer. The sets are
small and hand-written. The model used for these numbers was a quantized copy of
`all-MiniLM-L6-v2`, so the default download may score slightly differently.

```bash
git clone --depth 1 --branch 3.1.0 https://github.com/pallets/flask.git /tmp/flask
python backend/eval/run_eval.py /tmp/flask --mode=hybrid   # or keyword, meaning
```

## Run it

Needs Python 3.12 and a recent Node.js.

```bash
# Backend (from the project root)
pip install -r requirements.txt
python -m uvicorn backend.app.main:app --reload

# Frontend (second terminal)
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. To get written answers, either run
[Ollama](https://ollama.com) with `qwen2.5-coder:3b`, or add an API key on the
Settings page. The embedding model downloads on the first question.

Docker: `docker compose up --build`, then open http://localhost:8080.
Deploying to Render: see [DEPLOYMENT.md](DEPLOYMENT.md).
Configuration options are listed in [.env.example](.env.example).

## Limits

- Public repositories only, up to 50 MB zipped
- Only Python, JavaScript and TypeScript are analysed
- Very large repositories use keyword search while the meaning index is built,
  and only the first 6,000 definitions are indexed

## Built with

FastAPI, React, Vite, React Flow, Dagre, fastembed (ONNX).
