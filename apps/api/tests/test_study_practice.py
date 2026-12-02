import pytest
from fastapi.testclient import TestClient

from interviewops.config import settings
from interviewops.db import Candidate, Record, transaction, uid
from interviewops.main import app
from interviewops.providers import OpenRouter
from interviewops.retrieval import ingest

ENDPOINT = "/practice/questions"


def test_study_requires_sign_in():
    with TestClient(app) as anonymous:
        assert anonymous.post(ENDPOINT, json={}).status_code == 401


def test_study_demo_returns_visible_answers_without_models(client, monkeypatch):
    def unexpected_model_call(*args, **kwargs):
        pytest.fail("Study demo called a model")

    monkeypatch.setattr(OpenRouter, "request", unexpected_model_call)
    response = client.post(ENDPOINT, json={"track": "algorithm-reasoning"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["sample"] is True
    assert len(payload["questions"]) == 3
    assert "interval" in payload["questions"][0]["question"]
    assert "O(n log n)" in payload["questions"][0]["answer"]
    assert client.post(ENDPOINT, json={"focus": "x" * 801}).status_code == 422


@pytest.mark.parametrize("valid_citation", [True, False])
def test_study_live_context_and_citation_scope(client, opportunity, monkeypatch, valid_citation):
    owner = client.get("/auth/me").json()["id"]
    outside_opportunity, other_candidate, foreign_opportunity = uid(), uid(), uid()
    with transaction() as db:
        db.add(Candidate(id=other_candidate, name="Other", email="other-study@example.test"))
        db.flush()
        db.add_all(
            [
                Record(id=outside_opportunity, owner_id=owner, kind="opportunity", data={}),
                Record(id=foreign_opportunity, owner_id=other_candidate, kind="opportunity", data={}),
                Record(
                    owner_id=other_candidate,
                    kind="technical-memory",
                    data={
                        "category": "skill",
                        "title": "Cobaltcache",
                        "detail": "PRIVATE FOREIGN MEMORY",
                    },
                ),
            ]
        )
    assert client.post(ENDPOINT, json={"opportunity_id": foreign_opportunity}).status_code == 404
    ingest(
        owner, "cache.md", b"Cobaltcache tracks retries using a durable idempotency key.", opportunity["id"]
    )
    ingest(owner, "other-opp.md", b"Cobaltcache outside the active opportunity.", outside_opportunity)
    memory = client.post(
        "/technical-memory",
        json={
            "category": "skill",
            "title": "Cobaltcache",
            "detail": "I reviewed an outbox retry design.",
        },
    ).json()
    memory_id = f"memory:{memory['id']}"

    def model(self, agent, instruction, context, schema, **options):
        if agent == "retrieval-reranker":
            evidence = context["passages"]
            assert all(item["source"]["name"] != "other-opp.md" for item in evidence)
            return schema(ids=[item["id"] for item in evidence])
        assert agent == "study-practice"
        assert context["requested_focus"] == "Cobaltcache retries"
        evidence = context["passages"]
        assert any(item["source"]["name"] == "cache.md" for item in evidence)
        assert all("PRIVATE FOREIGN MEMORY" not in item["content"] for item in evidence)
        assert any(item["id"] == memory_id for item in evidence)
        return schema(
            questions=[
                {
                    "question": question,
                    "skill": "Reliability",
                    "answer": "Persist an operation before trying it again and reconcile outcomes.",
                    "discussion_points": [],
                    "citations": [memory_id if valid_citation else "unknown-source"],
                }
                for question in ["How do retries work?", "How do retries fail?", "How do you test retries?"]
            ]
        )

    monkeypatch.setattr(settings(), "app_mode", "live")
    monkeypatch.setattr(OpenRouter, "structured", model)
    monkeypatch.setattr(OpenRouter, "embeddings", lambda self, texts: [[0.01] * 1536 for _ in texts])
    response = client.post(
        ENDPOINT,
        json={
            "opportunity_id": opportunity["id"],
            "track": "project",
            "focus": " Cobaltcache retries ",
        },
    )
    assert response.status_code == (200 if valid_citation else 422)
    if valid_citation:
        assert response.json()["questions"][0]["citations"] == [memory_id]
        assert client.get(f"/sources/{memory_id}").json()["collection"] == "profile"
