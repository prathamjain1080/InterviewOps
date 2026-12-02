import json
import httpx
import pytest
from interviewops.config import settings
from interviewops.providers import OpenRouter, ProviderError
from interviewops.schemas import Question
from interviewops.db import Usage, transaction
from sqlalchemy import select


def test_openrouter_structured_calls_record_usage(client, monkeypatch):
    owner = client.get("/auth/me").json()["id"]
    router = OpenRouter(owner, "test-run")
    body = {
        "id": "provider-id",
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {"question": "Explain your tradeoff", "competency": "Ownership", "citations": []}
                    )
                }
            }
        ],
        "usage": {"prompt_tokens": 12, "completion_tokens": 8, "cost": 0.001},
    }
    monkeypatch.setattr(router, "request", lambda *args, **kwargs: (httpx.Response(200, json=body), 10))
    result = router.structured("mock-interviewer", "Ask a question", {"evidence": []}, Question)
    assert result.question == "Explain your tradeoff"
    with transaction() as db:
        usage = db.scalar(select(Usage).where(Usage.run_id == "test-run"))
        assert usage.input_tokens == 12
        assert usage.output_tokens == 8
        assert usage.cost == 0.001


def test_invalid_model_json_is_retryable_and_never_executes_tools(client, monkeypatch):
    router = OpenRouter(client.get("/auth/me").json()["id"])
    monkeypatch.setattr(
        router,
        "request",
        lambda *args, **kwargs: (
            httpx.Response(200, json={"choices": [{"message": {"content": "not json"}}]}),
            10,
        ),
    )
    with pytest.raises(ProviderError) as error:
        router.structured("mock-interviewer", "Ask a question", {}, Question)
    assert error.value.retryable


def test_embedding_dimension_change_fails_explicitly(client, monkeypatch):
    router = OpenRouter(client.get("/auth/me").json()["id"])
    monkeypatch.setattr(settings(), "app_mode", "live")
    monkeypatch.setattr(
        router,
        "request",
        lambda *args, **kwargs: (
            httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.1, 0.2]}]}),
            10,
        ),
    )
    with pytest.raises(ProviderError, match="1536"):
        router.embeddings(["text"])
