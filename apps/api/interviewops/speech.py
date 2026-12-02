"""Private, persistent caching for question playback; no separate database/cache service."""

import hashlib
import json

from langsmith import get_current_run_tree, traceable

from . import storage
from .config import settings
from .integrations import candidate_lock
from .providers import OpenRouter, ProviderError


def cache_key(owner, question):
    config = settings()
    identity = {
        "version": 1,
        "model": config.openrouter_tts_model,
        "voice": config.openrouter_tts_voice,
        "format": "mp3",
        "text": question[:4000],
    }
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    scope = hashlib.sha256(owner.encode()).hexdigest()
    return f"speech/{scope}/{digest}.mp3"


@traceable(name="speech.cached_playback")
def question_audio(owner, run_id, question):
    config = settings()
    # Preserve the no-paid-calls demo boundary, including when a live cache entry exists.
    if config.demo:
        raise ProviderError(
            "Demo mode does not call speech models. Read the displayed question, or configure live mode for voice."
        )
    if not config.openrouter_tts_model:
        raise ProviderError(
            "Configure OPENROUTER_TTS_MODEL to enable speech; the question is available as text"
        )
    key = cache_key(owner, question)
    cached = storage.get_optional(key)
    hit = bool(cached)
    if not hit:
        # PostgreSQL session lock deduplicates simultaneous requests across API processes.
        # Local demo/test mode uses the existing in-process lock implementation.
        with candidate_lock("speech-cache:" + key):
            cached = storage.get_optional(key)
            hit = bool(cached)
            if not hit:
                cached = OpenRouter(owner, run_id).speak(question)
                if not cached:
                    raise ProviderError(
                        "Speech provider returned empty audio. Try again or continue in text.", True
                    )
                storage.put(key, cached, "audio/mpeg")
    trace = get_current_run_tree()
    if trace:
        trace.set(
            metadata={
                "speech_cache_hit": hit,
                "model": config.openrouter_tts_model,
                "voice": config.openrouter_tts_voice,
                "workflow_run_id": run_id,
            }
        )
    return cached, hit
