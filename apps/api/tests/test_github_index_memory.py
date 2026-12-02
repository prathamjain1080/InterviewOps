import base64

from cryptography.fernet import Fernet
from sqlalchemy import select
from test_workflows import drain

from interviewops import github_index
from interviewops.config import settings
from interviewops.db import Candidate, Job, Record, now, transaction, uid
from interviewops.providers import OpenRouter, ProviderError
from interviewops.retrieval import retrieve


def test_github_index_resumes_a_pinned_snapshot_and_skips_credentials(client, monkeypatch):
    owner = client.get("/auth/me").json()["id"]
    monkeypatch.setattr(settings(), "app_mode", "live")
    monkeypatch.setattr(settings(), "token_encryption_key", Fernet.generate_key().decode())
    assert (
        client.post(
            "/integrations/github", json={"token": "fixture-token", "repositories": ["Owner/Repo"]}
        ).status_code
        == 200
    )
    assert client.post("/integrations/github/index", json={"repository": "owner/other"}).status_code == 422
    monkeypatch.setattr(OpenRouter, "embeddings", lambda self, texts: [[0.01] * 1536 for _ in texts])

    calls = []
    files = [
        {"path": "src/Cache.py", "sha": "cache"},
        {"path": "src/Retry.py", "sha": "retry"},
        {"path": ".env.production", "sha": "env"},
        {"path": "src/example.py", "sha": "example"},
    ]

    def github_result(http, path, **params):
        calls.append(path)
        if path == "commits":
            return [{"sha": "pinned-commit", "commit": {"tree": {"sha": "pinned-tree"}}}]
        if path == "git/trees/pinned-tree":
            return {"tree": [{**item, "size": 100, "type": "blob", "mode": "100644"} for item in files]}
        if path == "git/blobs/retry" and calls.count(path) == 1:
            raise ProviderError("Temporary GitHub failure", True)
        content = {
            "git/blobs/cache": b"def cobaltcache(): return durable_cache",
            "git/blobs/retry": b"def cobaltbackoff(): return 2",
            "git/blobs/example": b"-----BEGIN PRIVATE KEY-----",
        }[path]
        return {"encoding": "base64", "content": base64.b64encode(content).decode()}

    monkeypatch.setattr(github_index, "github_json", github_result)
    body = {"repository": "owner/repo"}
    run = client.post("/integrations/github/index", json=body).json()
    assert client.post("/integrations/github/index", json=body).json()["id"] == run["id"]
    drain()
    partial = client.get(f"/runs/{run['id']}").json()
    assert partial["status"] == "queued"
    assert partial["result"]["indexed"] == 1
    with transaction() as db:
        job = db.scalar(select(Job).where(Job.run_id == run["id"]))
        job.available_at = now()
    drain()
    completed = client.get(f"/runs/{run['id']}").json()
    assert completed["status"] == "completed"
    assert completed["result"]["indexed"] == 2
    assert completed["result"]["skipped"] == 2
    assert calls.count("git/blobs/cache") == calls.count("commits") == 1
    assert "git/blobs/env" not in calls

    monkeypatch.setattr(settings(), "app_mode", "demo")
    passages = retrieve(owner, None, "Cache.py", repository="owner/repo")
    assert passages[0]["source"]["path"] == "src/Cache.py"
    assert passages[0]["source"]["url"].endswith("/blob/pinned-commit/src/Cache.py")
    assert not retrieve(owner, None, "Cache.py", repository="owner/other")

    files[:] = [entry for entry in files if entry["path"] == "src/Retry.py"]
    monkeypatch.setattr(settings(), "app_mode", "live")
    next_run = client.post("/integrations/github/index", json=body).json()
    assert next_run["id"] != completed["id"]
    drain()
    assert client.get(f"/runs/{next_run['id']}").json()["status"] == "completed"
    monkeypatch.setattr(settings(), "app_mode", "demo")
    assert not retrieve(owner, None, "Cache.py", repository="owner/repo")
    assert client.get(f"/sources/{passages[0]['id']}").status_code == 200


def test_memory_is_persistent_citable_and_owner_scoped(client):
    body = {
        "category": "achievement",
        "title": "Cobaltdsa milestone",
        "detail": "I solved 40 graph problems.",
    }
    saved = client.post("/technical-memory", json=body).json()
    assert client.get("/technical-memory").json()[0]["id"] == saved["id"]
    answer = client.post("/evidence/chat", json={"question": "What is my Cobaltdsa milestone?"}).json()
    assert "I solved 40 graph problems." in answer["answer"]
    assert answer["citations"] == [f"memory:{saved['id']}"]
    no_match = client.post("/evidence/chat", json={"question": "What about zzzznonexisting?"}).json()
    assert not no_match["citations"]
    source = client.get(f"/sources/memory:{saved['id']}").json()
    assert source["collection"] == "profile"

    foreign = uid()
    with transaction() as db:
        candidate_id = uid()
        db.add(Candidate(id=candidate_id, name="Other", email="other-memory@example.test"))
        db.flush()
        db.add(Record(id=foreign, owner_id=candidate_id, kind="technical-memory", data=body))
    assert client.get(f"/sources/memory:{foreign}").status_code == 404
    assert client.patch(f"/technical-memory/{foreign}", json=body).status_code == 404

    response = client.patch(
        f"/technical-memory/{saved['id']}", json={**body, "detail": "I solved 50 graph problems."}
    )
    assert response.json()["version"] == saved["version"] + 1
    assert client.delete(f"/technical-memory/{saved['id']}").status_code == 200
    assert client.get(f"/sources/memory:{saved['id']}").status_code == 404
