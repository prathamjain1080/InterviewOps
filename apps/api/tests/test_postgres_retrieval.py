import pytest
from sqlalchemy import select
from interviewops.db import engine, transaction, Chunk
from interviewops.config import settings
from interviewops.providers import OpenRouter
from interviewops.retrieval import retrieve, Ranking


@pytest.mark.skipif(
    engine.dialect.name != "postgresql", reason="Requires PostgreSQL full-text search and pgvector"
)
def test_live_hybrid_sql_path_with_controlled_embeddings(client, opportunity, monkeypatch):
    owner = client.get("/auth/me").json()["id"]
    vector = [1.0] + [0.0] * 1535
    with transaction() as db:
        chunk = db.scalar(select(Chunk).where(Chunk.owner_id == owner, Chunk.content.contains("Atomicity")))
        chunk.embedding = vector
        expected_id = chunk.id
    monkeypatch.setattr(settings(), "app_mode", "live")
    monkeypatch.setattr(OpenRouter, "embeddings", lambda self, texts: [vector for _ in texts])
    seen = []

    def rerank(self, agent, instruction, context, schema, **kwargs):
        seen.extend(context["passages"])
        return Ranking(ids=[p["id"] for p in context["passages"]])

    monkeypatch.setattr(OpenRouter, "structured", rerank)
    evidence = retrieve(owner, opportunity["id"], "transaction isolation atomicity")
    assert any(p["id"] == expected_id for p in evidence)
    assert any(p["id"] == expected_id for p in seen)
    assert all(p["source"]["name"] for p in evidence)
