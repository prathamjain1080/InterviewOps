"use client";

import { useState } from "react";
import { Code2, FileText, FolderOpen, GitBranch, Upload } from "lucide-react";
import { courseCollection } from "./course-folder-upload";
import { Button } from "@/components/ui/button";
import styles from "./evidence-chat.module.css";

type LibraryFile = {
  id: string;
  name?: string;
  path?: string;
  repository?: string;
  opportunity_id?: string;
  collection?: string;
  chunks?: number;
  document_version?: number;
  created_at: string;
};
type LibraryRun = {
  id: string;
  version: number;
  workflow?: string;
  stage?: string;
  status?: string;
  filename?: string;
  repository?: string;
  folder?: string;
  error?: string;
  result?: {
    commit?: string;
    processed?: number;
    total?: number;
    indexed?: number;
    skipped?: number;
  };
};
const pageSize = 20;
export function EvidenceLibrary({
  documents,
  runs,
  opportunities,
  openUpload,
  openCourseFolder,
  openGithub,
  retry,
  busy,
  demo,
}: {
  documents: LibraryFile[];
  runs: LibraryRun[];
  opportunities: { id: string; company?: string; role?: string }[];
  openUpload: () => void;
  openCourseFolder: () => void;
  openGithub: () => void;
  retry: (id: string, version: number) => void;
  busy: boolean;
  demo: boolean;
}) {
  const [query, setQuery] = useState("");
  const [repository, setRepository] = useState("");
  const [limit, setLimit] = useState(pageSize);
  const [historyLimit, setHistoryLimit] = useState(5);
  const repos = [
    ...new Set(documents.flatMap((d) => (d.repository ? [d.repository] : []))),
  ].sort();
  const filtered = documents.filter(
    (d) =>
      (!repository || d.repository === repository) &&
      [d.path, d.repository, d.name]
        .filter(Boolean)
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  const imports = runs.filter(
    (r) => r.workflow === "ingestion" || r.workflow === "github-index",
  );
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Evidence library</h1>
          <p>
            Manage the source files behind your preparation and chat answers.
          </p>
        </div>
        <div className={styles.actions}>
          {!demo && (
            <Button variant="outline" onClick={openGithub}>
              <GitBranch size={16} /> Import GitHub
            </Button>
          )}
          <Button variant="outline" onClick={openCourseFolder}>
            <FolderOpen size={16} /> Import course folder
          </Button>
          <Button onClick={openUpload}>
            <Upload size={16} /> Upload document
          </Button>
        </div>
      </div>
      {imports.length > 0 && (
        <section className={styles.imports} aria-label="Recent imports">
          <h2>Recent imports</h2>
          {imports.slice(0, historyLimit).map((run) => (
            <article className={styles.import} key={run.id}>
              <div className={styles.importHead}>
                <strong>
                  {run.repository
                    ? [run.repository, run.folder].filter(Boolean).join("/")
                    : run.filename || "Document import"}
                </strong>
                <span className={`status status-${run.status}`}>
                  {run.status}
                </span>
              </div>
              <p className="muted">
                {run.stage}
                {run.result?.commit && (
                  <>
                    {" "}
                    · <code>{run.result.commit.slice(0, 8)}</code>
                  </>
                )}
              </p>
              {run.result?.total && run.status === "running" ? (
                <progress
                  aria-label="Files processed"
                  value={run.result.processed ?? 0}
                  max={run.result.total}
                />
              ) : null}
              {run.result?.indexed !== undefined && (
                <p>
                  {run.result.indexed} indexed · {run.result.skipped ?? 0}{" "}
                  skipped
                </p>
              )}
              {run.error && (
                <p className="error-inline" role="alert">
                  {run.error}
                </p>
              )}
              {run.status === "failed" && (
                <Button
                  size="sm"
                  variant="outline"
                  disabled={busy}
                  onClick={() => retry(run.id, run.version)}
                >
                  Retry import
                </Button>
              )}
            </article>
          ))}
          {imports.length > historyLimit && (
            <button
              className="text-button"
              onClick={() => setHistoryLimit((n) => n + 5)}
            >
              Show earlier imports
            </button>
          )}
        </section>
      )}
      <section className={styles.libraryFiles} aria-label="Indexed files">
        <h2>
          Indexed files{" "}
          <span className={styles.counter}>{documents.length}</span>
        </h2>
        {documents.length > 0 && (
          <div className={styles.libraryFilters}>
            <label>
              <input
                type="search"
                aria-label="Find a source file"
                placeholder="Find a file by name or path"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setLimit(pageSize);
                }}
              />
            </label>
            {repos.length > 0 && (
              <select
                aria-label="Filter files by repository"
                value={repository}
                onChange={(e) => {
                  setRepository(e.target.value);
                  setLimit(pageSize);
                }}
              >
                <option value="">All repositories and uploads</option>
                {repos.map((r) => (
                  <option key={r}>{r}</option>
                ))}
              </select>
            )}
          </div>
        )}
        {filtered.length > 0 && (
          <div className="table-head">
            <span>Source file</span>
            <span>Scope</span>
            <span>Index</span>
          </div>
        )}
        {filtered.slice(0, limit).map((d) => (
          <article className="document-row" key={d.id}>
            <span>
              {d.repository ? <Code2 size={18} /> : <FileText size={18} />}
              <span>
                <strong>{d.path || d.name}</strong>
                <small>
                  {d.collection === "project-code" && "Project code · "}
                  {d.repository ? d.repository + " · " : ""}Version{" "}
                  {d.document_version} ·{" "}
                  {new Date(d.created_at).toLocaleDateString()}
                </small>
              </span>
            </span>
            <span className="tag">
              {d.collection === courseCollection
                ? "Course material"
                : d.collection === "reference"
                  ? "Technical reference"
                  : d.opportunity_id
                    ? opportunities.find((o) => o.id === d.opportunity_id)
                        ?.company || "Opportunity"
                    : "Shared evidence"}
            </span>
            <span>{d.chunks ?? 0} passages</span>
          </article>
        ))}
        {!filtered.length && (
          <p className="empty-line">
            {documents.length
              ? "No files match these filters."
              : "Upload your resume or a project document to start your evidence library."}
          </p>
        )}
        {filtered.length > pageSize && (
          <div className={styles.libraryFoot}>
            <small>
              Showing {Math.min(limit, filtered.length)} of {filtered.length}{" "}
              files
            </small>
            {filtered.length > limit && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => setLimit((n) => n + pageSize)}
              >
                Show more files
              </Button>
            )}
          </div>
        )}
      </section>
    </>
  );
}
