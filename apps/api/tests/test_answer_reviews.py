from sqlalchemy import func, select
from test_workflows import drain

from interviewops.agents import RUBRICS
from interviewops.db import Candidate, Job, Record, transaction, uid


def completed_mock(client, opportunity):
    run = client.post("/mocks", json={"opportunity_id": opportunity["id"], "track": "ai-systems"}).json()
    drain()
    for value in [
        "jj",
        "I don't know",
        *["I would test duplicate tool calls and use an idempotency key."] * 4,
    ]:
        saved = client.get(f"/runs/{run['id']}").json()
        assert (
            client.post(
                f"/runs/{run['id']}/resume", json={"value": value, "expected_version": saved["version"]}
            ).status_code
            == 200
        )
        drain()
    return client.get(f"/runs/{run['id']}").json()


def test_completed_interview_gets_expected_answers_for_every_question(client, opportunity):
    run = completed_mock(client, opportunity)
    assert run["status"] == "completed"
    reviews = run["evaluation"]["answer_reviews"]
    assert len(reviews) == 6
    for turn, review in enumerate(reviews, start=1):
        assert review["turn"] == turn
        assert review["question"] == run["answers"][turn - 1]["question"]["question"]
        assert len(review["expected_answer"]) > 100
    assert [r["score"] for r in reviews[:2]] == [1, 1]


def test_legacy_report_review_is_durable_deduplicated_and_preserves_original(client, opportunity):
    run = completed_mock(client, opportunity)
    with transaction() as db:
        source = db.get(Record, run["id"])
        old_report = dict(source.data["evaluation"])
        old_report.pop("answer_reviews")
        old_report["version"] = "1.0"
        source.data = {**source.data, "evaluation": old_report}
        opp = db.get(Record, opportunity["id"])
        opp.data = {**opp.data, "track": "project"}
    before = client.get(f"/runs/{run['id']}").json()
    url = f"/mocks/{run['id']}/review"
    first = client.post(url, json={"expected_version": before["version"]})
    assert first.status_code == 200, first.text
    repeated = client.post(url, json={"expected_version": before["version"]})
    assert repeated.json()["id"] == first.json()["id"]
    with transaction() as db:
        assert db.scalar(select(func.count(Job.id)).where(Job.run_id == first.json()["id"])) == 1
    drain()
    reviewed = client.get(f"/runs/{first.json()['id']}").json()
    assert reviewed["status"] == "completed", reviewed
    assert reviewed["source_run_id"] == run["id"]
    assert reviewed["answers"] == before["answers"]
    assert reviewed["rubric"]["dimensions"] == RUBRICS["ai-systems"]
    assert len(reviewed["evaluation"]["answer_reviews"]) == 6
    assert client.get(f"/runs/{run['id']}").json() == before
    assert client.post(url, json={"expected_version": before["version"]}).json()["id"] == reviewed["id"]


def test_review_rejects_stale_and_incomplete_sessions(client, opportunity):
    run = client.post("/mocks", json={"opportunity_id": opportunity["id"]}).json()
    drain()
    saved = client.get(f"/runs/{run['id']}").json()
    url = f"/mocks/{run['id']}/review"
    assert client.post(url, json={"expected_version": saved["version"] - 1}).status_code == 409
    assert client.post(url, json={"expected_version": saved["version"]}).status_code == 422


def test_review_checks_ownership_before_queuing(client, opportunity):
    run = completed_mock(client, opportunity)
    with transaction() as db:
        other = uid()
        db.add(Candidate(id=other, name="Other owner", email=f"{other}@example.test"))
        db.flush()
        db.get(Record, run["id"]).owner_id = other
    assert (
        client.post(f"/mocks/{run['id']}/review", json={"expected_version": run["version"]}).status_code
        == 404
    )
