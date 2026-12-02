import os
import tempfile
from pathlib import Path
import pytest

ROOT = Path(tempfile.mkdtemp(prefix="interviewops-tests-"))
os.environ.update(
    APP_MODE="demo",
    DATABASE_URL=os.environ.get("TEST_POSTGRES_URL", f"sqlite:///{ROOT}/app.db"),
    CHECKPOINT_URL=os.environ.get("TEST_CHECKPOINT_URL", f"sqlite:///{ROOT}/checkpoints.db"),
    STORAGE_BACKEND="local",
    DATA_DIR=str(ROOT),
    LANGSMITH_TRACING="false",
    OPENROUTER_API_KEY="",
    GOOGLE_CLIENT_ID="",
)

from interviewops.db import Base, engine
from interviewops.main import app
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def clean():
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    for file in ROOT.glob("checkpoints.db*"):
        file.unlink(missing_ok=True)
    yield


@pytest.fixture
def client():
    with TestClient(app) as client:
        assert client.post("/auth/demo").status_code == 200
        yield client


@pytest.fixture
def opportunity(client):
    return next(r for r in client.get("/dashboard").json()["records"] if r["kind"] == "opportunity")
