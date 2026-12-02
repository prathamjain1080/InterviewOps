import httpx

from interviewops.config import settings
from interviewops.db import Usage, transaction
from interviewops.providers import OpenRouter


def test_fetch_openrouter_generation_cost_only_for_owned_usage(client, monkeypatch):
    owner = client.get("/auth/me").json()["id"]
    monkeypatch.setattr(settings(), "app_mode", "live")
    monkeypatch.setattr(settings(), "openrouter_api_key", "test-inference-key")
    requested = []

    def provider_request(method, url, **kwargs):
        requested.append(url)
        assert method == "GET"
        assert url == "https://openrouter.ai/api/v1/generation?id=gen-owned"
        assert kwargs["headers"]["Authorization"] == "Bearer test-inference-key"
        return httpx.Response(200, json={"data": {"id": "gen-owned", "total_cost": 0.0042}})

    monkeypatch.setattr(httpx, "request", provider_request)
    with transaction() as db:
        db.add_all(
            [
                Usage(
                    id="mine",
                    owner_id=owner,
                    agent="evidence-chat",
                    model="openrouter/auto",
                    request_id="gen-owned",
                ),
                Usage(
                    id="theirs",
                    owner_id="another-candidate",
                    agent="embedding",
                    model="other",
                    request_id="gen-other",
                ),
                Usage(id="unavailable", owner_id=owner, agent="text-to-speech", model="voice"),
            ]
        )

    assert client.post("/usage/theirs/cost").status_code == 404
    assert client.post("/usage/unavailable/cost").status_code == 422
    assert not requested
    listing = {row["id"]: row for row in client.get("/usage").json()}
    assert listing["mine"]["can_fetch_cost"] is True
    assert listing["unavailable"]["can_fetch_cost"] is False
    assert "theirs" not in listing
    for _ in range(2):
        response = client.post("/usage/mine/cost")
        assert response.status_code == 200
        assert response.json() == {"reported_cost": 0.0042}
    assert len(requested) == 1
    assert client.get("/dashboard").json()["usage"]["reported_cost"] == 0.0042


def test_usage_summary_distinguishes_free_from_unpriced(client):
    owner = client.get("/auth/me").json()["id"]
    router = OpenRouter(owner)
    router.record("evidence-chat", "router/auto", {"model": "provider/free", "usage": {"cost": 0}}, 10)
    router.record("evidence-chat", "provider/free", {"usage": {"prompt_tokens": 20}}, 30)
    router.record("transcription", "provider/audio", {"usage": None}, 60)
    OpenRouter("other-owner").record("foreign", "provider/foreign", {"usage": {"cost": 1}}, 30)

    summary = client.get("/usage/summary").json()
    models = {group["name"]: group for group in summary["by_model"]}
    agents = {group["name"]: group for group in summary["by_agent"]}
    assert set(models) == {"provider/free", "provider/audio"}
    assert models["provider/free"] == {
        "name": "provider/free",
        "calls": 2,
        "input_tokens": 20,
        "output_tokens": 0,
        "reported_cost": 0.0,
        "unpriced_calls": 1,
        "avg_latency_ms": 20,
    }
    assert agents["transcription"]["reported_cost"] is None
    assert agents["transcription"]["unpriced_calls"] == 1


def test_generation_details_for_a_priced_row_expose_only_allowed_metadata(client, monkeypatch):
    owner = client.get("/auth/me").json()["id"]
    monkeypatch.setattr(settings(), "app_mode", "live")
    metadata = {
        "id": "gen-private",
        "provider_name": "Example provider",
        "total_cost": 0.013,
        "native_tokens_cached": 0,
        "native_tokens_reasoning": 12,
        "generation_time": 380,
        "is_byok": False,
        "finish_reason": "stop",
    }

    def provider_request(self, path, **kwargs):
        assert path == "/generation?id=gen-private"
        assert kwargs == {"method": "GET"}
        return httpx.Response(
            200, json={"data": {**metadata, "prompt": "Private text", "provider_responses": []}}
        ), 10

    monkeypatch.setattr(OpenRouter, "request", provider_request)
    with transaction() as db:
        db.add_all(
            [
                Usage(
                    id="priced",
                    owner_id=owner,
                    agent="evidence-chat",
                    model="model",
                    request_id="gen-private",
                    cost=0.013,
                ),
                Usage(
                    id="private",
                    owner_id="other-owner",
                    agent="embedding",
                    model="model",
                    request_id="gen-other",
                ),
            ]
        )

    listing = client.get("/usage").json()
    assert listing[0]["can_fetch_details"] is True
    assert listing[0]["can_fetch_cost"] is False
    assert client.get("/usage/private/generation").status_code == 404
    result = client.get("/usage/priced/generation")
    assert result.status_code == 200
    assert result.json() == metadata
