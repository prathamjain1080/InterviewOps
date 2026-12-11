"use client";

import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import {
  ArrowRight,
  ArrowUp,
  Bookmark,
  BookOpen,
  Check,
  Code2,
  FileText,
  GitBranch,
  ListChecks,
  Loader2,
  MessageSquare,
  RotateCcw,
  Square,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { API, request } from "@/lib/api";
import {
  TechnicalMemory,
  type Note,
  type NoteData,
  type NoteDraft,
} from "./technical-memory";
import styles from "./evidence-chat.module.css";

import { courseCollection } from "./course-folder-upload";

type ChatAnswer = {
  answer: string;
  citations: string[];
  source_labels?: Record<string, string>;
  coverage?: {
    repositories_considered: number;
    repositories_searched?: number;
    matched_repositories: string[];
    matched_repository_count?: number;
    unmatched_repositories?: string[];
    truncated: boolean;
  };
  memory_suggestions?: NoteData[];
};
type ChatEvent =
  | { type: "status"; message: string }
  | { type: "preview"; text: string }
  | { type: "result"; result: ChatAnswer }
  | { type: "error"; message: string };

function ReplyText({ text }: { text: string }) {
  return text.split(/^```[^\n]*\n|^```[ 	]*$/m).map((part, index) =>
    index % 2 ? (
      <pre key={index} tabIndex={0}>
        <code>{part.trimEnd()}</code>
      </pre>
    ) : (
      part.trim() && (
        <p key={index}>
          {part
            .trim()
            .split(/(`[^`\n]+`)/)
            .map((piece, pieceIndex) =>
              pieceIndex % 2 ? (
                <code key={pieceIndex}>{piece.slice(1, -1)}</code>
              ) : (
                piece
              ),
            )}
        </p>
      )
    ),
  );
}

async function readReply(
  payload: unknown,
  signal: AbortSignal,
  onEvent: (event: ChatEvent) => void,
) {
  const response = await fetch(`${API}/evidence/chat/stream`, {
    method: "POST",
    credentials: "include",
    signal,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new Error(
      typeof error?.detail === "string"
        ? error.detail
        : "Couldn’t start the reply. Try again.",
    );
  }
  if (!response.body)
    throw new Error("This browser could not open the response stream.");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  let result: ChatAnswer | undefined;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += value;
      let newline = buffer.indexOf("\n");
      while (newline >= 0) {
        const line = buffer.slice(0, newline);
        buffer = buffer.slice(newline + 1);
        if (line.trim()) {
          const event: ChatEvent = JSON.parse(line);
          if (event.type === "error") throw new Error(event.message);
          if (event.type === "result") result = event.result;
          else onEvent(event);
        }
        newline = buffer.indexOf("\n");
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
  if (!result)
    throw new Error("The reply was interrupted. Send your question again.");
  return result;
}

type ChatTurn = ChatAnswer & { question: string };
type Opportunity = { id: string; role?: string; company?: string };
const courseSource = "course-materials";
type SourceDocument = {
  opportunity_id?: string;
  repository?: string;
  collection?: string;
};
const starters = [
  {
    icon: GitBranch,
    title: "Compare authentication across projects",
    question:
      "Which authentication mechanisms do I use across all my projects? Cite the implementation in each repository and tell me where indexed evidence is inconclusive.",
  },
  {
    icon: Code2,
    title: "Explain a project decision",
    question:
      "Which design decision in my projects could I explain in a technical interview? Show the evidence.",
  },
  {
    icon: ListChecks,
    title: "Find a practice gap",
    question:
      "Based on my mock feedback and notes, what should I practice next and why?",
  },
  {
    icon: Bookmark,
    title: "Recognize an achievement",
    question:
      "Which achievements are supported by my evidence? Suggest what I should remember.",
  },
];

export function EvidenceChat({
  opportunities,
  documents,
  citations,
  demo,
  visible,
  refreshUsage,
  openLibrary,
  openGithub,
}: {
  opportunities: Opportunity[];
  documents: SourceDocument[];
  citations: (ids?: string[], labels?: Record<string, string>) => ReactNode;
  demo: boolean;
  visible: boolean;
  refreshUsage: () => Promise<void>;
  openLibrary: () => void;
  openGithub: () => void;
}) {
  const [tab, setTab] = useState<"chat" | "memory">("chat");
  const [selectedScope, setSelectedScope] = useState("");
  const [selectedRepo, setSelectedRepo] = useState("");
  const [conversations, setConversations] = useState<
    Record<string, ChatTurn[]>
  >({});
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState("");
  const [preview, setPreview] = useState("");
  const [stage, setStage] = useState("");
  const controller = useRef<AbortController | null>(null);
  const followTail = useRef(true);
  useEffect(() => () => controller.current?.abort(), []);
  const [error, setError] = useState("");
  const [notes, setNotes] = useState<Note[]>([]);
  const [noteLoading, setNoteLoading] = useState(true);
  const [noteError, setNoteError] = useState("");
  const [noteRevision, setNoteRevision] = useState(0);
  const [noteDraft, setNoteDraft] = useState<NoteDraft | null>(null);
  const [saved, setSaved] = useState<Record<string, string>>({});
  const transcript = useRef<HTMLDivElement>(null);
  const prompt = useRef<HTMLTextAreaElement>(null);
  const scope = opportunities.some((item) => item.id === selectedScope)
    ? selectedScope
    : "";
  const scopedDocuments = documents.filter(
    (doc) => !doc.opportunity_id || doc.opportunity_id === scope,
  );
  const repositories = [
    ...new Set(
      scopedDocuments.flatMap((doc) =>
        doc.repository ? [doc.repository.toLowerCase()] : [],
      ),
    ),
  ].sort();
  const repository = repositories.includes(selectedRepo) ? selectedRepo : "";
  const hasCourseMaterials = scopedDocuments.some(
    (doc) => doc.collection === courseCollection,
  );
  const courseOnly = hasCourseMaterials && selectedRepo === courseSource;
  const scopeKey = JSON.stringify([
    scope,
    courseOnly ? courseSource : repository,
  ]);
  const turns = conversations[scopeKey] ?? [];
  const availableDocuments = scopedDocuments.filter((doc) =>
    courseOnly
      ? doc.collection === courseCollection
      : !repository || doc.repository?.toLowerCase() === repository,
  );
  const turnCount = turns.length;

  useEffect(() => {
    if (!visible) return;
    let active = true;
    setNoteLoading(true);
    setNoteError("");
    request<Note[]>("/technical-memory")
      .then((value) => {
        if (active) setNotes(value);
      })
      .catch((cause) => {
        if (active)
          setNoteError(
            cause instanceof Error
              ? cause.message
              : "Couldn’t load your notes.",
          );
      })
      .finally(() => {
        if (active) setNoteLoading(false);
      });
    return () => {
      active = false;
    };
  }, [visible, noteRevision]);

  useEffect(() => {
    const log = transcript.current;
    if (
      visible &&
      tab === "chat" &&
      log &&
      followTail.current &&
      (turnCount || pending)
    )
      log.scrollTop = log.scrollHeight;
  }, [visible, tab, scopeKey, turnCount, pending, preview]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const question = draft.trim();
    if (!question || controller.current) return;
    setError("");
    setPending(question);
    setStage("Searching your evidence");
    setPreview("");
    followTail.current = true;
    const abort = new AbortController();
    controller.current = abort;
    try {
      const result = await readReply(
        {
          question,
          opportunity_id: scope || null,
          repository: repository || null,
          course_only: courseOnly,
          history: turns
            .slice(-4)
            .map(({ question, answer }) => ({ question, answer })),
        },
        abort.signal,
        (event) => {
          if (event.type === "status") setStage(event.message);
          if (event.type === "preview") setPreview(event.text);
        },
      );
      setConversations((current) => ({
        ...current,
        [scopeKey]: [...(current[scopeKey] ?? []), { question, ...result }],
      }));
      setDraft("");
    } catch (cause) {
      if (!abort.signal.aborted)
        setError(
          cause instanceof Error
            ? cause.message
            : "Couldn’t get a reply. Try again.",
        );
    } finally {
      controller.current = null;
      setPending("");
      setPreview("");
      void refreshUsage().catch(() => {});
    }
  }

  function changeScope(opportunityId: string, repo: string) {
    followTail.current = true;
    setSelectedScope(opportunityId);
    setSelectedRepo(repo);
    setDraft("");
    setError("");
  }

  return (
    <div className={styles.chatSurface} hidden={!visible}>
      <div className="page-heading">
        <div>
          <h1>Evidence chat</h1>
          <p>
            Ask about your code, career, and interview practice. Open a source
            to check the answer.
          </p>
        </div>
      </div>
      <div className={styles.tabs} aria-label="Evidence workspace views">
        <button aria-pressed={tab === "chat"} onClick={() => setTab("chat")}>
          <MessageSquare /> Conversation
        </button>
        <button
          aria-pressed={tab === "memory"}
          onClick={() => setTab("memory")}
        >
          <Bookmark /> Technical memory
        </button>
      </div>
      {tab === "memory" ? (
        <TechnicalMemory
          notes={notes}
          loading={noteLoading}
          loadError={noteError}
          reload={() => setNoteRevision((n) => n + 1)}
          draft={noteDraft}
          setDraft={setNoteDraft}
          onSaved={(note, key) => {
            setNotes((current) => [
              note,
              ...current.filter((n) => n.id !== note.id),
            ]);
            if (key) setSaved((current) => ({ ...current, [key]: note.id }));
          }}
          onRemoved={(id) =>
            setNotes((current) => current.filter((n) => n.id !== id))
          }
        />
      ) : (
        <div className={styles.workspace}>
          <aside className={styles.context} aria-label="Conversation context">
            <div className={styles.sideSection}>
              <h2>Search context</h2>
              <label>
                Opportunity
                <select
                  disabled={!!pending}
                  value={scope}
                  onChange={(e) => changeScope(e.target.value, "")}
                >
                  <option value="">Shared evidence</option>
                  {opportunities.map((item) => (
                    <option key={item.id} value={item.id}>
                      {[item.role, item.company].filter(Boolean).join(" at ") ||
                        "Opportunity"}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Sources
                <select
                  disabled={
                    !!pending || (!repositories.length && !hasCourseMaterials)
                  }
                  value={courseOnly ? courseSource : repository}
                  onChange={(e) => changeScope(scope, e.target.value)}
                >
                  <option value="">All sources</option>
                  {hasCourseMaterials && (
                    <option value={courseSource}>Course materials</option>
                  )}
                  {repositories.map((repo) => (
                    <option key={repo}>{repo}</option>
                  ))}
                </select>
              </label>
              <p>
                {courseOnly
                  ? "Searches your indexed course files."
                  : repository
                    ? "Searches this repository alongside your technical memory and practice feedback."
                    : scope
                      ? "Includes shared evidence and files attached to this opportunity."
                      : "Includes shared files, notes, and practice topics. Choose an opportunity to include its files."}
              </p>
            </div>
            <div className={styles.sideSection}>
              <h3>Available sources</h3>
              <button className={styles.sourceRow} onClick={openLibrary}>
                <FileText />
                <span>Indexed files</span>
                <strong>{availableDocuments.length}</strong>
                <ArrowRight />
              </button>
              <button
                className={styles.sourceRow}
                onClick={() => setTab("memory")}
              >
                <Bookmark />
                <span>Saved notes</span>
                <strong>{noteLoading || noteError ? "—" : notes.length}</strong>
                <ArrowRight />
              </button>
              {!demo && (
                <button className={styles.sideAction} onClick={openGithub}>
                  <GitBranch /> Import from GitHub
                </button>
              )}
            </div>
          </aside>
          <section className={styles.chat} aria-label="Conversation">
            <header className={styles.chatHead}>
              <span>
                <BookOpen size={18} /> Conversation
              </span>
              {turnCount > 0 && (
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={!!pending}
                  onClick={() => {
                    setConversations((current) => ({
                      ...current,
                      [scopeKey]: [],
                    }));
                    setError("");
                    setDraft("");
                    prompt.current?.focus();
                  }}
                >
                  <RotateCcw size={14} /> New chat
                </Button>
              )}
            </header>
            {!turnCount && !pending && (
              <div className={styles.starters}>
                <h2>Ask about your evidence</h2>
                <p>Search your repositories, documents, and technical notes.</p>
                <div>
                  {starters.map(({ icon: Icon, title, question }) => (
                    <button
                      key={title}
                      onClick={() => {
                        setDraft(question);
                        prompt.current?.focus();
                      }}
                    >
                      <Icon />
                      <span>{title}</span>
                      <ArrowRight />
                    </button>
                  ))}
                </div>
              </div>
            )}
            <div
              className={styles.transcript}
              hidden={!turnCount && !pending}
              ref={transcript}
              onScroll={(event) => {
                const log = event.currentTarget;
                followTail.current =
                  log.scrollHeight - log.scrollTop - log.clientHeight < 90;
              }}
              role="region"
              aria-label="Messages"
              tabIndex={turnCount || pending ? 0 : -1}
            >
              {turns.map((turn, i) => (
                <article key={i} className={styles.turn}>
                  <div className={styles.question}>
                    <strong>Your question</strong>
                    <p>{turn.question}</p>
                  </div>
                  <div className={styles.reply}>
                    <strong>InterviewOps</strong>
                    <ReplyText text={turn.answer} />
                    {turn.coverage && (
                      <details className={styles.coverage}>
                        <summary>
                          Repository coverage ·{" "}
                          {turn.coverage.matched_repository_count ??
                            turn.coverage.matched_repositories.length}{" "}
                          with matching evidence
                        </summary>
                        <p>
                          {turn.coverage.repositories_searched ??
                            turn.coverage.repositories_considered}{" "}
                          of {turn.coverage.repositories_considered} indexed
                          repositories searched.
                        </p>
                        {turn.coverage.matched_repositories.length > 0 && (
                          <p>
                            Matches:{" "}
                            {turn.coverage.matched_repositories.join(", ")}
                          </p>
                        )}
                        {!!turn.coverage.unmatched_repositories?.length && (
                          <p>
                            Evidence inconclusive:{" "}
                            {turn.coverage.unmatched_repositories.join(", ")}
                          </p>
                        )}
                        {turn.coverage.truncated && (
                          <p>
                            Search reached its limit. Select a repository to
                            investigate further.
                          </p>
                        )}
                      </details>
                    )}
                    {turn.citations.length > 0 ? (
                      <div className={styles.references}>
                        {citations(turn.citations, turn.source_labels)}
                      </div>
                    ) : (
                      <button className="text-button" onClick={openLibrary}>
                        Open evidence library <ArrowRight size={14} />
                      </button>
                    )}
                    {turn.memory_suggestions?.map((suggestion, index) => {
                      const key = JSON.stringify([
                        scopeKey,
                        i,
                        turn.question,
                        suggestion,
                      ]);
                      const isSaved = notes.some((n) => n.id === saved[key]);
                      return (
                        <div key={index} className={styles.suggestion}>
                          <Bookmark size={16} />
                          <div>
                            <small>Suggested note</small>
                            <strong>{suggestion.title}</strong>
                            <p>{suggestion.detail}</p>
                            <button
                              className="text-button"
                              disabled={isSaved}
                              onClick={() => {
                                setNoteDraft({
                                  ...suggestion,
                                  suggestionKey: key,
                                });
                                setTab("memory");
                              }}
                            >
                              {isSaved ? (
                                <>
                                  <Check size={14} /> Saved to memory
                                </>
                              ) : (
                                <>
                                  Review and save <ArrowRight size={14} />
                                </>
                              )}
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </article>
              ))}
              {pending && (
                <div className={styles.turn}>
                  <div className={styles.question}>
                    <strong>Your question</strong>
                    <p>{pending}</p>
                  </div>
                  <div className={styles.reply}>
                    <div className={styles.progress} role="status">
                      <Loader2 className="spin" size={16} />
                      {preview
                        ? "Drafting · checking sources when complete"
                        : stage}
                    </div>
                    {preview && <ReplyText text={preview} />}
                  </div>
                </div>
              )}
            </div>
            <form className={styles.composer} onSubmit={submit}>
              <label htmlFor="evidence-question">Your question</label>
              <textarea
                id="evidence-question"
                ref={prompt}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
                    e.preventDefault();
                    e.currentTarget.form?.requestSubmit();
                  }
                }}
                maxLength={1200}
                rows={2}
                readOnly={!!pending}
                placeholder="Ask about your projects, skills, or next steps…"
              />
              <div className={styles.composerFoot}>
                <span>
                  {demo
                    ? "Demo replies quote retrieved passages."
                    : "Ctrl / ⌘ + Enter to send"}
                </span>
                {pending ? (
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => controller.current?.abort()}
                  >
                    <Square size={14} /> Stop reply
                  </Button>
                ) : (
                  <Button type="submit" disabled={!draft.trim()}>
                    <ArrowUp size={16} /> Send question
                  </Button>
                )}
              </div>
              {error && (
                <p className={styles.error} role="alert">
                  {error}
                </p>
              )}
            </form>
          </section>
        </div>
      )}
    </div>
  );
}
