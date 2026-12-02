import json
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select
from test_workflows import drain

from interviewops.agents import RUBRICS, Specialists
from interviewops.config import settings
from interviewops.db import Job, now, transaction
from interviewops.providers import OpenRouter, ProviderError
from interviewops.worker import tick


def draft_for(context):
    return {
        "summary": "Practice explaining failure recovery.",
        "dimensions": [
            {
                "dimension_id": dimension["id"],
                "score": 3,
                "evidence_id": context["answer_evidence"][0]["id"],
                "improvement": "Explain the recovery test and measured outcome.",
            }
            for dimension in context["evaluation_dimensions"]
        ],
        "strengths": ["Discussed implementation decisions."],
        "improvements": ["Add a measurable outcome."],
        "citations": [],
        "answer_reviews": [
            {
                "turn": turn,
                "verdict": "partial",
                "score": 3,
                "explanation": "The answer identifies a queue but does not explain its recovery protocol.",
                "missing_points": ["Explain idempotency and the worker lease."],
                "expected_answer": "Use a durable queue and stable operation identifiers. Record progress, reclaim expired worker leases, and reconcile uncertain external outcomes before retrying a side effect. Test duplicate delivery and a crash before and after the external request.",
                "citations": [],
            }
            for turn in range(1, len(context["answers"]) + 1)
        ],
    }


def response(content):
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": json.dumps(content)}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 10},
        },
    ), 1


@pytest.fixture
def evaluation_case(client, monkeypatch):
    specialist = Specialists(client.get("/auth/me").json()["id"], "evaluation-test")
    monkeypatch.setattr(settings(), "app_mode", "live")
    context = {
        "track": "project",
        "rubric": {"version": "1.0", "dimensions": RUBRICS["project"]},
        "answers": [
            {
                "question": {"question": "An interviewer statement that is not candidate evidence."},
                "answer": "I used a durable queue.\n\nI tested duplicate delivery and a worker crash.",
                "code": "def process(event):\n    return save_once(event.id)",
            }
        ],
        "evidence": [{"id": "authorized-source", "content": "A reference is not a candidate answer."}],
    }
    return specialist, context


@pytest.mark.parametrize("kind", ["answer", "code"])
def test_report_uses_original_text_and_frozen_names(evaluation_case, monkeypatch, kind):
    specialist, context = evaluation_case

    def request(path, **kwargs):
        supplied = json.loads(kwargs["payload"]["messages"][1]["content"])
        draft = draft_for(supplied)
        chosen = next(p for p in supplied["answer_evidence"] if p["kind"] == kind)
        for rating in draft["dimensions"]:
            rating["evidence_id"] = chosen["id"]
            # Even extra generated quote/name fields cannot replace the canonical data.
            rating["evidence"] = "An invented achievement that the candidate never claimed."
            rating["name"] = "A model-renamed rubric dimension"
        draft["dimensions"].reverse()
        return response(draft)

    monkeypatch.setattr(specialist.router, "request", request)
    result = specialist.evaluate(context)
    assert [d["name"] for d in result["dimensions"]] == RUBRICS["project"]
    assert all(d["evidence"] and d["evidence"] in context["answers"][0][kind] for d in result["dimensions"])
    assert all("invented achievement" not in d["evidence"] for d in result["dimensions"])


@pytest.mark.parametrize(
    "invalid", ["foreign-answer", "duplicate-dimension", "unknown-dimension", "foreign-source"]
)
def test_invalid_model_references_are_rejected_and_retryable(evaluation_case, monkeypatch, invalid):
    specialist, context = evaluation_case

    def request(path, **kwargs):
        supplied = json.loads(kwargs["payload"]["messages"][1]["content"])
        draft = draft_for(supplied)
        if invalid == "foreign-answer":
            draft["dimensions"][0]["evidence_id"] = "another-interview-answer"
        elif invalid == "duplicate-dimension":
            draft["dimensions"][0]["dimension_id"] = draft["dimensions"][1]["dimension_id"]
        elif invalid == "unknown-dimension":
            draft["dimensions"][0]["dimension_id"] = "invented-dimension"
        else:
            draft["citations"] = ["another-candidate-source"]
        return response(draft)

    monkeypatch.setattr(specialist.router, "request", request)
    with pytest.raises(ProviderError) as error:
        specialist.evaluate(context)
    assert error.value.retryable


def test_empty_saved_answers_do_not_purchase_an_evaluation(evaluation_case, monkeypatch):
    specialist, context = evaluation_case
    context["answers"] = [{"answer": " \n ", "code": ""}]

    def unexpected_request(*args, **kwargs):
        pytest.fail("An empty interview must not call the model")

    monkeypatch.setattr(specialist.router, "request", unexpected_request)
    with pytest.raises(ProviderError, match="no nonempty answers") as error:
        specialist.evaluate(context)
    assert not error.value.retryable


@pytest.mark.parametrize("answer", ["jj", "I don't know", "idk", "..."])
def test_non_answers_cannot_receive_high_scores_or_invented_strengths(evaluation_case, monkeypatch, answer):
    specialist, context = evaluation_case
    context["answers"][0].update(answer=answer, code="")

    def request(path, **kwargs):
        supplied = json.loads(kwargs["payload"]["messages"][1]["content"])
        draft = draft_for(supplied)
        for rating in draft["dimensions"]:
            rating["score"] = 5
        draft["answer_reviews"][0].update(
            score=5, verdict="strong", what_went_well=["An unsupported strength"]
        )
        return response(draft)

    monkeypatch.setattr(specialist.router, "request", request)
    result = specialist.evaluate(context)
    assert all(d["score"] == 1 for d in result["dimensions"])
    review = result["answer_reviews"][0]
    assert review["score"] == 1 and review["verdict"] == "not_answered"
    assert review["what_went_well"] == [] and result["strengths"] == []
    assert review["expected_answer"] and review["answer"] == answer


@pytest.mark.parametrize("bad_turns", [[1, 1], []])
def test_every_question_requires_its_own_review(evaluation_case, monkeypatch, bad_turns):
    specialist, context = evaluation_case
    context["answers"] *= 2

    def request(path, **kwargs):
        draft = draft_for(json.loads(kwargs["payload"]["messages"][1]["content"]))
        draft["answer_reviews"] = [{**draft["answer_reviews"][0], "turn": turn} for turn in bad_turns]
        return response(draft)

    monkeypatch.setattr(specialist.router, "request", request)
    with pytest.raises(ProviderError) as error:
        specialist.evaluate(context)
    assert error.value.retryable


def test_review_retains_original_question_and_caps_partial_scores(evaluation_case, monkeypatch):
    specialist, context = evaluation_case

    def request(path, **kwargs):
        draft = draft_for(json.loads(kwargs["payload"]["messages"][1]["content"]))
        draft["answer_reviews"][0].update(
            score=5, question="An invented question", answer="An invented answer"
        )
        return response(draft)

    monkeypatch.setattr(specialist.router, "request", request)
    result = specialist.evaluate(context)
    review = result["answer_reviews"][0]
    assert review["question"] == context["answers"][0]["question"]["question"]
    assert review["answer"] == context["answers"][0]["answer"]
    assert review["score"] == 3


def test_failed_final_evaluation_resumes_saved_answers_and_recovers_transient_error(
    client, opportunity, monkeypatch
):
    original_evaluate = Specialists.evaluate

    def old_failure(self, context):
        raise ValueError("Evaluator returned an excerpt not present in the candidate's answers")

    monkeypatch.setattr(Specialists, "evaluate", old_failure)
    run = client.post("/mocks", json={"opportunity_id": opportunity["id"]}).json()
    drain()
    answers = [
        f"Answer {index}: I tested idempotency and recovery using a durable job queue." for index in range(6)
    ]
    for value in answers:
        saved = client.get(f"/runs/{run['id']}").json()
        assert (
            client.post(
                f"/runs/{run['id']}/resume", json={"value": value, "expected_version": saved["version"]}
            ).status_code
            == 200
        )
        drain()
    failed = client.get(f"/runs/{run['id']}").json()
    assert failed["status"] == "failed"

    monkeypatch.setattr(Specialists, "evaluate", original_evaluate)
    monkeypatch.setattr(settings(), "app_mode", "live")
    calls = []

    def request(self, path, **kwargs):
        payload = kwargs["payload"]
        context = json.loads(payload["messages"][1]["content"])
        if "interview-evaluator" in payload["messages"][0]["content"]:
            calls.append("evaluate")
            assert [a["answer"] for a in context["answers"]] == answers
            draft = draft_for(context)
            if calls.count("evaluate") == 1:
                draft["dimensions"][0]["evidence_id"] = "invalid-reference"
            return response(draft)
        assert "preparation-planner" in payload["messages"][0]["content"]
        calls.append("plan")
        return response(
            {
                "tasks": [
                    {
                        "title": "Practice recovery",
                        "minutes": 30,
                        "skill": "Reliability",
                        "rationale": "Exercise a crash.",
                    }
                ]
            }
        )

    monkeypatch.setattr(OpenRouter, "request", request)
    assert (
        client.post(f"/runs/{run['id']}/retry", json={"expected_version": failed["version"]}).status_code
        == 200
    )
    assert tick()
    retrying = client.get(f"/runs/{run['id']}").json()
    assert retrying["status"] == "queued"
    assert "evaluation" not in retrying
    with transaction() as db:
        job = db.scalar(select(Job).where(Job.run_id == run["id"], Job.status == "queued"))
        job.available_at = now() - timedelta(seconds=1)
    drain()
    completed = client.get(f"/runs/{run['id']}").json()
    assert completed["status"] == "completed", completed
    assert completed["error"] is None
    assert [a["answer"] for a in completed["answers"]] == answers
    assert calls == ["evaluate", "evaluate", "plan"]
    assert all(d["evidence"] in "\n".join(answers) for d in completed["evaluation"]["dimensions"])
