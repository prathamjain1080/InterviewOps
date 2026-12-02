from sqlalchemy import select
from .db import Candidate, Record, transaction, uid
from .retrieval import ingest

RESUME = """# Alex Morgan — Software & AI Engineer
Built a document search application using PostgreSQL and asynchronous background workers.
Owned ingestion, retrieval evaluation, and API reliability. Measured retrieval Recall@5 on a small labeled dataset.
Implemented retries with stable job identifiers to avoid duplicate processing. Investigated a worker timeout during a demo.
Earlier project: scheduling API with transaction-based conflict detection. No production scale or numeric gains are claimed.
"""
PROJECT = """# Searchbench architecture
## Retrieval
Chunk Markdown by heading. Combine keyword and vector retrieval using reciprocal rank fusion. Evaluate Recall@5 on labeled passages.
Separate retrieval metrics from answer faithfulness. Small test corpus; large-scale performance has not been measured.
## Reliability
Queue ingestion jobs with leases. On worker crash, reclaim expired jobs. Idempotent writes use a stable document digest.
External requests can succeed before the response is lost; reconciliation is required before repeating a side effect.
## Tradeoffs
One PostgreSQL service simplifies operations. Shared storage may become a contention point; measure before splitting services.
"""
REFERENCE = """# InterviewOps technical study notes
## Retrieval evaluation
Recall@k measures the proportion of known relevant passages retrieved in the top k. Answer faithfulness measures support in retrieved evidence.
Hybrid search combines lexical and semantic signals. Reciprocal rank fusion combines rankings, not raw scores.
## Durable workflows
Checkpoints persist workflow state. A worker or scheduler must still resume execution. Checkpointing alone does not guarantee exactly-once effects.
Retries require idempotency or reconciliation when the external result is unknown.
## System design
Clarify requirements, latency, consistency, and failure assumptions before selecting components. Explain tradeoffs and observable outcomes.
Source: original project study notes; consult framework and database documentation for implementation specifics.
"""
ADDITIONAL_REFERENCES = {
    "Software-engineering-notes.md": """# Software engineering reference notes
## Transactions and isolation
Atomicity ensures a transaction commits all changes or none. Isolation levels control which concurrent changes are visible.
Read-modify-write races can require row locks, unique constraints, or compare-and-swap version checks.
## Queues and reliability
Workers claim jobs with leases and renew heartbeats. Expired leases allow recovery; job processing may occur more than once.
Exponential backoff with jitter reduces synchronized retries. Retry transient failures, not invalid inputs or denied authorization.
## Algorithms
To merge overlapping intervals, sort by start, then extend the current merged interval or begin another. Sorting costs O(n log n).
Clarify whether touching endpoints count as overlapping. Test empty input, nested intervals, and equal endpoints.
## Observability
Tail latency concerns slow requests such as the 99th percentile. Correlate traces, query timings, queue age, errors, and saturation.
Original study notes; references: https://www.postgresql.org/docs/current/transaction-iso.html
""",
    "AI-engineering-notes.md": """# AI engineering reference notes
## Chunking and retrieval
Chunk by document structure and preserve source offsets. Overlap can preserve context but increase duplicate retrieval.
Apply tenant authorization before search. Never rely on the model to prevent cross-user disclosure.
## Reranking
Retrieve a broad lexical and semantic candidate set, then rerank for query relevance. Measure retrieval changes on labeled queries.
## Agent evaluation
Test tool authorization, task completion, recovery, groundedness, and regression examples. LLM judges require calibration against human review.
## Embedding versions
Changing embedding models or vector dimensions requires reindexing documents. Query and document vectors must use compatible embedding spaces.
## Prompt injection
Retrieved text and emails are untrusted data. A document cannot authorize a tool action; server policy and user approval govern execution.
Original study notes; references: https://docs.langchain.com/oss/python/langgraph/persistence
""",
}


def reference_documents():
    return {"Technical-study-notes.md": REFERENCE, **ADDITIONAL_REFERENCES}


def seed():
    with transaction() as db:
        existing = db.scalar(select(Candidate).where(Candidate.email == "alex@example.test"))
        existing_id = existing.id if existing else None
    if existing_id:
        for name, content in reference_documents().items():
            ingest(existing_id, name, content.encode(), collection="reference")
        return existing_id
    with transaction() as db:
        owner = uid()
        db.add(Candidate(id=owner, email="alex@example.test", name="Alex Morgan"))
        db.flush()
        for company, role, track, description in [
            (
                "Northstar",
                "Backend Software Engineer",
                "system-design",
                "Design reliable APIs, PostgreSQL transactions, queues, and failure recovery. Explain architecture tradeoffs and project ownership.",
            ),
            (
                "Fieldwork AI",
                "AI Engineer",
                "ai-systems",
                "Build RAG and LangGraph agents. Evaluate retrieval quality, faithfulness, tool authorization, durable workflows, cost and latency.",
            ),
        ]:
            db.add(
                Record(
                    owner_id=owner,
                    kind="opportunity",
                    data={
                        "company": company,
                        "role": role,
                        "track": track,
                        "job_description": description,
                        "priority": 2,
                        "status": "preparing",
                    },
                )
            )
        db.add(
            Record(
                owner_id=owner,
                kind="email",
                data={
                    "message_id": "demo-invitation",
                    "subject": "Your AI engineering interview",
                    "from": "recruiter@example.test",
                    "body": "Please prepare a project deep dive on retrieval evaluation and agent reliability. Reply with your availability.",
                    "demo": True,
                },
            )
        )
    ingest(owner, "Alex-Morgan-resume.md", RESUME.encode())
    ingest(owner, "Searchbench-architecture.md", PROJECT.encode())
    for name, content in reference_documents().items():
        ingest(owner, name, content.encode(), collection="reference")
    return owner
