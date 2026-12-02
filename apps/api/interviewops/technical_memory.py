"""Candidate-authored technical facts and feedback from completed interviews."""

import re

from sqlalchemy import select

from .db import Record, transaction

MEMORY_KIND = "technical-memory"


def memory_records(owner):
    with transaction() as db:
        return list(
            db.scalars(
                select(Record)
                .where(Record.owner_id == owner, Record.kind == MEMORY_KIND)
                .order_by(Record.created_at.desc(), Record.id)
            )
        )


def memory_passage(record):
    data = record.data
    if record.kind == MEMORY_KIND:
        name = data["title"]
        content = f"{data['category']} — {name}\n{data['detail']}"
        section = "Candidate note"
        collection = "profile"
    elif record.kind == "skill-feedback":
        improvements = data.get("improvements", [])
        if not improvements:
            return None
        name = f"Practice topics · {data.get('track', 'practice')}"
        content = "\n".join(improvements)
        section = "Skills flagged during mock practice"
        collection = "practice-feedback"
    elif (
        record.kind == "run"
        and data.get("workflow") in {"mock", "mock-review"}
        and data.get("status") == "completed"
    ):
        dimensions = data.get("evaluation", {}).get("dimensions", [])
        if not dimensions:
            return None
        name = f"Mock feedback · {data.get('track', 'practice')}"
        content = "\n".join(
            f"{dimension['name']} ({dimension['score']}/5): {dimension['improvement']}"
            for dimension in dimensions
        )
        section = f"AI assessment from a completed mock · {record.updated_at.date().isoformat()}"
        collection = "practice-feedback"
    else:
        return None
    return {
        "id": f"memory:{record.id}",
        "content": content,
        "source": {"name": name, "section": section, "version": record.version},
        "collection": collection,
    }


def memory_evidence(owner, opportunity_id, query):
    from .retrieval import COMMON_QUERY_WORDS, terms

    # Prioritize matching notes while keeping recently entered profile categories available
    # for broad questions such as asking what the candidate should practice next.
    query_terms = terms(query) - COMMON_QUERY_WORDS
    broad_profile = bool(
        re.search(
            r"\b(?:my (?:skills?|profile|achievements?|shortcomings?|weakness(?:es)?|goals?|resume|strengths?)|"
            r"(?:what|where) (?:should|can) i (?:practice|improve)|growth areas)\b",
            query,
            re.IGNORECASE,
        )
    )
    with transaction() as db:
        notes = db.scalars(
            select(Record)
            .where(Record.owner_id == owner, Record.kind == MEMORY_KIND)
            .order_by(Record.created_at.desc(), Record.id)
        ).all()
        feedback = db.scalars(
            select(Record)
            .where(
                Record.owner_id == owner,
                Record.kind == "run",
                Record.data["workflow"].as_string() == "mock",
                Record.data["status"].as_string() == "completed",
                Record.opportunity_id == opportunity_id,
            )
            .order_by(Record.updated_at.desc())
            .limit(8)
        ).all()
        note_passages = [memory_passage(note) for note in notes]
        # Transfer only generic skill coaching from other opportunities. Those records
        # do not include recruiter context, interview transcripts, or answer excerpts.
        shared = db.scalars(
            select(Record)
            .where(Record.owner_id == owner, Record.kind == "skill-feedback")
            .order_by(Record.created_at.desc())
            .limit(10)
        ).all()
        feedback_passages = [passage for run in feedback if (passage := memory_passage(run))]
        feedback_passages += [passage for item in shared if (passage := memory_passage(item))]

    def select_relevant(passages, limit):
        ranked = [(len(query_terms & terms(passage["content"])), passage) for passage in passages]
        return [
            passage
            for score, passage in sorted(ranked, key=lambda item: item[0], reverse=True)
            if score or broad_profile
        ][:limit]

    selected = select_relevant(note_passages, 10) + select_relevant(feedback_passages, 4)
    return select_relevant(selected, 14)
