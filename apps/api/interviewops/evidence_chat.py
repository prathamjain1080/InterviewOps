"""Answer questions using the same authorized retrieval as interview workflows."""

import asyncio
from contextlib import aclosing
from dataclasses import dataclass
import re
from pathlib import PurePosixPath
from threading import Event

from langsmith import traceable
from pydantic_core import from_json
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from .config import settings
from .portfolio_retrieval import (
    IMPLEMENTATION_EXTENSIONS,
    discover_project_evidence,
    lookup_code_symbols,
    requested_symbols,
)
from .providers import OpenRouter, ProviderError
from .retrieval import COMMON_QUERY_WORDS, COURSE_COLLECTION, retrieve, terms, validate_citations
from .schemas import TechnicalMemoryInput
from .technical_memory import memory_evidence

NO_EVIDENCE = "I couldn't find enough evidence to answer. Try a more specific question, switch to the relevant opportunity, or upload a related document."
LOCATE_IMPLEMENTATION = re.compile(r"\b(?:where|show|find|locate|point me)\b", re.IGNORECASE)
MEMBER_CALL = re.compile(r"\b([a-z][a-zA-Z0-9]*)\.[a-zA-Z_]\w*\(")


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
    symbol_sources: dict | None = None


def companion_symbols(passages, named):
    references = {}
    for passage in passages:
        for call in MEMBER_CALL.findall(passage["content"]):
            if call.islower():
                continue
            candidate = call[0].upper() + call[1:]
            if candidate not in named:
                references[candidate] = references.get(candidate, 0) + 1
    return sorted(references, key=lambda name: (-references[name], name))[:6]


@traceable(name="evidence_chat.retrieve")
def prepare_evidence(owner, opportunity_id, question, history, repository, *, course_only=False, on_activity=None):
    demo = settings().demo
    query = question
    if history:
        if demo:
            query = f"{question} {history[-1]['question']}"
        else:
            if on_activity:
                on_activity("rewrite-query", "Resolving context from your earlier messages")
            query = OpenRouter(owner).structured(
                "evidence-chat-query",
                "Rewrite the latest question as a short standalone search query. Use the conversation only to resolve references. Preserve exact technical terms and names.",
                {"question": question, "conversation": history},
                SearchQuery,
                max_tokens=350,
            ).query

    activity_args = {"on_activity": on_activity} if on_activity else {}
    if course_only:
        passages = retrieve(owner, None, query, collection=COURSE_COLLECTION, **activity_args)
        if not passages:
            return ChatContext([], {}, EvidenceChatAnswer(
                answer="No matching course passages were found. Try a module name or a specific topic.",
                citations=[],
            ))
        if demo:
            best = passages[0]
            return ChatContext(passages, {}, EvidenceChatAnswer(
                answer="Closest passage in the demo library:\n\n" + best["content"][:1200],
                citations=[best["id"]],
            ))
        return ChatContext(passages, {})

    if on_activity:
        on_activity("project-search", "Looking for relevant indexed projects")
    discovered, coverage = discover_project_evidence(
        owner, opportunity_id, question, query, repository=repository
    )
    selected_repo = repository or coverage.get("named_repository")
    symbols = requested_symbols(question, selected_repo) if selected_repo else []
    if symbols and on_activity:
        on_activity("symbol-search", "Looking up code definitions")
    symbol_hits = lookup_code_symbols(owner, opportunity_id, selected_repo, symbols) if symbols else {}
    if len(symbols) == 1 and not symbol_hits and LOCATE_IMPLEMENTATION.search(question):
        return ChatContext([], coverage, EvidenceChatAnswer(
            answer=(
                f"I could not verify `{symbols[0]}` in the indexed implementation of `{selected_repo}`. "
                "It may be outside the indexed snapshot or part of a different repository."
            ),
            citations=[],
        ))
    if coverage["is_portfolio_question"] and not repository:
        indexed_passages = discovered
    else:
        hybrid = (
            retrieve(owner, opportunity_id, query, repository=selected_repo.lower(), **activity_args)
            if selected_repo
            else retrieve(owner, opportunity_id, query, **activity_args)
        )
        if symbol_hits:
            companions = companion_symbols([*symbol_hits.values(), *hybrid[:3]], symbols)
            symbol_hits.update(lookup_code_symbols(owner, opportunity_id, selected_repo, companions))
        indexed_passages = list({
            item["id"]: item for item in [*symbol_hits.values(), *hybrid, *discovered]
        }.values())[:12]
    if on_activity:
        on_activity("memory-search", "Checking notes and practice feedback")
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

    return ChatContext(
        passages, coverage, symbol_sources={symbol: item["id"] for symbol, item in symbol_hits.items()},
    )


ANSWER_INSTRUCTION = (
    "Answer the latest question using only the supplied passages as evidence. The conversation is context only. "
    "Put the answer field first. Start with a direct answer. For code questions, explain the flow through concrete "
    "files and named symbols, including relevant edge cases. For questions about how components interact, connect "
    "evidence from different files when available. Use short paragraphs or lists and fenced code snippets if useful. "
    "Always write the citations field. Keep passage IDs exclusively in that field. Avoid repeating your answer in a closing summary. "
    "For a substantive answer, copy the exact id values of the passages "
    "that support it. Follow imports and calls across the supplied code. Cite the defining file for any "
    "requested symbol whose implementation you explain, including companion definitions supplied in symbol_sources. "
    "Do not accept assumptions in the question as facts. A proposed or researched feature must remain described "
    "as a proposal, in a distinct statement from implemented features, even if the question assumes it was used. "
    "Confirm current application login only from implementation evidence and distinguish it from outbound API "
    "credentials. Answer any supported part and state remaining gaps. Use an empty citations "
    "list only when none of the question can be answered from the passages. "
    "Separate observed repository behavior from personal ownership. Use candidate-authored notes and resume evidence "
    "for skills and achievements. Identify mock feedback as observations, with dates when available. Technical "
    "references and course materials explain concepts. They are never evidence of personal skills, experience, or achievements. "
    "Suggest up to three grounded memory notes only if the candidate asks what to remember. "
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
    passages = []
    for item in context.passages:
        path = item.get("source", {}).get("path")
        if item.get("collection") == COURSE_COLLECTION:
            item = {**item, "evidence_kind": "course material"}
        elif path:
            suffix = PurePosixPath(path).suffix.lower()
            kind = "source code" if suffix in IMPLEMENTATION_EXTENSIONS else "documentation or configuration"
            item = {**item, "evidence_kind": kind}
        passages.append(item)
    payload = {"question": question, "conversation": history, "passages": passages}
    if context.symbol_sources:
        payload["symbol_sources"] = context.symbol_sources
    if context.coverage.get("is_portfolio_question"):
        payload["repository_coverage"] = context.coverage
    return payload


@traceable(name="evidence_chat")
def answer_from_evidence(owner, opportunity_id, question, history, *, repository=None, course_only=False):
    context = prepare_evidence(owner, opportunity_id, question, history, repository, course_only=course_only)
    if context.immediate is not None:
        return context.immediate
    result = OpenRouter(owner).structured(
        "evidence-chat", ANSWER_INSTRUCTION,
        model_context(question, history, context),
        EvidenceChatAnswer, max_tokens=2000,
    )
    return finalize_answer(result, context.passages)


@traceable(name="evidence_chat.stream")
async def stream_evidence_answer(owner, opportunity_id, question, history, *, repository=None, course_only=False):
    yield {"type": "status", "message": "Searching your evidence"}
    loop = asyncio.get_running_loop()
    activities = asyncio.Queue()
    stopped = Event()

    def emit(operation, message):
        if not stopped.is_set():
            loop.call_soon_threadsafe(
                activities.put_nowait, {"type": "activity", "operation": operation, "message": message},
            )

    def load_context():
        try:
            return prepare_evidence(
                owner, opportunity_id, question, history, repository,
                course_only=course_only, on_activity=emit,
            )
        finally:
            if not stopped.is_set():
                loop.call_soon_threadsafe(activities.put_nowait, None)

    retrieval = asyncio.create_task(run_in_threadpool(load_context))
    try:
        while (event := await activities.get()) is not None:
            yield event
        context = await retrieval
    finally:
        stopped.set()
        if not retrieval.done():
            retrieval.cancel()
        await asyncio.gather(retrieval, return_exceptions=True)

    labels = passage_labels(context.passages)
    count = len(context.passages)
    yield {
        "type": "activity", "operation": "retrieval-complete",
        "message": f"Selected {count} passage{'s' if count != 1 else ''}" if count else "No matching passages",
        "sources": [{"id": key, "label": label} for key, label in labels.items()],
    }
    if context.immediate is not None:
        yield chat_result_event(context.immediate, context)
        return
    yield {"type": "status", "phase": "draft", "message": "Writing an answer"}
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
    yield {"type": "status", "phase": "validate", "message": "Checking citation references"}
    try:
        result = finalize_answer(EvidenceChatAnswer.model_validate_json(raw), context.passages)
    except ValueError as exc:
        raise ProviderError("The reply could not be verified against your sources. Try again.", True) from exc
    yield chat_result_event(result, context)


def passage_labels(passages):
    labels = {}
    for passage in passages:
        source = passage.get("source") or {}
        path = source.get("path") or source.get("name")
        if path and source.get("repository"):
            path = f"{source['repository']}/{path}"
        if path:
            labels[passage["id"]] = (
                f"{path} · Page {source['page']}" if source.get("page")
                else f"{path}:{source['line']}" if source.get("line") else path
            )
    return labels


def chat_result_event(result, context):
    cited = set(result.citations)
    labels = {key: label for key, label in passage_labels(context.passages).items() if key in cited}
    response = {**result.model_dump(), "source_labels": labels}
    if context.coverage.get("is_portfolio_question"):
        response["coverage"] = context.coverage
    return {"type": "result", "result": response}
