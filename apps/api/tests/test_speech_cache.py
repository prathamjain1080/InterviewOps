import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from botocore.exceptions import ClientError
from sqlalchemy import select
from test_workflows import drain

from interviewops import storage
from interviewops.config import settings
from interviewops.db import Candidate, Record, Usage, transaction, uid
from interviewops.providers import OpenRouter, ProviderError
from interviewops.speech import cache_key, question_audio


@pytest.fixture
def speech_session(client, opportunity, monkeypatch):
    run = client.post("/mocks", json={"opportunity_id": opportunity["id"]}).json()
    drain()
    monkeypatch.setattr(settings(), "app_mode", "live")
    monkeypatch.setattr(settings(), "openrouter_tts_model", "test/tts")
    monkeypatch.setattr(settings(), "openrouter_tts_voice", "test-voice")
    calls = []

    def fake_request(self, path, **kwargs):
        calls.append(kwargs["payload"])
        return httpx.Response(200, content=b"ID3-test-audio", headers={"Content-Type": "audio/mpeg"}), 10

    monkeypatch.setattr(OpenRouter, "request", fake_request)
    return run, calls


def test_replay_and_new_provider_instance_reuse_persisted_audio(client, speech_session):
    run, calls = speech_session
    url = f"/mocks/{run['id']}/speech"
    first, second = client.get(url), client.get(url)
    assert first.status_code == second.status_code == 200
    assert first.content == second.content == b"ID3-test-audio"
    assert first.headers["X-Speech-Cache"] == "MISS"
    assert second.headers["X-Speech-Cache"] == "HIT"
    assert (
        second.headers["Cache-Control"] == "no-store"
    )  # Authenticated object cache, not public HTTP caching.
    assert len(calls) == 1
    with transaction() as db:
        usages = db.scalars(
            select(Usage).where(Usage.run_id == run["id"], Usage.agent == "text-to-speech")
        ).all()
        assert len(usages) == 1


@pytest.mark.parametrize("changed", ["question", "model", "voice"])
def test_changed_synthesis_input_generates_new_audio(client, speech_session, monkeypatch, changed):
    run, calls = speech_session
    url = f"/mocks/{run['id']}/speech"
    assert client.get(url).status_code == 200
    if changed == "question":
        with transaction() as db:
            saved = db.get(Record, run["id"])
            saved.data = {**saved.data, "question": {"question": "A different interview question"}}
    else:
        monkeypatch.setattr(settings(), "openrouter_tts_" + changed, "different-" + changed)
    assert client.get(url).headers["X-Speech-Cache"] == "MISS"
    assert len(calls) == 2


def test_failed_generation_is_not_cached(client, speech_session, monkeypatch):
    run, _ = speech_session
    attempts = []

    def sometimes_fails(self, path, **kwargs):
        attempts.append(path)
        if len(attempts) == 1:
            raise ProviderError("Temporary speech failure", True)
        return httpx.Response(200, content=b"ID3-recovered-audio"), 10

    monkeypatch.setattr(OpenRouter, "request", sometimes_fails)
    url = f"/mocks/{run['id']}/speech"
    assert client.get(url).status_code == 503
    assert client.get(url).headers["X-Speech-Cache"] == "MISS"
    assert client.get(url).headers["X-Speech-Cache"] == "HIT"
    assert len(attempts) == 2


def test_cache_is_private_and_authorization_precedes_lookup(client, speech_session):
    run, calls = speech_session
    owner = client.get("/auth/me").json()["id"]
    url = f"/mocks/{run['id']}/speech"
    client.get(url)
    with transaction() as db:
        question = db.get(Record, run["id"]).data["question"]["question"]
    _, hit = question_audio("different-owner", uid(), question)
    assert not hit
    assert len(calls) == 2
    # An identical question owned elsewhere still cannot be accessed through the endpoint.
    with transaction() as db:
        other_owner = uid()
        db.add(Candidate(id=other_owner, email=f"{other_owner}@example.test", name="Another candidate"))
        db.flush()
        saved = db.get(Record, run["id"])
        saved.owner_id = other_owner
    assert client.get(url).status_code == 404
    assert len(calls) == 2
    assert cache_key(owner, question) != cache_key("different-owner", question)


def test_concurrent_replays_only_generate_once(client, speech_session, monkeypatch):
    run, _ = speech_session
    owner = client.get("/auth/me").json()["id"]
    counter = []
    gate = threading.Barrier(2)

    def generate(self, question):
        counter.append(question)
        time.sleep(0.05)
        return b"ID3-concurrent-audio"

    monkeypatch.setattr(OpenRouter, "speak", generate)

    def play():
        gate.wait(timeout=5)
        return question_audio(owner, run["id"], "Concurrent question")

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: play(), range(2)))
    assert len(counter) == 1
    assert sorted(hit for _, hit in results) == [False, True]


def test_s3_missing_object_is_distinct_from_access_denied(monkeypatch):
    def missing(key):
        raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")

    monkeypatch.setattr(storage, "get", missing)
    assert storage.get_optional("missing") is None

    def denied(key):
        raise ClientError({"Error": {"Code": "AccessDenied"}}, "GetObject")

    monkeypatch.setattr(storage, "get", denied)
    with pytest.raises(ClientError):
        storage.get_optional("private")


def test_expiration_cleans_old_speech_without_deleting_fresh_cache():
    namespace = uid()
    old, fresh = f"speech/{namespace}/old.mp3", f"speech/{namespace}/fresh.mp3"
    storage.put(old, b"old")
    storage.put(fresh, b"fresh")
    path = Path(settings().data_dir) / "objects" / old
    timestamp = (datetime.now(UTC) - timedelta(days=8)).timestamp()
    os.utime(path, (timestamp, timestamp))
    storage.cleanup_audio()
    assert storage.get_optional(old) is None
    assert storage.get_optional(fresh) == b"fresh"
