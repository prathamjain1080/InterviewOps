import pytest
from fastapi.testclient import TestClient
from interviewops.main import app
from interviewops.db import Candidate, Record, transaction, uid
from interviewops.retrieval import ingest, retrieve, validate_citations


def test_every_resource_requires_authentication():
    with TestClient(app) as anonymous:
        for path in ("/dashboard", "/usage", "/runs/missing", "/sources/missing", "/integrations"):
            assert anonymous.get(path).status_code == 401


def test_opportunity_and_candidate_isolation(client, opportunity):
    owner = client.get("/auth/me").json()["id"]
    other_opportunity = uid()
    other_owner = uid()
    with transaction() as db:
        db.add(Candidate(id=other_owner, email="other@example.test", name="Other"))
        db.flush()
        db.add(
            Record(id=other_opportunity, owner_id=other_owner, kind="opportunity", data={"role": "Hidden"})
        )
    ingest(owner, "private.txt", b"Company secret unicornquantum", "different-opportunity")
    ingest(other_owner, "other.txt", b"Other candidate unicornquantum")
    result = retrieve(owner, opportunity["id"], "unicornquantum")
    assert not result
    assert client.post(f"/opportunities/{other_opportunity}/prepare").status_code == 404


def test_deduplication_and_replacement_retire_old_chunks(client):
    owner = client.get("/auth/me").json()["id"]
    first = ingest(owner, "revision.md", b"Original zerocobalt approach")
    old_source = retrieve(owner, "unused", "zerocobalt")[0]["id"]
    assert ingest(owner, "revision.md", b"Original zerocobalt approach") == first
    second = ingest(owner, "revision.md", b"Updated amberquantum approach")
    assert second != first
    assert not retrieve(owner, "unused", "zerocobalt")
    assert retrieve(owner, "unused", "amberquantum")[0]["source"]["version"] == 2
    assert client.get(f"/sources/{old_source}").status_code == 200


def test_fabricated_citations_rejected():
    with pytest.raises(ValueError, match="outside"):
        validate_citations({"tasks": [{"citations": ["fabricated"]}]}, [{"id": "authorized"}])


def test_source_endpoint_hides_other_candidate(client):
    owner = uid()
    with transaction() as db:
        db.add(Candidate(id=owner, email="another@example.test", name="Another"))
    ingest(owner, "secret.txt", b"private secretknapsack")
    chunk = retrieve(owner, "none", "secretknapsack")[0]
    assert client.get(f"/sources/{chunk['id']}").status_code == 404


def test_cross_origin_mutation_rejected(client):
    assert client.post("/auth/logout", headers={"Origin": "https://attacker.invalid"}).status_code == 403


def test_upload_validation_and_audio_fallback(client, opportunity):
    assert client.post("/documents", files={"file": ("script.exe", b"test", "text/plain")}).status_code == 422
    run = client.post("/mocks", json={"opportunity_id": opportunity["id"]}).json()
    from test_workflows import drain

    drain()
    assert client.get(f"/mocks/{run['id']}/speech").status_code == 422
    assert client.get(f"/runs/{run['id']}").json()["question"]["question"]
