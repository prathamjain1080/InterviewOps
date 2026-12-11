from functools import lru_cache
from pathlib import Path
import os
from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

_parents = Path(__file__).resolve().parents
if len(_parents) > 3:
    load_dotenv(_parents[3] / ".env")
os.environ.setdefault("LANGSMITH_HIDE_INPUTS", "true")
os.environ.setdefault("LANGSMITH_HIDE_OUTPUTS", "true")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../../.env", ".env"), extra="ignore")
    app_mode: str = "demo"
    database_url: str = "sqlite:///.data/app.db"
    checkpoint_url: str = "sqlite:///.data/checkpoints.db"
    web_url: str = "http://localhost:3000"
    api_url: str = "http://localhost:8000"
    session_secret: str = "local-development-only-change-before-live"
    token_encryption_key: str = ""
    openrouter_api_key: str = ""
    openrouter_chat_model: str = ""
    openrouter_rag_model: str = ""
    openrouter_judge_model: str = ""
    openrouter_embedding_model: str = "openai/text-embedding-3-small"
    openrouter_stt_model: str = ""
    openrouter_tts_model: str = ""
    openrouter_tts_voice: str = "alloy"
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/auth/google/callback"
    storage_backend: str = "local"
    s3_endpoint: str = "http://localhost:9000"
    s3_access_key: str = "interviewops"
    s3_secret_key: str = "interviewops-local-secret"
    s3_bucket: str = "interviewops"
    cookie_secure: bool = False
    data_dir: str = ".data"
    max_upload_bytes: int = 10 * 1024 * 1024
    max_model_calls: int = 35
    max_run_tokens: int = 160000

    @property
    def demo(self):
        return self.app_mode == "demo"

    def validate_live(self):
        if self.app_mode not in ("demo", "live"):
            raise ValueError("APP_MODE must be demo or live")
        if not self.demo:
            if not self.openrouter_api_key or not self.openrouter_chat_model:
                raise ValueError("Live mode requires OPENROUTER_API_KEY and OPENROUTER_CHAT_MODEL")
            if self.session_secret.startswith(("local-", "replace-")) or len(self.session_secret) < 32:
                raise ValueError("Set a random SESSION_SECRET of at least 32 characters")
            if not self.token_encryption_key:
                raise ValueError("Live mode requires TOKEN_ENCRYPTION_KEY (Fernet key)")
            from cryptography.fernet import Fernet

            Fernet(self.token_encryption_key.encode())
            if self.web_url.startswith("https://") and not self.cookie_secure:
                raise ValueError("HTTPS deployments require COOKIE_SECURE=true")
        Path(self.data_dir).mkdir(parents=True, exist_ok=True)


@lru_cache
def settings():
    value = Settings()
    value.validate_live()
    return value
