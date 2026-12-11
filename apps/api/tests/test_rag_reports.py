from fastapi.testclient import TestClient

from interviewops.config import settings
from interviewops.db import Candidate, Record, transaction, uid
from interviewops.main import app
from interviewops.providers import OpenRouter


def test_evaluation_reports_are_private(client):
    owner = client.get("/auth/me").json()["id"]
    other = uid()
    with transaction() as db:
        db.add(Candidate(id=other, name="Other", email="different-eval@example.test"))
        db.flush()
        db.add_all([
            Record(owner_id=owner, kind="rag-evaluation", data={"title": "My evaluation"}),
            Record(owner_id=other, kind="rag-evaluation", data={"title": "Other evaluation"}),
        ])
    response = client.get("/evidence/evaluations")
    assert response.status_code == 200
    assert [report["title"] for report in response.json()] == ["My evaluation"]
    with TestClient(app) as anonymous:
        assert anonymous.get("/evidence/evaluations").status_code == 401


def test_model_override_only_affects_evidence_answer_generation(monkeypatch):
    config = settings()
    monkeypatch.setattr(config, "openrouter_chat_model", "default")
    monkeypatch.setattr(config, "openrouter_rag_model", "rag-answer")
    monkeypatch.setattr(config, "openrouter_judge_model", "judge")
    router = OpenRouter("test")
    assert router.structured_model("evidence-chat") == "rag-answer"
    assert router.structured_model("evidence-chat-query") == "default"
    assert router.structured_model("retrieval-reranker") == "default"
    assert router.structured_model("evidence-chat", judge=True) == "judge"
    monkeypatch.setattr(config, "openrouter_rag_model", "")
    assert router.structured_model("evidence-chat") == "default"
