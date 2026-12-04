"""Specialists share typed contracts, not unconstrained conversation histories."""

from langsmith import traceable
from .config import settings
from .providers import OpenRouter
from .schemas import Brief, Research, Preparation, Question, Evaluation
from .retrieval import validate_citations
from .evaluation import demo_answer_reviews, grounded_evaluation, is_non_answer

RUBRICS = {
    "project": ["Architecture and tradeoffs", "Ownership and evidence", "Failure handling", "Clarity"],
    "behavioral": ["Situation and responsibility", "Specific actions", "Outcome evidence", "Reflection"],
    "system-design": ["Requirements and constraints", "System decomposition", "Tradeoffs", "Reliability"],
    "software-fundamentals": ["Technical correctness", "Mechanistic explanation", "Edge cases", "Clarity"],
    "ai-systems": [
        "Retrieval and grounding",
        "Evaluation methodology",
        "Agent reliability",
        "Cost and latency",
    ],
    "algorithm-reasoning": ["Problem decomposition", "Correctness argument", "Complexity", "Edge cases"],
}
QUESTIONS = {
    "project": [
        "Walk me through one project you built. What did you personally own, and what tradeoff shaped the architecture?",
        "What happens when a dependency fails halfway through processing?",
        "How did you measure whether the project worked?",
    ],
    "ai-systems": [
        "Describe how you would separate retrieval quality from answer quality when evaluating a RAG system.",
        "How would you make an agent's external tool calls safe to resume after a crash?",
        "How would you reduce latency without hiding a quality regression?",
    ],
    "system-design": [
        "Design an interview preparation service. Clarify expected scale and reliability before choosing components.",
        "How would you coordinate concurrent writes and retries?",
        "How would you measure and improve the bottleneck?",
    ],
    "behavioral": [
        "Tell me about a time you disagreed with a technical decision. What did you do?",
        "Describe a failure you owned and what changed afterward.",
        "How did you explain a difficult tradeoff to a stakeholder?",
    ],
    "software-fundamentals": [
        "Explain how a database transaction protects a multi-step update. What can still go wrong?",
        "When would you choose a queue instead of a synchronous request?",
        "Explain how you would debug increasing API tail latency.",
    ],
    "algorithm-reasoning": [
        "Explain an algorithm to merge overlapping time intervals. State assumptions and complexity.",
        "How would you test empty input, equal endpoints, and nested intervals?",
        "How does your approach change when intervals arrive as a stream?",
    ],
}


class Specialists:
    def __init__(self, owner, run_id):
        self.router = OpenRouter(owner, run_id)

    def call(self, name, instruction, context, schema):
        result = self.router.structured(name, instruction, context, schema).model_dump()
        return validate_citations(result, context.get("evidence", []))

    @traceable(name="agent.interview_analyst")
    def analyze(self, context):
        if settings().demo:
            return Brief(
                summary=f"Prepare for {context['opportunity']['role']} at {context['opportunity']['company']}. "
                "Connect technical decisions to your own implementation and measured outcomes.",
                competencies=RUBRICS[context["track"]],
                uncertainties=["Confirm the actual round format with the recruiter."],
                citations=[e["id"] for e in context["evidence"][:2]],
            ).model_dump()
        return self.call(
            "interview-analyst",
            "Identify required competencies and uncertainties. Separate explicit recruiter facts from preparation suggestions.",
            context,
            Brief,
        )

    @traceable(name="agent.evidence_researcher")
    def research(self, context):
        if settings().demo:
            candidate = [e for e in context["evidence"] if e.get("collection") == "candidate"]
            return Research(
                findings=[e["content"][:240] for e in candidate[:3]],
                missing_evidence=[]
                if candidate
                else ["Upload a resume or project document to personalize preparation."],
                citations=[e["id"] for e in candidate[:3]],
            ).model_dump()
        return self.call(
            "evidence-researcher",
            "Investigate candidate experience matching the brief. Return missing evidence explicitly. Technical references are not candidate achievements.",
            context,
            Research,
        )

    @traceable(name="agent.preparation_planner")
    def plan(self, context):
        if settings().demo:
            return Preparation(
                tasks=[
                    {
                        "title": title,
                        "minutes": minutes,
                        "skill": skill,
                        "rationale": reason,
                        "citations": [e["id"] for e in context["evidence"][:1]],
                    }
                    for title, minutes, skill, reason in [
                        (
                            "Build a project tradeoff story",
                            30,
                            "Project depth",
                            "Explain your ownership, rejected alternatives, and measured result.",
                        ),
                        (
                            "Practice failure and recovery scenarios",
                            45,
                            "Reliability",
                            "Discuss retries, duplicate prevention, and persistent state.",
                        ),
                        (
                            "Run an adaptive mock interview",
                            30,
                            "Communication",
                            "Use follow-ups to expose gaps before the real round.",
                        ),
                    ]
                ]
            ).model_dump()
        return self.call(
            "preparation-planner",
            "Build at most 5 actionable preparation tasks based on evidence, brief, and any mock feedback. Estimates are suggestions, not calendar reservations.",
            {
                key: context[key]
                for key in ("track", "opportunity", "evidence", "brief", "research", "clarification", "feedback")
                if key in context
            } | ({"evaluation": {
                key: context["evaluation"][key]
                for key in ("summary", "strengths", "improvements", "citations")
            }} if context.get("evaluation") else {}),
            Preparation,
        )

    @traceable(name="agent.mock_interviewer")
    def question(self, context):
        answers = context.get("answers", [])
        if settings().demo:
            n = len(answers)
            if n in (1, 3):
                excerpt = answers[-1]["answer"][:160].replace("\n", " ")
                return Question(
                    question=f"You mentioned “{excerpt}”. What specific evidence would demonstrate that, and what failure case would challenge your approach?",
                    competency=RUBRICS[context["track"]][n % 4],
                    is_followup=True,
                ).model_dump()
            questions = QUESTIONS[context["track"]]
            return Question(
                question=questions[min(n // 2, len(questions) - 1)]
                if n < 5
                else "What concrete test or measurement would make you revise your approach, and why?",
                competency=RUBRICS[context["track"]][(n // 2) % 4],
                citations=[e["id"] for e in context["evidence"][:1]],
            ).model_dump()
        # Keep the complete transcript in the checkpoint. Only the interviewer prompt is bounded.
        interviewer_context = {
            "track": context["track"],
            "rubric": context["rubric"],
            "opportunity": {
                key: str(context["opportunity"].get(key, ""))[:1800]
                for key in ("role", "company", "job_description")
            },
            "feedback": [
                item for report in context.get("feedback", [])[-3:]
                for item in report.get("improvements", [])[:3] if isinstance(item, str)
            ][:9],
            "evidence": [
                {**evidence, "content": evidence["content"][:1800]}
                for evidence in context["evidence"][:4]
            ],
            "answers": [
                {
                    "question": response["question"]["question"],
                    "answer": response["answer"][:(2400 if index == len(answers) - 1 else 500)],
                    "code": response.get("code", "")[:2000] if index == len(answers) - 1 else "",
                }
                for index, response in enumerate(answers)
            ],
        }
        result = self.call(
            "mock-interviewer",
            "Ask exactly one question. Adapt to the last answer and previous weaknesses. Follow up on vague claims; don't reveal ideal answers or scores. At most one follow-up per core question and two follow-ups total. Cover the frozen rubric; do not claim company-specific questions are confirmed.",
            interviewer_context,
            Question,
        )
        followups = sum(bool(a["question"].get("is_followup")) for a in answers)
        if result["is_followup"] and (
            not answers or answers[-1]["question"].get("is_followup") or followups >= 2
        ):
            # Keep the session bounded even if the model ignores the interview protocol.
            return Question(
                question=QUESTIONS[context["track"]][min(len(answers) // 2, 2)],
                competency=RUBRICS[context["track"]][min(len(answers) // 2, 3)],
            ).model_dump()
        return result

    @traceable(name="agent.interview_evaluator")
    def evaluate(self, context):
        if settings().demo:
            excerpt = context["answers"][0]["answer"][:160] if context.get("answers") else "No answer"
            return Evaluation(
                summary="Demo feedback illustrates the report format. These fixture scores do not assess your performance.",
                dimensions=[
                    {
                        "name": name,
                        "score": 1 if is_non_answer(excerpt) else 3,
                        "evidence": excerpt,
                        "evidence_turn": 1,
                        "improvement": "Add a concrete implementation decision and a testable outcome.",
                    }
                    for name in RUBRICS[context["track"]]
                ],
                strengths=["You completed a focused practice session."],
                improvements=["Practice explaining a tradeoff with evidence and a counterexample."],
                citations=[e["id"] for e in context["evidence"][:2]],
                answer_reviews=demo_answer_reviews(context),
            ).model_dump()
        return grounded_evaluation(self.router, context)
