import base64
import hashlib
import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import parseaddr
from zoneinfo import ZoneInfo
import httpx
from sqlalchemy import select, text
from .auth import connection, save_connection, encrypt, decrypt
from .config import settings
from .db import Record, transaction, engine, now, uid
from .providers import ProviderError

_held_locks = ContextVar("interviewops_candidate_locks", default=frozenset())


@contextmanager
def candidate_lock(owner):
    # Session-level advisory lock covers network calls and committed state changes.
    if owner in _held_locks.get():
        yield
        return
    token = _held_locks.set(_held_locks.get() | {owner})
    try:
        with _candidate_lock(owner):
            yield
    finally:
        _held_locks.reset(token)


@contextmanager
def _candidate_lock(owner):
    if engine.dialect.name == "postgresql":
        key = int.from_bytes(hashlib.sha256(owner.encode()).digest()[:8], "big", signed=True)
        with engine.connect() as conn:
            conn.execute(text("SELECT pg_advisory_lock(:key)"), {"key": key})
            conn.commit()  # Session lock survives commit; don't block checkpoint index migrations with an open transaction.
            try:
                yield
            finally:
                conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
                conn.commit()
    else:
        # Local demo/test worker is intentionally single-process.
        import threading

        with _local_lock:
            yield


import threading

_local_lock = threading.RLock()


def aware(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Include a timezone offset in timestamps")
    return dt.astimezone(timezone.utc)


def google_token(owner):
    stored = connection(owner, "google")
    if not stored:
        raise ProviderError("Google is disconnected; reconnect in Integrations")
    token = json.loads(decrypt(stored["token"]))
    if token.get("expires_at", 0) < now().timestamp() + 60:
        if not token.get("refresh_token"):
            raise ProviderError("Google authorization expired; reconnect in Integrations")
        response = httpx.post(
            "https://oauth2.googleapis.com/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": token["refresh_token"],
                "client_id": settings().google_client_id,
                "client_secret": settings().google_client_secret,
            },
            timeout=20,
        )
        if response.is_error:
            raise ProviderError("Google authorization expired; reconnect in Integrations")
        refreshed = response.json()
        token.update(refreshed)
        token["expires_at"] = now().timestamp() + refreshed.get("expires_in", 3600)
        save_connection(owner, "google", {"token": encrypt(json.dumps(token))})
    return token["access_token"]


def google(owner, path, method="GET", payload=None):
    if settings().demo:
        raise ProviderError("Live Google calls are disabled in demo mode")
    try:
        response = httpx.request(
            method,
            "https://www.googleapis.com" + path,
            json=payload,
            headers={"Authorization": "Bearer " + google_token(owner)},
            timeout=30,
        )
    except httpx.TransportError as exc:
        raise ProviderError("Google request timed out; outcome may require reconciliation", True) from exc
    return response


def require_ok(response):
    if response.is_error:
        raise ProviderError(
            f"Integration returned HTTP {response.status_code}; reconnect for authorization errors",
            response.status_code in (429, 500, 502, 503, 504),
        )
    return response.json()


def list_emails(owner):
    if settings().demo:
        return [
            {
                "id": "demo-invitation",
                "subject": "Your AI engineering interview",
                "from": "recruiter@example.test",
                "snippet": "Please prepare a project deep dive on retrieval evaluation and agent reliability.",
            }
        ]
    result = require_ok(google(owner, "/gmail/v1/users/me/messages?maxResults=12&q=interview"))
    output = []
    for message in result.get("messages", []):
        detail = require_ok(google(owner, f"/gmail/v1/users/me/messages/{message['id']}?format=metadata"))
        headers = {h["name"].lower(): h["value"] for h in detail["payload"].get("headers", [])}
        output.append(
            {
                "id": detail["id"],
                "subject": headers.get("subject", "Interview message"),
                "from": headers.get("from", ""),
                "snippet": detail.get("snippet", ""),
            }
        )
    return output


def read_email(owner, message_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", message_id):
        raise ValueError("Invalid message ID")
    if settings().demo:
        return {
            "id": message_id,
            "threadId": "demo-thread",
            "subject": "Your AI engineering interview",
            "from": "recruiter@example.test",
            "body": "Prepare a project deep dive on RAG evaluation and durable agents. Reply with your availability.",
        }
    result = require_ok(google(owner, f"/gmail/v1/users/me/messages/{message_id}?format=full"))
    headers = {h["name"].lower(): h["value"] for h in result["payload"].get("headers", [])}

    def decode(part):
        output = []
        if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
            encoded = part["body"]["data"]
            output.append(
                base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode(
                    "utf-8", errors="replace"
                )
            )
        for child in part.get("parts", []):
            output.extend(decode(child))
        return output

    return {
        "id": result["id"],
        "threadId": result.get("threadId"),
        "subject": headers.get("subject", ""),
        "from": headers.get("from", ""),
        "rfc_message_id": headers.get("message-id", ""),
        "body": "\n".join(decode(result["payload"]))[:40000] or result.get("snippet", ""),
    }


def busy_times(owner, start, end, exclude_ids=None):
    if settings().demo:
        return []
    if exclude_ids:
        from urllib.parse import urlencode

        busy, page_token = [], None
        for _ in range(10):
            params = {"timeMin": start, "timeMax": end, "singleEvents": "true", "maxResults": 1000}
            if page_token:
                params["pageToken"] = page_token
            result = require_ok(google(owner, "/calendar/v3/calendars/primary/events?" + urlencode(params)))
            zone = ZoneInfo(result.get("timeZone", "UTC"))
            for event in result.get("items", []):
                if (
                    event["id"] in exclude_ids
                    or event.get("status") == "cancelled"
                    or event.get("transparency") == "transparent"
                ):
                    continue

                def timestamp(point):
                    if "dateTime" in point:
                        return aware(point["dateTime"])
                    return datetime.fromisoformat(point["date"]).replace(tzinfo=zone).astimezone(timezone.utc)

                busy.append((timestamp(event["start"]), timestamp(event["end"])))
            page_token = result.get("nextPageToken")
            if not page_token:
                return busy
        raise ProviderError("Calendar contains too many events to safely verify this window")
    result = require_ok(
        google(
            owner,
            "/calendar/v3/freeBusy",
            "POST",
            {"timeMin": start, "timeMax": end, "items": [{"id": "primary"}]},
        )
    )
    calendar = result.get("calendars", {}).get("primary", {})
    if calendar.get("errors") or not calendar:
        raise ProviderError("Could not verify calendar availability; no scheduling action executed")
    return [(aware(b["start"]), aware(b["end"])) for b in calendar.get("busy", [])]


def overlaps(start, end, busy):
    return any(start < right and end > left for left, right in busy)


def propose_schedule(owner, start, end, timezone_name, reschedule=False):
    first, last = aware(start), aware(end)
    zone = ZoneInfo(timezone_name)
    if last <= first or last - first > timedelta(days=14):
        raise ValueError("Choose a scheduling window greater than zero and at most 14 days")
    with transaction() as db:
        opportunities = {
            r.id: r
            for r in db.scalars(select(Record).where(Record.owner_id == owner, Record.kind == "opportunity"))
        }
        rounds = db.scalars(select(Record).where(Record.owner_id == owner, Record.kind == "round")).all()
        deadlines = {}
        for round_ in rounds:
            due = aware(round_.data["starts_at"])
            if due > now():
                deadlines[round_.opportunity_id] = min(deadlines.get(round_.opportunity_id, due), due)
        tasks = db.scalars(select(Record).where(Record.owner_id == owner, Record.kind == "task")).all()
        excluded = {
            t.data["event_id"]
            for t in tasks
            if reschedule and t.data.get("status") == "scheduled" and t.data.get("event_id")
        }
        busy = busy_times(owner, start, end, excluded)
        pending = db.scalars(select(Record).where(Record.owner_id == owner, Record.kind == "approval")).all()
        reserved_tasks = set()
        for item in pending:
            if item.data.get("type") == "calendar" and item.data.get("status") in (
                "pending",
                "approved",
                "executing",
                "unknown",
            ):
                p = item.data["payload"]
                if (
                    item.data["status"] == "pending"
                    and opportunities[item.opportunity_id].version != p["opportunity_version"]
                ):
                    item.data = {
                        **item.data,
                        "status": "stale",
                        "error": "Interview details changed; review a new proposal.",
                    }
                    continue
                busy.append((aware(p["start"]), aware(p["end"])))
                reserved_tasks.add(p["task_id"])
        tasks = [
            t
            for t in tasks
            if t.data.get("status") in (("todo", "scheduled") if reschedule else ("todo",))
            and t.id not in reserved_tasks
        ]
        tasks.sort(
            key=lambda t: (
                deadlines.get(t.opportunity_id, last),
                opportunities[t.opportunity_id].data.get("priority", 2),
                t.created_at,
            )
        )
        proposed, unscheduled = [], []
        for task in tasks:
            cursor = max(first, now()).replace(second=0, microsecond=0)
            deadline = min(last, deadlines.get(task.opportunity_id, last))
            duration = timedelta(minutes=task.data["minutes"])
            while cursor + duration <= deadline:
                local, finish = cursor.astimezone(zone), (cursor + duration).astimezone(zone)
                if (
                    local.hour >= 9
                    and (finish.hour < 20 or (finish.hour == 20 and finish.minute == 0))
                    and local.date() == finish.date()
                    and not overlaps(cursor, cursor + duration, busy)
                ):
                    break
                cursor += timedelta(minutes=15)
            else:
                unscheduled.append(
                    {
                        "task_id": task.id,
                        "title": task.data["title"],
                        "reason": "No free daytime slot before the deadline; adjust priorities or availability.",
                    }
                )
                continue
            payload = {
                "summary": "InterviewOps: " + task.data["title"],
                "start": cursor.isoformat(),
                "end": (cursor + duration).isoformat(),
                "timezone": timezone_name,
                "task_id": task.id,
                "task_version": task.version,
                "opportunity_version": opportunities[task.opportunity_id].version,
            }
            if task.data.get("event_id"):
                payload.update(event_id=task.data["event_id"], operation="update")
            proposed.append({"opportunity_id": task.opportunity_id, "payload": payload})
            busy.append((cursor, cursor + duration))
    return proposed, unscheduled


def github_file(owner, repository, path):
    if (
        ".." in path.split("/")
        or path.startswith("/")
        or not path.lower().endswith((".md", ".txt", ".py", ".ts", ".tsx", ".js"))
    ):
        raise ValueError("Choose a relative Markdown, text, Python, or JavaScript/TypeScript file")
    if settings().demo:
        raise ValueError("GitHub imports require live mode; upload a file to try ingestion in demo mode")
    conn = connection(owner, "github")
    if not conn or repository not in conn.get("repositories", []):
        raise ProviderError("Connect a read-only GitHub token and explicitly allow this repository")
    headers = {"Authorization": "Bearer " + decrypt(conn["token"]), "Accept": "application/vnd.github+json"}
    from urllib.parse import quote

    commit = httpx.get(
        f"https://api.github.com/repos/{repository}/commits",
        params={"per_page": 1},
        headers=headers,
        timeout=20,
    )
    sha = require_ok(commit)[0]["sha"]
    result = require_ok(
        httpx.get(
            f"https://api.github.com/repos/{repository}/contents/{quote(path, safe='/')}",
            params={"ref": sha},
            headers=headers,
            timeout=20,
        )
    )
    if (
        result.get("type") != "file"
        or result.get("size", 0) > settings().max_upload_bytes
        or not result.get("content")
    ):
        raise ValueError("GitHub file is empty, unsupported, or too large")
    return base64.b64decode(result["content"]), {
        "repository": repository,
        "commit": sha,
        "path": path,
        "url": f"https://github.com/{repository}/blob/{sha}/{quote(path, safe='/')}",
    }


def execute_approved(owner, approval_id):
    with candidate_lock(owner):
        with transaction() as db:
            approval = db.get(Record, approval_id)
            if not approval or approval.owner_id != owner:
                raise ValueError("Approval not found")
            action = dict(approval.data)
            if action["status"] in ("succeeded", "simulated"):
                return action["result"]
            if action["status"] not in ("approved", "executing", "unknown"):
                raise ValueError("This exact action has not been approved")
            payload, action_type = action["payload"], action["type"]
            if action_type == "calendar":
                opportunity = db.get(Record, approval.opportunity_id)
                task = db.get(Record, payload["task_id"])
                if (
                    opportunity.version != payload["opportunity_version"]
                    or not task
                    or task.version != payload.get("task_version", task.version)
                    or task.data.get("status") not in ("todo", "scheduled")
                ):
                    raise ValueError("Proposal is stale; generate and approve an updated schedule")
            if settings().demo:
                result = {"status": "simulated", "message": "Demo only. No external action was performed."}
                approval.data = {**action, "status": "simulated", "result": result}
                return result
        event_id = payload.get("event_id") or hashlib.sha256(approval_id.encode()).hexdigest()[:40]
        # Reconcile an earlier attempt before considering re-execution.
        if action_type == "calendar":
            lookup = google(owner, f"/calendar/v3/calendars/primary/events/{event_id}")
            if lookup.status_code == 200:
                existing = lookup.json()
                private = existing.get("extendedProperties", {}).get("private", {})
                if private.get("interviewops_action") == approval_id:
                    result = {"status": "succeeded", "external_id": event_id}
                    return finish_action(owner, approval_id, result, payload)
                if (
                    payload.get("operation") != "update"
                    or private.get("interviewops_task") != payload["task_id"]
                ):
                    raise ValueError("Existing event is not authorized for this action")
            elif lookup.status_code != 404:
                require_ok(lookup)
            elif payload.get("operation") == "update":
                raise ValueError("Original preparation event is missing; review a new proposal")
            if overlaps(
                aware(payload["start"]),
                aware(payload["end"]),
                busy_times(
                    owner,
                    payload["start"],
                    payload["end"],
                    {event_id} if payload.get("operation") == "update" else None,
                ),
            ):
                raise ValueError("Calendar availability changed. Generate a new proposal.")
        elif action["status"] in ("executing", "unknown"):
            query = "rfc822msgid:" + action["message_id"]
            from urllib.parse import quote

            lookup = require_ok(google(owner, "/gmail/v1/users/me/messages?q=" + quote(query + " in:sent")))
            if lookup.get("messages"):
                return finish_action(
                    owner,
                    approval_id,
                    {"status": "succeeded", "external_id": lookup["messages"][0]["id"]},
                    payload,
                )
            raise ValueError("Email outcome remains unknown. Check Sent mail; do not resend automatically.")
        with transaction() as db:
            record = db.get(Record, approval_id)
            record.data = {**record.data, "status": "executing"}
        try:
            if action_type == "calendar":
                updating = payload.get("operation") == "update"
                path = "/calendar/v3/calendars/primary/events" + ("/" + event_id if updating else "")
                response = google(
                    owner,
                    path,
                    "PATCH" if updating else "POST",
                    {
                        "id": event_id,
                        "summary": payload["summary"],
                        "start": {"dateTime": payload["start"], "timeZone": payload["timezone"]},
                        "end": {"dateTime": payload["end"], "timeZone": payload["timezone"]},
                        "extendedProperties": {
                            "private": {
                                "interviewops_action": approval_id,
                                "interviewops_task": payload["task_id"],
                            }
                        },
                    },
                )
            else:
                message = EmailMessage()
                message["To"], message["Subject"], message["Message-ID"] = (
                    payload["to"],
                    payload["subject"],
                    action["message_id"],
                )
                if payload.get("in_reply_to"):
                    message["In-Reply-To"] = payload["in_reply_to"]
                    message["References"] = payload["in_reply_to"]
                message.set_content(payload["body"])
                response = google(
                    owner,
                    "/gmail/v1/users/me/messages/send",
                    "POST",
                    {
                        "raw": base64.urlsafe_b64encode(message.as_bytes()).decode(),
                        "threadId": payload["thread_id"],
                    },
                )
            external = require_ok(response)
            return finish_action(
                owner, approval_id, {"status": "succeeded", "external_id": external["id"]}, payload
            )
        except ProviderError:
            with transaction() as db:
                record = db.get(Record, approval_id)
                record.data = {**record.data, "status": "unknown"}
            raise


def finish_action(owner, approval_id, result, payload):
    with transaction() as db:
        record = db.get(Record, approval_id)
        if record.owner_id != owner:
            raise ValueError("Ownership mismatch")
        record.data = {**record.data, "status": "succeeded", "result": result}
        if payload.get("task_id"):
            task = db.get(Record, payload["task_id"])
            task.data = {
                **task.data,
                "status": "scheduled",
                "scheduled_start": payload["start"],
                "scheduled_end": payload["end"],
                "event_id": result["external_id"],
            }
    return result
