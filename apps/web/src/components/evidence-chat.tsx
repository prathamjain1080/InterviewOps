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
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { post, request } from "@/lib/api";
import {
  TechnicalMemory,
  type Note,
  type NoteData,
  type NoteDraft,
} from "./technical-memory";
import styles from "./evidence-chat.module.css";

type ChatAnswer = {
  answer: string;
  citations: string[];
  memory_suggestions?: NoteData[];
};
type ChatTurn = ChatAnswer & { question: string };
type Opportunity = { id: string; role?: string; company?: string };
type SourceDocument = { opportunity_id?: string; repository?: string };
const starters = [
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
  citations: (ids?: string[]) => ReactNode;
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
  const scopeKey = JSON.stringify([scope, repository]);
  const turns = conversations[scopeKey] ?? [];
  const availableDocuments = scopedDocuments.filter(
    (doc) => !repository || doc.repository?.toLowerCase() === repository,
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
    if (visible && tab === "chat" && log && (turnCount || pending))
      log.scrollTop = log.scrollHeight;
  }, [visible, tab, scopeKey, turnCount, pending]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const question = draft.trim();
    if (!question || pending) return;
    setError("");
    setPending(question);
    try {
      const result = await post<ChatAnswer>("/evidence/chat", {
        question,
        opportunity_id: scope || null,
        repository: repository || null,
        history: turns
          .slice(-4)
          .map(({ question, answer }) => ({ question, answer })),
      });
      setConversations((current) => ({
        ...current,
        [scopeKey]: [...(current[scopeKey] ?? []), { question, ...result }],
      }));
      setDraft("");
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "Couldn’t get a reply. Try again.",
      );
    } finally {
      setPending("");
      void refreshUsage().catch(() => {});
    }
  }

  function changeScope(opportunityId: string, repo: string) {
    setSelectedScope(opportunityId);
    setSelectedRepo(repo);
    setDraft("");
    setError("");
  }

  return (
    <div hidden={!visible}>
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
                Repository
                <select
                  disabled={!!pending || !repositories.length}
                  value={repository}
                  onChange={(e) => changeScope(scope, e.target.value)}
                >
                  <option value="">All sources</option>
                  {repositories.map((repo) => (
                    <option key={repo}>{repo}</option>
                  ))}
                </select>
              </label>
              <p>
                {repository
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
                <h2>
                  What can your work
                  <br />
                  show an interviewer?
                </h2>
                <p>
                  Start with a project, an achievement, or a skill you want to
                  strengthen.
                </p>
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
              role="log"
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
                    <p>{turn.answer}</p>
                    {turn.citations.length > 0 ? (
                      <div className={styles.references}>
                        {citations(turn.citations)}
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
                  <div className={styles.progress}>
                    <Loader2 className="spin" size={16} /> Searching your
                    evidence…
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
                <Button type="submit" disabled={!draft.trim() || !!pending}>
                  <ArrowUp size={16} /> Send question
                </Button>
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
