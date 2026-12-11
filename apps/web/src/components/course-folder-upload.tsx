"use client";

import { useState, type FormEvent } from "react";
import { Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { request } from "@/lib/api";

const MiB = 1024 * 1024;
export const courseCollection = "course-reference";

export function CourseFolderUpload({
  uploading,
  onUploading,
  onQueued,
}: {
  uploading: boolean;
  onUploading: (uploading: boolean) => void;
  onQueued: (count: number) => void;
}) {
  const [files, setFiles] = useState<File[]>([]);
  const [ignored, setIgnored] = useState(0);
  const [oversized, setOversized] = useState<string[]>([]);
  const [queued, setQueued] = useState(0);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onUploading(true);
    setError("");
    let next = queued;
    try {
      while (next < files.length) {
        const body = new FormData();
        let size = 0;
        let count = 0;
        for (const file of files.slice(next, next + 20)) {
          if (size + file.size > 40 * MiB) break;
          body.append("files", file);
          body.append("paths", file.webkitRelativePath);
          size += file.size;
          count++;
        }
        await request("/documents/course-folder", { method: "POST", body });
        next += count;
        setQueued(next);
      }
      onQueued(next);
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : "Could not queue these files.",
      );
    } finally {
      onUploading(false);
    }
  }

  return (
    <form onSubmit={submit}>
      <p className="muted">
        Choose the top-level course folder. Module and lesson names stay in
        citations. Text-based PDFs, Markdown, and text files up to 10 MB are
        supported.
      </p>
      <label>
        Course folder
        <input
          type="file"
          multiple
          {...{ webkitdirectory: "" }}
          disabled={uploading}
          onChange={(event) => {
            const selected = Array.from(event.currentTarget.files ?? []);
            const supported = selected.filter(
              (file) =>
                /\.(pdf|md|txt)$/i.test(file.name) &&
                file.size > 0 &&
                file.webkitRelativePath,
            );
            const large = supported.filter((file) => file.size > 10 * MiB);
            setFiles(supported.filter((file) => file.size <= 10 * MiB));
            setIgnored(selected.length - supported.length);
            setOversized(large.map((file) => file.webkitRelativePath));
            setQueued(0);
            setError("");
          }}
        />
      </label>
      {files.length > 0 && (
        <p className="muted" role="status">
          {queued
            ? `${queued} of ${files.length} files queued`
            : `${files.length} files ready to upload`}
        </p>
      )}
      {ignored > 0 && (
        <p className="muted">
          {ignored} unsupported or empty files will be skipped.
        </p>
      )}
      {oversized.length > 0 && (
        <details>
          <summary>
            {oversized.length} files exceed 10 MB and will be skipped
          </summary>
          <ul>
            {oversized.map((path) => (
              <li key={path}>{path}</li>
            ))}
          </ul>
        </details>
      )}
      {error && (
        <p className="error-inline" role="alert">
          {error}
        </p>
      )}
      <Button type="submit" disabled={uploading || files.length === queued}>
        <Upload size={16} aria-hidden="true" />
        {uploading
          ? "Uploading…"
          : queued
            ? "Resume upload"
            : "Upload and index folder"}
      </Button>
    </form>
  );
}
