"""Answer questions using the same authorized retrieval as interview workflows."""

from langsmith import traceable
from pydantic import BaseModel, Field

from .config import settings
from .providers import OpenRouter
from .retrieval import COMMON_QUERY_WORDS, retrieve, terms, validate_citations
from .schemas import TechnicalMemoryInput
from .technical_memory import memory_evidence

NO_EVIDENCE = "I couldn't find enough evidence to answer. Try a more specific question, switch to the relevant opportunity, or upload a related document."


class SearchQuery(BaseModel):
    query: str = Field(min_length=1, max_length=1200)


class EvidenceChatAnswer(BaseModel):
    answer: str = Field(min_length=1, max_length=4000)
    citations: list[str] = Field(default_factory=list, max_length=6)
    memory_suggestions: list[TechnicalMemoryInput] = Field(default_factory=list, max_length=3)


@traceable(name="evidence_chat")
def answer_from_evidence(owner, opportunity_id, question, history, *, repository=None):
    router = OpenRouter(owner)
    demo = settings().demo
    query = question
    if history:
        if demo:
            query = f"{question} {history[-1]['question']}"
        else:
            query = router.structured(
                "evidence-chat-query",
                "Rewrite the latest question as a short standalone search query. Use the conversation only to resolve references. Preserve exact technical terms and names.",
                {"question": question, "conversation": history},
                SearchQuery,
                max_tokens=350,
            ).query

    passages = (
        retrieve(owner, opportunity_id, query, repository=repository.lower())
        if repository
        else retrieve(owner, opportunity_id, query)
    )
    profile = memory_evidence(owner, opportunity_id, query)
    indexed_passages = passages
    passages = indexed_passages + profile
    if not passages:
        return EvidenceChatAnswer(answer=NO_EVIDENCE)
    if demo:
        query_terms = terms(query) - COMMON_QUERY_WORDS
        if repository and indexed_passages:
            best = indexed_passages[0]
        else:
            best = max(passages, key=lambda item: len(query_terms & terms(item["content"])))
        return EvidenceChatAnswer(
            answer="Closest passage in the demo library:\n\n" + best["content"][:1200],
            citations=[best["id"]],
        )

    result = router.structured(
        "evidence-chat",
        "Answer the latest question using only the supplied passages as evidence. The conversation is context only. "
        "Use plain text with short paragraphs or lists. Cite passage IDs supporting your claims. "
        "If the supplied evidence is insufficient, return an empty citations list. "
        "Distinguish repository behavior from personal ownership. A file shows what the code does and does not prove who wrote it. "
        "Use candidate-authored notes and resume evidence for skills and achievements. Treat practice-feedback passages as observations "
        "from mock sessions, report dates when available, and avoid treating a low score as a permanent weakness. "
        "For broad profile questions, synthesize skills, achievements and growth areas with one or more citations per supported section. "
        "Describe technical references as guidance, and never attribute them to the candidate's work. "
        "Only when the user asks what to remember, propose up to three useful memory_suggestions grounded in cited evidence. "
        "Label progress goals as goals. Never turn a repository implementation into a personal achievement without explicit support.",
        {"question": question, "conversation": history, "passages": passages},
        EvidenceChatAnswer,
        max_tokens=1200,
    )
    if not result.citations:
        return EvidenceChatAnswer(answer=NO_EVIDENCE)
    validate_citations(result.model_dump(), passages)
    return result.model_copy(update={"citations": list(dict.fromkeys(result.citations))})
