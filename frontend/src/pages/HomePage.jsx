import { useEffect, useState } from "react";
import { computeStats } from "../repoUtils";
import { API_URL, fetchJson } from "../api";

const DEMO_REPOS = [
  { name: "Pallets / Click", url: "https://github.com/pallets/click", badge: "Python" },
  { name: "Express / Router", url: "https://github.com/pillarjs/router", badge: "JavaScript" },
];

// Turn "404 Not Found: Repository not found." into just the readable part.
function readableError(err) {
  if (err instanceof TypeError) {
    return "Cannot reach the CodeLens server. Check that the backend is running.";
  }
  return err.message.replace(/^\d{3} [^:]*: /, "");
}

// Command Center: analyze a repo (zip, GitHub, or Demo), then jump into the
// workspace. Recent persisted projects are listed for quick reopening.
export function HomePage({ onAnalyzed, onNavigate, aiStatus, repoList, onOpenRepo }) {
  const [file, setFile] = useState(null);
  const [githubUrl, setGithubUrl] = useState("");
  const [loading, setLoading] = useState(false);
  const [loadingStep, setLoadingStep] = useState("");
  const [error, setError] = useState("");
  const [isDragging, setIsDragging] = useState(false);
  const [seconds, setSeconds] = useState(0);

  useEffect(() => {
    if (!loading) return undefined;
    const started = Date.now();
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 500);
    return () => {
      clearInterval(timer);
      setSeconds(0);
    };
  }, [loading]);

  async function analyzeZip() {
    if (!file) return;

    setLoading(true);
    setLoadingStep("Uploading and parsing ZIP archive…");
    setError("");
    aiStatus("loading", "Analyzing your ZIP…");

    try {
      const formData = new FormData();
      formData.append("file", file);

      const data = await fetchJson(`${API_URL}/analyze/zip`, {
        method: "POST",
        body: formData,
      });

      onAnalyzed(data, computeStats(data));
      aiStatus("success", `${data.name} mapped!`);
      onNavigate("explorer");
    } catch (err) {
      setError(readableError(err));
      aiStatus("error", "Analysis failed.");
    } finally {
      setLoading(false);
      setLoadingStep("");
    }
  }

  async function analyzeGithub(targetUrl) {
    const urlToUse = targetUrl || githubUrl;
    if (!urlToUse) return;

    setLoading(true);
    setLoadingStep("Downloading and analysing the repository…");
    setError("");
    aiStatus("loading", `Analyzing ${urlToUse}…`);

    try {
      const data = await fetchJson(`${API_URL}/analyze/github`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: urlToUse }),
      });

      onAnalyzed(data, computeStats(data));
      aiStatus("success", `${data.name} mapped!`);
      onNavigate("explorer");
    } catch (err) {
      setError(readableError(err));
      aiStatus("error", "Analysis failed.");
    } finally {
      setLoading(false);
      setLoadingStep("");
    }
  }

  function handleDrop(e) {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      const dropped = e.dataTransfer.files[0];
      if (dropped.name.endsWith(".zip")) {
        setFile(dropped);
      } else {
        setError("Please drop a valid .zip archive.");
      }
    }
  }

  return (
    <div className="page home-page">
      <div className="home-start">
        <h2>Understand any codebase.</h2>
        <p>Paste a public GitHub link to explore its files, functions and dependencies.</p>

        <form
          className="home-link-form"
          onSubmit={(e) => {
            e.preventDefault();
            analyzeGithub();
          }}
        >
          <input
            type="text"
            aria-label="GitHub repository link"
            placeholder="https://github.com/owner/repo"
            value={githubUrl}
            onChange={(e) => setGithubUrl(e.target.value)}
            disabled={loading}
            autoFocus
          />
          <button type="submit" disabled={loading || !githubUrl}>
            {loading ? "Working…" : "Analyze"}
          </button>
        </form>

        {loading && (
          <div className="home-progress" role="status">
            <div className="home-progress-bar" />
            <span>{loadingStep} {seconds}s</span>
            {seconds >= 10 && <span>Large repositories can take a minute or more.</span>}
          </div>
        )}
        {error && <div className="home-error" role="alert">{error}</div>}

        <div className="home-examples">
          <span>Try:</span>
          {DEMO_REPOS.map((demo) => (
            <button
              key={demo.name}
              type="button"
              disabled={loading}
              onClick={() => {
                setGithubUrl(demo.url);
                analyzeGithub(demo.url);
              }}
            >
              {demo.name}
            </button>
          ))}
        </div>

        <div
          className={`home-zip${isDragging ? " drag-active" : ""}`}
          onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
        >
          <label htmlFor="zip-upload">
            {file ? file.name : "Or drop a .zip here, or click to choose one"}
          </label>
          <input
            type="file"
            accept=".zip"
            id="zip-upload"
            onChange={(e) => setFile(e.target.files[0])}
          />
          {file && (
            <button type="button" onClick={analyzeZip} disabled={loading}>
              Analyze ZIP
            </button>
          )}
        </div>
      </div>

      {repoList.length > 0 && (
        <div className="home-recent">
          <h3>Recent projects</h3>
          <div className="recent-list">
            {repoList.slice(0, 5).map((entry, index) => (
              <div
                key={entry.repository_id}
                className={`recent-item ${entry.available ? "" : "missing"}`}
              >
                <span className="recent-index">
                  {String(index + 1).padStart(2, "0")}
                </span>
                <div className="recent-info">
                  <span className="recent-name">{entry.name}</span>
                  {!entry.available && (
                    <span className="recent-badge">Files missing</span>
                  )}
                </div>
                <span aria-hidden="true" />
                <button
                  className="recent-open"
                  disabled={!entry.available}
                  onClick={() => onOpenRepo(entry.repository_id)}
                >
                  Open
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="home-hint">
        {repoList.length > 0
          ? "Switch, reopen, or remove projects in "
          : "Analyzed a repo before? "}
        <button className="link-button" onClick={() => onNavigate("repositories")}>
          Repositories
        </button>
        {" "}— workspaces persist across restarts. Or go straight to{" "}
        <button className="link-button" onClick={() => onNavigate("ask")}>
          Ask CodeLens
        </button>
        .
      </div>
    </div>
  );
}
