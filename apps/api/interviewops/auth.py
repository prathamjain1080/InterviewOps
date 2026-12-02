import hashlib
import secrets
from datetime import timedelta
from cryptography.fernet import Fernet
from fastapi import HTTPException, Request
from authlib.integrations.starlette_client import OAuth
from sqlalchemy import select
from .config import settings
from .db import Candidate, Record, transaction, now

oauth = OAuth()
oauth.register(
    "google",
    client_id=settings().google_client_id,
    client_secret=settings().google_client_secret,
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"},
)
GOOGLE_SCOPES = "openid email profile https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.send https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/calendar.freebusy"


def encrypt(value):
    return Fernet(settings().token_encryption_key.encode()).encrypt(value.encode()).decode()


def decrypt(value):
    return Fernet(settings().token_encryption_key.encode()).decrypt(value.encode()).decode()


def create_session(owner, response):
    token = secrets.token_urlsafe(40)
    digest = hashlib.sha256(token.encode()).hexdigest()
    with transaction() as db:
        db.add(
            Record(
                owner_id=owner,
                kind="session",
                data={"digest": digest, "expires": (now() + timedelta(days=7)).isoformat()},
            )
        )
    response.set_cookie(
        "interviewops_session",
        token,
        httponly=True,
        secure=settings().cookie_secure,
        samesite="lax",
        max_age=7 * 86400,
        path="/",
    )


def candidate(request: Request):
    token = request.cookies.get("interviewops_session")
    if not token:
        raise HTTPException(401, "Sign in to continue")
    digest = hashlib.sha256(token.encode()).hexdigest()
    with transaction() as db:
        session = db.scalar(
            select(Record).where(Record.kind == "session", Record.data["digest"].as_string() == digest)
        )
        if not session or session.data["expires"] < now().isoformat():
            raise HTTPException(401, "Session expired; sign in again")
        user = db.get(Candidate, session.owner_id)
        return {"id": user.id, "name": user.name, "email": user.email}


def owned(db, key, owner, kind=None, *, lock=False):
    query = select(Record).where(Record.id == key, Record.owner_id == owner)
    if kind:
        query = query.where(Record.kind == kind)
    if lock:
        query = query.with_for_update()
    result = db.scalar(query)
    if not result:
        raise HTTPException(404, "Resource not found")
    return result


def connection(owner, provider):
    with transaction() as db:
        item = db.scalar(
            select(Record).where(
                Record.owner_id == owner,
                Record.kind == "connection",
                Record.data["provider"].as_string() == provider,
            )
        )
        return item.data if item else None


def save_connection(owner, provider, data):
    with transaction() as db:
        item = db.scalar(
            select(Record).where(
                Record.owner_id == owner,
                Record.kind == "connection",
                Record.data["provider"].as_string() == provider,
            )
        )
        if item:
            item.data = {"provider": provider, **data}
        else:
            db.add(Record(owner_id=owner, kind="connection", data={"provider": provider, **data}))
