import pytest
from fastapi.testclient import TestClient

from interviewops.config import settings
from interviewops.db import Candidate, Record, transaction, uid
from interviewops.main import app
from interviewops.retrieval import ingest


def test_chat_requires_sign_in():
    with TestClient(app) as anonymous:
        assert anonymous.post("/evidence/chat", json={"question": "Where is my evidence?"}).status_code == 401


def test_chat_scope_and_source_link(client, opportunity):
    owner = client.get("/auth/me").json()["id"]
    other_owner, other_opportunity = uid(), uid()
    with transaction() as db:
        db.add(Candidate(id=other_owner, name="Other", email="chat-other@example.test"))
        db.flush()
        db.add(Record(id=other_opportunity, owner_id=other_owner, kind="opportunity", data={}))
    ingest(owner, "project.md", b"Ambercache tracks eviction with durable identifiers.", opportunity["id"])
    ingest(other_owner, "private.md", b"Ambercache confidential notes")
    payload = {"question": "Ambercache"}
    shared = client.post("/evidence/chat", json=payload)
    assert shared.status_code == 200
    assert not shared.json()["citations"]
    assert (
        client.post("/evidence/chat", json={**payload, "opportunity_id": other_opportunity}).status_code
        == 404
    )

    scoped = client.post("/evidence/chat", json={**payload, "opportunity_id": opportunity["id"]})
    assert scoped.status_code == 200
    reply = scoped.json()
    assert "durable identifiers" in reply["answer"]
    source = client.get("/sources/" + reply["citations"][0])
    assert source.status_code == 200
    assert source.json()["source"]["name"] == "project.md"


@pytest.mark.parametrize("citation, status", [("indexed-passage", 200), ("invented", 422), (None, 200)])
def test_live_chat_rewrites_followups_and_requires_grounding(client, monkeypatch, citation, status):
    from interviewops import evidence_chat

    monkeypatch.setattr(settings(), "app_mode", "live")
    passages = [
        {"id": "indexed-passage", "content": "Eviction uses a durable outbox.", "collection": "candidate"}
    ]
    queries = []

    def retrieve(owner, opportunity_id, query):
        queries.append(query)
        return passages

    def structured(self, agent, instruction, context, schema, **options):
        if agent == "evidence-chat-query":
            assert context["conversation"][0]["question"] == "How does eviction work?"
            return schema(query="How does the eviction outbox recover after crashes?")
        assert context["passages"] == passages
        return schema(
            answer="The outbox stores pending eviction work.", citations=[citation] if citation else []
        )

    monkeypatch.setattr(evidence_chat, "retrieve", retrieve)
    monkeypatch.setattr(evidence_chat.OpenRouter, "structured", structured)
    response = client.post(
        "/evidence/chat",
        json={
            "question": "What happens after a crash?",
            "history": [{"question": "How does eviction work?", "answer": "It uses an outbox."}],
        },
    )
    assert response.status_code == status
    assert queries == ["How does the eviction outbox recover after crashes?"]
    if citation == "indexed-passage":
        assert response.json()["citations"] == [citation]
        assert response.json()["answer"] == "The outbox stores pending eviction work."
    else:
        assert "The outbox stores pending eviction work." not in response.text


@pytest.mark.parametrize("citation", ["source", "invented"])
def test_chat_stream_previews_then_validates_citations(client, monkeypatch, citation):
    import json

    from interviewops import evidence_chat

    def retrieve_test_context(*args, on_activity, **kwargs):
        on_activity("keyword-search", "Searching keywords and file names")
        on_activity("semantic-search", "Searching by meaning")
        return evidence_chat.ChatContext(
            [{
                "id": "source",
                "content": "Use a durable outbox.",
                "source": {"path": "Course/Module 1/Outbox.pdf", "page": 10},
            }],
            {},
        )

    monkeypatch.setattr(evidence_chat, "prepare_evidence", retrieve_test_context)

    async def chunks(*args, **kwargs):
        yield '{"answer":"Use a'
        yield ' durable outbox.","citations":["' + citation + '"]}'

    monkeypatch.setattr(evidence_chat.OpenRouter, "structured_stream", chunks)
    response = client.post("/evidence/chat/stream", json={"question": "How are retries stored?"})
    assert response.status_code == 200
    events = [json.loads(line) for line in response.iter_lines()]
    assert [event["operation"] for event in events if event["type"] == "activity"] == [
        "keyword-search", "semantic-search", "retrieval-complete",
    ]
    shortlist = next(event for event in events if event.get("operation") == "retrieval-complete")
    assert shortlist["sources"] == [{"id": "source", "label": "Course/Module 1/Outbox.pdf · Page 10"}]
    assert [event["text"] for event in events if event["type"] == "preview"] == [
        "Use a", "Use a durable outbox.",
    ]
    assert events[-2]["phase"] == "validate"
    if citation == "source":
        assert events[-1]["type"] == "result"
        assert events[-1]["result"]["citations"] == ["source"]
    else:
        assert events[-1]["type"] == "error"


def test_scoped_symbol_lookup_abstains_before_generation_when_only_proposals_match(client, opportunity, monkeypatch):
    import json

    from interviewops import evidence_chat

    owner = client.get("/auth/me").json()["id"]
    chosen = "engineer/scheduler"
    fixtures = [
        (chosen, "docs/deployment.md", "The proposal lists an optional TenantJwtFilter.", None),
        (chosen, "server.py", "app = FastAPI()", None),
        ("engineer/gateway", "TenantJwtFilter.java", "class TenantJwtFilter {}", None),
        (chosen, "TenantJwtFilter.java", "class TenantJwtFilter {}", opportunity["id"]),
    ]
    for repo, path, content, scope in fixtures:
        ingest(owner, path, content.encode(), scope, source_extra={"repository": repo, "path": path})

    def no_model(*args, **kwargs):
        raise AssertionError("An unverified symbol should abstain before generation")

    monkeypatch.setattr(settings(), "app_mode", "live")
    monkeypatch.setattr(evidence_chat.OpenRouter, "structured_stream", no_model)
    response = client.post("/evidence/chat/stream", json={
        "repository": chosen,
        "question": "Show where this repository uses TenantJwtFilter for login.",
    })
    events = [json.loads(line) for line in response.iter_lines()]
    assert events[-2]["operation"] == "retrieval-complete"
    assert events[-2]["sources"] == []
    assert not any(item.get("phase") == "draft" for item in events)
    assert "could not verify `TenantJwtFilter`" in events[-1]["result"]["answer"]
    assert not events[-1]["result"]["citations"]


def test_named_symbols_include_the_linked_source_definition(client, monkeypatch):
    from interviewops import evidence_chat

    owner = client.get("/auth/me").json()["id"]
    repo = "engineer/session-api"
    for path, text in [
        ("LoginController.java", "class LoginController { Body login() { return tokenIssuer.issue(); } }"),
        ("TokenIssuer.java", "class TokenIssuer { Body issue() { return signBody(); } }"),
    ]:
        ingest(owner, path, text.encode(), source_extra={"repository": repo, "path": path})
    monkeypatch.setattr(settings(), "app_mode", "live")
    monkeypatch.setattr(evidence_chat, "retrieve", lambda *args, **kwargs: [])
    context = evidence_chat.prepare_evidence(owner, None, "Where does LoginController issue tokens?", [], repo)
    paths = {item["id"]: item["source"]["path"] for item in context.passages}
    assert paths[context.symbol_sources["LoginController"]] == "LoginController.java"
    assert paths[context.symbol_sources["TokenIssuer"]] == "TokenIssuer.java"
