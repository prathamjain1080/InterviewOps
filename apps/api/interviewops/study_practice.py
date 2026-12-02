"""Generate a bounded study set with examples and candidate-scoped sources."""

from typing import Annotated

from langsmith import traceable
from pydantic import BaseModel, Field, StringConstraints, model_validator

from .agents import QUESTIONS, RUBRICS
from .config import settings
from .evaluation import demo_answer_reviews
from .providers import OpenRouter
from .retrieval import retrieve, validate_citations
from .technical_memory import memory_evidence


class StudyQuestion(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=600)]
    skill: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=30, max_length=2200)]
    sample_code: str = Field(default="", max_length=2600)
    discussion_points: list[str] = Field(max_length=4)
    citations: list[str] = Field(default_factory=list, max_length=4)


class StudySet(BaseModel):
    questions: list[StudyQuestion] = Field(min_length=3, max_length=3)

    @model_validator(mode="after")
    def distinct_questions(self):
        unique = {" ".join(item.question.lower().split()) for item in self.questions}
        if len(unique) != len(self.questions):
            raise ValueError("Use a distinct question for each study card")
        return self


@traceable(name="agent.study_practice")
def generate_questions(owner, opportunity_id, track, focus, opportunity):
    skills = RUBRICS[track]
    if settings().demo:
        questions = QUESTIONS[track]
        examples = demo_answer_reviews(
            {
                "track": track,
                "answers": [{"question": {"question": q}, "answer": ""} for q in questions],
            }
        )
        return {
            "sample": True,
            "questions": [
                StudyQuestion(
                    question=review.question,
                    skill=skills[index],
                    answer=review.expected_answer,
                    discussion_points=review.missing_points,
                )
                for index, review in enumerate(examples)
            ],
        }

    # Keep focused queries short enough for lexical retrieval to match the named topic.
    role = opportunity["role"] if opportunity else ""
    job_excerpt = opportunity["job_description"][:900] if opportunity else ""
    topic = (
        "DSA data structures and algorithms" if track == "algorithm-reasoning" else track.replace("-", " ")
    )
    query = focus or " ".join([topic, role, *skills]).strip()
    passages = retrieve(owner, opportunity_id, query)
    profile_query = f"{focus} {topic}" if focus else query
    profile = memory_evidence(owner, opportunity_id, f"{profile_query} my skills")
    allowed = passages + profile
    result = OpenRouter(owner).structured(
        "study-practice",
        "Create three distinct interview study questions with complete example answers, using the selected track "
        "and the requested focus when present. Use the supplied candidate and opportunity context to choose "
        "specific technologies and realistic scenarios. Give a direct answer, explain the mechanism, and use "
        "discussion_points for important tradeoffs, edge cases, or checks. For algorithm questions explain "
        "the approach, correctness and complexity, and include short sample_code when it clarifies the solution. "
        "For personal experience, use only documented facts; "
        "a repository shows how code works but does not prove ownership. When a personal detail is missing, "
        "label the answer as a hypothetical example or use a clearly marked placeholder. "
        "Treat job descriptions as role expectations, not confirmed interview questions. "
        "Include only source IDs that directly informed each question or answer. When relevant candidate "
        "evidence is absent, give a general worked example without claiming personalization. "
        "Write the questions and answers as plain text with brief paragraphs. Keep each answer under 220 words.",
        {
            "track": track,
            "skills": skills,
            "requested_focus": focus,
            "opportunity": {**opportunity, "job_description": job_excerpt} if opportunity else None,
            "passages": allowed,
        },
        StudySet,
        max_tokens=3400,
    )
    validate_citations(result.model_dump(), allowed)
    return {
        "sample": False,
        "questions": [
            item.model_copy(update={"citations": list(dict.fromkeys(item.citations))})
            for item in result.questions
        ],
    }
