"""Retrieval experiments and optional OpenRouter judges. Run as a module from apps/api."""

import argparse
import json
from pathlib import Path
from statistics import mean
from pydantic import BaseModel, Field
from sqlalchemy import select
from .config import settings
from .db import Candidate, Record, initialize, transaction
from .providers import OpenRouter
from .retrieval import retrieve


class Judgment(BaseModel):
    groundedness: float = Field(ge=0, le=1)
    explanation: str


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate-email", default="alex@example.test")
    parser.add_argument("--publish", action="store_true", help="Send dataset and experiment to LangSmith")
    parser.add_argument(
        "--judge", action="store_true", help="Use configured OpenRouter judge; spends credits in live mode"
    )
    parser.add_argument("--output", default=".data/evaluation.json")
    args = parser.parse_args()
    initialize()
    if settings().demo:
        from .seed import seed

        seed()
    with transaction() as db:
        candidate = db.scalar(select(Candidate).where(Candidate.email == args.candidate_email))
        if not candidate:
            raise SystemExit("Candidate not found. Sign in and ingest the evaluation documents first.")
        opportunity = db.scalar(
            select(Record).where(Record.owner_id == candidate.id, Record.kind == "opportunity")
        )
        owner, opportunity_id = candidate.id, opportunity.id
    cases = json.loads((Path(__file__).resolve().parents[1] / "evals" / "retrieval.json").read_text())

    def target(inputs):
        passages = retrieve(owner, opportunity_id, inputs["query"], limit=5)
        output = {
            "documents": list(dict.fromkeys(p["source"]["name"] for p in passages)),
            "citations": [p["id"] for p in passages],
            "passages": passages,
        }
        if args.judge and not settings().demo:
            result = OpenRouter(owner).structured(
                "evaluation-judge",
                "Judge how relevant the retrieved passages are to the query. Give a 0–1 score and explain.",
                {"query": inputs["query"], "passages": passages},
                Judgment,
                judge=True,
            )
            output["judge"] = result.model_dump()
        return output

    def recall(outputs, reference_outputs):
        expected = set(reference_outputs["documents"])
        return len(expected & set(outputs["documents"])) / len(expected)

    rows = []
    for case in cases:
        output = target({"query": case["query"]})
        rows.append(
            {
                "query": case["query"],
                "recall_at_5": recall(output, {"documents": case["documents"]}),
                "retrieved": output["documents"],
                "expected": case["documents"],
                "judge": output.get("judge"),
            }
        )
    result = {
        "mode": settings().app_mode,
        "retrieval": "keyword fixtures" if settings().demo else "hybrid + reranking",
        "cases": len(rows),
        "mean_recall_at_5": mean(r["recall_at_5"] for r in rows),
        "results": rows,
        "note": "Demo scores validate fixture wiring only. Run live against a representative corpus before making quality claims.",
    }
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2))
    if args.publish:
        from langsmith import Client, evaluate

        client = Client()
        dataset = client.create_dataset(
            dataset_name="InterviewOps retrieval " + __import__("datetime").datetime.now().isoformat()
        )
        client.create_examples(
            dataset_id=dataset.id,
            examples=[
                {"inputs": {"query": c["query"]}, "outputs": {"documents": c["documents"]}} for c in cases
            ],
        )
        evaluate(
            target,
            data=dataset.id,
            evaluators=[recall],
            experiment_prefix="interviewops-retrieval",
            metadata={"mode": settings().app_mode, "embedding_model": settings().openrouter_embedding_model},
            max_concurrency=1,
        )
    print(json.dumps({key: value for key, value in result.items() if key != "results"}, indent=2))


if __name__ == "__main__":
    run()
