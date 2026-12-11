import asyncio
import hashlib
import json
import logging
from contextlib import asynccontextmanager
from datetime import UTC, timedelta
from email.utils import parseaddr
from pathlib import Path, PurePosixPath
from urllib.parse import urlencode
from uuid import uuid5, NAMESPACE_URL
from fastapi import FastAPI, Depends, Request, Response, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse, StreamingResponse
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy import select, text, delete, func
from .config import settings
from .db import Candidate, Record, Chunk, Usage, transaction, initialize, public, uid, now
from .auth import candidate, owned, oauth, create_session, GOOGLE_SCOPES, encrypt, connection, save_connection
from .schemas import (
    EvidenceChatInput,
    TechnicalMemoryInput,
    GithubRepositoryInput,
    OpportunityInput,
    RoundInput,
    MockInput,
    StudyPracticeInput,
    ResumeInput,
    ScheduleInput,
    ApprovalInput,
    EmailInput,
    ReplyInput,
    GithubInput,
    TaskUpdate,
    RetryInput,
)
from .providers import WORKFLOW_BUDGET_ERROR, OpenRouter, ProviderError, is_generation_id, preflight
from .worker import enqueue
from . import storage

log = logging.getLogger("interviewops.api")


@asynccontextmanager
async def lifespan(app):
    initialize()
    if settings().demo:
        from .seed import seed

        seed()
    yield


app = FastAPI(title="InterviewOps", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings().web_url],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings().session_secret,
    https_only=settings().cookie_secure,
    same_site="lax",
    session_cookie="interviewops_oauth",
)


@app.middleware("http")
async def security(request, call_next):
    if request.method in ("POST", "PATCH", "PUT", "DELETE"):
        origin = request.headers.get("origin")
        if origin and origin != settings().web_url:
            return Response("Untrusted origin", status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(ProviderError)
async def provider_error(request, exc):
    return Response(
        json.dumps({"detail": str(exc)}),
        status_code=503 if exc.retryable else 422,
        media_type="application/json",
    )


@app.exception_handler(ValueError)
async def validation_error(request, exc):
    return Response(json.dumps({"detail": str(exc)}), status_code=422, media_type="application/json")


@app.get("/health")
def health():
    with transaction() as db:
        db.execute(text("SELECT 1"))
    return {"status": "ok", "mode": settings().app_mode}


@app.get("/auth/me")
def me(user=Depends(candidate)):
    return {**user, "mode": settings().app_mode}


@app.post("/auth/demo")
def demo_login(response: Response):
    if not settings().demo:
        raise HTTPException(404)
    from .seed import seed

    owner = seed()
    create_session(owner, response)
    return {"ok": True}


@app.post("/auth/logout")
def logout(request: Request, response: Response, user=Depends(candidate)):
    token = request.cookies.get("interviewops_session", "")
    with transaction() as db:
        db.execute(
            delete(Record).where(
                Record.owner_id == user["id"],
                Record.kind == "session",
                Record.data["digest"].as_string() == hashlib.sha256(token.encode()).hexdigest(),
            )
        )
    response.delete_cookie("interviewops_session")
    return {"ok": True}


@app.get("/auth/google")
async def google_login(request: Request, connect: bool = False):
    if settings().demo or not settings().google_client_id:
        raise HTTPException(422, "Configure Google OAuth in live mode")
    request.session["connect_owner"] = candidate(request)["id"] if connect else None
    return await oauth.google.authorize_redirect(
        request,
        settings().google_redirect_uri,
        scope=GOOGLE_SCOPES if connect else "openid email profile",
        access_type="offline",
        prompt="consent" if connect else "select_account",
    )


@app.get("/auth/google/callback")
async def google_callback(request: Request):
    token = await oauth.google.authorize_access_token(request)
    info = token.get("userinfo")
    if not info or not info.get("email_verified"):
        raise HTTPException(403, "A verified Google email is required")
    connect_owner = request.session.pop("connect_owner", None)
    with transaction() as db:
        user = db.scalar(select(Candidate).where(Candidate.email == info["email"]))
        is_new = user is None
        if not user:
            user = Candidate(email=info["email"], name=info.get("name", info["email"]))
            db.add(user)
            db.flush()
        owner = user.id
    if is_new:
        from .seed import reference_documents

        for name, content in reference_documents().items():
            key = f"documents/{owner}/{uid()}"
            storage.put(key, content.encode(), "text/markdown")
            with transaction() as db:
                new_run(db, owner, "ingestion", filename=name, object_key=key, collection="reference")
    if connect_owner:
        if candidate(request)["id"] != connect_owner or connect_owner != owner:
            raise HTTPException(403, "Connect the same Google account used to sign in")
        previous = connection(owner, "google")
        if previous and not token.get("refresh_token"):
            from .auth import decrypt

            token["refresh_token"] = json.loads(decrypt(previous["token"])).get("refresh_token")
        save_connection(owner, "google", {"token": encrypt(json.dumps(dict(token)))})
    response = RedirectResponse(settings().web_url + ("?view=integrations" if connect_owner else ""))
    create_session(owner, response)
    return response


@app.get("/dashboard")
def dashboard(user=Depends(candidate)):
    with transaction() as db:
        rows = db.scalars(
            select(Record)
            .where(
                Record.owner_id == user["id"],
                Record.kind.in_(["opportunity", "round", "task", "run", "approval", "document"]),
            )
            .order_by(Record.created_at.desc())
        ).all()
        usage = db.scalars(select(Usage).where(Usage.owner_id == user["id"])).all()
        return {
            "records": [public(r) for r in rows],
            "usage": {
                "calls": len(usage),
                "input_tokens": sum(u.input_tokens for u in usage),
                "output_tokens": sum(u.output_tokens for u in usage),
                "reported_cost": sum(u.cost or 0 for u in usage),
                "unpriced_calls": sum(u.cost is None for u in usage),
            },
        }


@app.post("/opportunities")
def create_opportunity(body: OpportunityInput, user=Depends(candidate)):
    with transaction() as db:
        record = Record(
            owner_id=user["id"], kind="opportunity", data={**body.model_dump(), "status": "preparing"}
        )
        db.add(record)
        db.flush()
        return public(record)


@app.patch("/opportunities/{opportunity_id}")
def update_opportunity(opportunity_id: str, body: OpportunityInput, user=Depends(candidate)):
    from .integrations import candidate_lock

    with candidate_lock(user["id"]), transaction() as db:
        item = owned(db, opportunity_id, user["id"], "opportunity", lock=True)
        item.data = {**item.data, **body.model_dump()}
        item.version += 1
        return public(item)


@app.post("/opportunities/{opportunity_id}/rounds")
def add_round(opportunity_id: str, body: RoundInput, user=Depends(candidate)):
    from .integrations import aware, candidate_lock

    aware(body.starts_at)
    with candidate_lock(user["id"]), transaction() as db:
        opportunity = owned(db, opportunity_id, user["id"], "opportunity", lock=True)
        opportunity.version += 1
        record = Record(
            owner_id=user["id"], kind="round", opportunity_id=opportunity_id, data=body.model_dump()
        )
        db.add(record)
        db.flush()
        return public(record)


@app.patch("/rounds/{round_id}")
def update_round(round_id: str, body: RoundInput, user=Depends(candidate)):
    from .integrations import aware, candidate_lock

    aware(body.starts_at)
    with candidate_lock(user["id"]), transaction() as db:
        item = owned(db, round_id, user["id"], "round", lock=True)
        opportunity = owned(db, item.opportunity_id, user["id"], "opportunity", lock=True)
        opportunity.version += 1
        item.data, item.version = body.model_dump(), item.version + 1
        return public(item)


def new_run(db, owner, workflow, opportunity_id=None, *, record_id=None, **data):
    record = Record(
        id=record_id or uid(),
        owner_id=owner,
        kind="run",
        opportunity_id=opportunity_id,
        data={"workflow": workflow, "status": "queued", "stage": "Queued for worker", **data},
    )
    db.add(record)
    db.flush()
    enqueue(db, record)
    return record


@app.post("/opportunities/{opportunity_id}/prepare")
def prepare(opportunity_id: str, user=Depends(candidate)):
    with transaction() as db:
        opportunity = owned(db, opportunity_id, user["id"], "opportunity")
        return public(new_run(db, user["id"], "preparation", opportunity_id, track=opportunity.data["track"]))


@app.post("/mocks")
def create_mock(body: MockInput, user=Depends(candidate)):
    with transaction() as db:
        owned(db, body.opportunity_id, user["id"], "opportunity")
        if body.round_id:
            round_ = owned(db, body.round_id, user["id"], "round")
            if round_.opportunity_id != body.opportunity_id:
                raise HTTPException(422, "Round does not belong to this opportunity")
        return public(
            new_run(db, user["id"], "mock", body.opportunity_id, track=body.track, round_id=body.round_id)
        )


@app.post("/practice/questions")
def study_practice(body: StudyPracticeInput, user=Depends(candidate)):
    from .study_practice import generate_questions

    opportunity = None
    if body.opportunity_id is not None:
        with transaction() as db:
            record = owned(db, body.opportunity_id, user["id"], "opportunity")
            opportunity = {
                "role": record.data["role"],
                "company": record.data["company"],
                "job_description": record.data.get("job_description", ""),
            }
    return generate_questions(
        user["id"], body.opportunity_id, body.track, body.focus.strip(), opportunity
    )


@app.get("/runs/{run_id}")
def get_run(run_id: str, user=Depends(candidate)):
    with transaction() as db:
        return public(owned(db, run_id, user["id"], "run"))


@app.post("/runs/{run_id}/resume")
def resume(run_id: str, body: ResumeInput, user=Depends(candidate)):
    with transaction() as db:
        run = owned(db, run_id, user["id"], "run", lock=True)
        if run.version != body.expected_version or run.data.get("status") != "waiting":
            raise HTTPException(409, "This workflow changed. Refresh before submitting again.")
        if run.data.get("interrupt", {}).get("type") not in ("answer", "clarification"):
            raise HTTPException(422, "Use the action approval endpoint")
        run.version += 1
        run.data = {**run.data, "status": "queued", "stage": "Processing your response"}
        enqueue(
            db,
            run,
            {"resume": {"value": body.value, "code": body.code}, "interrupt_id": run.data["interrupt_id"]},
        )
        return public(run)


@app.post("/mocks/{run_id}/review")
def review_mock(run_id: str, body: RetryInput, user=Depends(candidate)):
    from .integrations import candidate_lock

    with candidate_lock(user["id"]), transaction() as db:
        source = owned(db, run_id, user["id"], "run", lock=True)
        if source.version != body.expected_version:
            raise HTTPException(409, "This interview changed. Refresh before requesting a review.")
        if (
            source.data.get("workflow") != "mock"
            or source.data.get("status") != "completed"
            or not source.data.get("answers")
        ):
            raise HTTPException(422, "Complete the interview before generating an answer review")
        key = str(uuid5(NAMESPACE_URL, f"{run_id}:{source.version}:answer-review:2.0"))
        existing = db.get(Record, key)
        if existing:
            return public(owned(db, key, user["id"], "run"))
        return public(
            new_run(
                db,
                user["id"],
                "mock-review",
                source.opportunity_id,
                record_id=key,
                track=source.data["track"],
                source_run_id=run_id,
            )
        )


@app.post("/runs/{run_id}/retry")
def retry_run(run_id: str, body: RetryInput, user=Depends(candidate)):
    with transaction() as db:
        run = owned(db, run_id, user["id"], "run", lock=True)
        if run.version != body.expected_version or run.data.get("status") != "failed":
            raise HTTPException(409, "Only the current failed workflow can be retried")
        if (run.data.get("error") or "").startswith(WORKFLOW_BUDGET_ERROR):
            try:
                OpenRouter(user["id"], run_id).budget()
            except ProviderError as exc:
                raise HTTPException(409, str(exc)) from exc
        if run.data.get("approval_id"):
            approval = owned(db, run.data["approval_id"], user["id"], "approval", lock=True)
            if approval.data["status"] not in ("approved", "executing", "unknown", "succeeded"):
                raise HTTPException(422, "Generate a fresh proposal for this action")
        run.version += 1
        run.data = {**run.data, "status": "queued", "stage": "Recovering saved workflow", "error": None}
        enqueue(db, run)
        return public(run)


@app.get("/runs/{run_id}/events")
def events(run_id: str, user=Depends(candidate)):
    with transaction() as db:
        owned(db, run_id, user["id"], "run")

    async def stream():
        last = None
        for _ in range(300):
            with transaction() as db:
                record = owned(db, run_id, user["id"], "run")
                value = public(record)
            encoded = json.dumps(value)
            if encoded != last:
                yield "event: progress\ndata: " + encoded + "\n\n"
                last = encoded
            else:
                yield ": heartbeat\n\n"
            if value["status"] in ("completed", "failed", "waiting"):
                break
            await asyncio.sleep(0.75)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})


@app.post("/documents")
async def upload(
    file: UploadFile = File(...), opportunity_id: str | None = Form(None), user=Depends(candidate)
):
    name = Path(file.filename or "document.txt").name
    if not name.lower().endswith((".pdf", ".md", ".txt")):
        raise HTTPException(422, "Upload PDF, Markdown, or text")
    content = await file.read(settings().max_upload_bytes + 1)
    if not content or len(content) > settings().max_upload_bytes:
        raise HTTPException(413, "File must be nonempty and no larger than 10 MB")
    if opportunity_id:
        with transaction() as db:
            owned(db, opportunity_id, user["id"], "opportunity")
    key = f"documents/{user['id']}/{uid()}"
    storage.put(key, content, file.content_type)
    with transaction() as db:
        return public(new_run(db, user["id"], "ingestion", opportunity_id, filename=name, object_key=key))


@app.post("/documents/course-folder", status_code=202, max_body_size=41 * 1024 * 1024)
def upload_course_folder(
    files: list[UploadFile] = File(..., min_length=1, max_length=20),
    paths: list[str] = Form(..., min_length=1, max_length=20),
    user=Depends(candidate),
):
    from .retrieval import COURSE_COLLECTION

    if len(files) != len(paths):
        raise HTTPException(422, "Supply one folder-relative path for each file")
    seen = set()
    for file, path in zip(files, paths):
        parts = path.split("/")
        if (
            len(path) > 512
            or len(parts) < 2
            or any(not part.strip() or part in (".", "..") for part in parts)
            or any(character in "\\:" or ord(character) < 32 for character in path)
            or path in seen
        ):
            raise HTTPException(422, "Supply unique relative paths starting with the course folder")
        seen.add(path)
        if PurePosixPath(path).suffix.lower() not in (".pdf", ".md", ".txt"):
            raise HTTPException(422, "Course files must be PDF, Markdown, or text")
        if not file.size or file.size > settings().max_upload_bytes:
            raise HTTPException(413, f"{path} must be nonempty and within the per-file upload limit")
    if sum(file.size for file in files) > 40 * 1024 * 1024:
        raise HTTPException(413, "A course upload batch is limited to 40 MB")

    staged = {}
    try:
        for file, path in zip(files, paths):
            key = f"documents/{user['id']}/{uid()}"
            staged[path] = key
            storage.put(key, file.file.read(), file.content_type or "application/octet-stream")
        with transaction() as db:
            runs = [
                public(new_run(
                    db, user["id"], "ingestion", filename=path, object_key=key,
                    collection=COURSE_COLLECTION, source_extra={"path": path},
                ))
                for path, key in staged.items()
            ]
    except Exception:
        for key in staged.values():
            try:
                storage.delete(key)
            except Exception:
                log.exception("course_upload_cleanup_failed")
        raise
    return {"runs": runs}


@app.get("/sources/{source_id}")
def source(source_id: str, user=Depends(candidate)):
    if source_id.startswith("memory:"):
        from .technical_memory import memory_passage

        with transaction() as db:
            record = owned(db, source_id.removeprefix("memory:"), user["id"])
            passage = memory_passage(record)
            if passage is None:
                raise HTTPException(404, "Source not found")
            return passage
    with transaction() as db:
        chunk = db.scalar(select(Chunk).where(Chunk.id == source_id, Chunk.owner_id == user["id"]))
        if not chunk:
            raise HTTPException(404, "Source not found")
        return {
            "id": chunk.id,
            "content": chunk.content,
            "source": chunk.source,
            "collection": chunk.collection,
        }


def evidence_chat_args(body, user):
    question = body.question.strip()
    if not question:
        raise HTTPException(422, "Enter a question")
    if body.course_only and body.repository:
        raise HTTPException(422, "Choose either course materials or a repository")
    if body.opportunity_id is not None:
        with transaction() as db:
            owned(db, body.opportunity_id, user["id"], "opportunity")
    return user["id"], body.opportunity_id, question, [turn.model_dump() for turn in body.history]


@app.post("/evidence/chat")
def evidence_chat(body: EvidenceChatInput, user=Depends(candidate)):
    from .evidence_chat import answer_from_evidence

    return answer_from_evidence(*evidence_chat_args(body, user), repository=body.repository, course_only=body.course_only)


@app.post("/evidence/chat/stream")
def evidence_chat_stream(body: EvidenceChatInput, user=Depends(candidate)):
    from contextlib import aclosing

    from .evidence_chat import stream_evidence_answer

    args = evidence_chat_args(body, user)

    async def events():
        stream = stream_evidence_answer(*args, repository=body.repository, course_only=body.course_only)
        try:
            async with aclosing(stream):
                async for event in stream:
                    yield json.dumps(event) + "\n"
        except ProviderError as exc:
            yield json.dumps({"type": "error", "message": str(exc)}) + "\n"

    return StreamingResponse(
        events(), media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@app.get("/evidence/evaluations")
def evidence_evaluations(user=Depends(candidate)):
    with transaction() as db:
        records = db.scalars(
            select(Record).where(Record.owner_id == user["id"], Record.kind == "rag-evaluation")
            .order_by(Record.created_at.desc()).limit(10)
        ).all()
        return [public(record) for record in records]


@app.get("/technical-memory")
def technical_memory(user=Depends(candidate)):
    from .technical_memory import memory_records

    return [public(record) for record in memory_records(user["id"])]


def technical_memory_data(body):
    data = body.model_dump()
    data.update(title=body.title.strip(), detail=body.detail.strip())
    if not data["title"] or not data["detail"]:
        raise HTTPException(422, "Enter a title and a detail to remember")
    return data


@app.post("/technical-memory")
def save_technical_memory(body: TechnicalMemoryInput, user=Depends(candidate)):
    data = technical_memory_data(body)
    with transaction() as db:
        record = Record(owner_id=user["id"], kind="technical-memory", data=data)
        db.add(record)
        db.flush()
        return public(record)


@app.patch("/technical-memory/{memory_id}")
def update_technical_memory(memory_id: str, body: TechnicalMemoryInput, user=Depends(candidate)):
    data = technical_memory_data(body)
    with transaction() as db:
        record = owned(db, memory_id, user["id"], "technical-memory", lock=True)
        record.data = data
        record.version += 1
        return public(record)


@app.delete("/technical-memory/{memory_id}")
def delete_technical_memory(memory_id: str, user=Depends(candidate)):
    with transaction() as db:
        db.delete(owned(db, memory_id, user["id"], "technical-memory"))
    return {"ok": True}


@app.patch("/tasks/{task_id}")
def update_task(task_id: str, body: TaskUpdate, user=Depends(candidate)):
    from .integrations import candidate_lock

    with candidate_lock(user["id"]), transaction() as db:
        task = owned(db, task_id, user["id"], "task", lock=True)
        if task.version != body.expected_version:
            raise HTTPException(409, "Task changed; refresh before updating")
        task.version += 1
        task.data = {**task.data, "status": body.status}
        return public(task)


@app.post("/mocks/{run_id}/transcribe")
async def transcribe(run_id: str, file: UploadFile = File(...), user=Depends(candidate)):
    with transaction() as db:
        run = owned(db, run_id, user["id"], "run")
        if run.data.get("workflow") != "mock" or run.data.get("status") != "waiting":
            raise HTTPException(409, "Mock is not waiting for an answer")
    content = await file.read(settings().max_upload_bytes + 1)
    if not content or len(content) > settings().max_upload_bytes:
        raise HTTPException(413, "Audio must be nonempty and no larger than 10 MB")
    if file.content_type not in ("audio/webm", "audio/mp4", "audio/wav", "audio/mpeg", "audio/ogg"):
        raise HTTPException(422, "Unsupported audio format")
    key = f"audio/{user['id']}/{uid()}"
    storage.put(key, content, file.content_type)
    transcript = await asyncio.to_thread(
        OpenRouter(user["id"], run_id).transcribe, content, file.filename or "answer.webm", file.content_type
    )
    with transaction() as db:
        db.add(
            Record(
                owner_id=user["id"],
                kind="transcript",
                data={
                    "run_id": run_id,
                    "text": transcript,
                    "turn": len(run.data.get("answers", [])) + 1,
                    "original": True,
                },
            )
        )
    storage.delete(key)
    return {"text": transcript}


@app.get("/mocks/{run_id}/speech")
def speech(run_id: str, user=Depends(candidate)):
    with transaction() as db:
        run = owned(db, run_id, user["id"], "run")
        question = run.data.get("question", {}).get("question")
        if not question or run.data.get("workflow") != "mock":
            raise HTTPException(422, "No mock question is available")
    from .speech import question_audio

    audio, cache_hit = question_audio(user["id"], run_id, question)
    return Response(
        audio, media_type="audio/mpeg", headers={"X-Speech-Cache": "HIT" if cache_hit else "MISS"}
    )


@app.get("/integrations")
def integrations(user=Depends(candidate)):
    github = connection(user["id"], "github")
    return {
        "mode": settings().app_mode,
        "google": bool(connection(user["id"], "google")),
        "github": bool(github),
        "github_repositories": github.get("repositories", []) if github else [],
        "speech": bool(settings().openrouter_stt_model and settings().openrouter_tts_model),
    }


@app.post("/integrations/github")
async def connect_github(request: Request, user=Depends(candidate)):
    if settings().demo:
        raise HTTPException(422, "GitHub connections require live mode")
    data = await request.json()
    import re

    repositories = data.get("repositories", [])
    if (
        not isinstance(repositories, list)
        or not repositories
        or len(repositories) > 10
        or not all(isinstance(r, str) and re.fullmatch(r"[\w.-]+/[\w.-]+", r) for r in repositories)
    ):
        raise HTTPException(422, "Provide 1–10 explicit owner/repository names")
    token = data.get("token", "")
    if not isinstance(token, str) or not 10 <= len(token) <= 500:
        raise HTTPException(422, "Provide a read-only GitHub token")
    save_connection(user["id"], "github", {"token": encrypt(token), "repositories": repositories})
    return {"ok": True}


@app.delete("/integrations/{provider}")
def disconnect(provider: str, user=Depends(candidate)):
    if provider not in ("google", "github"):
        raise HTTPException(404)
    with transaction() as db:
        db.execute(
            delete(Record).where(
                Record.owner_id == user["id"],
                Record.kind == "connection",
                Record.data["provider"].as_string() == provider,
            )
        )
    return {"ok": True}


@app.get("/integrations/gmail/messages")
def gmail_messages(user=Depends(candidate)):
    from .integrations import list_emails

    return list_emails(user["id"])


@app.post("/integrations/gmail/import")
def import_email(body: EmailInput, user=Depends(candidate)):
    from .integrations import read_email

    with transaction() as db:
        owned(db, body.opportunity_id, user["id"], "opportunity")
    message = read_email(user["id"], body.message_id)
    key = f"documents/{user['id']}/{uid()}"
    storage.put(key, message["body"].encode(), "text/plain")
    with transaction() as db:
        db.add(Record(owner_id=user["id"], kind="email", opportunity_id=body.opportunity_id, data=message))
        return public(
            new_run(
                db,
                user["id"],
                "ingestion",
                body.opportunity_id,
                filename=f"Recruiter-{body.message_id}.txt",
                object_key=key,
            )
        )


@app.post("/integrations/github/import")
def import_github(body: GithubInput, user=Depends(candidate)):
    from .integrations import github_file

    if body.opportunity_id:
        with transaction() as db:
            owned(db, body.opportunity_id, user["id"], "opportunity")
    content, source_extra = github_file(user["id"], body.repository, body.path)
    key = f"documents/{user['id']}/{uid()}"
    storage.put(key, content)
    with transaction() as db:
        return public(
            new_run(
                db,
                user["id"],
                "ingestion",
                body.opportunity_id,
                filename=f"{body.repository.replace('/', '-')}-{body.path.replace('/', '-')}",
                object_key=key,
                source_extra=source_extra,
            )
        )


@app.post("/integrations/github/index")
def queue_github_index(body: GithubRepositoryInput, user=Depends(candidate)):
    from .github_index import github_headers

    repository = body.repository.lower()
    folder = body.folder.strip().rstrip("/")
    if any(part in {".", ".."} for part in repository.split("/")) or (
        folder and (folder.startswith("/") or any(part in {"", ".", ".."} for part in folder.split("/")))
    ):
        raise HTTPException(422, "Enter a repository name and an optional repository-relative folder")
    github_headers(user["id"], repository)
    with transaction() as db:
        db.execute(select(Candidate.id).where(Candidate.id == user["id"]).with_for_update())
        if body.opportunity_id:
            owned(db, body.opportunity_id, user["id"], "opportunity")
        existing = db.scalar(
            select(Record).where(
                Record.owner_id == user["id"],
                Record.kind == "run",
                Record.opportunity_id == body.opportunity_id,
                Record.data["workflow"].as_string() == "github-index",
                Record.data["repository"].as_string() == repository,
                Record.data["folder"].as_string() == folder,
                Record.data["status"].as_string().in_(["queued", "running"]),
            )
        )
        if existing:
            return public(existing)
        return public(
            new_run(db, user["id"], "github-index", body.opportunity_id, repository=repository, folder=folder)
        )


def action_run(db, owner, action_type, opportunity_id, payload):
    approval = Record(
        owner_id=owner,
        kind="approval",
        opportunity_id=opportunity_id,
        data={
            "type": action_type,
            "payload": payload,
            "status": "pending",
            "message_id": f"<{uid()}@interviewops.local>",
        },
    )
    db.add(approval)
    db.flush()
    run = new_run(db, owner, "action", opportunity_id, approval_id=approval.id)
    approval.data = {**approval.data, "run_id": run.id}
    return public(approval)


@app.post("/schedule")
def schedule(body: ScheduleInput, user=Depends(candidate)):
    from .integrations import candidate_lock, propose_schedule

    with candidate_lock(user["id"]):
        proposed, unscheduled = propose_schedule(
            user["id"], body.start, body.end, body.timezone, body.reschedule
        )
        with transaction() as db:
            return {
                "approvals": [
                    action_run(db, user["id"], "calendar", p["opportunity_id"], p["payload"])
                    for p in proposed
                ],
                "unscheduled": unscheduled,
            }


@app.post("/replies")
def reply(body: ReplyInput, user=Depends(candidate)):
    with transaction() as db:
        owned(db, body.opportunity_id, user["id"], "opportunity")
        messages = db.scalars(
            select(Record).where(
                Record.owner_id == user["id"],
                Record.kind == "email",
                Record.opportunity_id == body.opportunity_id,
            )
        ).all()
        message = next((m.data for m in messages if m.data.get("id") == body.message_id), None)
        if not message:
            raise HTTPException(422, "Import and associate this recruiter message first")
        address = parseaddr(message["from"])[1]
        if not address or "\n" in address or "\r" in address:
            raise HTTPException(422, "Invalid recruiter address")
        return action_run(
            db,
            user["id"],
            "email",
            body.opportunity_id,
            {
                "to": address,
                "subject": "Re: " + message["subject"].replace("\r", "").replace("\n", ""),
                "body": body.text,
                "thread_id": message.get("threadId"),
                "in_reply_to": message.get("rfc_message_id"),
            },
        )


@app.post("/approvals/{approval_id}")
def decide(approval_id: str, body: ApprovalInput, user=Depends(candidate)):
    with transaction() as db:
        approval = owned(db, approval_id, user["id"], "approval", lock=True)
        run = owned(db, approval.data["run_id"], user["id"], "run", lock=True)
        if (
            approval.version != body.expected_version
            or approval.data["status"] != "pending"
            or run.data["status"] != "waiting"
        ):
            raise HTTPException(409, "Action changed or is not ready. Refresh before approving.")
        approval.version += 1
        approval.data = {**approval.data, "status": "approved" if body.decision == "approve" else "rejected"}
        run.version += 1
        run.data = {**run.data, "status": "queued", "stage": "Processing approval"}
        enqueue(db, run, {"resume": {"decision": body.decision}, "interrupt_id": run.data["interrupt_id"]})
        return public(approval)


@app.get("/preflight")
def configuration_check(user=Depends(candidate)):
    return preflight()


@app.get("/usage")
def usage(user=Depends(candidate)):
    with transaction() as db:
        rows = db.scalars(
            select(Usage).where(Usage.owner_id == user["id"]).order_by(Usage.created_at.desc()).limit(200)
        ).all()
        return [
            {
                "id": u.id,
                "run_id": u.run_id,
                "agent": u.agent,
                "model": u.model,
                "input_tokens": u.input_tokens,
                "output_tokens": u.output_tokens,
                "reported_cost": u.cost,
                "can_fetch_cost": not settings().demo and u.cost is None and is_generation_id(u.request_id),
                "can_fetch_details": not settings().demo and is_generation_id(u.request_id),
                "generation_id": u.request_id if is_generation_id(u.request_id) else None,
                "latency_ms": u.latency_ms,
                "created_at": (
                    u.created_at if u.created_at.tzinfo else u.created_at.replace(tzinfo=UTC)
                ).isoformat(),
            }
            for u in rows
        ]


@app.get("/usage/summary")
def usage_summary(user=Depends(candidate)):
    def breakdown(db, column):
        rows = db.execute(
            select(
                column,
                func.count(Usage.id),
                func.sum(Usage.input_tokens),
                func.sum(Usage.output_tokens),
                func.sum(Usage.cost),
                func.count(Usage.cost),
                func.avg(Usage.latency_ms),
            )
            .where(Usage.owner_id == user["id"])
            .group_by(column)
            .order_by(func.count(Usage.id).desc(), column)
        ).all()
        return [
            {
                "name": name,
                "calls": calls,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "reported_cost": cost,
                "unpriced_calls": calls - priced_calls,
                "avg_latency_ms": round(latency),
            }
            for name, calls, input_tokens, output_tokens, cost, priced_calls, latency in rows
        ]

    with transaction() as db:
        return {"by_model": breakdown(db, Usage.model), "by_agent": breakdown(db, Usage.agent)}


@app.get("/usage/{usage_id}/generation")
def get_usage_generation(usage_id: str, user=Depends(candidate)):
    owner_id = user["id"]
    with transaction() as db:
        row = db.scalar(select(Usage).where(Usage.id == usage_id, Usage.owner_id == owner_id))
        if row is None:
            raise HTTPException(404, "Usage record not found")
        generation_id = row.request_id
    if settings().demo or not is_generation_id(generation_id):
        raise HTTPException(422, "This request has no OpenRouter generation details available")
    return OpenRouter(owner_id).generation_details(generation_id)


@app.post("/usage/{usage_id}/cost")
def fetch_usage_cost(usage_id: str, user=Depends(candidate)):
    owner_id = user["id"]
    owned_usage = select(Usage).where(Usage.id == usage_id, Usage.owner_id == owner_id)
    with transaction() as db:
        row = db.scalar(owned_usage)
        if row is None:
            raise HTTPException(404, "Usage record not found")
        if row.cost is not None:
            return {"reported_cost": row.cost}
        generation_id = row.request_id
    if settings().demo or not is_generation_id(generation_id):
        raise HTTPException(422, "This request has no OpenRouter generation ID available for cost lookup")

    cost = OpenRouter(owner_id).generation_cost(generation_id)
    if cost is None:
        raise HTTPException(404, "OpenRouter has not reported a cost for this generation")

    # Keep the provider call outside a database transaction. A repeated lookup
    # can read the value another request has already stored.
    with transaction() as db:
        row = db.scalar(owned_usage.with_for_update())
        if row is None:
            raise HTTPException(404, "Usage record not found")
        if row.cost is None:
            row.cost = cost
        return {"reported_cost": row.cost}
