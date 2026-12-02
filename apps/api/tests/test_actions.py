from datetime import timedelta
from sqlalchemy import select
from interviewops.db import Record, transaction, now
from interviewops.integrations import execute_approved, overlaps, aware
from test_workflows import drain


def make_schedule(client, opportunity):
    client.post(f"/opportunities/{opportunity['id']}/prepare")
    drain()
    start = (now() + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    result = client.post(
        "/schedule",
        json={"start": start.isoformat(), "end": (start + timedelta(days=2)).isoformat(), "timezone": "UTC"},
    )
    assert result.status_code == 200, result.text
    drain()
    return result.json()["approvals"]


def test_schedule_and_approval_are_durable_and_deduplicated(client, opportunity):
    proposals = make_schedule(client, opportunity)
    assert proposals
    occupied = []
    for item in proposals:
        start, end = aware(item["payload"]["start"]), aware(item["payload"]["end"])
        assert not overlaps(start, end, occupied)
        occupied.append((start, end))
    approval = proposals[0]
    decision = {"decision": "approve", "expected_version": approval["version"]}
    assert client.post(f"/approvals/{approval['id']}", json=decision).status_code == 200
    assert client.post(f"/approvals/{approval['id']}", json=decision).status_code == 409
    drain()
    record = next(r for r in client.get("/dashboard").json()["records"] if r["id"] == approval["id"])
    assert record["status"] == "simulated"
    result = execute_approved(client.get("/auth/me").json()["id"], approval["id"])
    assert result["status"] == "simulated"


def test_stale_proposal_cannot_execute(client, opportunity):
    proposals = make_schedule(client, opportunity)
    owner = client.get("/auth/me").json()["id"]
    with transaction() as db:
        opportunity_record = db.get(Record, opportunity["id"])
        opportunity_record.version += 1
    approval = proposals[0]
    client.post(
        f"/approvals/{approval['id']}", json={"decision": "approve", "expected_version": approval["version"]}
    )
    drain()
    record = next(r for r in client.get("/dashboard").json()["records"] if r["id"] == approval["id"])
    assert record["status"] == "failed"


def test_rejected_action_never_executes(client, opportunity):
    proposal = make_schedule(client, opportunity)[0]
    client.post(
        f"/approvals/{proposal['id']}", json={"decision": "reject", "expected_version": proposal["version"]}
    )
    drain()
    record = next(r for r in client.get("/dashboard").json()["records"] if r["id"] == proposal["id"])
    assert record["status"] == "rejected"


def test_unapproved_action_cannot_execute(client, opportunity):
    import pytest

    proposal = make_schedule(client, opportunity)[0]
    with pytest.raises(ValueError, match="not been approved"):
        execute_approved(client.get("/auth/me").json()["id"], proposal["id"])


def test_naive_and_excessive_scheduling_windows_rejected(client):
    assert (
        client.post(
            "/schedule",
            json={"start": "2026-12-01T09:00:00", "end": "2026-12-01T12:00:00", "timezone": "UTC"},
        ).status_code
        == 422
    )
    start = now() + timedelta(days=1)
    assert (
        client.post(
            "/schedule",
            json={
                "start": start.isoformat(),
                "end": (start + timedelta(days=20)).isoformat(),
                "timezone": "UTC",
            },
        ).status_code
        == 422
    )
