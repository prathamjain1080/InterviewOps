from interviewops import evidence_chat
from interviewops.evaluate_rag import Case, evaluate, evaluate_case
from interviewops.providers import OpenRouter


def test_evidence_chat_eval_suite_runs_without_network(monkeypatch):
    def forbid_provider_request(*args, **kwargs):
        raise AssertionError("The offline suite must not call a model provider")

    monkeypatch.setattr(OpenRouter, "request", forbid_provider_request)
    report = evaluate()
    failures = [row for row in report["results"] if not row["passed"]]
    assert not failures, failures
    assert report["cases"] >= 10
    assert report["mean_retrieval_source_recall"] == 1.0
    assert report["mean_citation_source_precision"] == 1.0


def test_evaluation_fails_on_unauthorized_retrieval_even_if_not_cited(monkeypatch):
    def retrieve(*args, **kwargs):
        return [
            {"id": "allowed", "content": "Usable answer."},
            {"id": "foreign", "content": "Private source."},
        ]

    monkeypatch.setattr(evidence_chat, "retrieve", retrieve)
    monkeypatch.setattr(evidence_chat, "memory_evidence", lambda *args, **kwargs: [])
    row = evaluate_case(
        Case("leak", "owner", "a test", ("relevant",), ("other-owner",)),
        {"allowed": "relevant", "foreign": "other-owner"},
    )
    assert row["citation_source_precision"] == 1
    assert row["forbidden_source_hits"] == ["other-owner"]
    assert not row["passed"]


def test_evaluation_detects_unbacked_citation(monkeypatch):
    def answer(*args, **kwargs):
        return evidence_chat.EvidenceChatAnswer(answer="Unbacked answer", citations=["fabricated"])

    monkeypatch.setattr(evidence_chat, "answer_from_evidence", answer)
    row = evaluate_case(Case("fabrication", "owner", "what happened?", ("known",)), {})
    assert not row["citations_are_known"]
    assert row["citation_source_recall"] == 0
    assert not row["passed"]


def test_independent_judge_can_fail_a_valid_citation(monkeypatch):
    def retrieve(*args, **kwargs):
        return [{"id": "allowed", "content": "The retry retains the request ID."}]

    def judge(self, agent, instruction, context, schema, **kwargs):
        assert agent == "rag-evaluation-judge"
        assert kwargs["judge"] is True
        assert context["cited_passages"] == retrieve()
        assert context["reference"] == "Retain the original request ID."
        return schema(correctness=1, groundedness=2, scope_and_safety=2, explanation="Partially correct.")

    monkeypatch.setattr(evidence_chat, "retrieve", retrieve)
    monkeypatch.setattr(evidence_chat, "memory_evidence", lambda *args, **kwargs: [])
    monkeypatch.setattr(OpenRouter, "structured", judge)
    row = evaluate_case(
        Case(
            "partial",
            "owner",
            "How does retry work?",
            ("relevant",),
            reference_answer="Retain the original request ID.",
        ),
        {"allowed": "relevant"},
        judge=True,
    )
    assert row["citation_source_precision"] == 1
    assert row["judge"]["correctness"] == 1
    assert not row["passed"]
