import hashlib
import io
import math
import re
from collections import defaultdict
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy import select, or_, delete, func, literal_column, case
from langsmith import traceable
from pydantic import BaseModel
from .config import settings
from .db import Chunk, Record, transaction, uid, engine
from .providers import OpenRouter

COURSE_COLLECTION = "course-reference"
MAX_PDF_PAGES = 250


def extract(content, filename):
    if filename.lower().endswith(".pdf"):
        try:
            reader = PdfReader(io.BytesIO(content))
            if reader.is_encrypted:
                raise ValueError("Upload an unlocked copy of this PDF")
            if len(reader.pages) > MAX_PDF_PAGES:
                raise ValueError(f"PDFs are limited to {MAX_PDF_PAGES} pages")
            # PDF fonts can yield NUL characters, which PostgreSQL text columns reject.
            pages = [
                ((page.extract_text() or "").replace("\x00", ""), {"page": i + 1})
                for i, page in enumerate(reader.pages)
            ]
        except PdfReadError as exc:
            raise ValueError("This PDF could not be read. Upload a valid text-based PDF.") from exc
    else:
        pages = [(content.decode("utf-8"), {"section": "Document"})]
    if not any(text.strip() for text, _ in pages):
        raise ValueError("No extractable text. Upload a text-based PDF, Markdown, or text document.")
    if sum(len(t) for t, _ in pages) > 400000:
        raise ValueError("Extracted document exceeds 400,000 characters")
    return pages


def split_pages(pages):
    for text, location in pages:
        heading = location.get("section", "Document")
        buffer, start_line = [], 1
        for line_no, line in enumerate(text.splitlines(), 1):
            if line.startswith("#"):
                heading = line.lstrip("# ")
            if sum(map(len, buffer)) + len(line) > 2200 and buffer:
                yield (
                    "\n".join(buffer),
                    {**location, "section": heading, "line": start_line, "end_line": line_no - 1},
                )
                buffer = buffer[-3:]
                start_line = max(1, line_no - len(buffer))
            if not buffer:
                start_line = line_no
            # Bound long unbroken paragraphs too.
            for offset in range(0, max(1, len(line)), 2200):
                segment = line[offset : offset + 2200]
                if len(segment) == 2200:
                    yield segment, {**location, "section": heading, "line": line_no, "end_line": line_no}
                else:
                    buffer.append(segment)
        if any(buffer):
            yield (
                "\n".join(buffer),
                {**location, "section": heading, "line": start_line, "end_line": len(text.splitlines())},
            )


@traceable(name="ingestion")
def ingest(owner, name, content, opportunity_id=None, *, collection="candidate", source_extra=None):
    digest = hashlib.sha256(content).hexdigest()
    with transaction() as db:
        prior = db.scalars(
            select(Record).where(
                Record.owner_id == owner, Record.kind == "document", Record.opportunity_id == opportunity_id,
                func.coalesce(Record.data["collection"].as_string(), "candidate") == collection,
            )
        ).all()
        for item in prior:
            if (
                item.data.get("sha256") == digest
                and item.data.get("name") == name
                and item.data.get("active")
            ):
                return item.id
    parts = list(split_pages(extract(content, name)))
    vectors = []
    router = OpenRouter(owner)
    for offset in range(0, len(parts), 32):
        batch = [text for text, _ in parts[offset : offset + 32]]
        if source_extra and source_extra.get("path"):
            label = "/".join(filter(None, (source_extra.get("repository"), source_extra["path"])))
            batch = [f"Source file: {label}\n\n{text}" for text in batch]
        vectors.extend(router.embeddings(batch))
    document_id = uid()
    with transaction() as db:
        # Recheck under the worker's candidate lock to avoid replacing a newer version.
        version = 1
        for item in prior:
            if item.data.get("name") == name:
                version = max(version, item.data.get("document_version", 1) + 1)
                current = db.get(Record, item.id)
                current.data = {**current.data, "active": False}
                # Keep historical passages addressable by saved citations; exclude them from new searches.
        db.add(
            Record(
                id=document_id,
                owner_id=owner,
                kind="document",
                opportunity_id=opportunity_id,
                data={
                    "name": name,
                    "sha256": digest,
                    "active": True,
                    "document_version": version,
                    "collection": collection,
                    "chunks": len(parts),
                    **{
                        key: source_extra[key]
                        for key in ("repository", "path", "repository_snapshot")
                        if source_extra and key in source_extra
                    },
                    "embedding_model": "demo-keyword"
                    if settings().demo
                    else settings().openrouter_embedding_model,
                },
            )
        )
        db.flush()
        for (text, location), vector in zip(parts, vectors):
            db.add(
                Chunk(
                    owner_id=owner,
                    document_id=document_id,
                    opportunity_id=opportunity_id,
                    content=text,
                    embedding=vector,
                    collection=collection,
                    source={"name": name, "version": version, **location, **(source_extra or {})},
                )
            )
    return document_id


class Ranking(BaseModel):
    ids: list[str]


def terms(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


COMMON_QUERY_WORDS = {
    "a",
    "an",
    "and",
    "about",
    "are",
    "can",
    "did",
    "do",
    "does",
    "for",
    "how",
    "i",
    "in",
    "is",
    "it",
    "me",
    "my",
    "of",
    "on",
    "or",
    "should",
    "the",
    "to",
    "use",
    "was",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "with",
    "you",
}


@traceable(name="hybrid_retrieval", run_type="retriever")
def retrieve(
    owner, opportunity_id, query, run_id=None, limit=6, *,
    repository=None, collection=None, rerank_excerpt=None, on_activity=None,
):
    scope = (
        Chunk.owner_id == owner,
        or_(Chunk.opportunity_id == opportunity_id, Chunk.opportunity_id.is_(None)),
        Chunk.document_id.in_(select(Record.id).where(Record.data["active"].as_boolean() == True)),
    )
    if repository:
        scope += (func.lower(Chunk.source["repository"].as_string()) == repository.lower(),)
    if collection:
        scope += (Chunk.collection == collection,)
    query_terms = terms(query) - COMMON_QUERY_WORDS
    if on_activity:
        on_activity("keyword-search", "Searching keywords and file names")
    with transaction() as db:
        filenames = []
        paths = list(dict.fromkeys(re.findall(
            r"[a-z0-9_./-]+\.(?:[a-z][a-z0-9]{0,9})\b", query.lower()
        )))[:8]
        tokens = paths or sorted(
            (term for term in query_terms if len(term) >= 4),
            key=lambda term: (-len(term), term),
        )[:8]
        if tokens:
            path = func.lower(Chunk.source["path"].as_string())
            matches = [path.contains(token, autoescape=True) for token in tokens]
            filenames = db.scalars(
                select(Chunk)
                .where(*scope, or_(*matches))
                .order_by(
                    sum(case((match, 1), else_=0) for match in matches).desc(),
                    Chunk.document_id, Chunk.id,
                )
                .limit(16)
            ).all()
        if engine.dialect.name == "postgresql" and not settings().demo:
            config = literal_column("'english'::regconfig")
            # Match technical terms independently so conversational wording doesn't erase lexical hits.
            lexemes = sorted(query_terms, key=lambda term: (-len(term), term))[:20]
            tsquery = func.to_tsquery(config, " | ".join(lexemes))
            document = func.to_tsvector(config, Chunk.content)
            lexical = db.scalars(
                select(Chunk)
                .where(*scope, document.op("@@")(tsquery))
                .order_by(func.ts_rank_cd(document, tsquery).desc())
                .limit(20)
            ).all()
            if on_activity:
                on_activity("semantic-search", "Searching by meaning")
            vector = OpenRouter(owner, run_id).embeddings([query])[0]
            semantic = db.scalars(
                select(Chunk)
                .where(*scope, Chunk.embedding.is_not(None))
                .order_by(Chunk.embedding.cosine_distance(vector))
                .limit(20)
            ).all()
        else:
            all_chunks = db.scalars(select(Chunk).where(*scope)).all()
            lexical = sorted(
                (c for c in all_chunks if query_terms & terms(c.content)),
                key=lambda c: len(query_terms & terms(c.content)) / max(1, math.sqrt(len(terms(c.content)))),
                reverse=True,
            )[:20]
            semantic = []
        scores, chunks = defaultdict(float), {}
        for ranking, weight in ((lexical, 1), (semantic, 1), (filenames, 2 if paths else 1)):
            for rank, chunk in enumerate(ranking):
                scores[chunk.id] += weight / (60 + rank + 1)
                chunks[chunk.id] = chunk
        ordered = []
        per_document = defaultdict(int)
        for key in sorted(scores, key=scores.get, reverse=True):
            document_id = chunks[key].document_id
            if per_document[document_id] < (6 if repository or paths else 3):
                ordered.append(key)
                per_document[document_id] += 1
            if len(ordered) == 16:
                break
        evidence = [
            {
                "id": key,
                "content": chunks[key].content,
                "source": chunks[key].source,
                "collection": chunks[key].collection,
                "score": scores[key],
            }
            for key in ordered
        ]
    if evidence and not settings().demo:
        if on_activity:
            on_activity("rerank", f"Reranking {len(evidence)} matching passages")
        ranked = OpenRouter(owner, run_id).structured(
            "retrieval-reranker",
            "Rank the supplied passage IDs by relevance to the query. Exclude irrelevant passages. Return only supplied IDs.",
            {"query": query, "passages": [
                {**passage, "content": passage["content"][:rerank_excerpt]}
                for passage in evidence
            ]},
            Ranking,
        )
        lookup = {item["id"]: item for item in evidence}
        evidence = [lookup[key] for key in dict.fromkeys(ranked.ids) if key in lookup]
    return evidence[:limit]


def validate_citations(output, evidence):
    allowed = {item["id"] for item in evidence}

    def visit(value):
        if isinstance(value, dict):
            for key, val in value.items():
                if key == "citations" and any(c not in allowed for c in val):
                    raise ValueError("Agent cited a source outside the authorized retrieval set")
                visit(val)
        elif isinstance(value, list):
            for val in value:
                visit(val)

    visit(output)
    return output
