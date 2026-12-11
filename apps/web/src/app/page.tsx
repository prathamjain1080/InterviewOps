"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import {
  Activity,
  ArrowLeft,
  ArrowUpRight,
  AudioLines,
  BookOpen,
  CalendarDays,
  Check,
  ChevronRight,
  CircleHelp,
  Clock3,
  Code2,
  FileText,
  FolderOpen,
  GitBranch,
  LayoutDashboard,
  Loader2,
  LogOut,
  Mail,
  MessageSquare,
  Mic,
  MoreHorizontal,
  Plus,
  Search,
  Settings2,
  ShieldCheck,
  Target,
  Upload,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  OpenRouterCostAmount,
  OpenRouterCosts,
} from "@/components/openrouter-costs";
import {
  InterviewRoom,
  SavedAnswers,
  type SavedAnswer,
} from "@/components/interview-room";
import {
  InterviewScorecard,
  type Evaluation,
} from "@/components/interview-scorecard";
import { StudyPractice } from "@/components/study-practice";
import { EvidenceChat } from "@/components/evidence-chat";
import {
  CourseFolderUpload,
  courseCollection,
} from "@/components/course-folder-upload";
import { EvidenceLibrary } from "@/components/evidence-library";
import { GithubImport } from "@/components/github-import";
import { API, request, post } from "@/lib/api";

type Track =
  | "project"
  | "behavioral"
  | "system-design"
  | "software-fundamentals"
  | "ai-systems"
  | "algorithm-reasoning";
type PrepTask = {
  title: string;
  minutes: number;
  skill: string;
  rationale: string;
  citations: string[];
};
type InterviewDraft = { answer: string; code: string; transcript: string };
const emptyDraft: InterviewDraft = { answer: "", code: "", transcript: "" };
type Item = {
  id: string;
  kind: string;
  version: number;
  created_at: string;
  opportunity_id?: string;
  company?: string;
  role?: string;
  track?: Track;
  status?: string;
  title?: string;
  minutes?: number;
  skill?: string;
  rationale?: string;
  citations?: string[];
  name?: string;
  active?: boolean;
  chunks?: number;
  collection?: string;
  repository?: string;
  path?: string;
  folder?: string;
  filename?: string;
  result?: {
    commit?: string;
    processed?: number;
    total?: number;
    indexed?: number;
    skipped?: number;
  };
  document_version?: number;
  starts_at?: string;
  timezone?: string;
  workflow?: string;
  stage?: string;
  error?: string;
  source_ids?: string[];
  brief?: {
    summary: string;
    competencies: string[];
    uncertainties: string[];
    citations: string[];
  };
  plan?: { tasks: PrepTask[] };
  question?: { question: string; competency: string };
  answers?: SavedAnswer[];
  evaluation?: Evaluation;
  interrupt?: { type: string; message?: string; questions?: string[] };
  type?: string;
  payload?: {
    summary?: string;
    start?: string;
    end?: string;
    timezone?: string;
    to?: string;
    subject?: string;
    body?: string;
  };
  run_id?: string;
  scheduled_start?: string;
};
type Dashboard = {
  records: Item[];
  usage: {
    calls: number;
    input_tokens: number;
    output_tokens: number;
    reported_cost: number;
    unpriced_calls: number;
  };
};
type User = { id: string; name: string; email: string; mode: string };
type Source = {
  content: string;
  source: {
    name: string;
    path?: string;
    page?: number;
    section?: string;
    version?: number;
    url?: string;
    line?: number;
  };
  collection: string;
};
type View =
  | "overview"
  | "opportunities"
  | "practice"
  | "library"
  | "chat"
  | "approvals"
  | "integrations";
const tracks: { id: Track; label: string }[] = [
  { id: "project", label: "Project deep dive" },
  { id: "system-design", label: "System design" },
  { id: "ai-systems", label: "AI engineering" },
  { id: "software-fundamentals", label: "Software fundamentals" },
  { id: "algorithm-reasoning", label: "Algorithm reasoning" },
  { id: "behavioral", label: "Behavioral" },
];
const trackName = (id?: string) =>
  tracks.find((t) => t.id === id)?.label || "Interview preparation";
const date = (value?: string) =>
  value
    ? new Date(value).toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
      })
    : "Not scheduled";

function Modal({
  title,
  children,
  close,
}: {
  title: string;
  children: ReactNode;
  close: () => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement;
    ref.current?.focus();
    const handle = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
      if (event.key === "Tab") {
        const items = ref.current?.querySelectorAll<HTMLElement>(
          "button,input,select,textarea,a[href]",
        );
        if (!items?.length) return;
        const first = items[0],
          last = items[items.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", handle);
    return () => {
      document.removeEventListener("keydown", handle);
      previous?.focus();
    };
  }, [close]);
  return (
    <div className="overlay" onClick={close}>
      <div
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-label={title}
        tabIndex={-1}
        ref={ref}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="section-head">
          <h2>{title}</h2>
          <Button
            variant="ghost"
            size="icon"
            aria-label="Close"
            onClick={close}
          >
            <X size={20} />
          </Button>
        </div>
        {children}
      </div>
    </div>
  );
}

export default function Home() {
  const [user, setUser] = useState<User | null>(null),
    [ready, setReady] = useState(false),
    [mode, setMode] = useState("");
  const [data, setData] = useState<Dashboard>({
    records: [],
    usage: {
      calls: 0,
      input_tokens: 0,
      output_tokens: 0,
      reported_cost: 0,
      unpriced_calls: 0,
    },
  });
  const [view, setView] = useState<View>("overview"),
    [selected, setSelected] = useState(""),
    [track, setTrack] = useState<Track>("project");
  const [activeRun, setActiveRun] = useState<Item | null>(null);
  const [practiceMode, setPracticeMode] = useState<"interview" | "practice">(
    "interview",
  );
  const [drafts, setDrafts] = useState<Record<string, InterviewDraft>>({});
  const [submitting, setSubmitting] = useState(false);
  const [clarification, setClarification] = useState("");
  const [sharedPractice, setSharedPractice] = useState(false);
  const turnKey = activeRun
    ? `${activeRun.id}:${activeRun.answers?.length ?? 0}`
    : "";
  const draft = drafts[turnKey] ?? emptyDraft;
  const updateDraft = (patch: Partial<InterviewDraft>) =>
    setDrafts((previous) => ({
      ...previous,
      [turnKey]: { ...(previous[turnKey] ?? emptyDraft), ...patch },
    }));
  const [busy, setBusy] = useState(false),
    [notice, setNotice] = useState(""),
    [error, setError] = useState("");
  const [modal, setModal] = useState<
    | "opportunity"
    | "upload"
    | "course-folder"
    | "round"
    | "schedule"
    | "email"
    | "github"
    | null
  >(null);
  const courseUploading = useRef(false);
  const [uploadingCourse, setUploadingCourse] = useState(false);
  const [editingRound, setEditingRound] = useState<Item | null>(null);
  const [source, setSource] = useState<Source | null>(null),
    [sourceLoading, setSourceLoading] = useState(false);
  const [connections, setConnections] = useState<{
    google: boolean;
    github: boolean;
    github_repositories: string[];
    speech: boolean;
  } | null>(null);
  const [checks, setChecks] = useState<
    { name: string; ok: boolean; detail: string }[]
  >([]);
  const [emails, setEmails] = useState<
    { id: string; subject: string; from: string; snippet: string }[]
  >([]);
  const closeModal = useCallback(() => {
      setModal(null);
      setEditingRound(null);
    }, []),
    closeSource = useCallback(() => setSource(null), []);
  const closeCourseModal = useCallback(() => {
    if (!courseUploading.current) closeModal();
  }, [closeModal]);
  const refresh = useCallback(async () => {
    const dashboard = await request<Dashboard>("/dashboard");
    setData(dashboard);
  }, []);
  const act = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await fn();
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    request<{ mode: string }>("/health")
      .then((h) => setMode(h.mode))
      .catch(() =>
        setError(
          "The API is unavailable. Start the backend and worker using the README.",
        ),
      );
    request<User>("/auth/me")
      .then((u) => {
        setUser(u);
        setMode(u.mode);
        return refresh();
      })
      .catch(() => {})
      .finally(() => setReady(true));
    if (new URLSearchParams(location.search).get("view") === "integrations")
      setView("integrations");
  }, [refresh]);
  const running = data.records.some(
    (r) => r.kind === "run" && ["queued", "running"].includes(r.status || ""),
  );
  useEffect(() => {
    if (!user || !running) return;
    const timer = setInterval(() => refresh().catch(() => {}), 1800);
    return () => clearInterval(timer);
  }, [running, user, refresh]);
  useEffect(() => {
    if (!activeRun || !["queued", "running"].includes(activeRun.status || ""))
      return;
    const stream = new EventSource(`${API}/runs/${activeRun.id}/events`, {
      withCredentials: true,
    });
    stream.addEventListener("progress", (event) => {
      const next: Item = JSON.parse((event as MessageEvent).data);
      setActiveRun((current) =>
        current?.id === activeRun.id ? next : current,
      );
      if (["completed", "failed", "waiting"].includes(next.status || "")) {
        stream.close();
        refresh().catch(() => {});
      }
    });
    return () => stream.close();
  }, [activeRun?.id, activeRun?.status, refresh]);
  useEffect(() => {
    if (user)
      request<{
        google: boolean;
        github: boolean;
        github_repositories: string[];
        speech: boolean;
      }>("/integrations")
        .then(setConnections)
        .catch(() => {});
  }, [user, view]);
  const opportunities = data.records.filter((r) => r.kind === "opportunity"),
    tasks = data.records.filter((r) => r.kind === "task"),
    rounds = data.records
      .filter((r) => r.kind === "round")
      .sort((a, b) => (a.starts_at || "").localeCompare(b.starts_at || ""));
  const approvals = data.records.filter((r) => r.kind === "approval"),
    runs = data.records.filter((r) => r.kind === "run"),
    documents = data.records.filter((r) => r.kind === "document" && r.active);
  const opportunity =
    opportunities.find((o) => o.id === selected) || opportunities[0];
  const relevantTasks = tasks.filter(
      (t) => t.opportunity_id === opportunity?.id && t.status !== "superseded",
    ),
    latestPrep = runs.find(
      (r) =>
        r.opportunity_id === opportunity?.id && r.workflow === "preparation",
    );
  const pending = approvals.filter((a) => a.status === "pending");
  const displaySource = (id: string) => {
    setSourceLoading(true);
    request<Source>(`/sources/${id}`)
      .then(setSource)
      .catch((e) => setError(e.message))
      .finally(() => setSourceLoading(false));
  };
  const citations = (ids?: string[], labels?: Record<string, string>) =>
    ids?.length ? (
      <span className="citations">
        {ids.map((id, i) => (
          <button
            key={id}
            onClick={() => displaySource(id)}
            aria-label={
              labels?.[id]
                ? `Open source ${i + 1}: ${labels[id]}`
                : `Open source ${i + 1}`
            }
          >
            <span className="source-index">{i + 1}</span>
            {labels?.[id] || "Source"}
          </button>
        ))}
      </span>
    ) : null;
  const startMock = () =>
    act(async () => {
      if (!opportunity) throw new Error("Add an opportunity first");
      const run = await post<Item>("/mocks", {
        opportunity_id: opportunity.id,
        track,
      });
      setActiveRun(run);
      setPracticeMode("interview");
      setView("practice");
    });
  const submitAnswer = async () => {
    if (!activeRun || submitting) return;
    setSubmitting(true);
    await act(async () => {
      const path = `/runs/${activeRun.id}`;
      let updated: Item;
      try {
        updated = await post<Item>(`${path}/resume`, {
          value: draft.answer,
          code: draft.code,
          expected_version: activeRun.version,
        });
      } catch (error) {
        const latest = await request<Item>(path).catch(() => null);
        if (latest && latest.version > activeRun.version) {
          setActiveRun((current) =>
            current?.id === latest.id && current.version < latest.version
              ? latest
              : current,
          );
        }
        throw error;
      }
      setActiveRun((current) =>
        current?.id === activeRun.id ? updated : current,
      );
      setDrafts((previous) => {
        const next = { ...previous };
        delete next[turnKey];
        return next;
      });
    });
    setSubmitting(false);
  };
  const retryMock = (run: Item) =>
    act(async () => {
      const updated = await post<Item>(`/runs/${run.id}/retry`, {
        expected_version: run.version,
      });
      setActiveRun((current) => (current?.id === run.id ? updated : current));
    });
  const requestReview = (run: Item) =>
    act(async () => {
      const updated = await post<Item>(`/mocks/${run.id}/review`, {
        expected_version: run.version,
      });
      setActiveRun((current) => (current?.id === run.id ? updated : current));
    });
  const mockRun =
    activeRun &&
    (activeRun.workflow === "mock" || activeRun.workflow === "mock-review")
      ? activeRun
      : null;
  const mockOpportunity = mockRun
    ? opportunities.find((item) => item.id === mockRun.opportunity_id)
    : null;
  const mockSessions = runs.filter(
    (item) => item.workflow === "mock" || item.workflow === "mock-review",
  );
  const formSubmit =
    (handler: (form: FormData) => Promise<void>) =>
    (event: FormEvent<HTMLFormElement>) => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      act(async () => {
        await handler(form);
        setModal(null);
      });
    };

  if (!ready)
    return (
      <div className="loading">
        <Loader2 className="spin" />
        Opening your workspace…
      </div>
    );
  if (!user)
    return (
      <main className="welcome">
        <div className="brand">
          <span className="brand-mark">
            <AudioLines />
          </span>
          InterviewOps
        </div>
        <div className="welcome-body">
          <span className="eyebrow">For software & AI engineers</span>
          <h1>Practice for your next engineering interview</h1>
          <p>
            Practice follow-up questions about your projects, compare your
            answers with stronger examples, and plan what to study next.
          </p>
          <div className="welcome-actions">
            {mode === "demo" ? (
              <Button
                disabled={busy}
                onClick={() =>
                  act(async () => {
                    await post("/auth/demo");
                    setUser(await request<User>("/auth/me"));
                  })
                }
              >
                Explore the demo
              </Button>
            ) : (
              <Button
                onClick={() => {
                  location.href = API + "/auth/google";
                }}
              >
                Continue with Google
              </Button>
            )}
          </div>
          {error && (
            <p role="alert" className="error-inline">
              {error}
            </p>
          )}
          <p className="fine">
            {mode === "demo"
              ? "Demo uses seeded examples. No paid calls, emails, or calendar writes."
              : "Your documents and interview workspaces stay scoped to your account."}
          </p>
          <div className="welcome-features">
            <span>
              <BookOpen />
              Evidence-backed preparation
            </span>
            <span>
              <Mic />
              Adaptive voice practice
            </span>
            <span>
              <CalendarDays />
              Calendar planning
            </span>
          </div>
        </div>
        <aside
          className="welcome-aside"
          aria-label="Example mock interview review"
        >
          <div className="sample-label">
            <FileText size={16} /> Sample answer review
          </div>
          <div className="sample-turn">
            <span className="question-index">Q01</span>
            <h2>
              What if a tool call succeeds just before the worker crashes?
            </h2>
          </div>
          <dl className="sample-notes">
            <div>
              <dt>Your answer</dt>
              <dd>Save a checkpoint before calling the tool.</dd>
            </div>
            <div>
              <dt>What’s missing</dt>
              <dd>
                A checkpoint cannot tell you whether the external action
                actually happened.
              </dd>
            </div>
            <div className="sample-example">
              <dt>Stronger answer</dt>
              <dd>
                Save a stable operation ID before calling the tool. On recovery,
                check the external outcome or reuse the same idempotency key
                before attempting the action again.
              </dd>
            </div>
          </dl>
        </aside>
        <footer className="favicon-credit">
          Favicon by <a href="https://icons8.com">Icons8</a>
        </footer>
      </main>
    );

  const nav = [
    { id: "overview", label: "Overview", icon: LayoutDashboard },
    { id: "opportunities", label: "Opportunities", icon: FolderOpen },
    { id: "practice", label: "Mock interviews", icon: AudioLines },
    { id: "library", label: "Evidence library", icon: BookOpen },
    { id: "chat", label: "Evidence chat", icon: MessageSquare },
    { id: "approvals", label: "Approvals", icon: ShieldCheck },
    { id: "integrations", label: "Connections & usage", icon: Settings2 },
  ] as const;
  return (
    <div className="app-shell">
      <a className="skip-link" href="#workspace-content">
        Skip to content
      </a>
      <aside className="sidebar">
        <a href="/" className="brand">
          <span className="brand-mark">
            <AudioLines size={22} />
          </span>
          InterviewOps
        </a>
        <span className="workspace-label">Personal workspace</span>
        <nav aria-label="Workspace">
          {nav.map((n) => (
            <button
              key={n.id}
              className={view === n.id ? "nav-item active" : "nav-item"}
              aria-current={view === n.id ? "page" : undefined}
              onClick={() => setView(n.id)}
            >
              <n.icon size={19} />
              {n.label}
              {n.id === "approvals" && pending.length > 0 && (
                <span className="nav-count">{pending.length}</span>
              )}
            </button>
          ))}
        </nav>
        <div className="profile">
          <span className="avatar">
            {user.name
              .split(" ")
              .map((x) => x[0])
              .slice(0, 2)
              .join("")}
          </span>
          <div>
            <strong>{user.name}</strong>
            <small>
              {user.mode === "demo" ? "Demo workspace" : "Personal account"}
            </small>
          </div>
          <button
            aria-label="Sign out"
            onClick={() =>
              act(async () => {
                await post("/auth/logout");
                setUser(null);
                setActiveRun(null);
                setDrafts({});
              })
            }
          >
            <LogOut size={17} />
          </button>
        </div>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <span>
            Workspace <ChevronRight size={15} />{" "}
            <strong>{nav.find((n) => n.id === view)?.label}</strong>
          </span>
          <div>
            {mode === "demo" && (
              <span className="demo-badge">Demo · sample data</span>
            )}
            <span className="local-date">
              {new Date().toLocaleDateString(undefined, {
                month: "short",
                day: "numeric",
              })}
            </span>
          </div>
        </header>
        <main className="content" id="workspace-content" tabIndex={-1}>
          {(error || notice) && (
            <div
              role={error ? "alert" : "status"}
              className={`notice ${error ? "error" : ""}`}
            >
              <span>{error || notice}</span>
              <button
                aria-label="Dismiss message"
                onClick={() => {
                  setError("");
                  setNotice("");
                }}
              >
                <X size={17} />
              </button>
            </div>
          )}
          {sourceLoading && (
            <div className="notice">
              <Loader2 size={16} className="spin" />
              Loading source…
            </div>
          )}
          {view === "overview" && (
            <>
              <div className="page-heading">
                <div>
                  <h1>Interview overview</h1>
                  <p>
                    Your opportunities, evidence, and next steps in one place.
                  </p>
                </div>
                <Button onClick={() => setModal("opportunity")}>
                  <Plus size={17} /> Add opportunity
                </Button>
              </div>
              <div className="overview-grid">
                <section className="practice-hero">
                  <div className="hero-top">
                    <span className="tag dark-tag">Mock interview</span>
                    <span className="hero-duration">6 questions</span>
                  </div>
                  <h2>Practice a technical interview</h2>
                  <p>
                    Answer questions about your projects and get feedback with
                    examples of stronger responses.
                  </p>
                  <div className="hero-bottom">
                    <Button
                      className="light-button"
                      onClick={() => {
                        setView("practice");
                      }}
                    >
                      <Mic size={17} /> Open mock interviews
                    </Button>
                    <span>Software & AI engineering</span>
                  </div>
                </section>
                <section className="panel next-round">
                  <div className="section-head">
                    <h3>
                      <CalendarDays size={18} /> Upcoming rounds
                    </h3>
                    <button
                      className="text-button"
                      onClick={() => setModal("round")}
                    >
                      Add round
                    </button>
                  </div>
                  {rounds.length ? (
                    rounds.slice(0, 3).map((r) => (
                      <div className="round-row" key={r.id}>
                        <span className="date-tile">
                          {new Date(r.starts_at!).toLocaleDateString(
                            undefined,
                            { month: "short" },
                          )}
                          <strong>{new Date(r.starts_at!).getDate()}</strong>
                        </span>
                        <div>
                          <strong>{r.title}</strong>
                          <p>
                            {
                              opportunities.find(
                                (o) => o.id === r.opportunity_id,
                              )?.company
                            }{" "}
                            · {date(r.starts_at)}
                          </p>
                        </div>
                      </div>
                    ))
                  ) : (
                    <div className="empty-small">
                      <CalendarDays size={30} />
                      <strong>No upcoming rounds</strong>
                      <p>
                        Add an interview round to plan preparation around a real
                        deadline.
                      </p>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => setModal("round")}
                        disabled={!opportunity}
                      >
                        Add your first round
                      </Button>
                    </div>
                  )}
                </section>
              </div>
              <div className="stats-row">
                <div>
                  <span>
                    <strong>{opportunities.length}</strong>
                    <small>Active opportunities</small>
                  </span>
                </div>
                <div>
                  <span>
                    <strong>
                      {tasks.filter((t) => t.status === "todo").length}
                    </strong>
                    <small>Preparation tasks</small>
                  </span>
                </div>
                <div>
                  <span>
                    <strong>
                      {
                        runs.filter(
                          (r) =>
                            r.workflow === "mock" && r.status === "completed",
                        ).length
                      }
                    </strong>
                    <small>Completed mocks</small>
                  </span>
                </div>
                <div>
                  <span>
                    <strong>{documents.length}</strong>
                    <small>Evidence documents</small>
                  </span>
                </div>
              </div>
              <div className="section-head section-space">
                <div>
                  <h2>Your opportunities</h2>
                </div>
                <button
                  className="text-button"
                  onClick={() => setView("opportunities")}
                >
                  View all <ChevronRight size={15} />
                </button>
              </div>
              <div className="opportunity-grid">
                {opportunities.map((o) => (
                  <button
                    className="opportunity-card"
                    key={o.id}
                    onClick={() => {
                      setSelected(o.id);
                      setTrack(o.track || "project");
                      setView("opportunities");
                    }}
                  >
                    <div className="card-top">
                      <span className="company-mark">
                        {o.company?.slice(0, 1)}
                      </span>
                      <span className="tag">Preparing</span>
                    </div>
                    <h3>{o.role}</h3>
                    <p>{o.company}</p>
                    <div className="card-footer">
                      <span>{trackName(o.track)}</span>
                      <ChevronRight size={17} />
                    </div>
                  </button>
                ))}
                {!opportunities.length && (
                  <div className="panel empty-small">
                    <FolderOpen />
                    <p>Add your first opportunity to start preparing.</p>
                  </div>
                )}
              </div>
              <div className="section-head section-space">
                <h2>Recent workflow activity</h2>
              </div>
              <div className="panel activity-list">
                {runs.slice(0, 5).map((r) => (
                  <button
                    key={r.id}
                    className="activity-row"
                    onClick={() => {
                      setActiveRun(r);
                      setView(
                        ["mock", "mock-review"].includes(r.workflow || "")
                          ? "practice"
                          : "opportunities",
                      );
                      if (r.opportunity_id) setSelected(r.opportunity_id);
                    }}
                  >
                    <span className="activity-icon">
                      {r.status === "completed" ? (
                        <Check size={18} />
                      ) : r.status === "queued" ? (
                        <Loader2 className="spin" size={18} />
                      ) : (
                        <GitBranch size={18} />
                      )}
                    </span>
                    <div>
                      <strong>
                        {r.workflow === "mock"
                          ? "Mock interview"
                          : r.workflow === "mock-review"
                            ? "Answer review"
                            : r.workflow === "preparation"
                              ? "Preparation plan"
                              : r.workflow === "ingestion"
                                ? "Document ingestion"
                                : "Approved action"}
                      </strong>
                      <p>{r.stage}</p>
                    </div>
                    <span className={`status status-${r.status}`}>
                      {r.status}
                    </span>
                  </button>
                ))}
                {!runs.length && (
                  <div className="empty-line">
                    Generate a preparation plan or start a mock to see the
                    agents at work.
                  </div>
                )}
              </div>
            </>
          )}
          {view === "opportunities" && (
            <>
              <div className="page-heading">
                <div>
                  <h1>Opportunities</h1>
                  <p>
                    Keep the role, interview rounds, and supporting evidence
                    together.
                  </p>
                </div>
                <Button onClick={() => setModal("opportunity")}>
                  <Plus size={17} />
                  Add opportunity
                </Button>
              </div>
              {opportunities.length > 0 ? (
                <>
                  <div className="workspace-controls">
                    <label>
                      Opportunity
                      <select
                        value={opportunity?.id || ""}
                        onChange={(e) => {
                          setSelected(e.target.value);
                          const o = opportunities.find(
                            (x) => x.id === e.target.value,
                          );
                          setTrack(o?.track || "project");
                        }}
                      >
                        {opportunities.map((o) => (
                          <option value={o.id} key={o.id}>
                            {o.company} · {o.role}
                          </option>
                        ))}
                      </select>
                    </label>
                    <Button
                      disabled={
                        busy ||
                        runs.some(
                          (r) =>
                            r.opportunity_id === opportunity?.id &&
                            r.workflow === "preparation" &&
                            r.status === "queued",
                        )
                      }
                      onClick={() =>
                        act(async () => {
                          const r = await post<Item>(
                            `/opportunities/${opportunity!.id}/prepare`,
                          );
                          setActiveRun(r);
                          setNotice(
                            "Preparation workflow queued. Keep the worker running to process it.",
                          );
                        })
                      }
                    >
                      Generate preparation
                    </Button>
                    <Button variant="outline" onClick={() => setModal("round")}>
                      <CalendarDays size={16} />
                      Add round
                    </Button>
                  </div>
                  <div className="detail-grid">
                    <section className="panel">
                      <div className="section-head">
                        <h2>Interview brief</h2>
                        <span className="tag">
                          {trackName(opportunity?.track)}
                        </span>
                      </div>
                      {latestPrep?.brief ? (
                        <>
                          <p className="brief-copy">
                            {latestPrep.brief.summary}
                          </p>
                          {citations(latestPrep.brief.citations)}
                          <h4>What to prepare</h4>
                          <ul className="plain-list">
                            {latestPrep.brief.competencies.map((c) => (
                              <li key={c}>
                                <Check size={15} />
                                {c}
                              </li>
                            ))}
                          </ul>
                          {latestPrep.brief.uncertainties.length > 0 && (
                            <div className="callout">
                              <CircleHelp size={18} />
                              <div>
                                <strong>Worth confirming</strong>
                                {latestPrep.brief.uncertainties.map((u) => (
                                  <p key={u}>{u}</p>
                                ))}
                              </div>
                            </div>
                          )}
                        </>
                      ) : (
                        <div className="empty-small">
                          <BookOpen />
                          <p>
                            Generate a preparation plan to connect the role to
                            your evidence.
                          </p>
                        </div>
                      )}
                      {latestPrep?.status === "queued" && (
                        <p className="processing">
                          <Loader2 className="spin" size={16} />
                          {latestPrep.stage}
                        </p>
                      )}
                      {latestPrep?.error && (
                        <p className="error-inline">{latestPrep.error}</p>
                      )}
                      {latestPrep?.interrupt?.type === "clarification" && (
                        <div className="callout">
                          <div>
                            <p>{latestPrep.interrupt.message}</p>
                            {latestPrep.interrupt.questions?.map((q) => (
                              <p key={q}>{q}</p>
                            ))}
                            <textarea
                              aria-label="Missing preparation context"
                              value={clarification}
                              onChange={(e) => setClarification(e.target.value)}
                            />
                            <Button
                              disabled={busy || !clarification.trim()}
                              onClick={() =>
                                act(async () => {
                                  await post(`/runs/${latestPrep.id}/resume`, {
                                    value: clarification,
                                    expected_version: latestPrep.version,
                                  });
                                  setClarification("");
                                })
                              }
                            >
                              Submit context
                            </Button>
                          </div>
                        </div>
                      )}
                    </section>
                    <section className="panel">
                      <div className="section-head">
                        <h2>Interview rounds</h2>
                      </div>
                      {rounds
                        .filter((r) => r.opportunity_id === opportunity?.id)
                        .map((r) => (
                          <div className="round-detail" key={r.id}>
                            <strong>{r.title}</strong>
                            <p>
                              {trackName(r.track)} · {date(r.starts_at)}
                            </p>
                            <small>{r.timezone}</small>
                            <button
                              className="text-button"
                              style={{ marginLeft: 16 }}
                              onClick={() => {
                                setEditingRound(r);
                                setModal("round");
                              }}
                            >
                              Edit round
                            </button>
                          </div>
                        ))}
                      {!rounds.some(
                        (r) => r.opportunity_id === opportunity?.id,
                      ) && (
                        <p className="muted">
                          No rounds yet. Add dates to coordinate preparation.
                        </p>
                      )}
                      <hr />
                      <h3>Evidence for this opportunity</h3>
                      <p className="muted">
                        Your shared resume and project documents are included
                        automatically.
                      </p>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => setModal("upload")}
                      >
                        <Upload size={15} />
                        Upload a document
                      </Button>
                    </section>
                  </div>
                  <div className="section-head section-space">
                    <h2>Preparation tasks</h2>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={!tasks.length}
                      onClick={() => setModal("schedule")}
                    >
                      <CalendarDays size={15} />
                      Plan across opportunities
                    </Button>
                  </div>
                  <div className="panel task-list">
                    {relevantTasks.map((t) => (
                      <div className="task-row" key={t.id}>
                        <button
                          className="task-check"
                          style={{ border: 0, background: "transparent" }}
                          aria-label={
                            t.status === "done"
                              ? `Reopen ${t.title}`
                              : `Complete ${t.title}`
                          }
                          disabled={busy}
                          onClick={() =>
                            act(async () => {
                              await request(`/tasks/${t.id}`, {
                                method: "PATCH",
                                body: JSON.stringify({
                                  status: t.status === "done" ? "todo" : "done",
                                  expected_version: t.version,
                                }),
                              });
                            })
                          }
                        >
                          {t.status === "done" ? (
                            <Check size={17} />
                          ) : (
                            <Target size={17} />
                          )}
                        </button>
                        <div>
                          <strong>{t.title}</strong>
                          <p>{t.rationale}</p>
                          {citations(t.citations)}
                        </div>
                        <span className="task-duration">
                          <Clock3 size={14} />
                          {t.minutes} min
                        </span>
                        <span className="tag">{t.status}</span>
                      </div>
                    ))}
                    {!relevantTasks.length && (
                      <div className="empty-line">
                        Your personalized preparation tasks will appear here.
                      </div>
                    )}
                  </div>
                </>
              ) : (
                <div className="panel empty-small">
                  <FolderOpen />
                  <p>Add an opportunity to create a preparation plan.</p>
                </div>
              )}
            </>
          )}
          {view === "practice" && (
            <div className="practice-page">
              {mockRun ? (
                <>
                  <header className="studio-session-heading">
                    <button
                      className="studio-back"
                      onClick={() => setActiveRun(null)}
                    >
                      <ArrowLeft size={16} /> All sessions
                    </button>
                    <div>
                      <h1>{trackName(mockRun.track)}</h1>
                      {mockOpportunity && (
                        <p>
                          {mockOpportunity.company}{" "}
                          <span aria-hidden="true">/</span>{" "}
                          {mockOpportunity.role}
                        </p>
                      )}
                    </div>
                  </header>
                  {mockRun.evaluation ? (
                    <>
                      <InterviewScorecard
                        key={mockRun.id}
                        evaluation={mockRun.evaluation}
                        answerCount={mockRun.answers?.length ?? 0}
                        citations={citations}
                        reviewAction={
                          mockRun.workflow === "mock" &&
                          !!mockRun.answers?.length && (
                            <div className="scorecard-upgrade panel">
                              <div>
                                <h3>Get example answers</h3>
                                <p>
                                  Generate a detailed review of your saved
                                  answers using your model credits.
                                </p>
                              </div>
                              <Button
                                disabled={busy}
                                onClick={() => requestReview(mockRun)}
                              >
                                Generate answer review
                              </Button>
                            </div>
                          )
                        }
                      />
                      {!mockRun.evaluation.answer_reviews?.length && (
                        <SavedAnswers answers={mockRun.answers ?? []} />
                      )}
                    </>
                  ) : mockRun.status === "failed" ||
                    mockRun.workflow === "mock-review" ? (
                    <>
                      <section className="panel practice-workflow-state">
                        {mockRun.status === "failed" ? (
                          <>
                            <h2>
                              {mockRun.workflow === "mock-review"
                                ? "The review needs attention"
                                : "The session needs attention"}
                            </h2>
                            <p role="alert">
                              {mockRun.error ||
                                "The workflow paused before finishing."}
                            </p>
                            <Button
                              disabled={busy}
                              onClick={() => retryMock(mockRun)}
                            >
                              Retry saved workflow
                            </Button>
                          </>
                        ) : (
                          <div role="status">
                            <Loader2 size={21} className="spin" />
                            <h2>Preparing your answer review</h2>
                            {mockRun.stage && <p>{mockRun.stage}</p>}
                          </div>
                        )}
                      </section>
                      <SavedAnswers answers={mockRun.answers ?? []} />
                    </>
                  ) : (
                    <InterviewRoom
                      key={mockRun.id}
                      runId={mockRun.id}
                      status={mockRun.status}
                      stage={mockRun.stage}
                      question={mockRun.question}
                      answers={mockRun.answers ?? []}
                      answer={draft.answer}
                      code={draft.code}
                      transcript={draft.transcript}
                      onDraft={updateDraft}
                      onSubmit={submitAnswer}
                      submitting={submitting}
                      initialScratchpad={
                        mockRun.track === "algorithm-reasoning"
                      }
                    />
                  )}
                </>
              ) : (
                <>
                  <header className="practice-heading">
                    <div>
                      <h1>Mock interviews</h1>
                      <p>Prepare for software and AI engineering interviews.</p>
                    </div>
                    <div
                      className="practice-modes"
                      role="group"
                      aria-label="Interview format"
                    >
                      <button
                        aria-pressed={practiceMode === "interview"}
                        onClick={() => setPracticeMode("interview")}
                      >
                        <AudioLines size={17} /> Interview mode
                      </button>
                      <button
                        aria-pressed={practiceMode === "practice"}
                        onClick={() => setPracticeMode("practice")}
                      >
                        <BookOpen size={17} /> Practice mode
                      </button>
                    </div>
                  </header>
                  <div className="practice-setup-grid" data-mode={practiceMode}>
                    <section className="panel practice-setup">
                      <h2>
                        {practiceMode === "interview"
                          ? "Set up your interview"
                          : "Choose what to study"}
                      </h2>
                      <p>
                        {practiceMode === "interview"
                          ? "Answer six questions by voice or text. Each answer can shape the next question."
                          : "Generate questions and read the example answers straight away."}
                      </p>
                      <label className="practice-opportunity">
                        Opportunity
                        <select
                          value={
                            practiceMode === "practice" && sharedPractice
                              ? ""
                              : opportunity?.id || ""
                          }
                          onChange={(event) => {
                            setSharedPractice(event.target.value === "");
                            if (event.target.value)
                              setSelected(event.target.value);
                          }}
                        >
                          {practiceMode === "practice" && (
                            <option value="">Shared technical profile</option>
                          )}
                          {practiceMode === "interview" &&
                            !opportunities.length && (
                              <option value="">Add an opportunity first</option>
                            )}
                          {opportunities.map((item) => (
                            <option key={item.id} value={item.id}>
                              {item.company} · {item.role}
                            </option>
                          ))}
                        </select>
                      </label>
                      <fieldset className="practice-track-picker">
                        <legend>Interview track</legend>
                        <div>
                          {tracks.map((item) => (
                            <label key={item.id}>
                              <input
                                type="radio"
                                name="interview-track"
                                value={item.id}
                                checked={track === item.id}
                                onChange={() => setTrack(item.id)}
                              />
                              <span>{item.label}</span>
                            </label>
                          ))}
                        </div>
                      </fieldset>
                      {practiceMode === "interview" && (
                        <div className="practice-start">
                          {opportunity ? (
                            <Button disabled={busy} onClick={startMock}>
                              {busy ? (
                                <Loader2 size={17} className="spin" />
                              ) : (
                                <ArrowUpRight size={17} />
                              )}{" "}
                              Start mock interview
                            </Button>
                          ) : (
                            <Button onClick={() => setModal("opportunity")}>
                              <Plus size={17} /> Add opportunity
                            </Button>
                          )}
                        </div>
                      )}
                    </section>
                    {practiceMode === "practice" ? (
                      <StudyPractice
                        opportunityId={
                          sharedPractice ? "" : (opportunity?.id ?? "")
                        }
                        track={track}
                        citations={citations}
                        refreshUsage={refresh}
                      />
                    ) : (
                      <aside className="practice-format">
                        <AudioLines size={24} aria-hidden="true" />
                        <h2>How it works</h2>
                        <ol>
                          <li>
                            <strong>Get a question</strong>
                            <span>Read or play the prompt.</span>
                          </li>
                          <li>
                            <strong>Talk through your answer</strong>
                            <span>
                              Type or record, then check the transcript before
                              you submit.
                            </span>
                          </li>
                          <li>
                            <strong>Review your answers</strong>
                            <span>
                              Compare your reasoning with examples and see what
                              to practice next.
                            </span>
                          </li>
                        </ol>
                      </aside>
                    )}
                  </div>
                  <section
                    className="practice-history"
                    aria-labelledby="session-history"
                  >
                    <h2 id="session-history">Your sessions</h2>
                    <div className="panel activity-list">
                      {mockSessions.map((run) => (
                        <button
                          className="activity-row"
                          key={run.id}
                          onClick={() => {
                            setPracticeMode("interview");
                            setActiveRun(run);
                          }}
                        >
                          <AudioLines size={19} />
                          <div>
                            <strong>
                              {run.workflow === "mock-review"
                                ? "Answer review · "
                                : ""}
                              {trackName(run.track)}
                            </strong>
                            <p>
                              {[
                                opportunities.find(
                                  (item) => item.id === run.opportunity_id,
                                )?.company,
                                date(run.created_at),
                                `${run.answers?.length || 0} saved`,
                              ]
                                .filter(Boolean)
                                .join(" · ")}
                            </p>
                          </div>
                          <span className={`status status-${run.status}`}>
                            {run.status === "waiting" ? "Resume" : run.status}
                          </span>
                          <ChevronRight size={17} aria-hidden="true" />
                        </button>
                      ))}
                      {!mockSessions.length && (
                        <div className="empty-line">No saved sessions yet.</div>
                      )}
                    </div>
                  </section>
                </>
              )}
            </div>
          )}
          <EvidenceChat
            key={user.id}
            opportunities={opportunities}
            documents={documents}
            openLibrary={() => setView("library")}
            openGithub={() => setModal("github")}
            citations={citations}
            demo={user.mode === "demo"}
            visible={view === "chat"}
            refreshUsage={refresh}
          />
          {view === "library" && (
            <EvidenceLibrary
              documents={documents}
              runs={runs}
              opportunities={opportunities}
              openUpload={() => setModal("upload")}
              openCourseFolder={() => setModal("course-folder")}
              openGithub={() => setModal("github")}
              busy={busy}
              demo={user.mode === "demo"}
              retry={(id, version) =>
                act(async () => {
                  await post(`/runs/${id}/retry`, {
                    expected_version: version,
                  });
                  setNotice("Import queued for retry.");
                })
              }
            />
          )}
          {view === "approvals" && (
            <>
              <div className="page-heading">
                <div>
                  <h1>Approvals</h1>
                  <p>
                    Inspect the exact email or calendar change. Nothing is sent
                    without approval.
                  </p>
                </div>
                <Button
                  variant="outline"
                  onClick={() => setModal("schedule")}
                  disabled={!tasks.length}
                >
                  <CalendarDays size={17} />
                  Propose a schedule
                </Button>
              </div>
              {mode === "demo" && (
                <div className="callout">
                  <ShieldCheck size={20} />
                  <p>
                    Demo approvals simulate completion. They never send mail or
                    write calendar events.
                  </p>
                </div>
              )}
              <div className="approval-list">
                {approvals.map((a) => (
                  <section className="panel approval-card" key={a.id}>
                    <div className="section-head">
                      <h3>
                        {a.type === "calendar" ? (
                          <CalendarDays size={20} />
                        ) : (
                          <Mail size={20} />
                        )}
                        {a.type === "calendar"
                          ? "Preparation session"
                          : "Recruiter reply"}
                      </h3>
                      <span className={`status status-${a.status}`}>
                        {a.status}
                      </span>
                    </div>
                    {a.type === "calendar" ? (
                      <>
                        <h2>{a.payload?.summary}</h2>
                        <p>
                          {date(a.payload?.start)} – {date(a.payload?.end)}
                        </p>
                        <p className="muted">
                          {a.payload?.timezone} ·{" "}
                          {
                            opportunities.find((o) => o.id === a.opportunity_id)
                              ?.company
                          }
                        </p>
                      </>
                    ) : (
                      <>
                        <p>
                          <strong>To:</strong> {a.payload?.to}
                        </p>
                        <p>
                          <strong>Subject:</strong> {a.payload?.subject}
                        </p>
                        <pre className="email-body">{a.payload?.body}</pre>
                      </>
                    )}
                    {a.status === "pending" && (
                      <div className="approval-actions">
                        <Button
                          disabled={
                            busy ||
                            runs.find((r) => r.id === a.run_id)?.status !==
                              "waiting"
                          }
                          onClick={() =>
                            act(async () => {
                              await post(`/approvals/${a.id}`, {
                                decision: "approve",
                                expected_version: a.version,
                              });
                            })
                          }
                        >
                          <Check size={16} />
                          Approve this action
                        </Button>
                        <Button
                          variant="outline"
                          disabled={
                            busy ||
                            runs.find((r) => r.id === a.run_id)?.status !==
                              "waiting"
                          }
                          onClick={() =>
                            act(async () => {
                              await post(`/approvals/${a.id}`, {
                                decision: "reject",
                                expected_version: a.version,
                              });
                            })
                          }
                        >
                          Reject
                        </Button>
                      </div>
                    )}
                    {a.error && <p className="error-inline">{a.error}</p>}
                    {a.status === "unknown" &&
                      runs.find((r) => r.id === a.run_id)?.status ===
                        "failed" && (
                        <Button
                          variant="outline"
                          disabled={busy}
                          onClick={() =>
                            act(async () => {
                              const run = runs.find((r) => r.id === a.run_id)!;
                              await post(`/runs/${run.id}/retry`, {
                                expected_version: run.version,
                              });
                              setNotice(
                                "Reconciling the previous outcome. An uncertain email is not automatically resent.",
                              );
                            })
                          }
                        >
                          Check previous outcome
                        </Button>
                      )}
                  </section>
                ))}
                {!approvals.length && (
                  <div className="panel empty-small">
                    <ShieldCheck size={35} />
                    <h3>No pending approvals</h3>
                    <p>
                      Proposed calendar sessions and recruiter replies will
                      appear here.
                    </p>
                  </div>
                )}
              </div>
            </>
          )}
          {view === "integrations" && (
            <>
              <div className="page-heading">
                <div>
                  <h1>Connections & usage</h1>
                  <p>Connect your tools and inspect what the agents consume.</p>
                </div>
                <Button
                  variant="outline"
                  disabled={busy}
                  onClick={() =>
                    act(async () => {
                      const r = await request<{
                        checks: { name: string; ok: boolean; detail: string }[];
                      }>("/preflight");
                      setChecks(r.checks);
                    })
                  }
                >
                  <Activity size={17} />
                  Check configuration
                </Button>
              </div>
              <div className="integration-grid">
                <section className="panel integration-card">
                  <span className="integration-icon">
                    <Mail />
                  </span>
                  <h2>Google Workspace</h2>
                  <p>
                    Import selected interview messages, inspect availability,
                    and approve replies or preparation sessions.
                  </p>
                  <span className="tag">
                    {connections?.google
                      ? "Connected"
                      : mode === "demo"
                        ? "Simulated in demo"
                        : "Not connected"}
                  </span>
                  <div className="integration-actions">
                    <Button
                      variant="outline"
                      disabled={mode === "demo"}
                      onClick={() => {
                        location.href = API + "/auth/google?connect=true";
                      }}
                    >
                      Connect Google
                    </Button>
                    <Button
                      variant="ghost"
                      onClick={() =>
                        act(async () => {
                          setEmails(
                            await request("/integrations/gmail/messages"),
                          );
                          setModal("email");
                        })
                      }
                    >
                      Select email
                    </Button>
                  </div>
                  {connections?.google && (
                    <button
                      className="text-button"
                      onClick={() =>
                        act(async () => {
                          await request("/integrations/google", {
                            method: "DELETE",
                          });
                          setConnections((c) =>
                            c ? { ...c, google: false } : c,
                          );
                        })
                      }
                    >
                      Disconnect
                    </button>
                  )}
                </section>
                <section className="panel integration-card">
                  <span className="integration-icon">
                    <GitBranch />
                  </span>
                  <h2>GitHub evidence</h2>
                  <p>
                    Index a repository, a folder, or a single file to discuss
                    project decisions with commit-pinned GitHub sources.
                  </p>
                  <span className="tag">
                    {connections?.github
                      ? `Connected · ${connections.github_repositories?.length ?? 0} repositories`
                      : "Read-only access"}
                  </span>
                  <div className="integration-actions">
                    <Button
                      variant="outline"
                      disabled={mode === "demo"}
                      onClick={() => setModal("github")}
                    >
                      Import from GitHub
                    </Button>
                  </div>
                </section>
              </div>
              {checks.map((c) => (
                <div className="panel compact-row" key={c.name}>
                  <strong>{c.name}</strong>
                  <span className={`tag ${c.ok ? "success" : ""}`}>
                    {c.ok ? "Ready" : "Needs configuration"}
                  </span>
                  <p>{c.detail}</p>
                </div>
              ))}
              <div className="section-head section-space">
                <h2>Model usage</h2>
                <span className="muted">
                  OpenRouter · server-side credentials
                </span>
              </div>
              <div className="stats-row">
                <div>
                  <Activity />
                  <span>
                    <strong>{data.usage.calls}</strong>
                    <small>Recorded model calls</small>
                  </span>
                </div>
                <div>
                  <Code2 />
                  <span>
                    <strong>
                      {(
                        data.usage.input_tokens + data.usage.output_tokens
                      ).toLocaleString()}
                    </strong>
                    <small>Recorded tokens</small>
                  </span>
                </div>
                <div>
                  <span className="dollar">$</span>
                  <span>
                    <strong>
                      <OpenRouterCostAmount
                        value={
                          data.usage.calls === data.usage.unpriced_calls
                            ? null
                            : data.usage.reported_cost
                        }
                      />
                    </strong>
                    <small>Recorded OpenRouter cost</small>
                  </span>
                </div>
                <div>
                  <CircleHelp />
                  <span>
                    <strong>{data.usage.unpriced_calls}</strong>
                    <small>Calls without cost data</small>
                  </span>
                </div>
              </div>
              <OpenRouterCosts refreshDashboard={refresh} />
            </>
          )}
          <footer className="footer">
            <span>
              <AudioLines size={15} />
              InterviewOps
            </span>
            <p className="favicon-credit">
              Favicon by <a href="https://icons8.com">Icons8</a>
            </p>
          </footer>
        </main>
      </div>
      {modal === "opportunity" && (
        <Modal title="Add an opportunity" close={closeModal}>
          <form
            onSubmit={formSubmit(async (f) => {
              const o = await post<Item>("/opportunities", {
                company: f.get("company"),
                role: f.get("role"),
                job_description: f.get("description"),
                track: f.get("track"),
                priority: Number(f.get("priority")),
              });
              setSelected(o.id);
              setTrack(o.track || "project");
              setView("opportunities");
            })}
          >
            <label>
              Company
              <input
                name="company"
                required
                maxLength={150}
                placeholder="Company name"
              />
            </label>
            <label>
              Role
              <input
                name="role"
                required
                maxLength={150}
                placeholder="e.g. AI Engineer"
              />
            </label>
            <label>
              Job description
              <textarea
                name="description"
                required
                minLength={20}
                maxLength={40000}
                placeholder="Paste the role requirements. At least 20 characters."
              />
            </label>
            <div className="form-grid">
              <label>
                Starting track
                <select name="track">
                  {tracks.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Priority
                <select name="priority" defaultValue="2">
                  <option value="1">High</option>
                  <option value="2">Normal</option>
                  <option value="3">Low</option>
                </select>
              </label>
            </div>
            <Button type="submit" disabled={busy}>
              Create opportunity
            </Button>
          </form>
        </Modal>
      )}
      {modal === "course-folder" && (
        <Modal title="Import course folder" close={closeCourseModal}>
          <CourseFolderUpload
            uploading={uploadingCourse}
            onUploading={(uploading) => {
              courseUploading.current = uploading;
              setUploadingCourse(uploading);
              if (!uploading) void refresh().catch(() => {});
            }}
            onQueued={(count) => {
              setModal(null);
              setNotice(
                `${count} course files queued. Follow individual files under Recent imports.`,
              );
            }}
          />
        </Modal>
      )}
      {modal === "upload" && (
        <Modal title="Add supporting evidence" close={closeModal}>
          <form
            onSubmit={formSubmit(async (f) => {
              await request("/documents", { method: "POST", body: f });
              setNotice(
                "Document queued for ingestion. Its indexed passages will appear when the worker finishes.",
              );
            })}
          >
            <p className="muted">
              Text-based PDF, Markdown, or text. Maximum 10 MB. Shared documents
              can support all your opportunities.
            </p>
            <label>
              Document
              <input name="file" type="file" accept=".pdf,.md,.txt" required />
            </label>
            <label>
              Visibility
              <select name="opportunity_id">
                <option value="">Shared across my opportunities</option>
                {opportunities.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.company} · {o.role}
                  </option>
                ))}
              </select>
            </label>
            <Button disabled={busy} type="submit">
              <Upload size={16} />
              Upload and index
            </Button>
          </form>
        </Modal>
      )}
      {modal === "round" && (
        <Modal
          title={
            editingRound ? "Edit interview round" : "Add an interview round"
          }
          close={closeModal}
        >
          <form
            onSubmit={formSubmit(async (f) => {
              await request(
                editingRound
                  ? `/rounds/${editingRound.id}`
                  : `/opportunities/${f.get("opportunity")}/rounds`,
                {
                  method: editingRound ? "PATCH" : "POST",
                  body: JSON.stringify({
                    title: f.get("title"),
                    track: f.get("track"),
                    starts_at: new Date(String(f.get("date"))).toISOString(),
                    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
                  }),
                },
              );
              setEditingRound(null);
              setNotice(
                "Round saved. Existing schedule proposals must be reviewed against the new date.",
              );
            })}
          >
            <label>
              Opportunity
              <select
                name="opportunity"
                defaultValue={editingRound?.opportunity_id || opportunity?.id}
                disabled={!!editingRound}
                required
              >
                {opportunities.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.company} · {o.role}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Round title
              <input
                name="title"
                defaultValue={editingRound?.title}
                required
                placeholder="e.g. Technical deep dive"
              />
            </label>
            <label>
              Track
              <select name="track" defaultValue={editingRound?.track || track}>
                {tracks.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Interview time
              <input
                name="date"
                type="datetime-local"
                required
                defaultValue={
                  editingRound?.starts_at
                    ? new Date(
                        new Date(editingRound.starts_at).getTime() -
                          new Date(editingRound.starts_at).getTimezoneOffset() *
                            60000,
                      )
                        .toISOString()
                        .slice(0, 16)
                    : undefined
                }
              />
            </label>
            <p className="fine">
              Using your browser timezone:{" "}
              {Intl.DateTimeFormat().resolvedOptions().timeZone}
            </p>
            <Button disabled={busy || !opportunity} type="submit">
              {editingRound ? "Save round" : "Add round"}
            </Button>
          </form>
        </Modal>
      )}
      {modal === "schedule" && (
        <Modal title="Find time for preparation" close={closeModal}>
          <form
            onSubmit={formSubmit(async (f) => {
              const result = await post<{
                approvals: Item[];
                unscheduled: { title: string }[];
              }>("/schedule", {
                start: new Date(String(f.get("start"))).toISOString(),
                end: new Date(String(f.get("end"))).toISOString(),
                timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
                reschedule: f.get("reschedule") === "on",
              });
              setView("approvals");
              setNotice(
                `${result.approvals.length} sessions proposed. ${result.unscheduled.length ? `Could not fit: ${result.unscheduled.map((t) => t.title).join(", ")}.` : "Review each action before it is scheduled."}`,
              );
            })}
          >
            <p>
              Find free preparation blocks across all opportunities, between 9
              am and 8 pm in your timezone. Choose a window of up to 14 days.
            </p>
            <label>
              Window starts
              <input name="start" type="datetime-local" required />
            </label>
            <label>
              Window ends
              <input name="end" type="datetime-local" required />
            </label>
            <label className="checkbox-label">
              <input name="reschedule" type="checkbox" />
              Replan existing preparation events too
            </label>
            <Button disabled={busy} type="submit">
              Propose sessions
            </Button>
          </form>
        </Modal>
      )}
      {modal === "email" && (
        <Modal title="Import a selected interview email" close={closeModal}>
          <label>
            Associate with
            <select
              value={opportunity?.id || ""}
              onChange={(e) => setSelected(e.target.value)}
            >
              {opportunities.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.company} · {o.role}
                </option>
              ))}
            </select>
          </label>
          {emails.map((m) => (
            <div className="email-preview" key={m.id}>
              <strong>{m.subject}</strong>
              <small>{m.from}</small>
              <p>{m.snippet}</p>
              <Button
                size="sm"
                variant="outline"
                disabled={busy || !opportunity}
                onClick={() =>
                  act(async () => {
                    await post("/integrations/gmail/import", {
                      message_id: m.id,
                      opportunity_id: opportunity!.id,
                    });
                    setNotice("Selected message queued for ingestion.");
                  })
                }
              >
                Import this message
              </Button>
              <form
                onSubmit={formSubmit(async (f) => {
                  await post("/replies", {
                    opportunity_id: opportunity!.id,
                    message_id: m.id,
                    text: f.get("reply"),
                  });
                  setView("approvals");
                })}
              >
                <label>
                  Prepare a reply
                  <textarea
                    name="reply"
                    required
                    placeholder="Write the exact reply to propose. Import the message first."
                  />
                </label>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={busy || !opportunity}
                  type="submit"
                >
                  Review reply in approvals
                </Button>
              </form>
            </div>
          ))}
          {!emails.length && <p>No matching messages found.</p>}
        </Modal>
      )}
      {modal === "github" && (
        <Modal title="Import from GitHub" close={closeModal}>
          <GithubImport
            repositories={connections?.github_repositories ?? []}
            opportunities={opportunities}
            onConnection={(repositories) =>
              setConnections((current) => ({
                google: current?.google ?? false,
                speech: current?.speech ?? false,
                github: true,
                github_repositories: repositories,
              }))
            }
            onImported={(message) => {
              setNotice(message);
              setModal(null);
              setView("library");
              void refresh().catch((cause) => setError(cause.message));
            }}
          />
        </Modal>
      )}
      {source && (
        <Modal title="Source evidence" close={closeSource}>
          <span className="tag">
            {source.collection === courseCollection
              ? "Course material"
              : source.collection === "reference"
                ? "Technical reference"
                : source.collection === "profile"
                  ? "Technical memory"
                  : source.collection === "practice-feedback"
                    ? "Mock feedback"
                    : source.collection === "project-code"
                      ? "GitHub project code"
                      : "Candidate evidence"}
          </span>
          <h3 style={{ overflowWrap: "anywhere" }}>
            {source.source.path || source.source.name}
          </h3>
          <p className="muted">
            Version {source.source.version} ·{" "}
            {source.source.page
              ? `Page ${source.source.page}`
              : source.source.section}
            {source.source.line ? ` · Line ${source.source.line}` : ""}
          </p>
          <pre className="source-content">{source.content}</pre>
          {source.source.url && (
            <a href={source.source.url} target="_blank" rel="noreferrer">
              Open pinned GitHub source
            </a>
          )}
        </Modal>
      )}
    </div>
  );
}
