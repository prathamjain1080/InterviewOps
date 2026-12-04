from sqlalchemy import select
from interviewops.worker import tick
from interviewops.db import Record, Job, transaction


def drain():
    for _ in range(30):
        if not tick():
            return
    raise AssertionError("Worker failed to drain")


def test_preparation_produces_grounded_tasks(client, opportunity):
    run = client.post(f"/opportunities/{opportunity['id']}/prepare").json()
    drain()
    saved = client.get(f"/runs/{run['id']}").json()
    assert saved["status"] == "completed", saved
    assert saved["brief"]["citations"]
    assert len(saved["plan"]["tasks"]) == 3
    source = client.get(f"/sources/{saved['brief']['citations'][0]}")
    assert source.status_code == 200
    assert source.json()["content"]


def test_mock_survives_recreated_graph_and_rejects_duplicate_answer(client, opportunity):
    run = client.post("/mocks", json={"opportunity_id": opportunity["id"], "track": "ai-systems"}).json()
    drain()
    saved = client.get(f"/runs/{run['id']}").json()
    assert saved["status"] == "waiting", saved
    body = {
        "value": "I measured retrieval recall using labeled passages.",
        "expected_version": saved["version"],
    }
    assert client.post(f"/runs/{run['id']}/resume", json=body).status_code == 200
    assert client.post(f"/runs/{run['id']}/resume", json=body).status_code == 409
    drain()  # Each worker call creates a fresh graph and checkpoint connection.
    saved = client.get(f"/runs/{run['id']}").json()
    assert len(saved["answers"]) == 1
    assert "labeled passages" in saved["question"]["question"]
    for _ in range(5):
        assert (
            client.post(
                f"/runs/{run['id']}/resume",
                json={
                    "value": "Use stable identifiers, inspect failures, and test recovery.",
                    "expected_version": saved["version"],
                },
            ).status_code
            == 200
        )
        drain()
        saved = client.get(f"/runs/{run['id']}").json()
    assert saved["status"] == "completed", saved
    assert len(saved["answers"]) == 6
    assert sum(bool(a["question"].get("is_followup")) for a in saved["answers"]) <= 2
    assert saved["evaluation"]["dimensions"]


def test_replaying_old_resume_job_does_not_answer_next_question(client, opportunity):
    run = client.post("/mocks", json={"opportunity_id": opportunity["id"]}).json()
    drain()
    saved = client.get(f"/runs/{run['id']}").json()
    client.post(
        f"/runs/{run['id']}/resume",
        json={"value": "A unique answer about leases", "expected_version": saved["version"]},
    )
    drain()
    with transaction() as db:
        job = db.scalars(select(Job).where(Job.run_id == run["id"])).all()[-1]
        job.status = "queued"
    drain()
    saved = client.get(f"/runs/{run['id']}").json()
    assert len(saved["answers"]) == 1
    assert saved["status"] == "waiting"


def test_missing_evidence_interrupts_then_resumes(client):
    from interviewops.db import Chunk
    from sqlalchemy import delete

    with transaction() as db:
        db.execute(delete(Chunk))
    opp = client.post(
        "/opportunities",
        json={
            "company": "Test",
            "role": "Engineer",
            "job_description": "Build reliable APIs and explain tradeoffs.",
        },
    ).json()
    run = client.post(f"/opportunities/{opp['id']}/prepare").json()
    drain()
    saved = client.get(f"/runs/{run['id']}").json()
    assert saved["interrupt"]["type"] == "clarification"
    client.post(
        f"/runs/{run['id']}/resume",
        json={
            "value": "I have no project evidence yet; keep the plan generic.",
            "expected_version": saved["version"],
        },
    )
    drain()
    saved = client.get(f"/runs/{run['id']}").json()
    assert saved["status"] == "completed"
    assert not saved["brief"]["citations"]


def test_sse_reports_persisted_progress(client, opportunity):
    run = client.post("/mocks", json={"opportunity_id": opportunity["id"]}).json()
    drain()
    result = client.get(f"/runs/{run['id']}/events")
    assert result.status_code == 200
    assert "event: progress" in result.text
    assert '"status": "waiting"' in result.text


def test_ingestion_replay_recovers_after_input_cleanup(client):
    run = client.post(
        "/documents",
        files={"file": ("recovery.txt", b"A sample project with stable job identifiers.", "text/plain")},
    ).json()
    drain()
    first = client.get(f"/runs/{run['id']}").json()
    assert first["status"] == "completed"
    with transaction() as db:
        job = db.scalar(select(Job).where(Job.run_id == run["id"]))
        job.status = "queued"
    drain()
    second = client.get(f"/runs/{run['id']}").json()
    assert second["status"] == "completed"
    assert second["result"]["document_id"] == first["result"]["document_id"]


def test_replanning_supersedes_pending_tasks(client, opportunity):
    client.post(f"/opportunities/{opportunity['id']}/prepare")
    drain()
    client.post(f"/opportunities/{opportunity['id']}/prepare")
    drain()
    tasks = [r for r in client.get("/dashboard").json()["records"] if r["kind"] == "task"]
    assert len([t for t in tasks if t["status"] == "todo"]) == 3
    assert len([t for t in tasks if t["status"] == "superseded"]) == 3


def test_budget_retry_waits_for_headroom_and_resumes_saved_checkpoint(client, opportunity, monkeypatch):
    from interviewops.config import settings
    from interviewops.db import Usage
    from interviewops.providers import WORKFLOW_BUDGET_ERROR

    run = client.post("/mocks", json={"opportunity_id": opportunity["id"]}).json()
    drain()
    path = f"/runs/{run['id']}"
    saved = client.get(path).json()
    client.post(
        path + "/resume",
        json={"value": "Use a durable idempotency key", "expected_version": saved["version"]},
    )
    drain()
    with transaction() as db:
        record = db.get(Record, run["id"])
        record.data = {**record.data, "status": "failed", "error": WORKFLOW_BUDGET_ERROR}
        db.add(Usage(owner_id=record.owner_id, run_id=record.id, agent="mock-interviewer", model="test",
                     input_tokens=100, output_tokens=1, latency_ms=10))
        version = record.version
    monkeypatch.setattr(settings(), "max_run_tokens", 101)
    assert client.post(path + "/retry", json={"expected_version": version}).status_code == 409
    assert client.get(path).json()["version"] == version
    monkeypatch.setattr(settings(), "max_run_tokens", 200)
    assert client.post(path + "/retry", json={"expected_version": version}).status_code == 200
    drain()
    recovered = client.get(path).json()
    assert recovered["status"] == "waiting"
    assert len(recovered["answers"]) == 1
