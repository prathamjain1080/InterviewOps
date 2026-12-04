# Architecture

![InterviewOps runtime, LangGraph workflows, shared evidence pipeline, and external services](architecture.svg)

[Open the standalone architecture diagram](architecture.svg)

## Runtime

The Next.js workspace calls an authenticated FastAPI service. The API commits durable run and job records to PostgreSQL, and a separate worker processes them. The API reads versioned run state and sends progress over server-sent events. Candidate clarification, mock answers, and approval decisions resume the same LangGraph thread.

Evidence Chat and Practice mode study sets run directly in the FastAPI request process and reuse the shared retrieval pipeline. Evidence Chat streams newline-delimited JSON with status, draft text, and the final answer after citation IDs are checked. Practice generates worked interview questions from the selected track and available evidence.

Live mode uses PostgreSQL for application state and checkpoints, pgvector for vector search, and S3-compatible object storage for staged uploads and audio. The isolated Docker demo also runs PostgreSQL and MinIO, with deterministic model fixtures and simulated Gmail and Calendar writes. The manual demo uses SQLite and local files. PostgreSQL is required for supported multi-worker execution and live vector retrieval.

## Evidence and providers

- **Ingestion** runs as separate worker jobs. Uploaded files, imported recruiter email, and single-file GitHub imports use the ingestion path. Bulk GitHub jobs fetch permitted files from a pinned commit and save job progress so an interrupted import can continue. Extraction and chunking preserve source locations and document versions. Live ingestion calls OpenRouter for embeddings.
- **Retrieval** applies candidate ownership and opportunity scope before lexical and vector ranking. Reciprocal rank fusion merges search signals and a live reranker selects passages. Chat adds repository discovery for portfolio questions and can use candidate-authored technical memory. The API verifies cited IDs against retrieved passages and checks ownership again when opening a source. Citation checks control provenance. Benchmarks separately measure whether the answer is correct and supported.
- **Integrations** use Google sign-in and separately authorized Gmail and Calendar permissions, read-only GitHub imports, and OpenRouter model calls. LangSmith traces can be enabled for workflow and model activity. Worker logs and model usage records provide local diagnostics even without tracing.

## Durable workflow paths

```mermaid
flowchart LR
  A[Load opportunity] --> B[Retrieve evidence]
  B --> C[Analyst]
  C --> D[Researcher]
  D --> E{Missing context?}
  E -->|Yes| F[Interrupt for clarification]
  F --> G[Planner]
  E -->|No| G
  G --> H[Persist tasks]
```

```mermaid
flowchart LR
  A[Load fixed rubric and context] --> B[Retrieve relevant evidence]
  B --> C[Interviewer selects question]
  C --> D[Interrupt for answer]
  D --> E{Six answers?}
  E -->|No| B
  E -->|Yes| F[Independent evaluator: anchored scores and answer reviews]
  F --> G[Planner revises practice tasks]
```

```mermaid
flowchart LR
  A[Request review of completed interview] --> B[Load saved answers and frozen rubric]
  B --> C[Retrieve supporting references]
  C --> D[Grade each response and generate an expected answer]
  D --> E[Resolve evidence IDs and validate full turn coverage]
  E --> F[Planner revises practice tasks]
```

The answer-review path creates a separate versioned run with a stable ID derived from the source interview and version. It preserves the original report, authorizes ownership before enqueueing, and reuses an existing review on repeated submissions. New interviews also produce these per-question reviews at completion. Example answers remain separate from candidate evidence and never contribute credit to the candidate's score.

```mermaid
flowchart LR
  A[Immutable action proposal] --> B[Interrupt for individual approval]
  B --> C{Decision}
  C -->|Reject| D[Record rejection]
  C -->|Approve| E[Revalidate authorization and relevant versions]
  E --> F[Reconcile previous attempt]
  F --> G[Check current availability when scheduling and execute if safe]
  G --> H[Persist external ID and outcome]
```

Scheduling is deterministic application logic. Agents propose tasks; they cannot grant themselves authorization. The graph delegates specific responsibilities and bounds the number of interview turns and model calls.

## State boundaries

Candidate identities, encrypted connections, opaque session hashes, opportunities, rounds, tasks, documents, runs, approvals, and feedback live in candidate-owned records. API schemas validate each resource type. The versioned record envelope keeps ownership and optimistic concurrency uniform; JSON payloads remain application-defined, not an unvalidated generic write API.

Chunks, jobs, and usage have dedicated tables. Checkpoint tables belong to LangGraph and preserve execution state. Application rows provide searchable product state; checkpoint data is not directly exposed to the browser.

Shared evidence is visible to all the same candidate's opportunities. Opportunity-scoped evidence is included only for that opportunity. Technical references use a separate collection label. Shared coaching transfers track-level improvement suggestions, never another company's recruiter context.

## Failure recovery

API requests commit a run and job together. A worker leases the job, takes a candidate advisory lock, and runs the graph with synchronous checkpoint writes. Heartbeats extend the lease. A worker crash makes the lease reclaimable; paused workflows remain paused. The browser submits the current run version, and the API adds the saved interrupt ID to the queued resume job. Replaying an old job cannot consume a newer interrupt.

Calendar writes use stable IDs and server-owned event metadata. Email writes include a stable Message-ID, but Sent-mail search is eventually consistent: no match after an uncertain send does not prove failure. The workflow stops for inspection rather than sending twice.

HTTP retries do not turn checkpoint persistence into exactly-once external behavior. The action ledger is the recovery boundary for side effects.
