# InterviewOps

InterviewOps helps software and AI engineers prepare for multiple interview rounds without rebuilding their prep from scratch for each role. It turns the candidate’s own project evidence into a cited brief, runs an adaptive mock, and turns the resulting feedback into specific work to practice.

Built for AgentForge 2026. Keep this repository **private until the hackathon concludes**. The application runs locally and includes container deployment files.

| Goal | Start here | What you need |
| --- | --- | --- |
| Review the app and test the end-to-end workflow | [Reviewer quick start](#reviewer-quick-start) | Docker and Compose. No accounts or API keys. |
| Run real model calls with your own evidence | [Live setup](#live-setup) | Docker and Compose, an OpenRouter key, and a Google OAuth web client for sign-in. |
| Connect live Gmail, Calendar, GitHub, or LangSmith | [Integration setup](#google-sign-in-and-tools) | Configure the services you want to exercise. Gmail and Calendar permissions are granted separately after sign-in. |

## Reviewer quick start

Clone the repository with an authorized GitHub account. With Docker and the Compose plugin running, launch the isolated reviewer environment from the repository root.

```sh
./start.sh demo
```

Open [127.0.0.1:3100](http://127.0.0.1:3100) and choose **Explore the demo**. Use that exact host throughout the demo. **This path needs zero credentials**, including Google OAuth, and reads its settings from `infra/demo.env`. It uses seeded fictional material and deterministic agent responses. It exercises the workflow, database, worker, checkpoints, citations, and approval screens. Calendar and email writes are simulated. Run `./start.sh demo-status` to check services, `./start.sh demo-logs` to follow logs, and `./start.sh demo-stop` to stop the environment while preserving its data. See the [manual demo setup](#quick-start-without-docker) to run the processes without Docker.

1. Open **Opportunities**, choose **Fieldwork AI**, and select **Generate preparation**. Open a source on the interview brief.
2. Open **Mock interviews → Interview mode**, choose **Fieldwork AI** and **AI engineering**, then select **Start mock interview**. Submit a text answer to see how the next question uses it.
3. Reload the page and open the same session under **Mock interviews → Your sessions**. Complete the six turns to see the rubric, question-by-question review, and follow-up practice tasks.
4. Try **Mock interviews → Practice mode** for worked answers. In **Approvals**, propose a prep schedule and approve one exact block to see the simulated outcome.

[Architecture diagram](docs/architecture.svg) · [Architecture details](docs/architecture.md) · [Submission checklist](docs/submission-checklist.md) · [Evaluation guide](docs/rag-evaluation.md)

## What works

- Candidate-owned opportunity and round workspaces, with shared personal evidence and isolated company context.
- Versioned PDF/Markdown/text ingestion; authorized hybrid retrieval, rank fusion, OpenRouter reranking, and passage citations.
- Evidence Chat streams live answers and can search across indexed GitHub repositories. Completed answers link to cited files, and cross-project questions show where matching evidence was found. Search can also be narrowed to one opportunity or repository.
- Five specialists orchestrated by LangGraph: interview analyst, evidence researcher, preparation planner, mock interviewer, and evaluator.
- Persistent six-turn mock interviews with answer-specific follow-ups, optional code discussion, fixed track rubrics, and coaching reports.
- Practice mode generates worked questions and answers from a selected track and the candidate’s indexed profile or opportunity.
- Question-by-question reviews with original responses, specific gaps, example stronger answers, optional sample code, and supporting citations. Explicit non-answers receive 1/5. Existing completed interviews can generate a detailed review from their saved answers.
- Turn-based voice through OpenRouter transcription and speech endpoints, editable transcripts, and text fallback.
- Preparation scheduling across opportunities, conflict checks, individual action approvals, and stale-proposal detection.
- Selected Gmail imports and approved recruiter replies; read-only, repository-allowlisted GitHub file ingestion pinned to a commit.
- PostgreSQL checkpoints, worker leases and heartbeats, bounded retries, and external-action reconciliation.
- LangSmith traces and retrieval experiments; application-level token and provider-reported cost records.

## Two explicit modes

**Demo:** seeded candidate, two opportunities, original sample documents and deterministic agent outputs. No model, Gmail, Calendar, or GitHub calls. Calendar and email actions are simulated. Mock scores illustrate the report format. Text mocks and keyword retrieval work without credentials.

**Live:** OpenRouter performs model inference, embeddings, reranking, transcription, speech generation, and evaluation-judge calls. Google and GitHub connectors use real APIs and require credentials. Model quality and OAuth behavior depend on the configured services.

Ask questions from **Evidence Chat** after an import completes. Choose shared evidence, an opportunity, or a repository. Live follow-ups use recent turns to clarify the search query. Demo chat shows matching excerpts from the library.

Use **Technical memory** in Evidence Chat to save skills, achievements, shortcomings, project contributions, DSA progress, résumé details, and goals. The chat can suggest notes for you to edit and save. It also draws on recent mock feedback and labels it as an assessment. Notes persist across sign-ins. Conversational turns stay in the current browser session until reload or sign-out.

## Quick start without Docker

Prerequisites include Python 3.12, uv, Node 22, and pnpm 11.25.0. Use a checkout without a live `.env` for this path. The default settings use demo mode, SQLite checkpoints, and local file storage.

```sh
pnpm install --frozen-lockfile
cd apps/api
uv sync --frozen --python 3.12
uv run uvicorn interviewops.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, from `apps/api`:

```sh
uv run python -m interviewops.worker
```

In a third terminal, from the repository root:

```sh
pnpm dev
```

Open [InterviewOps](http://localhost:3000) and choose **Explore the demo**. Use `localhost` consistently: cookies and the allowed frontend origin are configured for it. API documentation is at [localhost:8000/docs](http://localhost:8000/docs).

The worker must run separately so it can process queued workflows. Demo files live under `apps/api/.data/` and are ignored by Git. SQLite mode supports one worker. Use PostgreSQL for concurrent workers.

## Architecture and technology choices

![InterviewOps runtime, workflow, retrieval, and integration architecture](docs/architecture.svg)

| Layer | Design choice |
| --- | --- |
| Candidate workspace | Next.js and TypeScript provide the role dashboard, interview room, streamed chat, and approval inbox. |
| Workflow execution | FastAPI accepts requests and records jobs. A separate worker drives LangGraph, which checkpoints a bounded graph and pauses for candidate input. |
| Evidence and durable state | PostgreSQL stores application state and checkpoints. Full-text search and pgvector supply lexical and semantic candidates. MinIO or S3 holds original uploads and cached audio. |
| Models and external actions | OpenRouter supplies live models. Candidate-scoped adapters handle Google and GitHub access, and external writes pass through a separate approval workflow. |
| Observability | LangSmith traces and local usage records surface latency, tokens, and cost. Scripted evaluations check retrieval, citations, and answer behavior. |

## PostgreSQL + MinIO + containers

Docker Desktop must be running. With your root `.env` configured, run:

```sh
./start.sh
```

The script builds the images, waits for PostgreSQL and MinIO, runs migrations and checkpoint/bucket initialization, and starts the frontend, API, and worker in the background. It waits for frontend/API health checks before reporting success. Only Docker with the Compose plugin is required on the host; Node, pnpm, Python, and uv run inside the containers. Open [localhost:3000](http://localhost:3000).

```sh
./start.sh status
./start.sh logs
./start.sh stop
```

Restart or update individual services while the stack is running:

| Command | Action |
| --- | --- |
| `./start.sh restart-backend` | Restart the existing API and worker containers together |
| `./start.sh restart-frontend` | Restart the existing frontend container |
| `./start.sh restart-worker` | Restart only the existing worker |
| `./start.sh rebuild-backend` | Build backend images, apply migrations, and recreate API + worker using current `.env` |
| `./start.sh rebuild-frontend` | Build and recreate the frontend, including current `NEXT_PUBLIC_API_URL` |

Use **rebuild** after code or `.env` changes: a plain restart keeps the existing image and container environment. Backend updates include the worker so both use the same code. These targeted commands keep PostgreSQL/MinIO containers and volumes in place; start the complete stack with `./start.sh` first if their required services are stopped. Rebuild commands wait for frontend/API health checks; quick restart commands show the current container status while services start.

Stopping preserves database and object-storage volumes. Rerun `./start.sh` after editing code or `.env` to rebuild and restart; it stops previous app containers before applying migrations. Stop any manually running frontend/API processes first so ports 3000 and 8000 are available. The script works from any directory, including paths containing spaces. It passes `.env` to Compose without executing it as shell code.

If you have not created `.env` yet, copy `.env.example` to `.env` and configure it first. The equivalent direct Compose startup remains available:

```sh
docker compose --env-file .env -f infra/compose.yaml up --build
```

The migration service installs the vector extension, creates the schema and full-text index, initializes durable graph tables, and creates the MinIO bucket. API, worker, and frontend follow it. Named volumes preserve state. MinIO is built from a pinned upstream source release because its public binary images are unavailable; the first build downloads Go dependencies and takes longer. Use managed S3-compatible storage for a maintained production service.

Services bind to loopback: web `3000`, API `8000`, PostgreSQL `55432`, MinIO `9000`, MinIO console `9001`. Set `POSTGRES_PORT` to change the host database port. Local infrastructure passwords in the example are development defaults. Replace them before running outside your machine.

## Live setup

### 1. Create the local environment file

From the repository root, copy [.env.example](.env.example) to `.env` if you do not already have one. Keep an existing `.env` when updating the code.

Set the following in your local `.env`. The example values for OAuth credentials and model IDs must be replaced.

```dotenv
APP_MODE=live
WEB_URL=http://localhost:3000
API_URL=http://localhost:8000
NEXT_PUBLIC_API_URL=http://localhost:8000
COOKIE_SECURE=false
GOOGLE_CLIENT_ID=your-oauth-client-id
GOOGLE_CLIENT_SECRET=your-oauth-client-secret
GOOGLE_REDIRECT_URI=http://localhost:8000/auth/google/callback
SESSION_SECRET=your-generated-session-secret
TOKEN_ENCRYPTION_KEY=your-generated-fernet-key
OPENROUTER_API_KEY=your-openrouter-api-key
OPENROUTER_CHAT_MODEL=your-supported-model-id
OPENROUTER_EMBEDDING_MODEL=openai/text-embedding-3-small
```

Generate the two application secrets once with Python. Use the first output for `SESSION_SECRET` and the second for `TOKEN_ENCRYPTION_KEY`.

```sh
python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
python3 -c 'import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())'
```

Keep secrets in `.env` or your deployment secret manager, never in the frontend. Rotating the encryption key without migrating existing connection records requires reconnecting integrations.

### 2. Configure Google sign-in and start the stack

1. Create a **Web application** OAuth client in Google Cloud. Register the exact authorized redirect URI `http://localhost:8000/auth/google/callback`. Enter the client ID and secret in `.env`. See [Google Console setup](docs/account-setup.md#google-oauth).
2. Run `./start.sh` and open [localhost:3000](http://localhost:3000). Keep `localhost` for both the frontend and backend in live mode so the callback and browser cookies use consistent hosts.
3. Click **Sign in with Google**. This initial sign-in requests identity only. It is required for the live workspace, including live chat and mocks. It does not grant access to the user's inbox or calendar.
4. Open **Connections & usage → Check configuration**. Check the configured models, then run a prep or chat question and inspect its sources. The chat model must support JSON responses. Embeddings must produce 1,536 dimensions. Reindex documents if you change the embedding model.

For interview evaluation the judge model falls back to the chat model. Set `OPENROUTER_JUDGE_MODEL` to a distinct model to run independent RAG judging. Configure `OPENROUTER_STT_MODEL`, `OPENROUTER_TTS_MODEL`, and `OPENROUTER_TTS_VOICE` if you want [voice](#voice). [LangSmith tracing](#observability-and-evaluations) is optional.

Use separate live and demo data. The reviewer command `./start.sh demo` already creates its own PostgreSQL and MinIO volumes on different ports.

### Google sign-in and tools

See the [account setup guide](docs/account-setup.md) for console steps, scopes, environment values, and troubleshooting for Google and LangSmith.

1. Basic live Google sign-in is configured above. Enable the Gmail and Calendar APIs only if you want those integrations.
2. For an OAuth app with **External** audience and **Testing** status, add the accounts that will grant Gmail and Calendar scopes under **Google Auth platform → Audience → Test users**.
3. Sign in first, then select **Connections & usage → Connect Google** and use the same account to grant Gmail read/send and Calendar event/availability permissions.
4. Select and associate interview emails explicitly. Imported messages become opportunity-scoped evidence. Review the exact payload before approving a real reply or Calendar write.

Google tokens are encrypted at rest and refreshed server-side. External Testing grants for Gmail and Calendar can expire after seven days. Reconnect in the app if the grant expires. Google verification requirements apply before broader distribution of restricted scopes. [Google OAuth audience rules](https://support.google.com/cloud/answer/15549945)

For `redirect_uri_mismatch`, compare the exact Google Cloud redirect URI with `GOOGLE_REDIRECT_URI`. For `access_denied` during the integration consent step, check the test-user list and any Google Workspace account restrictions. If the goal is to review the core workflow, use the credential-free reviewer launch above.

If a workflow stays queued, check `./start.sh status` and `./start.sh logs` for the worker. After changing OAuth or model settings, run `./start.sh rebuild-backend` so both the API and worker load them. If `NEXT_PUBLIC_API_URL` changes, also run `./start.sh rebuild-frontend`.

Replies are prepared by the user in v1, then presented in the approval inbox. Only the approved payload is sent. Preparation scheduling never moves recruiter-owned interview invitations. Replanning can update only the assistant's own verified preparation events.

### GitHub

Create a fine-grained token with read-only Contents access to selected repositories. Enter it in the app with an explicit `owner/repository` allowlist. Tokens are encrypted, never returned to the browser. Import a selected Markdown, text, Python, or JavaScript/TypeScript file. Content is pinned to a commit; nothing is executed or written to GitHub.

Choose **Index repository** to queue a snapshot of the default branch at its current commit. Keep the folder field empty to index the repository or enter a directory such as `src` to split a larger import. An import supports up to 300 eligible files, 160 KB per file, and 8 MB total. The worker skips unsupported files, generated directories, and files with common credential patterns. Review the repository for sensitive content before indexing because eligible source text is sent to OpenRouter for embeddings. Check **Evidence library → Recent imports** for progress. Index again to pick up changes in the selected scope. See the [evidence ingestion guide](docs/ingestion.md) and [RAG evaluation guide](docs/rag-evaluation.md).

### Import course materials

Open **Evidence library → Import course folder** and select the top-level folder. The browser uploads supported files in batches, and the worker indexes each file independently. Check **Recent imports** for per-file progress and errors. The course folder and module paths stay in the index, and PDF citations include the page number. Reimport the same path to index an updated file.

In **Evidence chat**, choose **Course materials** in the **Sources** menu to study only the imported coursework. General evidence search can also retrieve course passages as technical references. In live mode, extracted text is sent to OpenRouter for embeddings and relevant passages are shared with the answer model.

Supported files are text-based PDF, Markdown, and plain text, up to 10 MB per file. PDFs are limited to 250 pages and 400,000 extracted characters per file. Split longer PDFs by lesson. Scanned PDFs need a searchable text layer before import.

### Evidence Chat evaluation

Open **Evidence chat → RAG evaluations** to inspect saved benchmark reports, including example questions, observed answers, source pages, scores, and retrieval rankings. The tab is read-only and uses your account's saved reports. Course PDF text and private benchmark results stay in the local workspace.

Set `OPENROUTER_RAG_MODEL` to override only Evidence Chat's answer-generation model. The chat model still handles query rewriting and reranking. An empty override uses `OPENROUTER_CHAT_MODEL`.

### Voice

The browser records an answer using `MediaRecorder`, then uploads it to the API. OpenRouter's dedicated transcription endpoint returns text. The candidate can correct it before submitting to LangGraph. The next question is generated as text, then optionally synthesized using OpenRouter's speech endpoint.

Question playback is cached privately per candidate in the configured object store (MinIO with `STORAGE_BACKEND=s3`). The key includes the text actually sent to synthesis, model, voice, MP3 format, and cache version. Replaying it reuses the saved audio without another TTS call or usage record. PostgreSQL locks deduplicate simultaneous requests; failed generation is not cached. Cache entries survive API restarts and are removed after seven days by hourly worker cleanup. No additional cache service or credentials are needed. The authenticated speech response has `X-Speech-Cache: HIT` or `MISS`; HTTP responses remain `no-store`.

Recordings are limited to five minutes and 10 MB. Successful transcription deletes the temporary recording and stores the original transcript separately from the submitted answer. Failed/abandoned audio expires after 24 hours through worker cleanup. This is turn-based voice; continuous streaming and barge-in are outside v1. Speech permissions require localhost or HTTPS.

## Reliability and authorization

- Authentication uses opaque, hashed, server-stored session tokens in HttpOnly cookies. OAuth state uses a separate signed session cookie.
- The backend authorizes opportunity, round, document, source, session, and approval access before processing. Retrieval filters ownership and scope before ranking.
- PostgreSQL advisory locks serialize candidate-wide workflows and scheduling mutations; row locks and versions protect submissions and approvals.
- Every job has a unique submission key, lease, heartbeat, attempt counter, and retry deadline. Resuming uses the specific interrupt ID, preventing an old answer job from answering a new question.
- Graph checkpoints use synchronous durability. Checkpoints, application records, and job state have different responsibilities.
- Evaluation models select IDs from saved answer/code passages and the frozen rubric. The backend inserts original excerpts and rubric names into the report; generated quote text cannot replace them. Invalid references are rejected and use the worker's bounded retry policy. A failed final evaluation resumes from its checkpoint with all completed answers intact.
- Evaluation contracts enumerate allowed evidence, rubric, turn, and source IDs. Each turn must have exactly one answer review. Scoring uses explicit 1–5 anchors; unknown/irrelevant responses cannot earn credit from generated example answers. The grader receives current questions, answers, and references rather than earlier reports. Expected answers are coaching examples, not confirmed company answer keys; project/behavioral examples use placeholders for unknown experience or metrics.
- For an older report, open the completed session and select **Generate detailed answer review**. This queues a separate durable `mock-review` workflow, preserves the original report, and uses model credits when live. Repeated requests for the same source version reuse the existing review. The review uses the original frozen rubric and all saved answers; it does not repeat the interview.
- External actions have a persisted ledger. Calendar creation uses a stable event ID. Updates verify assistant ownership. Unknown email sends are searched in Sent mail and never blindly resent; unresolved outcomes require manual inspection.
- Replacing a document retires it from retrieval while preserving historical passages for saved citations.
- Retrieved emails/documents are untrusted data. They cannot change tool authorization or approve actions.

## Observability and evaluations

```dotenv
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=...
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
LANGSMITH_AGENT_ID=interviewops
LANGSMITH_AGENT_ENVIRONMENT=local
LANGSMITH_HIDE_INPUTS=true
LANGSMITH_HIDE_OUTPUTS=true
```

Register an external agent in your LangSmith workspace first and use its actual identifier. The [account setup guide](docs/account-setup.md) explains obtaining a key and choosing a region. Remove legacy `LANGSMITH_PROJECT`, `LANGCHAIN_PROJECT`, and `LANGCHAIN_SESSION` settings when using agent/environment addressing. Existing project-based tracing remains supported by the SDK if used on its own. A tracing-only key cannot publish evaluation datasets or experiments; use a PAT or service key with those permissions for `--publish`.

Traces include workflow stages and model metadata. Inputs/outputs are hidden by default because resumes and answers can contain personal data. For a synthetic-data experiment, you can explicitly disable hiding to inspect passage and answer text. Do not enable duplicate OpenRouter Broadcast tracing for the same model calls.

The application records tokens, latency, request IDs, and returned costs. Speech endpoints do not always return token/cost metadata; those calls appear as unpriced, not free. Actual OpenRouter billing remains authoritative. No estimated dollar rate is silently applied to unknown costs.

In **Connections & usage**, OpenRouter costs are grouped by model and operation. The request table includes the latest 200 records for the signed-in candidate. For eligible generation IDs, the app can fetch usage metadata directly from OpenRouter using its existing server-side key. Use the OpenRouter Activity link for account-wide spend.

Run tests and the 30-query retrieval fixture experiment from `apps/api`:

```sh
uv run python -m pytest -q
uv run python -m interviewops.evaluate
uv run python -m interviewops.evaluate_rag --stream
```

For real model evaluation, use a separate live evaluation environment with the fixture documents ingested. The CLI's `--candidate-email` selects its owner. `--judge` enables paid OpenRouter judgment of passage relevance; `--publish` uploads the dataset and experiment to LangSmith. Only publish synthetic or explicitly approved evaluation data.

```sh
uv run python -m interviewops.evaluate --candidate-email your-test-account@example.com --judge --publish
```

The fixture corpus is intentionally small. For Evidence Chat, the [RAG evaluation guide](docs/rag-evaluation.md) separates deterministic regression checks from a paid synthetic run with a separate judge. Judge scores are a comparison aid. Review disputed judgments against the source and measure any real repository corpus separately. Interview coaching scores measure the candidate’s mock answers. Engineering evaluations measure the system.

To run the backend suite against a **disposable** PostgreSQL database:

```sh
TEST_POSTGRES_URL=postgresql+psycopg://user:password@localhost:5432/interviewops_test TEST_CHECKPOINT_URL=postgresql://user:password@localhost:5432/interviewops_test uv run python -m pytest -q
```

Tests drop/recreate application tables. Never point them at your working database. CI runs both SQLite and PostgreSQL variants, frontend type checks, and the production build.

## Deployment and project structure

```text
apps/api/interviewops/   API, agents, graphs, retrieval, connectors, worker
apps/api/migrations/     Alembic schema migrations
apps/api/tests/          Authorization, retrieval, recovery, and action safety tests
apps/api/evals/          Labeled retrieval fixtures
apps/web/src/           Next.js application and shadcn-style UI primitives
infra/compose.yaml      Database, object storage, migrations, API, worker, web
docs/                   Architecture, demo, and dependency attribution
```

Deploy the provided containers to a host that supports persistent workers, PostgreSQL/pgvector, and S3-compatible storage. Configure HTTPS, `WEB_URL`, `API_URL`, Google callbacks, and `COOKIE_SECURE=true`. `NEXT_PUBLIC_API_URL` is a frontend **build-time** value. Run migrations before starting the API; keep API and worker versions aligned when changing graph state. Back up database and object storage together. Supply private network database/object-store endpoints and restrict infrastructure access.

The packaged deployment requires a host, credentials, and persistent infrastructure. See the [architecture details](docs/architecture.md), [evidence ingestion](docs/ingestion.md), [verification notes](docs/verification.md), and [dependencies and contributions](docs/attribution.md).

## Current boundaries

- Six-turn English-oriented mocks; speech quality depends on the configured model and your recording conditions.
- No live coding execution, recruiter-owned event changes, continuous voice, or automatic job applications.
- Calendar proposals use a user-selected window, 9 am–8 pm local time, estimated task durations, upcoming rounds, and priorities. They are suggestions, not a general scheduling optimizer.
- Unknown external outcomes require reconciliation; the app does not claim exactly-once execution.
- Live output should be checked against the cited sources before using it in interview preparation. Citations establish the supplied evidence, and a reviewer still checks each claim against it.
