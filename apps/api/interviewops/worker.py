import json
import logging
import socket
import threading
import time
from datetime import timedelta
from uuid import uuid4
from sqlalchemy import select, or_, and_
from langgraph.types import Command
from langsmith import traceable
from .db import Job, Record, transaction, now, initialize
from .workflows import durable_graph
from .providers import ProviderError
from .integrations import candidate_lock
from .storage import cleanup_audio

log = logging.getLogger("interviewops.worker")
WORKER_ID = socket.gethostname() + ":" + str(uuid4())[:8]


def enqueue(db, record, payload=None):
    key = f"{record.id}:{record.version}"
    existing = db.scalar(select(Job).where(Job.key == key))
    if not existing:
        db.add(Job(key=key, run_id=record.id, owner_id=record.owner_id, payload=payload or {}))


def claim():
    with transaction() as db:
        job = db.scalar(
            select(Job)
            .where(
                or_(
                    and_(Job.status == "queued", Job.available_at <= now()),
                    and_(Job.status == "running", Job.lease_until < now()),
                )
            )
            .order_by(Job.available_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if not job:
            return None
        job.status, job.worker = "running", WORKER_ID
        job.attempts += 1
        job.lease_until = now() + timedelta(seconds=120)
        return job.id


def heartbeat(job_id, stop):
    while not stop.wait(20):
        try:
            with transaction() as db:
                job = db.get(Job, job_id)
                if job.worker != WORKER_ID or job.status != "running":
                    return
                job.lease_until = now() + timedelta(seconds=120)
        except Exception:
            log.exception("heartbeat_failed", extra={"job_id": job_id})


@traceable(name="interviewops.workflow")
def execute(job_id):
    with transaction() as db:
        job = db.get(Job, job_id)
        run = db.get(Record, job.run_id)
        run_id, owner, payload, run_data = run.id, run.owner_id, job.payload, dict(run.data)
        opportunity_id = run.opportunity_id
    stop = threading.Event()
    thread = threading.Thread(target=heartbeat, args=(job_id, stop), daemon=True)
    thread.start()
    try:
        with candidate_lock(owner):
            if run_data.get("workflow") == "ingestion":
                from .retrieval import ingest
                from .storage import get, delete

                document_id = run_data.get("result", {}).get("document_id")
                if not document_id:
                    document_id = ingest(
                        owner,
                        run_data["filename"],
                        get(run_data["object_key"]),
                        opportunity_id,
                        collection=run_data.get("collection", "candidate"),
                        source_extra=run_data.get("source_extra"),
                    )
                    with transaction() as db:
                        record = db.get(Record, run_id)
                        record.data = {**record.data, "result": {"document_id": document_id}}
                delete(run_data["object_key"])
                values, pauses = {"result": {"document_id": document_id}}, []
            elif run_data.get("workflow") == "github-index":
                from .github_index import index_repository

                values = {
                    "result": index_repository(
                        owner,
                        run_id,
                        run_data["repository"],
                        run_data["folder"],
                        opportunity_id,
                        run_data.get("result"),
                    )
                }
                pauses = []
            else:
                with durable_graph() as graph:
                    config = {
                        "configurable": {"thread_id": run_id},
                        "recursion_limit": 90,
                        "metadata": {"run_id": run_id, "workflow": run_data["workflow"]},
                    }
                    snapshot = graph.get_state(config)
                    pauses = [i for task in snapshot.tasks for i in task.interrupts]
                    if snapshot.values and not snapshot.next:
                        pass
                    else:
                        argument = (
                            None
                            if snapshot.values
                            else {
                                "owner": owner,
                                "run_id": run_id,
                                "opportunity_id": opportunity_id,
                                "workflow": run_data["workflow"],
                                "track": run_data.get("track", "project"),
                                "approval_id": run_data.get("approval_id", ""),
                                "source_run_id": run_data.get("source_run_id", ""),
                            }
                        )
                        if payload.get("resume") and any(i.id == payload.get("interrupt_id") for i in pauses):
                            argument = Command(resume={payload["interrupt_id"]: payload["resume"]})
                        graph.invoke(argument, config, durability="sync")
                        snapshot = graph.get_state(config)
                    values = dict(snapshot.values)
                    pauses = [i for task in snapshot.tasks for i in task.interrupts]
            with transaction() as db:
                job, record = db.get(Job, job_id), db.get(Record, run_id)
                # Never put full project evidence or tokens in SSE payloads; sources are authorized separately.
                safe = {
                    key: value
                    for key, value in values.items()
                    if key
                    in ("brief", "research", "plan", "question", "answers", "evaluation", "result", "rubric")
                }
                record.data = {
                    **record.data,
                    **safe,
                    "status": "waiting" if pauses else "completed",
                    "stage": "Waiting for your input" if pauses else "Completed",
                    "interrupt": pauses[0].value if pauses else None,
                    "interrupt_id": pauses[0].id if pauses else None,
                    "source_ids": [
                        e["id"] for e in (values.get("interview_evidence") or values.get("evidence", []))
                    ],
                    "error": None,
                }
                record.version += 1
                job.status, job.lease_until, job.error = "done", None, None
        log.info(
            json.dumps({"event": "job_completed", "job_id": job_id, "run_id": run_id, "paused": bool(pauses)})
        )
    except Exception as exc:
        retry = isinstance(exc, ProviderError) and exc.retryable
        with transaction() as db:
            job = db.get(Job, job_id)
            record = db.get(Record, job.run_id)
            retry = retry and job.attempts < 3
            job.status = "queued" if retry else "failed"
            job.available_at = now() + timedelta(seconds=min(60, 2**job.attempts))
            job.lease_until = None
            # Known domain errors are safe; unexpected exception bodies may contain personal data.
            message = (
                str(exc)
                if isinstance(exc, (ValueError, ProviderError))
                else "Unexpected workflow error; inspect server logs using the run ID"
            )
            job.error = message
            record.data = {
                **record.data,
                "status": "queued" if retry else "failed",
                "error": message,
                "stage": "Retrying temporary failure" if retry else "Needs attention",
            }
            if not retry and record.data.get("approval_id"):
                approval = db.get(Record, record.data["approval_id"])
                if approval and approval.data.get("status") not in ("succeeded", "simulated", "unknown"):
                    approval.data = {**approval.data, "status": "failed", "error": message}
        log.error(
            json.dumps(
                {
                    "event": "job_failed",
                    "job_id": job_id,
                    "run_id": run_id,
                    "type": type(exc).__name__,
                    "retry": retry,
                }
            )
        )
    finally:
        stop.set()
        thread.join(timeout=1)


def tick():
    job_id = claim()
    if job_id:
        execute(job_id)
    return bool(job_id)


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    initialize()
    last_cleanup = 0
    while True:
        if time.monotonic() - last_cleanup > 3600:
            try:
                cleanup_audio()
            except Exception:
                log.error('{"event":"audio_cleanup_failed"}')
            last_cleanup = time.monotonic()
        if not tick():
            time.sleep(0.5)


if __name__ == "__main__":
    main()
