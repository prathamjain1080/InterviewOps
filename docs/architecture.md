# Architecture

## Runtime

```mermaid
flowchart TD
  UI[Next.js frontend] -->|Session cookie / JSON / audio| API[FastAPI]
  API -->|Progress events| UI
  API --> DB[(PostgreSQL + pgvector)]
  API --> OBJ[(S3 / MinIO)]
  WORKER[Separate worker] -->|Claim / heartbeat / recover| DB
  WORKER --> INGEST[Parse / version / chunk / embed]
  WORKER --> GRAPH[LangGraph with persistent checkpoints]
  GRAPH --> ANALYST[Interview analyst]
  GRAPH --> RESEARCH[Evidence researcher]
  GRAPH --> PLANNER[Preparation planner]
  GRAPH --> INTERVIEWER[Adaptive interviewer]
  GRAPH --> EVAL[Rubric evaluator]
  RESEARCH --> RAG[Authorized hybrid retrieval / RRF / rerank]
  INTERVIEWER --> RAG
  RAG --> DB
  INGEST --> OBJ
  INGEST --> DB
  GRAPH --> CP[(PostgreSQL checkpoint tables)]
  GRAPH -->|Interrupt / resume| HUMAN[Candidate clarification and approval]
  GRAPH --> TOOLS[Authorized tool adapters / action ledger]
  TOOLS --> GOOGLE[Gmail and Calendar]
  API --> GITHUB[Read-only GitHub evidence]
  GRAPH --> OR[OpenRouter models]
  INGEST --> OR
  API -->|Speech endpoints| OR
  GRAPH --> LS[LangSmith traces and experiments]
```

SQLite/local files replace PostgreSQL/S3 only in the no-credentials demo. Demo model agents are deterministic fixtures. PostgreSQL is required for multiple workers and real vector retrieval.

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
  C -->|Approve| E[Revalidate versions and availability]
  E --> F[Reconcile previous attempt]
  F --> G[Execute if safe]
  G --> H[Persist external ID and outcome]
```

Scheduling is deterministic application logic. Agents propose tasks; they cannot grant themselves authorization. The graph delegates specific responsibilities and bounds the number of interview turns and model calls.

## State boundaries

Candidate identities, encrypted connections, opaque session hashes, opportunities, rounds, tasks, documents, runs, approvals, and feedback live in candidate-owned records. API schemas validate each resource type. The versioned record envelope keeps ownership and optimistic concurrency uniform; JSON payloads remain application-defined, not an unvalidated generic write API.

Chunks, jobs, and usage have dedicated tables. Checkpoint tables belong to LangGraph and preserve execution state. Application rows provide searchable product state; checkpoint data is not directly exposed to the browser.

Shared evidence is visible to all the same candidate's opportunities. Opportunity-scoped evidence is included only for that opportunity. Technical references use a separate collection label. Shared coaching transfers track-level improvement suggestions, never another company's recruiter context.

## Failure recovery

API requests commit a run and job together. A worker leases the job, takes a candidate advisory lock, and runs the graph with synchronous checkpoint writes. Heartbeats extend the lease. A worker crash makes the lease reclaimable; paused workflows remain paused. An answer submission includes the current run version and specific interrupt ID. Replaying an old job cannot consume a newer interrupt.

Calendar writes use stable IDs and server-owned event metadata. Email writes include a stable Message-ID, but Sent-mail search is eventually consistent: no match after an uncertain send does not prove failure. The workflow stops for inspection rather than sending twice.

HTTP retries do not turn checkpoint persistence into exactly-once external behavior. The action ledger is the recovery boundary for side effects.
