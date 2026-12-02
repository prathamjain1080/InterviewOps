"use client";

import { useState, type FormEvent } from "react";
import { GitBranch } from "lucide-react";
import { Button } from "@/components/ui/button";
import { post } from "@/lib/api";
import styles from "./evidence-chat.module.css";

export function GithubImport({
  repositories,
  opportunities,
  initialOpportunity,
  onConnection,
  onImported,
}: {
  repositories: string[];
  opportunities: { id: string; company?: string; role?: string }[];
  initialOpportunity?: string;
  onConnection: (repositories: string[]) => void;
  onImported: (message: string) => void;
}) {
  const [mode, setMode] = useState<"repo" | "file">("repo");
  const [repo, setRepo] = useState(repositories[0] ?? "");
  const [folder, setFolder] = useState("");
  const [path, setPath] = useState("README.md");
  const [scope, setScope] = useState(initialOpportunity ?? "");
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const repository = repo.trim().toLowerCase();
  const known = repositories.some((name) => name.toLowerCase() === repository);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    setError("");
    setBusy(true);
    try {
      if (!known || token) {
        const allowed = Array.from(
          new Set([...repositories.map((r) => r.toLowerCase()), repository]),
        );
        if (allowed.length > 10)
          throw new Error("This connection supports up to 10 repositories.");
        await post("/integrations/github", { token, repositories: allowed });
        onConnection(allowed);
        setToken("");
      }
      const selection = { repository, opportunity_id: scope || null };
      if (mode === "repo")
        await post("/integrations/github/index", {
          ...selection,
          folder: folder.trim(),
        });
      else
        await post("/integrations/github/import", {
          ...selection,
          path: path.trim(),
        });
      onImported(
        mode === "repo"
          ? `Queued ${repository}${folder.trim() ? "/" + folder.trim() : ""} for indexing.`
          : `Queued ${path.trim()} for indexing.`,
      );
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "Couldn’t start the GitHub import.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={submit}>
      <div className={styles.tabs} aria-label="GitHub import mode">
        <button
          type="button"
          aria-pressed={mode === "repo"}
          disabled={busy}
          onClick={() => setMode("repo")}
        >
          Repository or folder
        </button>
        <button
          type="button"
          aria-pressed={mode === "file"}
          disabled={busy}
          onClick={() => setMode("file")}
        >
          Single file
        </button>
      </div>
      <label>
        GitHub repository
        <input
          name="repository"
          required
          list="connected-repositories"
          maxLength={201}
          placeholder="owner/repository"
          value={repo}
          onChange={(e) => setRepo(e.target.value)}
          autoCapitalize="none"
          spellCheck={false}
        />
        <datalist id="connected-repositories">
          {repositories.map((name) => (
            <option key={name} value={name} />
          ))}
        </datalist>
      </label>
      {mode === "repo" ? (
        <label>
          Folder <small>(optional)</small>
          <input
            name="folder"
            value={folder}
            onChange={(e) => setFolder(e.target.value)}
            maxLength={300}
            placeholder="Whole repository"
            spellCheck={false}
          />
        </label>
      ) : (
        <label>
          File path
          <input
            name="path"
            required
            maxLength={300}
            value={path}
            onChange={(e) => setPath(e.target.value)}
            spellCheck={false}
          />
        </label>
      )}
      <label>
        Save evidence to
        <select value={scope} onChange={(e) => setScope(e.target.value)}>
          <option value="">Shared evidence</option>
          {opportunities.map((o) => (
            <option key={o.id} value={o.id}>
              {[o.role, o.company].filter(Boolean).join(" at ")}
            </option>
          ))}
        </select>
      </label>
      {!known && (
        <label>
          Read-only GitHub token
          <input
            name="token"
            type="password"
            autoComplete="off"
            minLength={10}
            maxLength={500}
            required
            value={token}
            onChange={(e) => setToken(e.target.value)}
          />
          <small>
            Use a fine-grained token with Contents read access to this
            repository
            {repositories.length
              ? " and your connected repositories. This updates the token used for all of them."
              : ". The server encrypts the token."}
          </small>
        </label>
      )}
      {known && (
        <details>
          <summary>Update saved token</summary>
          <label>
            Read-only GitHub token
            <input
              name="token"
              type="password"
              autoComplete="off"
              minLength={10}
              maxLength={500}
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="Keep current token"
            />
          </label>
        </details>
      )}
      <p className="fine">
        {mode === "repo"
          ? "Indexing sends eligible source text to OpenRouter for embeddings. Known credential patterns, dependencies, and generated files are filtered. Each import can include up to 300 files or 8 MB. Choose a folder for larger repositories."
          : "The selected file is pinned to a commit and sent to OpenRouter for indexing."}
      </p>
      {error && (
        <p role="alert" className="error-inline">
          {error}
        </p>
      )}
      <Button
        type="submit"
        disabled={busy || !repository || (mode === "file" && !path.trim())}
      >
        <GitBranch size={16} />
        {busy
          ? "Starting import…"
          : mode === "repo"
            ? "Index repository or folder"
            : "Import selected file"}
      </Button>
    </form>
  );
}
