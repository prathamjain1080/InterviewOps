# InterviewOps evidence ingestion

InterviewOps helps software and AI engineers prepare for interviews using evidence from their own work. A candidate can add a résumé, import a project's README, or attach a recruiter email to an opportunity. Ingestion makes that material searchable so a preparation brief, mock question, or answer review can draw on specific passages and link back to them.

The FastAPI server accepts and stages evidence. A separate worker extracts, chunks, and indexes it. PostgreSQL stores the searchable passages and their provenance. MinIO holds the original bytes while the worker processes them. LangGraph orchestrates downstream interview workflows, which retrieve this indexed evidence when they run.

```mermaid
flowchart LR
    Input["Upload, GitHub file, or Gmail message"] --> API["FastAPI validates and scopes the input"]
    API --> Raw["MinIO stages the original bytes"]
    API --> Queue["PostgreSQL stores the run and job"]
    Queue --> Worker["Worker claims the job"]
    Raw --> Worker
    Worker --> Extract["Extract text and record source locations"]
    Extract --> Chunk["Split into overlapping passages"]
    Chunk --> Embed["OpenRouter embeddings in live mode"]
    Embed --> Index["PostgreSQL stores passages and vectors"]
    Index --> Retrieval["Scoped search, rank fusion, and reranking"]
    Retrieval --> Graph["LangGraph agents use and cite the evidence"]
```

## Where the evidence comes from

| Source | What InterviewOps ingests | Scope and provenance |
| --- | --- | --- |
| **Evidence library → Upload document** | A single text-based PDF, Markdown, or UTF-8 text file. The default upload limit is 10 MB. | A candidate can share it across their opportunities or attach it to one. The API verifies ownership of any selected opportunity. |
| **Connections & usage → GitHub evidence** | One file from an explicitly allowed repository using a saved token. Supported extensions are `.md`, `.txt`, `.py`, `.ts`, `.tsx`, and `.js`. | The connector fetches the file at a resolved commit SHA and saves the repository, path, SHA, and pinned URL. It reads code as text. |
| **Evidence library → Import GitHub → Index repository or folder** | A snapshot of eligible source and documentation files from the repository's default branch. The worker reads GitHub's tree and individual blobs, then indexes each as a text document. | Each citation carries a repository path and commit URL. The job preserves its commit and file cursor across retries. A completed reindex retires removed files in that selection while preserving older citations. |
| **Gmail import** | One selected recruiter's message. The connector extracts plain-text MIME parts, caps the combined body at 40,000 characters, and uses the Gmail snippet when the extracted text is empty. | The import requires an owned opportunity. The app saves an email record and indexes the body as a text document. |
| **Built-in study notes** | Technical reference documents on topics such as retrieval evaluation, durable workflows, and software fundamentals. | The app stages these for new Google sign-ins and labels their chunks `reference`. Candidate material uses the `candidate` collection. |

See [input handlers](../apps/api/interviewops/main.py), [Gmail and GitHub adapters](../apps/api/interviewops/integrations.py), and [study notes](../apps/api/interviewops/seed.py).

## What happens after upload

1. **Stage and enqueue.** FastAPI writes the bytes under an object key such as `documents/{owner_id}/{object_id}`. In one database transaction it creates an ingestion run and its job. The frontend gets a queued run immediately and can show its status under **Recent imports**. GitHub and Gmail fetch their selected input before enqueueing so the worker processes the captured bytes.
2. **Claim the job.** In PostgreSQL, the worker uses `FOR UPDATE SKIP LOCKED` so multiple workers can claim different jobs. A claim grants a 120-second lease. A heartbeat renews it every 20 seconds while processing. A candidate-level advisory lock serializes the worker's work for that account, including document version changes.
3. **Check for duplicates.** The worker computes a SHA-256 digest over the original bytes. An active document with the same owner, opportunity scope, stored filename, and digest can be reused before parsing or embedding. Changing the name or scope changes that identity. For GitHub, identical bytes at a newer commit can reuse an earlier active document and its original pinned provenance.
4. **Extract and split.** PDFs use `pypdf` to extract text page by page, with a 100-page limit. Markdown, text, and imported code are decoded as UTF-8. Extracted text must be nonempty and at most 400,000 characters. The splitter aims for roughly 2,200 characters, carries up to three lines forward when flushing a buffer, and splits long lines. It tracks page, section, and line ranges where available. Markdown headings update the section label. PDF line numbers refer to extracted text, so they may differ from the visual layout.
5. **Embed and commit.** In live mode, the worker sends passages to OpenRouter in batches of up to 32. It checks that the response contains one 1,536-dimensional vector per passage. One database transaction saves the document and all its chunks and marks prior versions of that filename inactive. Until that commit, the previous active version remains searchable.
6. **Record completion and clean up.** The worker records the resulting document ID on the run before deleting the staged input. It then marks the job done and the run completed. The searchable text and source metadata remain in PostgreSQL.

The ingestion branch runs directly in the worker. Its recovery comes from the job lease, duplicate detection, and the persisted document ID. Preparation and mock-interview runs use LangGraph checkpoints for graph state, such as the current question and interrupted answer step. See the [worker](../apps/api/interviewops/worker.py), [extraction and indexing](../apps/api/interviewops/retrieval.py), and [embedding adapter](../apps/api/interviewops/providers.py).

Repository indexing is another worker branch. It applies an extension allowlist, size limits, path exclusions, and checks for common credential patterns before passing eligible source text to the embedding provider. The checks are best effort. Use an authorized folder selection if the rest of the repository contains confidential files. See the [GitHub indexer](../apps/api/interviewops/github_index.py).

## What PostgreSQL keeps

| Record | Contents |
| --- | --- |
| **Document** | Filename, byte digest, version, active flag, scope, collection, chunk count, and embedding model. |
| **Chunk** | Stable passage ID, document ID, owner, opportunity scope, collection, text, vector, and source metadata. GitHub chunks also carry the pinned URL. |
| **Run and job** | Run status, resulting document ID, attempt count, lease, and latest job error. |
| **Model usage** | Provider request ID, model, latency, tokens, and provider-reported cost when available. Ingestion embedding calls are recorded for the candidate without an individual run ID in the usage table. |

Old chunks remain addressable by saved citations. New searches filter out inactive document versions. The staged PDF or file itself is temporary, so historical citations open stored passages rather than reconstructing the entire original upload. See the [storage adapter](../apps/api/interviewops/storage.py) and [database models](../apps/api/interviewops/db.py).

## How agents find and cite evidence

In a live PostgreSQL deployment, each search filters by authenticated owner, active document, and the requested opportunity or candidate-wide scope. Both keyword and vector search use those filters before ranking. The `candidate` and `reference` collection labels help agents distinguish a person's experience from technical guidance.

PostgreSQL full-text search uses an English GIN index and returns up to 20 keyword matches. The vector search embeds the query and orders eligible passages by cosine distance, also returning up to 20. Reciprocal rank fusion adds a score of `1 / (60 + rank)` for each list a passage appears in, with rank starting at one. The system sends up to 12 fused candidates to an OpenRouter reranker and returns up to six by default. Keyword matches help with exact terms such as `pgvector`, while vector search can match a paraphrase such as “recovering a background job after a crash.”

The downstream workflow supplies those passages and their IDs to agents. Citation validation checks that returned IDs belong to the supplied evidence set. When the candidate opens a source, `GET /sources/{id}` checks ownership again and returns the passage and its metadata. These checks verify access and source references. Assessing whether a passage actually supports a model's claim remains a separate quality problem.

Demo mode uses local keyword matching and skips embeddings and model reranking, so it can show ingestion and citations without spending OpenRouter credits. See [retrieval and citation validation](../apps/api/interviewops/retrieval.py) and [downstream workflows](../apps/api/interviewops/workflows.py).

## Failure recovery and tradeoffs

| Scenario | Current behavior |
| --- | --- |
| The worker exits mid-job | An expired lease can be reclaimed. If the document ID was already saved, the worker skips parsing and embedding and retries cleanup. If indexing committed first, the duplicate check can find the active document while the staged bytes still exist. |
| The embedding provider has a temporary failure | Errors classified as retryable by the provider adapter get bounded backoff, with up to three attempts in that job cycle. If failure happens before the index commit, a retry can re-embed earlier batches. |
| The PDF is scanned or the text cannot be parsed | The ingestion run can fail. For scanned PDFs, provide an OCR-produced or text-based copy. The pipeline expects extractable text. |
| An upload stages bytes but the database write fails | Object storage and PostgreSQL have separate commits. A staged object can be left behind if enqueueing fails or processing permanently fails. A document staging expiry policy would address that gap. |
| The embedding model changes | Existing vectors need to be rebuilt in the new model's embedding space. The database expects 1,536 dimensions, but that dimension match alone does not make two models' vectors comparable. |
| The corpus grows substantially | The repository defines a full-text GIN index. Vector retrieval currently sorts eligible chunks by cosine distance without an HNSW or IVFFlat index. Measure latency and recall before choosing an approximate vector index. |

The current design favors a single database for authorization, versioning, keyword search, and vectors. That simplifies local deployment and keeps replacement atomic. The main scaling costs are larger cosine searches and the candidate lock staying held across embedding calls. Useful next measurements would include ingestion time by document size, search latency by corpus size, and retrieval recall on representative labeled queries.

## Demo and interview explanation

1. In **Evidence library**, upload a short Markdown file describing a project decision. For example, explain why a worker uses leases, how it handles duplicate jobs, and what test confirmed recovery.
2. Watch **Recent imports** until it completes. Upload the same file again to demonstrate deduplication. Change the same filename's content and upload again to show a new version.
3. Generate a preparation brief for a relevant opportunity. Open one of its source links and explain how the passage connects to the recommendation.
4. To demonstrate scoped evidence, attach another document to a specific opportunity and compare its availability in that opportunity with a different one under the same account.

A short explanation you can give in an interview:

> When a candidate uploads a résumé or imports project evidence, the API stages the file and queues a durable job. The worker extracts and chunks the text, adds embeddings, and saves the passages with source locations. We filter by candidate and opportunity before combining keyword and vector results. That gives the interview agent relevant passages to cite. If the worker restarts, the job lease and saved document ID let it resume without asking the candidate to upload the file again.

Tests cover document deduplication and replacement, owner and opportunity isolation, citation validation, recovery after staged-input cleanup, and the live PostgreSQL query path with controlled embeddings. The retrieval evaluator measures document Recall@5 on labeled fixture queries. That checks whether expected documents were surfaced, while judging interview answer quality requires a separate evaluation. See the [retrieval tests](../apps/api/tests/test_security_retrieval.py), [worker recovery tests](../apps/api/tests/test_workflows.py), [PostgreSQL retrieval tests](../apps/api/tests/test_postgres_retrieval.py), and [retrieval evaluator](../apps/api/interviewops/evaluate.py).
