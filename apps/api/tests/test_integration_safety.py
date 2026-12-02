import httpx
import pytest
from datetime import timedelta
from interviewops import integrations, storage
from interviewops.config import settings
from interviewops.db import Record, Job, transaction, now
from interviewops.providers import ProviderError, OpenRouter
from test_actions import make_schedule
from test_workflows import drain


def test_unknown_email_is_reconciled_without_resending(client, opportunity, monkeypatch):
    owner = client.get("/auth/me").json()["id"]
    with transaction() as db:
        approval = Record(
            owner_id=owner,
            kind="approval",
            opportunity_id=opportunity["id"],
            data={
                "type": "email",
                "status": "unknown",
                "message_id": "<stable@example.test>",
                "payload": {
                    "to": "recruiter@example.test",
                    "subject": "Reply",
                    "body": "Hello",
                    "thread_id": "thread",
                },
            },
        )
        db.add(approval)
        db.flush()
        key = approval.id
    calls = []

    def fake_google(owner, path, method="GET", payload=None):
        calls.append((path, method))
        return httpx.Response(200, json={"messages": []})

    monkeypatch.setattr(settings(), "app_mode", "live")
    monkeypatch.setattr(integrations, "google", fake_google)
    with pytest.raises(ValueError, match="unknown"):
        integrations.execute_approved(owner, key)
    assert all(method == "GET" for _, method in calls)


def test_calendar_reconciles_success_after_lost_response(client, opportunity, monkeypatch):
    proposal = make_schedule(client, opportunity)[0]
    owner = client.get("/auth/me").json()["id"]
    with transaction() as db:
        approval = db.get(Record, proposal["id"])
        approval.data = {**approval.data, "status": "unknown"}
    calls = []

    def fake_google(owner, path, method="GET", payload=None):
        calls.append(method)
        return httpx.Response(
            200,
            json={
                "id": "existing",
                "extendedProperties": {"private": {"interviewops_action": proposal["id"]}},
            },
        )

    monkeypatch.setattr(settings(), "app_mode", "live")
    monkeypatch.setattr(integrations, "google", fake_google)
    result = integrations.execute_approved(owner, proposal["id"])
    assert result["status"] == "succeeded"
    assert calls == ["GET"]


def test_changed_calendar_availability_blocks_write(client, opportunity, monkeypatch):
    proposal = make_schedule(client, opportunity)[0]
    owner = client.get("/auth/me").json()["id"]
    with transaction() as db:
        approval = db.get(Record, proposal["id"])
        approval.data = {**approval.data, "status": "approved"}
    methods = []

    def fake_google(owner, path, method="GET", payload=None):
        methods.append(method)
        return httpx.Response(404)

    monkeypatch.setattr(settings(), "app_mode", "live")
    monkeypatch.setattr(integrations, "google", fake_google)
    monkeypatch.setattr(integrations, "busy_times", lambda *args: [(now(), now() + timedelta(days=10))])
    with pytest.raises(ValueError, match="availability changed"):
        integrations.execute_approved(owner, proposal["id"])
    assert methods == ["GET"]


def test_successful_transcription_deletes_audio_and_saves_original(client, opportunity, monkeypatch):
    run = client.post("/mocks", json={"opportunity_id": opportunity["id"]}).json()
    drain()
    monkeypatch.setattr(OpenRouter, "transcribe", lambda *args: "I used LangGraph checkpoints.")
    response = client.post(
        f"/mocks/{run['id']}/transcribe", files={"file": ("answer.webm", b"fake-audio", "audio/webm")}
    )
    assert response.status_code == 200
    from pathlib import Path

    assert not [p for p in (Path(settings().data_dir) / "objects" / "audio").glob("**/*") if p.is_file()]
    with transaction() as db:
        from sqlalchemy import select

        transcript = db.scalar(select(Record).where(Record.kind == "transcript"))
        assert transcript.data["original"]


def test_expired_job_is_recovered(client, opportunity):
    run = client.post("/mocks", json={"opportunity_id": opportunity["id"]}).json()
    with transaction() as db:
        from sqlalchemy import select

        job = db.scalar(select(Job).where(Job.run_id == run["id"]))
        job.status = "running"
        job.lease_until = now() - timedelta(minutes=1)
        job.worker = "dead-worker"
    drain()
    assert client.get(f"/runs/{run['id']}").json()["status"] == "waiting"


def test_demo_never_calls_paid_speech(client):
    router = OpenRouter(client.get("/auth/me").json()["id"])
    with pytest.raises(ProviderError, match="Demo mode"):
        router.speak("Question")
    with pytest.raises(ProviderError, match="Demo mode"):
        router.transcribe(b"audio", "answer.webm", "audio/webm")
