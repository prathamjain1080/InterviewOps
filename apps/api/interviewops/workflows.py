from contextlib import contextmanager
from typing import TypedDict
from uuid import uuid5, NAMESPACE_URL
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.sqlite import SqliteSaver
from sqlalchemy import select
from .config import settings
from .db import Chunk, Record, transaction, public
from .retrieval import retrieve
from .agents import Specialists, RUBRICS


class State(TypedDict, total=False):
    owner: str
    run_id: str
    opportunity_id: str
    source_run_id: str
    workflow: str
    track: str
    opportunity: dict
    evidence: list
    interview_evidence: list
    brief: dict
    research: dict
    plan: dict
    clarification: str
    rubric: dict
    question: dict
    answers: list
    evaluation: dict
    feedback: list
    approval_id: str
    decision: str
    result: dict


def event(state, stage):
    with transaction() as db:
        record = db.get(Record, state["run_id"])
        record.data = {**record.data, "stage": stage}


def load(state):
    event(state, "Loading interview context")
    with transaction() as db:
        opportunity = db.get(Record, state["opportunity_id"])
        if not opportunity or opportunity.owner_id != state["owner"]:
            raise ValueError("Opportunity is unavailable")
        previous = db.scalars(
            select(Record)
            .where(
                Record.owner_id == state["owner"],
                Record.kind == "run",
                Record.opportunity_id == opportunity.id,
            )
            .order_by(Record.created_at.desc())
            .limit(12)
        ).all()
        feedback = [r.data["evaluation"] for r in previous if r.data.get("evaluation")][:3]
        # Shared feedback transfers only explicit coaching suggestions, not company context.
        shared = db.scalars(
            select(Record)
            .where(Record.owner_id == state["owner"], Record.kind == "skill-feedback")
            .order_by(Record.created_at.desc())
            .limit(8)
        ).all()
        feedback += [
            {"improvements": r.data["improvements"]} for r in shared if r.data.get("track") == state["track"]
        ]
        context = public(opportunity)
    return {
        "opportunity": context,
        "feedback": feedback,
        "rubric": {"version": "1.0", "dimensions": RUBRICS[state["track"]]},
        "answers": state.get("answers", []),
    }


def evidence(state):
    event(state, "Researching project evidence and technical references")
    query = (
        state["opportunity"]["role"]
        + " "
        + state["opportunity"].get("job_description", "")[:2500]
        + " "
        + state["track"]
    )
    if state.get("answers"):
        query += " " + state["answers"][-1]["answer"][:1200]
    selected = retrieve(
        state["owner"], state["opportunity_id"], query, state["run_id"],
        **({"rerank_excerpt": 1200} if state["workflow"] == "mock" else {}),
    )
    combined = {e["id"]: e for e in [*state.get("interview_evidence", []), *selected]}
    return {"evidence": selected, "interview_evidence": list(combined.values())[-48:]}


def load_review(state):
    context = load(state)
    with transaction() as db:
        source = db.get(Record, state["source_run_id"])
        if not source or source.owner_id != state["owner"] or source.opportunity_id != state["opportunity_id"] or source.data.get("status") != "completed" or source.data.get("workflow") != "mock":
            raise ValueError("Completed interview is unavailable for review")
        chunks = db.scalars(select(Chunk).where(Chunk.owner_id == state["owner"], Chunk.id.in_(source.data.get("source_ids", [])))).all()
        context.update(
            answers=source.data["answers"],
            rubric=source.data.get("rubric") or context["rubric"],
            interview_evidence=[{"id": c.id, "content": c.content, "source": c.source, "collection": c.collection, "score": 0} for c in chunks],
        )
    return context


def analyze(state):
    event(state, "Analyzing interview requirements")
    return {"brief": Specialists(state["owner"], state["run_id"]).analyze(state)}


def research(state):
    event(state, "Mapping your experience to the role")
    return {"research": Specialists(state["owner"], state["run_id"]).research(state)}


def clarify(state):
    missing = state["research"].get("missing_evidence", [])
    if missing and not state.get("clarification"):
        answer = interrupt(
            {
                "type": "clarification",
                "message": "Some evidence is missing. Add context or explain what is unavailable.",
                "questions": missing,
            }
        )
        return {"clarification": answer["value"]}
    return {}


def plan(state):
    event(state, "Building personalized preparation tasks")
    output = Specialists(state["owner"], state["run_id"]).plan(state)
    with transaction() as db:
        existing = db.scalars(
            select(Record).where(
                Record.owner_id == state["owner"],
                Record.kind == "task",
                Record.opportunity_id == state["opportunity_id"],
            )
        ).all()
        preserved_titles = {r.data["title"] for r in existing if r.data.get("status") == "scheduled"}
        for previous in existing:
            if previous.data.get("status") == "todo" and previous.data.get("run_id") != state["run_id"]:
                previous.data = {**previous.data, "status": "superseded"}
                previous.version += 1
        for index, item in enumerate(output["tasks"]):
            if item["title"] in preserved_titles:
                continue
            key = str(uuid5(NAMESPACE_URL, f"{state['run_id']}:task:{index}"))
            if not db.get(Record, key):
                db.add(
                    Record(
                        id=key,
                        owner_id=state["owner"],
                        kind="task",
                        opportunity_id=state["opportunity_id"],
                        data={**item, "status": "todo", "run_id": state["run_id"]},
                    )
                )
    return {"plan": output}


def question(state):
    event(
        state,
        "Interviewer is selecting a follow-up"
        if state.get("answers")
        else "Interviewer is preparing your first question",
    )
    return {"question": Specialists(state["owner"], state["run_id"]).question(state)}


def answer(state):
    value = interrupt({"type": "answer", "question": state["question"], "turn": len(state["answers"]) + 1})
    return {
        "answers": [
            *state["answers"],
            {"question": state["question"], "answer": value["value"], "code": value.get("code", "")},
        ]
    }


def evaluate(state):
    event(state, "Reviewing each answer and preparing stronger examples")
    evaluation = Specialists(state["owner"], state["run_id"]).evaluate({**state, "evidence": state.get("interview_evidence") or state["evidence"]})
    with transaction() as db:
        key = str(uuid5(NAMESPACE_URL, state["run_id"] + ":feedback"))
        if not db.get(Record, key):
            db.add(
                Record(
                    id=key,
                    owner_id=state["owner"],
                    kind="skill-feedback",
                    data={
                        "track": state["track"],
                        "improvements": [
                            "Practice " + d["name"]
                            for d in evaluation["dimensions"]
                            if d["score"] < 4 and d["name"] in RUBRICS[state["track"]]
                        ],
                        "source_run": state["run_id"],
                    },
                )
            )
    return {"evaluation": evaluation}


def action_review(state):
    with transaction() as db:
        approval = db.get(Record, state["approval_id"])
        if not approval or approval.owner_id != state["owner"]:
            raise ValueError("Approval is unavailable")
        payload = approval.data
    result = interrupt({"type": "approval", "approval_id": state["approval_id"], "payload": payload})
    return {"decision": result["decision"]}


def action_execute(state):
    from .integrations import execute_approved

    if state["decision"] == "reject":
        return {"result": {"status": "rejected"}}
    event(state, "Executing approved action")
    return {"result": execute_approved(state["owner"], state["approval_id"])}


def build_graph(checkpointer):
    graph = StateGraph(State)
    for name, function in [
        ("load", load),
        ("load_review", load_review),
        ("retrieve", evidence),
        ("analyze", analyze),
        ("research", research),
        ("clarify", clarify),
        ("plan", plan),
        ("question", question),
        ("answer", answer),
        ("evaluate", evaluate),
        ("action_review", action_review),
        ("action_execute", action_execute),
    ]:
        graph.add_node(name, function)
    graph.add_conditional_edges(START, lambda s: "action_review" if s["workflow"] == "action" else "load_review" if s["workflow"] == "mock-review" else "load")
    graph.add_edge("load", "retrieve")
    graph.add_edge("load_review", "retrieve")
    graph.add_conditional_edges(
        "retrieve", lambda s: "analyze" if s["workflow"] == "preparation" else "evaluate" if s["workflow"] == "mock-review" else "question"
    )
    graph.add_edge("analyze", "research")
    graph.add_edge("research", "clarify")
    graph.add_edge("clarify", "plan")
    graph.add_edge("question", "answer")
    graph.add_conditional_edges("answer", lambda s: "evaluate" if len(s["answers"]) >= 6 else "retrieve")
    graph.add_edge("evaluate", "plan")
    graph.add_edge("plan", END)
    graph.add_edge("action_review", "action_execute")
    graph.add_edge("action_execute", END)
    return graph.compile(checkpointer=checkpointer)


@contextmanager
def durable_graph():
    url = settings().checkpoint_url
    if url.startswith("sqlite:///"):
        with SqliteSaver.from_conn_string(url.removeprefix("sqlite:///")) as saver:
            yield build_graph(saver)
    else:
        with PostgresSaver.from_conn_string(url) as saver:
            saver.setup()
            yield build_graph(saver)
