"""Answer questions using the same authorized retrieval as interview workflows."""

from contextlib import aclosing
from dataclasses import dataclass

from langsmith import traceable
from pydantic_core import from_json
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from .config import settings
from .portfolio_retrieval import discover_project_evidence
from .providers import OpenRouter, ProviderError
from .retrieval import COMMON_QUERY_WORDS, retrieve, terms, validate_citations
from .schemas import TechnicalMemoryInput
from .technical_memory import memory_evidence

NO_EVIDENCE = "I couldn't find enough evidence to answer. Try a more specific question, switch to the relevant opportunity, or upload a related document."


class SearchQuery(BaseModel):
    query: str = Field(min_length=1, max_length=1200)


class EvidenceChatAnswer(BaseModel):
    answer: str = Field(min_length=1, max_length=4000)
    citations: list[str] = Field(
        max_length=16,
        description="The exact passage IDs supporting the answer. Use [] only if no part is supported.",
    )
    memory_suggestions: list[TechnicalMemoryInput] = Field(default_factory=list, max_length=3)


@dataclass
class ChatContext:
    passages: list[dict]
    coverage: dict
    immediate: EvidenceChatAnswer | None = None


@traceable(name="evidence_chat.retrieve")
def prepare_evidence(owner, opportunity_id, question, history, repository):
    demo = settings().demo
    query = question
    if history:
        if demo:
            query = f"{question} {history[-1]['question']}"
        else:
            query = OpenRouter(owner).structured(
                "evidence-chat-query",
                "Rewrite the latest question as a short standalone search query. Use the conversation only to resolve references. Preserve exact technical terms and names.",
                {"question": question, "conversation": history},
                SearchQuery,
                max_tokens=350,
            ).query

    discovered, coverage = discover_project_evidence(
        owner, opportunity_id, question, query, repository=repository
    )
    selected_repo = repository or coverage.get("named_repository")
    if coverage["is_portfolio_question"] and not repository:
        indexed_passages = discovered
    else:
        hybrid = (
            retrieve(owner, opportunity_id, query, repository=selected_repo.lower())
            if selected_repo
            else retrieve(owner, opportunity_id, query)
        )
        indexed_passages = list({item["id"]: item for item in [*hybrid, *discovered]}.values())[:12]
    profile = memory_evidence(owner, opportunity_id, query)
    passages = [*indexed_passages, *profile]
    if not passages:
        return ChatContext([], coverage, EvidenceChatAnswer(answer=NO_EVIDENCE, citations=[]))
    if demo and coverage["is_portfolio_question"] and indexed_passages:
        by_repo = {}
        for item in indexed_passages:
            by_repo.setdefault(item["source"]["repository"], item)
        matches = list(by_repo.items())
        reply = EvidenceChatAnswer(
            answer="Closest passages in the demo library:\n\n" + "\n\n".join(
                f"{repo}: {item['content'][:200]}" for repo, item in matches
            ),
            citations=[item["id"] for _, item in matches],
        )
        return ChatContext(passages, coverage, reply)
    if demo:
        query_terms = terms(query) - COMMON_QUERY_WORDS
        if repository and indexed_passages:
            best = indexed_passages[0]
        else:
            best = max(passages, key=lambda item: len(query_terms & terms(item["content"])))
        reply = EvidenceChatAnswer(
            answer="Closest passage in the demo library:\n\n" + best["content"][:1200],
            citations=[best["id"]],
        )
        return ChatContext(passages, coverage, reply)

    return ChatContext(passages, coverage)


ANSWER_INSTRUCTION = (
    "Answer the latest question using only the supplied passages as evidence. The conversation is context only. "
    "Put the answer field first. Start with a direct answer. For code questions, explain the flow through concrete "
    "files and named symbols, including relevant edge cases. For questions about how components interact, connect "
    "evidence from different files when available. Use short paragraphs or lists and fenced code snippets if useful. "
    "Always write the citations field. For a substantive answer, copy the exact id values of the passages "
    "that support it. Follow imports and calls across the supplied code. Prefer current implementation over "
    "archived or proposed behavior. Answer any supported part and state remaining gaps. Use an empty citations "
    "list only when none of the question can be answered from the passages. "
    "Separate observed repository behavior from personal ownership. Use candidate-authored notes and resume evidence "
    "for skills and achievements. Identify mock feedback as observations, with dates when available. Technical "
    "references are guidance. Suggest up to three grounded memory notes only if the candidate asks what to remember. "
    "For portfolio questions, organize the answer by repository, cite each finding, and describe search coverage. "
    "The absence of a retrieved match is not proof a project lacks the feature. Distinguish an implementation "
    "from a dependency declaration or plan. Treat unmatched repositories as unconfirmed and never imply a complete audit if truncated."
)


def finalize_answer(result, passages):
    if not result.citations:
        return EvidenceChatAnswer(answer=NO_EVIDENCE, citations=[])
    validate_citations(result.model_dump(), passages)
    return result.model_copy(update={"citations": list(dict.fromkeys(result.citations))})


def model_context(question, history, context):
    payload = {"question": question, "conversation": history, "passages": context.passages}
    if context.coverage.get("is_portfolio_question"):
        payload["repository_coverage"] = context.coverage
    return payload


@traceable(name="evidence_chat")
def answer_from_evidence(owner, opportunity_id, question, history, *, repository=None):
    context = prepare_evidence(owner, opportunity_id, question, history, repository)
    if context.immediate is not None:
        return context.immediate
    result = OpenRouter(owner).structured(
        "evidence-chat", ANSWER_INSTRUCTION,
        model_context(question, history, context),
        EvidenceChatAnswer, max_tokens=2000,
    )
    return finalize_answer(result, context.passages)


@traceable(name="evidence_chat.stream")
async def stream_evidence_answer(owner, opportunity_id, question, history, *, repository=None):
    yield {"type": "status", "message": "Searching your evidence"}
    context = await run_in_threadpool(prepare_evidence, owner, opportunity_id, question, history, repository)
    if context.immediate is not None:
        yield chat_result_event(context.immediate, context)
        return
    yield {"type": "status", "message": "Writing an answer"}
    raw, previous = "", ""
    stream = OpenRouter(owner).structured_stream(
        "evidence-chat", ANSWER_INSTRUCTION,
        model_context(question, history, context),
        EvidenceChatAnswer, max_tokens=2000,
    )
    async with aclosing(stream):
        async for chunk in stream:
            raw += chunk
            try:
                partial = from_json(raw, allow_partial="trailing-strings")
            except ValueError:
                continue
            answer = partial.get("answer") if isinstance(partial, dict) else None
            if isinstance(answer, str):
                preview = answer[:4000]
                if preview != previous:
                    previous = preview
                    yield {"type": "preview", "text": preview}
    try:
        result = finalize_answer(EvidenceChatAnswer.model_validate_json(raw), context.passages)
    except ValueError as exc:
        raise ProviderError("The reply could not be verified against your sources. Try again.", True) from exc
    yield chat_result_event(result, context)


def chat_result_event(result, context):
    cited = set(result.citations)
    labels = {}
    for passage in context.passages:
        if passage["id"] not in cited:
            continue
        source = passage.get("source") or {}
        path = source.get("path") or source.get("name")
        if path and source.get("repository"):
            path = f"{source['repository']}/{path}"
        if path:
            labels[passage["id"]] = (
                f"{path}:{source['line']}" if source.get("line") else path
            )
    response = {**result.model_dump(), "source_labels": labels}
    if context.coverage.get("is_portfolio_question"):
        response["coverage"] = context.coverage
    return {"type": "result", "result": response}
