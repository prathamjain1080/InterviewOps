"""Resolve model-selected evidence IDs to original answer text, never generated quotes."""

import re
from typing import Literal

from pydantic import BaseModel, Field, create_model

from .providers import ProviderError
from .retrieval import validate_citations
from .schemas import AnswerReview, Evaluation

SCORING_GUIDE = {
    "1": "No answer, explicitly does not know, irrelevant/gibberish, or fundamentally incorrect.",
    "2": "Names a relevant concept but misses the main mechanism or contains major gaps.",
    "3": "Explains the correct core approach with meaningful details; important gaps remain.",
    "4": "Correct and complete for the question, with a sound explanation and relevant edge cases.",
    "5": "Complete and precise, with justified tradeoffs, alternatives, and a way to validate the solution.",
}


def is_non_answer(text):
    normalized = re.sub(r"[^\w\s]", "", text.casefold()).strip()
    return (
        not normalized
        or normalized
        in {"i dont know", "i do not know", "dont know", "do not know", "idk", "no idea", "skip", "pass"}
        or bool(re.fullmatch(r"(.)\1+", normalized))
    )


def demo_answer_reviews(context):
    reviews = []
    for turn, answer in enumerate(context.get("answers", []), start=1):
        question = answer["question"]["question"]
        lowered = question.casefold()
        if "interval" in lowered:
            expected = "Clarify whether touching endpoints count as overlapping. Sort intervals by start, then scan once. If the next start is at most the last merged end, extend that end; otherwise append a new interval. Sorting takes O(n log n), the scan O(n), and the output can take O(n) space. Test empty input, nested intervals, equal endpoints, and already sorted input. For a stream, distinguish ordered arrivals from arbitrary arrivals: arbitrary insertions may require an ordered index rather than repeatedly sorting the full history."
        elif "retrieval" in lowered or "rag" in lowered:
            expected = "I would measure retrieval and generation separately. Build a representative set of questions with labeled relevant passages, then measure Recall@k and ranking quality for the retriever. Evaluate generated answers for correctness and support in the retrieved evidence, using a human-reviewed subset to calibrate automated judgments. Compare chunking, hybrid retrieval, and reranking on the same held-out questions. Track latency and cost alongside quality, and investigate failures by category rather than relying on one average score."
        elif any(word in lowered for word in ("crash", "failure", "fails", "resume", "duplicate")):
            expected = "Persist the workflow state and pending input so execution can resume after a crash. Treat external side effects separately: use a stable operation ID or idempotency key and record the operation's status. If the external service succeeded but its response was lost, reconcile that outcome before retrying. Checkpointing alone does not guarantee exactly-once tool effects. Retry transient failures with bounded backoff, surface permanent failures, and test crashes before and after the external call as well as during checkpoint writes."
        elif "transaction" in lowered:
            expected = "A transaction groups related writes so they commit together or roll back together. For example, updating inventory and recording an order should not leave a half-written result. Isolation determines how concurrent transactions interact; a transaction alone does not eliminate every read-modify-write race. Depending on the invariant, use a conditional update, unique constraint, row lock, or stricter isolation, then handle conflicts and retries. Test concurrent requests and failures between writes. External API calls still need their own idempotency or reconciliation strategy."
        elif "latency" in lowered:
            expected = "Start with traces and separate queue time, database time, model latency, and network calls. Measure percentiles rather than only averages. Form a hypothesis, change one bottleneck, and compare the same workload before and after. Caching, batching, and fewer model calls may help, but check freshness, authorization, and answer quality. For AI systems keep a held-out evaluation set so faster responses do not hide a quality regression. Record error rates and resource saturation as well as latency."
        elif context.get("track") in ("project", "behavioral"):
            expected = "Use a concrete experience: 'The situation was [actual problem]. I personally owned [specific responsibility]. We considered [alternative] and chose [approach] because [constraint and tradeoff]. I implemented [your actions] and tested [failure or edge case]. The result was [observed outcome], measured using [actual method]. I learned [lesson] and would now change [specific decision].' Replace placeholders with your own facts. If you did not measure an outcome, say so and explain how you would measure it; do not invent metrics."
        else:
            expected = "Begin by answering the question directly and stating the relevant assumptions. Explain how the mechanism works with a concrete example, then identify an alternative and why you would choose between them. Describe at least one edge case or failure mode and a test that would reveal it. For a system-design question, clarify scale, consistency, and latency requirements before choosing components. For a follow-up, address the exact claim being challenged and provide a measurable result or a falsifiable test."
        missing = is_non_answer(answer["answer"]) and not answer.get("code", "").strip()
        reviews.append(
            AnswerReview(
                turn=turn,
                question=question,
                answer=answer["answer"],
                code=answer.get("code", ""),
                verdict="not_answered" if missing else "partial",
                score=1 if missing else 3,
                explanation="Demo fixture: this illustrates an answer review and does not assess your technical performance.",
                missing_points=[
                    "Explain the mechanism, not only its name.",
                    "Include an edge case and a concrete validation step.",
                ],
                expected_answer=expected,
            )
        )
    return reviews


class EvidenceRating(BaseModel):
    dimension_id: str = Field(description="An ID from evaluation_dimensions; use each exactly once")
    score: int = Field(ge=1, le=5)
    evidence_id: str = Field(description="An ID from answer_evidence, supporting this rating")
    improvement: str


class AnswerReviewDraft(BaseModel):
    turn: int = Field(ge=1, description="An original interview turn; cover every turn exactly once")
    verdict: Literal["not_answered", "incorrect", "partial", "strong"]
    score: int = Field(ge=1, le=5)
    explanation: str = Field(min_length=10, max_length=1500)
    what_went_well: list[str] = Field(default_factory=list, max_length=4)
    missing_points: list[str] = Field(default_factory=list, max_length=6)
    expected_answer: str = Field(min_length=40, max_length=6000)
    sample_code: str = Field(default="", max_length=4000)
    citations: list[str] = []


class EvaluationDraft(BaseModel):
    summary: str
    dimensions: list[EvidenceRating]
    strengths: list[str]
    improvements: list[str]
    citations: list[str] = []
    answer_reviews: list[AnswerReviewDraft]


def evaluation_contract(dimensions, passages, answer_count, sources):
    # Enumerate actual IDs in the model's schema, rather than describing arbitrary strings.
    rating = create_model(
        "InterviewRating",
        __base__=EvidenceRating,
        dimension_id=(Literal[tuple(d["id"] for d in dimensions)], ...),
        evidence_id=(Literal[tuple(p["id"] for p in passages)], ...),
    )
    citation_type = Literal[tuple(s["id"] for s in sources)] if sources else str
    citation_field = Field(default_factory=list, max_length=None if sources else 0)
    review = create_model(
        "InterviewAnswerReview",
        __base__=AnswerReviewDraft,
        turn=(Literal[tuple(range(1, answer_count + 1))], ...),
        citations=(list[citation_type], citation_field),
    )
    return create_model(
        "InterviewEvaluation",
        __base__=EvaluationDraft,
        dimensions=(list[rating], Field(min_length=len(dimensions), max_length=len(dimensions))),
        answer_reviews=(list[review], Field(min_length=answer_count, max_length=answer_count)),
        citations=(list[citation_type], citation_field),
    )


def answer_evidence(answers):
    passages = []
    for turn, answer in enumerate(answers, start=1):
        for kind in ("answer", "code"):
            text = answer.get(kind, "")
            start, part = 0, 1
            while start < len(text):
                end = min(start + 600, len(text))
                if end < len(text):
                    boundary = max(text.rfind(" ", start, end), text.rfind("\n", start, end))
                    if boundary > start:
                        end = boundary
                excerpt = text[start:end].strip()
                if excerpt:
                    passages.append(
                        {"id": f"turn-{turn}-{kind}-{part}", "turn": turn, "kind": kind, "excerpt": excerpt}
                    )
                    part += 1
                start = end
    return passages


def grounded_evaluation(router, context):
    passages = answer_evidence(context["answers"])
    if not passages:
        raise ProviderError("The saved interview has no nonempty answers or code to evaluate")
    dimensions = [
        {"id": f"dimension-{index}", "name": name}
        for index, name in enumerate(context["rubric"]["dimensions"], start=1)
    ]
    grading_context = {
        key: context[key]
        for key in ("track", "rubric", "opportunity", "answers", "evidence")
        if key in context
    }
    grading_context["evidence"] = [
        {**item, "content": item["content"][:1200]} for item in context["evidence"]
    ]
    draft = router.structured(
        "interview-evaluator",
        "Assess the transcript against evaluation_dimensions. Return each dimension_id exactly once. "
        "For each rating choose an evidence_id from answer_evidence that supports your assessment. "
        "The server inserts that passage verbatim; do not write or paraphrase evidence quotes. "
        "Use technical references to check correctness, candidate evidence only for experience claims. "
        "Document citation IDs must come only from evidence, not answer_evidence. "
        "Grade the actual questions and current track; do not copy assessments from previous feedback. "
        "Follow scoring_guide conservatively. 'jj' and 'I do not know' are 1/5, not partial understanding. "
        "'By using checkpointing' alone is at most 2/5 for crash-safe agent execution: it omits tool-side effects. "
        "For EVERY turn give a specific explanation, missing key points, and a technically sound expected_answer "
        "of about 70-140 words in plain-text paragraphs that directly answers that question. Put code only in sample_code without Markdown fences. Include reasoning, important tradeoffs, "
        "and edge cases when relevant. For coding questions optionally supply sample_code and explain complexity. "
        "For behavioral/project questions provide an example stronger answer structure; use placeholders for "
        "unknown personal facts or metrics. Never invent the candidate's experience or claim an official company answer. "
        "Use supplied technical references when available and cite only supporting sources. Say what remains "
        "uncertain when evidence is insufficient. Never credit a candidate for the expected answer you generate. "
        "Provide coaching, never a hiring probability; avoid inferring personality from speech.",
        {
            **grading_context,
            "evaluation_dimensions": dimensions,
            "answer_evidence": passages,
            "scoring_guide": SCORING_GUIDE,
        },
        evaluation_contract(dimensions, passages, len(context["answers"]), context["evidence"]),
        judge=True,
        max_tokens=6500,
    )
    ratings = draft.dimensions
    if sorted(r.dimension_id for r in ratings) != sorted(d["id"] for d in dimensions):
        raise ProviderError(
            "Evaluator must assess each frozen rubric dimension exactly once; no report was saved", True
        )
    lookup = {p["id"]: p for p in passages}
    if any(r.evidence_id not in lookup for r in ratings):
        raise ProviderError(
            "Evaluator selected evidence outside the saved interview; no report was saved", True
        )
    try:
        validate_citations(draft.model_dump(), context["evidence"])
    except ValueError as exc:
        raise ProviderError(
            "Evaluator cited a source outside the authorized retrieval set; no report was saved", True
        ) from exc
    by_dimension = {r.dimension_id: r for r in ratings}
    resolved = []
    for dimension in dimensions:
        rating = by_dimension[dimension["id"]]
        passage = lookup[rating.evidence_id]
        unattempted = is_non_answer(passage["excerpt"]) and passage["kind"] == "answer"
        resolved.append(
            {
                "name": dimension["name"],
                "score": 1 if unattempted else rating.score,
                "evidence": passage["excerpt"],
                "evidence_turn": passage["turn"],
                "improvement": ("The cited response does not demonstrate this skill. " if unattempted else "")
                + rating.improvement,
            }
        )
    if sorted(r.turn for r in draft.answer_reviews) != list(range(1, len(context["answers"]) + 1)):
        raise ProviderError(
            "Evaluator must review every saved answer exactly once; no report was saved", True
        )
    reviews = []
    for review in sorted(draft.answer_reviews, key=lambda r: r.turn):
        answer = context["answers"][review.turn - 1]
        values = review.model_dump()
        if is_non_answer(answer["answer"]) and not answer.get("code", "").strip():
            values.update(
                score=1,
                verdict="not_answered",
                what_went_well=[],
                explanation="This response did not answer the question or demonstrate the relevant skill.",
            )
        elif review.verdict in ("not_answered", "incorrect"):
            values["score"] = 1
        elif review.verdict == "partial":
            values["score"] = min(review.score, 3)
        elif review.score < 4:
            values["verdict"] = "partial"
        reviews.append(
            AnswerReview(
                **values,
                question=answer["question"]["question"],
                answer=answer["answer"],
                code=answer.get("code", ""),
            )
        )
    output = draft.model_dump(exclude={"dimensions", "answer_reviews"})
    if all(r.verdict == "not_answered" for r in reviews):
        output.update(
            summary="The responses do not yet demonstrate the interview skills. Use the question-by-question examples to prepare and try again.",
            strengths=[],
        )
    return Evaluation(
        **output,
        dimensions=resolved,
        answer_reviews=reviews,
    ).model_dump()
