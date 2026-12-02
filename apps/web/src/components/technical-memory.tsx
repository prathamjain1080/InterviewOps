"use client";

import { useState, type FormEvent } from "react";
import { Bookmark, Check, Pencil, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { post, request } from "@/lib/api";
import styles from "./evidence-chat.module.css";

const categories = {
  skill: "Skill",
  achievement: "Achievement",
  shortcoming: "Practice gap",
  project: "Project",
  dsa: "DSA",
  resume: "Resume",
  goal: "Goal",
};
export type NoteData = {
  category: keyof typeof categories;
  title: string;
  detail: string;
};
export type Note = NoteData & { id: string };
export type NoteDraft = NoteData & { id?: string; suggestionKey?: string };
export const blankNote: NoteDraft = {
  category: "skill",
  title: "",
  detail: "",
};

export function TechnicalMemory({
  notes,
  loading,
  loadError,
  reload,
  draft,
  setDraft,
  onSaved,
  onRemoved,
}: {
  notes: Note[];
  loading: boolean;
  loadError: string;
  reload: () => void;
  draft: NoteDraft | null;
  setDraft: (value: NoteDraft | null) => void;
  onSaved: (value: Note, suggestionKey?: string) => void;
  onRemoved: (id: string) => void;
}) {
  const [filter, setFilter] = useState("");
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const filtered = notes.filter((n) => !filter || n.category === filter);

  function edit(next: NoteDraft | null) {
    setDraft(next);
    setError("");
    setNotice("");
    setRemoving("");
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!draft || busy) return;
    const body = {
      category: draft.category,
      title: draft.title.trim(),
      detail: draft.detail.trim(),
    };
    if (!body.title || !body.detail) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const note = draft.id
        ? await request<Note>(`/technical-memory/${draft.id}`, {
            method: "PATCH",
            body: JSON.stringify(body),
          })
        : await post<Note>("/technical-memory", body);
      onSaved(note, draft.suggestionKey);
      setDraft(null);
      setFilter("");
      setNotice("Note saved to technical memory.");
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : "Couldn’t save this note.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: string) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await request(`/technical-memory/${id}`, { method: "DELETE" });
      onRemoved(id);
      setRemoving("");
      setNotice("Note removed from technical memory.");
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : "Couldn’t remove this note.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className={styles.memory} aria-label="Technical memory">
      <div className={styles.sectionHead}>
        <div>
          <h2>Your technical memory</h2>
          <p>
            Keep facts you want to bring to future interviews across
            opportunities.
          </p>
        </div>
        {!draft && (
          <Button onClick={() => edit({ ...blankNote })}>
            <Plus size={16} /> Add note
          </Button>
        )}
      </div>
      {draft && (
        <form className={styles.noteForm} onSubmit={save}>
          <h3>
            {draft.id
              ? "Edit note"
              : draft.suggestionKey
                ? "Review suggested note"
                : "New technical note"}
          </h3>
          {draft.suggestionKey && (
            <p>Check the details before adding this to your memory.</p>
          )}
          <div className={styles.noteFields}>
            <label>
              Category
              <select
                value={draft.category}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    category: e.target.value as NoteData["category"],
                  })
                }
              >
                {Object.entries(categories).map(([key, name]) => (
                  <option key={key} value={key}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Title
              <input
                required
                maxLength={120}
                placeholder="e.g. Graph traversal practice"
                value={draft.title}
                onChange={(e) => setDraft({ ...draft, title: e.target.value })}
              />
            </label>
          </div>
          <label>
            Details
            <textarea
              required
              rows={3}
              maxLength={3000}
              placeholder="What did you build, learn, or want to work on?"
              value={draft.detail}
              onChange={(e) => setDraft({ ...draft, detail: e.target.value })}
            />
          </label>
          <div className={styles.actions}>
            <Button
              type="submit"
              disabled={busy || !draft.title.trim() || !draft.detail.trim()}
            >
              <Check size={16} /> Save note
            </Button>
            <Button
              type="button"
              variant="ghost"
              disabled={busy}
              onClick={() => edit(null)}
            >
              Cancel
            </Button>
          </div>
        </form>
      )}
      {(error || notice) && (
        <p
          className={error ? styles.error : styles.statusLine}
          role={error ? "alert" : "status"}
        >
          {error || notice}
        </p>
      )}
      {loadError && (
        <p className={styles.error} role="alert">
          {loadError}{" "}
          <button className="text-button" onClick={reload}>
            Try again
          </button>
        </p>
      )}
      {loading && (
        <p className={styles.statusLine} role="status">
          Loading notes…
        </p>
      )}
      {notes.length > 0 && (
        <div className={styles.noteFilter}>
          <h3>
            Saved notes <span className={styles.counter}>{notes.length}</span>
          </h3>
          <select
            aria-label="Filter notes by category"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          >
            <option value="">All categories</option>
            {Object.entries(categories).map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
        </div>
      )}
      {!loading && !loadError && !filtered.length && (
        <div className={styles.emptyNotes}>
          <Bookmark size={20} />
          <h3>{filter ? "No notes in this category" : "No saved notes yet"}</h3>
          <p>
            {filter
              ? "Choose another category to see your notes."
              : "Add a project decision, a DSA milestone, or a skill you want to practice."}
          </p>
        </div>
      )}
      {filtered.map((note) => (
        <article key={note.id} className={styles.note}>
          <div className={styles.noteHeading}>
            <div>
              <span className={styles.kicker}>{categories[note.category]}</span>
              <h3>{note.title}</h3>
            </div>
            <div className={styles.actions}>
              <Button
                size="icon"
                variant="ghost"
                aria-label={`Edit ${note.title}`}
                disabled={!!draft || busy}
                onClick={() => edit(note)}
              >
                <Pencil size={16} />
              </Button>
              <Button
                size="icon"
                variant="ghost"
                aria-label={`Delete ${note.title}`}
                disabled={!!draft || busy}
                onClick={() => {
                  setRemoving(note.id);
                  setError("");
                  setNotice("");
                }}
              >
                <Trash2 size={16} />
              </Button>
            </div>
          </div>
          <p>{note.detail}</p>
          {removing === note.id && (
            <div className={styles.remove}>
              <span>Remove this saved note?</span>
              <Button
                size="sm"
                variant="outline"
                disabled={busy}
                onClick={() => remove(note.id)}
              >
                Remove
              </Button>
              <Button
                size="sm"
                variant="ghost"
                disabled={busy}
                onClick={() => setRemoving("")}
              >
                Keep
              </Button>
            </div>
          )}
        </article>
      ))}
    </section>
  );
}
